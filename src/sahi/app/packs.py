"""Read-only access to the knowledge-pack files the app displays.

Tolerates missing files (other agents write them in parallel): falls back to the MOCK door list and
reports which files were missing in /api/health. All paths are built from validated ids only.
"""
from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path

import yaml

from .cards import parse_markdown, safe_href
from .mock import FALLBACK_DOORS

log = logging.getLogger("sahi.app")

UI_LANGS = ("en", "hi")
ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")

# Input-language picker: English, Hinglish and the 22 scheduled languages, each in its own script.
# code -> (autonym, English name). Codes follow sahi.text.guess_language where it has them.
INPUT_LANGS: list[tuple[str, str, str]] = [
    ("en", "English", "English"),
    ("hi-Latn", "Hinglish (Roman)", "Hinglish"),
    ("as", "অসমীয়া", "Assamese"),
    ("bn", "বাংলা", "Bengali"),
    ("brx", "बड़ो", "Bodo"),
    ("doi", "डोगरी", "Dogri"),
    ("gu", "ગુજરાતી", "Gujarati"),
    ("hi", "हिन्दी", "Hindi"),
    ("kn", "ಕನ್ನಡ", "Kannada"),
    ("ks", "کٲشُر", "Kashmiri"),
    ("kok", "कोंकणी", "Konkani"),
    ("mai", "मैथिली", "Maithili"),
    ("ml", "മലയാളം", "Malayalam"),
    ("mni", "ꯃꯤꯇꯩꯂꯣꯟ", "Manipuri (Meitei)"),
    ("mr", "मराठी", "Marathi"),
    ("ne", "नेपाली", "Nepali"),
    ("or", "ଓଡ଼ିଆ", "Odia"),
    ("pa", "ਪੰਜਾਬੀ", "Punjabi"),
    ("sa", "संस्कृतम्", "Sanskrit"),
    ("sat", "ᱥᱟᱱᱛᱟᱲᱤ", "Santali"),
    ("sd", "سنڌي", "Sindhi"),
    ("ta", "தமிழ்", "Tamil"),
    ("te", "తెలుగు", "Telugu"),
    ("ur", "اردو", "Urdu"),
]
INPUT_LANG_CODES = {c for c, _, _ in INPUT_LANGS}
LANG_NAMES = {c: (auto, en) for c, auto, en in INPUT_LANGS}
LANG_NAMES.update({"und": ("?", "Unknown"), "hi-Deva": ("हिन्दी", "Hindi")})

# Icon picker categories -> doors that typically handle them (UI hint/pre-filter only, no model).
ICON_CATEGORIES: list[tuple[str, list[str]]] = [
    ("money", ["cyber_financial_fraud", "banking_ombudsman", "economic_offences", "insurance", "consumer"]),
    ("threat", ["local_police", "women_safety", "sc_st_atrocity", "mental_health_crisis"]),
    ("online", ["cyber_harassment_extortion", "cyber_financial_fraud", "lost_stolen_phone", "telecom_spam"]),
    ("missing", ["missing_person", "child_protection", "human_trafficking_bonded_labour"]),
    ("home", ["rent_tenancy", "land_revenue", "real_estate_rera"]),
    ("work", ["labour_wages", "human_trafficking_bonded_labour"]),
    ("shop", ["consumer", "real_estate_rera", "insurance"]),
    ("govt", ["govt_services_grievance", "corruption_officials", "complaint_against_police", "legal_aid"]),
    ("civic", ["municipal_civic", "electricity", "road_accident_traffic", "drugs_narcotics"]),
    ("family", ["domestic_violence", "family_matrimonial", "senior_citizen", "child_protection"]),
]


def pick(x, lang: str) -> str:
    """Pick a localized string from {en, hi} (or return a plain string)."""
    if isinstance(x, dict):
        return str(x.get(lang) or x.get("en") or next((v for v in x.values() if v), ""))
    return "" if x is None else str(x)


def _clean_links(items) -> list[dict]:
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        it = dict(it)
        for k in ("url", "source_url"):
            if k in it:
                it[k] = safe_href(it.get(k))
        if "number" in it and it["number"] is not None:
            it["number"] = re.sub(r"[^0-9+\-]", "", str(it["number"]))[:20]
        out.append(it)
    return out


class Packs:
    def __init__(self, pack_dir: str | Path):
        self.dir = Path(pack_dir)
        self.missing: list[str] = []
        self.doors: dict[str, dict] = {}
        self.doors_source = "pack"
        self.ui: dict[str, dict] = {}
        self.ivr: dict | None = None
        self.crisis: dict = {}
        self.places: dict[str, list[str]] = {}
        self.examples: list[dict] = []
        self.reload()

    # -- loading --
    def _yaml(self, name: str):
        p = self.dir / name
        if not p.is_file():
            self.missing.append(name)
            return None
        try:
            with p.open(encoding="utf-8") as f:
                return yaml.safe_load(f)
        except Exception as e:  # malformed pack must not take the app down
            log.warning("could not parse %s: %s", name, e)
            self.missing.append(name + " (unparseable)")
            return None

    def reload(self) -> None:
        self.missing = []
        data = self._yaml("doors.yaml")
        doors = (data or {}).get("doors") if isinstance(data, dict) else None
        if not doors:
            doors = FALLBACK_DOORS
            self.doors_source = "mock"
        else:
            self.doors_source = "pack"
        self.doors = {}
        for d in doors:
            if not isinstance(d, dict) or not ID_RE.match(str(d.get("id", ""))):
                continue
            d = dict(d)
            d["helplines"] = _clean_links(d.get("helplines"))
            d["portals"] = _clean_links(d.get("portals"))
            self.doors[d["id"]] = d

        ui = self._yaml("ui_strings.yaml") or {}
        self.ui = {k: v for k, v in ui.items() if isinstance(v, dict) and k != "meta"} if isinstance(ui, dict) else {}

        ivr = self._yaml("ivr.yaml")
        self.ivr = ivr if isinstance(ivr, dict) else None

        crisis = self._yaml("crisis.yaml") or {}
        cats = crisis.get("categories", []) if isinstance(crisis, dict) else []
        self.crisis = {}
        for c in cats:
            if isinstance(c, dict) and c.get("id"):
                self.crisis[c["id"]] = {"id": c["id"], "banner": c.get("banner"), "helplines": _clean_links(c.get("helplines"))}

        self.places = {}
        p = self.dir / "gazetteers" / "states_districts.csv"
        if p.is_file():
            try:
                with p.open(encoding="utf-8") as f:
                    for row in csv.reader(f):
                        if len(row) < 2 or row[0].strip().lower() == "state":
                            continue
                        self.places.setdefault(row[0].strip(), []).append(row[1].strip())
            except Exception as e:
                log.warning("gazetteer: %s", e)
        else:
            self.missing.append("gazetteers/states_districts.csv")

        self.examples = []
        p = self.dir / "examples.jsonl"
        if p.is_file():
            with p.open(encoding="utf-8") as f:
                for line in f:
                    try:
                        ex = json.loads(line)
                    except ValueError:
                        continue
                    if ex.get("kind", "positive") == "positive" and ex.get("door") in self.doors:
                        self.examples.append(ex)
        else:
            self.missing.append("examples.jsonl")

    # -- strings --
    def t(self, key: str, lang: str) -> str:
        v = self.ui.get(key)
        if v is None:
            return key
        return pick(v, lang)

    def strings(self, lang: str) -> dict[str, str]:
        return {k: pick(v, lang) for k, v in self.ui.items()}

    # -- doors --
    def is_door(self, door_id: str) -> bool:
        return bool(door_id) and ID_RE.match(door_id) is not None and door_id in self.doors

    def door_public(self, d: dict) -> dict:
        keys = ("id", "group", "police_side", "name", "mandate", "not_for", "helplines", "portals", "base_severity",
                "sensitive", "crisis", "escalate_above_station", "icon", "ivr_path")
        return {k: d.get(k) for k in keys if k in d}

    def doors_public(self) -> list[dict]:
        return [self.door_public(d) for d in self.doors.values()]

    # -- cards --
    def card(self, door_id: str, lang: str) -> dict | None:
        """Return parsed card blocks for a validated door id; fallback chain lang -> hi -> en."""
        if not self.is_door(door_id) or lang not in UI_LANGS:
            return None
        base = (self.dir / "cards").resolve()
        for cand in [lang] + [x for x in ("hi", "en") if x != lang]:
            p = (base / cand / f"{door_id}.md").resolve()
            if base not in p.parents:  # defence in depth; ids are already validated
                return None
            if p.is_file():
                text = p.read_text(encoding="utf-8")[:60000]
                return {"door_id": door_id, "lang": cand, "requested_lang": lang, "fallback": cand != lang,
                        "blocks": parse_markdown(text)}
        return {"door_id": door_id, "lang": lang, "requested_lang": lang, "fallback": False, "blocks": [], "missing": True}

    def examples_for(self, door_id: str | None, lang: str, k: int = 3) -> list[dict]:
        out = [e for e in self.examples if e.get("lang") == lang and (door_id is None or e.get("door") == door_id)]
        return out[:k]
