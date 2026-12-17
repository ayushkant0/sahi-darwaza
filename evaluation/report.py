"""Build evaluation/REPORT.md and SVG charts from evaluation/results/*.json."""
from __future__ import annotations

import json

from . import svg
from .common import EVAL_DIR, LANG_NAMES, RESULTS_DIR

SET_TITLES = {"team": "Team-written test set (human, locked)", "crowd": "Crowd test set (Google Form, human, locked)",
              "dev": "Dev set (AI-drafted, used to tune thresholds: NOT a test score)"}


def _load(name):
    p = RESULTS_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(x, d=1):
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def _routing_section(name, r, L):
    e = r["engine"]
    L.append(f"\n## {SET_TITLES.get(name, name)}\n")
    L.append(f"n = {r['n']} complaints. Engine = the full product pipeline (`Engine.analyze`), officer-learned examples off.\n")
    L.append("| system | top-1 | 95% CI | top-3 | macro-F1 | severe misroutes |\n|---|---|---|---|---|---|")
    ci = e["top1_ci95"]
    L.append(f"| **Sahi Darwaza (Param 2)** | **{pct(e['top1_accuracy'])}** | {pct(ci[0],0)}–{pct(ci[1],0)} | {pct(e['top3_accuracy'])} | {e['macro_f1']:.3f} | {pct(e['severe_misroute_rate'])} |")
    names = {"bm25_max": "BM25 keyword search (best view per door)", "bm25_concat": "BM25 keyword search (one doc per door)",
             "keyword_rules": "Hand-written keyword rules", "majority": "Majority class"}
    for k, b in r.get("baselines", {}).items():
        c = b["top1_ci95"]
        L.append(f"| {names.get(k, k)} | {pct(b['top1_accuracy'])} | {pct(c[0],0)}–{pct(c[1],0)} | {pct(b['top3_accuracy'])} | {b['macro_f1']:.3f} | {pct(b['severe_misroute_rate'])} |")
    L.append("\nSevere misroute = a safety case sent to a civil/civic office or to no door, or a complaint about the police sent back to the police (rules in `evaluation/cost_matrix.yaml`).\n")
    L.append("**Decisions as the citizen sees them**\n")
    L.append(f"- Coverage (answered, not abstained): {pct(e['coverage'])}; accuracy when answered: {pct(e['accuracy_when_answered'])}; end-to-end decision accuracy: {pct(e['decision_accuracy'])}")
    L.append(f"- Clarifying question asked: {pct(e['clarify_rate'])}" + (f"; after a correct answer top-1 becomes {pct(e.get('top1_with_clarify'))} (pair contained the right door {pct(e.get('clarify_pair_contains_gold'))})" if e.get("top1_with_clarify") is not None else ""))
    c = r["crisis"]
    if c.get("n_crisis_items"):
        L.append(f"- **Crisis recall: {pct(c['crisis_recall'])}** ({c['n_crisis_items']} crisis items; target 100%); false alarms on non-crisis items: {pct(c['false_alarm_rate'])}")
        for m in c["missed"]:
            L.append(f"  - missed: `{m['id']}` ({m['lang']}) \"{m['text']}\" → {m['pred_top']}")
    lat = e["latency_ms"]
    L.append(f"- Latency per complaint (CPU, local open weights): mean {lat['mean']} ms, p95 {lat['p95']} ms; model calls per complaint: {e['model_calls_per_query']} (embedding requests; batched text+clauses)\n")
    L.append("**Per language**\n\n| language | n | top-1 | top-3 | severe | BM25 top-1 |\n|---|---|---|---|---|---|")
    bm = r.get("baselines", {}).get("bm25_max", {}).get("per_language", {})
    for lang, m in e["per_language"].items():
        L.append(f"| {LANG_NAMES.get(lang, lang)} | {m['n']} | {pct(m['top1_accuracy'])} | {pct(m['top3_accuracy'])} | {pct(m['severe_misroute_rate'])} | {pct(bm.get(lang))} |")
    if e.get("top_confusions"):
        L.append("\n**Top confusions (expected → returned)**: " + "; ".join(f"{x['gold']} → {x['pred']} ×{x['count']}" for x in e["top_confusions"][:8]))
    weak = sorted(((d, v) for d, v in e["per_door"].items() if v["support"]), key=lambda kv: kv[1]["f1"])[:6]
    L.append("\n**Weakest doors (F1)**: " + ", ".join(f"{d} {v['f1']:.2f} (n={v['support']})" for d, v in weak))
    if r.get("ablations"):
        L.append("\n**Ablations** (forced top-1 from door scores on the full text, no decision rules)\n\n| variant | top-1 | top-3 | macro-F1 |\n|---|---|---|---|")
        for k, v in r["ablations"].items():
            L.append(f"| {k} | {pct(v['top1_accuracy'])} | {pct(v.get('top3_accuracy'))} | {v.get('macro_f1', float('nan')) if v.get('macro_f1') is not None else 'n/a'} |")
    if r.get("robustness"):
        L.append("\n**Robustness** (rule-generated noise; forced top-1 on the affected items)\n\n| perturbation | n | clean | noisy | drop | example |\n|---|---|---|---|---|---|")
        for k, v in r["robustness"].items():
            L.append(f"| {k} | {v['n']} | {pct(v['clean_top1'])} | {pct(v['perturbed_top1'])} | {pct(v['drop'])} | `{v['example']['perturbed'][:60]}` |")
    g = r.get("gallery", [])
    if g:
        L.append(f"\n**Failure gallery** ({min(20, len(g))} of {len(g)} top-1 misses, unedited)\n\n| id | lang | complaint | expected | returned (top-3) |\n|---|---|---|---|---|")
        for x in g[:20]:
            t = x["text"].replace("|", "/")
            ret = ", ".join(x["returned"]) or "(abstained)"
            flags = (" · clarify" if x["clarify"] else "") + (" · abstain" if x["abstain"] else "") + (f" · crisis:{','.join(x['crisis'])}" if x["crisis"] else "")
            L.append(f"| {x['id']} | {x['lang']} | {t} | {x['expected']} | {ret}{flags} |")
    # charts
    langs = list(e["per_language"])
    svg.hbar(RESULTS_DIR / f"{name}_per_language.svg", f"{name}: top-1 accuracy per language",
             [LANG_NAMES.get(x, x) for x in langs],
             {"Sahi Darwaza": [e["per_language"][x]["top1_accuracy"] for x in langs],
              "BM25": [bm.get(x) for x in langs]})
    systems = ["Sahi Darwaza"] + list(r.get("baselines", {}))
    svg.hbar(RESULTS_DIR / f"{name}_baselines.svg", f"{name}: top-1 accuracy vs baselines", systems,
             {"top-1": [e["top1_accuracy"]] + [b["top1_accuracy"] for b in r.get("baselines", {}).values()]})
    cc = e.get("coverage_curve") or []
    if cc:
        svg.lines(RESULTS_DIR / f"{name}_coverage.svg", f"{name}: accuracy vs coverage",
                  {"answer only the most confident": [(p["coverage"], p["accuracy"]) for p in cc]},
                  "coverage (share of complaints answered)", "top-1 accuracy")
    L.append(f"\nCharts: `evaluation/results/{name}_per_language.svg`, `{name}_baselines.svg`, `{name}_coverage.svg`.\n")


def write_report() -> None:
    summ = _load("summary.json") or {}
    L = ["# Sahi Darwaza: evaluation report", "",
         "> How well does it send a complaint to the right door? Measured honestly: locked human-written test sets, "
         "a separate AI-drafted dev set used only for tuning, keyword-search baselines, a cost-weighted severe-misroute "
         "rate, crisis recall, a 22-language sanity check and every miss shown below. Every number here is reproducible "
         "with the commands at the end.", "",
         f"Model: Param 2 Embedding (`{summ.get('model', 'param2-embedding')}`) via backend `{summ.get('backend', '?')}` "
         "(open weights `bharatgenai/Param2-Embedding-1.4B` on our CPU; no BharatGen API budget spent). Run: "
         f"{summ.get('started', '?')}.", ""]
    # headline
    L.append("## Headline\n")
    L.append("| set | n | top-1 | top-3 | BM25 top-1 | severe misroutes | crisis recall |\n|---|---|---|---|---|---|---|")
    have_test = False
    for s in ("team", "crowd", "dev"):
        r = _load(f"{s}.json")
        info = (summ.get("sets") or {}).get(s, {})
        if r and r.get("n"):
            have_test |= s != "dev"
            e = r["engine"]
            bm = r.get("baselines", {}).get("bm25_max", {}).get("top1_accuracy")
            L.append(f"| {SET_TITLES[s]} | {r['n']} | {pct(e['top1_accuracy'])} | {pct(e['top3_accuracy'])} | {pct(bm)} | {pct(e['severe_misroute_rate'])} | {pct(r['crisis'].get('crisis_recall'))} |")
        elif s != "dev":
            L.append(f"| {SET_TITLES[s]} | 0 | pending | | | | |")
    if not have_test:
        L.append("\n**The human-written test sets are not in yet.** Until they are, the only routing numbers are on the AI-drafted "
                 "dev set, which was also used to fit the thresholds, so treat them as optimistic. They are not a test score.\n")
    for s in ("team", "crowd", "dev"):
        r = _load(f"{s}.json")
        if r and r.get("n"):
            _routing_section(s, r, L)
    # IN22
    lid = _load("in22_langid.json")
    ret = _load("in22_retrieval.json")
    L.append("\n## All 22 languages: IN22-Conv sanity checks (general domain, not complaints)\n")
    L.append("IN22-Conv (AI4Bharat, CC-BY-4.0) has the same 1,503 everyday sentences expert-translated into 22 Indian languages "
             "and English. It is NOT complaint data. It shows whether the language rules and Param 2's cross-language matching "
             "hold up in every language we claim.\n")
    if ret and ret.get("top1_matrix"):
        langs = ret["languages"]
        en, hi = ret["top1_to_target"].get("en", {}), ret["top1_to_target"].get("hi", {})
        L.append(f"**Cross-lingual retrieval** ({ret['n_sentences']} sentences per language; query = sentence in language L, "
                 f"corpus = the same {ret['n_sentences']} sentences in English or Hindi; top-1 = its own translation ranked first; "
                 f"no instruction on either side, {ret['dims']}-d).\n")
        L.append("| language | LID accuracy | → English top-1 | → Hindi top-1 | mean vs all 22 others |\n|---|---|---|---|---|")
        for lg in langs:
            la = (lid or {}).get("per_language", {}).get(lg, {}).get("accuracy")
            L.append(f"| {LANG_NAMES.get(lg, lg)} | {pct(la)} | {pct(en.get(lg))} | {pct(hi.get(lg))} | {pct(ret['top1_mean_vs_all_other_languages'].get(lg))} |")
        svg.heatmap(RESULTS_DIR / "in22_matrix.svg", "IN22-Conv cross-lingual top-1 (%), query language (row) → corpus language (column)",
                    langs, langs, ret["top1_matrix"], note=f"{ret['n_sentences']} sentences, Param 2 Embedding, general-domain text")
        L.append("\nChart: `evaluation/results/in22_matrix.svg` (full 23×23 matrix).\n")
    elif lid:
        L.append("| language | LID accuracy | script accuracy |\n|---|---|---|")
        for lg, v in lid["per_language"].items():
            L.append(f"| {LANG_NAMES.get(lg, lg)} | {pct(v['accuracy'])} | {pct(v['script_accuracy'])} |")
    if lid:
        L.append(f"\n**Rule-based language ID** (`sahi.text.guess_language`, Unicode script ranges + hand-written word rules; no model): "
                 f"{pct(lid['overall_accuracy'])} over {lid['n_sentences']:,} sentences; script detection is 100% for every language. "
                 "Same-script languages are the hard part: top confusions " +
                 "; ".join(f"{c['gold']}→{c['pred']} ×{c['count']}" for c in lid["top_confusions"][:6]) +
                 ". Caveat: these rules were written while IN22 was available, so this may overstate accuracy on new text.\n")
    # linking
    lk = _load("linking.json")
    L.append("\n## Linking: scam campaigns, repeats, duplicate incidents\n")
    if lk and lk.get("status") == "ok":
        L.append("Scored against the gold labels of the synthetic demo inbox (`data/demo/seed_complaints.jsonl`, clearly labelled synthetic, "
                 "AI-drafted, many languages). Synthetic data is easier than real data.\n")
        L.append("```json\n" + json.dumps({k: v for k, v in lk.items() if k not in ("status",)}, indent=1, ensure_ascii=False)[:2500] + "\n```")
    else:
        L.append(f"Not run yet: {json.dumps(lk or {'status': 'pending'})}\n")
    # leakage
    la = summ.get("leakage_audit") or {}
    if la:
        L.append("\n## Leakage audit\n")
        for s, v in la.items():
            L.append(f"- {s}: {v['n_items']} items vs {v['n_examples']} knowledge-pack examples, {v['n_flagged']} flagged "
                     "(any shared 5-word sequence or trigram Jaccard ≥ 0.5)." + (" Flagged: " + ", ".join(f"{f['id']}" for f in v["flagged"][:10]) if v["flagged"] else ""))
    L.append("""
## Limitations (plainly)

- **Dev set is AI-drafted and tuned on.** It was written by the evaluation agent from the door definitions, then used to fit `thresholds.json`. Its scores are optimistic and are never the headline.
- **Test sets are small** (tens to a hundred items per set) and written by two team members plus volunteers, mostly Hindi, English and Hinglish. Confidence intervals above are wide; read them.
- **22-language coverage is shown on general-domain text** (IN22-Conv), not on real complaints in those languages. Routing quality in, say, Santali or Manipuri is not measured on complaints unless the crowd set has them.
- **Labels are single-door**, but many complaints legitimately need two doors (dowry violence = police + Protection Officer). Top-3 accuracy is the fairer view for those.
- **Linking numbers come from synthetic data** built by our own team; real scam reports are messier.
- **Latency is CPU-only** (open weights on a laptop); a GPU or the BharatGen API is much faster.
- The keyword-rules baseline was written by the same agent that drafted the dev set, so it may be slightly favoured on dev.

## Reproduce

```bash
source env.sh
python scripts/local_embed_server.py --port 8811 &              # open Param 2 weights on CPU
python -m evaluation.in22 download                               # IN22-Conv sample (CC-BY-4.0)
python -m evaluation.convert_team                                # data/eval/team_test.csv -> test_team.jsonl
python -m evaluation.convert_crowd                               # Google Form CSV -> test_crowd.jsonl
python -m evaluation.run --backend local --ablations --robust    # all sets; refits thresholds from dev only
```
""")
    (EVAL_DIR / "REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_report()
