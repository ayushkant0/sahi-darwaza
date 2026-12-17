#!/usr/bin/env python
"""ONE request to the BharatGen event API, to learn the cost unit and to check parity with the open weights.

    source env.sh && SAHI_ALLOW_API=1 python scripts/probe_api.py --yes

* Sends the 16 fixed parity sentences (src/sahi/embed/parity.py) in ONE POST /v1/embeddings, no instruction.
* Goes through the sahi.embed budget guard (counts 1 unit before sending; no retries) and the call log.
* Prints the HTTP status, the response `usage` block and the response headers (cookies/auth headers dropped),
  then saves the vectors to data/runtime/probe_api.npz for scripts/parity_check.py.
* Refuses to run without --yes, without SAHI_ALLOW_API=1 in the shell, or if probe_api.npz already exists
  (use --force to spend another unit deliberately). --dry-run shows what would be sent and spends nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sahi.embed import BudgetExceeded, EmbedError, config, get_client, parity  # noqa: E402
from sahi.embed.budget import BudgetGuard  # noqa: E402


def main() -> int:
    paths = config.Paths.default()
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="really spend ONE API budget unit")
    ap.add_argument("--dry-run", action="store_true", help="print the request plan; spend nothing")
    ap.add_argument("--force", action="store_true", help="run even if a probe result already exists")
    ap.add_argument("--out", default=str(paths.runtime_dir / "probe_api.npz"))
    args = ap.parse_args()

    texts, langs = parity.texts(), parity.langs()
    base = config.env("PARAM_API_BASE") or config.DEFAULT_API_BASE
    guard = BudgetGuard(paths.budget)
    st = guard.state()
    print(f"endpoint: POST {base}/embeddings  (model={config.MODEL_ID}, {len(texts)} inputs, no instruction)")
    print(f"budget:   used {st.get('used', 0)} / cap {st['cap']} (remaining {st['remaining']}), file {paths.budget}")
    print(f"api key:  {'present' if config.api_key() else 'MISSING'}  |  SAHI_ALLOW_API={'1' if config.api_allowed() else 'unset'}")
    if args.dry_run:
        print("dry run: no request sent.")
        return 0
    if not args.yes:
        print("refusing: pass --yes to spend one API budget unit.")
        return 2
    if not config.api_allowed():
        print("refusing: export SAHI_ALLOW_API=1 in this shell first.")
        return 2
    if not config.api_key():
        print("refusing: BHARATGEN_API_KEY (or PARAM_API_KEY) is not set (env or .env).")
        return 2
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"refusing: {out} already exists (a probe was already spent). Use --force to spend another unit.")
        return 2

    client = get_client("api", use_cache=False)
    try:
        vecs, meta = client.request_uncached(texts, instruction=None, purpose="probe")
    except BudgetExceeded as e:
        print(f"BUDGET: {e}")
        return 3
    except EmbedError as e:
        print(f"FAILED: HTTP status {e.status}: {e}")
        print(f"budget now: {guard.state().get('used')} used")
        return 4
    finally:
        client.close()

    print(f"\nHTTP status: {meta['status']}")
    print(f"model:       {meta.get('model')}")
    print(f"usage:       {json.dumps(meta.get('usage'), ensure_ascii=False)}")
    print("headers:")
    for k, v in sorted(meta["headers"].items()):
        print(f"  {k}: {v}")
    print(f"vectors:     {vecs.shape}, norms {np.linalg.norm(vecs, axis=1).min():.4f}..{np.linalg.norm(vecs, axis=1).max():.4f}")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, vectors=vecs.astype(np.float32), texts=np.array(texts), langs=np.array(langs),
                        meta=np.array(json.dumps({"status": meta["status"], "usage": meta.get("usage"),
                                                  "headers": meta["headers"], "model": meta.get("model"),
                                                  "base": base}, ensure_ascii=False)))
    st = guard.state()
    print(f"\nsaved {out}\nbudget now: used {st.get('used')} / cap {st['cap']}  usage totals {st.get('usage_totals')}")
    print("next: python scripts/parity_check.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
