"""Resolve a free-text location ("Pune 411001", "नागपुर", "Chennai, TN") to state and district.

Non-AI: lower-casing, rule-based transliteration of Indic scripts to Latin
(indic-transliteration), a consonant-skeleton key for spelling variants, a small
alias table, and pincode prefixes. Uses `data/packs/core/gazetteers/states_districts.csv`
(columns state,district) when present, plus a built-in list of major places.
"""
from __future__ import annotations

import csv
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands",
    "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
    "Lakshadweep", "Puducherry",
]

STATE_ALIASES = {
    "orissa": "Odisha", "tn": "Tamil Nadu", "up": "Uttar Pradesh", "mp": "Madhya Pradesh",
    "ap": "Andhra Pradesh", "wb": "West Bengal", "nct": "Delhi", "new delhi": "Delhi",
    "j&k": "Jammu and Kashmir", "jk": "Jammu and Kashmir", "uttaranchal": "Uttarakhand",
    "pondicherry": "Puducherry", "bengal": "West Bengal", "hp": "Himachal Pradesh",
}

# Built-in fallback: major cities/districts -> state (district = the name itself).
_BUILTIN_PLACES = """
Mumbai,Maharashtra;Pune,Maharashtra;Nagpur,Maharashtra;Nashik,Maharashtra;Aurangabad,Maharashtra;Thane,Maharashtra;Kolhapur,Maharashtra;Solapur,Maharashtra;Amravati,Maharashtra;Latur,Maharashtra;Nanded,Maharashtra;Satara,Maharashtra;Chakan,Maharashtra;
Delhi,Delhi;Noida,Uttar Pradesh;Ghaziabad,Uttar Pradesh;Lucknow,Uttar Pradesh;Kanpur,Uttar Pradesh;Varanasi,Uttar Pradesh;Prayagraj,Uttar Pradesh;Allahabad,Uttar Pradesh;Agra,Uttar Pradesh;Meerut,Uttar Pradesh;Gorakhpur,Uttar Pradesh;Bareilly,Uttar Pradesh;Aligarh,Uttar Pradesh;Jhansi,Uttar Pradesh;
Gurugram,Haryana;Gurgaon,Haryana;Faridabad,Haryana;Rohtak,Haryana;Hisar,Haryana;Panipat,Haryana;Karnal,Haryana;
Jaipur,Rajasthan;Jodhpur,Rajasthan;Udaipur,Rajasthan;Kota,Rajasthan;Ajmer,Rajasthan;Bikaner,Rajasthan;Alwar,Rajasthan;Bharatpur,Rajasthan;
Ahmedabad,Gujarat;Surat,Gujarat;Vadodara,Gujarat;Rajkot,Gujarat;Bhavnagar,Gujarat;Jamnagar,Gujarat;Gandhinagar,Gujarat;Anand,Gujarat;Junagadh,Gujarat;
Bhopal,Madhya Pradesh;Indore,Madhya Pradesh;Gwalior,Madhya Pradesh;Jabalpur,Madhya Pradesh;Ujjain,Madhya Pradesh;Sagar,Madhya Pradesh;Rewa,Madhya Pradesh;
Raipur,Chhattisgarh;Bilaspur,Chhattisgarh;Durg,Chhattisgarh;Bastar,Chhattisgarh;
Patna,Bihar;Gaya,Bihar;Muzaffarpur,Bihar;Bhagalpur,Bihar;Darbhanga,Bihar;Madhubani,Bihar;Purnia,Bihar;Siwan,Bihar;
Ranchi,Jharkhand;Jamshedpur,Jharkhand;Dhanbad,Jharkhand;Bokaro,Jharkhand;Dumka,Jharkhand;Hazaribagh,Jharkhand;
Kolkata,West Bengal;Howrah,West Bengal;Siliguri,West Bengal;Durgapur,West Bengal;Asansol,West Bengal;Bardhaman,West Bengal;Murshidabad,West Bengal;Nadia,West Bengal;Malda,West Bengal;Hooghly,West Bengal;Purulia,West Bengal;
Bhubaneswar,Odisha;Cuttack,Odisha;Puri,Odisha;Rourkela,Odisha;Sambalpur,Odisha;Balasore,Odisha;Berhampur,Odisha;Ganjam,Odisha;Mayurbhanj,Odisha;Keonjhar,Odisha;
Guwahati,Assam;Dibrugarh,Assam;Jorhat,Assam;Silchar,Assam;Tezpur,Assam;Nagaon,Assam;Kamrup,Assam;Golaghat,Assam;Sonitpur,Assam;
Chennai,Tamil Nadu;Coimbatore,Tamil Nadu;Madurai,Tamil Nadu;Tiruchirappalli,Tamil Nadu;Trichy,Tamil Nadu;Salem,Tamil Nadu;Tiruppur,Tamil Nadu;Tirunelveli,Tamil Nadu;Vellore,Tamil Nadu;Erode,Tamil Nadu;Thanjavur,Tamil Nadu;
Bengaluru,Karnataka;Bangalore,Karnataka;Mysuru,Karnataka;Mysore,Karnataka;Mangaluru,Karnataka;Mangalore,Karnataka;Hubballi,Karnataka;Hubli,Karnataka;Belagavi,Karnataka;Belgaum,Karnataka;Kalaburagi,Karnataka;Davanagere,Karnataka;Shivamogga,Karnataka;Tumakuru,Karnataka;Hassan,Karnataka;Kodagu,Karnataka;
Hyderabad,Telangana;Warangal,Telangana;Karimnagar,Telangana;Nizamabad,Telangana;Khammam,Telangana;Secunderabad,Telangana;
Visakhapatnam,Andhra Pradesh;Vijayawada,Andhra Pradesh;Guntur,Andhra Pradesh;Nellore,Andhra Pradesh;Tirupati,Andhra Pradesh;Kurnool,Andhra Pradesh;Kakinada,Andhra Pradesh;Anantapur,Andhra Pradesh;
Thiruvananthapuram,Kerala;Kochi,Kerala;Ernakulam,Kerala;Kozhikode,Kerala;Thrissur,Kerala;Kollam,Kerala;Kannur,Kerala;Palakkad,Kerala;Wayanad,Kerala;Malappuram,Kerala;Idukki,Kerala;
Ludhiana,Punjab;Amritsar,Punjab;Jalandhar,Punjab;Patiala,Punjab;Bathinda,Punjab;Mohali,Punjab;Moga,Punjab;Firozpur,Punjab;
Chandigarh,Chandigarh;Shimla,Himachal Pradesh;Mandi,Himachal Pradesh;Kangra,Himachal Pradesh;Dehradun,Uttarakhand;Haridwar,Uttarakhand;Nainital,Uttarakhand;Haldwani,Uttarakhand;
Srinagar,Jammu and Kashmir;Jammu,Jammu and Kashmir;Anantnag,Jammu and Kashmir;Baramulla,Jammu and Kashmir;Leh,Ladakh;Kargil,Ladakh;
Panaji,Goa;Margao,Goa;Imphal,Manipur;Shillong,Meghalaya;Aizawl,Mizoram;Kohima,Nagaland;Dimapur,Nagaland;Agartala,Tripura;Gangtok,Sikkim;Itanagar,Arunachal Pradesh;Port Blair,Andaman and Nicobar Islands;Puducherry,Puducherry;Kavaratti,Lakshadweep;Silvassa,Dadra and Nagar Haveli and Daman and Diu;Daman,Dadra and Nagar Haveli and Daman and Diu
"""

# Pincode prefixes (2 or 3 digits) that map to one state without ambiguity. Approximate.
_PIN3 = {"403": "Goa", "605": "Puducherry", "737": "Sikkim", "744": "Andaman and Nicobar Islands",
         "682": "Kerala", "160": "Chandigarh", "190": "Jammu and Kashmir", "194": "Ladakh",
         "781": "Assam", "795": "Manipur", "793": "Meghalaya", "796": "Mizoram", "797": "Nagaland",
         "799": "Tripura", "791": "Arunachal Pradesh"}
_PIN2 = {"11": "Delhi", "14": "Punjab", "15": "Punjab", "17": "Himachal Pradesh", "30": "Rajasthan",
         "31": "Rajasthan", "32": "Rajasthan", "33": "Rajasthan", "34": "Rajasthan", "36": "Gujarat",
         "37": "Gujarat", "38": "Gujarat", "39": "Gujarat", "40": "Maharashtra", "41": "Maharashtra",
         "42": "Maharashtra", "43": "Maharashtra", "44": "Maharashtra", "45": "Madhya Pradesh",
         "46": "Madhya Pradesh", "47": "Madhya Pradesh", "48": "Madhya Pradesh", "49": "Chhattisgarh",
         "50": "Telangana", "52": "Andhra Pradesh", "53": "Andhra Pradesh", "56": "Karnataka",
         "57": "Karnataka", "58": "Karnataka", "59": "Karnataka", "60": "Tamil Nadu", "61": "Tamil Nadu",
         "62": "Tamil Nadu", "63": "Tamil Nadu", "64": "Tamil Nadu", "67": "Kerala", "68": "Kerala",
         "69": "Kerala", "70": "West Bengal", "71": "West Bengal", "72": "West Bengal", "73": "West Bengal",
         "74": "West Bengal", "75": "Odisha", "76": "Odisha", "77": "Odisha", "78": "Assam",
         "20": "Uttar Pradesh", "21": "Uttar Pradesh", "22": "Uttar Pradesh", "23": "Uttar Pradesh",
         "27": "Uttar Pradesh", "28": "Uttar Pradesh", "12": "Haryana", "13": "Haryana"}

_GENERIC_LOC_WORDS = frozenset("""
near road rd street st lane gali nagar colony sector block ward village gram post po ps dist district
city town tehsil taluk taluka mandal market bazar bazaar chowk circle station highway nh sh east west
north south new old main the and of near opp opposite behind india bharat area society apartment
""".split())

_LOCALITY_SUFFIX = frozenset("nagar colony puram pur ganj bagh vihar enclave layout peth halli palya".split())

_SCRIPT_TO_SCHEME = {
    "DEVANAGARI": "devanagari", "BENGALI": "bengali", "GURMUKHI": "gurmukhi", "GUJARATI": "gujarati",
    "ORIYA": "oriya", "TAMIL": "tamil", "TELUGU": "telugu", "KANNADA": "kannada", "MALAYALAM": "malayalam",
}


def _script_of(ch: str) -> str | None:
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return None
    first = name.split(" ")[0]
    return first if first in _SCRIPT_TO_SCHEME else None


# Letters the transliteration schemes do not know, mapped to their closest standard letter.
_PREMAP = str.maketrans({"\u09f0": "\u09b0", "\u09f1": "\u09ac", "\u0b71": "\u0b35"})

# Native-script names that skeletons cannot reach (after transliteration).
PLACE_ALIASES = {
    "amdavad": "ahmedabad", "amadavada": "ahmedabad", "amadavad": "ahmedabad", "lakhanau": "lucknow",
    "lakhnau": "lucknow", "patana": "patna", "bengaluru": "bengaluru", "bemgaluru": "bengaluru",
    "bangaluru": "bengaluru", "kolkata": "kolkata", "kalakata": "kolkata", "bambai": "mumbai",
    "mumbai": "mumbai", "dilli": "delhi", "dilli": "delhi", "guvahati": "guwahati", "guvahati": "guwahati",
    "bhubanesvara": "bhubaneswar", "bhubanesvar": "bhubaneswar", "tiruvanantapuram": "thiruvananthapuram",
    "vadodara": "vadodara", "badodara": "vadodara", "kocci": "kochi", "kochi": "kochi",
}


def to_latin(text: str) -> str:
    """Rule-based transliteration of any Indic-script runs to plain ASCII Latin."""
    if not text:
        return ""
    text = text.translate(_PREMAP)
    try:
        from indic_transliteration import sanscript
        from indic_transliteration.sanscript import transliterate
    except Exception:  # noqa: BLE001
        transliterate = None
    out, run, run_script = [], [], None

    def flush():
        nonlocal run, run_script
        if run:
            chunk = "".join(run)
            if transliterate and run_script:
                try:
                    chunk = transliterate(chunk, _SCRIPT_TO_SCHEME[run_script], sanscript.IAST)
                    chunk = re.sub("\u1e43(?=[pbm])", "m", chunk)          # anusvara before labials
                    chunk = chunk.replace("\u1e43", "n")                      # otherwise a nasal n
                    # drop the inherent final schwa (alīganja -> alīganj), never a long vowel
                    chunk = re.sub(r"(?<=[^aeiouāīūṛṝ\s])a\b", "", chunk)
                except Exception:  # noqa: BLE001
                    pass
            out.append(chunk)
        run, run_script = [], None

    for ch in text:
        sc = _script_of(ch)
        if sc and (run_script in (None, sc)):
            run.append(ch)
            run_script = sc
        elif sc:
            flush()
            run.append(ch)
            run_script = sc
        else:
            flush()
            out.append(ch)
    flush()
    s = unicodedata.normalize("NFKD", "".join(out))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def norm_place(s: str) -> str:
    s = to_latin(s)
    s = re.sub(r"[^a-z0-9& ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def skeleton(word: str) -> str:
    """Consonant skeleton for spelling variants: chennai/cennai -> cn, nagpur/nagapura -> ngpr."""
    w = word.lower()
    w = re.sub(r"[mn](?=[bcdfghjklpqrstvwxz])", "n", w)     # anusvara before a consonant
    for a, b in (("ck", "k"), ("ch", "c"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"),
                 ("ph", "f"), ("bh", "b"), ("jh", "j"), ("w", "v"), ("q", "k"), ("z", "j"), ("x", "ks")):
        w = w.replace(a, b)
    w = re.sub(r"[aeiouy]", "", w)
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


@lru_cache(maxsize=4)
def _gazetteer(path_str: str) -> tuple[dict, dict, dict]:
    """Return (name->state for districts/cities, name->state for states, skeleton->(name,state))."""
    places: dict[str, str] = {}
    for item in _BUILTIN_PLACES.replace("\n", "").split(";"):
        if "," in item:
            name, st = item.split(",", 1)
            places[norm_place(name)] = st.strip()
    f = Path(path_str)
    if f.is_file():
        try:
            with f.open(encoding="utf-8") as fh:
                for row in csv.reader(fh):
                    if len(row) < 2 or row[0].strip().lower() == "state":
                        continue
                    st, dist = row[0].strip(), row[1].strip()
                    if st and dist:
                        places.setdefault(norm_place(dist), st)
        except OSError:
            pass
    states = {norm_place(s): s for s in STATES}
    states.update({k: v for k, v in STATE_ALIASES.items()})
    skel: dict[str, tuple[str, str] | None] = {}
    for name, st in places.items():
        if " " in name or len(name) < 4:
            continue
        k = skeleton(name)
        if len(k) < 2:
            continue
        if k in skel and skel[k] and skel[k][1] != st:
            skel[k] = None                       # ambiguous skeleton: never used
        elif k not in skel:
            skel[k] = (name, st)
    return places, states, {k: v for k, v in skel.items() if v}


def gazetteer():
    root = Path(os.environ.get("SAHI_ROOT", "."))
    return _gazetteer(str(root / "data/packs/core/gazetteers/states_districts.csv"))


@lru_cache(maxsize=20000)
def resolve(location: str | None) -> dict:
    """{"state": str|None, "district": str|None, "pincode": str|None, "tokens": [..]}"""
    empty = {"state": None, "district": None, "pincode": None, "tokens": []}
    if not location or not location.strip():
        return empty
    places, states, skel = gazetteer()
    from ._fallback import ascii_digits
    raw = ascii_digits(location)
    pin = None
    m = re.search(r"(?<!\d)([1-8]\d{5})(?!\d)", raw)
    if m:
        pin = m.group(1)
    norm = norm_place(raw)
    words = [PLACE_ALIASES.get(w, w) for w in norm.split() if not w.isdigit()]
    state = district = None
    # longest n-gram first so "tamil nadu" / "port blair" beat single words
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            gram = " ".join(words[i:i + n])
            if district is None and gram in places:
                district = gram
                state = state or places[gram]
            if gram in states:
                state = states[gram]
    if district is None:
        for w in words:
            if len(w) >= 4 and w not in _GENERIC_LOC_WORDS:
                hit = skel.get(skeleton(w))
                if hit:
                    district, st = hit
                    state = state or st
                    break
    if state is None and pin:
        state = _PIN3.get(pin[:3]) or _PIN2.get(pin[:2])
    # locality bigrams: "t nagar", "malviya nagar", "rs puram" are precise; "nagar" alone is not
    localities = {f"{words[i]} {words[i + 1]}" for i in range(len(words) - 1)
                  if words[i + 1] in _LOCALITY_SUFFIX and words[i] not in _GENERIC_LOC_WORDS}
    tokens = sorted(localities | {w for w in words if len(w) >= 3 and w not in _GENERIC_LOC_WORDS
                     and w not in states and not any(w == s.split()[0] for s in states if " " in s)})
    if district:
        tokens = sorted(set(tokens) | {district})
    if pin:
        tokens = sorted(set(tokens) | {pin})
    return {"state": state, "district": district.title() if district else None, "pincode": pin, "tokens": tokens}


def place_tokens(location: str | None) -> set[str]:
    """Tokens precise enough to say "same place": district/city/locality words and pincode (no states)."""
    r = resolve(location)
    toks = set(r["tokens"])
    if r["district"]:
        toks.add("district:" + r["district"].lower())
    return toks
