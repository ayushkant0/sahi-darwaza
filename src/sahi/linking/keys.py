"""Linkable identifiers, the hub stoplist, and weak corroboration features.

Strong keys ("phone:+91...", "upi:...", "domain:...", "acct:...", "email:...", "url:...") come
from `sahi.text.extract_entities` (rule-based). This module only normalises them,
drops keys that can never identify a scammer (helplines, toll-free numbers,
government and big-platform domains, URL shorteners), and derives weak features
(brand-like tokens, non-round amounts, phone number series) that may corroborate a
semantic modus-operandi edge. Everything here is regex and set arithmetic: no model.
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, is_dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------------------
# entity access (real sahi.text when present, small regex fallback otherwise)
# --------------------------------------------------------------------------------------

_LIST_FIELDS = ("phones", "upi_ids", "urls", "domains", "emails", "bank_accounts", "ifsc",
                "amounts_inr", "card_last4")


def entities_to_dict(ent: Any) -> dict:
    """Accept an Entities dataclass, a pydantic model or a dict and return a plain dict."""
    if ent is None:
        return {}
    if isinstance(ent, dict):
        d = dict(ent)
    elif is_dataclass(ent):
        d = asdict(ent)
    elif hasattr(ent, "model_dump"):
        d = ent.model_dump()
    else:
        d = {k: getattr(ent, k) for k in _LIST_FIELDS if hasattr(ent, k)}
    # keep keys() output if the object exposes it
    if "keys" not in d and hasattr(ent, "keys") and callable(getattr(ent, "keys")) and not isinstance(ent, dict):
        try:
            d["keys"] = sorted(ent.keys())
        except Exception:  # noqa: BLE001
            pass
    return d


def extract_entities_any(text: str) -> dict:
    """Use sahi.text.extract_entities when the textrules module exists, else the fallback."""
    try:
        from sahi.text import extract_entities  # type: ignore
        return entities_to_dict(extract_entities(text))
    except Exception:  # noqa: BLE001 - module missing or still being written
        from ._fallback import extract_entities_fallback
        return extract_entities_fallback(text)


def mask_any(text: str) -> str:
    try:
        from sahi.text import mask_pii  # type: ignore
        return mask_pii(text)
    except Exception:  # noqa: BLE001
        from ._fallback import mask_pii_fallback
        return mask_pii_fallback(text)


# --------------------------------------------------------------------------------------
# key normalisation
# --------------------------------------------------------------------------------------

def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def norm_phone(p: str) -> str | None:
    raw = (p or "").strip()
    d = _digits(raw)
    if not d:
        return None
    if raw.startswith("+") and not d.startswith("91") and len(d) >= 8:
        return "+" + d                        # foreign number (scam calls from abroad)
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) == 10:
        return "+91" + d
    return d                                  # short codes, toll-free: kept so the stoplist can see them


def norm_domain(dom: str) -> str | None:
    d = (dom or "").strip().lower().rstrip(".")
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0].split(":")[0]
    if d.startswith("www."):
        d = d[4:]
    return d or None


def normalise_key(key: str) -> str | None:
    if not key or ":" not in key:
        return None
    kind, _, val = key.partition(":")
    kind = kind.strip().lower()
    val = val.strip()
    if kind == "phone":
        v = norm_phone(val)
    elif kind in ("upi", "email"):
        v = val.lower()
    elif kind == "domain":
        v = norm_domain(val)
    elif kind == "acct":
        v = _digits(val)
    elif kind == "url":
        v = val.lower().rstrip("/")
        v = re.sub(r"^[a-z]+://", "", v)
        v = v[4:] if v.startswith("www.") else v
    else:
        v = val.lower()
    return f"{kind}:{v}" if v else None


SHORTENERS = frozenset({"bit.ly", "tinyurl.com", "cutt.ly", "t.ly", "rb.gy", "is.gd", "goo.gl", "ow.ly",
                        "shorturl.at", "tiny.cc", "rebrand.ly", "s.id", "v.gd"})


def keys_from_entities(ent: Any) -> set[str]:
    """All normalised linkable keys of one complaint (before the hub filter)."""
    d = entities_to_dict(ent)
    out: set[str] = set()
    for k in d.get("keys") or []:
        nk = normalise_key(str(k))
        if nk:
            out.add(nk)
    for p in d.get("phones") or []:
        v = norm_phone(str(p))
        if v:
            out.add("phone:" + v)
    for u in d.get("upi_ids") or []:
        out.add("upi:" + str(u).strip().lower())
    for dom in d.get("domains") or []:
        v = norm_domain(str(dom))
        if v:
            out.add("domain:" + v)
    for a in d.get("bank_accounts") or []:
        v = _digits(str(a))
        if v:
            out.add("acct:" + v)
    for e in d.get("emails") or []:
        out.add("email:" + str(e).strip().lower())
    # A shortened link is useless as a domain key but its full path is a strong key.
    for u in d.get("urls") or []:
        s = str(u).strip().lower()
        s = re.sub(r"^[a-z]+://", "", s)
        s = s[4:] if s.startswith("www.") else s
        host, _, path = s.partition("/")
        if host in SHORTENERS and len(path.strip("/")) >= 4:
            out.add(f"url:{host}/{path.strip('/')}")
    return out


# --------------------------------------------------------------------------------------
# hub stoplist (keys that appear in unrelated complaints and must never link them)
# --------------------------------------------------------------------------------------

STOP_DOMAINS = frozenset({
    # government, regulators, helplines people cite after the fact
    "cybercrime.gov.in", "sancharsaathi.gov.in", "ceir.gov.in", "pgportal.gov.in", "rbi.org.in",
    "cms.rbi.org.in", "npci.org.in", "consumerhelpline.gov.in", "edaakhil.nic.in", "nalsa.gov.in",
    "india.gov.in", "uidai.gov.in", "incometax.gov.in", "epfindia.gov.in", "digilocker.gov.in",
    "umang.gov.in", "mygov.in", "irctc.co.in", "bimabharosa.irdai.gov.in", "irdai.gov.in",
    # platforms and mail providers (the venue, not the scammer)
    "google.com", "play.google.com", "apps.apple.com", "apple.com", "whatsapp.com", "web.whatsapp.com",
    "wa.me", "t.me", "telegram.me", "telegram.org", "instagram.com", "facebook.com", "fb.com",
    "m.facebook.com", "youtube.com", "youtu.be", "x.com", "twitter.com", "linkedin.com", "snapchat.com",
    "sharechat.com", "moj.com", "gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com",
    "rediffmail.com", "amazon.in", "amazon.com", "flipkart.com", "myntra.com", "meesho.com", "paytm.com",
    "phonepe.com", "pay.google.com", "olx.in", "quikr.com", "zoom.us", "meet.google.com", "skype.com",
    "drive.google.com", "docs.google.com", "forms.gle",
}) | SHORTENERS

STOP_DOMAIN_SUFFIXES = (".gov.in", ".nic.in", ".gov", ".ac.in", ".edu", ".mil.in")

# helplines and service numbers (normalised the way norm_phone leaves them)
STOP_PHONES = frozenset({
    "100", "101", "102", "108", "112", "181", "1091", "1098", "1930", "1915", "1933", "14416",
    "14567", "15100", "155260", "1800", "139", "1950", "1912", "1906", "1916", "1964", "155300",
})


@lru_cache(maxsize=4)
def _extra_stoplist(path_str: str) -> frozenset[str]:
    out: set[str] = set()
    for p in path_str.split(os.pathsep):
        if not p:
            continue
        f = Path(p)
        if not f.is_file():
            continue
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                line = line.split("#", 1)[0].strip()
                if line:
                    nk = normalise_key(line) if ":" in line else None
                    out.add(nk or line.lower())
        except OSError:
            continue
    return frozenset(out)


def extra_stoplist() -> frozenset[str]:
    root = Path(os.environ.get("SAHI_ROOT", "."))
    default = str(root / "data/packs/core/gazetteers/key_stoplist.txt")
    return _extra_stoplist(os.environ.get("SAHI_LINK_STOPLIST", default))


def stop_reason(key: str) -> str | None:
    """Why a key can never link complaints, or None if it may."""
    kind, _, val = key.partition(":")
    if key in extra_stoplist():
        return "stoplist"
    if kind == "phone":
        if val in STOP_PHONES:
            return "helpline"
        d = _digits(val)
        if val.startswith("+91"):
            if not re.fullmatch(r"[6-9]\d{9}", d[2:]):
                return "not_a_mobile"            # landline/toll-free pattern after +91
            if len(set(d[2:])) <= 2:
                return "placeholder_number"      # 9999999999, 9000000000
            return None
        if val.startswith("+") and len(d) >= 8:
            return None                          # foreign number
        if d.startswith(("1800", "1860")) or len(d) < 10:
            return "toll_free_or_short_code"
        return "unparsed_number"
    if kind == "domain":
        if val in STOP_DOMAINS or val.endswith(STOP_DOMAIN_SUFFIXES):
            return "infrastructure_domain"
        return None
    if kind == "email":
        dom = val.rpartition("@")[2]
        if dom.endswith(STOP_DOMAIN_SUFFIXES) or dom in ("rbi.org.in", "npci.org.in"):
            return "official_email"
        return None
    if kind == "acct":
        if len(val) < 9 or len(set(val)) <= 1:
            return "too_short"
        return None
    if kind == "upi":
        if "@" not in val or len(val.partition("@")[0]) < 3:
            return "malformed"
        return None
    if kind == "url":
        return None
    return "unknown_kind"


def mask_key(key: str) -> str:
    """Display form for shared views: keep the kind and the tail."""
    kind, _, val = key.partition(":")
    if kind == "phone":
        d = _digits(val)
        return f"phone:…{d[-4:]}" if len(d) > 4 else key
    if kind == "acct":
        return f"acct:…{val[-4:]}"
    if kind in ("upi", "email"):
        user, _, dom = val.partition("@")
        return f"{kind}:{user[:2]}…@{dom}"
    return key


# --------------------------------------------------------------------------------------
# weak corroboration features (only ever used together with a semantic edge)
# --------------------------------------------------------------------------------------

GENERIC_BRANDS = frozenset("""
whatsapp telegram instagram facebook youtube google gpay googlepay phonepe paytm bhim upi otp kyc atm
sbi hdfc icici axis kotak pnb bob canara amazon flipkart meesho myntra olx quikr linkedin snapchat
twitter truecaller jio airtel vodafone vi bsnl aadhaar aadhar pan covid iphone android samsung
redmi oneplus vivo oppo realme gmail yahoo zoom skype netflix hotstar swiggy zomato uber ola
rapido irctc lic sebi rbi npci cbi ncb ed trai dot police cyber youtuber whatsapps instagramm
""".split())

_STOPWORDS_LATIN = frozenset("""
the and for with from that this have has had was were are you your our their they them then than
into onto about after before since when where what which who whom whose why how not but all any
some more most very much many also just only even still been being will would could should shall
may might must can cannot cant dont didnt wont isnt arent wasnt hai hain nahi nahin mera meri mere
mujhe maine kya koi bhi aur par pe se ko ki ka ke tha thi the gaya gayi diya liya kar karo kiya
raha rahi rahe hua hui hue abhi please help sir madam maam loan app apps application money paise
paisa rupees rupee lakh crore account bank phone number call called calling message messages link
""".split())

_BRAND_SUFFIX = r"(?:Chit\s*Fund|Nidhi|Finance|Finserv|Fintech|Pvt|Private|Ltd|Limited|Society|Group|Investments?|Capital|Securities|Trading|Traders|Academy|Agency|Consultancy|Services|Enterprises|Exchange|Markets?|Credit|Loans?|Wallet|Coin|Pay)\b"
_RE_CAMEL = re.compile(r"\b[A-Z][a-z]+(?:[A-Z][a-z0-9]*)+\b")
_RE_ALNUM = re.compile(r"\b[A-Za-z]{3,}[0-9]{1,4}[A-Za-z]*\b")
_RE_BEFORE_APP = re.compile(r"\b([A-Za-z][A-Za-z0-9]{2,})[\s\-]+(?:app|ऐप|एप|ആപ്പ്|ஆப்|యాప్|ಆ್ಯಪ್|অ্যাপ|ଆପ୍|ਐਪ|એપ)(?![A-Za-z])", re.IGNORECASE)
_RE_BEFORE_SUFFIX = re.compile(r"\b((?:[A-Z][A-Za-z0-9]+\s+){1,2})" + _BRAND_SUFFIX)


@lru_cache(maxsize=2)
def _apps_gazetteer(path_str: str) -> frozenset[str]:
    f = Path(path_str)
    if not f.is_file():
        return frozenset()
    try:
        names = set()
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip().lower()
            if len(line) >= 3:
                names.add(line)
        return frozenset(names - GENERIC_BRANDS)
    except OSError:
        return frozenset()


def apps_gazetteer() -> frozenset[str]:
    root = Path(os.environ.get("SAHI_ROOT", "."))
    return _apps_gazetteer(str(root / "data/packs/core/gazetteers/apps.txt"))


def _ok_brand(tok: str) -> bool:
    t = tok.lower()
    return len(t) >= 4 and t not in GENERIC_BRANDS and t not in _STOPWORDS_LATIN


def brand_tokens(text: str) -> set[str]:
    """Brand-like names (app, company, scheme) in Latin script, lower-cased."""
    if not text:
        return set()
    out: set[str] = set()
    for m in _RE_CAMEL.finditer(text):
        if _ok_brand(m.group(0)):
            out.add(m.group(0).lower())
    for m in _RE_ALNUM.finditer(text):
        tok = m.group(0)
        if _ok_brand(tok) and not re.fullmatch(r"(?i)(?:rs|inr|upi|otp|id|no|ph|mob|ac|acct)\d+\w*", tok):
            out.add(tok.lower())
    for m in _RE_BEFORE_APP.finditer(text):
        if _ok_brand(m.group(1)):
            out.add(m.group(1).lower())
    for m in _RE_BEFORE_SUFFIX.finditer(text):
        words = [w for w in m.group(1).split() if _ok_brand(w)]
        if words:
            out.add(" ".join(w.lower() for w in words))
    low = text.lower()
    for name in apps_gazetteer():
        if re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", low):
            out.add(name)
    return out


def distinctive_amounts(amounts: Iterable[float]) -> set[int]:
    """Non-round amounts (₹4,999, ₹2,340) are a fingerprint; round ones (₹5,000) are not."""
    out = set()
    for a in amounts or []:
        try:
            v = int(round(float(a)))
        except (TypeError, ValueError):
            continue
        if v >= 100 and v % 500 != 0:
            out.add(v)
    return out


def phone_series(keys: Iterable[str]) -> set[str]:
    """First 8 digits of Indian mobile keys: scammers buy SIMs in sequential batches."""
    out = set()
    for k in keys:
        if k.startswith("phone:+91") and len(k) == len("phone:+91") + 10:
            out.add(k[len("phone:+91"):][:8])
    return out


def features_for(text: str, entities: dict, keys: Iterable[str]) -> dict:
    """Weak features stored with each complaint (computed once at insert time)."""
    amts = entities.get("amounts_inr") or []
    try:
        max_amt = max(float(a) for a in amts) if amts else None
    except (TypeError, ValueError):
        max_amt = None
    return {
        "brands": sorted(brand_tokens(text)),
        "amounts": sorted(distinctive_amounts(amts)),
        "max_amount": max_amt,
        "phone_series": sorted(phone_series(keys)),
    }
