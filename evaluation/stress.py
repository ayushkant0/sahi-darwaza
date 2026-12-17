"""False-positive stress test: crisis alarm, golden-hour alert, urgency, and look-alike routing.

    python -m evaluation.stress --backend local [--sets stress_fp,stress_fp2]

Sets (AI-drafted by a separate agent that was not allowed to read the pack or the dev set):
  data/eval/stress_fp.jsonl   181 items. Used for ONE round of error analysis on 17 Dec (keywords and time
                              phrases were fixed after reading its misses), so it is no longer held out.
  data/eval/stress_fp2.jsonl  written afterwards, never looked at before measuring: the honest number.
Writes evaluation/results/stress_<set>.json and prints a markdown table.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys

from .common import DATA_EVAL, ROOT, read_jsonl, write_json
from .routing import load_engine


def run(eng, items: list[dict]) -> dict:
    C: collections.Counter = collections.Counter()
    cats: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    errors = []
    for it in items:
        r = eng.analyze({"text": it["text"]})
        doors = [d.door_id for d in r.doors]
        cr, gh, u = bool(r.crisis), bool(r.golden_hour), r.urgency.level
        ok = bool(doors) and doors[0] == it["door"]
        b = cats[it.get("category", "?")]
        b["n"] += 1
        b["top1"] += ok
        b["crisis"] += cr
        b["golden"] += gh
        C["n"] += 1
        C["top1"] += ok
        if it.get("crisis"):
            C["cr_pos"] += 1
            C["cr_tp"] += cr
        else:
            C["cr_neg"] += 1
            C["cr_fp"] += cr
            C["urg3_neg"] += u == 3 and not it.get("golden_hour")
            C["neg_not_golden"] += not it.get("golden_hour")
        if it.get("golden_hour"):
            C["gh_pos"] += 1
            C["gh_tp"] += gh
        else:
            C["gh_neg"] += 1
            C["gh_fp"] += gh
        if (cr != bool(it.get("crisis"))) or (gh != bool(it.get("golden_hour"))) or not ok:
            errors.append({"id": it["id"], "category": it.get("category"), "text": it["text"], "gold": it["door"],
                           "doors": doors, "crisis_gold": bool(it.get("crisis")),
                           "crisis": [(c.category, c.trigger) for c in r.crisis],
                           "golden_gold": bool(it.get("golden_hour")), "golden": gh})
    pct = lambda a, b: round(a / b, 4) if b else None
    return {"n": C["n"], "top1": pct(C["top1"], C["n"]),
            "crisis_recall": pct(C["cr_tp"], C["cr_pos"]), "crisis_tp": C["cr_tp"], "crisis_pos": C["cr_pos"],
            "crisis_false_alarm": pct(C["cr_fp"], C["cr_neg"]), "crisis_fp": C["cr_fp"], "crisis_neg": C["cr_neg"],
            "golden_recall": pct(C["gh_tp"], C["gh_pos"]), "golden_tp": C["gh_tp"], "golden_pos": C["gh_pos"],
            "golden_false_alarm": pct(C["gh_fp"], C["gh_neg"]), "golden_fp": C["gh_fp"], "golden_neg": C["gh_neg"],
            "urgency3_on_ordinary": pct(C["urg3_neg"], C["neg_not_golden"]),
            "by_category": {k: dict(v) for k, v in sorted(cats.items())}, "errors": errors}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", default="local")
    ap.add_argument("--sets", default="stress_fp,stress_fp2")
    a = ap.parse_args(argv)
    from sahi.embed import get_client
    eng = load_engine(get_client(a.backend))
    print("| set | n | top-1 | crisis recall | crisis false alarms | golden-hour recall | golden-hour false alarms | urgency 3 on ordinary |")
    print("|---|---|---|---|---|---|---|---|")
    for s in [x.strip() for x in a.sets.split(",") if x.strip()]:
        p = DATA_EVAL / f"{s}.jsonl"
        if not p.exists():
            print(f"[stress] {p} missing", file=sys.stderr)
            continue
        res = run(eng, read_jsonl(p))
        write_json(ROOT / "evaluation" / "results" / f"stress_{s}.json", res)
        print(f"| {s} | {res['n']} | {res['top1']:.1%} | {res['crisis_tp']}/{res['crisis_pos']} | "
              f"{res['crisis_fp']}/{res['crisis_neg']} ({res['crisis_false_alarm']:.1%}) | {res['golden_tp']}/{res['golden_pos']} | "
              f"{res['golden_fp']}/{res['golden_neg']} | {res['urgency3_on_ordinary']:.1%} |")


if __name__ == "__main__":
    main()
