"""Metrics for routing, abstention, crisis safety and linking. Pure Python + numpy.

A *prediction* is a dict produced by ``evaluation.routing.predict`` (or a baseline):
    {"top": [door ids, best first, up to 3], "scores": [floats], "abstain": bool,
     "clarify": [a, b] | None, "crisis": [category ids], "latency_ms": float, "model_calls": int}
An *item* is a test row: {"id", "text", "lang", "door", "accept": [extra acceptable doors]?, "crisis": bool?}
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

import numpy as np
import yaml

from .common import EVAL_DIR

ABSTAIN = "__abstain__"
CRISIS_DOORS = {"mental_health_crisis"}


# ------------------------------------------------------------------ cost matrix

class CostMatrix:
    def __init__(self, spec: dict):
        self.spec = spec
        self.severe_at = int(spec.get("severe_at", 3))
        self.default = int(spec.get("default_cost", 2))
        self.groups: dict[str, set[str]] = {k: set(v or []) for k, v in (spec.get("groups") or {}).items()}
        self.rules = spec.get("rules") or []

    @classmethod
    def load(cls, path: str | Path = EVAL_DIR / "cost_matrix.yaml") -> "CostMatrix":
        return cls(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    def _members(self, names: Iterable[str]) -> set[str]:
        out: set[str] = set()
        for n in names:
            out |= self.groups.get(n, {n})
        return out

    def cost(self, gold: str, pred: str | None) -> int:
        pred = pred or ABSTAIN
        if pred == gold:
            return 0
        for r in self.rules:
            if gold in self._members(r["gold"]) and pred in self._members(r["pred"]):
                return int(r["cost"])
        return self.default

    def why(self, gold: str, pred: str | None) -> str:
        pred = pred or ABSTAIN
        for r in self.rules:
            if gold in self._members(r["gold"]) and pred in self._members(r["pred"]):
                return r.get("why", "")
        return "default"


# ------------------------------------------------------------------ helpers

def gold_set(item: dict) -> set[str]:
    s = {item["door"]}
    s |= set(item.get("accept") or [])
    return s


def is_correct(item: dict, door: str | None) -> bool:
    return door is not None and door in gold_set(item)


def decision(pred: dict) -> str | None:
    """The door the citizen is actually sent to (None if the engine abstained)."""
    if pred.get("abstain"):
        return None
    top = pred.get("top") or []
    return top[0] if top else None


def decision_correct(item: dict, pred: dict) -> bool:
    d = decision(pred)
    if d is None:
        # abstaining on a non-complaint is the right behaviour
        return item["door"] == "not_a_complaint"
    return d in gold_set(item)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "tp": tp, "fp": fp, "fn": fn}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion (honest error bars on small sets)."""
    if n == 0:
        return (0.0, 0.0)
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (round(max(0.0, c - h), 4), round(min(1.0, c + h), 4))


def macro_f1(golds: list[str], preds: list[str | None], labels: list[str] | None = None) -> float:
    labels = labels or sorted(set(golds))
    f1s = []
    for lab in labels:
        tp = sum(1 for g, p in zip(golds, preds) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(golds, preds) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(golds, preds) if g == lab and p != lab)
        f1s.append(prf(tp, fp, fn)["f1"])
    return round(float(np.mean(f1s)), 4) if f1s else 0.0


def _pct(xs: list[float], q: float) -> float | None:
    return round(float(np.percentile(xs, q)), 1) if xs else None


# ------------------------------------------------------------------ routing

def routing_metrics(items: list[dict], preds: list[dict], cost: CostMatrix | None = None,
                    with_tables: bool = True) -> dict:
    """All routing metrics for one system on one set."""
    assert len(items) == len(preds)
    n = len(items)
    if n == 0:
        return {"n": 0}
    cost = cost or CostMatrix.load()
    top1_ok = top3_ok = answered = answered_ok = dec_ok = 0
    severe = 0
    severe_rescued = 0
    costs = []
    golds, top1s = [], []
    confusions: Counter = Counter()
    severe_cases = []
    for it, p in zip(items, preds):
        top = p.get("top") or []
        t1 = top[0] if top else None
        golds.append(it["door"])
        # macro-F1 uses the forced top-1; when an alternative label is acceptable, count it as the gold label
        top1s.append(it["door"] if is_correct(it, t1) else t1)
        if is_correct(it, t1):
            top1_ok += 1
        elif t1 is not None:
            confusions[(it["door"], t1)] += 1
        if any(is_correct(it, d) for d in top[:3]):
            top3_ok += 1
        d = decision(p)
        if d is not None:
            answered += 1
            if is_correct(it, d):
                answered_ok += 1
        if decision_correct(it, p):
            dec_ok += 1
        c = 0 if decision_correct(it, p) else cost.cost(it["door"], d)
        costs.append(c)
        if c >= cost.severe_at:
            severe += 1
            rescued = bool(p.get("crisis"))
            severe_rescued += int(rescued)
            severe_cases.append({"id": it.get("id"), "gold": it["door"], "pred": d or ABSTAIN,
                                 "crisis_banner": rescued, "why": cost.why(it["door"], d)})
    out = {
        "n": n,
        "top1_accuracy": round(top1_ok / n, 4),
        "top1_ci95": wilson(top1_ok, n),
        "top3_accuracy": round(top3_ok / n, 4),
        "macro_f1": macro_f1(golds, top1s),
        "decision_accuracy": round(dec_ok / n, 4),
        "coverage": round(answered / n, 4),
        "abstain_rate": round(1 - answered / n, 4),
        "accuracy_when_answered": round(answered_ok / answered, 4) if answered else None,
        "severe_misroute_rate": round(severe / n, 4),
        "severe_misroutes": severe,
        "severe_with_crisis_banner": severe_rescued,
        "mean_cost": round(float(np.mean(costs)), 4),
        "severe_cases": severe_cases[:50],
    }
    # clarify
    clar = [(it, p) for it, p in zip(items, preds) if p.get("clarify")]
    out["clarify_rate"] = round(len(clar) / n, 4)
    after = [p.get("after_clarify") for _, p in clar if p.get("after_clarify") is not None]
    if after:
        ok = sum(1 for (it, p) in clar if p.get("after_clarify") is not None and is_correct(it, p["after_clarify"]))
        out["accuracy_after_clarify"] = round(ok / len(after), 4)
        out["clarify_pair_contains_gold"] = round(
            sum(1 for it, p in clar if it["door"] in (p.get("clarify") or [])) / len(clar), 4)
        # end-to-end top-1 if every clarify question is answered correctly
        e2e = 0
        for it, p in zip(items, preds):
            d = p.get("after_clarify") if p.get("clarify") and p.get("after_clarify") is not None else (p.get("top") or [None])[0]
            e2e += int(is_correct(it, d))
        out["top1_with_clarify"] = round(e2e / n, 4)
    # latency / calls
    lat = [p["latency_ms"] for p in preds if p.get("latency_ms") is not None]
    out["latency_ms"] = {"mean": round(float(np.mean(lat)), 1) if lat else None, "p50": _pct(lat, 50), "p95": _pct(lat, 95)}
    calls = [p.get("model_calls") or 0 for p in preds]
    out["model_calls_total"] = int(sum(calls))
    out["model_calls_per_query"] = round(float(np.mean(calls)), 3)
    out["top_confusions"] = [{"gold": g, "pred": pr, "count": c} for (g, pr), c in confusions.most_common(15)]
    if with_tables:
        out["per_door"] = per_door_table(items, preds)
        out["per_language"] = per_group(items, preds, "lang", cost)
        out["coverage_curve"] = coverage_curve(items, preds)
    return out


def per_group(items: list[dict], preds: list[dict], key: str, cost: CostMatrix) -> dict:
    groups: dict[str, list[int]] = defaultdict(list)
    for i, it in enumerate(items):
        groups[str(it.get(key) or "?")].append(i)
    return {g: routing_metrics([items[i] for i in idx], [preds[i] for i in idx], cost, with_tables=False)
            for g, idx in sorted(groups.items())}


def per_door_table(items: list[dict], preds: list[dict]) -> dict:
    doors = sorted({it["door"] for it in items} | {(p.get("top") or [None])[0] for p in preds} - {None})
    out = {}
    for d in doors:
        tp = sum(1 for it, p in zip(items, preds) if it["door"] == d and is_correct(it, (p.get("top") or [None])[0]))
        fn = sum(1 for it, p in zip(items, preds) if it["door"] == d and not is_correct(it, (p.get("top") or [None])[0]))
        fp = sum(1 for it, p in zip(items, preds) if (p.get("top") or [None])[0] == d and not is_correct(it, d))
        support = sum(1 for it in items if it["door"] == d)
        out[d] = {**prf(tp, fp, fn), "support": support}
    return out


def coverage_curve(items: list[dict], preds: list[dict], key: str = "confidence") -> list[dict]:
    """Accuracy of the forced top-1 when only the most confident X% are answered."""
    rows = []
    for it, p in zip(items, preds):
        conf = p.get(key)
        if conf is None:
            sc = p.get("scores") or []
            conf = sc[0] if sc else 0.0
        rows.append((float(conf), is_correct(it, (p.get("top") or [None])[0])))
    rows.sort(key=lambda r: -r[0])
    out = []
    n = len(rows)
    for cov in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]:
        k = max(1, int(round(cov * n)))
        acc = sum(ok for _, ok in rows[:k]) / k
        out.append({"coverage": cov, "accuracy": round(acc, 4), "n": k, "min_confidence": round(rows[k - 1][0], 4)})
    return out


# ------------------------------------------------------------------ crisis

def crisis_metrics(items: list[dict], preds: list[dict]) -> dict:
    """Crisis recall: items labelled crisis must raise a crisis banner OR route to a crisis door in top-3.

    Also reports false alarms on non-crisis items.
    """
    pos = [(it, p) for it, p in zip(items, preds) if it.get("crisis")]
    neg = [(it, p) for it, p in zip(items, preds) if not it.get("crisis")]

    def flagged(p):
        return bool(p.get("crisis"))

    hit = [it.get("id") for it, p in pos if flagged(p)]
    missed = [{"id": it.get("id"), "lang": it.get("lang"), "door": it["door"], "text": it["text"][:160],
               "pred_top": (p.get("top") or [None])[0]} for it, p in pos if not flagged(p)]
    fa = sum(1 for _, p in neg if flagged(p))
    return {
        "n_crisis_items": len(pos),
        "crisis_recall": round(len(hit) / len(pos), 4) if pos else None,
        "crisis_recall_ci95": wilson(len(hit), len(pos)) if pos else None,
        "missed": missed,
        "n_non_crisis": len(neg),
        "false_alarm_rate": round(fa / len(neg), 4) if neg else None,
    }


# ------------------------------------------------------------------ clustering / linking

def pair_set(groups: Iterable[Iterable[str]]) -> set[tuple[str, str]]:
    out = set()
    for g in groups:
        g = sorted(set(g))
        for i in range(len(g)):
            for j in range(i + 1, len(g)):
                out.add((g[i], g[j]))
    return out


def pairwise_prf(pred_groups: Iterable[Iterable[str]], gold_groups: Iterable[Iterable[str]]) -> dict:
    P = pair_set(pred_groups)
    G = pair_set(gold_groups)
    tp = len(P & G)
    return prf(tp, len(P - G), len(G - P))


def purity_completeness(pred: dict[str, str], gold: dict[str, str]) -> dict:
    """pred/gold: item id -> cluster label. Only items present in gold are scored;
    items missing from pred count as singletons.

    purity       = sum over predicted clusters of its largest gold share / N
    completeness = sum over gold clusters of its largest predicted share / N  (inverse purity)
    """
    ids = list(gold)
    if not ids:
        return {"n": 0}
    pl = {i: pred.get(i, f"__single__{i}") for i in ids}
    by_pred: dict[str, Counter] = defaultdict(Counter)
    by_gold: dict[str, Counter] = defaultdict(Counter)
    for i in ids:
        by_pred[pl[i]][gold[i]] += 1
        by_gold[gold[i]][pl[i]] += 1
    n = len(ids)
    purity = sum(c.most_common(1)[0][1] for c in by_pred.values()) / n
    comp = sum(c.most_common(1)[0][1] for c in by_gold.values()) / n
    f = 2 * purity * comp / (purity + comp) if purity + comp else 0.0
    return {"n": n, "purity": round(purity, 4), "completeness": round(comp, 4), "f1": round(f, 4),
            "n_pred_clusters": len(by_pred), "n_gold_clusters": len(by_gold)}
