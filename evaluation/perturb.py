"""Rule-based robustness perturbations (no model involved).

Each perturbation maps a text to a noisier version, or returns None when it does
not apply (e.g. dropping matras from an English sentence). Randomness is seeded
by the item id, so every run produces exactly the same perturbed sets.
"""
from __future__ import annotations

import random
import unicodedata

import regex

from .common import sha

# Dependent vowel signs (matras) of the main Indic scripts. Virama, nukta,
# anusvara and candrabindu are kept so the words stay recognisable.
_VOWEL_SIGNS = regex.compile(
    r"[ा-ौॢॣ"      # Devanagari
    r"া-ৌৢৣ"       # Bengali/Assamese
    r"ਾ-ੌ"                   # Gurmukhi
    r"ા-ૌૢૣ"       # Gujarati
    r"ା-ୌ"                   # Odia
    r"ா-ௌ"                   # Tamil
    r"ా-ౌ"                   # Telugu
    r"ಾ-ೌ"                   # Kannada
    r"ാ-ൌ]"                  # Malayalam
)
_INDIC = regex.compile(r"[ऀ-෿]")
_LATIN = regex.compile(r"[A-Za-z]")

# Common words people swap into English when typing Hindi (code-mixing), and back.
HI_TO_EN = {
    "पैसा": "paisa", "पैसे": "money", "रुपये": "rupees", "पुलिस": "police", "शिकायत": "complaint",
    "फोन": "phone", "मोबाइल": "mobile", "बैंक": "bank", "खाता": "account", "खाते": "account",
    "मदद": "help", "चोरी": "theft", "पति": "husband", "बच्चा": "child", "बच्चे": "children",
    "बिजली": "electricity", "पानी": "water", "सड़क": "road", "नौकरी": "job", "वेतन": "salary",
    "तनख्वाह": "salary", "मकान": "house", "किराया": "rent", "धोखा": "fraud", "धोखाधड़ी": "fraud",
    "दुकान": "shop", "डॉक्टर": "doctor", "अस्पताल": "hospital", "कंपनी": "company", "थाने": "station",
    "थाना": "station", "जल्दी": "jaldi please", "कृपया": "please", "समस्या": "problem",
}
LATN_HI_TO_EN = {
    "paisa": "money", "paise": "money", "shikayat": "complaint", "madad": "help", "chori": "theft",
    "pati": "husband", "bachcha": "child", "bacche": "children", "bijli": "electricity", "pani": "water",
    "naukri": "job", "tankhwah": "salary", "makaan": "house", "kiraya": "rent", "dhokha": "fraud",
    "thana": "police station", "jaldi": "urgent", "samasya": "problem", "khata": "account",
}
EN_TO_HI_LATN = {
    "money": "paisa", "help": "madad", "police": "police wale", "complaint": "shikayat", "husband": "pati",
    "child": "bachcha", "salary": "tankhwah", "house": "ghar", "rent": "kiraya", "fraud": "dhokha",
    "please": "plz", "urgent": "jaldi", "problem": "problem hai", "my": "mera", "not": "nahi",
}
SMS = {
    "please": "plz", "you": "u", "are": "r", "because": "bcoz", "before": "b4", "for": "4", "to": "2",
    "message": "msg", "money": "mny", "nahi": "nhi", "nahin": "nhi", "hai": "h", "kya": "kya", "thanks": "thx",
    "what": "wat", "with": "wid", "and": "n", "people": "ppl", "about": "abt", "tomorrow": "tmrw",
    "today": "2day", "the": "d", "kar": "kr", "raha": "rha", "rahi": "rhi", "mujhe": "mjhe", "mera": "mra",
}
EMOJI = ["🙏", "😭", "😡", "😢", "🆘", "‼️", "🙏🙏"]


def _rng(item_id: str, kind: str) -> random.Random:
    return random.Random(int(sha(f"{item_id}|{kind}", 12), 16))


def _words(text: str) -> list[str]:
    return text.split(" ")


def typos(text: str, item_id: str = "") -> str | None:
    """Swap / drop / double one character in about 1 in 6 words (at least one word)."""
    r = _rng(item_id, "typos")
    ws = _words(text)
    cand = [i for i, w in enumerate(ws) if len(w) >= 3]
    if not cand:
        return None
    k = max(1, len(cand) // 6)
    for i in r.sample(cand, k):
        w = list(ws[i])
        letters = [j for j in range(len(w) - 1) if unicodedata.category(w[j]).startswith("L")]
        if not letters:
            continue
        j = r.choice(letters)
        op = r.choice(["swap", "drop", "double"])
        if op == "swap" and not unicodedata.category(w[j + 1]).startswith("L"):
            op = "drop"
        if op == "swap":
            w[j], w[j + 1] = w[j + 1], w[j]
        elif op == "drop":
            del w[j]
        else:
            w.insert(j, w[j])
        nw = "".join(w)
        if nw and unicodedata.category(nw[0]).startswith("M"):
            continue  # never leave a vowel sign stranded at the start of a word
        ws[i] = nw
    out = " ".join(ws)
    return unicodedata.normalize("NFC", out) if out != text else None


def drop_matras(text: str, item_id: str = "", p: float = 0.5) -> str | None:
    """Drop about half of the dependent vowel signs (careless typing on Indic keyboards)."""
    if not _INDIC.search(text):
        return None
    r = _rng(item_id, "matras")
    out = _VOWEL_SIGNS.sub(lambda m: "" if r.random() < p else m.group(0), text)
    return out if out != text else None


def _casual_from_itrans(itrans: str) -> str:
    """ITRANS -> casual romanised typing: drop the inherent final schwa, flatten long vowels and nasals."""
    words = []
    for w in itrans.split(" "):
        # final inherent 'a' after a consonant is not pronounced in Hindi (कट -> kat, not kata)
        m = regex.match(r"^(.*?)([^A-Za-z]*)$", w)
        core, tail = m.group(1), m.group(2)
        if len(core) > 2 and regex.match(r".*[B-DF-HJ-NP-TV-Zb-df-hj-np-tv-z]a$", core) and not core.endswith("aa"):
            core = core[:-1]
        words.append(core + tail)
    s = " ".join(words)
    for a, b in ((".N", "n"), ("~N", "n"), ("M", "n"), ("Ch", "ch"), ("chh", "chh"), ("R^i", "ri"), ("RRi", "ri"),
                 (".h", ""), (".a", ""), ("A", "a"), ("I", "i"), ("U", "u"), ("~n", "n"), ("N", "n"),
                 ("Sh", "sh"), ("T", "t"), ("D", "d"), ("|", "."), ("^", ""), ("~", "")):
        s = s.replace(a, b)
    return s.lower()


def romanise(text: str, item_id: str = "") -> str | None:
    """Indic script -> Latin letters with the rule-based transliterator (like typing Hindi in English letters).

    Uses sahi.text.transliterate (rule-based) when available, otherwise indic_transliteration
    ITRANS directly; diacritics are stripped so it looks like casual phone typing.
    """
    if not _INDIC.search(text):
        return None
    out = None
    try:
        from sahi.text import transliterate

        out = transliterate(text, "Latin")
        if out:
            out = "".join(c for c in unicodedata.normalize("NFD", out) if not unicodedata.category(c).startswith("M"))
            out = out.lower()
    except Exception:
        out = None
    if not out or out == text or _INDIC.search(out):
        try:  # fallback: the same rule-based library the text module uses
            from indic_transliteration import sanscript
            from indic_transliteration.sanscript import transliterate as _tr

            out = _casual_from_itrans(_tr(text, sanscript.DEVANAGARI, sanscript.ITRANS))
        except Exception:
            return None
    if not out or _INDIC.search(out):
        return None
    return out if out != text else None


def code_mix(text: str, item_id: str = "") -> str | None:
    """Swap common words into the other language (Hindi -> English words, English -> Hinglish words)."""
    ws = _words(text)
    changed = False
    out = []
    for w in ws:
        core = regex.sub(r"[^\p{L}\p{M}]", "", w)
        low = core.lower()
        rep = HI_TO_EN.get(core) or LATN_HI_TO_EN.get(low)
        if rep is None and _LATIN.search(core) and not _INDIC.search(text):
            rep = EN_TO_HI_LATN.get(low)
        if rep:
            out.append(w.replace(core, rep))
            changed = True
        else:
            out.append(w)
    res = " ".join(out)
    return res if changed and res != text else None


def truncate_text(text: str, item_id: str = "", keep: float = 0.5) -> str | None:
    """Keep only the first half of the words (people hit send too early)."""
    ws = text.split()
    if len(ws) < 6:
        return None
    k = max(3, int(len(ws) * keep))
    return " ".join(ws[:k])


def all_caps(text: str, item_id: str = "") -> str | None:
    if not _LATIN.search(text):
        return None
    out = text.upper()
    return out if out != text else None


def sms_speak(text: str, item_id: str = "") -> str | None:
    """SMS spellings for Latin words + emojis (applies to every script: emojis always added)."""
    r = _rng(item_id, "sms")
    ws = []
    for w in text.split(" "):
        core = regex.sub(r"[^\p{L}]", "", w)
        rep = SMS.get(core.lower())
        ws.append(w.replace(core, rep) if rep and core else w)
    out = " ".join(ws)
    out = regex.sub(r"[.!?।]+\s*$", "", out).rstrip() + " " + r.choice(EMOJI) + r.choice(["", " plz help", " help!!"])
    return out


PERTURBATIONS = {
    "typos": typos,
    "drop_matras": drop_matras,
    "romanise": romanise,
    "code_mix": code_mix,
    "truncate": truncate_text,
    "all_caps": all_caps,
    "sms_emoji": sms_speak,
}


def perturb_items(items: list[dict], kind: str) -> list[dict]:
    fn = PERTURBATIONS[kind]
    out = []
    for it in items:
        t = fn(it["text"], it.get("id", ""))
        if t and t.strip():
            new = dict(it)
            new["text"] = t
            new["orig_id"] = it.get("id")
            new["id"] = f"{it.get('id')}~{kind}"
            new["perturbation"] = kind
            if kind == "romanise" and it.get("lang") == "hi":
                new["lang_after"] = "hi-Latn"
            out.append(new)
    return out
