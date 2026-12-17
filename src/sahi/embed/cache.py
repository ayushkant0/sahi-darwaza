"""Persistent embedding cache (sqlite, WAL, multi-process safe).

Key   = sha256("<model>|<instruction or ''>|<normalised text>")
Value = full 2048-d vector as little-endian float16 bytes.

The cache never stores the text itself (complaints contain personal data), only the key,
the instruction, the dimension and which backend produced the vector.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Iterable

import numpy as np

_WS = re.compile(r"\s+")


def normalize_for_key(text: str) -> str:
    """NFC + collapse all whitespace runs to one space + strip. Used for the cache key only."""
    return _WS.sub(" ", unicodedata.normalize("NFC", text)).strip()


def cache_key(model: str, instruction: str | None, text: str) -> str:
    raw = f"{model}|{instruction or ''}|{normalize_for_key(text)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def to_f16_bytes(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype="<f2").tobytes()


def from_f16_bytes(blob: bytes, dim: int) -> np.ndarray:
    v = np.frombuffer(blob, dtype="<f2").astype(np.float32)
    if v.shape[0] != dim:
        raise ValueError(f"cached vector has dim {v.shape[0]}, expected {dim}")
    return v


_SCHEMA = """
CREATE TABLE IF NOT EXISTS emb (
    key         TEXT PRIMARY KEY,
    model       TEXT NOT NULL,
    instruction TEXT NOT NULL,
    dim         INTEGER NOT NULL,
    vec         BLOB NOT NULL,
    backend     TEXT NOT NULL,
    created     REAL NOT NULL
);
"""


class SqliteCache:
    """Thread-safe within a process (one connection + lock), process-safe via WAL + busy timeout."""

    def __init__(self, path: str | os.PathLike, dim: int = 2048):
        self.path = Path(path)
        self.dim = dim
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._pid: int | None = None

    def _connect(self) -> sqlite3.Connection:
        # Reopen after fork: sqlite connections must not cross process boundaries.
        if self._conn is not None and self._pid == os.getpid():
            return self._conn
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=60, check_same_thread=False, isolation_level=None)
        conn.execute("PRAGMA busy_timeout=60000")
        for attempt in range(10):
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute(_SCHEMA)
                break
            except sqlite3.OperationalError:
                if attempt == 9:
                    raise
                time.sleep(0.2 * (attempt + 1))
        self._conn, self._pid = conn, os.getpid()
        return conn

    def get_many(self, keys: Iterable[str]) -> dict[str, np.ndarray]:
        keys = list(dict.fromkeys(keys))
        out: dict[str, np.ndarray] = {}
        if not keys:
            return out
        with self._lock:
            conn = self._connect()
            for i in range(0, len(keys), 500):
                chunk = keys[i:i + 500]
                q = f"SELECT key, vec, dim FROM emb WHERE key IN ({','.join('?' * len(chunk))})"
                for k, blob, dim in conn.execute(q, chunk):
                    if dim == self.dim:
                        out[k] = from_f16_bytes(blob, self.dim)
        return out

    def put_many(self, rows: Iterable[tuple[str, str, str | None, np.ndarray, str]]) -> int:
        """rows: (key, model, instruction, vector, backend). Returns rows written."""
        now = time.time()
        data = [(k, m, ins or "", self.dim, to_f16_bytes(v), b, now) for k, m, ins, v, b in rows]
        if not data:
            return 0
        with self._lock:
            conn = self._connect()
            for attempt in range(10):
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    conn.executemany(
                        "INSERT OR REPLACE INTO emb (key, model, instruction, dim, vec, backend, created) "
                        "VALUES (?,?,?,?,?,?,?)", data)
                    conn.execute("COMMIT")
                    return len(data)
                except sqlite3.OperationalError:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.OperationalError:
                        pass
                    if attempt == 9:
                        raise
                    time.sleep(0.2 * (attempt + 1))
        return 0

    def put_raw_many(self, rows: Iterable[tuple[str, str, str, bytes, str]], *, replace: bool = False) -> int:
        """rows: (key, model, instruction, f16 bytes, backend). Used to import precomputed indexes."""
        now = time.time()
        data = [(k, m, ins or "", self.dim, blob, b, now) for k, m, ins, blob, b in rows]
        if not data:
            return 0
        verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.executemany(
                    f"{verb} INTO emb (key, model, instruction, dim, vec, backend, created) VALUES (?,?,?,?,?,?,?)",
                    data)
                conn.execute("COMMIT")
                return cur.rowcount if cur.rowcount is not None else len(data)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def stats(self) -> dict:
        with self._lock:
            conn = self._connect()
            rows = conn.execute(
                "SELECT model, backend, instruction, COUNT(*) FROM emb GROUP BY model, backend, instruction").fetchall()
        return {"rows": sum(r[3] for r in rows),
                "groups": [{"model": m, "backend": b, "instruction": i, "n": n} for m, b, i, n in rows]}

    def close(self) -> None:
        with self._lock:
            if self._conn is not None and self._pid == os.getpid():
                self._conn.close()
            self._conn = None


class MemoryCache:
    """Process-local cache with the same interface (used by the fake backend by default)."""

    def __init__(self, dim: int = 2048):
        self.dim = dim
        self._d: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def get_many(self, keys: Iterable[str]) -> dict[str, np.ndarray]:
        with self._lock:
            return {k: from_f16_bytes(self._d[k], self.dim) for k in keys if k in self._d}

    def put_many(self, rows) -> int:
        with self._lock:
            n = 0
            for k, _m, _i, v, _b in rows:
                self._d[k] = to_f16_bytes(v)
                n += 1
            return n

    def stats(self) -> dict:
        return {"rows": len(self._d), "groups": []}

    def close(self) -> None:
        pass


class NullCache(MemoryCache):
    def put_many(self, rows) -> int:
        return 0
