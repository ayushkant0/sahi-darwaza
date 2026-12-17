"""Text normalisation helpers (rule-based, no models).

normalize()      NFC, remove invisible/format characters, collapse whitespace, keep emoji.
light_normalize() NFC + invisible removal, but keeps line breaks (used for masking so the
                 desk view keeps the citizen's paragraphs).
ascii_digits()   map every Unicode decimal digit (Devanagari, Bengali, ..., Ol Chiki,
                 Meetei Mayek, Arabic-Indic, Extended Arabic-Indic, full-width ...) to ASCII.
                 Length-preserving: index i in the output is index i in the input.
"""
from __future__ import annotations

import re
import unicodedata

__all__ = ["normalize", "light_normalize", "ascii_digits", "strip_invisible", "INVISIBLE_CHARS"]

ZWNJ = "‌"
ZWJ = "‍"

# Characters that are always removed: zero-width space, word joiner, BOM/ZWNBSP, soft hyphen,
# Mongolian vowel separator, directional marks/embeddings/isolates, Arabic letter mark,
# invisible math operators, interlinear annotation, object replacement.
INVISIBLE_CHARS = frozenset(
    "​⁠﻿­᠎‎‏‪‫‬‭‮"
    "⁦⁧⁨⁩؜⁡⁢⁣⁤￹￺￻￼"
)

# Whitespace-like characters that become a plain space (newlines handled separately).
_SPACE_LIKE = re.compile(r"[\t\x0b\x0c   -   　  ]")
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")
_MULTI_SPACE = re.compile(r" {2,}")
_WS = re.compile(r"\s+")


def _joiner_context_ok(prev: str, nxt: str) -> bool:
    """Keep ZWJ/ZWNJ only between two non-space characters where at least one side is a
    non-ASCII letter, mark or symbol (Indic conjunct/half-form control, Malayalam chillu,
    Persian/Urdu non-joiner, emoji ZWJ sequences). Everywhere else they are noise."""
    if not prev or not nxt or prev.isspace() or nxt.isspace():
        return False
    if prev in (ZWJ, ZWNJ) or nxt in (ZWJ, ZWNJ):
        return False
    for ch in (prev, nxt):
        if ord(ch) > 0x7F:
            cat = unicodedata.category(ch)
            if cat[0] in ("L", "M", "S") or ch == "️":
                return True
    return False


def strip_invisible(text: str) -> str:
    """Remove invisible format characters; keep meaningful ZWJ/ZWNJ (see _joiner_context_ok)."""
    if not text:
        return ""
    out: list[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        if ch in INVISIBLE_CHARS:
            continue
        if ch in (ZWJ, ZWNJ):
            prev = out[-1] if out else ""
            # look ahead past further invisibles
            j = i + 1
            while j < n and (text[j] in INVISIBLE_CHARS):
                j += 1
            nxt = text[j] if j < n else ""
            if _joiner_context_ok(prev, nxt):
                out.append(ch)
            continue
        out.append(ch)
    return "".join(out)


def light_normalize(text: str) -> str:
    """NFC + invisible removal + control removal + space-like chars to ' ', keeping '\\n'.
    Runs of spaces collapse; runs of 3+ blank lines collapse to one blank line."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if not text:
        return ""
    t = unicodedata.normalize("NFC", text)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = _SPACE_LIKE.sub(" ", t)
    t = _CONTROL.sub("", t)
    t = strip_invisible(t)
    t = _MULTI_SPACE.sub(" ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def normalize(text: str) -> str:
    """NFC, strip zero-width/format characters, collapse all whitespace to single spaces,
    keep emoji and all letters. Never raises; non-str input is coerced."""
    t = light_normalize(text)
    return _WS.sub(" ", t).strip()


def _build_digit_table() -> dict[int, str]:
    table: dict[int, str] = {}
    for cp in range(0x80, 0x1FBFA):
        ch = chr(cp)
        if unicodedata.category(ch) == "Nd":
            try:
                table[cp] = str(unicodedata.decimal(ch))
            except (TypeError, ValueError):
                pass
    return table


_DIGIT_TABLE = _build_digit_table()


def ascii_digits(text: str) -> str:
    """Map every non-ASCII Unicode decimal digit (category Nd) to its ASCII digit.

    Covers Devanagari ०-९, Bengali ০-৯, Gurmukhi ੦-੯, Gujarati ૦-૯, Odia ୦-୯, Tamil ௦-௯,
    Telugu ౦-౯, Kannada ೦-೯, Malayalam ൦-൯, Ol Chiki ᱐-᱙, Meetei Mayek ꯰-꯹,
    Arabic-Indic ٠-٩, Extended Arabic-Indic ۰-۹, full-width ０-９ and every other Nd digit.
    One character in, one character out, so offsets are preserved."""
    if not text:
        return ""
    return text.translate(_DIGIT_TABLE)
