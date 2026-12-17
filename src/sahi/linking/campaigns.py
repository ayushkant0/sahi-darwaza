"""F8 scam campaign linker.

Two kinds of edges, merged with union-find:
1. **Key edges**: complaints that name the same phone number, UPI ID, domain, bank account,
   email or shortened link (rule-extracted identifiers).
2. **Modus-operandi edges**: two complaints in fraud/harassment doors whose Param 2 vectors are
   mutual nearest neighbours with cosine >= tau_mo, AND that share at least one weak
   corroboration (same brand/app name, same non-round amount, numbers from the same SIM
   series). The corroboration rule stops similar-but-unrelated scams from fusing into blobs.

Hub guard: a key that would connect unrelated complaints (1930, a bank's customer-care line,
cybercrime.gov.in, wa.me, a placeholder number) is never used as an edge. Three checks:
a stoplist (built-in plus optional pack file), a document-frequency cap, and a door-spread test
(a key whose complaints are scattered over many doors is a venue, not a scammer).
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from .config import MO_DOORS, LinkConfig
from .keys import mask_key, phone_series, stop_reason
from .simutil import UnionFind, topk_neighbours
from .store import Complaint, ComplaintStore, to_utc


@dataclass
class Campaign:
    id: str
    complaint_ids: list[str]
    size: int                      # complaints
    victims: int                   # distinct complainants (anonymous complaints count once each)
    shared_keys: list[dict]        # [{key, display, count}] keys seen in 2+ member complaints
    brands: list[dict]             # [{brand, count}]
    languages: dict
    states: dict
    doors: dict
    total_amount: float            # sum over victims of the largest amount each reported (INR)
    first_seen: str
    last_seen: str
    new_last_7d: int
    evidence: list[dict]           # why they were linked: one entry per merging edge
    link_counts: dict              # {"key": n, "mo": n}
    label: str
    sensitive: bool = False

    def to_dict(self, mask_keys: bool = False) -> dict:
        d = asdict(self)
        if mask_keys:
            for k in d["shared_keys"]:
                k["key"] = k["display"]
            for e in d["evidence"]:
                if e.get("key"):
                    e["key"] = mask_key(e["key"])
        return d


class CampaignList(list):
    """list[Campaign] plus `.hub_keys` {key: {reason, df}} and `.n_complaints`."""

    def __init__(self, items=(), hub_keys: dict | None = None, n_complaints: int = 0):
        super().__init__(items)
        self.hub_keys = hub_keys or {}
        self.n_complaints = n_complaints

    def of(self, cid: str) -> Campaign | None:
        for c in self:
            if cid in c.complaint_ids:
                return c
        return None


def detect_hubs(store: ComplaintStore, *, config: LinkConfig | None = None) -> dict[str, dict]:
    """key -> {"reason": str, "df": int} for every key that must not create edges."""
    cfg = config or store.config

    def compute():
        df = store.key_df()
        n = max(1, store.count())
        cap = max(cfg.hub_df_cap_min, cfg.hub_df_cap_frac * n)
        hubs: dict[str, dict] = {}
        spread_check = [k for k, c in df.items() if c >= cfg.hub_check_min_df]
        doors_by_key: dict[str, dict] = {}
        if spread_check:
            comps = {c.id: c for c in store.all()}
            for k in spread_check:
                dist: dict[str, int] = {}
                for cid in store.ids_with_key(k):
                    c = comps.get(cid)
                    d = (c.door if c else None) or "unrouted"
                    dist[d] = dist.get(d, 0) + 1
                doors_by_key[k] = dist
        for k, c in df.items():
            r = stop_reason(k)
            if r:
                hubs[k] = {"reason": r, "df": c}
                continue
            if c > cap:
                hubs[k] = {"reason": f"df_cap (in {c} of {n} complaints)", "df": c}
                continue
            dist = doors_by_key.get(k)
            if dist:
                top = max(dist.values()) / sum(dist.values())
                if len(dist) >= cfg.hub_min_distinct_doors and top < cfg.hub_max_top_door_share:
                    hubs[k] = {"reason": f"door_spread ({len(dist)} doors, top {top:.0%})", "df": c}
        return hubs

    return store.memo(f"hubs:{cfg.hub_df_cap_frac}:{cfg.hub_df_cap_min}:{cfg.hub_check_min_df}:"
                      f"{cfg.hub_min_distinct_doors}:{cfg.hub_max_top_door_share}", compute)


def _corroboration(a: Complaint, b: Complaint, brand_df: dict, amount_df: dict, cfg: LinkConfig,
                   hubs: dict) -> list[str]:
    out = []
    fa, fb = a.features or {}, b.features or {}
    for br in sorted(set(fa.get("brands", [])) & set(fb.get("brands", []))):
        if brand_df.get(br, 0) <= cfg.brand_max_df:
            out.append(f"brand:{br}")
    for am in sorted(set(fa.get("amounts", [])) & set(fb.get("amounts", []))):
        if amount_df.get(am, 0) <= cfg.amount_max_df:
            out.append(f"amount:{am}")
    # same 8-digit SIM series (hub numbers excluded) but not the very same number set
    pha = {k for k in a.keys if k.startswith("phone:") and k not in hubs}
    phb = {k for k in b.keys if k.startswith("phone:") and k not in hubs}
    common = phone_series(pha) & phone_series(phb)
    if common and pha != phb:
        out.extend(f"phone_series:{s}xx" for s in sorted(common))
    return out


def link_campaigns(store: ComplaintStore, *, config: LinkConfig | None = None, now: Any = None) -> CampaignList:
    """Connected components over key edges and corroborated modus-operandi edges."""
    cfg = config or store.config
    now_dt = to_utc(now) if now is not None else datetime.now(timezone.utc)
    hubs = detect_hubs(store, config=cfg)

    def compute():
        comps = store.all()
        cmap = {c.id: c for c in comps}
        uf = UnionFind()
        evidence: list[dict] = []
        counts = {"key": 0, "mo": 0}
        # 1) key edges
        members_by_key: dict[str, list[str]] = {}
        for c in comps:
            for k in c.keys:
                if k not in hubs and not stop_reason(k):
                    members_by_key.setdefault(k, []).append(c.id)
        for k, ids in sorted(members_by_key.items()):
            if len(ids) < 2:
                continue
            first = ids[0]
            for other in ids[1:]:
                if uf.union(first, other):
                    counts["key"] += 1
                    evidence.append({"kind": "key", "a": first, "b": other, "key": k,
                                     "text": f"both name {mask_key(k)}"})
        # 2) modus-operandi edges
        mo_ids = [c.id for c in comps if c.door in MO_DOORS]
        vids, mat = store.vectors_for(mo_ids)
        if len(vids) >= 2:
            brand_df: dict[str, int] = {}
            amount_df: dict[int, int] = {}
            for c in comps:
                for br in set((c.features or {}).get("brands", [])):
                    brand_df[br] = brand_df.get(br, 0) + 1
                for am in set((c.features or {}).get("amounts", [])):
                    amount_df[am] = amount_df.get(am, 0) + 1
            k = min(cfg.mo_mutual_k, len(vids) - 1)
            nn, sims = topk_neighbours(mat, k)
            nn_sets = [set(row.tolist()) for row in nn]
            for i in range(len(vids)):
                for jpos in range(k):
                    j = int(nn[i, jpos])
                    s = float(sims[i, jpos])
                    if j <= i or s < cfg.tau_mo or i not in nn_sets[j]:
                        continue
                    a, b = cmap[vids[i]], cmap[vids[j]]
                    corr = _corroboration(a, b, brand_df, amount_df, cfg, hubs)
                    if not corr:
                        continue
                    if uf.union(a.id, b.id):
                        counts["mo"] += 1
                        evidence.append({"kind": "mo", "a": a.id, "b": b.id, "similarity": round(s, 3),
                                         "corroboration": corr,
                                         "text": f"same modus operandi (cosine {s:.2f}) and " + ", ".join(corr)})
        return uf, evidence

    uf, evidence = store.memo(
        f"campaign_graph:{cfg.tau_mo}:{cfg.mo_mutual_k}:{cfg.brand_max_df}:{cfg.amount_max_df}:{len(hubs)}",
        compute)
    comps = {c.id: c for c in store.all()}
    out = []
    for members in uf.groups().values():
        ms = sorted((comps[m] for m in members if m in comps), key=lambda c: (c.ts, c.seq))
        if len(ms) < cfg.campaign_min_size:
            continue
        people: dict[str, list[Complaint]] = {}
        for m in ms:
            people.setdefault(m.complainant_hash or ("anon:" + m.id), []).append(m)
        if len(people) < 2:
            continue                       # one person's complaints are a repeat chain, not a campaign
        mset = {m.id for m in ms}
        key_count: dict[str, int] = {}
        brand_count: dict[str, int] = {}
        langs: dict[str, int] = {}
        states: dict[str, int] = {}
        doors: dict[str, int] = {}
        for m in ms:
            for k in m.keys:
                if k not in hubs and not stop_reason(k):
                    key_count[k] = key_count.get(k, 0) + 1
            for br in (m.features or {}).get("brands", []):
                brand_count[br] = brand_count.get(br, 0) + 1
            langs[m.lang or "und"] = langs.get(m.lang or "und", 0) + 1
            if m.state:
                states[m.state] = states.get(m.state, 0) + 1
            doors[m.door or "unrouted"] = doors.get(m.door or "unrouted", 0) + 1
        total = 0.0
        for items in people.values():
            amts = [float(i.features.get("max_amount")) for i in items if (i.features or {}).get("max_amount")]
            total += max(amts) if amts else 0.0
        shared = sorted(({"key": k, "display": mask_key(k), "count": n} for k, n in key_count.items() if n >= 2),
                        key=lambda d: -d["count"])
        brands = sorted(({"brand": b, "count": n} for b, n in brand_count.items() if n >= 2),
                        key=lambda d: -d["count"])
        ev = [e for e in evidence if e["a"] in mset]
        lc = {"key": sum(1 for e in ev if e["kind"] == "key"), "mo": sum(1 for e in ev if e["kind"] == "mo")}
        new7 = sum(1 for m in ms if m.ts >= now_dt - timedelta(days=7))
        bits = []
        if shared:
            bits.append(shared[0]["display"])
        if brands:
            bits.append(f"'{brands[0]['brand']}'")
        label = " · ".join(bits + [f"{len(people)} victims", f"{len(states)} states", f"{len(langs)} languages"])
        out.append(Campaign(
            id="C-" + hashlib.sha1(ms[0].id.encode()).hexdigest()[:8], complaint_ids=[m.id for m in ms],
            size=len(ms), victims=len(people), shared_keys=shared, brands=brands,
            languages=dict(sorted(langs.items(), key=lambda x: -x[1])),
            states=dict(sorted(states.items(), key=lambda x: -x[1])),
            doors=dict(sorted(doors.items(), key=lambda x: -x[1])), total_amount=round(total, 2),
            first_seen=ms[0].ts.isoformat(), last_seen=ms[-1].ts.isoformat(), new_last_7d=new7,
            evidence=ev, link_counts=lc, label=label, sensitive=any(m.sensitive for m in ms)))
    out.sort(key=lambda c: (-c.victims, -c.size))
    return CampaignList(out, hub_keys=hubs, n_complaints=len(comps))


def campaign_of(store: ComplaintStore, cid: str, *, config: LinkConfig | None = None) -> Campaign | None:
    """The campaign a complaint belongs to (desk badge), or None."""
    return link_campaigns(store, config=config).of(cid)
