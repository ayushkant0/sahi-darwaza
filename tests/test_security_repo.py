"""Security checks on the repository tree (owner: security reviewer).

What these tests guard:
* no secrets (API key, HF token, private keys) in any file that `git add -A` would commit;
* `.env`, runtime data and caches are git-ignored;
* no pickles / sqlite databases committed, and committed .npz/.npy load without pickle;
* dangerous code patterns (yaml.load, allow_pickle=True, verify=False, shell=True, eval/exec,
  unpinned trust_remote_code) do not appear in product code;
* no HTTP client outside `sahi.embed` (hidden-model-call risk) and no /rerank or /score URL;
* front-end code does not inject HTML or call external origins.

Secrets are never printed: failures name the file only.
Run: SAHI_EMBED_BACKEND=fake pytest tests/test_security_repo.py
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".sh",
                 ".js", ".mjs", ".html", ".css", ".csv", ".tsv", ".example", ".env", ".ipynb", ".svg", ""}
BIG_FILE = 5_000_000  # skip scanning very large text files (still listed by other checks)


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=60)


def _have_git_repo() -> bool:
    return shutil.which("git") is not None and (ROOT / ".git").exists()


def committable_files() -> list[Path]:
    """Files `git add -A` would stage: tracked plus untracked-but-not-ignored."""
    if not _have_git_repo():
        pytest.skip("not a git checkout")
    r = _git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if r.returncode != 0:
        pytest.skip(f"git ls-files failed: {r.stderr.strip()[:200]}")
    out = []
    for rel in r.stdout.split("\0"):
        if rel:
            p = ROOT / rel
            if p.is_file():
                out.append(p)
    return out


def _text_files() -> list[Path]:
    files = []
    for p in committable_files():
        if p.suffix.lower() in TEXT_SUFFIXES or p.name.startswith(".env"):
            try:
                if p.stat().st_size <= BIG_FILE:
                    files.append(p)
            except OSError:
                pass
    return files


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ------------------------------------------------------------------------------------------- secrets

SECRET_PATTERNS = {
    "huggingface_token": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "github_token": re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    "openai_style_key": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private_key_block": re.compile(r"-----BEGIN (RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    "bearer_literal": re.compile(r"Bearer\s+(?![\$<{\[(*])[A-Za-z0-9._\-]{24,}"),
    "param_key_assignment": re.compile(r"\b(PARAM_API_KEY|BHARATGEN_API_KEY|HF_TOKEN|HUGGING_FACE_HUB_TOKEN)"
                                       r"[ \t]*[=:][ \t]*['\"]?(?![\$<{])[A-Za-z0-9._\-]{12,}"),
}
# Obvious test fixtures (e.g. tests/test_embed_http.py uses "sk-test-SECRET-do-not-leak-123").
FIXTURE_MARKERS = re.compile(r"test|fake|dummy|example|placeholder|do-not-leak|xxxx|your[_-]", re.I)


def test_no_secret_patterns_in_committable_files():
    hits = []
    for p in _text_files():
        txt = _read(p)
        for name, rx in SECRET_PATTERNS.items():
            for m in rx.finditer(txt):
                if FIXTURE_MARKERS.search(m.group(0)):
                    continue
                hits.append(f"{p.relative_to(ROOT)} [{name}]")
                break
    assert not hits, "possible secrets in files that would be committed: " + ", ".join(hits)


def _real_secret_values() -> list[str]:
    vals = []
    for name in ("PARAM_API_KEY", "BHARATGEN_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "SAHI_DESK_TOKEN",
                 "SAHI_REF_PEPPER"):
        v = os.environ.get(name)
        if v:
            vals.append(v)
    env_file = ROOT / ".env"
    if env_file.is_file():
        try:
            from dotenv import dotenv_values
            for k, v in dotenv_values(env_file).items():
                if v and re.search(r"KEY|TOKEN|SECRET|PASS|PEPPER", k or "", re.I):
                    vals.append(v)
        except ImportError:
            pass
    return [v.strip() for v in dict.fromkeys(vals) if v and len(v.strip()) >= 8]


def test_real_secret_values_not_in_committable_files():
    """The actual key/token values (from env or .env) must not appear in any committable file."""
    secrets = _real_secret_values()
    if not secrets:
        pytest.skip("no real secrets configured on this machine")
    hits = []
    for p in committable_files():
        if p.name == ".env":
            continue  # must be ignored; checked separately
        try:
            if p.stat().st_size > 50_000_000:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        for s in secrets:
            if s.encode("utf-8") in data:
                hits.append(str(p.relative_to(ROOT)))
                break
    assert not hits, "a real secret value appears in committable files: " + ", ".join(sorted(set(hits)))


def test_real_secrets_not_in_runtime_logs():
    """model_calls.jsonl / api_budget.json must never contain the key (they may be shared as evidence)."""
    secrets = _real_secret_values()
    if not secrets:
        pytest.skip("no real secrets configured on this machine")
    hits = []
    for p in list((ROOT / "data" / "runtime").glob("*.json*")) + list((ROOT / "evaluation").rglob("*.json*")):
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if any(s.encode() in data for s in secrets):
            hits.append(str(p.relative_to(ROOT)))
    assert not hits, "secret value found in logs/results: " + ", ".join(hits)


# ------------------------------------------------------------------------------------------- .gitignore

MUST_BE_IGNORED = [
    ".env", ".env.local", ".env.production",
    "data/runtime/model_calls.jsonl", "data/runtime/api_budget.json", "data/runtime/complaints.sqlite",
    "data/runtime/learned_examples.jsonl", "data/runtime/uploads/x.webm",
    "data/cache/embeddings.sqlite", "data/cache/embeddings.sqlite-wal", "data/cache/embeddings.sqlite-shm",
    ".venv/bin/python",
]


@pytest.mark.parametrize("rel", MUST_BE_IGNORED)
def test_sensitive_paths_are_gitignored(rel):
    if not _have_git_repo():
        pytest.skip("not a git checkout")
    r = _git("check-ignore", "-q", "--no-index", rel)
    assert r.returncode == 0, f"{rel} is NOT git-ignored"


def test_env_example_is_not_ignored_and_has_no_values():
    p = ROOT / ".env.example"
    assert p.is_file(), ".env.example missing (the submission checklist requires it)"
    if _have_git_repo():
        assert _git("check-ignore", "-q", "--no-index", ".env.example").returncode != 0, ".env.example is ignored"
    for line in _read(p).splitlines():
        m = re.match(r"\s*([A-Z0-9_]*(KEY|TOKEN|SECRET|PASS|PEPPER)[A-Z0-9_]*)\s*=\s*(.*)$", line)
        if m:
            assert m.group(3).strip() in ("", '""', "''"), f".env.example sets a value for {m.group(1)}"


def test_raw_crowd_data_is_gitignored():
    """SEC-15: the raw Google Form export (timestamps, free text) must never be committed."""
    if not _have_git_repo():
        pytest.skip("not a git checkout")
    assert _git("check-ignore", "-q", "--no-index", "data/eval/raw/crowd_responses.csv").returncode == 0


# ------------------------------------------------------------------------------------------- binaries

def test_no_pickles_or_databases_committed():
    bad = []
    for p in committable_files():
        suf = p.suffix.lower()
        if suf in {".pkl", ".pickle", ".joblib", ".pt", ".pth", ".ckpt", ".bin"}:
            bad.append(f"{p.relative_to(ROOT)} (pickle-based format)")
        elif suf in {".sqlite", ".sqlite3", ".db"} or p.name.endswith((".sqlite-wal", ".sqlite-shm")):
            bad.append(f"{p.relative_to(ROOT)} (database: may hold complaints or query vectors)")
    assert not bad, "do not commit: " + ", ".join(bad)


def test_committed_numpy_files_load_without_pickle():
    np = pytest.importorskip("numpy")
    bad = []
    for p in committable_files():
        if p.suffix.lower() not in (".npz", ".npy"):
            continue
        try:
            obj = np.load(p, allow_pickle=False)
            arrays = [obj[k] for k in obj.files] if hasattr(obj, "files") else [obj]
            for a in arrays:
                if a.dtype == object:
                    bad.append(f"{p.relative_to(ROOT)} (object array)")
        except ValueError as e:
            bad.append(f"{p.relative_to(ROOT)} ({str(e)[:80]})")
    assert not bad, "numpy files that need pickle: " + ", ".join(bad)


# ------------------------------------------------------------------------------------------- code patterns

def _code_files(dirs=("src", "scripts", "evaluation"), suffixes=(".py",)) -> list[Path]:
    out = []
    for d in dirs:
        base = ROOT / d
        if base.is_dir():
            out += [p for p in base.rglob("*") if p.is_file() and p.suffix in suffixes and "__pycache__" not in p.parts]
    return out


DANGEROUS_PY = {
    "yaml.load without SafeLoader": re.compile(r"\byaml\.(unsafe_load|full_load|load_all|load)\((?![^)]*SafeLoader)"),
    "np.load(allow_pickle=True)": re.compile(r"allow_pickle\s*=\s*True"),
    "pickle/joblib/dill load": re.compile(r"\b(pickle|cPickle|joblib|dill|cloudpickle)\.loads?\("),
    "torch.load without weights_only=True": re.compile(r"\btorch\.load\((?![^)]*weights_only\s*=\s*True)"),
    "TLS verification disabled": re.compile(r"\bverify\s*=\s*False"),
    "shell=True": re.compile(r"\bshell\s*=\s*True"),
    "os.system/os.popen": re.compile(r"\bos\.(system|popen)\("),
    "eval/exec builtin": re.compile(r"(?<![\w.])(eval|exec)\("),
    "uvicorn reload/debug in code": re.compile(r"\bdebug\s*=\s*True"),
}


def test_no_dangerous_python_patterns():
    hits = []
    for p in _code_files():
        for ln, line in enumerate(_read(p).splitlines(), 1):
            s = line.strip()
            if s.startswith("#") or "sec-ok" in s:
                continue
            for name, rx in DANGEROUS_PY.items():
                if rx.search(line):
                    hits.append(f"{p.relative_to(ROOT)}:{ln} [{name}]")
    assert not hits, "dangerous patterns:\n" + "\n".join(hits)


def test_trust_remote_code_is_pinned_to_a_revision():
    """Every file that enables trust_remote_code must also pin `revision=` (SEC-07)."""
    bad = []
    files = _code_files(dirs=("src", "scripts", "evaluation", "extra", "space", "deploy"))
    files += [p for p in ROOT.glob("*.py") if p.is_file()]
    for p in files:
        txt = _read(p)
        if re.search(r"trust_remote_code\s*=\s*True", txt) and not re.search(r"\brevision\s*=", txt):
            bad.append(str(p.relative_to(ROOT)))
    assert not bad, "trust_remote_code=True without a pinned revision in: " + ", ".join(bad)


HTTP_CLIENT_IMPORT = re.compile(
    r"^\s*(import|from)\s+(httpx|requests|urllib3|aiohttp|http\.client|urllib\.request|socket|websocket|websockets|"
    r"openai|anthropic|cohere|google\.generativeai|sentence_transformers|transformers|torch)\b", re.M)


# Reviewed exceptions: network use that is NOT a model call. Keep this list short and justified.
NETWORK_ALLOWLIST = {
    # downloads the public IN22-Conv dataset rows from datasets-server.huggingface.co (data, not a model);
    # build-time only, never imported by the app server
    "evaluation/in22.py": "httpx",
}


def test_no_http_or_model_clients_outside_embed_package():
    """Only src/sahi/embed may talk to a model endpoint (rules: no hidden model calls)."""
    bad = []
    embed_dir = ROOT / "src" / "sahi" / "embed"
    for p in _code_files(dirs=("src", "evaluation")):
        if embed_dir in p.parents:
            continue
        rel = str(p.relative_to(ROOT))
        allowed = NETWORK_ALLOWLIST.get(rel)
        for m in HTTP_CLIENT_IMPORT.finditer(_read(p)):
            if allowed and m.group(2) == allowed:
                continue
            bad.append(f"{rel}: {m.group(0).strip()}")
    assert not bad, "network/model client imported outside sahi.embed:\n" + "\n".join(bad)


def test_no_rerank_or_score_endpoint_urls():
    rx = re.compile(r"""["'][^"'\n]*/(rerank|score)(\b|["'/?])""")
    bad = []
    for p in _code_files(dirs=("src", "scripts", "evaluation"), suffixes=(".py", ".js", ".html")):
        if p.name == "audit_rules.py":      # the rules scanner itself contains these patterns
            continue
        for ln, line in enumerate(_read(p).splitlines(), 1):
            if "audit: allow" in line:
                continue
            if rx.search(line):
                bad.append(f"{p.relative_to(ROOT)}:{ln}")
    assert not bad, "forbidden endpoint string: " + ", ".join(bad)


# ------------------------------------------------------------------------------------------- front end

FRONT_DIRS = ("src/sahi/app/static", "src/sahi/app/templates")
JS_SINKS = re.compile(r"\.(innerHTML|outerHTML)\s*\+?=|insertAdjacentHTML\s*\(|document\.write(ln)?\s*\(|"
                      r"(?<![\w.])eval\s*\(|new\s+Function\s*\(|set(Timeout|Interval)\s*\(\s*['\"`]")
EMPTY_ASSIGN = re.compile(r"\.(innerHTML|outerHTML)\s*=\s*(''|\"\"|``)\s*;?\s*$")
EXTERNAL_CALL = re.compile(r"""(fetch|sendBeacon|WebSocket|EventSource|open)\s*\(\s*[`'"]\s*(https?:)?//""")
EXTERNAL_ASSET = re.compile(r"""<(script|link|img|iframe|source|audio|video)\b[^>]*\b(src|href)\s*=\s*["']\s*(https?:)?//""", re.I)
SPEECH = re.compile(r"\b(webkit)?SpeechRecognition\b|\bspeechSynthesis\b")


def _front_files() -> list[Path]:
    return _code_files(dirs=FRONT_DIRS, suffixes=(".js", ".mjs", ".html", ".htm"))


def test_front_end_has_no_html_injection_sinks():
    """User data must be rendered with textContent / createElement (contract section 7, SEC-09).

    A line may opt out with a `sec-ok` comment after security review (e.g. a constant template).
    """
    files = _front_files()
    if not files:
        pytest.skip("no front-end files yet")
    bad = []
    for p in files:
        for ln, line in enumerate(_read(p).splitlines(), 1):
            if "sec-ok" in line or EMPTY_ASSIGN.search(line.strip()):
                continue
            if JS_SINKS.search(line):
                bad.append(f"{p.relative_to(ROOT)}:{ln}: {line.strip()[:100]}")
    assert not bad, "HTML injection sinks:\n" + "\n".join(bad)


def test_front_end_calls_no_external_origin_and_no_speech_api():
    files = _front_files()
    if not files:
        pytest.skip("no front-end files yet")
    bad = []
    for p in files:
        for ln, line in enumerate(_read(p).splitlines(), 1):
            if EXTERNAL_CALL.search(line):
                bad.append(f"{p.relative_to(ROOT)}:{ln} external network call")
            if EXTERNAL_ASSET.search(line):
                bad.append(f"{p.relative_to(ROOT)}:{ln} external asset (CDN)")
            if SPEECH.search(line):
                bad.append(f"{p.relative_to(ROOT)}:{ln} speech API (forbidden model)")
    assert not bad, "\n".join(bad)


def test_front_end_never_stores_complaint_text_in_browser_storage():
    """SEC-13.4: only small preferences (language) may go to localStorage/sessionStorage."""
    files = _front_files()
    if not files:
        pytest.skip("no front-end files yet")
    rx = re.compile(r"(localStorage|sessionStorage)\.setItem\(\s*['\"`]([^'\"`]+)")
    bad = []
    for p in files:
        for ln, line in enumerate(_read(p).splitlines(), 1):
            m = rx.search(line)
            if m and re.search(r"text|complaint|desc|story|draft|body|ref|phone|name", m.group(2), re.I):
                bad.append(f"{p.relative_to(ROOT)}:{ln} stores {m.group(2)!r}")
    assert not bad, "complaint data in browser storage:\n" + "\n".join(bad)
