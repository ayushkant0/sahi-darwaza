#!/usr/bin/env python
"""Build the static REPLAY demo: the real app's pages + recorded answers of the real engine.

    source env.sh && SAHI_EMBED_BACKEND=local python scripts/build_replay.py [OUT_DIR]

* Starts the app in-process (TestClient) with the real engine (Param 2 Embedding via the local open-weight
  server) on a COPY of data/runtime, so nothing in the team's runtime changes.
* Renders every page in English and Hindi, records every GET the pages make (doors, cards, IVR, places,
  model-call counts, desk inbox and complaint details, radar) and POST /api/analyze for each example in
  deploy/replay/examples.jsonl (and each clarify answer it offers).
* Writes OUT_DIR (default /home/netlab/Data/space_build/sahi-replay) with index.html, <page>.html,
  <page>.hi.html, static/, replay/replay.js, replay/data.json and a Hugging Face static-Space README.
No model is called by the output: it is plain HTML/JS/JSON.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from sahi.app.server import APP_DIR, create_app  # noqa: E402

PAGES = {"/": "index", "/assist": "assist", "/desk": "desk", "/radar": "radar", "/ivr": "ivr", "/about": "about"}
UIS = ("en", "hi")
BIG = (10**6, 60.0)


def rewrite(html: str, ui: str) -> str:
    suf = ".hi.html" if ui == "hi" else ".html"
    for path, name in PAGES.items():
        html = html.replace(f'href="{path}"', f'href="/{name}{suf}"')
    html = re.sub(r'(<script src="/static/js/common\.js[^"]*" defer></script>)',
                  r'\1\n<script src="/replay/replay.js" defer></script>', html, count=1)
    style = ("<style>.replay-bar{background:#fff7d6;border:1px solid #e8c44a;border-radius:8px;padding:.6rem .8rem;"
             "margin:.6rem 0 1rem}.replay-bar select{max-width:100%;width:100%;margin-top:.3rem;padding:.35rem}</style>")
    return html.replace("</head>", style + "</head>", 1)


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/netlab/Data/space_build/sahi-replay")
    examples = [json.loads(l) for l in (ROOT / "deploy/replay/examples.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    with tempfile.TemporaryDirectory(dir="/home/netlab/Data") as td:
        rt = Path(td) / "runtime"
        shutil.copytree(ROOT / "data/runtime", rt, ignore=shutil.ignore_patterns("*.log", "uploads", "*.lock"))
        app = create_app(runtime_dir=rt, rate_limits={k: BIG for k in ("analyze", "upload", "login", "write", "static", "default")},
                         desk_pin=None)
        with TestClient(app) as c:
            if out.exists():
                shutil.rmtree(out)
            (out / "replay").mkdir(parents=True)
            for path, name in PAGES.items():
                for ui in UIS:
                    r = c.get(path, params={"ui": ui})
                    r.raise_for_status()
                    (out / f"{name}{'.hi' if ui == 'hi' else ''}.html").write_text(rewrite(r.text, ui), encoding="utf-8")
            get: dict[str, object] = {}

            def rec(p: str, key: str | None = None):
                r = c.get(p)
                if r.status_code == 200:
                    get[key or p] = r.json()
                else:
                    print(f"  skip {p}: HTTP {r.status_code}")
                return get.get(key or p)

            for p in ("/api/doors", "/api/ivr", "/api/places", "/api/model-calls", "/api/radar?weeks=8"):
                rec(p)
            inbox = rec("/api/inbox?limit=500", "/api/inbox") or rec("/api/inbox")
            for d in (get.get("/api/doors") or {}).get("doors", []):
                for ui in UIS:
                    rec(f"/api/card/{d['id'] if 'id' in d else d['door_id']}/{ui}")
            for it in (inbox or {}).get("items", []):
                rec(f"/api/complaint/{it['id']}")
            analyze: dict[str, object] = {}
            for ex in examples:
                for ui in UIS:
                    body = {"text": ex["text"], "lang_hint": None, "ui_lang": ui, "channel": "citizen"}
                    r = c.post("/api/analyze", json=body)
                    r.raise_for_status()
                    res = r.json()
                    analyze[f"{ui}||{ex['text'].strip()}"] = res
                    cl = res.get("clarify") or {}
                    for o in cl.get("options") or []:
                        door = o.get("door")
                        r2 = c.post("/api/analyze", json={**body, "clarify_answer": {"pair": cl.get("pair"), "door": door}})
                        if r2.status_code == 200:
                            analyze[f"{ui}|{door or 'none'}|{ex['text'].strip()}"] = r2.json()
            data = {"note": "Recorded from the real engine (Param 2 Embedding, open weights) by scripts/build_replay.py",
                    "examples": examples, "analyze": analyze, "get": get}
            (out / "replay" / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    shutil.copytree(APP_DIR / "static", out / "static")
    shutil.copy(ROOT / "deploy/replay/replay.js", out / "replay" / "replay.js")
    shutil.copy(ROOT / "deploy/replay/space_README.md", out / "README.md")
    if (ROOT / "LICENSE").exists():
        shutil.copy(ROOT / "LICENSE", out / "LICENSE")
    n_an = len(analyze)
    print(f"wrote {out}: {len(PAGES) * len(UIS)} pages, {len(get)} recorded GETs, {n_an} recorded analyses, "
          f"{len(examples)} examples")
    return 0


if __name__ == "__main__":
    sys.exit(main())
