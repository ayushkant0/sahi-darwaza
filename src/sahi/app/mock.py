"""MOCK engine and MOCK store for building and testing the UI before the real modules exist.

!! Everything here is a clearly marked stand-in. The mock engine uses a few keyword rules (no model,
!! no AI) only so the UI can show every result state (crisis, golden hour, multi-door, clarify,
!! abstain). The app shows a red "MOCK ENGINE" banner and /api/health reports engine="mock" whenever
!! these are in use. The real product uses sahi.engine.Engine and sahi.linking.ComplaintStore.
"""
from __future__ import annotations

import hashlib
import itertools
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

# --- fallback door list (used only when data/packs/core/doors.yaml is missing) -------------------
# ids are the canonical v1 ids from docs/CONTRACTS.md section 9.
_H = lambda en, hi, num: {"name": {"en": en, "hi": hi}, "number": num, "verified": False}  # noqa: E731

FALLBACK_DOORS: list[dict] = [
    {"id": "local_police", "group": "police", "police_side": True, "icon": "shield", "name": {"en": "Local police station", "hi": "स्थानीय पुलिस थाना"}, "helplines": [_H("Emergency", "आपातकाल", "112")]},
    {"id": "cyber_financial_fraud", "group": "cyber", "police_side": True, "icon": "money", "name": {"en": "Cyber fraud (money lost online)", "hi": "साइबर धोखाधड़ी (ऑनलाइन पैसे गए)"}, "helplines": [_H("Cyber fraud helpline", "साइबर धोखाधड़ी हेल्पलाइन", "1930")], "portals": [{"name": {"en": "National Cyber Crime Portal", "hi": "राष्ट्रीय साइबर अपराध पोर्टल"}, "url": "https://cybercrime.gov.in", "verified": False}]},
    {"id": "cyber_harassment_extortion", "group": "cyber", "police_side": True, "icon": "online", "name": {"en": "Cyber harassment and extortion", "hi": "ऑनलाइन उत्पीड़न और ब्लैकमेल"}, "helplines": [_H("Cyber helpline", "साइबर हेल्पलाइन", "1930")]},
    {"id": "women_safety", "group": "police", "police_side": True, "icon": "threat", "sensitive": True, "name": {"en": "Women's safety", "hi": "महिला सुरक्षा"}, "helplines": [_H("Women helpline", "महिला हेल्पलाइन", "181"), _H("Emergency", "आपातकाल", "112")]},
    {"id": "domestic_violence", "group": "police", "police_side": True, "icon": "family", "sensitive": True, "name": {"en": "Domestic violence", "hi": "घरेलू हिंसा"}, "helplines": [_H("Women helpline", "महिला हेल्पलाइन", "181")]},
    {"id": "child_protection", "group": "police", "police_side": True, "icon": "family", "sensitive": True, "name": {"en": "Child protection", "hi": "बाल संरक्षण"}, "helplines": [_H("Childline", "चाइल्डलाइन", "1098")]},
    {"id": "missing_person", "group": "police", "police_side": True, "icon": "missing", "name": {"en": "Missing person", "hi": "गुमशुदा व्यक्ति"}, "helplines": [_H("Emergency", "आपातकाल", "112")]},
    {"id": "road_accident_traffic", "group": "police", "police_side": True, "icon": "civic", "name": {"en": "Road accident and traffic", "hi": "सड़क दुर्घटना और यातायात"}, "helplines": [_H("Emergency", "आपातकाल", "112")]},
    {"id": "lost_stolen_phone", "group": "police", "police_side": True, "icon": "online", "name": {"en": "Lost or stolen phone", "hi": "खोया या चोरी हुआ फ़ोन"}, "portals": [{"name": {"en": "Sanchar Saathi (CEIR)", "hi": "संचार साथी (CEIR)"}, "url": "https://sancharsaathi.gov.in", "verified": False}]},
    {"id": "economic_offences", "group": "police", "police_side": True, "icon": "money", "name": {"en": "Economic offences (chit fund, Ponzi)", "hi": "आर्थिक अपराध (चिट फंड, पोंज़ी)"}},
    {"id": "human_trafficking_bonded_labour", "group": "police", "police_side": True, "icon": "work", "sensitive": True, "name": {"en": "Human trafficking and bonded labour", "hi": "मानव तस्करी और बंधुआ मज़दूरी"}},
    {"id": "drugs_narcotics", "group": "police", "police_side": True, "icon": "civic", "name": {"en": "Drugs and narcotics", "hi": "नशीले पदार्थ"}, "helplines": [_H("MANAS narcotics helpline", "मानस नशा हेल्पलाइन", "1933")]},
    {"id": "sc_st_atrocity", "group": "police", "police_side": True, "icon": "threat", "name": {"en": "SC/ST atrocity", "hi": "अनुसूचित जाति/जनजाति अत्याचार"}},
    {"id": "complaint_against_police", "group": "legal", "police_side": False, "icon": "govt", "escalate_above_station": True, "name": {"en": "Complaint against police", "hi": "पुलिस के विरुद्ध शिकायत"}},
    {"id": "corruption_officials", "group": "legal", "police_side": False, "icon": "govt", "escalate_above_station": True, "name": {"en": "Corruption by officials", "hi": "अधिकारियों का भ्रष्टाचार"}},
    {"id": "consumer", "group": "civil", "police_side": False, "icon": "shop", "name": {"en": "Consumer complaint", "hi": "उपभोक्ता शिकायत"}, "helplines": [_H("National Consumer Helpline", "राष्ट्रीय उपभोक्ता हेल्पलाइन", "1915")]},
    {"id": "banking_ombudsman", "group": "civil", "police_side": False, "icon": "money", "name": {"en": "Bank complaint (RBI Ombudsman)", "hi": "बैंक शिकायत (आरबीआई लोकपाल)"}},
    {"id": "insurance", "group": "civil", "police_side": False, "icon": "money", "name": {"en": "Insurance complaint", "hi": "बीमा शिकायत"}},
    {"id": "telecom_spam", "group": "civil", "police_side": False, "icon": "online", "name": {"en": "Spam and fraud calls (no money lost)", "hi": "स्पैम और धोखाधड़ी कॉल (पैसे नहीं गए)"}},
    {"id": "labour_wages", "group": "civil", "police_side": False, "icon": "work", "name": {"en": "Labour and wages", "hi": "श्रम और मज़दूरी"}},
    {"id": "municipal_civic", "group": "civic", "police_side": False, "icon": "civic", "name": {"en": "Municipal and civic issues", "hi": "नगर निगम और नागरिक समस्याएँ"}},
    {"id": "electricity", "group": "civic", "police_side": False, "icon": "civic", "name": {"en": "Electricity", "hi": "बिजली"}},
    {"id": "land_revenue", "group": "civil", "police_side": False, "icon": "home", "name": {"en": "Land and revenue", "hi": "ज़मीन और राजस्व"}},
    {"id": "rent_tenancy", "group": "civil", "police_side": False, "icon": "home", "name": {"en": "Rent and tenancy", "hi": "किराया और किरायेदारी"}},
    {"id": "family_matrimonial", "group": "civil", "police_side": False, "icon": "family", "name": {"en": "Family and marriage disputes", "hi": "परिवार और वैवाहिक विवाद"}},
    {"id": "senior_citizen", "group": "welfare", "police_side": False, "icon": "family", "name": {"en": "Senior citizens", "hi": "वरिष्ठ नागरिक"}, "helplines": [_H("Elderline", "एल्डरलाइन", "14567")]},
    {"id": "real_estate_rera", "group": "civil", "police_side": False, "icon": "home", "name": {"en": "Builder and real estate (RERA)", "hi": "बिल्डर और रियल एस्टेट (रेरा)"}},
    {"id": "govt_services_grievance", "group": "civic", "police_side": False, "icon": "govt", "name": {"en": "Government services and schemes", "hi": "सरकारी सेवाएँ और योजनाएँ"}},
    {"id": "mental_health_crisis", "group": "crisis", "police_side": False, "icon": "threat", "crisis": True, "name": {"en": "Mental health crisis", "hi": "मानसिक स्वास्थ्य संकट"}, "helplines": [_H("Tele-MANAS", "टेली-मानस", "14416"), _H("Emergency", "आपातकाल", "112")]},
    {"id": "legal_aid", "group": "legal", "police_side": False, "icon": "govt", "name": {"en": "Free legal aid", "hi": "मुफ़्त कानूनी सहायता"}, "helplines": [_H("NALSA legal aid", "नालसा कानूनी सहायता", "15100")]},
    {"id": "not_a_complaint", "group": "meta", "police_side": False, "icon": "", "name": {"en": "Not a complaint", "hi": "शिकायत नहीं"}},
]
for _d in FALLBACK_DOORS:
    _d.setdefault("helplines", [])
    _d.setdefault("portals", [])
    _d.setdefault("sensitive", False)
    _d.setdefault("crisis", False)
    _d.setdefault("escalate_above_station", False)
    _d["source"] = "mock"
CANONICAL_DOOR_IDS = [d["id"] for d in FALLBACK_DOORS]


def _pick(x, lang):
    if isinstance(x, dict):
        return x.get(lang) or x.get("en") or next(iter(x.values()), "")
    return x or ""


_RULES: list[tuple[str, re.Pattern]] = [
    ("cyber_financial_fraud", re.compile(r"upi|otp|fraud|scam|digital arrest|ठग|धोखा|paise? (?:gaye|chale)|पैसे (?:गए|कट)|kyc|link\b|लिंक|1930|₹|rs\.?\s?\d|rupe|रुपये", re.I)),
    ("labour_wages", re.compile(r"salary|wage|vetan|वेतन|मजदूरी|मज़दूरी|तनख्वाह|pagar|पगार|thekedar|ठेकेदार|pf\b", re.I)),
    ("domestic_violence", re.compile(r"dowry|दहेज|dahej|maarta|मारता|पीटता|beat(?:s|ing)? me|husband hits|sasural|ससुराल", re.I)),
    ("municipal_civic", re.compile(r"streetlight|street light|garbage|कचरा|kachra|सड़क|nali|नाली|drain|pothole|गड्ढ", re.I)),
    ("cyber_harassment_extortion", re.compile(r"instagram|fake profile|morph|sextort|blackmail|ब्लैकमेल|loan app", re.I)),
    ("lost_stolen_phone", re.compile(r"phone (?:chori|stolen|lost)|फ़ोन चोरी|फोन चोरी|mobile chori|मोबाइल चोरी", re.I)),
    ("consumer", re.compile(r"refund|defective|order|delivery|दुकानदार|shopkeeper|warranty", re.I)),
    ("rent_tenancy", re.compile(r"deposit|landlord|makan malik|मकान मालिक|kiraya|किराया|rent\b", re.I)),
    ("complaint_against_police", re.compile(r"fir (?:nahi|not|लिखने)|refus\w* (?:to )?(?:file|register)|थानेदार|police (?:ne )?(?:rishwat|bribe)|रिश्वत", re.I)),
]
_CRISIS = re.compile(r"suicide|kill myself|end my life|marna chahta|marna chahti|जीना नहीं|मरना चाहत|आत्महत्या|khudkushi|jeena nahi", re.I)
_RECENT = re.compile(r"abhi|just now|right now|आज|अभी|today|\bhour|घंटे|ghante|minute|मिनट", re.I)
_VAGUE_MONEY = re.compile(r"(?:paisa|पैसा|पैसे|money)\s*(?:kat|कट|deduct)", re.I)
_PHONE = re.compile(r"(?:\+91[\-\s]?)?\b[6-9]\d{9}\b")
_UPI = re.compile(r"\b[\w.\-]{2,64}@[a-z]{2,20}\b", re.I)
_AMT = re.compile(r"(?:₹|rs\.?|inr)\s?([\d,]+)", re.I)


def _mask(text: str) -> str:
    text = _PHONE.sub(lambda m: "[PHONE-…" + m.group(0)[-2:] + "]", text)
    text = re.sub(r"\b\d{9,18}\b", lambda m: "[ACCT-…" + m.group(0)[-2:] + "]", text)
    return text


def _script_lang(text: str) -> dict:
    blocks = [
        ("Devanagari", 0x0900, 0x097F, "hi"), ("Bengali", 0x0980, 0x09FF, "bn"), ("Gurmukhi", 0x0A00, 0x0A7F, "pa"),
        ("Gujarati", 0x0A80, 0x0AFF, "gu"), ("Oriya", 0x0B00, 0x0B7F, "or"), ("Tamil", 0x0B80, 0x0BFF, "ta"),
        ("Telugu", 0x0C00, 0x0C7F, "te"), ("Kannada", 0x0C80, 0x0CFF, "kn"), ("Malayalam", 0x0D00, 0x0D7F, "ml"),
        ("Ol_Chiki", 0x1C50, 0x1C7F, "sat"), ("Meetei_Mayek", 0xABC0, 0xABFF, "mni"), ("Arabic", 0x0600, 0x06FF, "ur"),
    ]
    counts: dict[str, int] = {}
    for ch in text:
        o = ord(ch)
        for name, lo, hi, _ in blocks:
            if lo <= o <= hi:
                counts[name] = counts.get(name, 0) + 1
                break
        else:
            if ch.isalpha():
                counts["Latin"] = counts.get("Latin", 0) + 1
    if not counts:
        return {"lang": "und", "confidence": 0.0, "script": "Other", "method": "default", "candidates": []}
    script = max(counts, key=counts.get)
    lang = next((l for n, _, _, l in blocks if n == script), "en")
    if script == "Latin":
        lang = "hi-Latn" if re.search(r"\b(hai|nahi|mera|meri|kya|gaya|gaye|paisa|ko|ne)\b", text, re.I) else "en"
    total = sum(counts.values())
    return {"lang": lang, "confidence": round(counts[script] / total, 2), "script": script, "method": "script", "candidates": [[lang, round(counts[script] / total, 2)]]}


class MockEngine:
    """Keyword-rule stand-in for sahi.engine.Engine. NOT the product. No model, no AI."""

    is_mock = True
    model_id = "mock (no model)"

    def __init__(self, doors: dict[str, dict] | None = None):
        self.doors = doors or {d["id"]: d for d in FALLBACK_DOORS}
        self.learned: list[dict] = []
        self.calls = 0

    def _hit(self, door_id: str, score: float, ui: str, reason_text: str, reason_lang: str = "en") -> dict:
        d = self.doors.get(door_id) or {"id": door_id, "name": {"en": door_id}}
        conf = "high" if score >= 0.75 else "medium" if score >= 0.6 else "low"
        return {
            "door_id": door_id,
            "name": _pick(d.get("name"), ui),
            "score": round(score, 3),
            "confidence": conf,
            "reasons": [
                {"kind": "example", "text": reason_text, "lang": reason_lang, "score": round(score + 0.04, 3)},
                {"kind": "mandate", "text": _pick(d.get("mandate"), ui) or "(mock) matches this door's role", "lang": ui, "score": round(score - 0.05, 3)},
            ],
            "helplines": d.get("helplines", []),
            "portals": d.get("portals", []),
            "sensitive": bool(d.get("sensitive")),
        }

    def analyze(self, req) -> dict:
        r = req if isinstance(req, dict) else req.model_dump()
        text = r["text"]
        ui = r.get("ui_lang") or "en"
        self.calls += 1
        lang = _script_lang(text)
        if r.get("lang_hint"):
            lang = {**lang, "lang": r["lang_hint"], "method": "hint", "confidence": 1.0}
        res: dict = {
            "id": "res_" + uuid.uuid4().hex[:12],
            "mock": True,
            "lang": lang,
            "text_masked": _mask(text),
            "crisis": [],
            "urgency": {"level": 0, "reasons": []},
            "golden_hour": False,
            "doors": [],
            "multi_door": [],
            "clarify": None,
            "abstain": False,
            "abstain_reason": None,
            "entities": {
                "phones": ["+91" + re.sub(r"\D", "", p)[-10:] for p in _PHONE.findall(text)],
                "upi_ids": _UPI.findall(text),
                "amounts_inr": [float(a.replace(",", "")) for a in _AMT.findall(text) if a.replace(",", "")],
            },
            "sensitive": False,
            "escalate_above_station": False,
            "model_calls": 0,
            "timings_ms": {"total": 1.0},
        }
        if _CRISIS.search(text):
            res["crisis"].append({
                "id": "self_harm",
                "banner": {"en": "You are not alone. Please talk to someone right now.", "hi": "आप अकेले नहीं हैं। कृपया अभी किसी से बात करें।"},
                "helplines": [_H("Tele-MANAS (24x7)", "टेली-मानस (24x7)", "14416"), _H("Emergency", "आपातकाल", "112")],
                "score": 0.8,
            })
            res["urgency"] = {"level": 3, "reasons": ["crisis"]}
            res["doors"].append(self._hit("mental_health_crisis", 0.82, ui, "I don't want to live any more", "en"))
            return res
        stripped = re.sub(r"\W", "", text)
        if len(stripped) < 6 or re.fullmatch(r"\s*(hello|hi|test|testing|hii+|namaste|नमस्ते)[\s!.]*", text, re.I):
            res["abstain"] = True
            res["abstain_reason"] = "not_a_complaint"
            return res
        if r.get("clarify_answer"):
            door = (r["clarify_answer"] or {}).get("door")
            pair = (r["clarify_answer"] or {}).get("pair") or ["cyber_financial_fraud", "banking_ombudsman"]
            for i, d in enumerate([door] if door else pair):
                if d in self.doors:
                    res["doors"].append(self._hit(d, 0.8 - 0.1 * i, ui, "(mock) your answer", ui))
            return res
        if _VAGUE_MONEY.search(text) and not re.search(r"fraud|ठग|otp|link|call", text, re.I):
            res["clarify"] = {
                "pair": ["cyber_financial_fraud", "banking_ombudsman"],
                "question": {"en": "Did someone trick you into paying, or did the bank deduct it by mistake?", "hi": "क्या किसी ने धोखे से पैसे भेजवाए, या बैंक ने गलती से काटे?"},
                "options": [
                    {"label": {"en": "Someone tricked me", "hi": "किसी ने धोखा दिया"}, "door": "cyber_financial_fraud"},
                    {"label": {"en": "The bank deducted it", "hi": "बैंक ने काटे"}, "door": "banking_ombudsman"},
                    {"label": {"en": "Not sure", "hi": "पता नहीं"}, "door": None},
                ],
            }
            res["doors"] = [self._hit("cyber_financial_fraud", 0.62, ui, "mera paisa kat gaya", "hi-Latn"),
                            self._hit("banking_ombudsman", 0.6, ui, "bank ne galat charge kaata", "hi-Latn")]
            return res
        hits = [(door, pat) for door, pat in _RULES if pat.search(text)]
        if not hits:
            res["abstain"] = True
            res["abstain_reason"] = "low_confidence"
            return res
        for i, (door, _pat) in enumerate(hits[:3]):
            res["doors"].append(self._hit(door, 0.84 - 0.09 * i, ui, "(mock) " + text[:60], lang["lang"]))
        top = res["doors"][0]["door_id"]
        if top == "cyber_financial_fraud":
            res["urgency"] = {"level": 2, "reasons": ["money lost"]}
            if _RECENT.search(text):
                res["golden_hour"] = True
                res["urgency"] = {"level": 3, "reasons": ["money lost", "recent"]}
        if len(hits) > 1:
            clauses = [c.strip() for c in re.split(r"[.।?!;]|\baur\b|और|\band\b", text) if c.strip()]
            for c in clauses[:4]:
                ds = [d for d, p in hits if p.search(c)]
                if ds:
                    res["multi_door"].append({"clause": _mask(c), "doors": ds})
        if top == "domestic_violence":
            res["doors"].insert(1, self._hit("local_police", 0.7, ui, "(mock) violence at home", "en"))
            res["doors"] = res["doors"][:3]
            res["urgency"] = {"level": 2, "reasons": ["violence"]}
        res["sensitive"] = any(h["sensitive"] for h in res["doors"])
        res["escalate_above_station"] = top == "complaint_against_police"
        return res

    def add_example(self, door_id: str, text: str, lang: str, source: str = "officer"):
        self.learned.append({"door": door_id, "text": text, "lang": lang, "source": source})
        return {"ok": True}

    def nearest_examples(self, text: str, lang: str, k: int = 3, door_id: str | None = None) -> list[dict]:
        return []


# --- mock store (in memory) ----------------------------------------------------------------------

_SEED = [
    # (lang, door, text, complainant, location, days_ago)  -- SYNTHETIC demo items, not real people
    ("hi", "cyber_financial_fraud", "मुझे 9876500001 से कॉल आया, KYC अपडेट के नाम पर OTP लिया और ₹45,000 कट गए। UPI refund.help@ybl पर भेजे।", "c01", "Maharashtra, Pune", 0),
    ("en", "cyber_financial_fraud", "Caller from 9876500001 said my KYC expired, I shared OTP and lost Rs 12,000 to refund.help@ybl", "c02", "Karnataka, Bengaluru Urban", 1),
    ("hi-Latn", "cyber_financial_fraud", "9876500001 se call aaya, bola KYC band ho jayega, OTP diya aur 30000 rs chale gaye", "c03", "Uttar Pradesh, Lucknow", 2),
    ("mr", "cyber_financial_fraud", "9876500001 वरून फोन आला, केवायसीच्या नावाने ओटीपी घेतला आणि ₹8,000 गेले", "c04", "Maharashtra, Nagpur", 3),
    ("ta", "cyber_financial_fraud", "9876500001 என்ற எண்ணிலிருந்து அழைப்பு வந்தது, OTP கொடுத்தேன், ₹20,000 போய்விட்டது", "c05", "Tamil Nadu, Chennai", 4),
    ("hi", "municipal_civic", "हमारी गली की स्ट्रीटलाइट दो महीने से बंद है, पाँचवीं बार शिकायत कर रहा हूँ।", "c10", "Madhya Pradesh, Bhopal", 0),
    ("hi", "municipal_civic", "गली की स्ट्रीटलाइट अब भी बंद है, कोई सुनवाई नहीं।", "c10", "Madhya Pradesh, Bhopal", 9),
    ("hi", "municipal_civic", "स्ट्रीटलाइट खराब है, अंधेरे में डर लगता है।", "c10", "Madhya Pradesh, Bhopal", 20),
    ("en", "road_accident_traffic", "A truck hit a scooter near the Andheri flyover signal at 9 am, rider injured.", "c20", "Maharashtra, Mumbai Suburban", 1),
    ("hi", "road_accident_traffic", "अंधेरी फ्लाईओवर सिग्नल पर सुबह 9 बजे ट्रक ने स्कूटर को टक्कर मारी।", "c21", "Maharashtra, Mumbai Suburban", 1),
    ("hi-Latn", "labour_wages", "Do mahine se thekedar ne salary nahi di, Tiruppur mill mein kaam karta hoon", "c30", "Tamil Nadu, Tiruppur", 5),
    ("hi-Latn", "domestic_violence", "Pati roz maarta hai aur dahej ke liye paise maangta hai", "c40", "Bihar, Patna", 2),
    ("en", "cyber_harassment_extortion", "Loan app agents from 9811100022 are sending morphed photos to my contacts", "c50", "Telangana, Hyderabad", 3),
    ("hi", "cyber_harassment_extortion", "लोन ऐप वाले 9811100022 से धमकी दे रहे हैं, फोटो एडिट करके भेज रहे हैं", "c51", "Rajasthan, Jaipur", 6),
    ("bn", "economic_offences", "চিট ফান্ডে ৫০,০০০ টাকা জমা দিয়েছিলাম, অফিস বন্ধ, মালিক পলাতক", "c60", "West Bengal, Kolkata", 10),
    ("en", "consumer", "Online order of a mixer arrived broken, seller refuses refund for 3 weeks", "c70", "Delhi, South Delhi", 12),
    ("hi", "complaint_against_police", "थाने में FIR लिखने से मना कर दिया और पैसे माँगे", "c80", "Uttar Pradesh, Agra", 7),
    ("en", None, "The new mobile tower on our roof makes a buzzing noise all night", "c90", "Kerala, Kochi", 4),
    ("hi", None, "मोबाइल टावर से रात भर आवाज़ आती है, सो नहीं पाते", "c91", "Kerala, Kochi", 6),
    ("hi", "rent_tenancy", "मकान मालिक तीन महीने से सिक्योरिटी डिपॉज़िट वापस नहीं कर रहा", "c95", "Gujarat, Ahmedabad", 15),
]


class MockStore:
    """In-memory stand-in for sahi.linking.ComplaintStore + linking functions. SYNTHETIC data only."""

    is_mock = True

    def __init__(self, seed: bool = True):
        self._lock = threading.Lock()
        self.items: dict[str, dict] = {}
        self._n = itertools.count(1)
        if seed:
            now = datetime.now(timezone.utc)
            for lang, door, text, cref, loc, days in _SEED:
                res = {"lang": {"lang": lang}, "text_masked": _mask(text), "doors": [{"door_id": door, "score": 0.8, "confidence": "high", "reasons": []}] if door else [],
                       "abstain": door is None, "urgency": {"level": 2 if door in ("cyber_financial_fraud", "domestic_violence") else 1, "reasons": []},
                       "sensitive": door in ("domestic_violence",), "escalate_above_station": door == "complaint_against_police",
                       "entities": {"phones": ["+91" + p for p in re.findall(r"[6-9]\d{9}", text)], "upi_ids": _UPI.findall(text)}}
                self.add(text, res, None, complainant_ref=cref, location=loc, ts=now - timedelta(days=days, hours=len(text) % 7), synthetic=True)

    @staticmethod
    def _hash(ref: str | None) -> str | None:
        return hashlib.sha256(("sahi-mock|" + ref).encode()).hexdigest()[:16] if ref else None

    def add(self, text, result, vector=None, complainant_ref=None, location=None, ts=None, status="new", synthetic=False) -> str:
        with self._lock:
            cid = f"C{next(self._n):05d}"
            doors = [d.get("door_id") for d in (result.get("doors") or [])]
            self.items[cid] = {
                "id": cid, "text": text, "text_masked": result.get("text_masked") or _mask(text),
                "lang": (result.get("lang") or {}).get("lang", "und"),
                "door_id": doors[0] if doors and not result.get("abstain") else None,
                "door_ids": doors,
                "urgency": int((result.get("urgency") or {}).get("level", 0)),
                "status": status, "ts": (ts or datetime.now(timezone.utc)).isoformat(),
                "complainant_hash": self._hash(complainant_ref), "location": location,
                "sensitive": bool(result.get("sensitive")), "escalate": bool(result.get("escalate_above_station")),
                "entities": result.get("entities") or {}, "result": result, "synthetic": synthetic,
            }
            return cid

    # -- queries --
    def get(self, cid):
        return self.items.get(cid)

    def list(self):
        return list(self.items.values())

    def set_status(self, cid, status):
        self.items[cid]["status"] = status

    def set_door(self, cid, door_id):
        self.items[cid]["door_id"] = door_id

    def repeats(self, cid) -> list[dict]:
        it = self.items[cid]
        if not it["complainant_hash"]:
            return []
        return [{"complaint_id": o["id"], "ts": o["ts"], "score": 0.9} for o in self.items.values()
                if o["id"] != cid and o["complainant_hash"] == it["complainant_hash"] and o["door_id"] == it["door_id"]]

    def duplicates(self, cid) -> list[dict]:
        it = self.items[cid]
        out = []
        for o in self.items.values():
            if o["id"] == cid or o["complainant_hash"] == it["complainant_hash"] or not it["door_id"]:
                continue
            if o["door_id"] == it["door_id"] and o["location"] == it["location"] and it["door_id"] not in ("cyber_financial_fraud",):
                dt = abs(datetime.fromisoformat(o["ts"]) - datetime.fromisoformat(it["ts"]))
                if dt < timedelta(days=2):
                    out.append({"complaint_id": o["id"], "ts": o["ts"], "score": 0.85})
        return out

    def campaigns(self) -> list[dict]:
        keys: dict[str, set[str]] = {}
        for it in self.items.values():
            ent = it["entities"] or {}
            for p in ent.get("phones", []):
                keys.setdefault("phone:" + p, set()).add(it["id"])
            for u in ent.get("upi_ids", []):
                keys.setdefault("upi:" + u.lower(), set()).add(it["id"])
        parent: dict[str, str] = {}

        def find(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for ids in keys.values():
            ids = sorted(ids)
            for a in ids[1:]:
                parent[find(a)] = find(ids[0])
        groups: dict[str, list[str]] = {}
        for ids in keys.values():
            for i in ids:
                groups.setdefault(find(i), [])
                if i not in groups[find(i)]:
                    groups[find(i)].append(i)
        out = []
        for n, (root, ids) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
            if len(ids) < 2:
                continue
            its = [self.items[i] for i in ids]
            ev = sorted({k for k, v in keys.items() if v & set(ids) and len(v) > 1})
            amounts = []
            for i in its:
                for a in _AMT.findall(i["text"]):
                    try:
                        amounts.append(float(a.replace(",", "")))
                    except ValueError:
                        pass
            out.append({
                "id": f"CMP{n + 1:03d}", "complaint_ids": sorted(ids), "victims": len({i["complainant_hash"] or i["id"] for i in its}),
                "languages": sorted({i["lang"] for i in its}), "states": sorted({(i["location"] or "?").split(",")[0] for i in its}),
                "total_inr": sum(amounts), "evidence": ev, "doors": sorted({i["door_id"] for i in its if i["door_id"]}),
                "first_seen": min(i["ts"] for i in its), "last_seen": max(i["ts"] for i in its),
            })
        return out

    def unmatched(self) -> list[dict]:
        ab = [i for i in self.items.values() if not i["door_id"]]
        if not ab:
            return []
        return [{"id": "U001", "size": len(ab), "complaint_ids": [i["id"] for i in ab], "examples": [i["text_masked"][:140] for i in ab[:3]],
                 "languages": sorted({i["lang"] for i in ab})}]

    def radar(self, weeks: int = 8) -> dict:
        now = datetime.now(timezone.utc)
        labels = []
        for w in range(weeks - 1, -1, -1):
            d = now - timedelta(weeks=w)
            y, wk, _ = d.isocalendar()
            labels.append(f"{y}-W{wk:02d}")
        counts: dict[str, list[int]] = {}
        for it in self.items.values():
            d = datetime.fromisoformat(it["ts"])
            y, wk, _ = d.isocalendar()
            lab = f"{y}-W{wk:02d}"
            if lab in labels and it["door_id"]:
                counts.setdefault(it["door_id"], [0] * weeks)[labels.index(lab)] += 1
        rising = []
        for door, c in counts.items():
            prev = sum(c[-4:-1]) / 3
            if c[-1] >= 2 and c[-1] > 1.5 * max(prev, 0.5):
                rising.append({"door_id": door, "this_week": c[-1], "prev_avg": round(prev, 2)})
        reps = []
        seen = set()
        for it in self.items.values():
            r = self.repeats(it["id"])
            key = (it["complainant_hash"], it["door_id"])
            if r and key not in seen and it["status"] not in ("resolved", "closed"):
                seen.add(key)
                allts = [it["ts"]] + [x["ts"] for x in r]
                reps.append({"complaint_id": it["id"], "door_id": it["door_id"], "count": len(r) + 1, "first_seen": min(allts), "status": it["status"]})
        return {"weeks": labels, "counts": counts, "rising": rising, "top_repeats": sorted(reps, key=lambda x: -x["count"])[:10]}


def now_ts() -> float:
    return time.time()
