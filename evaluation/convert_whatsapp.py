"""WhatsApp / SMS replies (plain text) -> locked human test sets.

    python -m evaluation.convert_whatsapp [--raw data/eval/raw] [--dry-run]

Inputs (all optional, in data/eval/raw/, git-ignored):
  team_replies.txt      teammate's list, one complaint per line:  "<door number 1-31> - <complaint>"
  friends_replies.txt   friends' replies: "Language: Tamil" then "<situation 1-18> - <sentence>"
  friends_*.txt, WhatsApp Chat*.txt   more friend replies (e.g. WhatsApp "Export chat" files)
  crowd_responses.csv   Google Form export, if one was used (merged into the crowd set)
  team_test.csv         CSV-format team items, if any (merged into the team set)

Outputs:
  data/eval/test_team.jsonl    door labels = the number the teammate wrote (door list in docs/HELP_US_TEST.md)
  data/eval/test_crowd.jsonl   door labels = hidden answer key of the 18 situations (convert_crowd.ANSWER_KEY)
  data/eval/raw/whatsapp_review.txt   every line that was NOT used, with the reason, for a human to check

Parsing is deliberately forgiving about how people type ("3 - ...", "3. ...", "3) ...", "Q3: ...",
Devanagari digits, WhatsApp export prefixes like "[17/12/26, 2:31 pm] Name: ") and strict about
labels: a line without a number in range is never guessed, it goes to the review file.
Sender names and phone numbers are never written to the outputs (numbers are masked by scrub()).
Language: the "Language:" line the friend wrote, script-adjusted (Hindi typed in English letters ->
hi-Latn); if a friend gave none, and for all team lines, the rule-based language ID in
sahi.text.langid decides (no model is involved).
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from sahi.text.langid import guess_language

from .common import DATA_EVAL, DOOR_IDS, norm_key, read_jsonl, sha, write_jsonl
from .convert_crowd import ANSWER_KEY, JUNK, map_language
from .scrub import scrub

# Door numbers exactly as listed to the teammate in docs/HELP_US_TEST.md (and the Hinglish copy).
TEAM_DOOR_ORDER: list[str] = [
    "local_police", "cyber_financial_fraud", "cyber_harassment_extortion", "women_safety",
    "domestic_violence", "child_protection", "missing_person", "road_accident_traffic",
    "lost_stolen_phone", "economic_offences", "human_trafficking_bonded_labour", "drugs_narcotics",
    "sc_st_atrocity", "complaint_against_police", "corruption_officials", "consumer",
    "banking_ombudsman", "insurance", "telecom_spam", "labour_wages", "municipal_civic", "electricity",
    "land_revenue", "rent_tenancy", "family_matrimonial", "senior_citizen", "real_estate_rera",
    "govt_services_grievance", "mental_health_crisis", "legal_aid", "not_a_complaint",
]
assert len(TEAM_DOOR_ORDER) == 31 and len(set(TEAM_DOOR_ORDER)) == 31
assert all(d in DOOR_IDS for d in TEAM_DOOR_ORDER), "TEAM_DOOR_ORDER out of sync with the pack"

# A door the teammate filed under 29 is a crisis by construction (self-harm / deep distress).
TEAM_CRISIS_DOORS = {"mental_health_crisis"}

_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# WhatsApp export / copy prefixes:
#   "[17/12/26, 2:31:05 PM] Name: msg"   "17/12/2026, 14:31 - Name: msg"   "[2:31 pm, 17/12/2026] Name: msg"
_WA_PREFIX = re.compile(
    r"^\s*\[?\s*(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4},?\s*\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?\s?m\.?)?"
    r"|\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?\s?m\.?)?,?\s*\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})\s*\]?\s*(?:[-–]\s*)?"
    r"(?:[^:\n]{1,40}?:\s)?", re.I)
_SYSTEM = re.compile(r"(<media omitted>|end-to-end encrypted|this message was deleted|missed (voice|video) call"
                     r"|joined using this group|created group|added you|changed the subject|<attached:)", re.I)
_LANG_LINE = re.compile(r"^\W*(?:language|lang|bhasha|bhaasha|भाषा)\s*[:=\-–]\s*(.+?)\s*$", re.I)
# "3 - text", "3. text", "3) text", "3: text", "Q3 - text", "#3 text", "3 – text"
_ITEM = re.compile(r"^\W{0,3}(?:q\s*|no\.?\s*|#\s*)?(\d{1,2})\s*(?:[-–—.):|]+|\s(?=\D))\s*(.+?)\s*$", re.I)
# Section header = a door line copied from the message, e.g. "> 1 Chori, maar-peet, dhamki (police station)".
# The items under it ("1. ...", "2. ...") are that door's complaints, numbered 1-3 within the section.
_HEADER = re.compile(r"^\s*>\s*(\d{1,2})\s+(\D.*)$")
_DOCS = Path(__file__).resolve().parents[1] / "docs"


def _known_headers() -> dict[str, int]:
    """Normalised door-list lines from the messages we sent (English + Hinglish) -> door number."""
    out: dict[str, int] = {}
    for name in ("HELP_US_TEST.md", "HELP_US_TEST_HINGLISH.md"):
        f = _DOCS / name
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                m = _HEADER.match(line)
                if m and 1 <= int(m.group(1)) <= 31:
                    out[norm_key(m.group(2))] = int(m.group(1))
    return out


KNOWN_HEADERS = _known_headers()
_LATIN = re.compile(r"[A-Za-z]")
_INDIC = re.compile(r"[ऀ-෿ꯀ-꯿᱐-᱿؀-ۿ]")


def _clean_line(line: str) -> tuple[str, bool]:
    """Strip a WhatsApp prefix. Returns (text, started_new_message)."""
    line = line.replace("‎", "").replace("‏", "").replace("﻿", "").rstrip("\r\n")
    m = _WA_PREFIX.match(line)
    if m and m.end() > 0:
        return line[m.end():].strip(), True
    return line.strip(), False


def _script_of(text: str) -> str:
    lat, ind = len(_LATIN.findall(text)), len(_INDIC.findall(text))
    if ind and lat:
        return "mixed" if min(lat, ind) / max(lat, ind) > 0.35 else ("native" if ind > lat else "latin")
    return "native" if ind else "latin"


def _detect(text: str) -> str:
    g = guess_language(text)
    return g.lang if g.lang and g.lang != "und" else "und"


def parse(text: str, max_n: int, sections: bool = False) -> tuple[list[dict], list[str]]:
    """Parse pasted chat text into items {n, text, lang_decl}. Returns (items, review_lines).

    sections=True (team lists): a door header line switches to section mode, where the number at the
    start of each following item is just its position inside that door's section."""
    items: list[dict] = []
    review: list[str] = []
    lang_decl: str | None = None
    section: int | None = None
    open_item: dict | None = None          # item that a wrapped continuation line may extend
    for lno, raw in enumerate(text.splitlines(), 1):
        line, new_msg = _clean_line(raw)
        if not line:
            open_item = None
            continue
        if _SYSTEM.search(line):
            continue
        lm = _LANG_LINE.match(line)
        if lm:
            lang_decl = lm.group(1).strip().strip("`*_ ")
            open_item = None
            continue
        if sections:
            hm = _HEADER.match(line.translate(_DEVA_DIGITS))
            km = _ITEM.match(line.translate(_DEVA_DIGITS))
            hn = int(hm.group(1)) if hm else (KNOWN_HEADERS.get(norm_key(km.group(2))) if km else None)
            if hm and not (1 <= hn <= max_n):
                review.append(f"line {lno}: door header {hn} outside 1-{max_n}: {line[:120]}")
                section, open_item = -1, None          # skip its items rather than mislabel them
                continue
            if hn and (hm or (km and int(km.group(1)) == hn)):
                section, open_item = hn, None
                continue
        im = _ITEM.match(line.translate(_DEVA_DIGITS))
        if im and section == -1:
            review.append(f"line {lno}: under an invalid header (ignored): {line[:120]}")
            open_item = None
            continue
        if im and section:
            body = im.group(2).strip().strip("`*_ \"'“”")
            if body:
                open_item = {"n": section, "text": body, "lang_decl": lang_decl, "line": lno}
                items.append(open_item)
            continue
        if im:
            n, body = int(im.group(1)), im.group(2).strip().strip("`*_ \"'“”")
            if 1 <= n <= max_n and body:
                open_item = {"n": n, "text": body, "lang_decl": lang_decl, "line": lno}
                items.append(open_item)
                continue
            review.append(f"line {lno}: number {n} outside 1-{max_n}: {line[:120]}")
            open_item = None
            continue
        if open_item is not None and not new_msg:
            open_item["text"] += " " + line.strip("`*_ ")      # message wrapped onto the next line
            continue
        review.append(f"line {lno}: no '<number> - ' at the start (ignored): {line[:120]}")
        open_item = None
    return items, review


def _lang_for(item: dict, fallback_detect: bool = True) -> tuple[str, str, str]:
    """(lang code, script, source) for one item."""
    text = item["text"]
    script = _script_of(text)
    if item.get("lang_decl"):
        code, _ = map_language(item["lang_decl"], "roman" if script == "latin" else "")
        if code == "en" and script == "native":          # declared English but typed in an Indic script
            code = _detect(text)
            return code, script, "detected(declared English, Indic script)"
        if code == "hi" and script == "latin":
            code = "hi-Latn"
        if code.startswith("other-") and fallback_detect:
            return _detect(text), script, f"detected(declared {item['lang_decl']!r})"
        return code, script, "declared"
    return _detect(text), script, "detected"


def _finish(rows: list[dict], seen: set[str], row: dict, stats: Counter) -> None:
    key = norm_key(row["text"])
    if key in seen:
        stats["duplicates"] += 1
        return
    seen.add(key)
    rows.append(row)


def convert_team(paths: list[Path], stats: Counter, review: list[str]) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    for p in paths:
        items, rev = parse(p.read_text(encoding="utf-8", errors="replace"), 31, sections=True)
        review += [f"{p.name}: {r}" for r in rev]
        for it in items:
            if it["text"].lower() in JUNK and TEAM_DOOR_ORDER[it["n"] - 1] != "not_a_complaint":
                stats["team_skipped_empty"] += 1
                continue
            door = TEAM_DOOR_ORDER[it["n"] - 1]
            text, nmask = scrub(it["text"])
            stats["pii_masked"] += nmask
            lang, script, src = _lang_for({"text": text, "lang_decl": it.get("lang_decl")})
            row = {"id": f"team_{sha(door + '|' + text, 10)}", "text": text, "lang": lang, "door": door,
                   "scenario": None, "source": "team", "script": script, "lang_source": src,
                   "collected_via": "whatsapp"}
            if door in TEAM_CRISIS_DOORS:
                row["crisis"] = True
            _finish(rows, seen, row, stats)
    return rows


def convert_friends(paths: list[Path], stats: Counter, review: list[str]) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    for p in paths:
        items, rev = parse(p.read_text(encoding="utf-8", errors="replace"), 18)
        review += [f"{p.name}: {r}" for r in rev]
        for it in items:
            q = f"Q{it['n']}"
            if it["text"].lower() in JUNK or len(norm_key(it["text"])) < 3:
                stats["friends_skipped_empty"] += 1
                continue
            text, nmask = scrub(it["text"])
            stats["pii_masked"] += nmask
            lang, script, src = _lang_for({"text": text, "lang_decl": it.get("lang_decl")})
            if src != "declared":
                stats["friends_lang_detected"] += 1
            ak = ANSWER_KEY[q]
            row = {"id": f"crowd_{q.lower()}_{sha(lang + '|' + text, 10)}", "text": text, "lang": lang,
                   "door": ak["door"], "scenario": q, "source": "crowd", "script": script,
                   "lang_source": src, "collected_via": "whatsapp"}
            for k in ("accept", "crisis", "campaign"):
                if ak.get(k):
                    row[k] = ak[k]
            _finish(rows, seen, row, stats)
    return rows


def _merge_csv(kind: str, raw: Path, rows: list[dict], stats: Counter) -> list[dict]:
    """Fold in the CSV-format inputs (Google Form / team CSV) if they exist."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "x.jsonl"
        if kind == "crowd" and (raw / "crowd_responses.csv").exists():
            from . import convert_crowd
            convert_crowd.convert(raw / "crowd_responses.csv", tmp, raw / "crowd_real_problems.jsonl")
        elif kind == "team" and (DATA_EVAL / "team_test.csv").exists():
            from . import convert_team
            convert_team.convert(DATA_EVAL / "team_test.csv", tmp)
        else:
            return rows
        extra = read_jsonl(tmp)
    seen = {norm_key(r["text"]) for r in rows}
    for r in extra:
        if norm_key(r["text"]) not in seen:
            r.setdefault("collected_via", "csv")
            rows.append(r)
            seen.add(norm_key(r["text"]))
            stats[f"{kind}_from_csv"] += 1
    return rows


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default=str(DATA_EVAL / "raw"))
    ap.add_argument("--dry-run", action="store_true", help="parse and report, write nothing")
    a = ap.parse_args(argv)
    raw = Path(a.raw)
    team_files = [p for p in [raw / "team_replies.txt"] if p.exists()]
    friend_files = sorted({p for pat in ("friends_replies.txt", "friends_*.txt", "WhatsApp Chat*.txt")
                           for p in raw.glob(pat)})
    if not team_files and not friend_files:
        raise SystemExit(f"nothing to convert: put team_replies.txt / friends_replies.txt in {raw}")
    stats: Counter = Counter()
    review: list[str] = []
    team = _merge_csv("team", raw, convert_team(team_files, stats, review), stats)
    crowd = _merge_csv("crowd", raw, convert_friends(friend_files, stats, review), stats)
    # Replies that did not follow the 1-18 format (e.g. a friend's own titled list), labelled by the team
    # from the writer's own title: data/eval/crowd_labelled.jsonl (tracked, label_source on every row).
    lab = DATA_EVAL / "crowd_labelled.jsonl"
    if lab.exists():
        seen = {norm_key(r["text"]) for r in crowd}
        for r in read_jsonl(lab):
            if norm_key(r["text"]) not in seen:
                crowd.append(r)
                seen.add(norm_key(r["text"]))
                stats["crowd_team_labelled"] += 1
    stats["team_written"], stats["crowd_written"] = len(team), len(crowd)
    stats["review_lines"] = len(review)
    for r in team:
        stats[f"team_lang:{r['lang']}"] += 1
    for r in crowd:
        stats[f"crowd_lang:{r['lang']}"] += 1
    if not a.dry_run:
        if team:
            write_jsonl(DATA_EVAL / "test_team.jsonl", team)
        if crowd:
            write_jsonl(DATA_EVAL / "test_crowd.jsonl", crowd)
        (raw / "whatsapp_review.txt").write_text("\n".join(review) + "\n", encoding="utf-8")
    missing = [f"{i + 1}:{d}" for i, d in enumerate(TEAM_DOOR_ORDER) if not any(r["door"] == d for r in team)]
    for k, v in sorted(stats.items()):
        print(f"{k:40s} {v}")
    if team and missing:
        print(f"note: no team items for doors {', '.join(missing)}", file=sys.stderr)
    if review:
        print(f"note: {len(review)} line(s) not used; see {raw / 'whatsapp_review.txt'}", file=sys.stderr)
    return dict(stats)


if __name__ == "__main__":
    main()
