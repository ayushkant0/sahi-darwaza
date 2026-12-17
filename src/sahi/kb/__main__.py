"""python -m sahi.kb validate [PACK_DIR] [--learned PATH]  -> prints issues; exit 1 on errors."""
from __future__ import annotations

import argparse
import json
import sys

from .loader import load_pack, validate_pack


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sahi.kb")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="validate a knowledge pack")
    v.add_argument("pack_dir", nargs="?", default="data/packs/core")
    v.add_argument("--learned", default=None, help="also validate a learned_examples.jsonl")
    v.add_argument("--quiet", action="store_true", help="errors only")
    s = sub.add_parser("summary", help="print pack counts as JSON")
    s.add_argument("pack_dir", nargs="?", default="data/packs/core")
    args = ap.parse_args(argv)

    if args.cmd == "summary":
        pack = load_pack(args.pack_dir, strict=False, learned_path=None)
        print(json.dumps(pack.summary(), ensure_ascii=False, indent=2))
        return 0
    issues = validate_pack(args.pack_dir, learned_path=args.learned)
    errors = [i for i in issues if i.severity == "error"]
    for i in issues:
        if args.quiet and i.severity != "error":
            continue
        print(i)
    print(f"{len(errors)} error(s), {len(issues) - len(errors)} warning(s)", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
