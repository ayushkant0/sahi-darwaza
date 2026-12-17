"""PII scrubbing for human-written test data before it is saved or published.

Rule-based only. Keeps the fake identifiers that the Google Form scenarios give
on purpose (they let us test cross-language scam linking) and masks everything
else that looks like a phone number, long ID/account number, e-mail or UPI ID.
"""
from __future__ import annotations

import regex

# Fake identifiers printed in docs/google_form.md scenarios: these are allowed.
ALLOWED_PHONES = {"9000012345"}
ALLOWED_IDS = {"refundhelp@okaxis"}

_NUMRUN = regex.compile(r"(?<![\p{N}])(\+?\p{N}[\p{N} \-]{7,20}\p{N})(?![\p{N}])")
_EMAILISH = regex.compile(r"(?<![\w.])[\w.\-+]{2,}@[\w\-]{2,}(?:\.[\w\-]{2,})*", regex.UNICODE)


def _ascii_digits(s: str) -> str:
    out = []
    for ch in s:
        if ch.isdigit():
            try:
                import unicodedata

                out.append(str(unicodedata.digit(ch)))
            except (TypeError, ValueError):
                pass
    return "".join(out)


def _phone_core(digits: str) -> str | None:
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    if len(digits) == 11 and digits[0] == "0" and digits[1] in "6789":
        return digits[1:]
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits[2:]
    return None


def scrub(text: str) -> tuple[str, int]:
    """Return (scrubbed_text, n_masked). Handles ASCII and Indic digits."""
    n = 0

    def num_repl(m):
        nonlocal n
        raw = m.group(1)
        digits = _ascii_digits(raw)
        if len(digits) < 9:
            return raw
        core = _phone_core(digits)
        if core and core in ALLOWED_PHONES:
            return raw
        n += 1
        return "[PHONE]" if core else "[NUMBER]"

    def id_repl(m):
        nonlocal n
        s = m.group(0)
        if s.lower() in ALLOWED_IDS:
            return s
        n += 1
        return "[EMAIL]" if "." in s.split("@", 1)[1] else "[UPI-ID]"

    text = _NUMRUN.sub(num_repl, text)
    text = _EMAILISH.sub(id_repl, text)
    return text, n
