"""python -m sahi.embed status | sync-budget N --yes | health

status       budget counter, cache contents and call-log summary (no secrets, no texts)
sync-budget  set the budget counter to the units already used on the BharatGen dashboard (e.g. manual curl tests)
health       GET the local embedding server's /health
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config
from .budget import BudgetGuard, _flock, summarize_call_log
from .cache import SqliteCache


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sahi.embed")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    s = sub.add_parser("sync-budget")
    s.add_argument("used", type=int)
    s.add_argument("--yes", action="store_true")
    sub.add_parser("health")
    a = ap.parse_args(argv)
    paths = config.Paths.default()

    if a.cmd == "status":
        g = BudgetGuard(paths.budget).state()
        g.pop("attempts", None)
        print("budget:", json.dumps(g, ensure_ascii=False))
        print("api key present:", bool(config.api_key()), "| SAHI_ALLOW_API:", config.api_allowed(),
              "| backend:", config.env("SAHI_EMBED_BACKEND") or "local")
        if paths.cache.is_file():
            print("cache:", json.dumps(SqliteCache(paths.cache).stats(), ensure_ascii=False))
        else:
            print("cache: (none yet)", paths.cache)
        s = summarize_call_log(paths.call_log)
        s.pop("now_epoch", None)
        print("call log:", json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "sync-budget":
        if not a.yes:
            print("pass --yes to overwrite the used-units counter")
            return 2
        guard = BudgetGuard(paths.budget)
        with _flock(guard.lock_path):
            st = guard._read()
            old = st.get("used", 0)
            st["used"] = max(int(a.used), 0)
            st.setdefault("attempts", []).append({"n": None, "note": f"manual sync {old} -> {st['used']}"})
            guard._write(st)
        print(f"budget used: {old} -> {a.used} (cap {guard.cap})")
        return 0
    if a.cmd == "health":
        import httpx
        base = (config.env("SAHI_LOCAL_EMBED_URL") or config.DEFAULT_LOCAL_BASE).rstrip("/")
        root = base[:-3] if base.endswith("/v1") else base
        try:
            print(json.dumps(httpx.get(f"{root}/health", timeout=5, trust_env=False).json(), indent=1))
            return 0
        except Exception as e:  # noqa: BLE001
            print(f"local server not reachable at {root}: {type(e).__name__}")
            return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
