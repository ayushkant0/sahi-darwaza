"""Adapters between the web app and the engine / complaint store.

The app talks only to these two small interfaces, so the real modules (sahi.engine, sahi.linking)
and the MOCK stand-ins (sahi.app.mock) are interchangeable. The app itself never calls a model:
the only model call is inside Engine.analyze / Engine.add_example (through sahi.embed).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("sahi.app")

_VECTOR_KEYS = ("vector", "query_vector", "vec", "embedding")


def to_dict(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump(mode="json", exclude=set(_VECTOR_KEYS) & set(getattr(obj, "model_fields", {}) or {}))
        except TypeError:
            return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items() if k not in _VECTOR_KEYS}
    if isinstance(obj, (list, tuple)):
        return [to_dict(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__dataclass_fields__"):
        return {k: to_dict(getattr(obj, k)) for k in obj.__dataclass_fields__}
    try:
        import numpy as np  # noqa: WPS433
        if isinstance(obj, np.generic):
            return obj.item()
        if isinstance(obj, np.ndarray):
            return None  # never send vectors to the browser
    except ImportError:  # pragma: no cover
        pass
    return str(obj)


class EngineAdapter:
    def __init__(self, engine: Any, *, is_mock: bool, note: str = ""):
        self.engine = engine
        self.is_mock = is_mock
        self.note = note
        self._req_cls = None
        if not is_mock:
            try:
                from sahi.engine.schema import AnalyzeRequest  # type: ignore
                self._req_cls = AnalyzeRequest
            except Exception:  # pragma: no cover - depends on engine module
                try:
                    from sahi.engine import AnalyzeRequest  # type: ignore
                    self._req_cls = AnalyzeRequest
                except Exception:
                    self._req_cls = None

    @property
    def model_id(self) -> str:
        if self.is_mock:
            return "mock (no model)"
        c = getattr(self.engine, "client", None)
        return getattr(c, "model_id", None) or "param2-embedding"

    @property
    def backend(self) -> str:
        if self.is_mock:
            return "mock"
        c = getattr(self.engine, "client", None)
        return getattr(c, "backend", None) or "unknown"

    def analyze(self, payload: dict) -> tuple[dict, Any]:
        req = self._req_cls(**payload) if self._req_cls is not None else payload
        vector = None
        awv = getattr(self.engine, "analyze_with_vector", None)
        if callable(awv):
            res, vector = awv(req)
        else:
            res = self.engine.analyze(req)
        for k in (() if vector is not None else _VECTOR_KEYS):
            v = res.get(k) if isinstance(res, dict) else getattr(res, k, None)
            if v is not None:
                vector = v
                break
        d = to_dict(res)
        if vector is None and isinstance(d, dict):
            for meth in ("vector_for", "last_vector", "get_vector"):
                fn = getattr(self.engine, meth, None)
                if callable(fn):
                    try:
                        vector = fn(d.get("id"))
                    except Exception:  # pragma: no cover
                        vector = None
                    if vector is not None:
                        break
        return d, vector

    def add_example(self, door_id: str, text: str, lang: str) -> Any:
        fn = getattr(self.engine, "add_example", None)
        if not callable(fn):
            return None
        return fn(door_id, text, lang, source="officer")

    def nearest_examples(self, *, text: str, vector: Any, lang: str, k: int = 3, door_id: str | None = None) -> list[dict] | None:
        """Officer meaning bridge: nearest pack examples in the officer's language, if the engine offers it.
        Must not cause a new model call (uses the stored vector)."""
        for meth in ("nearest_examples", "examples_near"):
            fn = getattr(self.engine, meth, None)
            if callable(fn):
                try:
                    out = fn(vector, lang, k=k, door_id=door_id, fallback_langs=("en",) if lang != "en" else ("hi",)) if vector is not None else None
                except TypeError:
                    try:
                        out = fn(text, lang, k=k, door_id=door_id) if self.is_mock else None
                    except Exception:
                        out = None
                except Exception as e:  # pragma: no cover
                    log.warning("nearest_examples failed: %s", type(e).__name__)
                    out = None
                if out:
                    return [to_dict(x) for x in out]
        return None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_ts(ts: Any) -> datetime | None:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if isinstance(ts, str) and ts:
        try:
            d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


class MockStoreAdapter:
    """Wraps sahi.app.mock.MockStore (same method names the app uses)."""

    is_mock = True

    def __init__(self, store):
        self.s = store

    def add(self, text, result, vector, complainant_ref=None, location=None, ts=None, status="new") -> str:
        return self.s.add(text, result, vector, complainant_ref=complainant_ref, location=location, ts=ts, status=status)

    def get(self, cid):
        return self.s.get(cid)

    def all(self) -> list[dict]:
        return self.s.list()

    def set_status(self, cid, status):
        self.s.set_status(cid, status)

    def set_door(self, cid, door_id):
        self.s.set_door(cid, door_id)

    def repeats(self, cid):
        return self.s.repeats(cid)

    def duplicates(self, cid):
        return self.s.duplicates(cid)

    def campaigns(self):
        return self.s.campaigns()

    def unmatched(self):
        return self.s.unmatched()

    def radar(self, weeks=8):
        return self.s.radar(weeks)

    def version(self) -> int:
        return len(self.s.items)
