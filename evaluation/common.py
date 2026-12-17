"""Shared helpers for the evaluation suite: paths, JSONL I/O, door list, text keys."""
from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from pathlib import Path
from typing import Iterable, Iterator

import regex

ROOT = Path(os.environ.get("SAHI_ROOT", Path(__file__).resolve().parents[1]))
EVAL_DIR = ROOT / "evaluation"
RESULTS_DIR = EVAL_DIR / "results"
DATA_EVAL = ROOT / "data" / "eval"
PACK_DIR = ROOT / "data" / "packs" / "core"
IN22_DIR = DATA_EVAL / "in22"

# Canonical door ids, CONTRACTS.md section 9 (v1). Used when the pack is not
# available yet and to validate labels in the converters.
DOOR_IDS: list[str] = [
    "local_police", "cyber_financial_fraud", "cyber_harassment_extortion", "women_safety",
    "domestic_violence", "child_protection", "missing_person", "road_accident_traffic",
    "lost_stolen_phone", "economic_offences", "human_trafficking_bonded_labour",
    "drugs_narcotics", "sc_st_atrocity", "complaint_against_police", "corruption_officials",
    "consumer", "banking_ombudsman", "insurance", "telecom_spam", "labour_wages",
    "municipal_civic", "electricity", "land_revenue", "rent_tenancy", "family_matrimonial",
    "senior_citizen", "real_estate_rera", "govt_services_grievance", "mental_health_crisis",
    "legal_aid", "not_a_complaint",
]

DOOR_GROUP: dict[str, str] = {
    "local_police": "police", "cyber_financial_fraud": "cyber", "cyber_harassment_extortion": "cyber",
    "women_safety": "police", "domestic_violence": "police", "child_protection": "police",
    "missing_person": "police", "road_accident_traffic": "police", "lost_stolen_phone": "police",
    "economic_offences": "police", "human_trafficking_bonded_labour": "police",
    "drugs_narcotics": "police", "sc_st_atrocity": "police", "complaint_against_police": "legal",
    "corruption_officials": "legal", "consumer": "civil", "banking_ombudsman": "civil",
    "insurance": "civil", "telecom_spam": "civil", "labour_wages": "civil",
    "municipal_civic": "civic", "electricity": "civic", "land_revenue": "civil",
    "rent_tenancy": "civil", "family_matrimonial": "civil", "senior_citizen": "welfare",
    "real_estate_rera": "civil", "govt_services_grievance": "civic",
    "mental_health_crisis": "crisis", "legal_aid": "legal", "not_a_complaint": "meta",
}

# Language labels used across the suite (contract codes from sahi.text.guess_language)
LANG_NAMES: dict[str, str] = {
    "as": "Assamese", "bn": "Bengali", "brx": "Bodo", "doi": "Dogri", "gu": "Gujarati",
    "hi": "Hindi", "kn": "Kannada", "ks": "Kashmiri", "kok": "Konkani", "mai": "Maithili",
    "ml": "Malayalam", "mni": "Manipuri (Meitei)", "mr": "Marathi", "ne": "Nepali",
    "or": "Odia", "pa": "Punjabi", "sa": "Sanskrit", "sat": "Santali", "sd": "Sindhi",
    "ta": "Tamil", "te": "Telugu", "ur": "Urdu", "en": "English",
    "hi-Latn": "Hinglish (romanised Hindi)", "und": "Unknown",
}


def read_jsonl(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    with p.open(encoding="utf-8") as fh:
        for ln, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:  # pragma: no cover - reported to user
                raise ValueError(f"{p}:{ln}: bad JSON: {e}") from e
    return out


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with p.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def write_json(path: str | Path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=_json_default) + "\n", encoding="utf-8")


def _json_default(o):
    try:
        import numpy as np

        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    except Exception:  # pragma: no cover
        pass
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)


_WORD = regex.compile(r"[\p{L}\p{M}\p{N}]+")


def tokens(text: str) -> list[str]:
    """Unicode-aware word tokeniser (letters + combining marks + digits). Lower-cased."""
    t = unicodedata.normalize("NFC", text or "").casefold()
    return _WORD.findall(t)


def norm_key(text: str) -> str:
    """Normalised key for de-duplication: NFC, casefold, words only."""
    return " ".join(tokens(text))


def sha(text: str, n: int = 12) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def ngrams(toks: list[str], n: int) -> Iterator[tuple[str, ...]]:
    for i in range(len(toks) - n + 1):
        yield tuple(toks[i : i + n])


def load_door_ids(pack_dir: Path = PACK_DIR) -> list[str]:
    """Door ids from the pack if present, else the canonical contract list."""
    p = Path(pack_dir) / "doors.yaml"
    if p.exists():
        try:
            import yaml

            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            ids = [x["id"] for x in d.get("doors", []) if isinstance(x, dict) and x.get("id")]
            if ids:
                return ids
        except Exception:
            pass
    return list(DOOR_IDS)
