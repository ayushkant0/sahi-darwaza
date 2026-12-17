"""Tunable thresholds for repeats, duplicates, campaigns, discovery and radar.

All values are plain numbers used by non-AI code (cosine thresholds over Param 2
Embedding vectors, time windows, counts). Similarity scales differ between the
real model and the `fake` test backend, so cosine thresholds have one default per
backend family. Override any field with an env var `SAHI_LINK_<FIELD>` (upper
case), or with a JSON file at `SAHI_LINK_CONFIG` (default
`data/runtime/linking_config.json`) written after calibration.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# Doors where "same modus operandi" semantic edges are allowed (fraud/harassment).
MO_DOORS = frozenset({
    "cyber_financial_fraud",
    "cyber_harassment_extortion",
    "economic_offences",
})

# Pairs of doors that count as "related" for repeat detection (same underlying grievance,
# filed under a neighbouring door). Order does not matter.
RELATED_DOOR_PAIRS = frozenset(frozenset(p) for p in [
    ("cyber_financial_fraud", "banking_ombudsman"),
    ("cyber_financial_fraud", "telecom_spam"),
    ("cyber_financial_fraud", "economic_offences"),
    ("cyber_financial_fraud", "cyber_harassment_extortion"),
    ("domestic_violence", "women_safety"),
    ("domestic_violence", "family_matrimonial"),
    ("missing_person", "child_protection"),
    ("lost_stolen_phone", "local_police"),
    ("municipal_civic", "electricity"),
    ("municipal_civic", "govt_services_grievance"),
    ("electricity", "govt_services_grievance"),
    ("senior_citizen", "family_matrimonial"),
    ("senior_citizen", "govt_services_grievance"),
    ("land_revenue", "govt_services_grievance"),
    ("labour_wages", "govt_services_grievance"),
    ("consumer", "real_estate_rera"),
    ("consumer", "banking_ombudsman"),
    ("corruption_officials", "govt_services_grievance"),
])

# A person who keeps coming back often switches to complaining about the office that
# failed them. These doors relate to every door (similarity still has to pass).
ESCALATION_DOORS = frozenset({"complaint_against_police", "corruption_officials"})

STATUSES = ("new", "assigned", "resolved", "escalated")


@dataclass
class LinkConfig:
    # --- repeats (F7) ---
    tau_repeat: float = 0.70          # cosine between two complaints of the same person
    escalate_count: int = 3           # chain size that triggers "escalate"
    escalate_days: float = 14.0       # days open that triggers "escalate"
    # --- duplicates / incidents (F9) ---
    tau_dup: float = 0.80
    dup_window_hours: float = 48.0
    dup_city_margin: float = 0.13     # same city only (no locality/pincode) needs this much extra similarity
    # --- campaigns (F8) ---
    tau_mo: float = 0.75              # semantic modus-operandi edge
    mo_mutual_k: int = 8              # MO edge needs mutual top-k neighbourhood
    campaign_min_size: int = 3        # smallest group reported as a campaign
    hub_df_cap_frac: float = 0.10     # a key in more than this share of complaints ...
    hub_df_cap_min: int = 30          # ... and more than this many is a hub
    hub_check_min_df: int = 8         # keys this common get the door-spread test
    hub_max_top_door_share: float = 0.5   # hub if the most common door holds less than this share
    hub_min_distinct_doors: int = 4       # ... and the key spans at least this many doors
    amount_max_df: int = 40           # an exact amount shared by more complaints is not evidence
    brand_max_df: int = 60            # a brand token in more complaints than this is generic
    # --- discovery (F12) ---
    tau_cluster: float = 0.72         # average-linkage cosine to join a cluster
    cluster_min_size: int = 3
    discover_max_items: int = 3000
    low_conf_score: float = 0.0       # extra rule: doors[0].score below this counts as low confidence
    # --- radar ---
    rising_min_count: int = 6
    rising_ratio: float = 1.5
    rising_baseline_weeks: int = 4
    # --- misc ---
    max_text_chars: int = 20000
    backend_family: str = "real"      # "real" (local/api) or "fake"

    def to_dict(self) -> dict:
        return asdict(self)


# Defaults for the fake char-n-gram backend (tests only): its cosines run lower and are
# script-bound, so thresholds are set on its own scale.
# Real-model defaults above were calibrated on the synthetic seed with local Param 2 vectors
# (unrelated complaints sit at cosine ~0.45-0.75, same-issue pairs at ~0.77-0.98).
_FAKE_OVERRIDES = dict(
    tau_repeat=0.40,
    tau_dup=0.40,
    tau_mo=0.45,
    tau_cluster=0.30,
)


def _coerce(value: str, typ):
    if typ is bool:
        return value.lower() in ("1", "true", "yes", "on")
    return typ(value)


def load_config(backend: str | None = None, path: str | os.PathLike | None = None, **overrides) -> LinkConfig:
    """Build the active config: defaults, backend family, JSON file, env vars, explicit overrides."""
    backend = backend or os.environ.get("SAHI_EMBED_BACKEND", "local")
    cfg = LinkConfig()
    family = "fake" if backend == "fake" else "real"
    cfg.backend_family = family
    if family == "fake":
        for k, v in _FAKE_OVERRIDES.items():
            setattr(cfg, k, v)
    types = {f.name: type(getattr(cfg, f.name)) for f in fields(cfg)}
    root = Path(os.environ.get("SAHI_ROOT", "."))
    p = Path(path or os.environ.get("SAHI_LINK_CONFIG", root / "data/runtime/linking_config.json"))
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            section = data.get(family, data) if isinstance(data, dict) else {}
            for k, v in section.items():
                if k in types and k != "backend_family":
                    setattr(cfg, k, types[k](v))
        except (OSError, ValueError, TypeError):
            pass  # a broken calibration file must not take the desk down
    for name, typ in types.items():
        env = os.environ.get(f"SAHI_LINK_{name.upper()}")
        if env is not None and name != "backend_family":
            try:
                setattr(cfg, name, _coerce(env, typ))
            except ValueError:
                pass
    for k, v in overrides.items():
        if k not in types:
            raise TypeError(f"unknown linking config field: {k}")
        setattr(cfg, k, v)
    return cfg


@dataclass
class DoorInfo:
    """What linking needs to know about a door (from doors.yaml when present)."""
    id: str
    group: str = ""
    police_side: bool = False
    sensitive: bool = False
    name: dict = field(default_factory=dict)


# Fallback copy of CONTRACTS section 9 (used when the pack is missing).
_CANON = [
    ("local_police", "police", True), ("cyber_financial_fraud", "cyber", True),
    ("cyber_harassment_extortion", "cyber", True), ("women_safety", "police", True),
    ("domestic_violence", "police", True), ("child_protection", "police", True),
    ("missing_person", "police", True), ("road_accident_traffic", "police", True),
    ("lost_stolen_phone", "police", True), ("economic_offences", "police", True),
    ("human_trafficking_bonded_labour", "police", True), ("drugs_narcotics", "police", True),
    ("sc_st_atrocity", "police", True), ("complaint_against_police", "legal", False),
    ("corruption_officials", "legal", False), ("consumer", "civil", False),
    ("banking_ombudsman", "civil", False), ("insurance", "civil", False),
    ("telecom_spam", "civil", False), ("labour_wages", "civil", False),
    ("municipal_civic", "civic", False), ("electricity", "civic", False),
    ("land_revenue", "civil", False), ("rent_tenancy", "civil", False),
    ("family_matrimonial", "civil", False), ("senior_citizen", "welfare", False),
    ("real_estate_rera", "civil", False), ("govt_services_grievance", "civic", False),
    ("mental_health_crisis", "crisis", False), ("legal_aid", "legal", False),
    ("not_a_complaint", "meta", False),
]
_SENSITIVE = {"women_safety", "domestic_violence", "child_protection", "human_trafficking_bonded_labour"}

_DOORS_CACHE: dict[str, dict[str, DoorInfo]] = {}


def load_doors(pack_dir: str | os.PathLike | None = None) -> dict[str, DoorInfo]:
    root = Path(os.environ.get("SAHI_ROOT", "."))
    pdir = Path(pack_dir) if pack_dir else root / "data/packs/core"
    key = str(pdir.resolve())
    if key in _DOORS_CACHE:
        return _DOORS_CACHE[key]
    doors = {d: DoorInfo(d, g, ps, d in _SENSITIVE) for d, g, ps in _CANON}
    y = pdir / "doors.yaml"
    if y.is_file():
        try:
            import yaml
            data = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
            for d in data.get("doors", []) or []:
                did = d.get("id")
                if not did:
                    continue
                doors[did] = DoorInfo(
                    did, str(d.get("group", "")), bool(d.get("police_side", False)),
                    bool(d.get("sensitive", False)), d.get("name") or {},
                )
        except Exception:  # noqa: BLE001 - malformed pack falls back to the canonical table
            pass
    _DOORS_CACHE[key] = doors
    return doors


def doors_related(a: str | None, b: str | None, doors: dict[str, DoorInfo] | None = None) -> bool:
    """Same door, an explicit related pair, or an escalation door paired with any police/civic door."""
    if not a or not b:
        return False
    if a == b:
        return True
    if frozenset((a, b)) in RELATED_DOOR_PAIRS:
        return True
    if a in ESCALATION_DOORS or b in ESCALATION_DOORS:
        other = b if a in ESCALATION_DOORS else a
        if other in ESCALATION_DOORS:
            return True
        info = (doors or load_doors()).get(other)
        return bool(info and (info.police_side or info.group in ("civic", "civil", "welfare")))
    return False
