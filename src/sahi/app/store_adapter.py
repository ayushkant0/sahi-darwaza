"""Adapter from the real sahi.linking ComplaintStore + linking functions to the app's store interface.

App-side interface (same as MockStoreAdapter):
  add(text, result, vector, complainant_ref, location, ts, status) -> cid
  get(cid) -> dict | None      all() -> list[dict]      version() -> hashable
  set_status(cid, status)      set_door(cid, door_id)
  repeats(cid) duplicates(cid) campaigns() unmatched() radar(weeks)
Rows are dicts with at least: id, ts, text_masked, lang, door_id, urgency, status, sensitive, escalate,
entities, result (AnalyzeResult dict), location, synthetic.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .adapters import to_dict

log = logging.getLogger("sahi.app")


def _call(obj, names: tuple[str, ...], *args, **kw):
    for n in names:
        fn = getattr(obj, n, None)
        if callable(fn):
            return fn(*args, **kw)
    raise AttributeError(f"store has none of {names}")


class RealStoreAdapter:
    is_mock = False

    def __init__(self, store):
        self.s = store
        import sahi.linking as L  # type: ignore
        self.L = L
        self._lock = threading.Lock()
        self._camp_cache: tuple[Any, list] | None = None
        self._unm_cache: tuple[Any, list] | None = None
        self._ver_local = 0

    # -- normalisation -------------------------------------------------------------------------
    def _row(self, r) -> dict | None:
        if r is None:
            return None
        d = to_dict(r)
        if not isinstance(d, dict):
            return None
        res = d.get("result") or d.get("analysis") or {}
        if isinstance(res, str):
            import json
            try:
                res = json.loads(res)
            except ValueError:
                res = {}
        d["result"] = res
        d.setdefault("id", d.get("cid") or d.get("complaint_id"))
        d.setdefault("ts", d.get("created_at") or d.get("created"))
        d.setdefault("text_masked", res.get("text_masked") or "")
        lang = d.get("lang") or res.get("lang")
        d["lang"] = lang.get("lang") if isinstance(lang, dict) else lang
        if "door_id" not in d:
            d["door_id"] = d.get("door")
            if d["door_id"] is None and res and not res.get("abstain"):
                ds = res.get("doors") or []
                d["door_id"] = ds[0].get("door_id") if ds else None
        if "urgency" not in d or isinstance(d.get("urgency"), dict):
            u = d.get("urgency") if isinstance(d.get("urgency"), dict) else res.get("urgency") or {}
            d["urgency"] = int((u or {}).get("level", 0) or 0)
        d.setdefault("status", "new")
        d.setdefault("sensitive", bool(res.get("sensitive")))
        d.setdefault("escalate", bool(d.get("escalate_above_station") or res.get("escalate_above_station")))
        d.setdefault("entities", res.get("entities") or {})
        d.pop("text", None)  # the app only ever shows text_masked
        return d

    # -- interface -----------------------------------------------------------------------------
    def add(self, text, result, vector, complainant_ref=None, location=None, ts=None, status="new") -> str:
        cid = self.s.add(text, result, vector, complainant_ref=complainant_ref, location=location, ts=ts, status=status)
        self._bump()
        return str(cid)

    def _bump(self):
        with self._lock:
            self._ver_local += 1
            self._camp_cache = None
            self._unm_cache = None

    def get(self, cid):
        d = self._row(_call(self.s, ("get", "get_complaint"), cid))
        if d is not None and callable(getattr(self.s, "vector", None)):
            try:
                d["vector"] = self.s.vector(cid)  # for the officer meaning bridge (no model call)
            except Exception:
                d["vector"] = None
        return d

    def all(self) -> list[dict]:
        rows = _call(self.s, ("all", "list_complaints", "iter_all"))
        return [x for x in (self._row(r) for r in rows) if x]

    def version(self):
        v = getattr(self.s, "version", None)
        if v is not None and not callable(v):
            return (v, self._ver_local)
        for n in ("version", "count", "__len__"):
            fn = getattr(self.s, n, None)
            if callable(fn):
                try:
                    return (fn(), self._ver_local)
                except Exception:
                    break
        return (time.time() // 5, self._ver_local)

    def set_status(self, cid, status):
        _call(self.s, ("set_status", "update_status"), cid, status, by="desk")
        self._bump()

    def set_door(self, cid, door_id):
        _call(self.s, ("override", "set_door", "override_door"), cid, door_id, by="desk")
        self._bump()

    def repeats(self, cid):
        return [to_dict(x) for x in self.L.find_repeats(self.s, cid)]

    def link_info(self, cid):
        fn = getattr(self.L, "link_info", None)
        return to_dict(fn(self.s, cid)) if callable(fn) else None

    def duplicates(self, cid):
        return [to_dict(x) for x in self.L.find_duplicates(self.s, cid)]

    def campaigns(self):
        v = self.version()
        if self._camp_cache and self._camp_cache[0] == v:
            return self._camp_cache[1]
        out = [to_dict(x) for x in self.L.link_campaigns(self.s)]
        self._camp_cache = (v, out)
        return out

    def unmatched(self):
        v = self.version()
        if self._unm_cache and self._unm_cache[0] == v:
            return self._unm_cache[1]
        out = [to_dict(x) for x in self.L.discover_unmatched(self.s)]
        self._unm_cache = (v, out)
        return out

    def radar(self, weeks=8):
        return to_dict(self.L.radar(self.s, weeks=weeks))
