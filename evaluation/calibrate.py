"""Fit per-language accept / margin / abstain thresholds on the DEV set only.

Decision rule simulated (same as the engine): abstain when the top combined door score s1 < abstain.
  abstain : grid search, maximise accuracy-when-answered subject to coverage >= 90%
  margin  : top1-top2 gap below which the engine asks a clarifying question; grid search maximising
            accuracy of the items above the margin while keeping >= 75% of answered items above it
  accept  : lowest s1 at which answered accuracy reaches 90% (labels "high" confidence); falls back to the
            75th percentile of s1 if 90% is never reached
Languages with fewer than MIN_N dev items fall back to the global ("default") value.
"""
from __future__ import annotations

import time

import numpy as np

MIN_N = 30
COVERAGE_TARGET = 0.90


def _ok(it, door):
    return door is not None and (door == it["door"] or door in (it.get("accept") or []))


def _fit(rows: list[tuple[dict, dict]]) -> dict:
    s1 = np.array([p["s1"] for _, p in rows])
    gap = np.array([p["s1"] - p["s2"] for _, p in rows])
    ok = np.array([_ok(it, p["raw_top"][0]) for it, p in rows])
    n = len(rows)
    best = None
    for a in np.arange(0.10, 0.80, 0.005):
        ans = s1 >= a
        cov = ans.mean()
        if cov < COVERAGE_TARGET:
            break
        acc = ok[ans].mean() if ans.any() else 0.0
        if best is None or acc > best[1] + 1e-9:
            best = (float(a), float(acc), float(cov))
    abst, acc_ans, cov = best if best else (float(np.quantile(s1, 0.1)), float(ok.mean()), 1.0)
    ans = s1 >= abst
    bm = (0.0, float(ok[ans].mean()) if ans.any() else 0.0)
    for m in np.arange(0.0, 0.15, 0.0025):
        above = ans & (gap >= m)
        if above.sum() < 0.75 * ans.sum():
            break
        acc = ok[above].mean() if above.any() else 0.0
        if acc > bm[1] + 1e-9:
            bm = (float(m), float(acc))
    accept = None
    for t in np.sort(s1):
        sel = s1 >= t
        if sel.sum() >= max(5, 0.2 * n) and ok[sel].mean() >= 0.90:
            accept = float(t)
            break
    if accept is None:
        accept = float(np.quantile(s1, 0.75))
    accept = max(accept, abst)
    return {"accept": round(accept, 4), "margin": round(bm[0], 4), "abstain": round(abst, 4),
            "_fit": {"n": n, "coverage": round(cov, 4), "accuracy_when_answered": round(acc_ans, 4),
                     "forced_top1": round(float(ok.mean()), 4), "accuracy_above_margin": round(bm[1], 4)}}


def fit_thresholds(items: list[dict], preds: list[dict], meta: dict | None = None) -> dict:
    rows = [(it, p) for it, p in zip(items, preds) if "s1" in p]
    out = {"_meta": {"source": "evaluation/calibrate.py on data/eval/dev.jsonl (dev only, ai-drafted)",
                     "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "coverage_target": COVERAGE_TARGET,
                     "min_n_per_language": MIN_N, **(meta or {})}}
    if not rows:
        return out
    out["default"] = _fit(rows)
    langs = sorted({it["lang"] for it, _ in rows})
    for lang in langs:
        sub = [(it, p) for it, p in rows if it["lang"] == lang]
        if len(sub) >= MIN_N:
            out[lang] = _fit(sub)
    return out
