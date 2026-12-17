"""Regex entity extraction and PII masking (no models).

All matching runs on ascii_digits(light_normalize(text)), which has the same length as the
light-normalised text, so spans map 1:1 for masking.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import regex as re

from .normalize import ascii_digits, light_normalize

__all__ = ["Entities", "TimeRef", "extract_entities", "mask_pii", "PSP_HANDLES"]

PSP_HANDLES = set("""okaxis okhdfcbank okicici oksbi okbizaxis ybl ibl axl paytm ptyes ptaxis pthdfc ptsbi upi apl yapl
rapl abfspay axisbank axisb icici hdfcbank sbi pnb boi barodampay unionbankofindia uboi kotak kbl kmbl indus federal fbl
idfcbank idfcfirst yesbank yesbankltd jupiteraxis fam sliceaxis airtel airtelpaymentsbank jio freecharge mobikwik ikwik
citi dbs hsbc sc rbl aubank cnrb centralbank cbin indianbank indbank iob uco psb mahb kvb tjsb dlb jkb sib csbpay equitas
bandhan ujjivan nsdl waaxis wahdfcbank wasbi waicici naviaxis superyes tapicici pockets payzapp ippb postbank dhani""".split())
_gaz = Path(__file__).resolve().parents[3] / "data/packs/core/gazetteers/upi_handles.txt"
try:
    if _gaz.exists():
        for _ln in _gaz.read_text(encoding="utf-8").splitlines():
            _h = _ln.strip().lstrip("@").lower()
            if _h and not _h.startswith("#"):
                PSP_HANDLES.add(_h.split()[0])
except OSError:
    pass

_TLDS = ("com|in|net|org|co|info|xyz|top|online|site|live|app|io|me|biz|club|shop|store|vip|win|link|click|ru|cn|tk|ml|ga|"
         "cf|gq|pw|cc|ly|gl|ai|gov|edu|nic|ac|page|tech|loan|finance|money|bank|cash|today|world|life|news|website|space|fun|"
         "icu|cyou|sbs|buzz|bond|cfd|work|support|help|services|digital|pro|mobi|asia|uk|us|ca|au|sg|ae|pk|bd|lk|np")
_SHORTENERS = {"bit.ly", "tinyurl.com", "goo.gl", "t.co", "cutt.ly", "rb.gy", "is.gd", "shorturl.at", "tiny.cc", "t.me", "wa.me"}
_COMMON = {"google.com", "gmail.com", "facebook.com", "instagram.com", "whatsapp.com", "youtube.com", "x.com", "twitter.com",
           "linkedin.com", "amazon.in", "flipkart.com", "telegram.org", "gov.in", "nic.in", "cybercrime.gov.in", "yahoo.com"}

URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'{}|\\^`\[\]]+")
EMAIL_RE = re.compile(r"(?i)\b[a-z0-9][a-z0-9._%+-]*@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b")
UPI_RE = re.compile(r"(?i)(?<![\w.@])([a-z0-9][a-z0-9._-]{0,255})@([a-z][a-z0-9]{1,63})(?![\w@]|\.[a-z])")
DOMAIN_RE = re.compile(rf"(?i)(?<![\w@.-])((?:[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?\.)+(?:{_TLDS}))(?![\w-])(/[^\s]*)?")
IFSC_RE = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
CARD_RE = re.compile(r"(?<!\d)(\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}(?:[ -]?\d{1,3})?)(?!\d)")
AADHAAR_RE = re.compile(r"(?<!\d)([2-9]\d{3}[ -]?\d{4}[ -]?\d{4})(?!\d)")
MOBILE_RE = re.compile(r"(?<![\d+])(?:(?:\+|00)\s?91[\s.-]?|\(\+?91\)\s?|91[\s-]|0\s?)?([6-9](?:[\s.-]?\d){9})(?!\d)")
LANDLINE_RE = re.compile(r"(?<![\d+])(?:\+91[\s-]?|\(?0)(\d{2,4})\)?[\s-](\d{3,4}[\s-]?\d{3,5})(?!\d)")
DIGITS_RE = re.compile(r"(?<!\d)(\d(?:[ -]?\d){8,17})(?!\d)")
_ACCT_KW = re.compile(r"(?i)(a/c|\bac\b|\bacc\b|acct|account|khata|khaata|खाता|खाते|अकाउंट|एकाउंट|অ্যাকাউন্ট|খাতা|கணக்கு|ఖాతా|ಖಾತೆ|അക്കൗണ്ട്|ખાતા|ਖਾਤਾ|ଖାତା|اکاؤنٹ|کھاتہ)")
_TXN_KW = re.compile(r"(?i)(utr|\bref\b|reference|txn|transaction|rrn|order|pnr|imei|आईडी|\bid\b)")
_AADHAAR_LABELLED = re.compile(r"(?i)(?:aadhaar|aadhar|adhar|आधार|uidai)\D{0,20}?(\d{4}[ -]?\d{4}[ -]?\d{4})(?!\d)")
_PAN_RE = re.compile(r"(?i)(?<![a-z0-9])[a-z]{3}[pcfhatbljg][a-z]\d{4}[a-z](?![a-z0-9])")
_AADHAAR_KW = re.compile(r"(?i)(aadhaar|aadhar|adhar|आधार|uidai|\buid\b)")
_CARD_KW = re.compile(r"(?i)(card|कार्ड|ending|last\s*4|last\s*four|xx+|\*{2,})")
LAST4_RE = re.compile(r"(?i)(?:ending(?:\s+(?:with|in))?|last\s*(?:4|four)\s*(?:digits?)?(?:\s*(?:is|are|:))?|(?:x{2,}|\*{2,})[ -]?(?:(?:x{4}|\*{4})[ -]?)*)\s*[:#-]?\s*(\d{4})(?!\d)")

# ---- amounts
_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_CUR_PRE = r"(?:₹|rs\.?|inr|rupees?|रु\.?|रू\.?|روپے|ரூ\.?|రూ\.?|ರೂ\.?|રૂ\.?)"
_CUR_POST = (r"(?:rupees?|rupaye|rupay|rupiya|rs\.?|/-|रुपये|रुपए|रूपये|रुपया|रुपयों|रुपये|টাকা|ৰাছি|ଟଙ୍କା|ரூபாய்|"
             r"రూపాయలు|ರೂಪಾಯಿ|രൂപ|રૂપિયા|ਰੁਪਏ|روپے)")
_MULT = {"k": 1e3, "thousand": 1e3, "hazar": 1e3, "hazaar": 1e3, "hajar": 1e3, "हज़ार": 1e3, "हजार": 1e3,
         "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "lakh.": 1e5, "लाख": 1e5, "crore": 1e7, "crores": 1e7,
         "cr": 1e7, "karod": 1e7, "karor": 1e7, "करोड़": 1e7, "करोड": 1e7, "कोटी": 1e7, "million": 1e6,
         "হাজার": 1e3, "লাখ": 1e5, "লক্ষ": 1e5, "কোটি": 1e7, "ஆயிரம்": 1e3, "லட்சம்": 1e5, "கோடி": 1e7,
         "వేలు": 1e3, "లక్షలు": 1e5, "లక్ష": 1e5, "కోట్లు": 1e7, "ಸಾವಿರ": 1e3, "ಲಕ್ಷ": 1e5, "ಕೋಟಿ": 1e7,
         "ആയിരം": 1e3, "ലക്ഷം": 1e5, "കോടി": 1e7, "હજાર": 1e3, "લાખ": 1e5, "કરોડ": 1e7, "ਹਜ਼ਾਰ": 1e3,
         "ਲੱਖ": 1e5, "ਕਰੋੜ": 1e7, "ହଜାର": 1e3, "ଲକ୍ଷ": 1e5, "କୋଟି": 1e7, "ہزار": 1e3, "لاکھ": 1e5, "کروڑ": 1e7}
_MULT_RE = "|".join(sorted((re.escape(k) for k in _MULT), key=len, reverse=True))
_WORDNUM = {"डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "dhai": 2.5, "ढाई": 2.5, "एक": 1, "ek": 1, "दो": 2, "do": 2,
            "तीन": 3, "teen": 3, "चार": 4, "char": 4, "पाँच": 5, "पांच": 5, "paanch": 5, "panch": 5, "छह": 6,
            "chhe": 6, "सात": 7, "saat": 7, "आठ": 8, "aath": 8, "नौ": 9, "nau": 9, "दस": 10, "das": 10,
            "बीस": 20, "bees": 20, "पचास": 50, "pachas": 50, "सौ": 100, "sau": 100}
_FRAC = {"सवा": 0.25, "sawa": 0.25, "साढ़े": 0.5, "साढे": 0.5, "sadhe": 0.5, "saadhe": 0.5, "पौने": -0.25, "paune": -0.25}
_WN_RE = "|".join(sorted((re.escape(k) for k in _WORDNUM), key=len, reverse=True))
_FR_RE = "|".join(sorted((re.escape(k) for k in _FRAC), key=len, reverse=True))
AMOUNT_RE = re.compile(
    rf"(?i)(?:(?P<pre>{_CUR_PRE})\s*(?P<n1>{_NUM})\s*(?P<m1>{_MULT_RE})?(?![\w])"
    rf"|(?P<n2>{_NUM})\s*(?P<m2>{_MULT_RE})(?![\w])\s*(?:{_CUR_POST})?"
    rf"|(?P<n3>{_NUM})\s*(?P<post>{_CUR_POST})"
    rf"|(?:(?P<fr>{_FR_RE})\s+)?(?P<w>{_WN_RE})\s+(?P<m4>{_MULT_RE})(?![\w]))")

# ---- time references: (regex, hours or None (=use number*unit), ambiguous)
_UNIT_H = {"min": 1 / 60, "minute": 1 / 60, "minutes": 1 / 60, "mins": 1 / 60, "मिनट": 1 / 60, "minat": 1 / 60,
           "hour": 1, "hours": 1, "hr": 1, "hrs": 1, "घंटे": 1, "घंटा": 1, "घण्टे": 1, "ghante": 1, "ghanta": 1,
           "day": 24, "days": 24, "दिन": 24, "din": 24, "week": 168, "weeks": 168, "हफ्ते": 168, "हफ़्ते": 168,
           "hafte": 168, "month": 720, "months": 720, "महीने": 720, "mahine": 720, "year": 8760, "years": 8760,
           "साल": 8760, "saal": 8760}
_UNIT_RE = "|".join(sorted((re.escape(k) for k in _UNIT_H), key=len, reverse=True))
TIME_NUM_RE = re.compile(rf"(?i)(?<!\w)(\d+|an?|ek|एक|aadha|aadhe|आधा|आधे|half an?)\s*({_UNIT_RE})\s*(ago|back|before|pehle|pahle|पहले|पूर्वी|se|से|ho gaye|ho gaya|हो गए|हो गया)(?!\w)")
TIME_SINCE_RE = re.compile(rf"(?i)(?<!\w)(?:it'?s been|it has been|been|for the (?:last|past))\s+(\d+|an?)\s*({_UNIT_RE})(?!\w)")
_TIME_WORDS = [
    (r"in the last hour|in the past hour|within an hour|last one hour|ek ghante me|ek ghante mein|एक घंटे में|pichhle ek ghante|पिछले एक घंटे", 1.0, False),
    (r"last year|pichle saal|pichhle saal|पिछले साल|पिछले वर्ष|years? ago|saal pehle|साल पहले|saal ho gaya|साल हो गया", 8760.0, False),
    (r"(?:a|one|ek|एक)\s+(?:month|mahina|महीना)\s+(?:ago|ho gaya|हो गया)|mahina ho gaya|महीना हो गया|mahine ho gaye|महीने हो गए|months? ago|a few months|kai mahine|कई महीने", 720.0, False),
    (r"weeks? ago|hafte ho gaye|हफ्ते हो गए|हफ़्ते हो गए|do hafte|दो हफ्ते", 336.0, False),
    (r"abhi abhi|अभी[- ]अभी|just now|right now|abhi|अभी|turant|तुरंत|आत्ता|अहिले|भर्खर|এইমাত্র|এখনই|এতিয়া|இப்போது|ఇప్పుడే|ಈಗಷ್ಟೇ|ಈಗ|ഇപ്പോൾ|હમણાં|અત્યારે|ਹੁਣੇ|ଏବେ|ابھی", 0.0, False),
    (r"few minutes ago|thodi der pehle|थोड़ी देर पहले|कुछ देर पहले|kuch der pehle", 0.25, False),
    (r"few hours ago|a couple of hours ago|couple of hours ago|कुछ घंटे पहले|kuch ghante pehle|do ghante pehle|दो घंटे पहले", 3.0, False),
    (r"this afternoon|this evening|aaj dopahar|aaj shaam|आज दोपहर|आज शाम", 6.0, False),
    (r"yesterday evening|yesterday night|kal shaam|कल शाम", 20.0, False),
    (r"this morning|aaj subah|आज सुबह|today|aaj|आज|আজ|আজি|இன்று|ఈరోజు|ఈ రోజు|ಇಂದು|ഇന്ന്|આજે|ਅੱਜ|ଆଜି|آج|आयज", 6.0, False),
    (r"last night|kal raat|कल रात", 12.0, True),
    (r"yesterday|गतकाल|গতকাল|நேற்று|నిన్న|ನಿನ್ನೆ|ഇന്നലെ|ગઈકાલે|ଗତକାଲି|हिजो|काल", 24.0, False),
    (r"kal|कल|کل|ਕੱਲ੍ਹ|কালি|काल्हि", 24.0, True),
    (r"parso|परसों", 48.0, True),
    (r"last week|pichle hafte|पिछले हफ्ते|पिछले सप्ताह", 168.0, False),
    (r"last month|pichle mahine|पिछले महीने", 720.0, False),
]
_NOT_NOW = re.compile(r"(?i)(?<![\w])(?:abhi\s+tak|abhi\s+bhi|अभी\s*तक|अभी\s*भी|ab\s+tak|अब\s*तक)(?![\w])")
_TIME_WORD_RES = [(re.compile(rf"(?i)(?<![\w])(?:{p})(?![\w])"), h, a) for p, h, a in _TIME_WORDS]


@dataclass
class TimeRef:
    text: str
    recency_hours: float | None
    ambiguous: bool = False


@dataclass
class Entities:
    phones: list[str] = field(default_factory=list)        # +91XXXXXXXXXX (mobiles), +91<STD><number> (landlines)
    upi_ids: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    bank_accounts: list[str] = field(default_factory=list)
    ifsc: list[str] = field(default_factory=list)
    amounts_inr: list[float] = field(default_factory=list)
    card_last4: list[str] = field(default_factory=list)
    aadhaar_like: list[str] = field(default_factory=list)  # masked only: XXXX-XXXX-1234
    time_refs: list[TimeRef] = field(default_factory=list)
    txn_refs: list[str] = field(default_factory=list)      # UTR / transaction ids (not linkable)

    def keys(self) -> set[str]:
        """Normalised linkable ids: phone:, upi:, email:, acct:, domain: (common platforms and
        shorteners excluded), url: (full URL for shorteners/social links)."""
        k = {f"phone:{p}" for p in self.phones} | {f"upi:{u}" for u in self.upi_ids}
        k |= {f"email:{e}" for e in self.emails} | {f"acct:{a}" for a in self.bank_accounts}
        k |= {f"domain:{d}" for d in self.domains if d not in _COMMON and d not in _SHORTENERS}
        for u in self.urls:
            host = _host(u)
            if host in _SHORTENERS or _reg_domain(host) in _COMMON:
                path = re.sub(r"(?i)^(?:https?://)?(?:www\.)?", "", u).rstrip("/")
                if "/" in path:
                    k.add(f"url:{path}")
        return k

    @property
    def recency_hours(self) -> float | None:
        v = [t.recency_hours for t in self.time_refs if t.recency_hours is not None]
        return min(v) if v else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["keys"] = sorted(self.keys())
        d["recency_hours"] = self.recency_hours
        return d


def _host(url: str) -> str:
    h = re.sub(r"(?i)^(?:https?://)?", "", url).split("/")[0].split("?")[0].split(":")[0].lower()
    return h[4:] if h.startswith("www.") else h


def _reg_domain(host: str) -> str:
    parts = host.strip(".").split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "org", "gov", "net", "ac", "edu", "firm", "gen", "ind", "nic", "res"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _add(lst, v):
    if v not in lst:
        lst.append(v)


def _luhn(num: str) -> bool:
    s, alt = 0, False
    for ch in reversed(num):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        s += d
        alt = not alt
    return s % 10 == 0


_V_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
        [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_V_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],
        [4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def _verhoeff(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def _ctx(d: str, start: int, end: int, before: int = 30, after: int = 12) -> str:
    return d[max(0, start - before):start] + " " + d[end:end + after]


class _Spans:
    def __init__(self):
        self.s: list[tuple[int, int, str, str]] = []   # start, end, kind, value

    def free(self, a, b):
        return all(b <= s or a >= e for s, e, _, _ in self.s)

    def add(self, a, b, kind, value=""):
        self.s.append((a, b, kind, value))


def _scan(t: str) -> tuple[Entities, _Spans]:
    d = ascii_digits(t)
    ent, sp = Entities(), _Spans()
    for m in URL_RE.finditer(d):
        u = m.group(0).rstrip(".,;:!?)]}'\"।")
        sp.add(m.start(), m.start() + len(u), "url")
        _add(ent.urls, u if u.lower().startswith("http") else "http://" + u)
        _add(ent.domains, _reg_domain(_host(u)))
        wa = re.search(r"wa\.me/(?:91)?([6-9]\d{9})", u)
        if wa:
            _add(ent.phones, "+91" + wa.group(1))
    for m in EMAIL_RE.finditer(d):
        if sp.free(m.start(), m.end()):
            sp.add(m.start(), m.end(), "email")
            _add(ent.emails, m.group(0).lower())
    for m in UPI_RE.finditer(d):
        if sp.free(m.start(), m.end()):
            sp.add(m.start(), m.end(), "upi")
            local, handle = m.group(1).lower(), m.group(2).lower()
            _add(ent.upi_ids, f"{local}@{handle}")
            mm = re.fullmatch(r"(?:91)?([6-9]\d{9})", local)
            if mm:
                _add(ent.phones, "+91" + mm.group(1))
    for m in DOMAIN_RE.finditer(d):
        if sp.free(m.start(), m.end()) and re.search(r"[a-zA-Z]", m.group(1).split(".")[0]):
            sp.add(m.start(), m.end(), "domain")
            _add(ent.domains, _reg_domain(m.group(1).lower()))
            if m.group(2):
                _add(ent.urls, "http://" + (m.group(1) + m.group(2)).rstrip(".,;:!?)]}'\"।").lower())
    for m in IFSC_RE.finditer(d):
        if sp.free(m.start(), m.end()):
            sp.add(m.start(), m.end(), "ifsc")
            _add(ent.ifsc, m.group(1))
    for m in CARD_RE.finditer(d):
        num = re.sub(r"\D", "", m.group(1))
        if 13 <= len(num) <= 19 and sp.free(m.start(), m.end()) and (_luhn(num) or _CARD_KW.search(_ctx(d, m.start(), m.end()))) \
                and not _ACCT_KW.search(_ctx(d, m.start(), m.end(), 30, 0)):
            sp.add(m.start(), m.end(), "card", num)
            _add(ent.card_last4, num[-4:])
    for m in DIGITS_RE.finditer(d):   # transaction refs before phones (UTR 12 digits)
        c = d[max(0, m.start() - 16):m.start()]
        if sp.free(m.start(), m.end()) and _TXN_KW.search(c) and not _ACCT_KW.search(c):
            sp.add(m.start(), m.end(), "txn")
            _add(ent.txn_refs, re.sub(r"\D", "", m.group(1)))
    for m in AADHAAR_RE.finditer(d):
        num = re.sub(r"\D", "", m.group(1))
        if not sp.free(m.start(), m.end()):
            continue
        c = d[max(0, m.start() - 30):m.start()]
        grouped = bool(re.search(r"[ -]", m.group(1)))
        if _AADHAAR_KW.search(c) or (_verhoeff(num) and grouped and not _TXN_KW.search(c) and not _ACCT_KW.search(c)):
            sp.add(m.start(), m.end(), "aadhaar", num)
            _add(ent.aadhaar_like, "XXXX-XXXX-" + num[-4:])
    for m in _AADHAAR_LABELLED.finditer(d):   # "aadhaar <12 digits>" even if not a valid UIDAI number
        num = re.sub(r"\D", "", m.group(1))
        if len(num) == 12 and sp.free(m.start(1), m.end(1)):
            sp.add(m.start(1), m.end(1), "aadhaar", num)
            _add(ent.aadhaar_like, "XXXX-XXXX-" + num[-4:])
    for m in _PAN_RE.finditer(d):
        if sp.free(m.start(), m.end()):
            sp.add(m.start(), m.end(), "pan", m.group(0).upper())
    for m in MOBILE_RE.finditer(d):
        if sp.free(m.start(), m.end()) and not _ACCT_KW.search(d[max(0, m.start() - 25):m.start()]):
            num = re.sub(r"\D", "", m.group(1))
            sp.add(m.start(), m.end(), "phone", num)
            _add(ent.phones, "+91" + num)
    for m in LANDLINE_RE.finditer(d):
        std, num = m.group(1), re.sub(r"\D", "", m.group(2))
        if len(std) + len(num) == 10 and std[0] != "0" and sp.free(m.start(), m.end()):
            sp.add(m.start(), m.end(), "phone", std + num)
            _add(ent.phones, "+91" + std + num)
    for m in DIGITS_RE.finditer(d):
        num = re.sub(r"\D", "", m.group(1))
        if 9 <= len(num) <= 18 and sp.free(m.start(), m.end()) and _ACCT_KW.search(d[max(0, m.start() - 40):m.start()]):
            sp.add(m.start(), m.end(), "acct", num)
            _add(ent.bank_accounts, num)
    for m in LAST4_RE.finditer(d):
        if sp.free(m.start(1), m.end(1)):
            sp.add(m.start(1), m.end(1), "last4")
            _add(ent.card_last4, m.group(1))
    for m in AMOUNT_RE.finditer(d):
        if not sp.free(m.start(), m.end()):
            continue
        v = _amount(m)
        if v is not None and v > 0:
            sp.add(m.start(), m.end(), "amount")
            _add(ent.amounts_inr, v)
    low = d
    for m in _NOT_NOW.finditer(low):          # "abhi tak" = "still/yet", not "right now"
        sp.add(m.start(), m.end(), "not_time")
    for m in TIME_SINCE_RE.finditer(low):
        n = m.group(1).lower()
        val = 1.0 if n in ("a", "an") else float(n)
        ent.time_refs.append(TimeRef(m.group(0), round(val * _UNIT_H[m.group(2).lower()], 3), False))
        sp.add(m.start(), m.end(), "time")
    for m in TIME_NUM_RE.finditer(low):
        n = m.group(1).lower()
        val = {"a": 1, "an": 1, "ek": 1, "एक": 1, "aadha": 0.5, "आधा": 0.5, "aadhe": 0.5, "आधे": 0.5}.get(n)
        if val is None:
            val = 0.5 if n.startswith("half") else float(n)
        ent.time_refs.append(TimeRef(m.group(0), round(val * _UNIT_H[m.group(2).lower()], 3), False))
        sp.add(m.start(), m.end(), "time")
    for rx, h, amb in _TIME_WORD_RES:
        for m in rx.finditer(low):
            if sp.free(m.start(), m.end()):
                sp.add(m.start(), m.end(), "time")
                ent.time_refs.append(TimeRef(m.group(0), h, amb))
    return ent, sp


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _amount(m) -> float | None:
    try:
        if m.group("n1") is not None:
            mult = _MULT.get((m.group("m1") or "").lower(), 1)
            return round(_num(m.group("n1")) * mult, 2)
        if m.group("n2") is not None:
            return round(_num(m.group("n2")) * _MULT[m.group("m2").lower()], 2)
        if m.group("n3") is not None:
            return round(_num(m.group("n3")), 2)
        if m.group("w") is not None:
            base = _WORDNUM[m.group("w").lower()]
            fr = _FRAC.get((m.group("fr") or "").lower(), 0)
            if fr == 0.25 and m.group("fr").lower() in ("सवा", "sawa") and base == 1:
                base = 1.25
            elif fr:
                base = base + fr
            return round(base * _MULT[m.group("m4").lower()], 2)
    except (ValueError, KeyError, AttributeError):
        return None
    return None


_LONG_DIGITS = re.compile(r"\d{25,}")


def _break_runs(t: str) -> str:
    """DoS guard: split absurd digit runs (25+) into 20-digit chunks so the
    phone/account regexes can't backtrack for seconds. Real ids are <= 18 digits."""
    if len(t) < 25:
        return t
    return _LONG_DIGITS.sub(lambda m: " ".join(m.group(0)[i:i + 20] for i in range(0, len(m.group(0)), 20)), t)


def extract_entities(text: str) -> Entities:
    """Phones, UPI ids, URLs, domains, emails, accounts, IFSC, INR amounts, card last-4,
    masked Aadhaar-like numbers, time references, transaction refs. Never raises."""
    try:
        return _scan(_break_runs(light_normalize(text)))[0]
    except Exception:  # pragma: no cover - defensive
        return Entities()


def _tail(v: str, n: int = 2) -> str:
    digits = re.sub(r"\D", "", v)
    return (digits or v)[-n:]


def mask_pii(text: str) -> str:
    """Replace phones, emails, UPI ids, bank accounts, Aadhaar-like and card numbers with
    tokens such as [PHONE-…12] (last 2 digits kept). Keeps line breaks."""
    try:
        t = _break_runs(light_normalize(text))
        _, sp = _scan(t)
    except Exception:  # pragma: no cover
        return ""
    out, pos = [], 0
    for a, b, kind, val in sorted(sp.s):
        if a < pos:
            continue
        seg = t[a:b]
        if kind == "phone":
            tok = f"[PHONE-…{_tail(val or seg)}]"
        elif kind == "email":
            tok = "[EMAIL-…@" + seg.split("@", 1)[1].lower() + "]"
        elif kind == "upi":
            tok = "[UPI-…@" + seg.split("@", 1)[1].lower() + "]"
        elif kind == "acct":
            tok = f"[ACCT-…{_tail(val)}]"
        elif kind == "aadhaar":
            tok = f"[AADHAAR-…{_tail(val)}]"
        elif kind == "pan":
            tok = "[PAN]"
        elif kind == "card":
            tok = f"[CARD-…{_tail(val)}]"
        else:
            continue
        out.append(t[pos:a])
        out.append(tok)
        pos = b
    out.append(t[pos:])
    return "".join(out)
