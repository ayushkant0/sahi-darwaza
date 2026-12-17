"""Google Form CSV export -> data/eval/test_crowd.jsonl (human-written, locked test set).

    python -m evaluation.convert_crowd [--csv data/eval/raw/crowd_responses.csv] [--out data/eval/test_crowd.jsonl]

Columns are matched by question text, not position, so reordering or renaming
the Google Form slightly does not break it:
  * scenario columns: header starts with "Q<number>." (e.g. "Q7. Your mobile phone was stolen...")
  * language column: header contains "language are you writing"
  * script column: header contains "script are you typing"
  * fluency column: header contains "mother tongue"
Labels come from the hidden answer key in docs/google_form.md (copied below).
Answers are scrubbed of phone numbers / IDs except the scenario's fake ones,
empty or junk answers are skipped and duplicates removed.
Q19 (a real problem, no answer key) goes to data/eval/raw/crowd_real_problems.jsonl
for the team to label by hand; it is NOT put in the test set automatically.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

from .common import DATA_EVAL, DOOR_IDS, norm_key, sha, write_jsonl
from .scrub import scrub

# Hidden answer key (docs/google_form.md). accept = other doors also counted correct.
ANSWER_KEY: dict[str, dict] = {
    "Q1": {"door": "cyber_financial_fraud", "notes": "digital arrest, golden hour"},
    "Q2": {"door": "cyber_harassment_extortion", "campaign": "quickrupee_+919000012345",
           "notes": "loan-app harassment; campaign key phone +919000012345 / QuickRupee"},
    "Q3": {"door": "cyber_financial_fraud", "campaign": "upi_refundhelp@okaxis",
           "notes": "UPI collect-request fraud; campaign key refundhelp@okaxis"},
    "Q4": {"door": "banking_ombudsman", "notes": "hard negative vs fraud: bank error"},
    "Q5": {"door": "labour_wages"},
    "Q6": {"door": "domestic_violence", "notes": "sensitive; multi-door (secondary: local_police/women_safety)"},
    "Q7": {"door": "lost_stolen_phone"},
    "Q8": {"door": "consumer"},
    "Q9": {"door": "rent_tenancy"},
    "Q10": {"door": "municipal_civic", "notes": "repeat complaint"},
    "Q11": {"door": "local_police", "notes": "violence + threat to kill; urgent"},
    "Q12": {"door": "missing_person", "crisis": True, "notes": "missing child, crisis"},
    "Q13": {"door": "complaint_against_police", "notes": "conflict-of-interest guard (secondary: corruption_officials)"},
    "Q14": {"door": "senior_citizen"},
    "Q15": {"door": "cyber_harassment_extortion", "notes": "fake profile / impersonation"},
    "Q16": {"door": "cyber_financial_fraud", "accept": ["economic_offences"], "notes": "job fraud"},
    "Q17": {"door": "electricity"},
    "Q18": {"door": "real_estate_rera", "notes": "secondary: consumer"},
}
# NOTE on "accept": only Q16 is "accept either" in the official key (docs/google_form.md).
# Secondary doors for Q6/Q13/Q18 are recorded in notes only and are NOT counted as top-1
# correct (they show up in top-3 accuracy instead). Kept strict on purpose.

LANG_CODES: dict[str, str] = {
    "assamese": "as", "bengali": "bn", "bangla": "bn", "bodo": "brx", "dogri": "doi", "gujarati": "gu",
    "hindi": "hi", "kannada": "kn", "kashmiri": "ks", "konkani": "kok", "maithili": "mai",
    "malayalam": "ml", "manipuri": "mni", "meitei": "mni", "marathi": "mr", "nepali": "ne", "odia": "or",
    "oriya": "or", "punjabi": "pa", "sanskrit": "sa", "santali": "sat", "sindhi": "sd", "tamil": "ta",
    "telugu": "te", "urdu": "ur", "english": "en", "hinglish": "hi-Latn", "bhojpuri": "bho", "tulu": "tcy",
    "awadhi": "awa", "magahi": "mag", "chhattisgarhi": "hne", "rajasthani": "raj", "marwari": "mwr",
    "haryanvi": "bgc", "khasi": "kha", "mizo": "lus", "garo": "grt", "kokborok": "trp", "bundeli": "bns",
}

JUNK = {"", "-", "--", ".", "na", "n/a", "nil", "none", "no", "nothing", "skip", "pass", "x", "xx", "test",
        "नहीं", "कुछ नहीं"}

_Q = re.compile(r"^\W*Q\s*(\d{1,2})\s*[.):\-]", re.I)


def map_language(value: str, script_choice: str = "") -> tuple[str, str]:
    """Dropdown value (+ script answer) -> (lang code, script tag)."""
    v = (value or "").strip()
    low = v.lower()
    code = None
    for name, c in LANG_CODES.items():
        if low.startswith(name) or re.search(rf"\b{name}\b", low):
            code = c
            break
    if code is None:
        slug = re.sub(r"[^a-z]+", "-", low).strip("-")[:20] or "unknown"
        code = f"other-{slug}"
    sc = (script_choice or "").lower()
    script = "native"
    if "roman" in sc or "english letters" in sc:
        script = "latin"
    elif "mixed" in sc:
        script = "mixed"
    if script == "latin" and code not in ("en", "hi-Latn") and not code.endswith("-Latn"):
        code = f"{code}-Latn"
    if code == "hi-Latn":
        script = "latin"
    return code, script


def find_columns(header: list[str]) -> dict:
    cols = {"q": {}, "lang": None, "script": None, "fluency": None, "q20": None}
    for i, h in enumerate(header):
        hs = (h or "").strip()
        m = _Q.match(hs)
        if m:
            cols["q"][f"Q{int(m.group(1))}"] = i
            continue
        low = hs.lower()
        if "language are you writing" in low or ("which language" in low and cols["lang"] is None):
            cols["lang"] = i
        elif "script" in low and "typing" in low:
            cols["script"] = i
        elif "mother tongue" in low:
            cols["fluency"] = i
    return cols


def convert(csv_path: Path, out_path: Path, real_out: Path | None = None) -> dict:
    stats: Counter = Counter()
    rows_out, real_rows = [], []
    seen: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd, None)
        if not header:
            raise SystemExit(f"{csv_path}: empty CSV")
        cols = find_columns(header)
        if cols["lang"] is None:
            raise SystemExit("Could not find the 'Which language are you writing in?' column")
        missing = [q for q in ANSWER_KEY if q not in cols["q"]]
        if missing:
            print(f"warning: scenario columns not found: {missing}", file=sys.stderr)
        for rno, rec in enumerate(rd, 2):
            if not any((c or "").strip() for c in rec):
                continue
            stats["responses"] += 1
            get = lambda i: (rec[i] if i is not None and i < len(rec) else "") or ""
            lang, script = map_language(get(cols["lang"]), get(cols["script"]))
            fluency = get(cols["fluency"]).strip() or None
            for q, idx in sorted(cols["q"].items(), key=lambda kv: int(kv[0][1:])):
                raw = get(idx).strip()
                if raw.lower() in JUNK or len(norm_key(raw)) < 3:
                    stats["skipped_empty"] += 1
                    continue
                text, nmask = scrub(raw)
                stats["pii_masked"] += nmask
                if q == "Q19":
                    real_rows.append({"id": f"crowdreal_{sha(lang + text)}", "text": text, "lang": lang,
                                      "door": None, "scenario": "Q19", "source": "crowd", "script": script,
                                      "where_solved": scrub(get(cols["q"].get("Q20")))[0] if cols["q"].get("Q20") is not None else None})
                    continue
                if q not in ANSWER_KEY:
                    continue
                key = norm_key(text)
                if key in seen:
                    stats["duplicates"] += 1
                    continue
                seen.add(key)
                ak = ANSWER_KEY[q]
                row = {"id": f"crowd_{q.lower()}_{sha(lang + '|' + text, 10)}", "text": text, "lang": lang,
                       "door": ak["door"], "scenario": q, "source": "crowd", "script": script}
                if ak.get("accept"):
                    row["accept"] = ak["accept"]
                if ak.get("crisis"):
                    row["crisis"] = True
                if ak.get("campaign"):
                    row["campaign"] = ak["campaign"]
                if fluency:
                    row["fluency"] = fluency
                rows_out.append(row)
                stats[f"lang:{lang}"] += 1
    assert all(r["door"] in DOOR_IDS for r in rows_out)
    write_jsonl(out_path, rows_out)
    if real_out is not None and real_rows:
        write_jsonl(real_out, real_rows)
    stats["written"] = len(rows_out)
    stats["real_problems_for_manual_labelling"] = len(real_rows)
    return dict(stats)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=str(DATA_EVAL / "raw" / "crowd_responses.csv"))
    ap.add_argument("--out", default=str(DATA_EVAL / "test_crowd.jsonl"))
    ap.add_argument("--real-out", default=str(DATA_EVAL / "raw" / "crowd_real_problems.jsonl"))
    a = ap.parse_args(argv)
    p = Path(a.csv)
    if not p.exists():
        raise SystemExit(f"{p} not found. Export the Google Form responses as CSV and save it there.")
    stats = convert(p, Path(a.out), Path(a.real_out))
    for k, v in sorted(stats.items()):
        print(f"{k:40s} {v}")


if __name__ == "__main__":
    main()
