"""F7 repeats (same person, same unresolved issue) and F9 duplicates / incidents (many people, one event).

A repeat is not noise to be discarded: it means the first complaint was not resolved,
so repeated complaints raise an escalation recommendation.
All decisions are cosine thresholds over Param 2 vectors plus time, place and key rules.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from .config import MO_DOORS, LinkConfig, doors_related, load_doors
from .geo import place_tokens
from .keys import mask_key, stop_reason
from .simutil import UnionFind
from .store import Complaint, ComplaintStore, to_utc

_ORD = {1: "st", 2: "nd", 3: "rd"}


def _ordinal(n: int) -> str:
    suf = "th" if 10 <= n % 100 <= 20 else _ORD.get(n % 10, "th")
    return f"{n}{suf}"


def _cfg(store: ComplaintStore, config: LinkConfig | None) -> LinkConfig:
    return config or store.config


# ======================================================================================
# Repeats
# ======================================================================================

@dataclass
class RepeatHit:
    complaint_id: str
    similarity: float          # cosine to the queried complaint
    door: str | None
    ts: str
    status: str
    earlier: bool              # filed before the queried complaint
    same_door: bool
    # chain-level values (identical on every hit, repeated for convenience)
    count: int
    first_seen: str
    days_open: float
    recommendation: str

    def to_dict(self) -> dict:
        return asdict(self)


class RepeatHits(list):
    """list[RepeatHit] with chain-level attributes: count (complaints in the chain, including the
    queried one), first_seen, last_seen, days_open, recommendation ("none" | "follow_up" | "escalate"),
    reasons (list of {code, text}) and chain_ids (oldest first)."""

    def __init__(self, hits=(), **attrs):
        super().__init__(hits)
        self.count: int = attrs.get("count", 1)
        self.first_seen: str | None = attrs.get("first_seen")
        self.last_seen: str | None = attrs.get("last_seen")
        self.days_open: float = attrs.get("days_open", 0.0)
        self.recommendation: str = attrs.get("recommendation", "none")
        self.reasons: list[dict] = attrs.get("reasons", [])
        self.chain_ids: list[str] = attrs.get("chain_ids", [])
        self.resolved: bool = attrs.get("resolved", False)

    def summary(self) -> dict:
        return {"count": self.count, "first_seen": self.first_seen, "last_seen": self.last_seen,
                "days_open": self.days_open, "recommendation": self.recommendation, "reasons": self.reasons,
                "chain_ids": self.chain_ids, "resolved": self.resolved,
                "hits": [h.to_dict() for h in self]}


def _repeat_edge(a: Complaint, b: Complaint, sim: float, cfg: LinkConfig, doors) -> bool:
    if a.door and b.door:
        return sim >= cfg.tau_repeat and doors_related(a.door, b.door, doors)
    # one side abstained: similarity alone, with a stricter bar
    return sim >= cfg.tau_repeat + 0.10


def _chain_for(store: ComplaintStore, target: Complaint, cfg: LinkConfig) -> tuple[list[Complaint], dict]:
    """Single-linkage chain among the complainant's own complaints that contains `target`."""
    if not target.complainant_hash:
        return [target], {}
    ids = store.ids_for_complainant(target.complainant_hash)
    vids, mat = store.vectors_for(ids)
    if target.id not in vids or len(vids) < 2:
        return [target], {}
    comps = {c.id: c for c in store.all(ids=vids)}
    pos = {c: i for i, c in enumerate(vids)}
    S = mat @ mat.T
    doors = load_doors()
    chain, frontier = {target.id}, [target.id]
    while frontier:
        cur = frontier.pop()
        for other in vids:
            if other in chain:
                continue
            s = float(S[pos[cur], pos[other]])
            if _repeat_edge(comps[cur], comps[other], s, cfg, doors):
                chain.add(other)
                frontier.append(other)
    members = sorted((comps[c] for c in chain), key=lambda c: (c.ts, c.seq))
    sims = {c: float(S[pos[target.id], pos[c]]) for c in chain}
    return members, sims


def _chain_verdict(members: list[Complaint], now: datetime, cfg: LinkConfig) -> dict:
    count = len(members)
    first, last = members[0].ts, members[-1].ts
    resolved = members[-1].status == "resolved"
    end = last if resolved else now
    days_open = round(max(0.0, (end - first).total_seconds() / 86400.0), 1)
    reasons: list[dict] = []
    rec = "none"
    if count >= 2:
        rec = "follow_up"
        reasons.append({"code": "repeat",
                        "text": f"{_ordinal(count)} complaint about the same issue since {first.date().isoformat()}"})
        if count >= cfg.escalate_count:
            rec = "escalate"
            reasons.append({"code": "repeat_count",
                            "text": f"{count} complaints by the same person (escalation threshold {cfg.escalate_count})"})
        if days_open >= cfg.escalate_days:
            rec = "escalate"
            reasons.append({"code": "days_open",
                            "text": f"open for {days_open:g} days (escalation threshold {cfg.escalate_days:g})"})
        if resolved:
            rec = "none"
            reasons.append({"code": "resolved", "text": "latest complaint in this chain is marked resolved"})
        doors_seen = [m.door for m in members if m.door]
        if any(d in ("complaint_against_police", "corruption_officials") for d in doors_seen[1:]) and \
                doors_seen and doors_seen[0] not in ("complaint_against_police", "corruption_officials"):
            reasons.append({"code": "moved_to_oversight",
                            "text": "the person now complains about the office that handled the first complaint"})
    return {"count": count, "first_seen": first.isoformat(), "last_seen": last.isoformat(),
            "days_open": days_open, "recommendation": rec, "reasons": reasons, "resolved": resolved,
            "chain_ids": [m.id for m in members]}


def find_repeats(store: ComplaintStore, cid: str, *, now: Any = None,
                 config: LinkConfig | None = None) -> RepeatHits:
    """Same hashed complainant + cosine >= tau_repeat + same or related door.
    Returns the other complaints in the chain (oldest first) with chain-level count, first_seen,
    days_open and a recommendation ("escalate" when count >= 3 or days_open >= 14 by default)."""
    cfg = _cfg(store, config)
    target = store.get(cid)
    if target is None:
        raise KeyError(cid)
    now_dt = to_utc(now) if now is not None else datetime.now(timezone.utc)
    members, sims = _chain_for(store, target, cfg)
    verdict = _chain_verdict(members, now_dt, cfg)
    hits = []
    for m in members:
        if m.id == target.id:
            continue
        hits.append(RepeatHit(
            complaint_id=m.id, similarity=round(sims.get(m.id, 0.0), 4), door=m.door, ts=m.ts.isoformat(),
            status=m.status, earlier=(m.ts, m.seq) < (target.ts, target.seq), same_door=(m.door == target.door),
            count=verdict["count"], first_seen=verdict["first_seen"], days_open=verdict["days_open"],
            recommendation=verdict["recommendation"]))
    return RepeatHits(hits, **verdict)


def repeat_chains(store: ComplaintStore, *, now: Any = None, config: LinkConfig | None = None,
                  min_count: int = 2) -> list[dict]:
    """Every repeat chain in the store (for the radar), biggest and oldest first."""
    cfg = _cfg(store, config)
    now_dt = to_utc(now) if now is not None else datetime.now(timezone.utc)

    def compute():
        comps = store.all(with_vectors_only=True)
        by_person: dict[str, list[Complaint]] = {}
        for c in comps:
            if c.complainant_hash:
                by_person.setdefault(c.complainant_hash, []).append(c)
        doors = load_doors()
        chains = []
        for _, items in by_person.items():
            if len(items) < 2:
                continue
            ids, mat = store.vectors_for([c.id for c in items])
            cmap = {c.id: c for c in items}
            S = mat @ mat.T
            uf = UnionFind(ids)
            for i in range(len(ids)):
                for j in range(i + 1, len(ids)):
                    if _repeat_edge(cmap[ids[i]], cmap[ids[j]], float(S[i, j]), cfg, doors):
                        uf.union(ids[i], ids[j])
            for members in uf.groups().values():
                if len(members) >= min_count:
                    chains.append(sorted((cmap[m] for m in members), key=lambda c: (c.ts, c.seq)))
        return chains

    chains = store.memo(f"repeat_chains:{cfg.tau_repeat}:{min_count}", compute)
    out = []
    for members in chains:
        v = _chain_verdict(members, now_dt, cfg)
        last = members[-1]
        v.update({
            "chain_id": "R-" + hashlib.sha1(members[0].id.encode()).hexdigest()[:8],
            "door": last.door, "doors": sorted({m.door for m in members if m.door}),
            "lang": last.lang, "location": last.location, "state": last.state,
            "status": last.status, "latest_id": last.id,
            "sample_masked": (last.text_masked if not last.sensitive else None),
            "sensitive": any(m.sensitive for m in members),
        })
        out.append(v)
    out.sort(key=lambda v: (v["resolved"], -v["count"], -v["days_open"]))
    return out


# ======================================================================================
# Duplicates and incidents
# ======================================================================================

@dataclass
class DupHit:
    complaint_id: str
    similarity: float
    hours_apart: float
    location_match: list[str]
    shared_keys: list[str]
    door: str | None
    lang: str | None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _different_people(a: Complaint, b: Complaint) -> bool:
    return not (a.complainant_hash and b.complainant_hash and a.complainant_hash == b.complainant_hash)


def _dup_evidence(a: Complaint, b: Complaint, sim: float, cfg: LinkConfig, hub_keys: set[str]
                  ) -> tuple[bool, list[str], list[str]]:
    if sim < cfg.tau_dup:
        return False, [], []
    hours = abs((a.ts - b.ts).total_seconds()) / 3600.0
    if hours > cfg.dup_window_hours:
        return False, [], []
    ta, tb = place_tokens(a.location), place_tokens(b.location)
    loc = sorted(ta & tb)
    districts = {t for t in loc if t.startswith("district:")}
    city_words = {t.split(":", 1)[1] for t in districts}
    precise = [t for t in loc if not t.startswith("district:") and t not in city_words]
    shared = sorted(k for k in set(a.keys) & set(b.keys) if not stop_reason(k) and k not in hub_keys)
    # Scam victims sharing a number are a campaign (F8), not one incident.
    if a.door in MO_DOORS or b.door in MO_DOORS:
        shared = []
    ok = bool(precise or shared) or (bool(districts) and sim >= cfg.tau_dup + cfg.dup_city_margin)
    return ok, loc, shared


def find_duplicates(store: ComplaintStore, cid: str, *, config: LinkConfig | None = None) -> list[DupHit]:
    """Different complainants reporting the same incident: cosine >= tau_dup, within the time
    window (48 h default), and the same place token (district/locality/pincode) or a shared key."""
    cfg = _cfg(store, config)
    target = store.get(cid)
    if target is None:
        raise KeyError(cid)
    v = store.vector(cid)
    if v is None:
        return []
    win = timedelta(hours=cfg.dup_window_hours)
    cand_ids = [i for i in store.ids_in_window(target.ts - win, target.ts + win) if i != cid]
    vids, mat = store.vectors_for(cand_ids)
    if not vids:
        return []
    sims = mat @ v
    keep = [(vids[i], float(sims[i])) for i in np.nonzero(sims >= cfg.tau_dup)[0]]
    if not keep:
        return []
    comps = {c.id: c for c in store.all(ids=[k for k, _ in keep])}
    hubs = set(hub_keys(store, config=cfg))
    out = []
    for oid, s in keep:
        o = comps[oid]
        if not _different_people(target, o):
            continue
        ok, loc, shared = _dup_evidence(target, o, s, cfg, hubs)
        if not ok:
            continue
        hours = round(abs((target.ts - o.ts).total_seconds()) / 3600.0, 1)
        reasons = [f"similar meaning ({s:.2f})", f"{hours:g} h apart"]
        if loc:
            reasons.append("same place: " + ", ".join(t.replace("district:", "") for t in loc[:3]))
        if shared:
            reasons.append("same identifier: " + ", ".join(mask_key(k) for k in shared[:3]))
        out.append(DupHit(oid, round(s, 4), hours, loc, shared, o.door, o.lang, reasons))
    out.sort(key=lambda h: -h.similarity)
    return out


@dataclass
class Incident:
    id: str
    complaint_ids: list[str]
    reports: int
    witnesses: int
    doors: dict
    languages: dict
    location: str | None
    state: str | None
    first_seen: str
    last_seen: str
    evidence: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def link_incidents(store: ComplaintStore, *, config: LinkConfig | None = None, min_reports: int = 2
                   ) -> list[Incident]:
    """Group duplicate reports into incidents (union-find over duplicate edges)."""
    cfg = _cfg(store, config)

    def compute():
        comps = store.all(with_vectors_only=True)
        if len(comps) < 2:
            return []
        ids, mat = store.vectors_for([c.id for c in comps])
        cmap = {c.id: c for c in comps}
        order = sorted(range(len(ids)), key=lambda i: cmap[ids[i]].ts)
        times = np.array([cmap[ids[i]].ts.timestamp() for i in order])
        hubs = set(hub_keys(store, config=cfg))
        uf = UnionFind()
        evidence = []
        win = cfg.dup_window_hours * 3600.0
        for a_pos in range(len(order)):
            # candidates later in time within the window (sliding window keeps this ~linear)
            hi = np.searchsorted(times, times[a_pos] + win, side="right")
            if hi <= a_pos + 1:
                continue
            ai = order[a_pos]
            cand = [order[p] for p in range(a_pos + 1, hi)]
            sims = mat[cand] @ mat[ai]
            for ci, s in zip(cand, sims):
                if s < cfg.tau_dup:
                    continue
                a, b = cmap[ids[ai]], cmap[ids[ci]]
                if not _different_people(a, b):
                    continue
                ok, loc, shared = _dup_evidence(a, b, float(s), cfg, hubs)
                if ok and uf.union(a.id, b.id):
                    evidence.append({"a": a.id, "b": b.id, "similarity": round(float(s), 3),
                                     "place": [t.replace("district:", "") for t in loc][:3],
                                     "keys": [mask_key(k) for k in shared][:3]})
        out = []
        for members in uf.groups().values():
            if len(members) < min_reports:
                continue
            ms = sorted((cmap[m] for m in members), key=lambda c: (c.ts, c.seq))
            mset = set(members)
            people = {m.complainant_hash or m.id for m in ms}
            doors, langs = {}, {}
            for m in ms:
                doors[m.door or "unrouted"] = doors.get(m.door or "unrouted", 0) + 1
                langs[m.lang or "und"] = langs.get(m.lang or "und", 0) + 1
            loc = next((m.location for m in ms if m.location), None)
            out.append(Incident(
                id="I-" + hashlib.sha1(ms[0].id.encode()).hexdigest()[:8],
                complaint_ids=[m.id for m in ms], reports=len(ms), witnesses=len(people), doors=doors,
                languages=langs, location=loc, state=next((m.state for m in ms if m.state), None),
                first_seen=ms[0].ts.isoformat(), last_seen=ms[-1].ts.isoformat(),
                evidence=[e for e in evidence if e["a"] in mset]))
        out.sort(key=lambda i: -i.reports)
        return out

    return store.memo(f"incidents:{cfg.tau_dup}:{cfg.dup_window_hours}:{min_reports}", compute)


def hub_keys(store: ComplaintStore, *, config: LinkConfig | None = None) -> dict[str, str]:
    """Keys that must not link complaints (stoplist, df cap, door spread). key -> reason."""
    from .campaigns import detect_hubs
    return detect_hubs(store, config=_cfg(store, config))
