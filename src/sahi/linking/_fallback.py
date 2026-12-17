"""Minimal regex entity extractor and PII masker.

Used only when `sahi.text` (the textrules module) cannot be imported, so linking,
the seed loader and the tests keep working on their own. The real implementation in
`sahi.text` wins whenever it exists. Pure regex, no model.
"""
from __future__ import annotations

import re
import unicodedata

# Native digits of Indic scripts (and Arabic-Indic) to ASCII.
_DIGIT_BLOCKS = [0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66, 0x1C50,
                 0x0660, 0x06F0, 0xABF0]
_DIGIT_MAP = {}
for base in _DIGIT_BLOCKS:
    for i in range(10):
        _DIGIT_MAP[base + i] = str(i)


def ascii_digits(text: str) -> str:
    return (text or "").translate(_DIGIT_MAP)


_RE_UPI = re.compile(r"(?<![\w.@])([a-zA-Z0-9][a-zA-Z0-9._\-]{1,63})@([a-zA-Z][a-zA-Z0-9]{1,30})(?![\w.@-]*\.[a-z]{2,})")
_RE_EMAIL = re.compile(r"(?<![\w.])([a-zA-Z0-9][a-zA-Z0-9._%+\-]{0,63})@([a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*\.[a-zA-Z]{2,})")
_RE_URL = re.compile(r"\b((?:https?://)?(?:www\.)?(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+(?:com|in|net|org|info|xyz|top|online|site|live|app|io|co|biz|club|vip|shop|store|link|example|test|cc|me|ly|us|pro|fun|win|loan|money)(?:/[^\s<>\"']*)?)", re.IGNORECASE)
_RE_PHONE = re.compile(r"(?<![\d+])(\+?\s?91[\s\-]?)?(?:0)?([6-9]\d{4}[\s\-]?\d{5}|[6-9]\d{2}[\s\-]?\d{3}[\s\-]?\d{4})(?!\d)")
_RE_FOREIGN = re.compile(r"(?<![\d+])\+(?!91)(\d{1,3})[\s\-]?(\d[\d\s\-]{6,13}\d)(?!\d)")
_RE_ACCT = re.compile(r"(?i)(?:a/?c|acct|account|khata|खाता|অ্যাকাউন্ট|கணக்கு|ఖాతా|ಖಾತೆ|അക്കൗണ്ട്)[^\d]{0,25}(\d[\d\s\-]{7,20}\d)")
_RE_IFSC = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
_RE_AADHAAR = re.compile(r"(?<!\d)(\d{4}[\s\-]\d{4}[\s\-]\d{4})(?!\d)")
_RE_CARD = re.compile(r"(?<!\d)((?:\d{4}[\s\-]?){3}\d{4})(?!\d)")
_NUM = r"(\d+(?:,\d{2,3})*(?:\.\d+)?)"
_RE_AMT_PREFIX = re.compile(r"(?:₹|rs\.?|inr|rupees?)\s*" + _NUM + r"(?:\s*(lakh|lac|lakhs|लाख|crore|cr|करोड़|करोड|k|हज़ार|हजार|thousand|hazar|hazaar))?", re.IGNORECASE)
_RE_AMT_SUFFIX = re.compile(_NUM + r"\s*(lakh|lac|lakhs|लाख|crore|cr|करोड़|करोड|k|हज़ार|हजार|thousand|hazar|hazaar)?\s*(?:₹|rs\.?|rupees?|rupaye|rupaiye|रुपये|रुपए|रुपया|টাকা|ৰুপী|रुपे|ரூபாய்|రూపాయలు|ರೂಪಾಯಿ|രൂപ|ଟଙ୍କା|ਰੁਪਏ|રૂપિયા|روپے)", re.IGNORECASE)
_MULT = {"lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "लाख": 1e5, "crore": 1e7, "cr": 1e7, "करोड़": 1e7,
         "करोड": 1e7, "k": 1e3, "हज़ार": 1e3, "हजार": 1e3, "thousand": 1e3, "hazar": 1e3, "hazaar": 1e3}


def _amount(num: str, unit: str | None) -> float | None:
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return None
    if unit:
        v *= _MULT.get(unit.lower(), 1.0)
    return v


def extract_entities_fallback(text: str) -> dict:
    t = ascii_digits(unicodedata.normalize("NFC", text or ""))
    emails = {f"{m.group(1)}@{m.group(2)}".lower() for m in _RE_EMAIL.finditer(t)}
    upis = set()
    for m in _RE_UPI.finditer(t):
        cand = f"{m.group(1)}@{m.group(2)}".lower()
        if cand not in emails and not any(e.startswith(cand) for e in emails):
            upis.add(cand)
    urls, domains = set(), set()
    t_no_mail = _RE_EMAIL.sub(" ", t)
    for m in _RE_URL.finditer(t_no_mail):
        u = m.group(1).rstrip(".,);")
        urls.add(u)
        host = re.sub(r"^https?://", "", u, flags=re.I).split("/")[0].lower()
        domains.add(host[4:] if host.startswith("www.") else host)
    phones = set()
    for m in _RE_PHONE.finditer(t):
        phones.add("+91" + re.sub(r"\D", "", m.group(2)))
    for m in _RE_FOREIGN.finditer(t):
        phones.add("+" + m.group(1) + re.sub(r"\D", "", m.group(2)))
    for short in re.findall(r"(?<!\d)(1930|1098|112|181|14416|14567|15100|1915|1933)(?!\d)", t):
        phones.add(short)
    accts = {re.sub(r"\D", "", m.group(1)) for m in _RE_ACCT.finditer(t)}
    accts = {a for a in accts if 9 <= len(a) <= 18 and "+91" + a[-10:] not in phones}
    amounts = []
    for rx in (_RE_AMT_PREFIX, _RE_AMT_SUFFIX):
        for m in rx.finditer(t):
            v = _amount(m.group(1), m.group(2))
            if v is not None and v > 0 and v not in amounts:
                amounts.append(v)
    keys = {f"phone:{p}" for p in phones} | {f"upi:{u}" for u in upis} | \
           {f"domain:{d}" for d in domains} | {f"acct:{a}" for a in accts} | {f"email:{e}" for e in emails}
    return {
        "phones": sorted(phones), "upi_ids": sorted(upis), "urls": sorted(urls), "domains": sorted(domains),
        "emails": sorted(emails), "bank_accounts": sorted(accts), "ifsc": sorted(set(_RE_IFSC.findall(t))),
        "amounts_inr": amounts, "card_last4": [], "aadhaar_like": [], "time_refs": [], "keys": sorted(keys),
    }


def mask_pii_fallback(text: str) -> str:
    t = text or ""

    def tail(s: str, n: int = 2) -> str:
        d = re.sub(r"\D", "", ascii_digits(s))
        return d[-n:] if d else ""

    t = _RE_EMAIL.sub(lambda m: f"[EMAIL-…{m.group(1)[-2:]}]", t)
    t = _RE_CARD.sub(lambda m: f"[CARD-…{tail(m.group(0))}]", t)
    t = _RE_AADHAAR.sub(lambda m: f"[ID-…{tail(m.group(0))}]", t)
    t = _RE_ACCT.sub(lambda m: m.group(0).replace(m.group(1), f"[ACCT-…{tail(m.group(1))}]"), t)
    t = _RE_PHONE.sub(lambda m: f"[PHONE-…{tail(m.group(0))}]", t)
    t = _RE_FOREIGN.sub(lambda m: f"[PHONE-…{tail(m.group(0))}]", t)
    return t
