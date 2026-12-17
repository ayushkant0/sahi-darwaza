#!/usr/bin/env python
"""Pre-embed knowledge-pack / demo texts and export compact float16 .npz indexes (data/index/).

The deployed app then needs only ONE query embedding per request: everything else is precomputed.
All embedding goes through sahi.embed (default backend: local open weights), so every call is logged
and cached. Fake vectors are refused (indexes are deployment artefacts) unless --allow-fake.

    source .venv/bin/activate && export PYTHONPATH=src
    python scripts/build_index.py pack                      # data/packs/core -> data/index/pack_core.npz
    python scripts/build_index.py engine                    # record exactly what Engine.load embeds -> engine.npz
    python scripts/build_index.py demo                      # data/demo/seed_complaints.jsonl -> demo_seed.npz
    python scripts/build_index.py texts --input f.jsonl --field text --name myindex [--instruction retrieve]
    python scripts/build_index.py import data/index/*.npz   # seed the sqlite cache from indexes (deploy start-up)
    python scripts/build_index.py info data/index/pack_core.npz

npz layout: vectors float16 (N, dims) L2-normalised rows | keys (cache keys) | ids | texts | instructions
            | meta (JSON: model, hf_repo, revision, backend, dims, created, sources with sha256).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sahi.embed import Q_RETRIEVE, config, get_client, truncate  # noqa: E402
from sahi.embed.cache import SqliteCache, cache_key  # noqa: E402

ROOT = config.Paths.default().root
INDEX_DIR = config.Paths.default().index_dir
YAML_TEXT_KEYS = {"name", "mandate", "not_for", "prototypes", "question", "label", "banner"}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def parse_instruction(s: str) -> str | None:
    if s.lower() in ("none", "", "doc", "document"):
        return None
    if s.lower() in ("retrieve", "query", "q_retrieve"):
        return Q_RETRIEVE
    return s


# ----------------------------------------------------------------------------------------- collectors

def texts_from_jsonl(p: Path, field: str, id_field: str) -> list[tuple[str, str]]:
    out = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        t = row.get(field)
        if isinstance(t, str) and t.strip():
            out.append((str(row.get(id_field, f"{p.stem}:{i}")), t))
    return out


def _yaml_strings(node, path: str, keep: bool, out: list[tuple[str, str]]):
    if isinstance(node, dict):
        for k, v in node.items():
            _yaml_strings(v, f"{path}.{k}" if path else str(k), keep or str(k) in YAML_TEXT_KEYS, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _yaml_strings(v, f"{path}[{i}]", keep, out)
    elif isinstance(node, str) and keep and node.strip() and not node.startswith("http"):
        out.append((path, node))


def texts_from_yaml(p: Path) -> list[tuple[str, str]]:
    import yaml
    out: list[tuple[str, str]] = []
    _yaml_strings(yaml.safe_load(p.read_text(encoding="utf-8")), p.stem, False, out)
    return out


def texts_from_txt(p: Path) -> list[tuple[str, str]]:
    return [(f"{p.stem}:{i}", l.strip()) for i, l in enumerate(p.read_text(encoding="utf-8").splitlines())
            if l.strip() and not l.startswith("#")]


def collect(files: list[Path], field: str, id_field: str) -> tuple[list[tuple[str, str]], list[dict]]:
    rows, sources = [], []
    for f in files:
        if f.suffix == ".jsonl":
            got = texts_from_jsonl(f, field, id_field)
        elif f.suffix in (".yaml", ".yml"):
            got = texts_from_yaml(f)
        elif f.suffix == ".txt":
            got = texts_from_txt(f)
        else:
            print(f"skip {f} (unknown type)")
            continue
        rows += got
        sources.append({"file": str(f.relative_to(ROOT) if f.is_relative_to(ROOT) else f), "sha256": sha256_file(f),
                        "n": len(got)})
    return rows, sources


# ----------------------------------------------------------------------------------------- embed + export

def embed_and_export(rows: list[tuple[str, str, str | None]], name: str, sources: list[dict], *, backend: str | None,
                     dims: int, allow_fake: bool, keep_texts: bool, purpose: str) -> Path:
    """rows: (id, text, instruction). Embeds through sahi.embed (cache-aware) and writes data/index/<name>.npz."""
    client = get_client(backend)
    if client.backend == "fake" and not allow_fake:
        raise SystemExit("refusing to build a deployment index with FAKE vectors (pass --allow-fake for tests)")
    if client.backend == "api":
        plan = {}
        for ins in {r[2] for r in rows}:
            plan[ins or "<none>"] = client.plan([r[1] for r in rows if r[2] == ins], instruction=ins)
        print(f"API plan (requests that would be spent): {plan}")
    # de-duplicate (text, instruction) pairs, keep the first id
    seen, uniq = set(), []
    for rid, text, ins in rows:
        k = client.key(text, ins)
        if k not in seen:
            seen.add(k)
            uniq.append((rid, text, ins, k))
    t0 = time.time()
    by_ins: dict[str | None, list[int]] = {}
    for i, (_rid, _t, ins, _k) in enumerate(uniq):
        by_ins.setdefault(ins, []).append(i)
    out = np.zeros((len(uniq), config.DIM), dtype=np.float32)
    for ins, idx in by_ins.items():
        for s in range(0, len(idx), 256):          # progress in chunks; the client batches 32 per request
            chunk = idx[s:s + 256]
            v, info = client.embed_with_info([uniq[i][1] for i in chunk], instruction=ins, purpose=purpose)
            out[chunk] = v
            print(f"  [{ins or 'no instruction'}] {s + len(chunk)}/{len(idx)}  requests={info['requests']} "
                  f"cache_hits={info['cache_hits']}  {time.time() - t0:.0f}s", flush=True)
    vecs = truncate(out, dims) if dims < config.DIM else out
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    path = INDEX_DIR / f"{name}.npz"
    meta = {"model": config.MODEL_ID, "hf_repo": config.HF_REPO_ID,
            "revision": config.env("SAHI_MODEL_REVISION") or config.REVIEWED_REVISION,
            "backend": client.backend, "dims": int(vecs.shape[1]), "count": len(uniq), "created": time.strftime(
                "%Y-%m-%dT%H:%M:%S%z"), "sources": sources, "dtype": "float16", "normalised": True,
            "builder": "scripts/build_index.py v1"}
    np.savez_compressed(
        path, vectors=vecs.astype(np.float16), keys=np.array([u[3] for u in uniq]),
        ids=np.array([u[0] for u in uniq]), texts=np.array([u[1] if keep_texts else "" for u in uniq]),
        instructions=np.array([u[2] or "" for u in uniq]), meta=np.array(json.dumps(meta, ensure_ascii=False)))
    client.close()
    print(f"wrote {path}  ({len(uniq)} vectors x {vecs.shape[1]} dims, {path.stat().st_size / 1e6:.1f} MB) "
          f"in {time.time() - t0:.0f}s via backend={meta['backend']}")
    return path


def load_index(path: str | Path) -> dict:
    """Load an index written by this script. Returns dict with float32 vectors and python lists."""
    z = np.load(path, allow_pickle=False)
    return {"vectors": z["vectors"].astype(np.float32), "keys": [str(k) for k in z["keys"]],
            "ids": [str(i) for i in z["ids"]], "texts": [str(t) for t in z["texts"]],
            "instructions": [str(i) or None for i in z["instructions"]], "meta": json.loads(str(z["meta"]))}


def import_into_cache(paths: list[Path], cache_path: Path | None) -> int:
    cache = SqliteCache(cache_path or config.Paths.default().cache, config.DIM)
    total = 0
    for p in paths:
        idx = load_index(p)
        meta = idx["meta"]
        if meta.get("backend") == "fake":
            print(f"skip {p}: fake vectors never go into the shared cache")
            continue
        if meta.get("dims") != config.DIM:
            print(f"skip {p}: dims {meta.get('dims')} != {config.DIM} (only full vectors can seed the cache)")
            continue
        bad = 0
        rows = []
        for k, t, ins, v in zip(idx["keys"], idx["texts"], idx["instructions"], idx["vectors"]):
            if t and cache_key(config.MODEL_ID, ins, t) != k:
                bad += 1
                continue
            rows.append((k, config.MODEL_ID, ins or "", v.astype("<f2").tobytes(), meta.get("backend", "local")))
        n = cache.put_raw_many(rows)
        total += len(rows)
        print(f"imported {p.name}: {len(rows)} rows ({n} new){f', {bad} key mismatches skipped' if bad else ''}")
    cache.close()
    return total


class RecordingClient:
    """Wraps an EmbedClient and records every (text, instruction) the engine embeds."""

    def __init__(self, inner):
        self._inner = inner
        self.records: list[tuple[str, str | None, str]] = []

    def embed_with_info(self, texts, *, instruction=None, purpose="index"):
        texts = list(texts)
        self.records += [(t, instruction, purpose) for t in texts]
        return self._inner.embed_with_info(texts, instruction=instruction, purpose=purpose)

    def embed(self, texts, *, instruction=None, purpose="index"):
        return self.embed_with_info(texts, instruction=instruction, purpose=purpose)[0]

    def __getattr__(self, item):
        return getattr(self._inner, item)


# ----------------------------------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", default=None, help="local (default via SAHI_EMBED_BACKEND) | api | fake")
    ap.add_argument("--dims", type=int, default=config.DIM, help="store first N dims (re-normalised)")
    ap.add_argument("--allow-fake", action="store_true")
    ap.add_argument("--no-texts", action="store_true", help="do not store the source texts in the npz")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pack = sub.add_parser("pack", help="embed a knowledge pack")
    p_pack.add_argument("--pack-dir", default=str(ROOT / "data" / "packs" / "core"))
    p_pack.add_argument("--instruction", action="append", default=None,
                        help="none | retrieve | '<custom>' (repeatable; default: none)")
    p_pack.add_argument("--name", default="pack_core")

    p_eng = sub.add_parser("engine", help="record what Engine.load embeds and export exactly that")
    p_eng.add_argument("--pack-dir", default=str(ROOT / "data" / "packs" / "core"))
    p_eng.add_argument("--name", default="engine")

    p_demo = sub.add_parser("demo", help="embed the synthetic demo inbox")
    p_demo.add_argument("--input", default=str(ROOT / "data" / "demo" / "seed_complaints.jsonl"))
    p_demo.add_argument("--instruction", default="none")
    p_demo.add_argument("--name", default="demo_seed")

    p_txt = sub.add_parser("texts", help="embed arbitrary jsonl/yaml/txt files")
    p_txt.add_argument("--input", action="append", required=True)
    p_txt.add_argument("--field", default="text")
    p_txt.add_argument("--id-field", default="id")
    p_txt.add_argument("--instruction", action="append", default=None)
    p_txt.add_argument("--name", required=True)

    p_imp = sub.add_parser("import", help="seed the sqlite embedding cache from npz indexes")
    p_imp.add_argument("files", nargs="+")
    p_imp.add_argument("--cache", default=None)

    p_info = sub.add_parser("info", help="describe an index")
    p_info.add_argument("file")
    args = ap.parse_args()

    if args.cmd == "info":
        idx = load_index(args.file)
        m = idx["meta"]
        print(json.dumps(m, indent=1, ensure_ascii=False))
        print(f"vectors {idx['vectors'].shape}, instructions {sorted(set(i or '' for i in idx['instructions']))}")
        return 0
    if args.cmd == "import":
        n = import_into_cache([Path(f) for f in args.files], Path(args.cache) if args.cache else None)
        print(f"total rows offered to cache: {n}")
        return 0

    common = dict(backend=args.backend, dims=args.dims, allow_fake=args.allow_fake, keep_texts=not args.no_texts)
    if args.cmd == "engine":
        try:
            from sahi.engine import Engine
        except Exception as e:  # noqa: BLE001
            print(f"sahi.engine not importable yet ({type(e).__name__}: {e}); use the 'pack' preset instead")
            return 2
        rec = RecordingClient(get_client(args.backend))
        if rec.backend == "fake" and not args.allow_fake:
            raise SystemExit("refusing to build a deployment index with FAKE vectors")
        Engine.load(pack_dir=args.pack_dir, client=rec)
        rows = [(f"engine:{i}", t, ins) for i, (t, ins, _p) in enumerate(rec.records)]
        print(f"engine embedded {len(rows)} texts during load")
        pack = Path(args.pack_dir)
        srcs = [{"file": str(f.relative_to(ROOT)), "sha256": sha256_file(f)} for f in sorted(pack.rglob("*"))
                if f.is_file() and f.suffix in (".yaml", ".yml", ".jsonl", ".json")]
        embed_and_export(rows, args.name, srcs, purpose="index", **common)
        return 0
    if args.cmd == "pack":
        pack = Path(args.pack_dir)
        files = [f for f in [pack / "examples.jsonl", pack / "doors.yaml", pack / "crisis.yaml",
                             pack / "urgency.yaml", pack / "clarify.yaml"] if f.is_file()]
        if not files:
            print(f"no pack files in {pack}")
            return 2
        base, sources = collect(files, "text", "id")
        ins_list = [parse_instruction(s) for s in (args.instruction or ["none"])]
    elif args.cmd == "demo":
        base, sources = collect([Path(args.input)], "text", "id")
        ins_list = [parse_instruction(args.instruction)]
    else:
        base, sources = collect([Path(f) for f in args.input], args.field, args.id_field)
        ins_list = [parse_instruction(s) for s in (args.instruction or ["none"])]
    rows = [(rid, t, ins) for ins in ins_list for rid, t in base]
    print(f"{len(base)} texts x {len(ins_list)} instruction variant(s) = {len(rows)} rows")
    embed_and_export(rows, args.name, sources, purpose="index", **common)
    return 0


if __name__ == "__main__":
    sys.exit(main())
