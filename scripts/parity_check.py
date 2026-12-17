#!/usr/bin/env python
"""Compare the open-weights vectors (local server) with the event-API vectors saved by probe_api.py.

    source env.sh && python scripts/parity_check.py [--probe data/runtime/probe_api.npz] [--json out.json]

Embeds the same 16 parity sentences with the LOCAL backend (one uncached request, no instruction) and
reports per-sentence cosine(local, api), plus whether the two similarity matrices rank pairs the same way.
Makes no API call. Exit code 0 if min cosine >= --min-cos (default 0.99), else 1.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sahi.embed import config, get_client, l2_normalize, parity  # noqa: E402


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def main() -> int:
    paths = config.Paths.default()
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", default=str(paths.runtime_dir / "probe_api.npz"))
    ap.add_argument("--min-cos", type=float, default=0.99)
    ap.add_argument("--json", default=str(paths.runtime_dir / "parity_report.json"))
    args = ap.parse_args()

    probe = Path(args.probe)
    if not probe.is_file():
        print(f"no probe file at {probe}; run scripts/probe_api.py --yes first (coordinator decision).")
        return 2
    z = np.load(probe, allow_pickle=False)
    api_vecs = l2_normalize(z["vectors"])
    texts = [str(t) for t in z["texts"]]
    langs = [str(l) for l in z["langs"]]
    if texts != parity.texts():
        print("WARNING: probe sentences differ from src/sahi/embed/parity.py; comparing the probe's own texts.")

    client = get_client("local", use_cache=False)
    local_vecs, meta = client.request_uncached(texts, instruction=None, purpose="parity")
    client.close()

    if local_vecs.shape != api_vecs.shape:
        print(f"shape mismatch: local {local_vecs.shape} vs api {api_vecs.shape}")
        return 1
    cos = np.sum(local_vecs * api_vecs, axis=1)
    iu = np.triu_indices(len(texts), 1)
    sim_l, sim_a = (local_vecs @ local_vecs.T)[iu], (api_vecs @ api_vecs.T)[iu]
    rho = spearman(sim_l, sim_a)
    max_abs = float(np.max(np.abs(sim_l - sim_a)))
    print(f"{'#':>2} {'lang':8} {'cos':>8}  text")
    for i, (l, t, c) in enumerate(zip(langs, texts, cos)):
        print(f"{i:>2} {l:8} {c:8.5f}  {t[:60]}")
    print(f"\nmin cos {cos.min():.5f}  mean {cos.mean():.5f}  |  pairwise-sim Spearman {rho:.4f}, "
          f"max |Δsim| {max_abs:.4f}")
    for dims in (1024, 256):
        a, b = l2_normalize(local_vecs[:, :dims]), l2_normalize(api_vecs[:, :dims])
        print(f"  first {dims} dims: min cos {np.sum(a * b, axis=1).min():.5f}")
    ok = bool(cos.min() >= args.min_cos)
    print("PARITY OK" if ok else f"PARITY BELOW {args.min_cos}: check instruction/BOS handling and dtype")
    report = {"min_cos": float(cos.min()), "mean_cos": float(cos.mean()), "spearman_pairwise": rho,
              "max_abs_pairwise_diff": max_abs, "per_sentence": [
                  {"lang": l, "cos": float(c)} for l, c in zip(langs, cos)],
              "local_meta": {"usage": meta.get("usage")}, "ok": ok, "threshold": args.min_cos}
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"wrote {args.json}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
