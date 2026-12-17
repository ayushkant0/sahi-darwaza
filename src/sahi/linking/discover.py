"""F12 open-set discovery: cluster complaints that no door fits well.

Low-confidence and abstained complaints are grouped with agglomerative clustering
(scikit-learn, cosine distance, average linkage, distance threshold = 1 - tau_cluster) over
their Param 2 vectors. Each cluster shows its 3 most central complaints (medoids), so an
oversight officer can name it and turn it into a new door or new examples.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from .config import LinkConfig
from .store import Complaint, ComplaintStore, to_utc


@dataclass
class Cluster:
    id: str
    size: int
    complaint_ids: list[str]
    representatives: list[dict]    # [{complaint_id, text_masked, lang, centrality}] x3, most central first
    languages: dict
    states: dict
    suggested_doors: dict          # the engine's best (low-confidence) guesses, counted
    first_seen: str
    last_seen: str
    new_last_14d: int
    cohesion: float                # mean cosine to the cluster centroid

    def to_dict(self) -> dict:
        return asdict(self)


def is_unmatched(c: Complaint, cfg: LinkConfig) -> bool:
    if c.door == "not_a_complaint" or c.confidence == "officer":
        return False
    if c.abstain or c.door is None or c.confidence == "low":
        return True
    return c.score is not None and cfg.low_conf_score > 0 and c.score < cfg.low_conf_score


def discover_unmatched(store: ComplaintStore, *, config: LinkConfig | None = None, now: Any = None,
                       since: Any = None) -> list[Cluster]:
    cfg = config or store.config
    now_dt = to_utc(now) if now is not None else datetime.now(timezone.utc)

    def compute():
        pool = [c for c in store.all(with_vectors_only=True, since=since) if is_unmatched(c, cfg)]
        pool = pool[-cfg.discover_max_items:]                 # newest N (O(n^2) memory bound)
        ids, mat = store.vectors_for([c.id for c in pool])
        if len(ids) < cfg.cluster_min_size:
            return []
        from sklearn.cluster import AgglomerativeClustering
        model = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                        distance_threshold=max(1e-6, 1.0 - cfg.tau_cluster))
        labels = model.fit_predict(mat)
        cmap = {c.id: c for c in pool}
        clusters = []
        for lab in np.unique(labels):
            rows = np.nonzero(labels == lab)[0]
            if len(rows) < cfg.cluster_min_size:
                continue
            sub = mat[rows]
            centroid = sub.mean(axis=0)
            centroid /= (np.linalg.norm(centroid) or 1.0)
            # medoid order: mean similarity to the other members
            S = sub @ sub.T
            centrality = (S.sum(axis=1) - 1.0) / max(1, len(rows) - 1)
            order = np.argsort(-centrality)
            members = [cmap[ids[r]] for r in rows]
            ms_sorted = sorted(members, key=lambda c: c.ts)
            langs, states, sugg = {}, {}, {}
            for m in members:
                langs[m.lang or "und"] = langs.get(m.lang or "und", 0) + 1
                if m.state:
                    states[m.state] = states.get(m.state, 0) + 1
                guess = (m.doors[0].get("door_id") if m.doors else None) or m.door
                if guess:
                    sugg[guess] = sugg.get(guess, 0) + 1
            reps = []
            for o in order[:3]:
                m = cmap[ids[rows[o]]]
                reps.append({"complaint_id": m.id, "text_masked": None if m.sensitive else m.text_masked,
                             "lang": m.lang, "centrality": round(float(centrality[o]), 3)})
            clusters.append((Cluster(
                id="U-" + hashlib.sha1(ms_sorted[0].id.encode()).hexdigest()[:8], size=len(rows),
                complaint_ids=[m.id for m in ms_sorted], representatives=reps,
                languages=dict(sorted(langs.items(), key=lambda x: -x[1])),
                states=dict(sorted(states.items(), key=lambda x: -x[1])),
                suggested_doors=dict(sorted(sugg.items(), key=lambda x: -x[1])),
                first_seen=ms_sorted[0].ts.isoformat(), last_seen=ms_sorted[-1].ts.isoformat(),
                new_last_14d=0, cohesion=round(float((sub @ centroid).mean()), 3)),
                [m.ts for m in ms_sorted]))
        clusters.sort(key=lambda t: -t[0].size)
        return clusters

    key = f"discover:{cfg.tau_cluster}:{cfg.cluster_min_size}:{cfg.low_conf_score}:{since}"
    cutoff = now_dt - timedelta(days=14)
    out = []
    for c, times in store.memo(key, compute):
        out.append(replace(c, new_last_14d=sum(1 for t in times if t >= cutoff)))
    return out
