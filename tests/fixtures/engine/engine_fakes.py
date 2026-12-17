"""Test-only helpers for the engine tests (NOT used by the product).

* TopicClient: a deterministic stand-in for the embedding client whose vectors are built from a
  small topic lexicon (one axis per topic) plus per-text hash noise. It lets the tests control
  similarities exactly (same topic ~0.85+, different topics ~0). It never touches the network.
* shim_text_ops(): minimal rule-based stand-ins for sahi.text so the logic tests do not depend on
  another agent's in-progress module. The integration test uses the real sahi.text.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np

from sahi.engine import TextOps

DIM = 2048

TOPICS: dict[str, list[str]] = {
    "theft": ["stole", "theft", "chori", "चोरी", "चुरा", "gang", "beat me", "attack", "maara", "dhamki", "threat"],
    "fraud": ["otp", "upi", "fraud", "scam", "ठगी", "dhokha", "kyc", "link", "investment", "यूपीआई", "ओटीपी", "लिंक"],
    "bank": ["bank", "atm", "debited", "charges", "reversed", "बैंक", "एटीएम", "शुल्क"],
    "police": ["fir", "bribe", "rishwat", "रिश्वत", "thana", "थाने", "एफआईआर", "refused"],
    "civic": ["streetlight", "garbage", "kachra", "कचरा", "nali", "नाली", "pothole", "drain", "स्ट्रीटलाइट"],
    "dv": ["husband", "pati", "पति", "dowry", "dahej", "दहेज", "in-laws", "sasural", "ससुराल"],
    "mental": ["suicide", "live anymore", "jeena", "जीना", "आत्महत्या", "end my life", "जान दे"],
    "legal": ["lawyer", "vakil", "वकील", "legal advice", "court case", "कानूनी"],
    "govt": ["pension", "पेंशन", "certificate", "ration", "राशन"],
    "nac": ["hello", "test", "नमस्ते", "offer", "discount", "joke", "कैसे हो"],
    "urgent": ["right now", "emergency", "danger", "knife"],
    "slow": ["many months", "look into it"],
    "fast": ["today need help fast", "money lost today"],
}
_AXIS = {t: i for i, t in enumerate(TOPICS)}
NOISE = 0.35


def _noise(text: str) -> np.ndarray:
    seed = int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "little")
    v = np.random.default_rng(seed).standard_normal(DIM).astype(np.float32)
    v[: len(TOPICS)] = 0.0
    return v / np.linalg.norm(v)


def topic_vector(text: str) -> np.ndarray:
    t = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    v = np.zeros(DIM, np.float32)
    for topic, words in TOPICS.items():
        v[_AXIS[topic]] = sum(t.count(w.casefold()) for w in words)
    v += NOISE * _noise(t)
    return v / np.linalg.norm(v)


class TopicClient:
    """Duck-typed EmbedClient: embed / embed_with_info / backend / model_id, with a cache."""
    backend = "topic-fake"
    model_id = "param2-embedding"

    def __init__(self) -> None:
        self.cache: dict[tuple[str | None, str], np.ndarray] = {}
        self.requests = 0
        self.calls: list[dict] = []

    def embed_with_info(self, texts, *, instruction=None, purpose="index"):
        if isinstance(texts, str):
            raise TypeError("list expected")
        texts = list(texts)
        for t in texts:
            if not t.strip():
                raise ValueError("empty text")
        miss = [t for t in dict.fromkeys(texts) if (instruction, t) not in self.cache]
        n_req = 0
        if miss:
            n_req = 1
            self.requests += 1
            self.calls.append({"n": len(miss), "instruction": instruction, "purpose": purpose})
            for t in miss:
                self.cache[(instruction, t)] = topic_vector(t)
        out = np.stack([self.cache[(instruction, t)] for t in texts]) if texts else np.zeros((0, DIM), np.float32)
        return out, {"requests": n_req, "cache_hits": len(texts) - len(miss), "misses": len(miss)}

    def embed(self, texts, *, instruction=None, purpose="index"):
        return self.embed_with_info(texts, instruction=instruction, purpose=purpose)[0]


# --------------------------------------------------------------------------------------------- text shims

_DEVA = re.compile(r"[ऀ-ॿ]")
_HI_LATN = {"hai", "nahi", "mera", "mere", "meri", "ka", "ki", "ke", "aur", "kiya", "gaya", "wale", "mujhe", "abhi"}


@dataclass
class ShimEntities:
    phones: list = field(default_factory=list)
    amounts_inr: list = field(default_factory=list)
    time_refs: list = field(default_factory=list)

    def keys(self) -> set[str]:
        return {f"phone:{p}" for p in self.phones}


_TIME = [("just now", 0.5), ("abhi", 0.5), ("an hour ago", 1.0), ("today", 6.0), ("aaj", 6.0),
         ("yesterday", 30.0), ("last month", 720.0), ("last year", 8760.0)]


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _guess(text: str, hint=None) -> dict:
    if hint:
        return {"lang": hint, "confidence": 1.0, "script": "Other", "method": "hint", "candidates": [[hint, 1.0]]}
    if _DEVA.search(text):
        return {"lang": "hi", "confidence": 0.9, "script": "Devanagari", "method": "script", "candidates": [["hi", 0.9]]}
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & _HI_LATN:
        return {"lang": "hi-Latn", "confidence": 0.7, "script": "Latin", "method": "rules", "candidates": [["hi-Latn", 0.7]]}
    return {"lang": "en", "confidence": 0.7, "script": "Latin", "method": "rules", "candidates": [["en", 0.7]]}


def _split(text: str) -> list[str]:
    parts = re.split(r"[.?!।;]+|\b(?:and also|also|aur)\b|और", text)
    return [p.strip(" ,") for p in parts if p and p.strip(" ,")]


def _entities(text: str) -> ShimEntities:
    low = text.lower()
    amounts = [float(m) for m in re.findall(r"(?:rs\.?|₹)\s*(\d+)", low)]
    phones = ["+91" + m for m in re.findall(r"\b(\d{10})\b", text)]
    refs = [{"text": w, "recency_hours": h} for w, h in _TIME if w in low]
    return ShimEntities(phones=phones, amounts_inr=amounts, time_refs=refs)


def _mask(text: str) -> str:
    return re.sub(r"\b(\d{8})(\d{2})\b", lambda m: f"[PHONE-…{m.group(2)}]", text)


def shim_text_ops() -> TextOps:
    return TextOps(normalize=_normalize, guess_language=_guess, split_clauses=_split, extract_entities=_entities,
                   mask_pii=_mask)


def real_text_ops_or_none() -> TextOps | None:
    try:
        return TextOps.default()
    except Exception:  # noqa: BLE001
        return None
