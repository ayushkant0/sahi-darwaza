"""Typed objects for a knowledge pack (docs/CONTRACTS.md section 4).

Everything here is plain data. Loading and validation live in ``sahi.kb.loader``.
Localised strings are dicts ``{lang: text}``; use :func:`pick` to read one with a fallback chain.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

# Fallback chain for localised strings: requested language, then Hindi, then English.
FALLBACK_LANGS: tuple[str, ...] = ("hi", "en")

EXAMPLE_KINDS = ("positive", "counter", "learned")


def pick(d: dict[str, str] | None, lang: str | None, fallbacks: Iterable[str] = FALLBACK_LANGS,
         default: str = "") -> str:
    """Return ``d[lang]``, else the first fallback that exists, else any value, else ``default``.

    For ``hi-Latn`` we try ``hi-Latn`` first and then the normal chain (Hindi, then English).
    """
    if not d:
        return default
    order = [lang] if lang else []
    order += [f for f in fallbacks if f != lang]
    for key in order:
        val = d.get(key) if key else None
        if isinstance(val, str) and val.strip():
            return val
    for val in d.values():
        if isinstance(val, str) and val.strip():
            return val
    return default


@dataclass(frozen=True)
class Contact:
    """A helpline or a portal. ``number`` is set for helplines, ``url`` for portals (either may be both)."""
    name: dict[str, str]
    number: str | None = None
    url: str | None = None
    source_url: str | None = None
    verified: bool = False

    def to_dict(self, lang: str | None = None) -> dict:
        """JSON-ready dict. With ``lang`` the name is localised to one string, else the full dict."""
        return {
            "name": pick(self.name, lang) if lang else dict(self.name),
            "number": self.number,
            "url": self.url,
            "source_url": self.source_url,
            "verified": self.verified,
        }


@dataclass(frozen=True)
class Door:
    id: str
    group: str
    police_side: bool
    name: dict[str, str]
    mandate: dict[str, str]
    not_for: dict[str, str] = field(default_factory=dict)
    helplines: tuple[Contact, ...] = ()
    portals: tuple[Contact, ...] = ()
    base_severity: int = 0
    sensitive: bool = False
    crisis: bool = False
    escalate_above_station: bool = False
    icon: str | None = None
    ivr_path: tuple[int, ...] | None = None
    source: str | None = None

    def label(self, lang: str | None) -> str:
        return pick(self.name, lang, default=self.id)

    def mandate_text(self, lang: str | None) -> str:
        return pick(self.mandate, lang)

    def to_dict(self, lang: str | None = None) -> dict:
        """Public description (for /api/doors). With ``lang`` strings are localised."""
        loc = (lambda d: pick(d, lang)) if lang else (lambda d: dict(d))
        return {
            "id": self.id, "group": self.group, "police_side": self.police_side,
            "name": loc(self.name), "mandate": loc(self.mandate), "not_for": loc(self.not_for),
            "helplines": [c.to_dict(lang) for c in self.helplines],
            "portals": [c.to_dict(lang) for c in self.portals],
            "base_severity": self.base_severity, "sensitive": self.sensitive, "crisis": self.crisis,
            "escalate_above_station": self.escalate_above_station, "icon": self.icon,
            "ivr_path": list(self.ivr_path) if self.ivr_path else None, "source": self.source,
        }


@dataclass(frozen=True)
class Example:
    """One example complaint.

    ``door`` is the door this example VOTES for. For a counter-example that is its ``belongs_to``
    door; ``listed_under`` keeps the door it was written for (the look-alike).
    """
    id: str
    door: str
    kind: str              # positive | counter | learned
    lang: str
    text: str
    source: str | None = None
    listed_under: str | None = None


@dataclass(frozen=True)
class ClarifyOption:
    label: dict[str, str]
    door: str | None


@dataclass(frozen=True)
class ClarifyPair:
    doors: tuple[str, str]
    question: dict[str, str]
    options: tuple[ClarifyOption, ...]

    @property
    def key(self) -> frozenset[str]:
        return frozenset(self.doors)

    def to_dict(self, lang: str | None) -> dict:
        return {
            "pair": list(self.doors),
            "question": pick(self.question, lang),
            "options": [{"label": pick(o.label, lang), "door": o.door} for o in self.options],
        }


@dataclass(frozen=True)
class CrisisCategory:
    id: str
    banner: dict[str, str]
    helplines: tuple[Contact, ...]
    prototypes: dict[str, tuple[str, ...]]      # lang -> texts
    keywords: dict[str, tuple[str, ...]]        # lang -> words / phrases
    door: str | None = None                     # door to show with the banner (optional in the YAML)

    def all_prototypes(self) -> list[tuple[str, str]]:
        return [(lang, t) for lang, ts in self.prototypes.items() for t in ts]

    def all_keywords(self) -> list[tuple[str, str]]:
        return [(lang, k) for lang, ks in self.keywords.items() for k in ks]


@dataclass(frozen=True)
class UrgencySpec:
    levels: dict[int, dict[str, tuple[str, ...]]] = field(default_factory=dict)   # level -> lang -> prototypes
    signals: dict[str, dict[str, tuple[str, ...]]] = field(default_factory=dict)  # signal -> lang -> words

    def all_prototypes(self) -> list[tuple[int, str, str]]:
        return [(lvl, lang, t) for lvl, by_lang in self.levels.items() for lang, ts in by_lang.items() for t in ts]


@dataclass(frozen=True)
class Thresholds:
    """Per-language decision thresholds on the combined door score.

    accept  : top-1 score needed for a confident route
    margin  : top-1 minus top-2 needed for a confident route (smaller margin -> clarify / medium)
    abstain : below this top-1 score we abstain and show fallback doors
    crisis  : optional per-language crisis prototype threshold (overrides EngineConfig.crisis_threshold)
    """
    accept: float
    margin: float
    abstain: float
    crisis: float | None = None

    def to_dict(self) -> dict:
        d = {"accept": self.accept, "margin": self.margin, "abstain": self.abstain}
        if self.crisis is not None:
            d["crisis"] = self.crisis
        return d


@dataclass(frozen=True)
class Issue:
    severity: str          # "error" | "warning"
    file: str
    where: str
    message: str

    def __str__(self) -> str:
        loc = f"{self.file}:{self.where}" if self.where else self.file
        return f"[{self.severity}] {loc}: {self.message}"


@dataclass
class Pack:
    root: Path
    version: int | None
    doors: dict[str, Door]                                   # insertion order = doors.yaml order
    examples: list[Example]                                  # positives + counters from examples.jsonl
    learned: list[Example]                                   # officer-added examples (runtime, may be empty)
    clarify: dict[frozenset, ClarifyPair]
    crisis: list[CrisisCategory]
    urgency: UrgencySpec
    thresholds: dict[str, Thresholds]                        # lang -> thresholds ("default" allowed)
    thresholds_meta: dict = field(default_factory=dict)
    cards: dict[tuple[str, str], Path] = field(default_factory=dict)   # (lang, door_id) -> path
    issues: list[Issue] = field(default_factory=list)
    learned_path: Path | None = None

    @property
    def warnings(self) -> list[str]:
        return [str(i) for i in self.issues if i.severity == "warning"]

    @property
    def door_ids(self) -> list[str]:
        return list(self.doors)

    def door(self, door_id: str) -> Door:
        try:
            return self.doors[door_id]
        except KeyError:
            raise KeyError(f"unknown door id {door_id!r}") from None

    def all_examples(self) -> list[Example]:
        return list(self.examples) + list(self.learned)

    def card_langs(self, door_id: str) -> list[str]:
        return sorted(lang for (lang, d) in self.cards if d == door_id)

    def card(self, door_id: str, lang: str | None, fallbacks: Iterable[str] = FALLBACK_LANGS) -> tuple[str, str] | None:
        """-> (lang_served, markdown) using the fallback chain, or None if the door has no card at all."""
        order = ([lang] if lang else []) + [f for f in fallbacks if f != lang]
        for lg in order:
            p = self.cards.get((lg, door_id))
            if p is not None and p.is_file():
                return lg, p.read_text(encoding="utf-8")
        return None

    def summary(self) -> dict:
        langs: dict[str, int] = {}
        for ex in self.all_examples():
            langs[ex.lang] = langs.get(ex.lang, 0) + 1
        return {
            "root": str(self.root), "version": self.version, "doors": len(self.doors),
            "examples": len(self.examples), "learned": len(self.learned),
            "example_langs": dict(sorted(langs.items())), "clarify_pairs": len(self.clarify),
            "crisis_categories": [c.id for c in self.crisis],
            "urgency_prototypes": len(self.urgency.all_prototypes()),
            "urgency_signals": sorted(self.urgency.signals),
            "threshold_langs": sorted(self.thresholds), "cards": len(self.cards),
            "warnings": sum(1 for i in self.issues if i.severity == "warning"),
        }
