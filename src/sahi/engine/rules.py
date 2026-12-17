"""Non-AI rules used by the engine: keyword matching, input quality flags, recency.

All deterministic (regex + arithmetic). No model, no language-ID library.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import regex

_WORDCH = r"[\p{L}\p{M}\p{N}]"
_LATIN_KW = regex.compile(r"^[\p{Latin}\p{N}\p{P}\p{Zs}₹$*]+$")


def _kw_pattern(kw: str) -> str | None:
    k = kw.strip().casefold()
    prefix = k.endswith("*")
    k = k.rstrip("*").strip()
    if not k:
        return None
    body = r"\s+".join(regex.escape(part) for part in k.split())
    left = f"(?<!{_WORDCH})" if regex.match(_WORDCH, k[0]) else ""
    latin = bool(_LATIN_KW.match(k))
    # Latin words match whole words unless they end in '*'; Indic words match as prefixes (inflection).
    right = "" if (prefix or not latin or not regex.match(_WORDCH, k[-1])) else f"(?!{_WORDCH})"
    return f"{left}{body}{right}"


@dataclass(frozen=True)
class KeywordHit:
    group: str
    keyword: str
    matched: str
    lang: str


class KeywordMatcher:
    """Matches many keyword groups at once. ``groups``: {group: [(lang, keyword), ...]}."""

    def __init__(self, groups: dict[str, Iterable[tuple[str, str]]]):
        self._pats: dict[str, list[tuple[regex.Pattern, str, str]]] = {}
        for g, items in groups.items():
            pats = []
            seen = set()
            for lang, kw in items:
                p = _kw_pattern(kw)
                if p and p not in seen:
                    seen.add(p)
                    pats.append((regex.compile(p, regex.V1), kw, lang))
            if pats:
                self._pats[g] = pats

    @property
    def groups(self) -> list[str]:
        return list(self._pats)

    def find(self, text: str, *, first_only: bool = True) -> list[KeywordHit]:
        t = text.casefold()
        out = []
        for g, pats in self._pats.items():
            for pat, kw, lang in pats:
                m = pat.search(t)
                if m:
                    out.append(KeywordHit(group=g, keyword=kw, matched=m.group(0), lang=lang))
                    if first_only:
                        break
        return out


# ------------------------------------------------------------------------------------------- quality

_LETTERS = regex.compile(r"[\p{L}\p{M}]")
_WORDS = regex.compile(r"[\p{L}\p{M}]+(?:['’][\p{L}\p{M}]+)?")
_LATIN_LETTER = regex.compile(r"\p{Latin}")
_VOWELS = set("aeiouyAEIOUY")
_RUN = regex.compile(r"(.)\1{5,}")

BLOCKING_FLAGS = ("no_letters", "gibberish")      # no model call, abstain (crisis keywords still checked)


def quality_flags(text: str) -> list[str]:
    """Rule-based input-quality flags.

    no_letters : nothing alphabetic in any script
    gibberish  : keyboard mash (Latin with almost no vowels), one character repeated, tiny alphabet
    too_short  : fewer than 2 words or fewer than 8 letters
    repeated_chars : a character repeated 6+ times (non-blocking unless the text is also short)
    """
    letters = _LETTERS.findall(text)
    n = len(letters)
    if n == 0:
        return ["no_letters"]
    flags: list[str] = []
    words = _WORDS.findall(text)
    latin = [c for c in letters if _LATIN_LETTER.match(c)]
    gib = False
    if len(latin) >= 8 and len(latin) / n > 0.8:
        long_words = [w for w in words if len(w) >= 6]
        vowel_ratio = sum(1 for c in latin if c in _VOWELS) / len(latin)
        no_vowel_words = sum(1 for w in long_words if not any(c in _VOWELS for c in w))
        if vowel_ratio < 0.12 or (long_words and no_vowel_words / len(long_words) > 0.6):
            gib = True
    if n >= 10 and len(set(c.casefold() for c in letters)) / n < 0.12:
        gib = True
    if _RUN.search(text):
        flags.append("repeated_chars")
        if n < 25:
            gib = True
    if gib:
        flags.append("gibberish")
    if len(words) < 2 or n < 8:
        flags.append("too_short")
    return flags


# ------------------------------------------------------------------------------------------- recency

def _field(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def recency_hours(time_refs: Iterable[Any]) -> tuple[float | None, bool]:
    """-> (smallest known recency in hours, any_time_ref_present)."""
    best: float | None = None
    present = False
    for tr in time_refs or []:
        present = True
        h = _field(tr, "recency_hours")
        if isinstance(h, (int, float)) and not isinstance(h, bool):
            best = float(h) if best is None else min(best, float(h))
    return best, present


def time_ref_texts(time_refs: Iterable[Any]) -> list[str]:
    out = []
    for tr in time_refs or []:
        if isinstance(tr, str):
            out.append(tr)
            continue
        for k in ("text", "match", "matched", "word", "raw"):
            v = _field(tr, k)
            if isinstance(v, str):
                out.append(v)
                break
    return out


# Built-in "money was lost" phrases (merged with urgency.yaml signals.money_lost when present).
DEFAULT_MONEY_LOST: dict[str, list[str]] = {
    "en": ["lost money", "money lost", "lost rs*", "debited", "deducted", "money was transferred", "took my money",
           "lost my savings", "cheated of", "duped of", "stole my money", "withdrawn from my account"],
    "hi": ["पैसे कट", "पैसा कट", "रुपये कट", "ठग लिए", "ठग लिया", "ठगी", "खाते से निकाल", "पैसे निकाल", "पैसे चले गए"],
    "hi-Latn": ["paise kat*", "paisa kat*", "rupaye kat*", "paise gaye", "paisa gaya", "thag liya", "thag liye",
                "thagi", "debit ho gay*", "account se nikal*", "paise nikal*", "khate se nikal*"],
}
