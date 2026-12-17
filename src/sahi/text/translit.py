"""Rule-based transliteration via indic_transliteration (sanscript). Never raises."""
from __future__ import annotations

from indic_transliteration import sanscript

from .scripts import script_of

__all__ = ["transliterate"]

_SRC = {"Devanagari": "devanagari", "Bengali": "bengali", "Gurmukhi": "gurmukhi", "Gujarati": "gujarati",
        "Oriya": "oriya", "Tamil": "tamil", "Telugu": "telugu", "Kannada": "kannada", "Malayalam": "malayalam",
        "Ol_Chiki": "ol_chiki", "Meetei_Mayek": "manipuri"}
_TARGET = {"devanagari": "devanagari", "hindi": "devanagari", "marathi": "devanagari", "bengali": "bengali",
           "bangla": "bengali", "assamese": "assamese", "gurmukhi": "gurmukhi", "punjabi": "gurmukhi",
           "gujarati": "gujarati", "oriya": "oriya", "odia": "oriya", "tamil": "tamil", "telugu": "telugu",
           "kannada": "kannada", "malayalam": "malayalam", "ol_chiki": "ol_chiki", "meetei_mayek": "manipuri",
           "latin": "iso", "iso": "iso", "iast": "iast", "itrans": "itrans", "hk": "hk", "urdu": "urdu"}


def transliterate(text: str, to_script: str) -> str:
    """Transliterate every run of a supported Indic script into `to_script` (a script name such
    as "Devanagari", "Tamil", "Latin"/"ISO", "ITRANS", "IAST"). Latin, digits, punctuation, emoji
    and unsupported scripts (e.g. Arabic source text) pass through unchanged. Never raises."""
    try:
        if not text or not to_script:
            return text or ""
        tgt = _TARGET.get(str(to_script).strip().lower().replace(" ", "_").replace("-", "_"))
        if tgt is None:
            return text
        out, run, run_s = [], [], None

        def flush():
            if run:
                seg = "".join(run)
                src = _SRC.get(run_s)
                if src and not (src == tgt or (src == "bengali" and tgt == "assamese" and False)):
                    try:
                        seg = sanscript.transliterate(seg, src, tgt)
                    except Exception:
                        pass
                out.append(seg)
                run.clear()

        for ch in text:
            s = script_of(ch)
            if s is None:
                s = run_s if (run_s and ch in "‌‍") else None
            if s != run_s:
                flush()
                run_s = s
            run.append(ch)
        flush()
        return "".join(out)
    except Exception:
        return text
