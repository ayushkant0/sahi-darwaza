"""Team-written test CSV -> data/eval/test_team.jsonl (human-written, locked test set).

    python -m evaluation.convert_team [--csv data/eval/team_test.csv] [--out data/eval/test_team.jsonl]

CSV columns (see data/eval/team_test_template.csv and data/eval/HOW_TO_WRITE_TESTS.md):
    id,text,lang,door,scenario,pair_id,notes,crisis,accept
Required: text, lang, door. `crisis` is yes/no (blank = no). `accept` is an optional
";"-separated list of other doors that also count as correct (use rarely).
Rows with errors are reported and skipped; nothing is silently "fixed".
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from .common import DATA_EVAL, DOOR_IDS, norm_key, sha, write_jsonl
from .scrub import scrub

VALID_LANGS = {"hi", "en", "hi-Latn", "mr", "bn", "ta", "te", "kn", "ml", "gu", "pa", "or", "as", "ur", "ne",
               "mai", "sat", "mni", "ks", "sd", "kok", "doi", "brx", "sa", "bho"}
YES = {"y", "yes", "true", "1", "haan", "हाँ"}


def convert(csv_path: Path, out_path: Path) -> dict:
    stats: Counter = Counter()
    errors: list[str] = []
    out: list[dict] = []
    seen_ids: set[str] = set()
    seen_text: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        need = {"text", "lang", "door"}
        if not rd.fieldnames or not need <= {f.strip() for f in rd.fieldnames}:
            raise SystemExit(f"{csv_path}: header must include {sorted(need)}; got {rd.fieldnames}")
        for rno, raw in enumerate(rd, 2):
            r = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
            if not any(r.values()):
                continue
            text, lang, door = r.get("text", ""), r.get("lang", ""), r.get("door", "")
            if text.startswith("#") or r.get("id", "").startswith("#"):
                stats["comment_rows"] += 1
                continue
            if not text:
                errors.append(f"row {rno}: empty text")
                continue
            if door not in DOOR_IDS:
                errors.append(f"row {rno}: unknown door {door!r}")
                continue
            if lang not in VALID_LANGS:
                errors.append(f"row {rno}: unknown lang {lang!r} (use hi, en, hi-Latn, ...)")
                continue
            accept = [d.strip() for d in r.get("accept", "").replace(",", ";").split(";") if d.strip()]
            bad = [d for d in accept if d not in DOOR_IDS]
            if bad:
                errors.append(f"row {rno}: unknown door(s) in accept: {bad}")
                continue
            text, nmask = scrub(text)
            stats["pii_masked"] += nmask
            key = norm_key(text)
            if key in seen_text:
                errors.append(f"row {rno}: duplicate text (skipped)")
                stats["duplicates"] += 1
                continue
            seen_text.add(key)
            rid = r.get("id") or f"team_{sha(lang + '|' + text, 10)}"
            if rid in seen_ids:
                rid = f"{rid}_{sha(text, 6)}"
            seen_ids.add(rid)
            row = {"id": rid, "text": text, "lang": lang, "door": door,
                   "scenario": r.get("scenario") or None, "source": "team"}
            if r.get("pair_id"):
                row["pair_id"] = r["pair_id"]
            if r.get("notes"):
                row["notes"] = r["notes"]
            if r.get("crisis", "").lower() in YES:
                row["crisis"] = True
            if accept:
                row["accept"] = accept
            out.append(row)
            stats[f"lang:{lang}"] += 1
            stats[f"door:{door}"] += 1
    write_jsonl(out_path, out)
    stats["written"] = len(out)
    stats["errors"] = len(errors)
    for e in errors:
        print("  " + e, file=sys.stderr)
    missing = [d for d in DOOR_IDS if stats.get(f"door:{d}", 0) == 0]
    if missing:
        print(f"note: no test items yet for doors: {', '.join(missing)}", file=sys.stderr)
    return dict(stats)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=str(DATA_EVAL / "team_test.csv"))
    ap.add_argument("--out", default=str(DATA_EVAL / "test_team.jsonl"))
    a = ap.parse_args(argv)
    p = Path(a.csv)
    if not p.exists():
        raise SystemExit(f"{p} not found. Copy data/eval/team_test_template.csv to {p} and fill it in.")
    stats = convert(p, Path(a.out))
    for k, v in sorted(stats.items()):
        if not k.startswith("door:"):
            print(f"{k:30s} {v}")


if __name__ == "__main__":
    main()
