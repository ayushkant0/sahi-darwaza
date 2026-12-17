"""ComplaintStore: sqlite (WAL) storage for submitted complaints plus an in-memory vector cache.

Privacy by construction:
- `complainant_ref` (phone, Aadhaar-like ID, email) is never stored, only a salted
  SHA-256 hash of its normalised form (salt from env SAHI_HASH_SALT).
- The masked text is stored next to the original so shared views never need the raw one.
- Every change (add, door override, status change) is written to an audit table.
All SQL is parameterised.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .config import STATUSES, LinkConfig, load_config
from .geo import resolve as resolve_place
from .keys import (entities_to_dict, extract_entities_any, features_for, keys_from_entities,
                   mask_any)

log = logging.getLogger("sahi.linking")

DIMS = 2048
SCHEMA_VERSION = 1
_DEV_SALT = "sahi-darwaza-dev-salt-change-me"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS complaints (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    id              TEXT NOT NULL UNIQUE,
    text            TEXT NOT NULL,
    text_masked     TEXT NOT NULL,
    lang            TEXT,
    door            TEXT,
    door_original   TEXT,
    doors_json      TEXT NOT NULL DEFAULT '[]',
    confidence      TEXT,
    score           REAL,
    abstain         INTEGER NOT NULL DEFAULT 0,
    urgency         INTEGER NOT NULL DEFAULT 0,
    sensitive       INTEGER NOT NULL DEFAULT 0,
    entities_json   TEXT NOT NULL DEFAULT '{}',
    features_json   TEXT NOT NULL DEFAULT '{}',
    vector          BLOB,
    dims            INTEGER,
    complainant_hash TEXT,
    location        TEXT,
    state           TEXT,
    district        TEXT,
    ts              TEXT NOT NULL,
    ts_epoch        REAL NOT NULL,
    status          TEXT NOT NULL DEFAULT 'new',
    overrides_json  TEXT NOT NULL DEFAULT '[]',
    synthetic       INTEGER NOT NULL DEFAULT 0,
    analysis_id     TEXT,
    meta_json       TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL,
    CHECK (status IN ('new','assigned','resolved','escalated'))
);
CREATE INDEX IF NOT EXISTS ix_c_hash ON complaints(complainant_hash);
CREATE INDEX IF NOT EXISTS ix_c_ts ON complaints(ts_epoch);
CREATE INDEX IF NOT EXISTS ix_c_door ON complaints(door, status);
CREATE TABLE IF NOT EXISTS entity_keys (
    key          TEXT NOT NULL,
    complaint_id TEXT NOT NULL,
    PRIMARY KEY (key, complaint_id)
);
CREATE INDEX IF NOT EXISTS ix_ek_cid ON entity_keys(complaint_id);
CREATE TABLE IF NOT EXISTS audit (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id TEXT NOT NULL,
    ts           TEXT NOT NULL,
    kind         TEXT NOT NULL,
    actor        TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_audit_cid ON audit(complaint_id);
"""

_COLS = ("seq, id, text, text_masked, lang, door, door_original, doors_json, confidence, score, abstain, "
         "urgency, sensitive, entities_json, features_json, dims, complainant_hash, location, state, "
         "district, ts, ts_epoch, status, overrides_json, synthetic, analysis_id, meta_json, created_at")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(ts: Any) -> datetime:
    """datetime (aware or naive local), ISO string, or epoch seconds -> aware UTC datetime."""
    if ts is None:
        return _utcnow()
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(float(ts), tz=timezone.utc)
    if isinstance(ts, str):
        s = ts.strip().replace("Z", "+00:00")
        ts = datetime.fromisoformat(s)
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.astimezone()          # naive = server local time
        return ts.astimezone(timezone.utc)
    raise TypeError(f"unsupported timestamp: {type(ts).__name__}")


def get_salt() -> str:
    return os.environ.get("SAHI_HASH_SALT") or _DEV_SALT


def normalise_ref(ref: str) -> str:
    """Phone-like refs collapse to their last 10 digits; anything else is case/space-folded."""
    s = str(ref).strip()
    from ._fallback import ascii_digits
    d = re.sub(r"\D", "", ascii_digits(s))
    if len(d) >= 10 and len(d) <= 13 and re.fullmatch(r"[+\d\s\-()]+", ascii_digits(s)):
        return "tel:" + d[-10:]
    return "id:" + re.sub(r"\s+", "", s.lower())


def hash_ref(ref: str | None, salt: str | None = None) -> str | None:
    if ref is None or not str(ref).strip():
        return None
    h = hashlib.sha256()
    h.update((salt or get_salt()).encode("utf-8"))
    h.update(b"\x00")
    h.update(normalise_ref(ref).encode("utf-8"))
    return h.hexdigest()


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str, separators=(",", ":"))


def _as_dict(result: Any) -> dict:
    if result is None:
        return {}
    if isinstance(result, dict):
        return result
    if hasattr(result, "model_dump"):
        return result.model_dump(mode="json")
    if hasattr(result, "__dataclass_fields__"):
        return asdict(result)
    return dict(result)


def _door_sensitive(door: str | None, result: dict) -> bool:
    """Sensitivity follows the door the complaint is filed under (doors.yaml `sensitive`), not every
    candidate the engine considered. Unrouted complaints keep the engine's flag."""
    if door:
        from .config import load_doors
        info = load_doors().get(door)
        return bool(info and info.sensitive)
    return bool(result.get("sensitive"))


@dataclass
class Complaint:
    seq: int
    id: str
    text: str
    text_masked: str
    lang: str | None
    door: str | None
    door_original: str | None
    doors: list
    confidence: str | None
    score: float | None
    abstain: bool
    urgency: int
    sensitive: bool
    entities: dict
    features: dict
    keys: list[str]
    dims: int | None
    complainant_hash: str | None
    location: str | None
    state: str | None
    district: str | None
    ts: datetime
    status: str
    overrides: list
    synthetic: bool
    analysis_id: str | None
    meta: dict
    created_at: str

    @property
    def low_confidence(self) -> bool:
        return bool(self.abstain) or self.door is None or self.confidence == "low"

    def to_dict(self, include_text: bool = True) -> dict:
        d = asdict(self)
        d["ts"] = self.ts.isoformat()
        d.pop("seq", None)
        if not include_text or self.sensitive:
            d.pop("text", None)
        d["complainant_hash"] = (self.complainant_hash or "")[:12] or None
        return d


class ComplaintStore:
    """Thread-safe sqlite store. One connection guarded by an RLock (FastAPI threadpool safe)."""

    def __init__(self, path: str | os.PathLike = "data/runtime/complaints.sqlite", *,
                 config: LinkConfig | None = None, salt: str | None = None):
        p = Path(path)
        if not p.is_absolute() and str(path) != ":memory:":
            p = Path(os.environ.get("SAHI_ROOT", ".")) / p
        if str(path) != ":memory:":
            p.parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path) if str(path) == ":memory:" else str(p)
        self.config = config or load_config()
        self._salt = salt
        if salt is None and not os.environ.get("SAHI_HASH_SALT"):
            log.warning("SAHI_HASH_SALT not set: using the development salt (fine for demos, not for production)")
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30.0, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            c = self._conn
            if self.path != ":memory:":
                c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA busy_timeout=30000")
            c.executescript(_SCHEMA)
            c.execute("INSERT OR IGNORE INTO meta(k, v) VALUES (?, ?)", ("schema_version", str(SCHEMA_VERSION)))
        self._local_writes = 0
        self._cache_dv: tuple | None = None
        self._ids: list[str] = []
        self._idx: dict[str, int] = {}
        self._mat = np.zeros((0, DIMS), dtype=np.float32)
        self._n = 0
        self._memo: dict[str, tuple[tuple, Any]] = {}

    # ------------------------------------------------------------------ basics
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def hash_ref(self, ref: str | None) -> str | None:
        return hash_ref(ref, self._salt)

    @property
    def version(self) -> tuple:
        """Changes whenever this or another connection commits; used to memoise link results."""
        with self._lock:
            dv = self._conn.execute("PRAGMA data_version").fetchone()[0]
            n = self._conn.execute("SELECT COALESCE(MAX(seq),0), COUNT(*) FROM complaints").fetchone()
            return (dv, self._local_writes, n[0], n[1])

    def memo(self, name: str, fn):
        """Cache an expensive whole-store computation until the store changes."""
        v = self.version
        hit = self._memo.get(name)
        if hit and hit[0] == v:
            return hit[1]
        val = fn()
        self._memo[name] = (v, val)
        return val

    def _write(self, sql: str, params: Iterable = ()) -> sqlite3.Cursor:
        cur = self._conn.execute(sql, tuple(params))
        self._local_writes += 1
        return cur

    def _audit(self, cid: str, kind: str, actor: str | None, payload: dict) -> None:
        self._write("INSERT INTO audit(complaint_id, ts, kind, actor, payload_json) VALUES (?,?,?,?,?)",
                    (cid, _utcnow().isoformat(), kind, actor, _dump(payload)))

    # ------------------------------------------------------------------ writes
    def add(self, text: str, result: Any = None, vector: np.ndarray | None = None,
            complainant_ref: str | None = None, location: str | None = None, ts: Any = None,
            status: str = "new", *, cid: str | None = None, synthetic: bool = False,
            lang: str | None = None, door: str | None = None, entities: Any = None,
            meta: dict | None = None, replace: bool = False, actor: str | None = "citizen") -> str:
        """Store one complaint. `result` is an AnalyzeResult (pydantic) or its dict; any field it
        lacks can be passed explicitly (lang, door, entities). Returns the complaint id."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a non-empty string")
        if len(text) > self.config.max_text_chars:
            raise ValueError(f"text longer than {self.config.max_text_chars} characters")
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        r = _as_dict(result)
        doors = list(r.get("doors") or [])
        top = doors[0] if doors else {}
        lang_v = lang
        if lang_v is None:
            lg = r.get("lang")
            lang_v = lg.get("lang") if isinstance(lg, dict) else (lg if isinstance(lg, str) else None)
        # An abstained complaint has no door (it waits in triage); its suggestions stay in doors_json.
        if door is not None:
            door_v = door
        elif r.get("abstain"):
            door_v = None
        else:
            door_v = top.get("door_id")
        ent = entities_to_dict(entities) if entities is not None else entities_to_dict(r.get("entities"))
        if not ent:
            ent = extract_entities_any(text)
        keys = sorted(keys_from_entities(ent))
        feats = features_for(text, ent, keys)
        masked = r.get("text_masked") or mask_any(text)
        urg = r.get("urgency") or {}
        urgency = int(urg.get("level", 0)) if isinstance(urg, dict) else int(urg or 0)
        vec_blob, dims = None, None
        if vector is not None:
            v = np.asarray(vector, dtype=np.float32).reshape(-1)
            if v.ndim != 1 or v.size == 0 or not np.all(np.isfinite(v)):
                raise ValueError("vector must be a finite 1-D array")
            nrm = float(np.linalg.norm(v))
            if nrm == 0:
                raise ValueError("vector must be non-zero")
            v = v / nrm
            vec_blob, dims = v.astype(np.float16).tobytes(), int(v.size)
        when = to_utc(ts)
        place = resolve_place(location)
        cid = cid or ("c_" + uuid.uuid4().hex[:16])
        if not re.fullmatch(r"[A-Za-z0-9_\-.:]{1,64}", cid):
            raise ValueError("bad complaint id")
        row = dict(
            id=cid, text=text, text_masked=masked, lang=lang_v, door=door_v, door_original=door_v,
            doors_json=_dump([{k: d.get(k) for k in ("door_id", "score", "confidence")} for d in doors[:3]]),
            confidence=top.get("confidence"), score=top.get("score"), abstain=int(bool(r.get("abstain"))),
            urgency=urgency, sensitive=int(_door_sensitive(door_v, r)), entities_json=_dump(ent),
            features_json=_dump(feats), vector=vec_blob, dims=dims,
            complainant_hash=self.hash_ref(complainant_ref), location=(location or None),
            state=place["state"], district=place["district"], ts=when.isoformat(), ts_epoch=when.timestamp(),
            status=status, overrides_json="[]", synthetic=int(bool(synthetic)), analysis_id=r.get("id"),
            meta_json=_dump(meta or {}), created_at=_utcnow().isoformat(),
        )
        cols = list(row)
        with self._lock:
            c = self._conn
            c.execute("BEGIN IMMEDIATE")
            try:
                if replace:
                    self._delete_ids([cid])
                self._write(f"INSERT INTO complaints({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                            [row[k] for k in cols])
                c.executemany("INSERT OR IGNORE INTO entity_keys(key, complaint_id) VALUES (?, ?)",
                              [(k, cid) for k in keys])
                self._audit(cid, "add", actor, {"door": door_v, "status": status, "synthetic": bool(synthetic)})
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
            if vec_blob is not None and self._cache_dv is not None:
                self._append_cache(cid, np.frombuffer(vec_blob, dtype=np.float16).astype(np.float32))
                self._cache_dv = self._dv_signature()
        return cid

    def override(self, cid: str, door_id: str, *, by: str = "officer", note: str | None = None) -> dict:
        """Officer correction of the door. Kept in history; the original engine door is preserved."""
        if not door_id or not re.fullmatch(r"[a-z0-9_]{2,64}", door_id):
            raise ValueError("bad door id")
        with self._lock:
            c = self._conn
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute("SELECT door, overrides_json FROM complaints WHERE id = ?", (cid,)).fetchone()
                if row is None:
                    c.execute("ROLLBACK")
                    raise KeyError(cid)
                hist = json.loads(row["overrides_json"] or "[]")
                ev = {"ts": _utcnow().isoformat(), "from": row["door"], "to": door_id, "by": by, "note": note}
                hist.append(ev)
                self._write("UPDATE complaints SET door = ?, overrides_json = ?, confidence = 'officer', sensitive = ? "
                            "WHERE id = ?", (door_id, _dump(hist), int(_door_sensitive(door_id, {})), cid))
                self._audit(cid, "override", by, ev)
                c.execute("COMMIT")
            except KeyError:
                raise
            except Exception:
                c.execute("ROLLBACK")
                raise
        return ev

    def set_status(self, cid: str, status: str, *, by: str = "officer", note: str | None = None) -> None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        with self._lock:
            c = self._conn
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute("SELECT status FROM complaints WHERE id = ?", (cid,)).fetchone()
                if row is None:
                    c.execute("ROLLBACK")
                    raise KeyError(cid)
                self._write("UPDATE complaints SET status = ? WHERE id = ?", (status, cid))
                self._audit(cid, "status", by, {"from": row["status"], "to": status, "note": note})
                c.execute("COMMIT")
            except KeyError:
                raise
            except Exception:
                c.execute("ROLLBACK")
                raise

    def _delete_ids(self, ids: list[str]) -> int:
        n = 0
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            qs = ",".join("?" * len(chunk))
            self._write(f"DELETE FROM entity_keys WHERE complaint_id IN ({qs})", chunk)
            self._write(f"DELETE FROM audit WHERE complaint_id IN ({qs})", chunk)
            n += self._write(f"DELETE FROM complaints WHERE id IN ({qs})", chunk).rowcount
        self._cache_dv = None
        return n

    def delete_synthetic(self) -> int:
        """Remove every synthetic (demo) row; real submissions are untouched."""
        with self._lock:
            ids = [r[0] for r in self._conn.execute("SELECT id FROM complaints WHERE synthetic = 1")]
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                n = self._delete_ids(ids)
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            return n

    # ------------------------------------------------------------------ reads
    def _row_to_complaint(self, r: sqlite3.Row, keys: list[str] | None = None) -> Complaint:
        return Complaint(
            seq=r["seq"], id=r["id"], text=r["text"], text_masked=r["text_masked"], lang=r["lang"],
            door=r["door"], door_original=r["door_original"], doors=json.loads(r["doors_json"] or "[]"),
            confidence=r["confidence"], score=r["score"], abstain=bool(r["abstain"]), urgency=r["urgency"],
            sensitive=bool(r["sensitive"]), entities=json.loads(r["entities_json"] or "{}"),
            features=json.loads(r["features_json"] or "{}"), keys=keys if keys is not None else [],
            dims=r["dims"], complainant_hash=r["complainant_hash"], location=r["location"], state=r["state"],
            district=r["district"], ts=datetime.fromisoformat(r["ts"]), status=r["status"],
            overrides=json.loads(r["overrides_json"] or "[]"), synthetic=bool(r["synthetic"]),
            analysis_id=r["analysis_id"], meta=json.loads(r["meta_json"] or "{}"), created_at=r["created_at"],
        )

    def get(self, cid: str) -> Complaint | None:
        with self._lock:
            r = self._conn.execute(f"SELECT {_COLS} FROM complaints WHERE id = ?", (cid,)).fetchone()
            if r is None:
                return None
            keys = [k[0] for k in self._conn.execute(
                "SELECT key FROM entity_keys WHERE complaint_id = ? ORDER BY key", (cid,))]
            return self._row_to_complaint(r, keys)

    def all(self, *, with_vectors_only: bool = False, since: Any = None, ids: Iterable[str] | None = None
            ) -> list[Complaint]:
        """Every complaint (oldest first) with its keys. For whole-store linking jobs."""
        where, params = [], []
        if with_vectors_only:
            where.append("vector IS NOT NULL")
        if since is not None:
            where.append("ts_epoch >= ?")
            params.append(to_utc(since).timestamp())
        if ids is not None:
            ids = list(ids)
            if not ids:
                return []
            where.append(f"id IN ({','.join('?' * len(ids))})")
            params.extend(ids)
        sql = f"SELECT {_COLS} FROM complaints" + (" WHERE " + " AND ".join(where) if where else "") + \
            " ORDER BY ts_epoch, seq"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            keymap: dict[str, list[str]] = {}
            for k, cid in self._conn.execute("SELECT key, complaint_id FROM entity_keys ORDER BY key"):
                keymap.setdefault(cid, []).append(k)
        return [self._row_to_complaint(r, keymap.get(r["id"], [])) for r in rows]

    def list(self, *, door: str | None = None, status: str | None = None, synthetic: bool | None = None,
             since: Any = None, limit: int = 100, offset: int = 0, order: str = "urgency") -> list[Complaint]:
        """Inbox listing. order: "urgency" (urgency desc, newest first) or "ts" (newest first)."""
        where, params = [], []
        if door is not None:
            where.append("door = ?")
            params.append(door)
        if status is not None:
            if status not in STATUSES:
                raise ValueError("bad status")
            where.append("status = ?")
            params.append(status)
        if synthetic is not None:
            where.append("synthetic = ?")
            params.append(int(bool(synthetic)))
        if since is not None:
            where.append("ts_epoch >= ?")
            params.append(to_utc(since).timestamp())
        order_sql = "urgency DESC, ts_epoch DESC" if order == "urgency" else "ts_epoch DESC"
        limit = max(1, min(int(limit), 1000))
        offset = max(0, int(offset))
        sql = f"SELECT {_COLS} FROM complaints" + (" WHERE " + " AND ".join(where) if where else "") + \
            f" ORDER BY {order_sql} LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, [*params, limit, offset]).fetchall()
            out = []
            for r in rows:
                keys = [k[0] for k in self._conn.execute(
                    "SELECT key FROM entity_keys WHERE complaint_id = ? ORDER BY key", (r["id"],))]
                out.append(self._row_to_complaint(r, keys))
        return out

    def count(self, *, door: str | None = None, status: str | None = None, synthetic: bool | None = None) -> int:
        where, params = [], []
        for col, val in (("door", door), ("status", status)):
            if val is not None:
                where.append(f"{col} = ?")
                params.append(val)
        if synthetic is not None:
            where.append("synthetic = ?")
            params.append(int(bool(synthetic)))
        sql = "SELECT COUNT(*) FROM complaints" + (" WHERE " + " AND ".join(where) if where else "")
        with self._lock:
            return int(self._conn.execute(sql, params).fetchone()[0])

    def ids_for_complainant(self, complainant_hash: str) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT id FROM complaints WHERE complainant_hash = ? ORDER BY ts_epoch, seq", (complainant_hash,))]

    def ids_in_window(self, start: datetime, end: datetime) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT id FROM complaints WHERE ts_epoch BETWEEN ? AND ? ORDER BY ts_epoch, seq",
                (to_utc(start).timestamp(), to_utc(end).timestamp()))]

    def ids_with_key(self, key: str) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT complaint_id FROM entity_keys WHERE key = ?", (key,))]

    def key_df(self) -> dict[str, int]:
        with self._lock:
            return {k: n for k, n in self._conn.execute(
                "SELECT key, COUNT(*) FROM entity_keys GROUP BY key")}

    def history(self, cid: str) -> list[dict]:
        with self._lock:
            return [{"ts": r["ts"], "kind": r["kind"], "actor": r["actor"], **json.loads(r["payload_json"] or "{}")}
                    for r in self._conn.execute(
                        "SELECT ts, kind, actor, payload_json FROM audit WHERE complaint_id = ? ORDER BY id", (cid,))]

    # ------------------------------------------------------------------ vectors
    def _dv_signature(self) -> tuple:
        dv = self._conn.execute("PRAGMA data_version").fetchone()[0]
        n = self._conn.execute("SELECT COUNT(*), COALESCE(MAX(seq),0) FROM complaints WHERE vector IS NOT NULL"
                               ).fetchone()
        return (dv, n[0], n[1])

    def _append_cache(self, cid: str, v: np.ndarray) -> None:
        if v.shape[0] != self._mat.shape[1]:
            self._cache_dv = None                 # dimension change: rebuild lazily
            return
        if self._n >= self._mat.shape[0]:
            grow = max(64, self._mat.shape[0])
            self._mat = np.vstack([self._mat, np.zeros((grow, self._mat.shape[1]), dtype=np.float32)])
        self._mat[self._n] = v
        self._idx[cid] = self._n
        self._ids.append(cid)
        self._n += 1

    def _reload_cache(self) -> None:
        rows = self._conn.execute(
            "SELECT id, vector, dims FROM complaints WHERE vector IS NOT NULL ORDER BY seq").fetchall()
        dims = rows[0]["dims"] if rows else DIMS
        mat = np.zeros((max(len(rows), 1), dims), dtype=np.float32)
        ids: list[str] = []
        for i, r in enumerate(rows):
            v = np.frombuffer(r["vector"], dtype=np.float16)
            if v.size != dims:
                continue                           # skip malformed / mixed-dimension rows
            mat[len(ids)] = v.astype(np.float32)
            ids.append(r["id"])
        self._mat, self._ids = mat, ids
        self._idx = {c: i for i, c in enumerate(ids)}
        self._n = len(ids)
        self._cache_dv = self._dv_signature()

    def matrix(self) -> tuple[list[str], np.ndarray]:
        """(ids, float32 matrix of unit rows). Reloaded only when the database changed."""
        with self._lock:
            sig = self._dv_signature()
            if self._cache_dv != sig:
                self._reload_cache()
            return list(self._ids), self._mat[: self._n]

    def vectors_for(self, ids: Iterable[str]) -> tuple[list[str], np.ndarray]:
        """Rows for the given ids (ids without a vector are dropped, order kept)."""
        all_ids, mat = self.matrix()
        with self._lock:
            idx = self._idx
            keep = [i for i in ids if i in idx]
            if not keep:
                return [], np.zeros((0, mat.shape[1] if mat.size else DIMS), dtype=np.float32)
            return keep, mat[[idx[i] for i in keep]]

    def vector(self, cid: str) -> np.ndarray | None:
        ids, m = self.vectors_for([cid])
        return m[0] if ids else None
