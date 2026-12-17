"""Load and validate a knowledge pack directory (docs/CONTRACTS.md section 4).

    from sahi.kb import load_pack, validate_pack
    pack = load_pack("data/packs/core")                 # raises PackError listing EVERY problem
    pack = load_pack("data/packs/core", strict=False)   # skips bad records, keeps them as warnings
    issues = validate_pack("data/packs/core")           # never raises; list of Issue

Only ``doors.yaml`` is required. Missing optional files (examples, clarify, crisis, urgency,
thresholds, cards) produce warnings and empty defaults, so the engine still runs on a partial pack.
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any

import yaml

from .models import (ClarifyOption, ClarifyPair, Contact, CrisisCategory, Door, Example, Issue, Pack, Thresholds,
                     UrgencySpec)

DOOR_GROUPS = {"police", "cyber", "civil", "civic", "welfare", "legal", "crisis", "meta"}
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
LANG_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{4})?$")
MIN_POSITIVES_WARN = 4
MAX_TEXT_CHARS = 5000


class PackError(ValueError):
    """Raised by load_pack(strict=True) with every error found (not just the first)."""

    def __init__(self, issues: list[Issue], root: Path | str | None = None):
        self.issues = issues
        errs = [i for i in issues if i.severity == "error"]
        head = f"knowledge pack {root} has {len(errs)} error(s)" if root else f"{len(errs)} pack error(s)"
        lines = [head] + [f"  - {i}" for i in errs[:60]]
        if len(errs) > 60:
            lines.append(f"  ... and {len(errs) - 60} more")
        super().__init__("\n".join(lines))


def default_learned_path() -> Path:
    root = Path(os.environ.get("SAHI_ROOT") or Path(__file__).resolve().parents[3])
    return root / "data" / "runtime" / "learned_examples.jsonl"


# ------------------------------------------------------------------------------------------- helpers

class _Ctx:
    def __init__(self) -> None:
        self.issues: list[Issue] = []

    def err(self, file: str, where: str, msg: str) -> None:
        self.issues.append(Issue("error", file, where, msg))

    def warn(self, file: str, where: str, msg: str) -> None:
        self.issues.append(Issue("warning", file, where, msg))


def _read_yaml(path: Path, ctx: _Ctx, *, required: bool) -> Any:
    if not path.is_file():
        (ctx.err if required else ctx.warn)(path.name, "", "file not found" + ("" if required else " (using defaults)"))
        return None
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f"line {mark.line + 1}" if mark is not None else ""
        ctx.err(path.name, where, f"invalid YAML: {getattr(e, 'problem', None) or e}")
        return None


def _str(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return v.strip() if isinstance(v, str) else None


def _langmap(v: Any, file: str, where: str, field_name: str, ctx: _Ctx, *, required_en: bool = False) -> dict[str, str]:
    """{lang: text}. A bare string is accepted as English."""
    if v is None:
        if required_en:
            ctx.err(file, where, f"{field_name} is missing")
        return {}
    if isinstance(v, str):
        return {"en": v.strip()} if v.strip() else {}
    if not isinstance(v, dict):
        ctx.err(file, where, f"{field_name} must be a mapping like {{en: ..., hi: ...}}, got {type(v).__name__}")
        return {}
    out = {}
    for k, val in v.items():
        s = _str(val)
        if s:
            out[str(k)] = s
    if required_en and not out:
        ctx.err(file, where, f"{field_name} has no text in any language")
    elif required_en and "en" not in out:
        ctx.warn(file, where, f"{field_name} has no English text")
    return out


def _langlist(v: Any, file: str, where: str, field_name: str, ctx: _Ctx) -> dict[str, tuple[str, ...]]:
    """{lang: [text, ...]}. A bare list is accepted as English."""
    if v is None:
        return {}
    if isinstance(v, list):
        v = {"en": v}
    if not isinstance(v, dict):
        ctx.err(file, where, f"{field_name} must map language -> list of strings")
        return {}
    out: dict[str, tuple[str, ...]] = {}
    for lang, items in v.items():
        if isinstance(items, str):
            items = [items]
        if not isinstance(items, list):
            ctx.err(file, where, f"{field_name}.{lang} must be a list of strings")
            continue
        vals = tuple(dict.fromkeys(s for s in (_str(x) for x in items) if s))
        if vals:
            out[str(lang)] = vals
    return out


def _bool(v: Any, file: str, where: str, name: str, ctx: _Ctx, default: bool = False) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    ctx.err(file, where, f"{name} must be true/false, got {v!r}")
    return default


def _contacts(v: Any, file: str, where: str, name: str, ctx: _Ctx) -> tuple[Contact, ...]:
    if v is None:
        return ()
    if not isinstance(v, list):
        ctx.err(file, where, f"{name} must be a list")
        return ()
    out = []
    for i, c in enumerate(v):
        w = f"{where}.{name}[{i}]"
        if not isinstance(c, dict):
            ctx.err(file, w, "must be a mapping with name/number/url")
            continue
        nm = _langmap(c.get("name"), file, w, "name", ctx)
        number, url = _str(c.get("number")), _str(c.get("url"))
        if not nm:
            ctx.warn(file, w, "contact has no name")
        if not number and not url:
            ctx.warn(file, w, "contact has neither number nor url")
        verified = c.get("verified", False)
        if not isinstance(verified, bool):
            verified = str(verified).lower() in ("true", "yes", "1")
        out.append(Contact(name=nm, number=number, url=url, source_url=_str(c.get("source_url")), verified=verified))
    return tuple(out)


# ------------------------------------------------------------------------------------------- sections

def _load_doors(root: Path, ctx: _Ctx) -> tuple[int | None, dict[str, Door]]:
    data = _read_yaml(root / "doors.yaml", ctx, required=True)
    f = "doors.yaml"
    if data is None:
        return None, {}
    if isinstance(data, list):
        data = {"doors": data}
    if not isinstance(data, dict) or not isinstance(data.get("doors"), list):
        ctx.err(f, "", "top level must be {version: 1, doors: [...]}")
        return None, {}
    version = data.get("version")
    doors: dict[str, Door] = {}
    for i, d in enumerate(data["doors"]):
        w = f"doors[{i}]"
        if not isinstance(d, dict):
            ctx.err(f, w, "each door must be a mapping")
            continue
        did = _str(d.get("id"))
        if not did or not ID_RE.match(did):
            ctx.err(f, w, f"id must be snake_case, got {d.get('id')!r}")
            continue
        w = f"doors[{i}] ({did})"
        if did in doors:
            ctx.err(f, w, "duplicate door id")
            continue
        group = _str(d.get("group")) or "meta"
        if group not in DOOR_GROUPS:
            ctx.warn(f, w, f"unknown group {group!r} (expected one of {sorted(DOOR_GROUPS)})")
        sev = d.get("base_severity", 0)
        if isinstance(sev, bool) or not isinstance(sev, int) or not 0 <= sev <= 3:
            ctx.err(f, w, f"base_severity must be an integer 0..3, got {sev!r}")
            sev = 0
        ivr = d.get("ivr_path")
        if ivr is not None and not (isinstance(ivr, list) and all(isinstance(x, int) for x in ivr)):
            ctx.warn(f, w, "ivr_path must be a list of integers; ignored")
            ivr = None
        door = Door(
            id=did,
            group=group,
            police_side=_bool(d.get("police_side"), f, w, "police_side", ctx),
            name=_langmap(d.get("name"), f, w, "name", ctx, required_en=True),
            mandate=_langmap(d.get("mandate"), f, w, "mandate", ctx, required_en=True),
            not_for=_langmap(d.get("not_for"), f, w, "not_for", ctx),
            helplines=_contacts(d.get("helplines"), f, w, "helplines", ctx),
            portals=_contacts(d.get("portals"), f, w, "portals", ctx),
            base_severity=sev,
            sensitive=_bool(d.get("sensitive"), f, w, "sensitive", ctx),
            crisis=_bool(d.get("crisis"), f, w, "crisis", ctx),
            escalate_above_station=_bool(d.get("escalate_above_station"), f, w, "escalate_above_station", ctx),
            icon=_str(d.get("icon")),
            ivr_path=tuple(ivr) if ivr else None,
            source=_str(d.get("source")),
        )
        if not door.mandate:
            continue  # error already recorded; a door without a mandate cannot be routed to
        doors[did] = door
    if not doors:
        ctx.err(f, "", "no valid doors")
    return version, doors


def _load_examples(path: Path, doors: dict[str, Door], ctx: _Ctx, *, learned: bool = False) -> list[Example]:
    f = path.name
    if not path.is_file():
        if not learned:
            ctx.warn(f, "", "file not found: routing will use door mandates only")
        return []
    out: dict[str, Example] = {}
    removed: set[str] = set()
    add = ctx.warn if learned else ctx.err          # runtime data must never stop the app from starting
    with path.open(encoding="utf-8") as fh:
        for ln, line in enumerate(fh, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("#"):
                continue
            w = f"line {ln}"
            try:
                r = json.loads(s)
            except json.JSONDecodeError as e:
                add(f, w, f"invalid JSON: {e.msg}")
                continue
            if not isinstance(r, dict):
                add(f, w, "each line must be a JSON object")
                continue
            if learned and r.get("op") == "remove":
                rid = _str(r.get("id"))
                if rid:
                    removed.add(rid)
                    out.pop(rid, None)
                continue
            eid, door, text = _str(r.get("id")), _str(r.get("door")), _str(r.get("text"))
            kind = _str(r.get("kind")) or ("learned" if learned else "positive")
            lang = _str(r.get("lang")) or "und"
            if not eid:
                add(f, w, "missing id")
                continue
            w = f"line {ln} ({eid})"
            if eid in out:
                add(f, w, "duplicate example id")
                continue
            if not text:
                add(f, w, "empty text")
                continue
            if len(text) > MAX_TEXT_CHARS:
                add(f, w, f"text longer than {MAX_TEXT_CHARS} characters")
                continue
            if door not in doors:
                add(f, w, f"unknown door {door!r}")
                continue
            if not LANG_RE.match(lang):
                ctx.warn(f, w, f"unusual lang code {lang!r}")
            listed_under = None
            if learned:
                kind = "learned"
            elif kind == "counter":
                bt = _str(r.get("belongs_to"))
                if not bt:
                    add(f, w, "counter-example needs belongs_to")
                    continue
                if bt not in doors:
                    add(f, w, f"belongs_to {bt!r} is not a door")
                    continue
                if bt == door:
                    add(f, w, "belongs_to must differ from door for a counter-example")
                    continue
                listed_under, door = door, bt
            elif kind != "positive":
                add(f, w, f"kind must be positive or counter, got {kind!r}")
                continue
            if eid in removed:
                continue
            out[eid] = Example(id=eid, door=door, kind=kind, lang=lang, text=text,
                               source=_str(r.get("source")), listed_under=listed_under)
    exs = list(out.values())
    if not learned:
        counts: dict[str, int] = {}
        for e in exs:
            if e.kind == "positive":
                counts[e.door] = counts.get(e.door, 0) + 1
        for did in doors:
            if counts.get(did, 0) < MIN_POSITIVES_WARN:
                ctx.warn(f, "", f"door {did} has only {counts.get(did, 0)} positive examples")
    return exs


def _load_clarify(root: Path, doors: dict[str, Door], ctx: _Ctx) -> dict[frozenset, ClarifyPair]:
    data = _read_yaml(root / "clarify.yaml", ctx, required=False)
    f = "clarify.yaml"
    out: dict[frozenset, ClarifyPair] = {}
    if data is None:
        return out
    pairs = data.get("pairs") if isinstance(data, dict) else data
    if not isinstance(pairs, list):
        ctx.err(f, "", "expected {pairs: [...]}")
        return out
    for i, p in enumerate(pairs):
        w = f"pairs[{i}]"
        if not isinstance(p, dict):
            ctx.err(f, w, "each pair must be a mapping")
            continue
        ds = p.get("doors")
        if not (isinstance(ds, list) and len(ds) == 2 and all(isinstance(x, str) for x in ds) and ds[0] != ds[1]):
            ctx.err(f, w, f"doors must be a list of two different door ids, got {ds!r}")
            continue
        bad = [x for x in ds if x not in doors]
        if bad:
            ctx.err(f, w, f"unknown door(s) {bad}")
            continue
        w = f"pairs[{i}] ({ds[0]}/{ds[1]})"
        q = _langmap(p.get("question"), f, w, "question", ctx, required_en=True)
        if not q:
            continue
        opts = []
        ok = True
        for j, o in enumerate(p.get("options") or []):
            if not isinstance(o, dict):
                ctx.err(f, f"{w}.options[{j}]", "option must be a mapping")
                ok = False
                continue
            od = o.get("door")
            if od is not None and od not in ds:
                ctx.err(f, f"{w}.options[{j}]", f"option door {od!r} must be one of the pair or null")
                ok = False
                continue
            opts.append(ClarifyOption(label=_langmap(o.get("label"), f, f"{w}.options[{j}]", "label", ctx,
                                                     required_en=True), door=od))
        if not ok:
            continue
        if not any(o.door == ds[0] for o in opts) or not any(o.door == ds[1] for o in opts):
            ctx.err(f, w, "options must include one option for each door of the pair")
            continue
        if not any(o.door is None for o in opts):
            opts.append(ClarifyOption(label={"en": "Not sure", "hi": "पता नहीं"}, door=None))
        key = frozenset(ds)
        if key in out:
            ctx.warn(f, w, "duplicate pair; the first one is used")
            continue
        out[key] = ClarifyPair(doors=(ds[0], ds[1]), question=q, options=tuple(opts))
    return out


def _load_crisis(root: Path, doors: dict[str, Door], ctx: _Ctx) -> list[CrisisCategory]:
    data = _read_yaml(root / "crisis.yaml", ctx, required=False)
    f = "crisis.yaml"
    if data is None:
        return []
    cats = data.get("categories") if isinstance(data, dict) else data
    if not isinstance(cats, list):
        ctx.err(f, "", "expected {categories: [...]}")
        return []
    out: list[CrisisCategory] = []
    seen: set[str] = set()
    for i, c in enumerate(cats):
        w = f"categories[{i}]"
        if not isinstance(c, dict):
            ctx.err(f, w, "each category must be a mapping")
            continue
        cid = _str(c.get("id"))
        if not cid or not ID_RE.match(cid):
            ctx.err(f, w, f"id must be snake_case, got {c.get('id')!r}")
            continue
        w = f"categories[{i}] ({cid})"
        if cid in seen:
            ctx.err(f, w, "duplicate category id")
            continue
        seen.add(cid)
        door = _str(c.get("door"))
        if door is not None and door not in doors:
            ctx.err(f, w, f"door {door!r} is not a door")
            door = None
        protos = _langlist(c.get("prototypes"), f, w, "prototypes", ctx)
        kws = _langlist(c.get("keywords"), f, w, "keywords", ctx)
        if not protos and not kws:
            ctx.err(f, w, "a crisis category needs prototypes or keywords")
            continue
        out.append(CrisisCategory(id=cid, banner=_langmap(c.get("banner"), f, w, "banner", ctx, required_en=True),
                                  helplines=_contacts(c.get("helplines"), f, w, "helplines", ctx),
                                  prototypes=protos, keywords=kws, door=door))
    return out


def _load_urgency(root: Path, ctx: _Ctx) -> UrgencySpec:
    data = _read_yaml(root / "urgency.yaml", ctx, required=False)
    f = "urgency.yaml"
    if data is None:
        return UrgencySpec()
    if not isinstance(data, dict):
        ctx.err(f, "", "expected {levels: {...}, signals: {...}}")
        return UrgencySpec()
    levels: dict[int, dict[str, tuple[str, ...]]] = {}
    for k, v in (data.get("levels") or {}).items():
        try:
            lvl = int(k)
        except (TypeError, ValueError):
            ctx.err(f, f"levels.{k}", "level keys must be integers 1..3")
            continue
        if not 0 <= lvl <= 3:
            ctx.err(f, f"levels.{k}", "level must be 0..3")
            continue
        protos = v.get("prototypes") if isinstance(v, dict) and "prototypes" in v else v
        pl = _langlist(protos, f, f"levels.{k}", "prototypes", ctx)
        if pl:
            levels[lvl] = pl
    signals: dict[str, dict[str, tuple[str, ...]]] = {}
    for name, v in (data.get("signals") or {}).items():
        if isinstance(v, dict):
            for inner in ("keywords", "words", "terms"):
                if inner in v and isinstance(v[inner], (dict, list)):
                    v = v[inner]
                    break
        sl = _langlist(v, f, f"signals.{name}", "words", ctx)
        if sl:
            signals[str(name)] = sl
    return UrgencySpec(levels=levels, signals=signals)


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def _load_thresholds(root: Path, ctx: _Ctx) -> tuple[dict[str, Thresholds], dict]:
    path = root / "thresholds.json"
    f = "thresholds.json"
    if not path.is_file():
        ctx.warn(f, "", "file not found: engine defaults will be used")
        return {}, {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        ctx.err(f, f"line {e.lineno}", f"invalid JSON: {e.msg}")
        return {}, {}
    if not isinstance(data, dict):
        ctx.err(f, "", "top level must be an object {lang: {accept, margin, abstain}}")
        return {}, {}
    meta = {k: v for k, v in data.items() if k.startswith("_") or k in ("meta", "version")}
    body = data.get("thresholds") if isinstance(data.get("thresholds"), dict) else data
    out: dict[str, Thresholds] = {}
    for lang, v in body.items():
        if lang.startswith("_") or lang in ("meta", "version", "thresholds") or not isinstance(v, dict):
            continue
        acc, mar, abst = _num(v.get("accept")), _num(v.get("margin")), _num(v.get("abstain"))
        if acc is None or mar is None or abst is None:
            ctx.err(f, lang, "needs numeric accept, margin and abstain")
            continue
        if abst > acc:
            ctx.warn(f, lang, f"abstain ({abst}) is above accept ({acc}); accept is raised to abstain")
            acc = abst
        if mar < 0:
            ctx.err(f, lang, "margin must be >= 0")
            continue
        out[str(lang)] = Thresholds(accept=acc, margin=mar, abstain=abst, crisis=_num(v.get("crisis")))
    return out, meta


def _index_cards(root: Path, doors: dict[str, Door], ctx: _Ctx) -> dict[tuple[str, str], Path]:
    out: dict[tuple[str, str], Path] = {}
    cdir = root / "cards"
    if not cdir.is_dir():
        ctx.warn("cards/", "", "no cards directory")
        return out
    for lang_dir in sorted(p for p in cdir.iterdir() if p.is_dir()):
        for md in sorted(lang_dir.glob("*.md")):
            did = md.stem
            if did not in doors:
                ctx.warn(f"cards/{lang_dir.name}/{md.name}", "", "card for an unknown door (ignored)")
                continue
            out[(lang_dir.name, did)] = md
    for did in doors:
        if not any(d == did for (_l, d) in out):
            ctx.warn("cards/", "", f"door {did} has no card in any language")
    return out


# ------------------------------------------------------------------------------------------- public

_DEFAULT = object()


def _collect(pack_dir: str | os.PathLike, learned_path: Any = _DEFAULT) -> tuple[Pack, _Ctx]:
    root = Path(pack_dir)
    ctx = _Ctx()
    if not root.is_dir():
        ctx.err(str(root), "", "pack directory not found")
        empty = Pack(root=root, version=None, doors={}, examples=[], learned=[], clarify={}, crisis=[],
                     urgency=UrgencySpec(), thresholds={}, issues=ctx.issues)
        return empty, ctx
    version, doors = _load_doors(root, ctx)
    examples = _load_examples(root / "examples.jsonl", doors, ctx)
    lp = default_learned_path() if learned_path is _DEFAULT else (Path(learned_path) if learned_path else None)
    learned = _load_examples(lp, doors, ctx, learned=True) if lp else []
    known = {e.id for e in examples}
    clash = [e.id for e in learned if e.id in known]
    if clash:
        ctx.warn(lp.name if lp else "learned", "", f"learned ids clash with pack ids (ignored): {clash[:5]}")
        learned = [e for e in learned if e.id not in known]
    clarify = _load_clarify(root, doors, ctx)
    crisis = _load_crisis(root, doors, ctx)
    urgency = _load_urgency(root, ctx)
    thresholds, tmeta = _load_thresholds(root, ctx)
    cards = _index_cards(root, doors, ctx)
    pack = Pack(root=root, version=version if isinstance(version, int) else None, doors=doors, examples=examples,
                learned=learned, clarify=clarify, crisis=crisis, urgency=urgency, thresholds=thresholds,
                thresholds_meta=tmeta, cards=cards, issues=ctx.issues, learned_path=lp)
    return pack, ctx


def validate_pack(pack_dir: str | os.PathLike, learned_path: Any = None) -> list[Issue]:
    """Every problem in the pack (errors and warnings). Never raises."""
    _pack, ctx = _collect(pack_dir, learned_path)
    return ctx.issues


def load_pack(pack_dir: str | os.PathLike, *, strict: bool = True, learned_path: Any = _DEFAULT) -> Pack:
    """Load a pack into typed objects.

    strict=True  : any error raises PackError listing all errors (warnings are kept on ``pack.issues``).
    strict=False : invalid records are skipped; errors stay on ``pack.issues``. Raises only if no door loads.
    learned_path : officer-added examples (JSONL). Default data/runtime/learned_examples.jsonl; None disables.
    """
    pack, ctx = _collect(pack_dir, learned_path)
    errors = [i for i in ctx.issues if i.severity == "error"]
    if errors and (strict or not pack.doors):
        raise PackError(ctx.issues, pack_dir)
    return pack
