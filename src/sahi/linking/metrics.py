"""Score linking against the gold labels stored with the synthetic seed (meta.gold).

    python -m sahi.linking.metrics [--db data/runtime/complaints.sqlite] [--out data/demo/linking_metrics.json]
"""
from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter

from .campaigns import link_campaigns
from .discover import discover_unmatched
from .radar import radar
from .repeats import find_repeats, link_incidents
from .store import ComplaintStore


def _pairs(groups: dict[str, set]) -> set:
    out = set()
    for members in groups.values():
        out |= {tuple(sorted(p)) for p in itertools.combinations(members, 2)}
    return out


def pair_prf(pred: dict[str, set], gold: dict[str, set]) -> dict:
    p, g = _pairs(pred), _pairs(gold)
    tp = len(p & g)
    prec = tp / len(p) if p else 1.0
    rec = tp / len(g) if g else 1.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3)}


def purity_completeness(pred: dict[str, set], gold: dict[str, set]) -> dict:
    """Purity: share of predicted-cluster members from its majority gold cluster (over predicted members).
    Completeness: share of each gold cluster that lands in its single best predicted cluster."""
    gold_of = {m: g for g, ms in gold.items() for m in ms}
    n_pred = sum(len(ms) for ms in pred.values())
    pur = sum(max(Counter(gold_of.get(m, "none:" + m) for m in ms).values()) for ms in pred.values())
    n_gold = sum(len(ms) for ms in gold.values())
    comp = sum(max([len(ms & pm) for pm in pred.values()] or [0]) for ms in gold.values())
    return {"purity": round(pur / n_pred, 3) if n_pred else 1.0,
            "completeness": round(comp / n_gold, 3) if n_gold else 1.0}


def evaluate(store: ComplaintStore) -> dict:
    comps = [c for c in store.all() if c.meta.get("gold")]
    gold = {c.id: c.meta["gold"] for c in comps}

    def gold_groups(field):
        out: dict[str, set] = {}
        for cid, g in gold.items():
            if g.get(field):
                out.setdefault(g[field], set()).add(cid)
        return out

    res: dict = {"n": len(comps)}
    camps = link_campaigns(store)
    pred_c = {c.id: set(c.complaint_ids) for c in camps}
    gc = gold_groups("campaign_id")
    res["campaigns"] = {"gold": len(gc), "predicted": len(camps), **pair_prf(pred_c, gc), **purity_completeness(pred_c, gc),
                        "per_campaign": {g: {"size": len(ms), "best_overlap": max([len(ms & p) for p in pred_c.values()] or [0])}
                                         for g, ms in gc.items()}}
    hub_ids = {cid for cid, g in gold.items() if g.get("hub")}
    res["hub_guard"] = {"hub_keys": {k: v["reason"] for k, v in camps.hub_keys.items() if v["df"] >= 3},
                        "hub_complaints_wrongly_merged": sum(
                            1 for p in pred_c.values() if len({gold[m].get("campaign_id") or "bg:" + m for m in p & hub_ids}) > 1)}
    # repeats: chain membership via find_repeats on each complaint
    gr = gold_groups("repeat_chain_id")
    pred_r: dict[str, set] = {}
    esc = {}
    for c in comps:
        if not c.complainant_hash:
            continue
        r = find_repeats(store, c.id)
        if r.count >= 2:
            pred_r.setdefault(r.chain_ids[0], set()).update(r.chain_ids)
        rid = gold[c.id].get("repeat_chain_id")
        if rid:
            esc[rid] = r.recommendation
    res["repeats"] = {"gold_chains": len(gr), "predicted_chains": len(pred_r), **pair_prf(pred_r, gr),
                      "escalate_recommended": sum(1 for v in esc.values() if v == "escalate"),
                      "chains_with_3plus": sum(1 for ms in gr.values() if len(ms) >= 3)}
    inc = link_incidents(store)
    pred_i = {i.id: set(i.complaint_ids) for i in inc}
    gi = gold_groups("incident_id")
    res["incidents"] = {"gold": len(gi), "predicted": len(inc), **pair_prf(pred_i, gi)}
    cl = discover_unmatched(store)
    pred_u = {c.id: set(c.complaint_ids) for c in cl}
    gu = gold_groups("novel_theme")
    res["discovery"] = {"gold_themes": len(gu), "clusters": len(cl), **purity_completeness(pred_u, gu)}
    rd = radar(store)
    res["radar"] = {"rising": [r["door"] for r in rd["rising"]], "campaigns": rd["campaigns"]["count"],
                    "unresolved_repeat_chains": len(rd["repeats"]), "incidents": len(rd["incidents"])}
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/runtime/complaints.sqlite")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    store = ComplaintStore(a.db)
    r = evaluate(store)
    r["backend_family"] = store.config.backend_family
    r["config"] = store.config.to_dict()
    s = json.dumps(r, indent=1, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
