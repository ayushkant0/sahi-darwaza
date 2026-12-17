"""IN22-Conv: language-ID rule accuracy and a cross-lingual retrieval matrix.

Data: IN22-Conv (AI4Bharat, CC-BY-4.0), 1,503 conversational sentences, each
expert-translated into 22 Indian languages + English. We read the public,
non-gated mirror ``mteb/IN22-Conv`` through the Hugging Face datasets-server
JSON API (no parquet dependency needed).

This is GENERAL-DOMAIN text (everyday conversation), not complaints. It shows
how the rule-based language ID and Param 2's cross-lingual matching behave in
all 22 languages; it is not a routing score.

    python -m evaluation.in22 download          # -> data/eval/in22/in22_conv.jsonl + sample_ids.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter, defaultdict

import numpy as np

from .common import IN22_DIR, LANG_NAMES, read_jsonl, write_json, write_jsonl

DATASET = "mteb/IN22-Conv"
ROWS_URL = "https://datasets-server.huggingface.co/rows"
SOURCE_URL = "https://huggingface.co/datasets/ai4bharat/IN22-Conv"
MIRROR_URL = "https://huggingface.co/datasets/mteb/IN22-Conv"
LICENSE = "CC-BY-4.0"

# IN22 (FLORES-style) column -> contract language code used by sahi.text.guess_language
IN22_TO_LANG: dict[str, str] = {
    "asm_Beng": "as", "ben_Beng": "bn", "brx_Deva": "brx", "doi_Deva": "doi", "eng_Latn": "en",
    "gom_Deva": "kok", "guj_Gujr": "gu", "hin_Deva": "hi", "kan_Knda": "kn", "kas_Arab": "ks",
    "mai_Deva": "mai", "mal_Mlym": "ml", "mar_Deva": "mr", "mni_Mtei": "mni", "npi_Deva": "ne",
    "ory_Orya": "or", "pan_Guru": "pa", "san_Deva": "sa", "sat_Olck": "sat", "snd_Deva": "sd",
    "tam_Taml": "ta", "tel_Telu": "te", "urd_Arab": "ur",
}
LANG_TO_IN22 = {v: k for k, v in IN22_TO_LANG.items()}
# Expected script (sahi.text.detect_script names) per IN22 column
IN22_SCRIPT: dict[str, str] = {
    "asm_Beng": "Bengali", "ben_Beng": "Bengali", "brx_Deva": "Devanagari", "doi_Deva": "Devanagari",
    "eng_Latn": "Latin", "gom_Deva": "Devanagari", "guj_Gujr": "Gujarati", "hin_Deva": "Devanagari",
    "kan_Knda": "Kannada", "kas_Arab": "Arabic", "mai_Deva": "Devanagari", "mal_Mlym": "Malayalam",
    "mar_Deva": "Devanagari", "mni_Mtei": "Meetei_Mayek", "npi_Deva": "Devanagari", "ory_Orya": "Oriya",
    "pan_Guru": "Gurmukhi", "san_Deva": "Devanagari", "sat_Olck": "Ol_Chiki", "snd_Deva": "Devanagari",
    "tam_Taml": "Tamil", "tel_Telu": "Telugu", "urd_Arab": "Arabic",
}
# Language codes the contract's guess_language can output (CONTRACTS.md section 3)
CONTRACT_LANGS = {"hi", "mr", "ne", "mai", "bn", "as", "pa", "gu", "or", "ta", "te", "kn", "ml", "sat",
                  "mni", "ur", "ks", "sd", "en", "hi-Latn", "und"}

FULL_FILE = IN22_DIR / "in22_conv.jsonl"
SAMPLE_FILE = IN22_DIR / "sample_ids.json"


# ---------------------------------------------------------------- download

def download(n_sample: int = 150, seed: int = 2026, timeout: float = 60.0) -> dict:
    import httpx

    IN22_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    offset, page = 0, 100
    total = None
    with httpx.Client(timeout=timeout, headers={"User-Agent": "sahi-darwaza-eval"}) as cli:
        while total is None or offset < total:
            for attempt in range(5):
                r = cli.get(ROWS_URL, params={"dataset": DATASET, "config": "default", "split": "test",
                                              "offset": offset, "length": page})
                if r.status_code == 200:
                    break
                time.sleep(2 + 3 * attempt)
            r.raise_for_status()
            d = r.json()
            total = d.get("num_rows_total", total or 0)
            for item in d.get("rows", []):
                row = item["row"]
                rec = {"id": int(item["row_idx"])}
                for col in IN22_TO_LANG:
                    v = row.get(col)
                    rec[col] = v.strip() if isinstance(v, str) else ""
                rows.append(rec)
            offset += page
            print(f"  fetched {len(rows)}/{total}", file=sys.stderr)
    rows.sort(key=lambda r: r["id"])
    write_jsonl(FULL_FILE, rows)
    complete = [r["id"] for r in rows if all(r[c] for c in IN22_TO_LANG)]
    rnd = random.Random(seed)
    sample = sorted(rnd.sample(complete, min(n_sample, len(complete))))
    meta = {"dataset": DATASET, "source": SOURCE_URL, "mirror": MIRROR_URL, "license": LICENSE,
            "n_rows": len(rows), "n_complete": len(complete), "seed": seed, "sample_ids": sample,
            "columns": list(IN22_TO_LANG), "fetched": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    write_json(SAMPLE_FILE, meta)
    return meta


def load_rows() -> list[dict]:
    return read_jsonl(FULL_FILE)


def load_sample(n: int | None = None) -> list[dict]:
    rows = {r["id"]: r for r in load_rows()}
    if not rows:
        return []
    meta = json.loads(SAMPLE_FILE.read_text(encoding="utf-8")) if SAMPLE_FILE.exists() else {}
    ids = meta.get("sample_ids") or sorted(rows)[:150]
    if n:
        ids = ids[:n]
    return [rows[i] for i in ids if i in rows]


# ---------------------------------------------------------------- language ID

def eval_langid(guess_fn=None, detect_script_fn=None, rows: list[dict] | None = None) -> dict:
    """Rule-based language ID (sahi.text.guess_language) vs IN22 gold, per language.

    No model is called. Uses all downloaded IN22 rows (1,503 x 23).
    """
    if guess_fn is None or detect_script_fn is None:
        from sahi.text import detect_script, guess_language

        guess_fn = guess_fn or guess_language
        detect_script_fn = detect_script_fn or detect_script
    rows = rows if rows is not None else load_rows()
    per: dict[str, dict] = {}
    confusions: Counter = Counter()
    for col, gold in IN22_TO_LANG.items():
        n = ok = script_ok = 0
        pred_counts: Counter = Counter()
        for r in rows:
            t = r.get(col) or ""
            if not t:
                continue
            n += 1
            g = guess_fn(t)
            pred = getattr(g, "lang", None) or (g.get("lang") if isinstance(g, dict) else str(g))
            pred_counts[pred] += 1
            if pred == gold:
                ok += 1
            else:
                confusions[(gold, pred)] += 1
            s = detect_script_fn(t)
            main = getattr(s, "main", None) or (s.get("main") if isinstance(s, dict) else str(s))
            if main == IN22_SCRIPT[col]:
                script_ok += 1
        per[gold] = {
            "in22_col": col, "name": LANG_NAMES.get(gold, gold), "n": n,
            "accuracy": ok / n if n else None,
            "script_accuracy": script_ok / n if n else None,
            "in_label_space": gold in CONTRACT_LANGS,
            "top_predictions": pred_counts.most_common(4),
        }
    total_n = sum(v["n"] for v in per.values())
    total_ok = sum(round((v["accuracy"] or 0) * v["n"]) for v in per.values())
    supported = [v for v in per.values() if v["in_label_space"]]
    sup_n = sum(v["n"] for v in supported)
    sup_ok = sum(round((v["accuracy"] or 0) * v["n"]) for v in supported)
    return {
        "dataset": "IN22-Conv (general-domain conversation, CC-BY-4.0)",
        "n_sentences": total_n,
        "overall_accuracy": total_ok / total_n if total_n else None,
        "accuracy_on_supported_labels": sup_ok / sup_n if sup_n else None,
        "macro_accuracy": float(np.mean([v["accuracy"] for v in per.values() if v["accuracy"] is not None])) if per else None,
        "per_language": per,
        "top_confusions": [{"gold": a, "pred": b, "count": c} for (a, b), c in confusions.most_common(15)],
    }


# ---------------------------------------------------------------- retrieval matrix

def eval_retrieval(client, n: int = 150, instruction: str | None = None, dims: int | None = None,
                   targets: tuple[str, ...] = ("en", "hi"), purpose: str = "eval-in22") -> dict:
    """Cross-lingual retrieval: query = sentence i in language L, corpus = the n sentences in target T.

    Top-1 accuracy = fraction of queries whose nearest corpus sentence is its own translation.
    Corpus side never gets an instruction (model card: documents get no instruction).
    With instruction=None both sides are embedded identically, so the full LxL matrix is free.
    """
    from sahi.embed import truncate

    sample = load_sample(n)
    if not sample:
        return {"error": "IN22 data not downloaded; run `python -m evaluation.in22 download`"}
    cols = list(IN22_TO_LANG)
    t0 = time.time()
    doc_vecs: dict[str, np.ndarray] = {}
    for col in cols:
        texts = [r[col] for r in sample]
        doc_vecs[col] = client.embed(texts, instruction=None, purpose=purpose)
    q_vecs = doc_vecs
    if instruction:
        q_vecs = {col: client.embed([r[col] for r in sample], instruction=instruction, purpose=purpose)
                  for col in cols}
    if dims:
        doc_vecs = {k: truncate(v, dims) for k, v in doc_vecs.items()}
        q_vecs = {k: truncate(v, dims) for k, v in q_vecs.items()}
    langs = [IN22_TO_LANG[c] for c in cols]
    m = len(cols)
    mat = np.zeros((m, m))
    mrr = np.zeros((m, m))
    gold = np.arange(len(sample))
    for i, qc in enumerate(cols):
        for j, dc in enumerate(cols):
            sims = q_vecs[qc] @ doc_vecs[dc].T
            top = sims.argmax(axis=1)
            mat[i, j] = float((top == gold).mean())
            ranks = (sims > sims[gold, gold][:, None]).sum(axis=1) + 1
            mrr[i, j] = float((1.0 / ranks).mean())
    per_target = {}
    for t in targets:
        j = langs.index(t)
        per_target[t] = {langs[i]: round(float(mat[i, j]), 4) for i in range(m)}
    # off-diagonal mean per query language (all other 22 languages as corpus)
    off = {langs[i]: round(float(np.mean([mat[i, j] for j in range(m) if j != i])), 4) for i in range(m)}
    return {
        "dataset": "IN22-Conv sample (general-domain conversation, CC-BY-4.0)",
        "n_sentences": len(sample), "n_languages": m, "instruction": instruction, "dims": dims or 2048,
        "languages": langs, "top1_matrix": mat.round(4).tolist(), "mrr_matrix": mrr.round(4).tolist(),
        "top1_to_target": per_target, "top1_mean_vs_all_other_languages": off,
        "embed_seconds": round(time.time() - t0, 1),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download")
    d.add_argument("--n", type=int, default=150)
    d.add_argument("--seed", type=int, default=2026)
    sub.add_parser("langid")
    a = ap.parse_args(argv)
    if a.cmd == "download":
        meta = download(a.n, a.seed)
        print(json.dumps({k: v for k, v in meta.items() if k != "sample_ids"}, indent=2))
    elif a.cmd == "langid":
        res = eval_langid()
        print(json.dumps({k: v for k, v in res.items() if k != "per_language"}, indent=2, ensure_ascii=False))
        for lang, v in res["per_language"].items():
            print(f"{lang:5s} acc={v['accuracy']:.3f} script={v['script_accuracy']:.3f} {v['top_predictions']}")


if __name__ == "__main__":
    main()
