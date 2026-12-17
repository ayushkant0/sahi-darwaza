"""sahi.kb: knowledge-pack loader (docs/CONTRACTS.md section 4).

    from sahi.kb import load_pack
    pack = load_pack("data/packs/core")          # strict: raises PackError listing every error
    pack.doors["cyber_financial_fraud"].label("hi")

CLI: ``python -m sahi.kb validate data/packs/core`` prints every error and warning.
"""
from .loader import PackError, default_learned_path, load_pack, validate_pack
from .models import (FALLBACK_LANGS, ClarifyOption, ClarifyPair, Contact, CrisisCategory, Door, Example, Issue, Pack,
                     Thresholds, UrgencySpec, pick)

__all__ = [
    "load_pack", "validate_pack", "PackError", "default_learned_path", "Pack", "Door", "Example", "Contact",
    "ClarifyPair", "ClarifyOption", "CrisisCategory", "UrgencySpec", "Thresholds", "Issue", "pick", "FALLBACK_LANGS",
]
