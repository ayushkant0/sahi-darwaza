"""Request/response models for the engine (docs/CONTRACTS.md section 5).

Fields listed in the contract keep their names and types. A few ADDITIVE fields (all with
defaults) are marked "extra" below; consumers that ignore them are unaffected.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Confidence = Literal["high", "medium", "low"]
ReasonKind = Literal["example", "mandate", "rule", "clause", "clarify"]
# extra: why a door is in the list
DoorRole = Literal["primary", "also", "clause", "crisis", "conflict", "clarified", "fallback", "maybe"]

MAX_TEXT_CHARS = 5000


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=False)

    text: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    lang_hint: Optional[str] = Field(None, max_length=16)
    ui_lang: Literal["en", "hi"] = "en"
    channel: Literal["citizen", "assisted", "desk"] = "citizen"
    complainant_ref: Optional[str] = Field(None, max_length=200)
    location: Optional[str] = Field(None, max_length=200)
    ts: Optional[datetime] = None
    clarify_answer: Optional[dict[str, Any]] = None   # {"pair": [a, b], "door": a | None}

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("text is blank")
        return v

    @field_validator("lang_hint")
    @classmethod
    def _hint(cls, v: Optional[str]) -> Optional[str]:
        v = (v or "").strip()
        return v or None


class Reason(BaseModel):
    kind: ReasonKind
    text: str
    lang: Optional[str] = None
    score: Optional[float] = None
    code: Optional[str] = None           # extra: machine-readable tag, e.g. "conflict_guard", "fallback"
    door_id: Optional[str] = None        # extra: for example reasons, the door the example belongs to


class DoorHit(BaseModel):
    door_id: str
    name: str
    score: float
    confidence: Confidence
    reasons: list[Reason] = Field(default_factory=list)
    helplines: list[dict[str, Any]] = Field(default_factory=list)
    portals: list[dict[str, Any]] = Field(default_factory=list)
    sensitive: bool = False
    role: DoorRole = "primary"           # extra
    group: Optional[str] = None          # extra
    icon: Optional[str] = None           # extra
    police_side: bool = False            # extra
    escalate_above_station: bool = False  # extra


class CrisisHit(BaseModel):
    category: str
    banner: str
    helplines: list[dict[str, Any]] = Field(default_factory=list)
    trigger: Literal["keyword", "prototype", "both", "door"]
    score: Optional[float] = None        # best prototype similarity (None for keyword-only)
    matched: Optional[str] = None        # the keyword or nearest prototype text
    door_id: Optional[str] = None


class Urgency(BaseModel):
    level: int = Field(0, ge=0, le=3)
    reasons: list[str] = Field(default_factory=list)


class MultiDoor(BaseModel):
    clause: str
    doors: list[str]
    score: Optional[float] = None        # extra


class ClarifyOptionOut(BaseModel):
    label: str
    door: Optional[str] = None


class Clarify(BaseModel):
    pair: list[str]
    question: str
    options: list[ClarifyOptionOut]


class DoorScore(BaseModel):
    door_id: str
    score: float


class AnalyzeResult(BaseModel):
    id: str
    lang: dict[str, Any]
    text_masked: str
    crisis: list[CrisisHit] = Field(default_factory=list)
    urgency: Urgency = Field(default_factory=Urgency)
    golden_hour: bool = False
    doors: list[DoorHit] = Field(default_factory=list, max_length=3)
    multi_door: list[MultiDoor] = Field(default_factory=list)
    clarify: Optional[Clarify] = None
    abstain: bool = False
    abstain_reason: Optional[str] = None
    entities: dict[str, Any] = Field(default_factory=dict)
    sensitive: bool = False
    escalate_above_station: bool = False
    model_calls: int = 0
    timings_ms: dict[str, float] = Field(default_factory=dict)
    # ---- extra (additive) ----
    ranking: list[DoorScore] = Field(default_factory=list)   # every door, by raw full-text score (eval/debug)
    margin: Optional[float] = None                            # top-1 minus top-2 raw score
    thresholds: dict[str, Any] = Field(default_factory=dict)  # thresholds used (lang key + values)
    quality_flags: list[str] = Field(default_factory=list)
    clauses: list[str] = Field(default_factory=list)          # clauses that were embedded
    ui_lang: str = "en"
