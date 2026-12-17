#!/usr/bin/env python
"""Download the open Param 2 Embedding weights (bharatgenai/Param2-Embedding-1.4B, Apache-2.0, gated on HF).

    source env.sh && python scripts/download_model.py [--revision SHA] [--audit]

* Reads HF_TOKEN from the environment or the repo's .env (never printed).
* Downloads into HF_HOME (env.sh points it at /home/netlab/Data/.cache/hf).
* Prints the resolved commit sha, the file list and sizes, and (with --audit) a static scan of every
  .py file in the snapshot for network / subprocess / eval / file-write patterns. The scan is a
  helper for the mandatory human/agent read-through; it does not replace reading the code.
* Does NOT import or execute any code from the snapshot.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sahi.embed import config  # noqa: E402

SUSPICIOUS = {
    "network": r"\b(requests|urllib|http\.client|httpx|aiohttp|socket|websocket|ftplib|smtplib)\b|https?://",
    "hub_download": r"\b(hf_hub_download|snapshot_download|cached_file|from_pretrained)\b",
    "subprocess": r"\b(subprocess|os\.system|os\.popen|os\.exec\w*|os\.spawn\w*|pty|Popen)\b",
    "dynamic_code": r"\b(eval|exec|compile|__import__|importlib|marshal|pickle|dill|cloudpickle|ctypes|cffi)\b",
    "obfuscation": r"\b(base64|codecs\.decode|zlib\.decompress|bytes\.fromhex|rot13|\\x[0-9a-f]{2})",
    "file_write": r"open\([^)]*['\"][wa]b?\+?['\"]|\.write\(|shutil\.|os\.remove|os\.unlink|rmtree|Path\([^)]*\)\.write",
    "env_access": r"os\.environ|getenv",
    "torch_load": r"torch\.load|weights_only\s*=\s*False",
}


def audit(snapshot: Path) -> int:
    py_files = sorted(snapshot.rglob("*.py"))
    print(f"\n== remote-code audit: {len(py_files)} .py file(s) ==")
    total_hits = 0
    for f in py_files:
        src = f.read_text(encoding="utf-8", errors="replace")
        sha = hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]
        print(f"-- {f.relative_to(snapshot)}  ({len(src.splitlines())} lines, sha256 {sha}…)")
        for name, pat in SUSPICIOUS.items():
            rx = re.compile(pat)
            for ln, line in enumerate(src.splitlines(), 1):
                if rx.search(line):
                    total_hits += 1
                    print(f"   [{name}] L{ln}: {line.strip()[:140]}")
        long_lines = [i for i, l in enumerate(src.splitlines(), 1) if len(l) > 400]
        if long_lines:
            print(f"   [very_long_lines] {long_lines[:10]}")
    other = [p for p in snapshot.rglob("*") if p.is_file() and p.suffix in (".pkl", ".bin", ".pt", ".pth", ".so",
                                                                              ".dll", ".sh", ".exe")]
    for p in other:
        print(f"   [non-safetensors artefact] {p.relative_to(snapshot)}")
    print(f"== {total_hits} pattern hit(s); read each flagged line in context ==")
    return total_hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=config.HF_REPO_ID)
    ap.add_argument("--revision", default=config.env("SAHI_MODEL_REVISION") or None,
                    help="commit sha to pin (default: main, or SAHI_MODEL_REVISION)")
    ap.add_argument("--audit", action="store_true", help="statically scan the snapshot's .py files")
    ap.add_argument("--audit-only", action="store_true", help="no download; audit the cached snapshot")
    args = ap.parse_args()

    hf_home = os.environ.get("HF_HOME", "")
    if not hf_home.startswith("/home/netlab/Data"):
        print(f"WARNING: HF_HOME={hf_home!r} is not under /home/netlab/Data (/home is full). source env.sh first.")
    from huggingface_hub import HfApi, snapshot_download

    token = config.hf_token()
    if not token and not args.audit_only:
        print("BLOCKED: HF_TOKEN missing (set it in /home/netlab/Data/sahi-darwaza/.env). "
              "Also accept the model terms at https://huggingface.co/" + args.repo)
        return 2

    if args.audit_only:
        from huggingface_hub import try_to_load_from_cache
        cfg = try_to_load_from_cache(args.repo, "config.json", revision=args.revision)
        if not isinstance(cfg, str):
            print("no cached snapshot; run without --audit-only first")
            return 2
        path = Path(cfg).parent
    else:
        try:
            info = HfApi().model_info(args.repo, revision=args.revision, token=token.value)
            print(f"repo {args.repo} commit {info.sha} gated={getattr(info, 'gated', '?')}")
        except Exception as e:  # noqa: BLE001
            msg = str(e).replace(token.value, "***")[:300]
            print(f"model_info failed ({type(e).__name__}): {msg}")
            if "403" in msg or "401" in msg or "gated" in msg.lower():
                print("-> accept the terms on the model page with the account that owns HF_TOKEN.")
                return 3
        path = Path(snapshot_download(
            args.repo, revision=args.revision, token=token.value,
            allow_patterns=["*.json", "*.safetensors", "*.py", "*.txt", "*.model", "*.md", "tokenizer*",
                            "LICENSE*", "*.jinja"],
        ))
    sha = path.name
    print(f"snapshot: {path}\ncommit:   {sha}")
    total = 0
    for p in sorted(path.rglob("*")):
        if p.is_file():
            sz = p.stat().st_size
            total += sz
            print(f"  {sz/1e6:10.1f} MB  {p.relative_to(path)}")
    print(f"  total {total/1e9:.2f} GB")
    if args.audit or args.audit_only:
        audit(path)
    print(f"\nPin it: export SAHI_MODEL_REVISION={sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
