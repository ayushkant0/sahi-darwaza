"""Run the real Engine on a test set and turn each AnalyzeResult into a flat prediction dict.

Officer-learned examples are switched off (use_learned=False) so nothing typed into the
demo can leak test sentences into the index.
"""
from __future__ import annotations

import time

import numpy as np

from .common import PACK_DIR


def load_engine(client, config=None):
    from sahi.engine import Engine, EngineConfig

    cfg = (config or EngineConfig()).replace(use_learned=False)
    return Engine.load(pack_dir=str(PACK_DIR), client=client, config=cfg, learned_path=None)


def _lang_hint(item: dict, use_hint: bool):
    return item.get("lang") if use_hint and item.get("lang") in ("hi", "en", "hi-Latn") else None


def predict(eng, items: list[dict], *, use_hint: bool = False, simulate_clarify: bool = True) -> tuple[list[dict], np.ndarray]:
    """-> (predictions, full-text query vectors (n, 2048))."""
    from sahi.engine import AnalyzeRequest

    preds, vecs = [], []
    for it in items:
        t0 = time.perf_counter()
        res, vec = eng.analyze_with_vector(AnalyzeRequest(text=it["text"][:5000], lang_hint=_lang_hint(it, use_hint)))
        lat = (time.perf_counter() - t0) * 1000
        doors = [d.door_id for d in res.doors]
        if res.abstain and res.abstain_reason == "not_a_complaint" and not doors:
            doors = ["not_a_complaint"]   # the product says "this is not a complaint"
        p = {
            "top": doors, "scores": [round(float(d.score), 4) for d in res.doors],
            "abstain": bool(res.abstain), "abstain_reason": res.abstain_reason,
            "clarify": list(res.clarify.pair) if res.clarify else None,
            "crisis": [c.category for c in res.crisis], "lang_pred": (res.lang or {}).get("lang"),
            "latency_ms": round(lat, 1), "model_calls": int(res.model_calls or 0),
            "confidence": float(res.doors[0].score) if res.doors else 0.0,
        }
        if vec is not None:
            r = eng.score_vectors(vec)[0]
            order = np.argsort(-r)
            p["raw_top"] = [eng.door_ids[int(j)] for j in order[:3]]
            p["s1"], p["s2"] = float(r[order[0]]), float(r[order[1]])
            vecs.append(np.asarray(vec, np.float32).reshape(-1))
        else:
            vecs.append(np.zeros(2048, np.float32))
        if simulate_clarify and p["clarify"]:
            pair = p["clarify"]
            ans = it["door"] if it["door"] in pair else None
            res2 = eng.analyze(AnalyzeRequest(text=it["text"][:5000], lang_hint=_lang_hint(it, use_hint),
                                              clarify_answer={"pair": pair, "door": ans}))
            p["after_clarify"] = res2.doors[0].door_id if res2.doors else None
        preds.append(p)
    return preds, np.stack(vecs) if vecs else np.zeros((0, 2048), np.float32)


def forced_from_scores(eng, S: np.ndarray) -> list[dict]:
    """Forced top-3 straight from combined door scores (ablation sweeps; no decision rules)."""
    out = []
    for r in S:
        order = np.argsort(-r)[:3]
        out.append({"top": [eng.door_ids[int(j)] for j in order], "scores": [float(r[j]) for j in order],
                    "abstain": False, "clarify": None, "crisis": [], "confidence": float(r[order[0]]),
                    "model_calls": 0})
    return out
