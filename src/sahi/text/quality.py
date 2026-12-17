"""Input-quality heuristics (gibberish/spam hints) without a model."""
from __future__ import annotations

import unicodedata

import regex as re

from .entities import DOMAIN_RE, URL_RE
from .normalize import normalize
from .scripts import detect_script

__all__ = ["quality_flags"]

_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890")
_INDIC_CONS = re.compile(r"[क-हক-হਕ-ਹક-હକ-ହக-ஹక-హಕ-ಹക-ഹ]{6,}")


def _mash(t: str) -> bool:
    low = t.lower()
    for w in re.findall(r"[a-z]+", low):
        if len(w) >= 5 and any(w[i:i + 5] in r or w[i:i + 5] in r[::-1] for r in _ROWS for i in range(len(w) - 4)):
            return True
        if len(w) >= 6 and not re.search(r"[aeiouy]", w):
            return True
        if re.search(r"[bcdfghjklmnpqrstvwxz]{6,}", w):
            return True
    letters = re.findall(r"[a-z]", low)
    if len(letters) >= 12 and sum(c in "aeiou" for c in letters) / len(letters) < 0.15:
        return True
    return bool(_INDIC_CONS.search(t))


def quality_flags(text: str) -> dict:
    """too_short (<3 words and <15 chars), no_letters, repeated_char_run, keyboard_mash,
    mixed_script, url_only, all_caps, plus n_words/n_chars and a summary `gibberish`."""
    t = normalize(text)
    words = re.findall(r"[\p{L}\p{M}\p{N}]+", t)
    has_letters = any(unicodedata.category(c)[0] == "L" for c in t)
    rest = DOMAIN_RE.sub(" ", URL_RE.sub(" ", t))
    url_only = bool(t) and rest.strip(" .,;:!?-/") == "" and rest != t
    rep = bool(re.search(r"([\p{L}\p{M}])\1{4,}", t) or re.search(r"([^\s\d])\1{7,}", t))
    latin = re.findall(r"[A-Za-z]", t)
    flags = {
        "too_short": len(words) < 3 and len(t) < 15,
        "no_letters": not has_letters,
        "repeated_char_run": rep,
        "keyboard_mash": _mash(t),
        "mixed_script": detect_script(t).mixed,
        "url_only": url_only,
        "all_caps": len(latin) >= 10 and all(c.isupper() for c in latin),
        "n_words": len(words),
        "n_chars": len(t),
    }
    flags["gibberish"] = bool(flags["keyboard_mash"] or (flags["no_letters"] and not url_only) or
                              (rep and len(words) < 4))
    return flags
