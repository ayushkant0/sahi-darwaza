"""Security / data-protection checks on knowledge packs, demo data and eval data (owner: security reviewer).

* every pack YAML parses with yaml.safe_load (no python tags, no aliases bombs);
* cards are plain markdown: no raw HTML, no script/javascript:/data: URLs;
* helpline/portal URLs are https (or tel:);
* the demo inbox is synthetic (every row flagged) and its identifiers do not look like real personal data;
* public eval data carries no e-mail addresses or Aadhaar-like numbers.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "data" / "packs"
DEMO = ROOT / "data" / "demo"
EVAL = ROOT / "data" / "eval"


def _yaml_files() -> list[Path]:
    return sorted(p for p in PACKS.rglob("*") if p.suffix in (".yaml", ".yml")) if PACKS.is_dir() else []


def test_pack_yaml_is_safe_loadable():
    files = _yaml_files()
    if not files:
        pytest.skip("no pack YAML yet")
    bad = []
    for p in files:
        raw = p.read_text(encoding="utf-8")
        if re.search(r"!!python|!!binary|tag:yaml\.org,2002:python", raw):
            bad.append(f"{p.relative_to(ROOT)}: python/binary tag")
        if raw.count("*") and re.search(r"^\s*\w+:\s*&\w+", raw, re.M) and raw.count("&") > 50:
            bad.append(f"{p.relative_to(ROOT)}: many YAML anchors (alias bomb?)")
        try:
            yaml.safe_load(raw)
        except yaml.YAMLError as e:
            bad.append(f"{p.relative_to(ROOT)}: {str(e).splitlines()[0][:80]}")
    assert not bad, "\n".join(bad)


HTML_IN_MD = re.compile(r"<\s*(script|iframe|img|svg|object|embed|style|link|meta|form|input|a\s|div|span)\b|"
                        r"\bon[a-z]+\s*=|javascript:|vbscript:|data:text/html", re.I)


def test_cards_are_plain_markdown():
    cards = sorted((PACKS).rglob("cards/**/*.md")) if PACKS.is_dir() else []
    if not cards:
        pytest.skip("no cards yet")
    bad = [str(p.relative_to(ROOT)) for p in cards if HTML_IN_MD.search(p.read_text(encoding="utf-8"))]
    assert not bad, "cards with HTML or script URLs: " + ", ".join(bad)


def _walk(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def test_pack_urls_are_https_or_tel():
    files = _yaml_files()
    if not files:
        pytest.skip("no pack YAML yet")
    bad = []
    for p in files:
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        for path, v in _walk(data):
            if isinstance(v, str) and re.search(r"(^|\.)(url|source_url|href|link)$", path.split("[")[0]):
                if v and not re.match(r"^(https://|tel:)", v.strip()):
                    bad.append(f"{p.relative_to(ROOT)}:{path} = {v[:60]!r}")
    assert not bad, "non-https URLs:\n" + "\n".join(bad[:30])


# ----------------------------------------------------------------------------------- demo / eval data

def _jsonl(p: Path) -> list[dict]:
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def test_demo_seed_is_all_synthetic():
    p = DEMO / "seed_complaints.jsonl"
    if not p.is_file():
        pytest.skip("no demo seed yet")
    rows = _jsonl(p)
    assert rows, "seed file empty"
    not_flagged = [r.get("id", i) for i, r in enumerate(rows) if r.get("synthetic") is not True]
    assert not not_flagged, f"{len(not_flagged)} demo rows lack synthetic=true, e.g. {not_flagged[:5]}"


EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SAFE_EMAIL_DOMAINS = re.compile(r"@(example\.(com|org|net|in)|[a-z0-9.-]+\.(example|test|invalid))$", re.I)
AADHAAR_LIKE = re.compile(r"(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)")

_VERHOEFF_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
               [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
               [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
               [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_VERHOEFF_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
               [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
               [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def _verhoeff_ok(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def _public_text_files() -> list[Path]:
    files = []
    if DEMO.is_dir():
        files += [p for p in DEMO.rglob("*") if p.suffix in (".jsonl", ".json", ".csv")]
    if EVAL.is_dir():
        files += [p for p in EVAL.rglob("*") if p.suffix in (".jsonl", ".json", ".csv")
                  and "raw" not in p.relative_to(EVAL).parts and "in22" not in p.relative_to(EVAL).parts]
    return files


def test_public_data_has_no_real_looking_emails():
    files = _public_text_files()
    if not files:
        pytest.skip("no demo/eval data yet")
    bad = []
    for p in files:
        for m in EMAIL.finditer(p.read_text(encoding="utf-8", errors="replace")):
            e = m.group(0)
            if "@" in e and not SAFE_EMAIL_DOMAINS.search(e) and not re.search(r"@ok\w+$|@ybl$|@paytm$|@upi$|@ax\w+$|@ib\w+$", e):
                bad.append(f"{p.relative_to(ROOT)}: {e.split('@')[0][:2]}***@{e.split('@')[1]}")
    assert not bad, "e-mail addresses in public data (use example.com / .test):\n" + "\n".join(bad[:20])


def test_public_data_has_no_valid_aadhaar_numbers():
    """A 12-digit number that passes the Verhoeff checksum could be a real Aadhaar: never publish one."""
    files = _public_text_files()
    if not files:
        pytest.skip("no demo/eval data yet")
    bad = []
    for p in files:
        for m in AADHAAR_LIKE.finditer(p.read_text(encoding="utf-8", errors="replace")):
            digits = re.sub(r"\D", "", m.group(0))
            if _verhoeff_ok(digits):
                bad.append(f"{p.relative_to(ROOT)}: ****{digits[-4:]}")
    assert not bad, "checksum-valid Aadhaar-like numbers in public data:\n" + "\n".join(bad[:20])
