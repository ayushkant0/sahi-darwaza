"""Fixed parity sentences: embedded once by the BharatGen API (scripts/probe_api.py) and by the local
open weights (scripts/parity_check.py) to show the two give the same vectors.

These are runtime-check inputs only, NOT evaluation data. Written by the team/runtime agent,
mixed English, Hindi, Hinglish, Tamil, Bengali and Santali (Ol Chiki), short and long.
"""
PARITY_SENTENCES: list[tuple[str, str]] = [
    ("en", "Namaste from Param Embedding"),
    ("en", "Someone called me pretending to be from the bank and took money from my account through UPI."),
    ("en", "The streetlight on our lane has been broken for three weeks and nobody has repaired it."),
    ("en", "My landlord is refusing to return my security deposit after I vacated the flat."),
    ("hi", "मेरा मोबाइल फ़ोन बस में चोरी हो गया।"),
    ("hi", "मेरे पति रोज़ मारपीट करते हैं और दहेज की माँग करते हैं।"),
    ("hi", "दो महीने से ठेकेदार ने मज़दूरी नहीं दी है, हम क्या करें?"),
    ("hi-Latn", "mera paisa kat gaya, bank wale bol rahe hain ki transaction successful hai"),
    ("hi-Latn", "police station wale FIR likhne se mana kar rahe hain"),
    ("hi-Latn", "loan app wale meri photo edit karke rishtedaron ko bhej rahe hain"),
    ("ta", "என் பணம் திருடப்பட்டது, நான் புகார் அளிக்க வேண்டும்."),
    ("ta", "எங்கள் தெருவில் குப்பை பல நாட்களாக அள்ளப்படவில்லை."),
    ("bn", "আমার মোবাইল ফোন চুরি হয়ে গেছে।"),
    ("bn", "চিট ফান্ডে টাকা রেখেছিলাম, এখন কোম্পানি উধাও।"),
    ("sat", "ᱡᱚᱦᱟᱨ"),
    ("sat", "ᱟᱢᱟᱜ ᱧᱩᱛᱩᱢ ᱫᱚ ᱪᱮᱫ ᱠᱟᱱᱟ?"),
]

assert len(PARITY_SENTENCES) == 16


def texts() -> list[str]:
    return [t for _l, t in PARITY_SENTENCES]


def langs() -> list[str]:
    return [l for l, _t in PARITY_SENTENCES]
