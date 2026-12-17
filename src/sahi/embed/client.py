"""Embedding client: the ONLY code path in Sahi Darwaza that calls a model.

Backends
--------
* ``local`` - our own server running the open Param 2 Embedding weights (scripts/local_embed_server.py)
* ``api``   - the BharatGen event API (budget-guarded, needs SAHI_ALLOW_API=1, never retried)
* ``fake``  - deterministic char-n-gram hashing vectors, FOR UNIT TESTS ONLY (no network, no model)

``local`` and ``api`` share one HTTP code path: ``POST {base}/embeddings`` with
``{"model": "param2-embedding", "input": [...], "instruction": ...}``. Only ``/embeddings`` is ever
called; ``/rerank`` and ``/score`` are refused by construction.
"""
from __future__ import annotations

import hashlib
import math
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from . import config
from .budget import BudgetGuard, CallLog
from .cache import MemoryCache, NullCache, SqliteCache, cache_key, normalize_for_key

DIM = config.DIM
MODEL_ID = config.MODEL_ID
Q_RETRIEVE = config.Q_RETRIEVE
FAKE_MODEL_TAG = "fake-ngram-v1"      # fake vectors live under a different cache-key namespace
BACKENDS = ("local", "api", "fake")
_FORBIDDEN_PATH_PARTS = ("rerank", "score")


class EmbedError(RuntimeError):
    """Embedding request failed (HTTP error, bad response, server down)."""

    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


def l2_normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    n[n == 0] = 1.0
    return (m / n).astype(np.float32)


def truncate(vecs: np.ndarray, dims: int) -> np.ndarray:
    """Matryoshka truncation: keep the first ``dims`` columns and re-normalise each row."""
    v = np.asarray(vecs, dtype=np.float32)
    if v.ndim not in (1, 2):
        raise ValueError("truncate expects a 1-D or 2-D array")
    full = v.shape[-1]
    if not (1 <= int(dims) <= full):
        raise ValueError(f"dims must be in 1..{full}, got {dims}")
    return l2_normalize(v[..., : int(dims)])


# --------------------------------------------------------------------------------------------- fake

def _fake_vector(text: str, dim: int = DIM) -> np.ndarray:
    """Deterministic hashing of character 2..4-grams (with word-boundary markers) into ``dim`` buckets."""
    t = unicodedata.normalize("NFC", text).lower()
    t = " ".join(t.split())
    v = np.zeros(dim, dtype=np.float64)
    padded = f" {t} "
    for n in (2, 3, 4):
        for i in range(max(0, len(padded) - n + 1)):
            g = padded[i:i + n]
            h = hashlib.blake2b(g.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % dim
            sign = 1.0 if h[4] & 1 else -1.0
            v[idx] += sign / math.sqrt(n)
    if not v.any():
        v[0] = 1.0
    return (v / np.linalg.norm(v)).astype(np.float32)


class FakeBackend:
    name = "fake"
    endpoint = "fake://ngram-hash"

    def __init__(self, log: CallLog | None = None):
        self.log = log

    def request(self, texts: Sequence[str], instruction: str | None, *, purpose: str,
                dimensions: int | None = None) -> tuple[np.ndarray, dict]:
        t0 = time.perf_counter()
        vecs = np.stack([_fake_vector(t) for t in texts]) if texts else np.zeros((0, DIM), np.float32)
        if dimensions:
            vecs = truncate(vecs, dimensions)
        meta = {"status": 200, "usage": {"inputs": len(texts)}, "headers": {},
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if self.log:
            self.log.write(backend="fake", endpoint=self.endpoint, n_inputs=len(texts), instruction=instruction,
                           purpose=purpose, status=200, latency_ms=meta["latency_ms"], usage=meta["usage"])
        return vecs, meta


# --------------------------------------------------------------------------------------------- http

_SAFE_HEADER_DENY = ("cookie", "auth", "token", "key", "secret", "session")


def _safe_headers(h) -> dict:
    return {k: v for k, v in h.items() if not any(d in k.lower() for d in _SAFE_HEADER_DENY)}


class HttpBackend:
    """OpenAI/BharatGen-style /embeddings client used by both ``local`` and ``api``."""

    def __init__(self, name: str, base_url: str, *, key: config.Secret | None = None, log: CallLog | None = None,
                 budget: BudgetGuard | None = None, timeout: float = 300.0, connect_retries: int = 0,
                 trust_env: bool = False):
        import httpx  # base dependency

        if name not in ("local", "api"):
            raise ValueError(name)
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.url = f"{self.base_url}/embeddings"
        low = self.url.lower()
        if not low.endswith("/embeddings") or any(p in low for p in _FORBIDDEN_PATH_PARTS):
            raise ValueError("refusing a non-/embeddings model endpoint")
        self.endpoint = "/v1/embeddings" if self.base_url.endswith("/v1") else "/embeddings"
        self._key = key or config.Secret("")
        self.log = log
        self.budget = budget
        if name == "api" and budget is None:
            raise ValueError("api backend requires a BudgetGuard")
        self.connect_retries = 0 if name == "api" else max(0, connect_retries)   # api: NEVER retry
        self._http = httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0), trust_env=trust_env,
                                  transport=httpx.HTTPTransport(retries=0), follow_redirects=False)

    def __repr__(self) -> str:
        return f"HttpBackend(name={self.name!r}, url={self.url!r}, key={'***' if self._key else 'none'})"

    def _scrub(self, s: str) -> str:
        if self._key and self._key.value:
            s = s.replace(self._key.value, "***")
        return s[:300]

    def request(self, texts: Sequence[str], instruction: str | None, *, purpose: str,
                dimensions: int | None = None) -> tuple[np.ndarray, dict]:
        import httpx

        texts = list(texts)
        body: dict = {"model": MODEL_ID, "input": texts}
        if instruction is not None:
            body["instruction"] = instruction
        if dimensions is not None:
            body["dimensions"] = int(dimensions)
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key.value}"

        attempt_no = None
        if self.name == "api":
            # Counts the attempt BEFORE any network I/O; raises BudgetExceeded / ApiNotAllowed.
            attempt_no = self.budget.reserve(len(texts), purpose)

        status: int | str = "error"
        usage = None
        err = None
        t0 = time.perf_counter()
        resp = None
        try:
            tries = 0
            while True:
                try:
                    resp = self._http.post(self.url, json=body, headers=headers)
                    break
                except httpx.ConnectError as e:
                    if tries >= self.connect_retries:
                        status, err = "connect_error", self._scrub(str(e))
                        raise EmbedError(f"{self.name} embedding server unreachable at {self.base_url}: {err}") from None
                    tries += 1
                    time.sleep(min(5.0, 1.5 * tries))
                except httpx.TimeoutException as e:
                    status, err = "timeout", type(e).__name__
                    raise EmbedError(f"{self.name} embedding request timed out") from None
                except httpx.HTTPError as e:
                    status, err = "http_error", self._scrub(f"{type(e).__name__}: {e}")
                    raise EmbedError(f"{self.name} embedding request failed: {err}") from None
            status = resp.status_code
            if resp.status_code != 200:
                err = self._scrub(resp.text)
                raise EmbedError(f"{self.name} /embeddings returned HTTP {resp.status_code}: {err}",
                                 status=resp.status_code)
            try:
                payload = resp.json()
                data = sorted(payload["data"], key=lambda d: d.get("index", 0))
                vecs = np.asarray([d["embedding"] for d in data], dtype=np.float32)
            except Exception as e:  # noqa: BLE001
                err = f"bad response: {type(e).__name__}"
                status = "bad_response"
                raise EmbedError(f"{self.name} /embeddings returned an unparseable body") from None
            usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else None
            if vecs.ndim != 2 or vecs.shape[0] != len(texts):
                status, err = "bad_response", f"shape {vecs.shape} for {len(texts)} inputs"
                raise EmbedError(f"{self.name} /embeddings returned {vecs.shape}, expected {len(texts)} rows")
            if not np.isfinite(vecs).all():
                status, err = "bad_response", "non-finite values"
                raise EmbedError(f"{self.name} /embeddings returned non-finite values")
            meta = {"status": resp.status_code, "usage": usage, "headers": _safe_headers(resp.headers),
                    "model": payload.get("model")}
            return l2_normalize(vecs), meta
        finally:
            latency = round((time.perf_counter() - t0) * 1000, 1)
            if self.log:
                self.log.write(backend=self.name, endpoint=self.endpoint, n_inputs=len(texts),
                               instruction=instruction, purpose=purpose, status=status, latency_ms=latency,
                               usage=usage, dimensions=dimensions, error=err)
            if attempt_no is not None:
                self.budget.settle(attempt_no, status, usage)

    def close(self) -> None:
        self._http.close()


# --------------------------------------------------------------------------------------------- client

@dataclass
class EmbedStats:
    requests: int = 0          # network (or fake) requests made
    inputs_sent: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def as_dict(self) -> dict:
        return {"requests": self.requests, "inputs_sent": self.inputs_sent, "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses}


class EmbedClient:
    model_id = MODEL_ID
    dim = DIM

    def __init__(self, backend, cache, *, batch_size: int = 32):
        self._backend = backend
        self.cache = cache
        self.batch_size = max(1, int(batch_size))
        self.stats = EmbedStats()
        self._key_model = FAKE_MODEL_TAG if backend.name == "fake" else MODEL_ID

    @property
    def backend(self) -> str:
        return self._backend.name

    def __repr__(self) -> str:
        return f"EmbedClient(backend={self.backend!r}, batch_size={self.batch_size}, cache={type(self.cache).__name__})"

    def key(self, text: str, instruction: str | None = None) -> str:
        return cache_key(self._key_model, instruction, text)

    @staticmethod
    def _check(texts) -> list[str]:
        if isinstance(texts, str):
            raise TypeError("embed() takes a list of strings, not a single string (wrap it: [text])")
        texts = list(texts)
        for t in texts:
            if not isinstance(t, str):
                raise TypeError(f"embed() inputs must be str, got {type(t).__name__}")
            if not normalize_for_key(t):
                raise ValueError("embed() got an empty or whitespace-only text")
        return texts

    def plan(self, texts: Sequence[str], *, instruction: str | None = None) -> dict:
        """How many cache misses / HTTP requests embed() would need. Makes no model call."""
        texts = self._check(texts)
        keys = [self.key(t, instruction) for t in texts]
        uniq = list(dict.fromkeys(keys))
        hit = self.cache.get_many(uniq)
        misses = [k for k in uniq if k not in hit]
        return {"texts": len(texts), "unique": len(uniq), "cached": len(hit), "misses": len(misses),
                "requests": math.ceil(len(misses) / self.batch_size)}

    def embed_with_info(self, texts: Sequence[str], *, instruction: str | None = None,
                        purpose: str = "index") -> tuple[np.ndarray, dict]:
        texts = self._check(texts)
        if not texts:
            return np.zeros((0, DIM), dtype=np.float32), {"requests": 0, "cache_hits": 0, "misses": 0}
        keys = [self.key(t, instruction) for t in texts]
        uniq_keys = list(dict.fromkeys(keys))
        found = self.cache.get_many(uniq_keys)
        first_text = {}
        for k, t in zip(keys, texts):
            first_text.setdefault(k, t)               # send the original (un-normalised) text
        miss_keys = [k for k in uniq_keys if k not in found]
        n_req = 0
        for i in range(0, len(miss_keys), self.batch_size):
            chunk = miss_keys[i:i + self.batch_size]
            vecs, _meta = self._backend.request([first_text[k] for k in chunk], instruction, purpose=purpose)
            n_req += 1
            if vecs.shape[1] != DIM:
                raise EmbedError(f"backend returned dim {vecs.shape[1]}, expected {DIM}")
            # Round-trip through float16 (exactly what the cache stores) so a vector is bit-identical
            # whether it came from the cache or straight from the backend. Rows are re-normalised below.
            vecs16 = vecs.astype(np.float16).astype(np.float32)
            self.cache.put_many((k, self._key_model, instruction, v, self.backend) for k, v in zip(chunk, vecs16))
            for k, v in zip(chunk, vecs16):
                found[k] = v
            with self.stats.lock:
                self.stats.requests += 1
                self.stats.inputs_sent += len(chunk)
        out = l2_normalize(np.stack([found[k] for k in keys]))
        hits = len(uniq_keys) - len(miss_keys)
        with self.stats.lock:
            self.stats.cache_hits += hits
            self.stats.cache_misses += len(miss_keys)
        return out, {"requests": n_req, "cache_hits": hits, "misses": len(miss_keys)}

    def embed(self, texts: Sequence[str], *, instruction: str | None = None, purpose: str = "index") -> np.ndarray:
        """-> float32 (len(texts), 2048), rows L2-normalised, order preserved. Only cache misses hit the model."""
        return self.embed_with_info(texts, instruction=instruction, purpose=purpose)[0]

    def request_uncached(self, texts: Sequence[str], *, instruction: str | None = None, purpose: str,
                         dimensions: int | None = None) -> tuple[np.ndarray, dict]:
        """ONE request, bypassing the cache (probe/parity only). Still logged and budget-guarded."""
        texts = self._check(texts)
        vecs, meta = self._backend.request(texts, instruction, purpose=purpose, dimensions=dimensions)
        with self.stats.lock:
            self.stats.requests += 1
            self.stats.inputs_sent += len(texts)
        return vecs, meta

    def close(self) -> None:
        close = getattr(self._backend, "close", None)
        if close:
            close()
        self.cache.close()


def get_client(backend: str | None = None, *, cache_path: str | None = None, log_path: str | None = None,
               budget_path: str | None = None, base_url: str | None = None, batch_size: int | None = None,
               timeout: float | None = None, use_cache: bool = True) -> EmbedClient:
    """Build a client. Backend from the argument, else SAHI_EMBED_BACKEND, else ``local``.

    The fake backend uses an in-memory cache and no call log unless paths are passed explicitly,
    so unit tests never pollute the shared cache or the README's model-call log.
    """
    name = (backend or config.env("SAHI_EMBED_BACKEND") or "local").strip().lower()
    if name not in BACKENDS:
        raise ValueError(f"SAHI_EMBED_BACKEND must be one of {BACKENDS}, got {name!r}")
    paths = config.Paths.default()
    bs = batch_size or int(config.env("SAHI_EMBED_BATCH", "32") or 32)

    if name == "fake":
        log = CallLog(log_path) if log_path else None
        if not use_cache:
            cache = NullCache(DIM)
        elif cache_path:
            cache = SqliteCache(cache_path, DIM)
        else:
            cache = MemoryCache(DIM)
        return EmbedClient(FakeBackend(log), cache, batch_size=bs)

    log = CallLog(log_path or paths.call_log)
    if not use_cache:
        cache = NullCache(DIM)
    else:
        cache = SqliteCache(cache_path or paths.cache, DIM)
    tmo = timeout or float(config.env("SAHI_EMBED_TIMEOUT", "0") or 0) or None
    if name == "local":
        be = HttpBackend("local", base_url or config.env("SAHI_LOCAL_EMBED_URL") or config.DEFAULT_LOCAL_BASE,
                         log=log, timeout=tmo or 600.0, connect_retries=2, trust_env=False)
    else:
        be = HttpBackend("api", base_url or config.env("PARAM_API_BASE") or config.DEFAULT_API_BASE,
                         key=config.api_key(), log=log, budget=BudgetGuard(budget_path or paths.budget),
                         timeout=tmo or 120.0, connect_retries=0, trust_env=True)
    return EmbedClient(be, cache, batch_size=bs)
