#!/usr/bin/env python
"""Local Param 2 Embedding server (open weights, CPU), OpenAI/BharatGen-compatible.

    source env.sh && python scripts/local_embed_server.py --port 8811 [--dtype float32|bfloat16] [--threads N]

* Binds 127.0.0.1 ONLY (it is a private sidecar for the app; never exposed).
* Serves ``POST /v1/embeddings`` (same request/response shape as the event API) and ``GET /health``.
  There is no /rerank and no /score endpoint.
* Loads ``bharatgenai/Param2-Embedding-1.4B`` with transformers (trust_remote_code=True) from the local
  HF cache only (HF_HUB_OFFLINE=1), pinned to the reviewed commit, and embeds with the model's own
  ``encode(texts, tok, instruction=..., max_length=..., dimensions=...)`` helper.
* One forward pass at a time (a lock); max 32 inputs per request; inputs truncated at 2048 tokens.
"""
import argparse
import gc
import os
import sys
import threading
import time
from pathlib import Path

# Never reach the network from inside the server: the model must already be in HF_HOME.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sahi.embed import config  # noqa: E402

HOST = "127.0.0.1"
MAX_BATCH = 32
MAX_TOKENS = 2048
MAX_CHARS = 40_000          # far above 2048 tokens; protects RAM from absurd bodies
ACCEPTED_MODELS = {None, "", config.MODEL_ID, config.HF_REPO_ID}


class State:
    model = None
    tok = None
    lock = threading.Lock()
    loaded = False
    error: str | None = None
    info: dict = {}
    served_requests = 0
    served_inputs = 0
    started = time.time()


S = State()


def rss_mb() -> float:
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2**20, 1)
    except Exception:  # noqa: BLE001
        return -1.0


def avail_mb() -> float:
    try:
        import psutil
        return round(psutil.virtual_memory().available / 2**20, 1)
    except Exception:  # noqa: BLE001
        return -1.0


def resolve_snapshot(repo: str, revision: str | None) -> Path:
    """Local snapshot dir from the HF cache, offline. (snapshot_download(local_files_only=True) in
    huggingface_hub 2.x refuses snapshots that skipped non-model files such as the logo, so resolve via a file.)"""
    from huggingface_hub import try_to_load_from_cache
    p = try_to_load_from_cache(repo, "config.json", revision=revision)
    if not isinstance(p, str):
        raise RuntimeError(f"{repo}@{revision or 'main'} is not in HF_HOME={os.environ.get('HF_HOME')}; "
                           "run scripts/download_model.py first")
    snap = Path(p).parent
    if not (snap / "model.safetensors").exists():
        raise RuntimeError(f"model.safetensors missing in {snap}; re-run scripts/download_model.py")
    return snap


def verify_snapshot(snap: Path) -> list[str]:
    """Return problems if the code-defining files differ from the reviewed ones (empty list = OK)."""
    import hashlib
    problems = []
    for name, want in config.REVIEWED_CODE_SHA256.items():
        p = snap / name
        if not p.is_file():
            problems.append(f"missing {name}")
            continue
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != want:
            problems.append(f"{name} sha256 {got[:12]}… != reviewed {want[:12]}…")
    extra = sorted(p.name for p in snap.rglob("*.py") if p.name not in config.REVIEWED_CODE_SHA256)
    if extra:
        problems.append(f"unreviewed python files: {extra}")
    if any(snap.rglob("*.bin")) or any(snap.rglob("*.pt")) or any(snap.rglob("*.pkl")):
        problems.append("pickle-based weight files present (expected safetensors only)")
    return problems


def load_model(repo: str, revision: str | None, dtype_name: str, threads: int, allow_unreviewed: bool,
               min_free_mb: float) -> None:
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(threads)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    snap = resolve_snapshot(repo, revision)
    reviewed = config.REVIEWED_REVISION
    if reviewed and snap.name != reviewed and not allow_unreviewed:
        raise RuntimeError(f"snapshot {snap.name} is not the reviewed revision {reviewed}; "
                           "audit its .py files and pass --allow-unreviewed (or update REVIEWED_REVISION)")
    problems = verify_snapshot(snap)
    if problems and not allow_unreviewed:
        raise RuntimeError("remote code differs from the reviewed version: " + "; ".join(problems))
    need = 6500 if dtype_name == "float32" else 3600
    free = avail_mb()
    print(f"[load] snapshot={snap} dtype={dtype_name} threads={threads} avail_ram={free} MB (need ~{need} MB)",
          flush=True)
    if 0 <= free < min_free_mb:
        raise RuntimeError(f"only {free} MB RAM available (< --min-free-mb {min_free_mb}); refusing to load")
    dtype = {"float32": torch.float32, "bfloat16": torch.bfloat16}[dtype_name]
    t0 = time.time()
    tok = AutoTokenizer.from_pretrained(str(snap))      # stock PreTrainedTokenizerFast: no remote code needed
    model = AutoModel.from_pretrained(str(snap), trust_remote_code=True, dtype=dtype, low_cpu_mem_usage=True)
    model.eval()
    gc.collect()
    S.model, S.tok = model, tok
    S.info = {"snapshot": snap.name, "dtype": dtype_name, "threads": threads,
              "load_s": round(time.time() - t0, 1), "params": sum(p.numel() for p in model.parameters())}
    S.loaded = True
    print(f"[load] done in {S.info['load_s']} s, rss={rss_mb()} MB, avail={avail_mb()} MB", flush=True)


def encode(texts: list[str], instruction: str | None, dimensions: int | None):
    """Run the model's own encode helper under the lock. Returns (np.ndarray float32, n_tokens)."""
    import numpy as np
    import torch

    with S.lock:
        n_tokens = sum(len(ids) for ids in S.tok(texts, truncation=True, max_length=MAX_TOKENS)["input_ids"])
        kwargs = {"max_length": MAX_TOKENS}
        if instruction:
            kwargs["instruction"] = instruction
        if dimensions:
            kwargs["dimensions"] = dimensions
        with torch.inference_mode():
            out = S.model.encode(texts, S.tok, **kwargs)
    if hasattr(out, "detach"):
        out = out.detach().float().cpu().numpy()
    vecs = np.asarray(out, dtype=np.float32)
    if vecs.ndim == 1:
        vecs = vecs[None, :]
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms, n_tokens


def build_app():
    from typing import Optional, Union

    from fastapi import FastAPI, HTTPException
    from pydantic import BaseModel, Field

    app = FastAPI(title="Sahi Darwaza local Param 2 Embedding server", docs_url=None, redoc_url=None,
                  openapi_url=None)

    class EmbeddingsRequest(BaseModel):
        model: Optional[str] = config.MODEL_ID
        input: Union[str, list[str]]
        instruction: Optional[str] = Field(default=None, max_length=500)
        dimensions: Optional[int] = Field(default=None, ge=1, le=config.DIM)
        encoding_format: Optional[str] = None

    @app.get("/health")
    def health():
        return {"status": "ok" if S.loaded else ("error" if S.error else "loading"), "model": config.MODEL_ID,
                "hf_repo": config.HF_REPO_ID, "error": S.error, **S.info, "rss_mb": rss_mb(),
                "avail_mb": avail_mb(), "served_requests": S.served_requests, "served_inputs": S.served_inputs,
                "uptime_s": round(time.time() - S.started, 1), "max_batch": MAX_BATCH, "max_tokens": MAX_TOKENS}

    @app.post("/v1/embeddings")
    def embeddings(req: EmbeddingsRequest):  # sync def -> runs in the threadpool; the lock serialises the model
        if req.model not in ACCEPTED_MODELS:
            raise HTTPException(400, f"unknown model {req.model!r}; this server only serves {config.MODEL_ID}")
        if req.encoding_format not in (None, "float"):
            raise HTTPException(400, "only encoding_format=float is supported")
        texts = [req.input] if isinstance(req.input, str) else list(req.input)
        if not texts:
            raise HTTPException(400, "input is empty")
        if len(texts) > MAX_BATCH:
            raise HTTPException(400, f"at most {MAX_BATCH} inputs per request")
        for t in texts:
            if not isinstance(t, str) or not t.strip():
                raise HTTPException(400, "every input must be a non-empty string")
            if len(t) > MAX_CHARS:
                raise HTTPException(400, f"input longer than {MAX_CHARS} characters")
        if not S.loaded:
            raise HTTPException(503, "model is still loading" if not S.error else f"model failed: {S.error}")
        vecs, n_tok = encode(texts, req.instruction or None, req.dimensions)
        S.served_requests += 1
        S.served_inputs += len(texts)
        return {"object": "list", "model": config.MODEL_ID,
                "data": [{"object": "embedding", "index": i, "embedding": v.tolist()} for i, v in enumerate(vecs)],
                "usage": {"prompt_tokens": n_tok, "total_tokens": n_tok}}

    return app


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8811)
    ap.add_argument("--repo", default=config.HF_REPO_ID)
    ap.add_argument("--revision", default=config.env("SAHI_MODEL_REVISION") or config.REVIEWED_REVISION)
    ap.add_argument("--dtype", choices=["float32", "bfloat16"],
                    default=os.environ.get("SAHI_EMBED_DTYPE", "float32"))
    ap.add_argument("--threads", type=int, default=int(os.environ.get("SAHI_TORCH_THREADS", "0") or 0),
                    help="torch intra-op threads (default: SAHI_TORCH_THREADS or min(16, cpu_count))")
    ap.add_argument("--min-free-mb", type=float, default=float(os.environ.get("SAHI_MIN_FREE_MB", "2500")))
    ap.add_argument("--allow-unreviewed", action="store_true",
                    help="load a snapshot whose remote code was not reviewed (NOT recommended)")
    args = ap.parse_args()
    threads = args.threads or min(16, os.cpu_count() or 4)

    import uvicorn

    def _loader():
        try:
            load_model(args.repo, args.revision, args.dtype, threads, args.allow_unreviewed, args.min_free_mb)
        except Exception as e:  # noqa: BLE001
            S.error = f"{type(e).__name__}: {e}"[:500]
            print(f"[load] FAILED: {S.error}", flush=True)

    threading.Thread(target=_loader, name="model-loader", daemon=True).start()
    uvicorn.run(build_app(), host=HOST, port=args.port, log_level="warning", access_log=False, workers=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
