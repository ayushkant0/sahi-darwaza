"""Vectorised door scoring over Param 2 vectors (numpy only, no trained model).

Views
-----
* example views  : positive examples, counter-examples (attributed to their ``belongs_to`` door),
                   learned (officer) examples. Shape (n_ex, d).
* mandate views  : each door's mandate text in the configured languages. Shape (n_m, d).

Score for door j given query q (all vectors L2-normalised, similarity = dot product):

    knn_j    = (1/k) * sum of max(sim,0) over the k nearest example views that vote for j
    topm_j   = mean of the m highest example similarities of door j
    mand_j   = highest mandate similarity of door j
    score_j  = (w_knn*knn_j + w_max*topm_j + w_mandate*mand_j) / (w_knn + w_max + w_mandate)

When the neighbourhood agrees, knn_j is close to the mean similarity of the neighbours, so the
score stays in similarity units; when it is split, the vote spreads and the margin shrinks.
Doors without examples get 0 for knn/topm (mandate-only).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NEG = np.float32(-1e9)


def _l2(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    n[n == 0] = 1.0
    return m / n


def cut(vecs: np.ndarray, dims: int) -> np.ndarray:
    """Matryoshka truncation (first ``dims`` columns, re-normalised)."""
    v = np.asarray(vecs, dtype=np.float32)
    if v.shape[-1] == dims:
        return _l2(v)
    return _l2(v[..., :dims])


def _pad_index(door_idx: np.ndarray, n_doors: int, sentinel: int) -> np.ndarray:
    """(n_doors, max_per_door) matrix of row indices per door, padded with ``sentinel``."""
    counts = np.bincount(door_idx, minlength=n_doors) if door_idx.size else np.zeros(n_doors, int)
    width = max(1, int(counts.max()) if counts.size else 1)
    pad = np.full((n_doors, width), sentinel, dtype=np.int64)
    fill = np.zeros(n_doors, dtype=np.int64)
    for row, d in enumerate(door_idx.tolist()):
        pad[d, fill[d]] = row
        fill[d] += 1
    return pad


@dataclass
class Scores:
    combined: np.ndarray      # (n_q, n_doors)
    knn: np.ndarray           # (n_q, n_doors)
    topm: np.ndarray          # (n_q, n_doors)
    mandate: np.ndarray       # (n_q, n_doors)
    ex_sims: np.ndarray       # (n_q, n_ex) raw similarities to every example view
    mand_sims: np.ndarray     # (n_q, n_m)


class DoorIndex:
    def __init__(self, n_doors: int, ex_vecs: np.ndarray, ex_door: np.ndarray, mand_vecs: np.ndarray,
                 mand_door: np.ndarray, *, knn_k: int, ex_topm: int, w_knn: float, w_max: float, w_mandate: float,
                 near_dup: float = 0.97):
        self.near_dup = float(near_dup)
        self.n_doors = n_doors
        self.ex = np.ascontiguousarray(ex_vecs, dtype=np.float32)
        self.ex_door = np.asarray(ex_door, dtype=np.int64)
        self.mand = np.ascontiguousarray(mand_vecs, dtype=np.float32)
        self.mand_door = np.asarray(mand_door, dtype=np.int64)
        self.n_ex = self.ex.shape[0]
        self.n_m = self.mand.shape[0]
        self.k = max(1, min(int(knn_k), self.n_ex)) if self.n_ex else 0
        self.m = max(1, int(ex_topm))
        self.pad_ex = _pad_index(self.ex_door, n_doors, self.n_ex)
        self.pad_m = _pad_index(self.mand_door, n_doors, self.n_m)
        self.has_ex = np.bincount(self.ex_door, minlength=n_doors) > 0 if self.n_ex else np.zeros(n_doors, bool)
        self.n_ex_per_door = np.bincount(self.ex_door, minlength=n_doors) if self.n_ex else np.zeros(n_doors, int)
        w = np.array([w_knn, w_max, w_mandate], dtype=np.float32)
        if self.n_ex == 0:                       # mandate-only pack
            w = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        if self.n_m == 0:
            w[2] = 0.0
        if w.sum() <= 0:
            w = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        self.w = w / w.sum()

    def score(self, Q: np.ndarray) -> Scores:
        Q = np.atleast_2d(np.asarray(Q, dtype=np.float32))
        nq = Q.shape[0]
        nd = self.n_doors
        rows = np.arange(nq)[:, None]
        if self.n_ex:
            S = Q @ self.ex.T                                           # (nq, n_ex)
            Sx = np.concatenate([S, np.full((nq, 1), NEG, np.float32)], axis=1)
            per = Sx[:, self.pad_ex]                                    # (nq, nd, width)
            m = min(self.m, per.shape[2])
            if m == 1:
                top = per.max(axis=2)
                topm = np.where(self.has_ex[None, :], top, 0.0)
            else:
                part = -np.partition(-per, m - 1, axis=2)[:, :, :m]    # m largest (unordered)
                valid = part > NEG / 2
                cnt = valid.sum(axis=2)
                tot = np.where(valid, part, 0.0).sum(axis=2)
                topm = np.where(cnt > 0, tot / np.maximum(cnt, 1), 0.0)
            best1 = np.where(self.has_ex[None, :], per.max(axis=2), 0.0)
            k = self.k
            nn = np.argpartition(-S, k - 1, axis=1)[:, :k] if k < self.n_ex else np.tile(np.arange(self.n_ex), (nq, 1))
            nn_s = np.maximum(S[rows, nn], 0.0)
            knn = np.zeros((nq, nd), np.float32)
            np.add.at(knn, (np.broadcast_to(rows, nn.shape), self.ex_door[nn]), nn_s)
            knn /= k
        else:
            S = np.zeros((nq, 0), np.float32)
            best1 = np.zeros((nq, nd), np.float32)
            topm = np.zeros((nq, nd), np.float32)
            knn = np.zeros((nq, nd), np.float32)
        if self.n_m:
            M = Q @ self.mand.T
            Mx = np.concatenate([M, np.full((nq, 1), NEG, np.float32)], axis=1)
            mand = Mx[:, self.pad_m].max(axis=2)
            mand = np.where(mand > NEG / 2, mand, 0.0)
        else:
            M = np.zeros((nq, 0), np.float32)
            mand = np.zeros((nq, nd), np.float32)
        comb = self.w[0] * knn + self.w[1] * topm + self.w[2] * mand
        # near-duplicate of a known example (e.g. an officer-taught one): trust it directly
        comb = np.where(best1 >= self.near_dup, np.maximum(comb, best1), comb)
        return Scores(combined=comb.astype(np.float32), knn=knn.astype(np.float32), topm=topm.astype(np.float32),
                      mandate=mand.astype(np.float32), ex_sims=S, mand_sims=M)

    def top_examples_for_door(self, ex_sims_row: np.ndarray, door: int, k: int = 3) -> list[tuple[int, float]]:
        idx = self.pad_ex[door]
        idx = idx[idx < self.n_ex]
        if idx.size == 0:
            return []
        s = ex_sims_row[idx]
        order = np.argsort(-s)[:k]
        return [(int(idx[o]), float(s[o])) for o in order]

    def best_mandate_for_door(self, mand_sims_row: np.ndarray, door: int) -> tuple[int, float] | None:
        idx = self.pad_m[door]
        idx = idx[idx < self.n_m]
        if idx.size == 0:
            return None
        s = mand_sims_row[idx]
        o = int(np.argmax(s))
        return int(idx[o]), float(s[o])


class ProtoIndex:
    """Prototype matrix with a group label per row (crisis categories, urgency levels)."""

    def __init__(self, vecs: np.ndarray, group: np.ndarray, n_groups: int):
        self.v = np.ascontiguousarray(vecs, dtype=np.float32)
        self.g = np.asarray(group, dtype=np.int64)
        self.n_groups = n_groups
        self.pad = _pad_index(self.g, n_groups, self.v.shape[0]) if self.v.shape[0] else None

    def best(self, Q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """-> (best similarity per group over ALL query rows, argmax row index per group). (-inf, -1) if empty."""
        if not self.v.shape[0] or self.n_groups == 0:
            return np.full(self.n_groups, -np.inf, np.float32), np.full(self.n_groups, -1, np.int64)
        Q = np.atleast_2d(Q)
        S = (Q @ self.v.T).max(axis=0)                                  # best over query rows
        Sx = np.concatenate([S, [NEG]])
        per = Sx[self.pad]
        j = per.argmax(axis=1)
        best = per[np.arange(self.n_groups), j]
        arg = self.pad[np.arange(self.n_groups), j]
        best = np.where(best > NEG / 2, best, -np.inf).astype(np.float32)
        arg = np.where(best > -np.inf, arg, -1)
        return best, arg
