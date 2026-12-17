"""Non-embedding baselines: majority class, BM25 over the door views, keyword rules.

BM25 (rank_bm25.BM25Okapi) is a lexical scoring formula, not a model. It sees the
exact same door views the engine embeds (mandates + example complaints), so the
comparison isolates what Param 2's meaning-matching adds over word overlap.
"""
from __future__ import annotations

import json
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import regex
import yaml

from .common import EVAL_DIR, PACK_DIR, read_jsonl, tokens


# ------------------------------------------------------------------ door views

def load_views(pack_dir: Path = PACK_DIR, *, mandates: bool = True, examples: bool = True,
               counters: bool = True) -> list[tuple[str, str, str]]:
    """[(door_id, view_kind, text)] from the knowledge pack (no learned/officer examples)."""
    pack_dir = Path(pack_dir)
    views: list[tuple[str, str, str]] = []
    doors_y = pack_dir / "doors.yaml"
    door_ids: list[str] = []
    if doors_y.exists():
        d = yaml.safe_load(doors_y.read_text(encoding="utf-8")) or {}
        for door in d.get("doors", []):
            door_ids.append(door["id"])
            if mandates:
                for lang, txt in (door.get("mandate") or {}).items():
                    if isinstance(txt, str) and txt.strip():
                        views.append((door["id"], f"mandate:{lang}", txt))
    for ex in read_jsonl(pack_dir / "examples.jsonl"):
        kind = ex.get("kind", "positive")
        if kind == "positive" and examples:
            views.append((ex["door"], "example", ex["text"]))
        elif kind == "counter" and counters and ex.get("belongs_to"):
            views.append((ex["belongs_to"], "counter", ex["text"]))
    return views


def _pred(scores: dict[str, float], t0: float) -> dict:
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    ranked = [(d, s) for d, s in ranked if s > 0]
    top = [d for d, _ in ranked[:3]]
    sc = [round(float(s), 4) for _, s in ranked[:3]]
    conf = (sc[0] - (sc[1] if len(sc) > 1 else 0.0)) if sc else 0.0
    return {"top": top, "scores": sc, "abstain": not top, "clarify": None, "crisis": [],
            "confidence": conf, "latency_ms": round((time.perf_counter() - t0) * 1000, 2), "model_calls": 0}


# ------------------------------------------------------------------ majority

class MajorityRouter:
    name = "majority"

    def __init__(self, labels: list[str]):
        c = Counter(labels)
        self.door = c.most_common(1)[0][0] if c else "local_police"

    def predict(self, text: str) -> dict:
        t0 = time.perf_counter()
        return _pred({self.door: 1.0}, t0)


# ------------------------------------------------------------------ BM25

class BM25Router:
    """BM25 over door views. mode="max": each view is a document, a door scores its best view.
    mode="concat": one document per door (all its views joined)."""

    def __init__(self, views: list[tuple[str, str, str]], mode: str = "max", k1: float = 1.5, b: float = 0.75):
        from rank_bm25 import BM25Okapi

        self.mode = mode
        self.name = f"bm25_{mode}"
        if mode == "concat":
            by: dict[str, list[str]] = defaultdict(list)
            for door, _, t in views:
                by[door].append(t)
            self.doc_doors = list(by)
            docs = [tokens(" ".join(by[d])) for d in self.doc_doors]
        else:
            self.doc_doors = [d for d, _, _ in views]
            docs = [tokens(t) for _, _, t in views]
        docs = [d if d else ["<empty>"] for d in docs]
        self.bm25 = BM25Okapi(docs, k1=k1, b=b)

    def predict(self, text: str) -> dict:
        t0 = time.perf_counter()
        q = tokens(text)
        scores: dict[str, float] = defaultdict(float)
        if q:
            raw = self.bm25.get_scores(q)
            for door, s in zip(self.doc_doors, raw):
                if s > scores[door]:
                    scores[door] = float(s)
        return _pred(dict(scores), t0)


# ------------------------------------------------------------------ keyword rules

_INDIC = regex.compile(r"[ऀ-෿]")


class KeywordRouter:
    name = "keyword_rules"

    def __init__(self, path: Path = EVAL_DIR / "keyword_rules.yaml"):
        spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        self.rules: list[tuple[str, regex.Pattern]] = []
        for door, langs in spec["doors"].items():
            for _lang, kws in (langs or {}).items():
                for kw in kws or []:
                    kw = unicodedata.normalize("NFC", str(kw)).casefold()
                    if _INDIC.search(kw):
                        pat = regex.compile(regex.escape(kw))
                    else:
                        pat = regex.compile(r"(?<![\p{L}\p{N}])" + regex.escape(kw))
                    self.rules.append((door, pat))

    def predict(self, text: str) -> dict:
        t0 = time.perf_counter()
        t = unicodedata.normalize("NFC", text or "").casefold()
        hits: dict[str, set] = defaultdict(set)
        for door, pat in self.rules:
            if pat.search(t):
                hits[door].add(pat.pattern)
        scores = {d: float(len(v)) for d, v in hits.items()}
        return _pred(scores, t0)
