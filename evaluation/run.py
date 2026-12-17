"""Sahi Darwaza evaluation runner.

    python -m evaluation.run --backend local [--sets dev,team,crowd,in22,linking] [--ablations] [--robust]
                             [--no-calibrate] [--in22-n 100]

Writes evaluation/results/*.json, SVG charts and evaluation/REPORT.md. Fits
data/packs/core/thresholds.json from the DEV set only (unless --no-calibrate).
The "api" backend is refused (100-request budget). "fake" is for unit tests only
and needs SAHI_ALLOW_FAKE=1.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

from .common import DATA_EVAL, PACK_DIR, RESULTS_DIR, ngrams, read_jsonl, tokens, write_json
from .metrics import CostMatrix, crisis_metrics, routing_metrics

SETS = {"dev": "dev.jsonl", "team": "test_team.jsonl", "crowd": "test_crowd.jsonl"}


def guard_backend(backend: str) -> None:
    if backend == "api":
        raise SystemExit("Refusing the api backend: the BharatGen key has a 100-request budget. Use --backend local.")
    if backend == "fake":
        if os.environ.get("SAHI_ALLOW_FAKE") != "1":
            raise SystemExit("Refusing the fake backend (unit tests only). Set SAHI_ALLOW_FAKE=1 if you really mean it.")
        print("\n" + "!" * 72 + "\n!!  FAKE BACKEND: hashing vectors, NOT Param 2. Numbers are meaningless.  !!\n"
              + "!" * 72 + "\n", file=sys.stderr)


def overlap_audit(dev: list[dict], n: int = 5) -> dict:
    """Word n-gram leakage check: dev (and test) items vs knowledge-pack examples."""
    ex = read_jsonl(PACK_DIR / "examples.jsonl")
    ex_grams = set()
    ex_tri = []
    for e in ex:
        t = tokens(e["text"])
        ex_grams |= set(ngrams(t, n))
        ex_tri.append(set(ngrams(t, 3)))
    flagged = []
    for it in dev:
        t = tokens(it["text"])
        g5 = set(ngrams(t, n))
        tri = set(ngrams(t, 3))
        jac = max((len(tri & s) / len(tri | s) for s in ex_tri if s), default=0.0) if tri else 0.0
        if (g5 & ex_grams) or jac >= 0.5:
            flagged.append({"id": it["id"], "shared_5grams": len(g5 & ex_grams), "max_trigram_jaccard": round(jac, 3)})
    return {"n_items": len(dev), "n_examples": len(ex), "n_flagged": len(flagged), "flagged": flagged}


def eval_set(name, items, eng, cost, ablations: bool, client) -> dict:
    from .baselines import BM25Router, KeywordRouter, MajorityRouter, load_views
    from .routing import forced_from_scores, predict

    t0 = time.time()
    calls0 = client.stats.requests
    preds, Q = predict(eng, items)
    out = {"n": len(items), "engine": routing_metrics(items, preds, cost), "crisis": crisis_metrics(items, preds)}
    out["engine"]["embed_requests"] = client.stats.requests - calls0
    out["engine"]["wall_s"] = round(time.time() - t0, 1)
    # baselines (no model)
    dev_labels = [x["door"] for x in read_jsonl(DATA_EVAL / "dev.jsonl")]
    views = load_views()
    base = {}
    for r in (MajorityRouter(dev_labels), BM25Router(views, "max"), BM25Router(views, "concat"), KeywordRouter()):
        bp = [r.predict(it["text"]) for it in items]
        m = routing_metrics(items, bp, cost, with_tables=False)
        base[r.name] = {k: m[k] for k in ("top1_accuracy", "top1_ci95", "top3_accuracy", "macro_f1",
                                          "severe_misroute_rate", "coverage")}
        base[r.name]["per_language"] = {
            lang: routing_metrics([i for i in items if i["lang"] == lang],
                                  [p for i, p in zip(items, bp) if i["lang"] == lang], cost,
                                  with_tables=False)["top1_accuracy"]
            for lang in sorted({i["lang"] for i in items})}
    # engine forced top-1 on the full text only (same basis as the ablations)
    out["baselines"] = base
    out["gallery"] = [
        {"id": it["id"], "lang": it["lang"], "text": it["text"][:220], "expected": it["door"],
         "accept": it.get("accept"), "returned": p["top"][:3], "abstain": p["abstain"], "clarify": p["clarify"],
         "crisis": p["crisis"]}
        for it, p in zip(items, preds) if not (p["top"] and (p["top"][0] == it["door"] or p["top"][0] in (it.get("accept") or [])))
    ][:40]
    out["_preds"] = preds
    if ablations and len(items):
        from sahi.engine import EngineConfig

        ab = {}
        base_cfg = eng.config

        def run_cfg(label, cfg, Qv=None):
            e2 = eng.with_config(cfg)
            if Qv is None:
                Qv, _ = e2.embed_queries([it["text"] for it in items], purpose="eval-ablation")
            m = routing_metrics(items, forced_from_scores(e2, e2.score_vectors(Qv)), cost, with_tables=False)
            ab[label] = {k: m[k] for k in ("top1_accuracy", "top3_accuracy", "macro_f1", "severe_misroute_rate")}
            ab[label]["per_language"] = {
                lang: routing_metrics([i for i in items if i["lang"] == lang],
                                      [p for i, p in zip(items, forced_from_scores(e2, e2.score_vectors(Qv))) if i["lang"] == lang],
                                      cost, with_tables=False)["top1_accuracy"] for lang in sorted({i["lang"] for i in items})}

        run_cfg("full (instruction, 2048-d, examples+mandate+counters)", base_cfg, Q)
        run_cfg("no query instruction", base_cfg.replace(query_instruction=None))
        for d in (1024, 256):
            run_cfg(f"dims {d}", base_cfg.replace(dims=d), Q)
        run_cfg("examples only (no mandate)", base_cfg.replace(w_mandate=0.0), Q)
        run_cfg("mandate only", base_cfg.replace(w_knn=0.0, w_max=0.0, w_mandate=1.0), Q)
        run_cfg("without counter-examples", base_cfg.replace(use_counter=False), Q)
        m = out["engine"]
        ab["clarify on: top-1 after a correct answer"] = {"top1_accuracy": m.get("top1_with_clarify", m["top1_accuracy"]),
                                                          "clarify_rate": m["clarify_rate"]}
        out["ablations"] = ab
    return out


def robustness(items, eng, cost, max_items=None) -> dict:
    from .perturb import PERTURBATIONS, perturb_items
    from .routing import forced_from_scores

    items = items[:max_items] if max_items else items
    Q, _ = eng.embed_queries([it["text"] for it in items], purpose="eval-robust")
    clean = forced_from_scores(eng, eng.score_vectors(Q))
    clean_ok = {it["id"]: (p["top"][0] == it["door"] or p["top"][0] in (it.get("accept") or [])) for it, p in zip(items, clean)}
    out = {}
    for kind in PERTURBATIONS:
        pit = perturb_items(items, kind)
        if not pit:
            continue
        Qp, _ = eng.embed_queries([it["text"] for it in pit], purpose="eval-robust")
        pp = forced_from_scores(eng, eng.score_vectors(Qp))
        acc = routing_metrics(pit, pp, cost, with_tables=False)["top1_accuracy"]
        base = float(np.mean([clean_ok[it["orig_id"]] for it in pit]))
        out[kind] = {"n": len(pit), "clean_top1": round(base, 4), "perturbed_top1": acc, "drop": round(base - acc, 4),
                     "example": {"orig": next(i for i in items if i["id"] == pit[0]["orig_id"])["text"][:120],
                                 "perturbed": pit[0]["text"][:120]}}
    return out


def linking_eval() -> dict:
    try:
        from sahi.linking.metrics import evaluate
        from sahi.linking.store import ComplaintStore
    except Exception as e:  # noqa: BLE001
        return {"status": "unavailable", "error": f"{type(e).__name__}: {e}"}
    db = os.path.join(os.environ.get("SAHI_ROOT", "."), "data/runtime/complaints.sqlite")
    if not os.path.exists(db):
        return {"status": "not_seeded", "hint": "run scripts/seed_demo.py first (linking agent)"}
    try:
        return {"status": "ok", "db": "data/runtime/complaints.sqlite (synthetic seed, gold labels)",
                **evaluate(ComplaintStore(path=db))}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", default="local", choices=["local", "fake", "api"])
    ap.add_argument("--sets", default="dev,team,crowd,in22,linking")
    ap.add_argument("--ablations", action="store_true")
    ap.add_argument("--robust", action="store_true")
    ap.add_argument("--robust-max", type=int, default=None)
    ap.add_argument("--no-calibrate", action="store_true")
    ap.add_argument("--in22-n", type=int, default=100)
    a = ap.parse_args(argv)
    guard_backend(a.backend)
    os.environ["SAHI_EMBED_BACKEND"] = a.backend
    from sahi.embed import get_client

    from .routing import load_engine

    sets = [s.strip() for s in a.sets.split(",") if s.strip()]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    client = get_client(a.backend)
    cost = CostMatrix.load()
    summary = {"backend": a.backend, "model": client.model_id, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "sets": {}}
    eng = None
    need_engine = any(s in SETS for s in sets)
    if need_engine:
        eng = load_engine(client)
        summary["engine_config"] = eng.config.to_dict()
        summary["thresholds_used"] = {k: v.to_dict() for k, v in eng.pack.thresholds.items()}
    dev = read_jsonl(DATA_EVAL / "dev.jsonl")
    summary["leakage_audit"] = {"dev": overlap_audit(dev)}
    for s in sets:
        if s in SETS:
            items = read_jsonl(DATA_EVAL / SETS[s])
            if s != "dev":
                summary["leakage_audit"][s] = overlap_audit(items)
            if not items:
                summary["sets"][s] = {"n": 0, "status": f"empty: data/eval/{SETS[s]} has no items yet"}
                continue
            print(f"[eval] {s}: {len(items)} items", file=sys.stderr)
            res = eval_set(s, items, eng, cost, a.ablations, client)
            preds = res.pop("_preds")
            if s == "dev" and not a.no_calibrate:
                from .calibrate import fit_thresholds

                th = fit_thresholds(items, preds, {"backend": a.backend, "dims": eng.config.dims})
                write_json(PACK_DIR / "thresholds.json", th)
                res["thresholds_fitted"] = th
            if a.robust:
                res["robustness"] = robustness(items, eng, cost, a.robust_max)
            write_json(RESULTS_DIR / f"{s}.json", res)
            write_json(RESULTS_DIR / f"{s}_predictions.json",
                       [{"id": it["id"], "lang": it["lang"], "gold": it["door"], **p} for it, p in zip(items, preds)])
            summary["sets"][s] = {"n": len(items), "file": f"evaluation/results/{s}.json"}
        elif s == "in22":
            from .in22 import eval_langid, eval_retrieval

            write_json(RESULTS_DIR / "in22_langid.json", eval_langid())
            if not (RESULTS_DIR / "in22_retrieval.json").exists():
                write_json(RESULTS_DIR / "in22_retrieval.json", eval_retrieval(client, n=a.in22_n))
            summary["sets"]["in22"] = {"files": ["evaluation/results/in22_langid.json", "evaluation/results/in22_retrieval.json"]}
        elif s == "linking":
            write_json(RESULTS_DIR / "linking.json", linking_eval())
            summary["sets"]["linking"] = {"file": "evaluation/results/linking.json"}
    summary["embed_client_stats"] = client.stats.as_dict()
    summary["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    write_json(RESULTS_DIR / "summary.json", summary)
    from .report import write_report

    write_report()
    print("[eval] wrote evaluation/REPORT.md", file=sys.stderr)


if __name__ == "__main__":
    main()
