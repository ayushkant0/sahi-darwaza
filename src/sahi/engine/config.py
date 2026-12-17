"""Engine configuration. Every knob the evaluation agent may ablate lives here.

    from sahi.engine import EngineConfig, INSTRUCTIONS
    cfg = EngineConfig(dims=256, query_instruction=INSTRUCTIONS["none"], w_mandate=0.0)
    eng2 = eng.with_config(cfg)        # re-uses the already embedded pack vectors (no new model call
                                       # unless doc_instruction changes, and then only cache misses)
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from ..kb.models import Thresholds

try:  # the contract constant; keep a literal fallback so this module imports even without sahi.embed
    from ..embed import Q_RETRIEVE
except Exception:  # pragma: no cover
    Q_RETRIEVE = "Retrieve text based on user query."

# Named query instructions for ablations. Documents are embedded with doc_instruction (default None).
INSTRUCTIONS: dict[str, str | None] = {
    "retrieve": Q_RETRIEVE,
    "none": None,
    "classify": "Classify the given citizen complaint into the government office or helpline that handles it.",
    "similar": "Retrieve complaints that describe the same kind of problem.",
}

# Built-in thresholds on the combined door score, used when thresholds.json has neither the language
# nor a "default" entry. Measured on the real model (local open weights) with the core pack; the eval
# agent overwrites them per language in data/packs/core/thresholds.json (dev set only).
DEFAULT_THRESHOLDS = Thresholds(accept=0.50, margin=0.03, abstain=0.36)

ALLOWED_DIMS = (256, 512, 1024, 2048)


@dataclass(frozen=True)
class EngineConfig:
    # --- embedding
    dims: int = 2048                                  # 2048 | 1024 | 512 | 256 (Matryoshka truncation)
    query_instruction: str | None = Q_RETRIEVE        # instruction for complaint texts (queries)
    doc_instruction: str | None = None                # instruction for pack views (documents); model card: none
    embed_masked: bool = True                         # embed the PII-masked text (privacy; same routing)
    max_clauses: int = 6                              # clauses embedded per request (plus the full text)
    min_clause_chars: int = 12                        # shorter clauses are not embedded on their own

    # --- door scoring: score = (w_knn*knn + w_max*topm_mean + w_mandate*mandate) / sum(weights)
    knn_k: int = 7                                    # neighbours for the similarity-weighted vote
    ex_topm: int = 2                                  # mean of the m best example similarities per door
    w_knn: float = 0.5
    w_max: float = 0.3
    w_mandate: float = 0.2
    mandate_langs: tuple[str, ...] = ("en", "hi")     # which mandate translations become views
    near_dup: float = 0.97                            # an example this similar sets the door score directly
    use_counter: bool = True                          # counter-examples vote for their belongs_to door
    use_learned: bool = True                          # officer-added examples (learning loop)

    # --- decisions
    max_doors: int = 3
    fallback_doors: tuple[str, ...] = ("legal_aid", "govt_services_grievance")
    multi_door: bool = True
    clarify: bool = True
    conflict_guard: bool = True
    conflict_window: float = 0.06                     # escalation door may trail top-1 by this much
    secondary_window: float = 0.15                    # secondary doors must be within this of top-1
    nac_door: str = "not_a_complaint"
    default_thresholds: Thresholds = field(default_factory=lambda: DEFAULT_THRESHOLDS)

    # --- crisis / urgency
    crisis_threshold: float = 0.76                    # prototype similarity that triggers a crisis hit
    crisis_door_floor: float = 0.0                    # crisis door as top route also raises a crisis (0 = abstain thr)
    # A crisis matched only by a prototype (no keyword) must be corroborated: the router ranks
    # that crisis's door in the top `crisis_corroborate_rank`+1, or the match is very strong.
    crisis_corroborate_rank: int = 1
    crisis_strong: float = 0.84
    crisis_now_hours: float = 3.0
    crisis_past_hours: float = 168.0
    crisis_past_suppress: tuple = ("violence_now", "sexual_assault", "missing_now")
    crisis_capable_doors: dict = field(default_factory=lambda: {
        "local_police": "violence_now", "domestic_violence": "violence_now", "child_protection": "child_in_danger",
        "missing_person": "missing_now", "women_safety": "sexual_assault", "mental_health_crisis": "self_harm"})
    urgency_threshold: float = 0.72                   # nearest urgency prototype must reach this
    golden_hour_door: str = "cyber_financial_fraud"
    golden_hour_hours: float = 24.0
    crisis_category_doors: tuple[tuple[str, str], ...] = (
        ("self_harm", "mental_health_crisis"),
        ("violence_now", "local_police"),
        ("child_in_danger", "child_protection"),
        ("sexual_assault", "women_safety"),
        ("missing_now", "missing_person"),
    )

    def replace(self, **kw) -> "EngineConfig":
        return dataclasses.replace(self, **kw)

    def validate(self) -> "EngineConfig":
        if self.dims not in ALLOWED_DIMS:
            raise ValueError(f"dims must be one of {ALLOWED_DIMS}, got {self.dims}")
        if min(self.w_knn, self.w_max, self.w_mandate) < 0 or (self.w_knn + self.w_max + self.w_mandate) <= 0:
            raise ValueError("weights must be >= 0 and not all zero")
        if self.knn_k < 1 or self.ex_topm < 1:
            raise ValueError("knn_k and ex_topm must be >= 1")
        if not 1 <= self.max_doors <= 3:
            raise ValueError("max_doors must be 1..3 (contract)")
        return self

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["default_thresholds"] = self.default_thresholds.to_dict()
        return d
