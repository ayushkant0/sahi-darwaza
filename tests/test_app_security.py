"""Security headers, CSRF origin check, rate limit, body cap, desk PIN, static asset rules."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from sahi.app.mock import MockEngine, MockStore
from sahi.app.server import create_app

STATIC = Path(__file__).resolve().parents[1] / "src/sahi/app/static"


def mk(tmp_path, **kw):
    return TestClient(create_app(engine=MockEngine(), store=MockStore(), runtime_dir=tmp_path, **kw))


def test_security_headers(tmp_path):
    c = mk(tmp_path)
    for path in ["/", "/api/health", "/static/css/app.css", "/api/nope"]:
        h = c.get(path).headers
        csp = h["content-security-policy"]
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
        assert h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "no-referrer"
        assert "microphone=()" in h["permissions-policy"]
        assert "access-control-allow-origin" not in h
    assert c.get("/api/health").headers["cache-control"] == "no-store"


def test_cross_origin_post_refused(tmp_path):
    c = mk(tmp_path)
    r = c.post("/api/analyze", json={"text": "hello there"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert c.post("/api/analyze", json={"text": "hello there"}, headers={"origin": "http://testserver"}).status_code == 200
    r = c.options("/api/analyze", headers={"origin": "https://evil.example", "access-control-request-method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_body_cap(tmp_path):
    c = mk(tmp_path)
    r = c.post("/api/analyze", content=b"{" + b" " * 70_000 + b"}", headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_rate_limit(tmp_path):
    c = mk(tmp_path, rate_limits={"analyze": (3, 60.0)})
    codes = [c.post("/api/analyze", json={"text": "salary not paid for two months"}).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_desk_pin(tmp_path):
    c = mk(tmp_path, desk_pin="4321")
    for p in ["/api/inbox", "/api/campaigns", "/api/radar", "/api/complaint/C00001"]:
        assert c.get(p).status_code == 401
    assert c.post("/api/status", json={"complaint_id": "C00001", "status": "assigned"}).status_code == 401
    assert c.post("/api/desk/login", json={"pin": "0000"}).status_code == 401
    r = c.post("/api/desk/login", json={"pin": "4321"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/inbox").status_code == 200
    # citizen endpoints stay open
    assert mk(tmp_path, desk_pin="4321").post("/api/analyze", json={"text": "my salary is not paid"}).status_code == 200


def test_sensitive_rows_hide_text(tmp_path):
    c = mk(tmp_path)
    for row in c.get("/api/inbox").json()["items"]:
        if row["badges"]["sensitive"]:
            assert row["snippet"] == ""


def test_static_assets_have_no_forbidden_things():
    js = "\n".join(p.read_text(encoding="utf-8") for p in (STATIC / "js").glob("*.js"))
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    assert "eval(" not in js and "new Function" not in js
    assert not re.search(r"SpeechRecognition|getUserMedia|MediaRecorder", js)  # no voice input (event rule)
    assert not re.search(r"/v1/(rerank|score)", js)
    css = (STATIC / "css/app.css").read_text(encoding="utf-8")
    assert "@import" not in css and "url(http" not in css and "@font-face" not in css
    tpl = Path(__file__).resolve().parents[1] / "src/sahi/app/templates"
    html = "\n".join(p.read_text(encoding="utf-8") for p in tpl.glob("*.html"))
    assert not re.search(r"<script(?![^>]*\b(src|type=\"application/json\"))", html)
    assert " style=" not in html and " on" + "click=" not in html


def test_ui_strings_complete():
    import yaml
    root = Path(__file__).resolve().parents[1]
    ui = yaml.safe_load((root / "data/packs/core/ui_strings.yaml").read_text(encoding="utf-8"))
    used = set()
    for p in (root / "src/sahi/app/templates").glob("*.html"):
        used |= set(re.findall(r"\{\{t:([A-Za-z0-9_.\-]+)\}\}", p.read_text(encoding="utf-8")))
    for p in (STATIC / "js").glob("*.js"):
        used |= {k for k in re.findall(r"\b[tT]\('([A-Za-z0-9_.]+)'", p.read_text(encoding="utf-8")) if not k.endswith(".")}
    missing = sorted(k for k in used if k not in ui)
    assert not missing, missing
    for k, v in ui.items():
        if k != "meta":
            assert v.get("en") and v.get("hi"), k
