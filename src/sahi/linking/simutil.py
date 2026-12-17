"""Small numeric helpers: blockwise top-k cosine neighbours and union-find."""
from __future__ import annotations

import numpy as np


def topk_neighbours(mat: np.ndarray, k: int, block: int = 1024) -> tuple[np.ndarray, np.ndarray]:
    """For unit rows, return (idx, sims) of each row's k most similar other rows (self excluded).
    Memory is O(block * n), so it scales past what a full n x n matrix allows."""
    n = mat.shape[0]
    k = max(0, min(k, n - 1))
    idx = np.zeros((n, k), dtype=np.int64)
    sims = np.zeros((n, k), dtype=np.float32)
    if k == 0:
        return idx, sims
    for s in range(0, n, block):
        e = min(n, s + block)
        S = mat[s:e] @ mat.T
        S[np.arange(e - s), np.arange(s, e)] = -np.inf
        part = np.argpartition(-S, k - 1, axis=1)[:, :k]
        ps = np.take_along_axis(S, part, axis=1)
        order = np.argsort(-ps, axis=1)
        idx[s:e] = np.take_along_axis(part, order, axis=1)
        sims[s:e] = np.take_along_axis(ps, order, axis=1)
    return idx, sims


class UnionFind:
    def __init__(self, items=()):
        self.parent: dict = {}
        self.size: dict = {}
        for it in items:
            self.add(it)

    def add(self, x) -> None:
        if x not in self.parent:
            self.parent[x] = x
            self.size[x] = 1

    def find(self, x):
        self.add(x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:            # path compression
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]
        return True

    def groups(self) -> dict:
        out: dict = {}
        for x in self.parent:
            out.setdefault(self.find(x), []).append(x)
        return out
