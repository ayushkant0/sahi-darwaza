"""Tests for scripts/audit_rules.py (the rules-compliance scanner).

* Runs the scanner on the real repo in --report mode (never fails the suite on findings;
  the findings are reviewed in reviews/rules-auditor.md).
* Checks on throw-away fixture repos that planted violations are caught and a clean repo passes.
No network, no model, no API budget.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "audit_rules.py"


def _load():
    spec = importlib.util.spec_from_file_location("audit_rules", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["audit_rules"] = mod
    spec.loader.exec_module(mod)
    return mod


audit = _load()
NOON = dt.datetime(2026, 12, 17, 12, 0, tzinfo=audit.IST)


def _write(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _git_init(root: Path):
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)


def _clean_repo(root: Path):
    _git_init(root)
    _write(root, ".gitignore", ".env\n.venv/\n")
    _write(root, ".env.example", "PARAM_API_KEY=\nPARAM_API_BASE=https://api-3cf4b59f.bharatgen.com/v1\n")
    _write(root, "requirements.txt", "numpy==2.0\n")
    _write(root, "docs/CREDITS.md", "# Credits\n- numpy (BSD)\n- rank-bm25 (Apache-2.0)\n")
    _write(root, "deps/engine.txt", "rank-bm25==0.2.2  # Apache-2.0  # keyword baseline\n")
    _write(root, "src/sahi/embed/client.py",
           'import httpx\nURL = "https://api-3cf4b59f.bharatgen.com/v1/embeddings"\n'
           "class BudgetExceeded(Exception):\n    pass\nSAHI_ALLOW_API = 'x'\napi_budget = 'data/runtime/api_budget.json'\n"
           "model_calls = 'data/runtime/model_calls.jsonl'\n")
    _write(root, "src/sahi/engine/route.py",
           "import numpy as np\n# we never call /v1/rerank (comment is fine)\n"
           'def route(client, q):\n    """Docstrings may say /v1/score too."""\n'
           '    return client.embed([q], instruction="Retrieve text based on user query.", purpose="query")\n')
    _write(root, "evaluation/REPORT.md", "# Report\n")
    _write(root, "extra/README.md", "slides go here\n")
    _write(root, "README.md",
           "# Demo\nWho it's for: users.\n## How to run\n...\n## Model calls\n| purpose | endpoint |\n|---|---|\n"
           "| query | POST /v1/embeddings (Param 2 Embedding), instruction 'Retrieve text based on user query.' |\n"
           "## Evaluation results\nBM25 keyword baseline.\n## Languages tested\nHindi, English\n## Credits\nsee docs\n")


def _errors(a):
    return {(f.check, f.path) for f in a.findings if f.severity == "ERROR"}


def test_report_mode_on_real_repo(tmp_path):
    out = tmp_path / "audit.json"
    r = subprocess.run([sys.executable, str(SCRIPT), "--report", "--json", str(out)],
                       capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert "SUMMARY:" in r.stdout
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {"findings", "inventory", "time"} <= set(data)
    for f in data["findings"]:
        assert f["severity"] in {"ERROR", "WARN", "INFO"}


def test_clean_fixture_repo_has_no_errors(tmp_path):
    _clean_repo(tmp_path)
    a = audit.run(tmp_path, now=NOON)
    errs = [f for f in a.findings if f.severity == "ERROR"]
    assert not errs, "\n".join(f"{f.check} {f.loc()} {f.message}" for f in errs)
    assert "query" in a.inventory.get("purpose", {})


def test_planted_violations_are_caught(tmp_path):
    _clean_repo(tmp_path)
    _write(tmp_path, ".gitignore", ".venv/\n")                                      # .env not ignored
    _write(tmp_path, "src/sahi/engine/llm.py",
           "import httpx\nimport openai\nfrom langdetect import detect\n"
           'URL = "https://api-3cf4b59f.bharatgen.com/v1/rerank"\n'
           'tok = "hf_' + "a" * 34 + '"\n'
           'r = httpx.post(base + "/score", json={"model": "all-MiniLM-L6-v2"})\n')
    _write(tmp_path, "src/sahi/app/static/app.js",
           "const rec = new webkitSpeechRecognition();\n"
           "const t = await Translator.create({sourceLanguage:'hi'});\n"
           "fetch('/embeddings', {method:'POST'});\n")
    _write(tmp_path, "data/packs/core/examples.jsonl",
           json.dumps({"id": "ex_1", "door": "cyber_harassment_extortion", "kind": "positive", "lang": "en",
                       "text": "QuickRupee loan app agents call from 90000 12345", "source": "ai-drafted"}) + "\n")
    _write(tmp_path, "data/eval/test_team.jsonl",
           json.dumps({"id": "t1", "text": "x y z", "lang": "en", "door": "consumer", "source": "ai-drafted"}) + "\n")
    _write(tmp_path, "deps/engine.txt", "langdetect==1.0.9  # MIT  # oops\n")
    a = audit.run(tmp_path, now=NOON)
    checks = {c for c, _ in _errors(a)}
    for expected in ("gitignore", "banned-import", "bharatgen-endpoint", "banned-endpoint", "secret",
                     "other-model", "browser-ai", "embed-bypass", "form-leak", "test-provenance", "banned-dependency"):
        assert expected in checks, f"{expected} not detected; got {sorted(checks)}"
    assert audit.main(["--root", str(tmp_path)]) == 1
    assert audit.main(["--root", str(tmp_path), "--report"]) == 0


@pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
def test_tracked_env_file_and_real_key_leak(tmp_path, monkeypatch, capsys):
    _clean_repo(tmp_path)
    fake_key = "pk-unit-" + "Zq9" * 8
    _write(tmp_path, ".env", f"PARAM_API_KEY={fake_key}\n")
    _write(tmp_path, ".gitignore", ".venv/\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", ".env"], check=True, capture_output=True)
    _write(tmp_path, "src/sahi/notes.txt", f"key was {fake_key}\n")
    monkeypatch.delenv("PARAM_API_KEY", raising=False)
    a = audit.run(tmp_path, now=NOON)
    checks = _errors(a)
    assert ("secret-file", ".env") in checks
    assert ("secret-leak", "src/sahi/notes.txt") in checks
    assert fake_key not in audit.render(a, NOON), "the real key value must never be printed"


def test_comments_docstrings_and_pragma_are_not_violations(tmp_path):
    _clean_repo(tmp_path)
    _write(tmp_path, "src/sahi/embed/guard.py",
           '_FORBIDDEN = ("/v1/rerank", "/v1/score")  # audit: allow banned-endpoint\n')
    a = audit.run(tmp_path, now=NOON)
    assert not [f for f in a.findings if f.severity == "ERROR"]
    assert any("suppressed by pragma" in f.message for f in a.findings)


def test_py_code_lines_blanks_comments_and_docstrings():
    src = 'def f():\n    """uses /v1/score"""\n    x = "/v1/embeddings"  # not /v1/rerank\n    return x\n'
    lines = audit.py_code_lines(src)
    assert "/v1/score" not in lines[1]
    assert "/v1/embeddings" in lines[2] and "rerank" not in lines[2]


def test_form_story_detector():
    assert "Q2" in audit.form_story_hits("QuickRupee wale 90000 12345 se call karke morph photo bhejne ki dhamki")
    assert "Q8" in audit.form_story_hits("Ordered a phone for 18,000 online and got a soap bar in the box")
    assert audit.form_story_hits("My UPI payment failed and money got stuck") == []


def test_deadline_check():
    a = audit.Audit(root=ROOT)
    audit.check_deadline(a, dt.datetime(2026, 12, 17, 18, 30, tzinfo=audit.IST))
    assert a.findings and a.findings[0].severity == "ERROR"


def test_declarative_endpoint_mention_without_http_client_is_not_an_error(tmp_path):
    _clean_repo(tmp_path)
    _write(tmp_path, "src/sahi/app/about.py",
           'INFO = {"endpoints_allowed": ["/v1/embeddings"], "endpoints_never_called": ["/v1/rerank", "/v1/score"]}\n')
    a = audit.run(tmp_path, now=NOON)
    assert not [f for f in a.findings if f.severity == "ERROR"]
    assert any(f.check == "banned-endpoint" and f.severity == "WARN" for f in a.findings)


def test_env_swap_file_is_flagged(tmp_path, monkeypatch):
    _clean_repo(tmp_path)
    monkeypatch.delenv("PARAM_API_KEY", raising=False)
    fake_key = "pk-unit-" + "Qw7" * 8
    _write(tmp_path, ".env", f"PARAM_API_KEY={fake_key}\n")
    (tmp_path / "..env.swp").write_bytes(b"b0VIM 9.1\x00\x00PARAM_API_KEY=" + fake_key.encode() + b"\x00\x00")
    a = audit.run(tmp_path, now=NOON)
    errs = _errors(a)
    assert ("secret-file", "..env.swp") in errs
    assert ("secret-leak", "..env.swp") in errs
