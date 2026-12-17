"""Tests for sahi.text (rule-based). Sample sentences are hand-written test fixtures."""
import pytest

from sahi.text import (ascii_digits, detect_script, extract_entities, guess_language, mask_pii, normalize,
                       quality_flags, split_clauses, transliterate)

LANG_SAMPLES = [
    ("hi", "मेरा फोन कल बाज़ार में चोरी हो गया और पुलिस ने शिकायत नहीं लिखी है।"),
    ("mr", "माझा मोबाईल काल बाजारात चोरीला गेला आणि पोलिसांनी तक्रार घेतली नाही."),
    ("ne", "मेरो फोन हिजो बजारमा चोरी भयो र प्रहरीले उजुरी लिएन, के गर्ने?"),
    ("mai", "हमर फोन काल्हि बजार मे चोरि भ गेल आ पुलिस शिकायत नहि लेलक, अहाँ मदति करू।"),
    ("kok", "म्हजो फोन काल बाजारांत चोरलो आनी पुलिसान तक्रार घेतली ना, हांव कितें करूं?"),
    ("doi", "मेरा फोन कल बजार च चोरी होई गेआ ते पुलिस ने शकैत नेईं लिखी, तुस मदद करो।"),
    ("sa", "मम दूरभाषः ह्यः आपणे चोरितः अस्ति, आरक्षकाः च परिवादं न स्वीकृतवन्तः।"),
    ("brx", "आंनि फोनआ मैया बाजारआव खावखांबाय आरो पुलिसआ बिखौ लानो हाया, नों मदद खालामनो हायो?"),
    ("sd", "मुंहिंजो फोन कल्ह बाज़ार में चोरी थियो ऐं पुलिस शिकायत न लिखी, तव्हां मदद कयो।"),
    ("bn", "গতকাল বাজারে আমার ফোন চুরি হয়েছে এবং পুলিশ অভিযোগ নেয়নি।"),
    ("as", "কালি বজাৰত মোৰ ফোন চুৰি হৈছে আৰু আৰক্ষীয়ে অভিযোগ লোৱা নাই।"),
    ("pa", "ਕੱਲ੍ਹ ਬਾਜ਼ਾਰ ਵਿੱਚ ਮੇਰਾ ਫ਼ੋਨ ਚੋਰੀ ਹੋ ਗਿਆ ਅਤੇ ਪੁਲਿਸ ਨੇ ਸ਼ਿਕਾਇਤ ਨਹੀਂ ਲਿਖੀ।"),
    ("gu", "ગઈકાલે બજારમાં મારો ફોન ચોરાઈ ગયો અને પોલીસે ફરિયાદ લીધી નથી."),
    ("or", "ଗତକାଲି ବଜାରରେ ମୋ ଫୋନ ଚୋରି ହୋଇଗଲା ଏବଂ ପୋଲିସ ଅଭିଯୋଗ ନେଲା ନାହିଁ।"),
    ("ta", "நேற்று சந்தையில் என் தொலைபேசி திருடப்பட்டது, காவல்துறை புகாரை ஏற்கவில்லை."),
    ("te", "నిన్న మార్కెట్‌లో నా ఫోన్ దొంగిలించబడింది, పోలీసులు ఫిర్యాదు తీసుకోలేదు."),
    ("kn", "ನಿನ್ನೆ ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ ನನ್ನ ಫೋನ್ ಕಳ್ಳತನವಾಯಿತು, ಪೊಲೀಸರು ದೂರು ತೆಗೆದುಕೊಳ್ಳಲಿಲ್ಲ."),
    ("ml", "ഇന്നലെ ചന്തയിൽ എന്റെ ഫോൺ മോഷണം പോയി, പോലീസ് പരാതി സ്വീകരിച്ചില്ല."),
    ("sat", "ᱦᱤᱞᱟᱹᱝ ᱦᱟᱴ ᱨᱮ ᱤᱧᱟᱜ ᱯᱷᱚᱱ ᱪᱩᱨᱤ ᱮᱱᱟ ᱾"),
    ("mni", "ꯉꯔꯥꯡ ꯀꯩꯊꯦꯜꯗ ꯑꯩꯒꯤ ꯐꯣꯟ ꯍꯨꯟꯈꯤ꯫"),
    ("ur", "کل بازار میں میرا فون چوری ہو گیا اور پولیس نے شکایت نہیں لکھی۔"),
    ("sd", "ڪالهه بازار ۾ منهنجو فون چوري ٿيو ۽ پوليس شڪايت نه لکي."),
    ("ks", "راتھ بازرس منٛز گوو میون فون چوری تہٕ پولیس چھُ نہٕ شکایت لیکھان۔"),
    ("en", "My phone was stolen in the market yesterday and the police did not register my complaint."),
    ("hi-Latn", "mera phone kal market mein chori ho gaya aur police ne complaint nahi likhi"),
]


@pytest.mark.parametrize("lang,text", LANG_SAMPLES)
def test_language_samples(lang, text):
    g = guess_language(text)
    assert g.lang == lang, (g.lang, g.rule, g.candidates[:3], g.evidence)
    assert 0 <= g.confidence <= 1 and g.method in {"hint", "script", "rules", "default"} and g.rule


@pytest.mark.parametrize("text,lang", [
    ("mere account se 5000 kat gaye, please help me", "hi-Latn"),          # Hinglish + English words
    ("Please help, someone hacked my account", "en"),
    ("मेरा UPI account hack हो गया और paisa कट गया", "hi"),                 # mixed script -> Indic
    ("ते घरी होते आणि मी बाहेर होतो", "mr"),                                # Marathi lookalikes
    ("वह घर पर था और मैं बाहर था", "hi"),
    ("तपाईंको खाताबाट पैसा काटिएको छ", "ne"),
    ("میرا نمبر 9876543210 ہے اور پیسے کٹ گئے", "ur"),                      # Urdu + ASCII digits
])
def test_adversarial_lang(text, lang):
    assert guess_language(text).lang == lang


def test_hint_wins_and_adjusts():
    assert guess_language("मेरा फोन", hint="mr").lang == "mr"
    assert guess_language("mera phone", hint="hi").lang == "hi-Latn"
    assert guess_language("hello", hint="hin_Deva").method == "hint"
    assert guess_language("hello", hint="xx-unknown").method != "hint"


def test_empty_and_unknown():
    assert guess_language("").lang == "und"
    assert guess_language("12345 !!!").lang == "und"
    assert guess_language("Привет мир").lang == "und"


def test_detect_script():
    s = detect_script("नमस्ते hello")
    assert s.main == "Devanagari" and s.mixed
    assert detect_script("ᱥᱟᱱᱛᱟᱲᱤ").main == "Ol_Chiki"
    assert detect_script("ꯃꯩꯇꯩ").main == "Meetei_Mayek"
    assert detect_script("😀 123").main == "Other"


def test_normalize_and_digits():
    assert normalize("  a​b \n\t c  ") == "ab c"
    assert "‍" in normalize("क्‍ष")              # ZWJ kept inside Indic
    assert normalize("hi 😀") == "hi 😀"
    assert ascii_digits("९८७६५ ৪৩ ᱑᱒ ꯱ ٣ ۴") == "98765 43 12 1 3 4"
    assert normalize("९८७६५") == "९८७६५"                     # user text not altered


def test_phones():
    e = extract_entities("call ९८७६५ ४३२१० or +91-98765-43211, 09876543212, 022-2345 6789")
    assert e.phones[:3] == ["+919876543210", "+919876543211", "+919876543212"]
    assert "+912223456789" in e.phones
    assert extract_entities("helpline 1930 and 112").phones == []


def test_upi_vs_email_url_domain():
    e = extract_entities("pay to 9876543210@ybl or scam.pay@okaxis, mail me at ravi@gmail.com, visit abc-loan.in and https://bit.ly/x1")
    assert e.upi_ids == ["9876543210@ybl", "scam.pay@okaxis"]
    assert e.emails == ["ravi@gmail.com"]
    assert "abc-loan.in" in e.domains
    assert "+919876543210" in e.phones
    k = e.keys()
    assert {"upi:scam.pay@okaxis", "domain:abc-loan.in", "url:bit.ly/x1", "phone:+919876543210"} <= k
    assert "domain:gmail.com" not in k


def test_accounts_ifsc_cards_aadhaar_txn():
    e = extract_entities("खाता नंबर 123456789012 IFSC HDFC0001234, card 4111 1111 1111 1111, aadhaar 2345 6789 0123, UTR 412345678901")
    assert e.bank_accounts == ["123456789012"]
    assert e.ifsc == ["HDFC0001234"]
    assert "1111" in e.card_last4
    assert e.aadhaar_like == ["XXXX-XXXX-0123"]
    assert e.txn_refs == ["412345678901"]
    assert extract_entities("card ending 4321").card_last4 == ["4321"]
    assert extract_entities("order 123456789012").bank_accounts == []


@pytest.mark.parametrize("text,amt", [
    ("₹1,20,000 kat gaye", 120000), ("1.2 lakh gaye", 120000), ("Rs. 5000 lost", 5000), ("50k transfer", 50000),
    ("डेढ़ लाख रुपये", 150000), ("2 करोड़ का घोटाला", 2e7), ("5000/- liye", 5000), ("साढ़े तीन लाख", 350000),
    ("do lakh rupaye", 200000), ("৫০০০ টাকা", 5000),
])
def test_amounts(text, amt):
    assert extract_entities(text).amounts_inr == [amt]


def test_time_refs():
    e = extract_entities("abhi 10 minute pehle paise kate")
    assert e.recency_hours == pytest.approx(0)
    assert extract_entities("2 ghante pehle").recency_hours == 2
    kal = extract_entities("कल पैसे कटे").time_refs[0]
    assert kal.ambiguous and kal.recency_hours == 24
    assert extract_entities("yesterday").time_refs[0].ambiguous is False
    assert extract_entities("कलम खो गई").time_refs == []


def test_mask_pii():
    m = mask_pii("मेरा नंबर 98765 43210 है, mail a@b.com, खाता 123456789012\nupi x@ybl")
    assert "[PHONE-…10]" in m and "[EMAIL-…@b.com]" in m and "[ACCT-…12]" in m and "[UPI-…@ybl]" in m
    assert "98765" not in m and "\n" in m
    assert mask_pii("") == ""


def test_split_clauses():
    c = split_clauses("मेरा फोन चोरी हो गया और पुलिस ने FIR नहीं लिखी। उसके बाद मुझे धमकी भरे कॉल आने लगे")
    assert len(c) == 3 and all(c)
    assert split_clauses("salt and pepper") == ["salt and pepper"]
    assert split_clauses("") == []
    assert len(split_clauses("Rs. 5000 were taken from my account. Then they blocked me on WhatsApp too.")) == 2


def test_transliterate():
    assert transliterate("नमस्ते", "Tamil") == "நமஸ்தே"
    assert transliterate("नमस्ते hello 12", "Latin") == "namastē hello 12"
    assert transliterate("سلام", "Devanagari") == "سلام"
    assert transliterate("abc", "Klingon") == "abc"
    assert transliterate(None, "Tamil") == ""


def test_quality_flags():
    assert quality_flags("asdfghjkl")["gibberish"]
    assert quality_flags("hi")["too_short"]
    assert quality_flags("12345")["no_letters"]
    assert quality_flags("https://abc-loan.in/pay")["url_only"]
    assert quality_flags("helppppppp me")["repeated_char_run"]
    ok = quality_flags("Someone stole my phone near the bus stand this morning")
    assert not ok["gibberish"] and not ok["too_short"]
