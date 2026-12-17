"""Settings for the embedding runtime.

Values come from the process environment first, then from the repo's `.env` file
(read with python-dotenv, never printed). Two deliberate exceptions:

* ``SAHI_ALLOW_API`` is read ONLY from the real process environment. A `.env` file can
  therefore never silently switch on spending of the BharatGen API budget.
* Secrets (``PARAM_API_KEY``, ``HF_TOKEN``) are returned to callers but never logged,
  printed or put in ``repr()``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

MODEL_ID = "param2-embedding"                       # API model name, also the cache-key model tag
HF_REPO_ID = "bharatgenai/Param2-Embedding-1.4B"    # open weights (Apache-2.0, gated on HF)
# Commit of the HF repo whose remote code (trust_remote_code) was read and audited (docs/RUNTIME.md).
# The local server refuses any other snapshot unless --allow-unreviewed is passed.
# Loaders pass revision=REVIEWED_REVISION to from_pretrained.
REVIEWED_REVISION: str | None = "87559b19396cd2de69b45854e4b148fb06fa047c"
# sha256 of every file whose contents decide which code runs (reviewed 17 Dec 2026). The server verifies them
# before calling from_pretrained(trust_remote_code=True), so a tampered cache or new upstream code is refused.
REVIEWED_CODE_SHA256 = {
    "configuration_param2_embedding.py": "bb6b9f30fbfcaf5b8198d01bac4cab9873b7bdb1804d6df4428f44f91e164b42",
    "modeling_param2_embedding.py": "835d1101cad305547ac478471261a5c9a7f82645897c16ffb2f104f726bee5c4",
    "config.json": "4a005e057a9e534b65d7015c76dfbcbc1620220e4dec8306bf1b072f075dcfd3",
    "tokenizer_config.json": "36a04ff6211b3dc210001dd4c7688388f9aa6fd521c4dd54195e49af0bae4725",
}
DIM = 2048
Q_RETRIEVE = "Retrieve text based on user query."   # model card default query instruction

DEFAULT_API_BASE = "https://api-3cf4b59f.bharatgen.com/v1"
DEFAULT_LOCAL_BASE = "http://127.0.0.1:8811/v1"
DEFAULT_API_BUDGET = 80

# Keys we accept from .env. Anything else in .env is ignored by this module.
_DOTENV_KEYS = (
    "BHARATGEN_API_KEY", "PARAM_API_KEY", "PARAM_API_BASE", "HF_TOKEN", "SAHI_EMBED_BACKEND", "SAHI_LOCAL_EMBED_URL",
    "SAHI_API_BUDGET", "SAHI_EMBED_CACHE", "SAHI_CALL_LOG", "SAHI_API_BUDGET_FILE",
    "SAHI_EMBED_BATCH", "SAHI_EMBED_TIMEOUT", "SAHI_MODEL_REVISION",
)


def _root() -> Path:
    env_root = os.environ.get("SAHI_ROOT")
    return Path(env_root) if env_root else REPO_ROOT


def _dotenv() -> dict[str, str]:
    path = _root() / ".env"
    if not path.is_file():
        return {}
    try:
        from dotenv import dotenv_values
    except ImportError:  # pragma: no cover - python-dotenv is a base dep
        return {}
    vals = dotenv_values(path)
    return {k: v for k, v in vals.items() if k in _DOTENV_KEYS and v}


def env(name: str, default: str | None = None) -> str | None:
    """Process env first, then `.env` (only whitelisted keys), then default."""
    val = os.environ.get(name)
    if val not in (None, ""):
        return val
    return _dotenv().get(name, default)


def api_allowed() -> bool:
    """True only when SAHI_ALLOW_API=1 is set in the real process environment."""
    return os.environ.get("SAHI_ALLOW_API", "") == "1"


@dataclass(frozen=True)
class Paths:
    root: Path
    cache: Path
    call_log: Path
    budget: Path
    index_dir: Path
    runtime_dir: Path

    @classmethod
    def default(cls) -> "Paths":
        root = _root()
        runtime = root / "data" / "runtime"
        return cls(
            root=root,
            cache=Path(env("SAHI_EMBED_CACHE") or root / "data" / "cache" / "embeddings.sqlite"),
            call_log=Path(env("SAHI_CALL_LOG") or runtime / "model_calls.jsonl"),
            budget=Path(env("SAHI_API_BUDGET_FILE") or runtime / "api_budget.json"),
            index_dir=root / "data" / "index",
            runtime_dir=runtime,
        )


@dataclass(frozen=True)
class Secret:
    """Wraps a secret so it never shows up in repr/str/logs."""
    value: str = field(repr=False)

    def __repr__(self) -> str:
        return "Secret(***)" if self.value else "Secret(<empty>)"

    __str__ = __repr__

    def __bool__(self) -> bool:
        return bool(self.value)


def api_key() -> Secret:
    # BHARATGEN_API_KEY is the name the event checklist uses; PARAM_API_KEY is the older name.
    return Secret(env("BHARATGEN_API_KEY", "") or env("PARAM_API_KEY", "") or "")


def hf_token() -> Secret:
    return Secret(env("HF_TOKEN", "") or env("HUGGING_FACE_HUB_TOKEN", "") or "")
