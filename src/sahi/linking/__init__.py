"""sahi.linking: connect complaints that belong together (CONTRACTS section 6).

    store = ComplaintStore(path="data/runtime/complaints.sqlite")
    vec = embed_for_linking(client, [text])[0]          # one Param 2 call per complaint (cached)
    cid = store.add(text, result, vec, complainant_ref=phone, location=loc, ts=None, status="new")
    find_repeats(store, cid)      -> RepeatHits (list[RepeatHit] + .count .first_seen .days_open .recommendation)
    find_duplicates(store, cid)   -> list[DupHit]
    link_campaigns(store)         -> CampaignList (list[Campaign] + .hub_keys)
    discover_unmatched(store)     -> list[Cluster]
    radar(store, weeks=8)         -> dict
    link_info(store, cid)         -> dict for the desk: repeats + duplicates + campaign badge

The only model involved is Param 2 Embedding (vectors come from `sahi.embed`); everything
here is cosine arithmetic, union-find, agglomerative clustering, regex and counting.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from .campaigns import Campaign, CampaignList, campaign_of, detect_hubs, link_campaigns
from .config import LinkConfig, load_config
from .discover import Cluster, discover_unmatched
from .radar import radar
from .repeats import (DupHit, Incident, RepeatHit, RepeatHits, find_duplicates, find_repeats,
                      link_incidents, repeat_chains)
from .store import Complaint, ComplaintStore, hash_ref

# Complaint-to-complaint similarity is symmetric, so both sides are embedded as documents
# (no instruction), as the Param 2 model card prescribes for documents.
LINK_INSTRUCTION: str | None = None


def embed_for_linking(client, texts: list[str]) -> np.ndarray:
    """Vectors used by the store. Goes through sahi.embed (logged + cached)."""
    return client.embed(list(texts), instruction=LINK_INSTRUCTION, purpose="link")


def link_info(store: ComplaintStore, cid: str, *, now: Any = None, mask_keys: bool = True) -> dict:
    """Everything the desk shows next to one complaint."""
    reps = find_repeats(store, cid, now=now)
    dups = find_duplicates(store, cid)
    camp = campaign_of(store, cid)
    return {
        "complaint_id": cid,
        "repeat": reps.summary(),
        "duplicates": [d.to_dict() for d in dups],
        "campaign": camp.to_dict(mask_keys=mask_keys) if camp else None,
    }


__all__ = [
    "ComplaintStore", "Complaint", "hash_ref", "LinkConfig", "load_config",
    "find_repeats", "RepeatHit", "RepeatHits", "repeat_chains",
    "find_duplicates", "DupHit", "link_incidents", "Incident",
    "link_campaigns", "Campaign", "CampaignList", "campaign_of", "detect_hubs",
    "discover_unmatched", "Cluster", "radar", "embed_for_linking", "link_info", "LINK_INSTRUCTION",
]
