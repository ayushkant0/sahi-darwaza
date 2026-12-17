"""Rule-based language guess (NO ML). Layers: hint > script > hand-written discriminators.

Every decision records the rule that fired (`rule`) and the matched markers (`evidence`).
`method` stays one of the contract values: "hint" | "script" | "rules" | "default".
"""
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field

import regex as re

from .normalize import normalize
from .scripts import detect_script, word_scripts

__all__ = ["LangGuess", "guess_language", "LANG_NAMES", "canonical_lang"]

LANG_NAMES = {
    "as": "Assamese", "bn": "Bengali", "brx": "Bodo", "doi": "Dogri", "gu": "Gujarati", "hi": "Hindi",
    "kn": "Kannada", "ks": "Kashmiri", "kok": "Konkani", "mai": "Maithili", "ml": "Malayalam",
    "mni": "Manipuri", "mr": "Marathi", "ne": "Nepali", "or": "Odia", "pa": "Punjabi", "sa": "Sanskrit",
    "sat": "Santali", "sd": "Sindhi", "ta": "Tamil", "te": "Telugu", "ur": "Urdu", "en": "English",
    "hi-Latn": "Hinglish (romanised Hindi)", "und": "Unknown",
}

_ALIASES = {
    "hin": "hi", "hindi": "hi", "mar": "mr", "marathi": "mr", "npi": "ne", "nep": "ne", "nepali": "ne",
    "mai": "mai", "maithili": "mai", "gom": "kok", "kok": "kok", "konkani": "kok", "doi": "doi", "dgo": "doi",
    "dogri": "doi", "san": "sa", "sanskrit": "sa", "brx": "brx", "bodo": "brx", "boro": "brx",
    "ben": "bn", "bengali": "bn", "bangla": "bn", "asm": "as", "assamese": "as", "pan": "pa", "punjabi": "pa",
    "guj": "gu", "gujarati": "gu", "ory": "or", "ori": "or", "odia": "or", "oriya": "or", "tam": "ta",
    "tamil": "ta", "tel": "te", "telugu": "te", "kan": "kn", "kannada": "kn", "mal": "ml", "malayalam": "ml",
    "sat": "sat", "santali": "sat", "mni": "mni", "manipuri": "mni", "meitei": "mni", "urd": "ur",
    "urdu": "ur", "kas": "ks", "kashmiri": "ks", "snd": "sd", "sindhi": "sd", "eng": "en", "english": "en",
    "hinglish": "hi-Latn", "hi-latn": "hi-Latn", "hi_latn": "hi-Latn", "hin_latn": "hi-Latn",
}


def canonical_lang(code: str | None) -> str | None:
    """Map hints like 'hin_Deva', 'Hindi', 'gom', 'hinglish' to our codes; None if unknown/empty."""
    if not code or not isinstance(code, str):
        return None
    c = code.strip()
    if not c or c.lower() in ("auto", "und", "none"):
        return None
    low = c.lower().replace(" ", "")
    if low in _ALIASES:
        return _ALIASES[low]
    if low in LANG_NAMES:
        return low
    base, _, scr = low.partition("_") if "_" in low else low.partition("-")
    b = _ALIASES.get(base, base if base in LANG_NAMES else None)
    if b is None:
        return None
    if scr == "latn" and b in ("hi", "ur"):
        return "hi-Latn"
    return b


@dataclass
class LangGuess:
    lang: str
    confidence: float
    script: str
    method: str                      # hint | script | rules | default
    candidates: list[tuple[str, float]] = field(default_factory=list)
    rule: str = ""                   # which rule fired, e.g. "deva.markers"
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"lang": self.lang, "confidence": self.confidence, "script": self.script,
                "method": self.method, "candidates": [list(c) for c in self.candidates],
                "rule": self.rule, "evidence": list(self.evidence)}


# ---------------------------------------------------------------- lexicons
# {lang: {weight: "space separated words"}}. Hand-written; cross-checked against FLORES-200 dev
# and IndicCorp v2 frequency lists (dev data only, not shipped).
_DEVA = {
    "hi": {3: "है हैं था थी थे नहीं मैं मैंने मुझे हूँ हूं तुम्हें आपको उसने उन्होंने क्योंकि लेकिन चाहिए किया हुआ",
           2: "में भी और यह वह लिए गया गई गए गयी हुई हुए होगा रहा रही रहे कैसे क्यों कहाँ कहां यहाँ वहाँ से सकता सकते सकती करने कुछ बहुत किसी द्वारा",
           1: "का की के को ने इस उस ये वो कि तो साथ अपने अपनी कर करते जाता जाती वाले वाली दिया लिया एवं जब तक"},
    "mr": {3: "आहे आहेत आहोत आहेस नाही नाहीत आणि मध्ये माझा माझी माझे माझ्या आम्ही तुम्ही तुमच्या आमच्या त्याच्या त्यांच्या त्याचा त्यांची मला तुला त्याला तिला आम्हाला तुम्हाला त्यांना यांनी त्यांनी त्याने आपण आपल्या कुठे केले केला केली झाले झाला झाली करून करण्यात करण्यासाठी करतात असतात असते असतो असलेल्या म्हणून म्हणजे तसेच किंवा देखील सुद्धा येथे इथे तिथे नंतर साठी खूप पाहिजे शकतो शकते शकतात काय काही गेले गेला गेली मिळाले",
           2: "हे पण तर मग असे असा अशी एका व",
           1: "ते तो ती या ला ही होते होता होती की"},
    "ne": {3: "छ छन् छु छौं छैन छैनन् थियो थिए थिएन हुन्छ हुन्छन् हुँदैन हुने भयो भएको भएका भएर भन्ने भनेर गर्न गर्ने गरेको गरेका गरिएको गर्छ गर्छन् गरेर गर्दै लाई लागि बाट पनि यो त्यो यस त्यस उनी उनको उनले मेरो हामी हाम्रो तपाईं तपाईंको तिमी आफ्नो धेरै सबै केही कुनै जसले कसरी कति अनि पछि सम्म भन्दा जस्तै हुँ सक्छ सकिन्छ एउटा रहेको गयो पर्छ चाहिन्छ राम्रो",
           2: "र तर मा जुन किन भने यी म",
           1: "ले हो त"},
    "mai": {3: "अछि छथि छल छलै छलाह छी छैक छैन्हि छन्हि अहाँ अहां अहाँक हुनका हुनकर हुनक एहि ओहि सेहो मुदा एकटा कयल कएल भेल भेलै गेल रहल करैत जाइत होइत सकैत लेल सभ सभक लोकनि हमर हमरा अपन ओकर एकर जाहि कोनो किछु जखन तखन कतय कोना किएक केर कें केँ सँ बला धरि करबाक कहलनि देलनि बेसी",
            2: "नहि आ ई ओ तँ",
            1: "मे जे"},
    "kok": {3: "आसा आसात आसलें आसले आशिल्लो आशिल्ली आशिल्लें आसता आसतात आसून हांव हावें म्हजो म्हजी म्हजें म्हज्या म्हाका तुजो तुजी तुमी तुमचो तुमकां आमचो आमकां ताका तिका तांकां ताणें तिणें तांणी तांचो हें जें कितें कित्याक खंय कशें जाल्यार जाल्यान जाल्ले जालें जालो जाता जातात नाका करपाक करुंक केल्लें केल्ली केल्लो कडेन वांगडा पसून थावन थंय हांगा खातीर मेरेन सारको चड बरें बरो मागीर पूण आयज फाल्यां सदांच पयलीं उपरांत आनी चो चें लागीं",
            2: "ना जाली जाला तें"},
    "doi": {3: "ऐ ऐन ऎ नेईं नेई नेईँ गी कन्नै एह् ओह् इसदे उसदे होंदा होंदी होंदे करदा करदी करदे जंदा जंदी जंदे सकदा सकदी सकदे गेआ गेई कीता कीती कीते कीतियां होआ लेई आस्तै थमां बारै किश होर फ्ही कुसै उप्पर करियै चाहिदा चाहिदी चाहिदे तुस तुसें असें साढ़ा थुआढ़ा थुआढ़े इक कम्म गल्ल",
            2: "बी दा च ते जां तां हा",
            1: "दी दे जे शा"},
    "sa": {3: "अस्ति सन्ति आसीत् भवति भवन्ति भविष्यति अभवत् इति एव अपि सः एषः एषा तत् एतत् इदम् इदं अयम् इयम् अहम् अहं त्वम् त्वं वयम् किम् किं कथम् कुत्र कदा यदा तदा यत्र तत्र अत्र तस्य अस्य तस्याः तेषाम् तेषां यस्य कृत्वा गत्वा कृतः कृते कर्तुम् कर्तुं स्म मम मया तेन अनेन एवम् सर्वे भवान् भवती भवतः करोति गच्छति अस्मि अस्माकम् अद्य श्वः इव चेत् यत् यः एकः जनाः विषये समीपे शक्नोति कोऽपि अतीव कतिपय",
           2: "च तु हि वा सह",
           1: "यदि परन्तु"},
    "brx": {3: "आरो दं दङ नङ नङा जायो जाबाय जादों जानाय बे बेयो बेनि बिसोर बिसोरनि बिनि बियो बिखौ बिथाङा आं आंनि नों नोंनि जोंनि मोनसे सासे गोबां जेरै थाखाय निफ्राय हाबा मानो बबे खालामनो खालामदों खालामनाय बुंनो दिनै मैया गाबोन जेब्ला अब्ला होनो होनना होननानै लानानै हायो हाया गैया गोनां नाथाय उनाव समाव लोगोसे गुबुन थानाय गासै गासैबो",
            2: "नि आव बि जों"},
    "sd": {3: "आहिनि आहिन आहियां हुओ हुया कयो कंदो कंदी कंदा थींदो थींदी वियो वेई चयो डिनो खे खां सां ऐं हिन हिकु हू उहो इहो इहा पंहिंजो पंहिंजी पंहिंजे मुंहिंजो असां असीं तव्हां सभु घणो घणा केतिरा छो जिते जडहिं तडहिं हाणे अजु सुभाणे लाइ साणु जंहिं जिनि",
           2: "थिया जो बि",
           1: "आहे थियो जा जी त"},
}
_DEVA_SUF = {   # (suffix, weight, min token length); first (longest) match only
    "mr": [("च्या", 2.5, 4), ("ांना", 2, 4), ("ामध्ये", 3, 6), ("मध्ये", 2.5, 6), ("ातील", 3, 5), ("ामुळे", 3, 6),
           ("ण्यात", 2.5, 5), ("ण्यासाठी", 3, 7), ("साठी", 2.5, 5), ("ाचा", 2, 4), ("ाची", 1.5, 4), ("ाचे", 2, 4),
           ("ांचा", 3, 5), ("ांची", 3, 5), ("ांचे", 3, 5), ("ाऊन", 2.5, 4), ("ेऊन", 2.5, 4), ("लेल्या", 3, 6),
           ("णारे", 2.5, 4), ("णारा", 2.5, 4), ("णारी", 2.5, 4)],
    "ne": [("हरू", 3, 4), ("हरु", 3, 4), ("्छन्", 3, 4), ("्छ", 2, 3), ("िएको", 3, 4), ("ेको", 2, 4), ("एको", 2, 4),
           ("नुहोस्", 3, 6), ("्दै", 2, 3), ("ँदैन", 3, 4), ("लाई", 3, 4), ("बाट", 2.5, 4), ("मा", 0.8, 5)],
    "mai": [("ैत", 2, 3), ("लनि", 3, 4), ("बाक", 2.5, 4), ("केँ", 2, 4), ("कें", 1.5, 4), ("थि", 1.5, 3)],
    "kok": [("ांत", 1.5, 4), ("ल्लो", 3, 4), ("ल्लें", 3, 4), ("ल्ल्या", 2.5, 5), ("पाक", 2.5, 5), ("ुंक", 2.5, 4),
            ("ांकां", 3, 5), ("ाचो", 3, 4), ("ांचो", 3, 5), ("ाचें", 3, 4), ("ांचें", 3, 5)],
    "doi": [("ेआ", 3, 3), ("ोआ", 2.5, 3), ("ह्", 3, 2), ("ंदा", 1, 4), ("ेंगी", 1, 5)],
    "sa": [("स्य", 2.5, 4), ("ानाम्", 3, 5), ("ानां", 2.5, 4), ("ेषु", 3, 4), ("ाभिः", 3, 4), ("ैः", 3, 3),
           ("ायाः", 3, 4), ("ायाम्", 3, 5), ("स्मिन्", 3, 5), ("न्ति", 2, 4), ("ामः", 3, 3), ("त्वा", 2.5, 4),
           ("तुम्", 3, 4), ("म्", 2.5, 3), ("त्", 1.2, 3), ("ाः", 2, 3), ("ः", 1.5, 3)],
    "brx": [("खौ", 3, 3), ("फोरा", 3, 4), ("फोर", 3, 4), ("फोरनि", 3, 5), ("निफ्राय", 3, 6), ("याव", 3, 4),
            ("आव", 2, 3), ("नानै", 3, 4), ("ब्ला", 3, 4), ("नाय", 2.5, 4), ("बाय", 2, 4), ("दों", 1.2, 4),
            ("नि", 1, 4), ("ौ", 1.5, 3)],
    "sd": [],
}
_SD_U_EXCLUDE = set("तु किंतु किन्तु परंतु परन्तु हेतु वस्तु गुरु साधु प्रभु बहु मधु ऋतु शत्रु धातु जंतु सेतु पशु शिशु आयु वायु विष्णु मृत्यु लघु बंधु बिंदु हिंदु".split())
_DEVA_PRIOR = {"hi": 1.0}

_BENG = {
    "as": {3: "আৰু মই মোৰ মোক আপুনি আপোনাৰ তেওঁ তেওঁলোক তেওঁৰ বুলি পৰা বাবে এজন হৈছে আছিল নহয় কিয় কেনেকৈ সকলো কিছুমান যিয়ে ইয়াৰ সৈতে নাইবা যেতিয়া ভিতৰত হৈছিল",
           2: "এটা এখন হৈ যি লৈ"},
    "bn": {3: "এবং আমার আপনি আপনার তিনি তার তাঁর তাদের তারা একটি জন্য থেকে সঙ্গে সাথে ছিল ছিলেন হয়েছে হয়েছিল করেছে করেন করছে করছি নয় কেন কোথায় কীভাবে হবে দিয়ে নিয়ে মধ্যে এর করতে রয়েছে",
           2: "আমি একটা আর করে যা"},
    "mni": {3: "অমসুং অসি অমা অদু হায়না ওইবা ওইনা মতমদা লৈবা হেন্না য়াম্না কয়া অদুবু অদোম্না মখোয়গী মসি মসিগী অসিগী মহাক্না করিগুম্বা নত্তে মরম মতম মীওই", 2: "ঐ গী দা"},
}
_BENG_SUF = {"as": [("বোৰ", 3, 4), ("টো", 2, 3), ("ত", 0.3, 3)], "bn": [("গুলো", 3, 5), ("টি", 1.5, 3)],
             "mni": [("গী", 3, 3), ("দা", 1.5, 3), ("না", 0.5, 3), ("বা", 0.8, 3), ("সিং", 3, 4), ("খি", 2.5, 3)]}

_ARAB = {
    "ur": {3: "ہے ہیں تھا تھی تھے نہیں بھی مجھے میرا میری میرے کیوں کیسے لیکن لیے لئے بہت کچھ کوئی", 2: "میں کے کی کا کو سے اور یہ وہ آپ کیا گیا ہوا نے کرنے ساتھ"},
    "sd": {3: "آهي آهن ۾ ۽ ٿيو ٿي ڪيو پنهنجي ڪري ڪرڻ لاءِ توهان جيڪو", 2: "جي جو کي کان سان ته تي هڪ"},
    "ks": {3: "تہٕ منز منٛز چُھ چھ چِھ چھُ چھِ پیٹھ اکھ زِ خٲطرٕ اوس کران", 2: "تہ کس"},
}
_SD_LETTERS = set("ٻڀٽٿٺڄڃڇڊڌڍڏڙڦڪڳڱڻ۾۽")
_KS_MARKS = set("ۄٲۆێؠٕٚٛٔ")
_UR_LETTERS = set("ٹڈڑںےہھ")

_EN = {3: "the is are was were of and to in for with from my your his her their our this that these those have has had been will would could should what when where which please",
       2: "i you he she it we they me him them a an not no do does did can be am on at by or but there here who how why there"}
_HIL = {3: "hai hain nahi nahin nhi mera meri mere mujhe mujhko hamara hamari humne maine usne unhone kya kyu kyun kyon kaise kaisa kahan kaun aur bhi kiya kiye hua hui hue hoga hogi gaya gayi gaye diya liya raha rahi rahe wala wali wale abhi paisa paise rupaye rupay bahut bohot kuch koi lekin kyunki isliye yahan wahan yeh woh unka unki uska uski iska chahiye sakta sakte sakti tha thi karo karna karke kar ke ki ko se mein hum aap apna apni jab phir agar ghar baat saath wapas bata batao bola kal aaj pehle baad",
        1: "ho de le ka par pe ye wo main tum log din ji haan thik"}


def _expand(d):
    out = {}
    for w, words in d.items():
        for word in words.split():
            out[unicodedata.normalize("NFC", word)] = max(out.get(word, 0), float(w))
    return out


_DEVA_W = {l: _expand(v) for l, v in _DEVA.items()}
_BENG_W = {l: _expand(v) for l, v in _BENG.items()}
_ARAB_W = {l: _expand(v) for l, v in _ARAB.items()}
_EN_W = _expand(_EN)
_HIL_W = _expand(_HIL)
for _d in (_DEVA_SUF, _BENG_SUF):
    for _l in _d:
        _d[_l] = sorted([(unicodedata.normalize("NFC", s), w, m) for s, w, m in _d[_l]], key=lambda x: -len(x[0]))

_TOKEN = re.compile(r"[\p{L}\p{M}‌‍]+(?:['’ʼ][\p{L}\p{M}]+)*")
_SINGLE = {"Gurmukhi": "pa", "Gujarati": "gu", "Oriya": "or", "Tamil": "ta", "Telugu": "te", "Kannada": "kn",
           "Malayalam": "ml", "Ol_Chiki": "sat", "Meetei_Mayek": "mni", "Dogra": "doi", "Tirhuta": "mai",
           "Khudawadi": "sd", "Sharada": "ks", "Takri": "doi"}


def _tokens(text: str) -> list[str]:
    return [t.replace("‌", "").replace("‍", "") for t in _TOKEN.findall(text)]


def _score(tokens, words, sufs, prior=None):
    scores = {l: (prior or {}).get(l, 0.0) for l in words}
    ev: dict[str, list[str]] = {l: [] for l in words}
    for tok in tokens:
        for l, wd in words.items():
            w = wd.get(tok)
            if w:
                scores[l] += w
                ev[l].append(tok)
                continue
            for suf, sw, mn in sufs.get(l, ()):
                if len(tok) >= mn and tok.endswith(suf) and tok != suf:
                    scores[l] += sw
                    ev[l].append("-" + suf)
                    break
    return scores, ev


def _finish(scores, ev, script, rule, default, temp=1.5, evidence_floor=0.0):
    best = max(scores.items(), key=lambda kv: kv[1])
    mx = best[1]
    exps = {l: math.exp((s - mx) / temp) for l, s in scores.items()}
    z = sum(exps.values())
    cands = sorted(((l, round(e / z, 3)) for l, e in exps.items()), key=lambda kv: -kv[1])
    lang = cands[0][0]
    has_ev = bool(ev.get(lang))
    if not has_ev and evidence_floor <= 0:
        lang = default
        method, rule = "default", rule + ".no_markers"
    else:
        method = "rules"
    conf = dict(cands).get(lang, 0.0)
    return LangGuess(lang=lang, confidence=round(min(max(conf, 0.05), 0.99), 3), script=script, method=method,
                     candidates=cands, rule=rule, evidence=ev.get(lang, [])[:8])


def _deva(text, tokens, script):
    scores, ev = _score(tokens, _DEVA_W, _DEVA_SUF, _DEVA_PRIOR)
    # character-level features
    for tok in tokens:
        if any(c in tok for c in "ॻॼॾॿ"):
            scores["sd"] += 4; ev["sd"].append(tok)
        if "ळ" in tok:
            scores["mr"] += 1.5; scores["kok"] += 1.5
        if tok.endswith("ु") and tok not in _SD_U_EXCLUDE and len(tok) >= 3:
            scores["sd"] += 1.5; ev["sd"].append("-ु")
        if any(a in tok for a in "'’ʼ"):
            scores["brx"] += 1.5; scores["doi"] += 1.5; scores["mai"] += 0.8
        if "ङ" in tok and "ङ्" not in tok:
            scores["brx"] += 1.5
        if "ँ" in tok:
            scores["sa"] -= 1
        if "ड़" in tok or "ढ़" in tok:
            scores["mr"] -= 0.5; scores["sa"] -= 1
    return _finish(scores, ev, script, "deva.markers", "hi")


def _beng(text, tokens, script):
    scores, ev = _score(tokens, _BENG_W, _BENG_SUF)
    for tok in tokens:
        if "ৰ" in tok:
            scores["as"] += 2.5; ev["as"].append("ৰ")
        elif "ৱ" in tok:
            scores["as"] += 1.5; scores["mni"] += 1; ev["as"].append("ৱ")
        elif "র" in tok:
            scores["bn"] += 1; scores["mni"] += 0.5; ev["bn"].append("র")
        if tok.startswith("ঙ"):
            scores["mni"] += 3; ev["mni"].append("ঙ-")
    return _finish(scores, ev, script, "beng.markers", "bn")


def _arab(text, tokens, script):
    scores, ev = _score(tokens, _ARAB_W, {})
    for ch in text:
        if ch in _SD_LETTERS:
            scores["sd"] += 1.5; ev["sd"].append(ch)
        elif ch in _KS_MARKS:
            scores["ks"] += 1.5; ev["ks"].append(ch)
        elif ch in _UR_LETTERS:
            scores["ur"] += 0.3
    g = _finish(scores, ev, script, "arab.markers", "ur")
    return g


def _latin(text, tokens, script):
    low = [t.lower() for t in tokens]
    en = sum(_EN_W.get(t, 0) for t in low)
    hl = sum(_HIL_W.get(t, 0) for t in low)
    evh = [t for t in low if t in _HIL_W][:8]
    eve = [t for t in low if t in _EN_W][:8]
    if en == 0 and hl == 0:
        return LangGuess("en", 0.5, script, "default", [("en", 0.5), ("hi-Latn", 0.5)], "latin.no_markers", [])
    p = 1 / (1 + math.exp(-(hl - en) / 2.0))
    if hl > en:
        return LangGuess("hi-Latn", round(min(p, 0.99), 3), script, "rules",
                         [("hi-Latn", round(p, 3)), ("en", round(1 - p, 3))], "latin.hinglish_words", evh)
    return LangGuess("en", round(min(1 - p, 0.99), 3), script, "rules",
                     [("en", round(1 - p, 3)), ("hi-Latn", round(p, 3))], "latin.english_words", eve)


_BY_SCRIPT = {"Devanagari": _deva, "Bengali": _beng, "Arabic": _arab, "Latin": _latin}


def guess_language(text: str, hint: str | None = None) -> LangGuess:
    """Rule-based language guess. Never raises."""
    try:
        return _guess(text, hint)
    except Exception as exc:  # pragma: no cover - defensive
        return LangGuess("und", 0.0, "Other", "default", [], "error", [type(exc).__name__])


def _guess(text, hint):
    t = normalize(text)
    si = detect_script(t)
    tokens = _tokens(t)
    hint_c = canonical_lang(hint)
    script = si.main
    # mixed Latin + Indic: let the Indic script decide when it is substantial
    fine = si.fine
    if fine == "Latin" and si.mixed:
        ws = word_scripts(tokens)
        for s, share in si.shares.items():
            if s != "Latin" and (share >= 0.3 or ws.get(s, 0) >= 0.34 * max(1, len(tokens))):
                fine = s
                break
    if hint_c:
        lang, rule, conf = hint_c, "hint", 0.99
        if hint_c in ("hi", "ur") and fine == "Latin":
            lang, rule = "hi-Latn", "hint+latin_script"
        elif hint_c == "hi-Latn" and fine == "Devanagari":
            lang, rule = "hi", "hint+devanagari_script"
        return LangGuess(lang, conf, script, "hint", [(lang, conf)], rule, [f"hint={hint}"])
    if si.n_letters == 0:
        return LangGuess("und", 0.0, script, "default", [], "no_letters", [])
    sub_tokens = [tk for tk in tokens if word_scripts([tk]).get(fine)] if fine != si.fine else tokens
    if fine in _SINGLE:
        lang = _SINGLE[fine]
        return LangGuess(lang, 0.97, script, "script", [(lang, 0.97)], f"script.{fine}", [fine])
    fn = _BY_SCRIPT.get(fine)
    if fn is None:
        return LangGuess("und", 0.2, script, "default", [], f"script.unsupported.{fine}", [fine])
    g = fn(t, sub_tokens, script)
    if fine != si.fine:
        g.rule = "mixed.indic_over_latin+" + g.rule
        g.confidence = round(g.confidence * 0.9, 3)
    return g
