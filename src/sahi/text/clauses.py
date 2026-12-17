"""Rule-based clause splitting (punctuation + conjunctions), no models."""
from __future__ import annotations

import regex as re

from .normalize import light_normalize

__all__ = ["split_clauses", "CONJUNCTIONS"]

CONJUNCTIONS = (
    "and but also then however because plus "                      # en
    "और लेकिन तथा एवं फिर किंतु किन्तु परंतु परन्तु मगर क्योंकि बल्कि "    # hi
    "aur lekin phir magar kyunki "                               # hi-Latn
    "आणि पण तसेच "                                                    # mr
    "अनि तर "                                                          # ne
    "এবং কিন্তু আৰু "                                                   # bn / as
    "மற்றும் ஆனால் మరియు కానీ ಮತ್ತು ಆದರೆ പക്ഷേ കൂടാതെ અને પરંતુ ਅਤੇ ਪਰ ଏବଂ କିନ୍ତୁ "
    "اور لیکن مگر मुदा आनी"
).split()
_ABBR = {"rs", "mr", "mrs", "dr", "no", "nos", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "a/c", "acc", "ac", "govt",
         "dept", "approx", "ltd", "pvt", "co", "inc", "smt", "shri", "sh", "km", "ph", "mob", "tel", "ref", "amt", "ms"}
_CONJ_RE = re.compile(r"(?i)(?<![\w])(" + "|".join(sorted(map(re.escape, CONJUNCTIONS), key=len, reverse=True)) + r")(?![\w])")
_HARD = re.compile(r"(?<=[।॥؟۔])|(?<=[?!;])(?=\s|$|[^\x00-\x7f])|(?<=\|)(?=\s)")


def _words(s: str) -> int:
    return len(re.findall(r"[\p{L}\p{M}\p{N}]+", s))


def _split_dots(s: str) -> list[str]:
    out, start = [], 0
    for m in re.finditer(r"\.(?=\s|$)", s):
        prev = re.findall(r"[\w/.]+$", s[start:m.start()])
        if prev and (prev[0].lower() in _ABBR or len(prev[0]) == 1):
            continue
        out.append(s[start:m.end()])
        start = m.end()
    out.append(s[start:])
    return out


def _merge(parts: list[str], min_words: int) -> list[str]:
    parts = [p.strip() for p in parts if p and p.strip()]
    out: list[str] = []
    for p in parts:
        if out and (_words(p) < min_words or _words(out[-1]) < min_words):
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return [o for o in out if o]


def split_clauses(text: str, min_words: int = 4, max_clauses: int = 50) -> list[str]:
    """Split on . ? ! । ॥ ; ؟ ۔ and newlines, then before conjunctions (en, hi, hi-Latn, mr, ne,
    bn, as, ta, te, kn, ml, gu, pa, or, ur, mai, kok). Fragments under `min_words` words are
    merged into a neighbour. Never returns empty strings; empty input -> []."""
    t = light_normalize(text)
    if not t:
        return []
    pieces: list[str] = []
    for line in t.split("\n"):
        for chunk in _HARD.split(line):
            for sent in _split_dots(chunk):
                sub, start = [], 0
                for m in _CONJ_RE.finditer(sent):
                    if m.start() > start:
                        sub.append(sent[start:m.start()])
                        start = m.start()
                sub.append(sent[start:])
                pieces.extend(_merge(sub, min_words))
    res = _merge(pieces, min_words)
    if len(res) > max_clauses:
        res = res[:max_clauses - 1] + [" ".join(res[max_clauses - 1:])]
    return res or [t]
