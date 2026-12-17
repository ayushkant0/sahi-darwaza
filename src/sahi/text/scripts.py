"""Script detection from Unicode block shares (no models).

Only letters and combining marks (Unicode categories L* and M*) are counted; digits,
punctuation, symbols and emoji are ignored.
"""
from __future__ import annotations

import bisect
import unicodedata
from dataclasses import dataclass, field

__all__ = ["ScriptInfo", "detect_script", "script_of", "CONTRACT_SCRIPTS", "INDIC_SCRIPTS", "word_scripts"]

# Names exposed in ScriptInfo.main (CONTRACTS section 3). Anything else -> "Other" in .main,
# while .fine keeps the precise block name (e.g. "Dogra", "Tirhuta", "Sinhala").
CONTRACT_SCRIPTS = (
    "Devanagari", "Bengali", "Gurmukhi", "Gujarati", "Oriya", "Tamil", "Telugu",
    "Kannada", "Malayalam", "Ol_Chiki", "Meetei_Mayek", "Arabic", "Latin", "Other",
)
INDIC_SCRIPTS = frozenset({
    "Devanagari", "Bengali", "Gurmukhi", "Gujarati", "Oriya", "Tamil", "Telugu", "Kannada",
    "Malayalam", "Ol_Chiki", "Meetei_Mayek", "Arabic", "Dogra", "Tirhuta", "Takri", "Sharada",
    "Khudawadi", "Kaithi", "Modi", "Grantha", "Newa", "Syloti_Nagri", "Chakma", "Lepcha", "Limbu",
})

# (start, end_inclusive, name). Sorted by start; non-overlapping.
_RANGES: list[tuple[int, int, str]] = sorted([
    (0x0041, 0x005A, "Latin"), (0x0061, 0x007A, "Latin"), (0x00AA, 0x00AA, "Latin"),
    (0x00BA, 0x00BA, "Latin"), (0x00C0, 0x024F, "Latin"), (0x0250, 0x02AF, "Latin"),
    (0x1D00, 0x1DBF, "Latin"), (0x1E00, 0x1EFF, "Latin"), (0x2C60, 0x2C7F, "Latin"),
    (0xA720, 0xA7FF, "Latin"), (0xAB30, 0xAB6F, "Latin"), (0xFF21, 0xFF3A, "Latin"),
    (0xFF41, 0xFF5A, "Latin"),
    (0x0300, 0x036F, "Combining"),  # combining diacritics: inherit neighbour (handled below)
    (0x0370, 0x03FF, "Greek"), (0x0400, 0x052F, "Cyrillic"), (0x0530, 0x058F, "Armenian"),
    (0x0590, 0x05FF, "Hebrew"),
    (0x0600, 0x06FF, "Arabic"), (0x0750, 0x077F, "Arabic"), (0x0870, 0x089F, "Arabic"),
    (0x08A0, 0x08FF, "Arabic"), (0xFB50, 0xFDFF, "Arabic"), (0xFE70, 0xFEFF, "Arabic"),
    (0x0900, 0x097F, "Devanagari"), (0xA8E0, 0xA8FF, "Devanagari"), (0x1CD0, 0x1CFF, "Devanagari"),
    (0x11B00, 0x11B5F, "Devanagari"),
    (0x0980, 0x09FF, "Bengali"), (0x0A00, 0x0A7F, "Gurmukhi"), (0x0A80, 0x0AFF, "Gujarati"),
    (0x0B00, 0x0B7F, "Oriya"), (0x0B80, 0x0BFF, "Tamil"), (0x11FC0, 0x11FFF, "Tamil"),
    (0x0C00, 0x0C7F, "Telugu"), (0x0C80, 0x0CFF, "Kannada"), (0x0D00, 0x0D7F, "Malayalam"),
    (0x0D80, 0x0DFF, "Sinhala"), (0x0E00, 0x0E7F, "Thai"), (0x0E80, 0x0EFF, "Lao"),
    (0x0F00, 0x0FFF, "Tibetan"), (0x1000, 0x109F, "Myanmar"), (0x10A0, 0x10FF, "Georgian"),
    (0x1100, 0x11FF, "Hangul"), (0x1780, 0x17FF, "Khmer"), (0x1900, 0x194F, "Limbu"),
    (0x1C00, 0x1C4F, "Lepcha"), (0x1C50, 0x1C7F, "Ol_Chiki"),
    (0x3040, 0x30FF, "Kana"), (0x3400, 0x4DBF, "Han"), (0x4E00, 0x9FFF, "Han"),
    (0xA800, 0xA82F, "Syloti_Nagri"), (0xAAE0, 0xAAFF, "Meetei_Mayek"), (0xABC0, 0xABFF, "Meetei_Mayek"),
    (0xAC00, 0xD7AF, "Hangul"),
    (0x11080, 0x110CF, "Kaithi"), (0x11100, 0x1114F, "Chakma"), (0x11180, 0x111DF, "Sharada"),
    (0x112B0, 0x112FF, "Khudawadi"), (0x11300, 0x1137F, "Grantha"), (0x11400, 0x1147F, "Newa"),
    (0x11480, 0x114DF, "Tirhuta"), (0x11600, 0x1165F, "Modi"), (0x11680, 0x116CF, "Takri"),
    (0x11800, 0x1184F, "Dogra"),
])
_STARTS = [r[0] for r in _RANGES]


def script_of(ch: str) -> str | None:
    """Fine-grained script name for one letter/mark, or None if it is not a letter/mark.
    Combining diacritics (U+0300-036F) return "Combining" (callers attach them to the
    previous letter's script)."""
    cat = unicodedata.category(ch)
    if cat[0] not in ("L", "M"):
        return None
    cp = ord(ch)
    i = bisect.bisect_right(_STARTS, cp) - 1
    if i >= 0:
        start, end, name = _RANGES[i]
        if start <= cp <= end:
            return name
    return "Other"


@dataclass
class ScriptInfo:
    main: str                                   # one of CONTRACT_SCRIPTS
    shares: dict[str, float] = field(default_factory=dict)   # fine script -> share of letters
    fine: str = "Other"                         # precise block name of the top script
    n_letters: int = 0
    mixed: bool = False                         # second script holds >= 20% of letters

    def to_dict(self) -> dict:
        return {"main": self.main, "shares": dict(self.shares), "fine": self.fine,
                "n_letters": self.n_letters, "mixed": self.mixed}


def _letter_scripts(text: str):
    prev = None
    for ch in text:
        s = script_of(ch)
        if s is None:
            prev = None
            continue
        if s == "Combining":
            if prev is None:
                continue
            s = prev
        prev = s
        yield s


def detect_script(text: str) -> ScriptInfo:
    """Share of each script among letters+marks. main = top script mapped to the contract
    names (rare scripts -> "Other", see .fine). Empty / no letters -> main "Other", shares {}."""
    if not text:
        return ScriptInfo(main="Other", shares={}, fine="Other", n_letters=0, mixed=False)
    counts: dict[str, int] = {}
    for s in _letter_scripts(text):
        counts[s] = counts.get(s, 0) + 1
    total = sum(counts.values())
    if total == 0:
        return ScriptInfo(main="Other", shares={}, fine="Other", n_letters=0, mixed=False)
    shares = {k: round(v / total, 4) for k, v in sorted(counts.items(), key=lambda kv: -kv[1])}
    ordered = list(shares.items())
    fine = ordered[0][0]
    main = fine if fine in CONTRACT_SCRIPTS else "Other"
    mixed = len(ordered) > 1 and ordered[1][1] >= 0.2
    return ScriptInfo(main=main, shares=shares, fine=fine, n_letters=total, mixed=mixed)


def word_scripts(tokens: list[str]) -> dict[str, int]:
    """Count words by their dominant script (used for mixed-script decisions)."""
    out: dict[str, int] = {}
    for tok in tokens:
        c: dict[str, int] = {}
        for s in _letter_scripts(tok):
            c[s] = c.get(s, 0) + 1
        if c:
            top = max(c.items(), key=lambda kv: kv[1])[0]
            out[top] = out.get(top, 0) + 1
    return out
