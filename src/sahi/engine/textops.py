"""Adaptor over ``sahi.text`` (rule-based text functions, docs/CONTRACTS.md section 3).

The engine calls text functions only through this object, so tests can swap in shims and a bug
in one rule never takes the whole analysis down (each call falls back to a safe default).
"""
from __future__ import annotations

import dataclasses
import logging
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger("sahi.engine")


@dataclass
class TextOps:
    normalize: Callable[[str], str]
    guess_language: Callable[..., Any]
    split_clauses: Callable[[str], list]
    extract_entities: Callable[[str], Any]
    mask_pii: Callable[[str], str]

    @classmethod
    def default(cls) -> "TextOps":
        from .. import text as T   # imported lazily: sahi.text is owned by another agent
        return cls(normalize=T.normalize, guess_language=T.guess_language, split_clauses=T.split_clauses,
                   extract_entities=T.extract_entities, mask_pii=T.mask_pii)

    # ---- safe wrappers -------------------------------------------------------------------------

    def safe_normalize(self, text: str) -> str:
        try:
            out = self.normalize(text)
            if isinstance(out, str) and out.strip():
                return out
        except Exception:  # noqa: BLE001
            log.exception("normalize failed; using NFC + whitespace collapse")
        return " ".join(unicodedata.normalize("NFC", text).split())

    def safe_lang(self, text: str, hint: str | None) -> dict:
        try:
            lg = self.guess_language(text, hint)
            d = to_plain(lg)
            if isinstance(d, dict) and d.get("lang"):
                return d
        except Exception:  # noqa: BLE001
            log.exception("guess_language failed")
        return {"lang": hint or "und", "confidence": 0.0, "script": "Other",
                "method": "hint" if hint else "default", "candidates": []}

    def safe_clauses(self, text: str) -> list[str]:
        try:
            out = self.split_clauses(text)
            return [c for c in (str(x).strip() for x in out or []) if c]
        except Exception:  # noqa: BLE001
            log.exception("split_clauses failed")
            return []

    def safe_entities(self, text: str) -> tuple[Any, dict]:
        try:
            ents = self.extract_entities(text)
        except Exception:  # noqa: BLE001
            log.exception("extract_entities failed")
            return None, {}
        d = to_plain(ents)
        if not isinstance(d, dict):
            d = {}
        keys_fn = getattr(ents, "keys", None)
        if callable(keys_fn) and not isinstance(ents, dict):
            try:
                d["keys"] = sorted(str(k) for k in keys_fn())
            except Exception:  # noqa: BLE001
                log.exception("Entities.keys() failed")
        return ents, d

    def safe_mask(self, text: str) -> str:
        try:
            out = self.mask_pii(text)
            if isinstance(out, str):
                return out
        except Exception:  # noqa: BLE001
            log.exception("mask_pii failed")
        return text


def to_plain(obj: Any) -> Any:
    """dataclass / tuple / set -> JSON-friendly dicts and lists."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, dict):
        return {str(k): to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_plain(v) for v in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted(to_plain(v) for v in obj)
    return obj


def field_of(obj: Any, name: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)
