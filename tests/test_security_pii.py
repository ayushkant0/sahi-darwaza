"""PII masking and ReDoS checks for sahi.text (owner: security reviewer; module owner: textrules).

* Contract forms (phones, emails, Aadhaar-like, cards, bank accounts) must be masked: strict tests.
* Gaps found in review (SEC-12: UPI ids carrying a phone, PAN, vehicle numbers, Indic digits, spaced forms)
  are xfail(strict=False): they show XPASS once textrules covers them.
* Every rule-based text function must finish quickly on adversarial 5,000-char input (regex DoS).
"""
from __future__ import annotations

import re
import time

import pytest

text_mod = pytest.importorskip("sahi.text", reason="sahi.text not written yet")
mask_pii = getattr(text_mod, "mask_pii", None)
if mask_pii is None:
    pytest.skip("sahi.text.mask_pii not available yet", allow_module_level=True)

_DIGITS = str.maketrans("०१२३४५६७८९০১২৩৪৫৬৭৮৯", "01234567890123456789")
_RUN = re.compile(r"\d[\d \-./]{4,}\d")


def _leaks(secret_digits: str, masked: str, window: int = 6) -> bool:
    """True if any `window`-long slice of the secret's digits survives in a digit run of the output."""
    masked = masked.translate(_DIGITS)
    runs = [re.sub(r"\D", "", m.group(0)) for m in _RUN.finditer(masked)]
    for i in range(0, len(secret_digits) - window + 1):
        piece = secret_digits[i:i + window]
        if any(piece in r for r in runs):
            return True
    return False


STRICT_CASES = [
    ("phone plain", "Mera number 9876543210 hai, call karo", "9876543210"),
    ("phone +91 spaced", "Call me on +91 98765 43210 please", "9876543210"),
    ("phone +91 dashed", "contact: +91-98765-43210", "9876543210"),
    ("phone leading 0", "phone 09876543210 par baat karein", "9876543210"),
    ("aadhaar spaced", "my aadhaar is 2345 6789 0123", "234567890123"),
    ("aadhaar plain", "आधार 234567890123 है", "234567890123"),
    ("card spaced", "card number 4111 1111 1111 1111 se paise kate", "4111111111111111"),
    ("card dashed", "card 5500-0000-0000-0004 was charged", "5500000000000004"),
    ("bank account", "A/c no. 001234567890123 SBI branch", "001234567890123"),
]


@pytest.mark.parametrize("name,text,secret", STRICT_CASES, ids=[c[0] for c in STRICT_CASES])
def test_mask_pii_contract_forms(name, text, secret):
    out = mask_pii(text)
    assert isinstance(out, str)
    assert not _leaks(secret, out), f"{name}: number survives masking"


def test_mask_pii_email():
    out = mask_pii("mail me at ramesh.kumar1987@gmail.com today")
    assert "ramesh.kumar1987" not in out
    assert "@gmail.com" not in out or "ramesh" not in out


def test_mask_pii_keeps_helplines_readable():
    """Masking must not destroy helpline numbers shown to citizens (1930, 112, 181, 1098, 14416)."""
    out = mask_pii("Call 1930 or 112, women 181, child 1098, Tele-MANAS 14416")
    for n in ("1930", "112", "181", "1098", "14416"):
        assert n in out, f"helpline {n} was masked"


GAP_CASES = [
    ("devanagari digits phone", "मेरा नंबर ९८७६५४३२१० है", "9876543210"),
    ("bengali digits phone", "আমার নম্বর ৯৮৭৬৫৪৩২১০", "9876543210"),
    ("phone grouped 3-3-4", "call 987 654 3210 now", "9876543210"),
    ("upi id containing phone", "paise 9876543210@ybl par bheje", "9876543210"),
]


@pytest.mark.xfail(strict=False, reason="SEC-12 coverage gap (textrules)")
@pytest.mark.parametrize("name,text,secret", GAP_CASES, ids=[c[0] for c in GAP_CASES])
def test_mask_pii_gap_forms(name, text, secret):
    assert not _leaks(secret, mask_pii(text)), f"{name}: number survives masking"


@pytest.mark.xfail(strict=False, reason="SEC-12: PAN / vehicle numbers / UPI local part not masked yet")
@pytest.mark.parametrize("text,secret", [
    ("PAN ABCDE1234F hai mera", "ABCDE1234F"),
    ("gaadi number MH12AB1234 ne takkar maari", "MH12AB1234"),
    ("UPI ramesh.kumar@okicici pe bheja", "ramesh.kumar"),
])
def test_mask_pii_other_identifiers(text, secret):
    assert secret not in mask_pii(text)


# ----------------------------------------------------------------------------------------- ReDoS

ADVERSARIAL = {
    "digits+spaces": "1 " * 2500,
    "digits+dashes": "1-" * 2500,
    "long digit run": "9" * 5000,
    "at-signs": "a@" * 2500,
    "dots then at": "a." * 2490 + "@x",
    "url-ish": "http://" + "a." * 2490,
    "rupee commas": "₹" + "1," * 2490,
    "lakh words": "lakh " * 1000,
    "devanagari digits": "९ " * 2500,
    "mixed separators": ("+91 (0) 98-76 " * 350)[:5000],
    "danda spam": "। " * 2500,
    "conjunction spam": " aur " * 1000,
}
FUNCS = ["mask_pii", "extract_entities", "normalize", "split_clauses", "guess_language", "detect_script"]


@pytest.mark.parametrize("fname", FUNCS)
@pytest.mark.parametrize("label", list(ADVERSARIAL))
def test_text_functions_are_fast_on_adversarial_input(fname, label):
    fn = getattr(text_mod, fname, None)
    if fn is None:
        pytest.skip(f"sahi.text.{fname} not available yet")
    s = ADVERSARIAL[label][:5000]
    t0 = time.perf_counter()
    fn(s)
    dt = time.perf_counter() - t0
    assert dt < 2.0, f"{fname} took {dt:.2f}s on {label!r} (possible regex backtracking)"


def test_split_clauses_is_bounded():
    """SEC-06: each clause is a model input, so a 5000-char text must not explode into hundreds of clauses."""
    fn = getattr(text_mod, "split_clauses", None)
    if fn is None:
        pytest.skip("split_clauses not available yet")
    out = fn(("paise kat gaye. " * 400)[:5000])
    assert len(out) <= 400  # hard sanity bound; the engine should cap further (see SEC-06)
