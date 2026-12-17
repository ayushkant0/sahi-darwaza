"""Security tests for the embedding client (owner: security reviewer; module owner: runtime).

Complements tests/test_embed_http.py (which already covers key scrubbing, budget counting, no retries
and the /rerank,/score refusal). Everything here talks only to stub servers on 127.0.0.1 with a fake
key; nothing leaves the machine and no API budget is spent (budget files live in tmp_path).
"""
from __future__ import annotations

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

embed = pytest.importorskip("sahi.embed", reason="sahi.embed not written yet")

FAKE_KEY = "sk-test-SECURITY-fixture-not-a-real-key-42"
PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    # never route the fake key through a proxy, never read the real .env
    for v in PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("SAHI_ROOT", str(tmp_path))
    monkeypatch.setenv("PARAM_API_KEY", FAKE_KEY)
    monkeypatch.delenv("SAHI_ALLOW_API", raising=False)


@pytest.fixture
def paths(tmp_path):
    return {"cache_path": str(tmp_path / "c.sqlite"), "log_path": str(tmp_path / "calls.jsonl"),
            "budget_path": str(tmp_path / "budget.json")}


class Stub:
    """Tiny HTTP server: records requests; behaviour chosen per test."""

    def __init__(self, mode: str, redirect_to: str | None = None):
        self.requests: list[dict] = []
        stub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                stub.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if mode == "redirect":
                    self.send_response(307)
                    self.send_header("Location", redirect_to)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if mode == "echo422":
                    payload = json.dumps({"detail": [{"msg": "bad", "input": json.loads(body or b"{}")}]},
                                         ensure_ascii=False).encode("utf-8")
                    self.send_response(422)
                else:
                    payload = b"{}"
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.t.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_redirect_is_not_followed_so_bearer_is_not_forwarded(paths, monkeypatch):
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    monkeypatch.setenv("SAHI_API_BUDGET", "3")
    attacker = Stub("ok")
    try:
        front = Stub("redirect", redirect_to=attacker.base + "/embeddings")
        try:
            c = embed.get_client("api", base_url=front.base, **paths)
            with pytest.raises(Exception) as ei:
                c.embed(["redirect test"], purpose="test")
            assert FAKE_KEY not in str(ei.value)
            assert attacker.requests == [], "client followed a redirect and sent the request elsewhere"
        finally:
            front.close()
    finally:
        attacker.close()


def test_api_client_verifies_tls(paths):
    c = embed.get_client("api", base_url="https://127.0.0.1:9/v1", **paths)
    http = getattr(c._backend, "_http", None)
    if http is None:
        pytest.skip("internal httpx client not reachable")
    try:
        ctx = http._transport._pool._ssl_context
    except AttributeError:
        pytest.skip("httpx internals changed; check verify=True manually")
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_budget_reserve_is_atomic_under_threads(tmp_path, monkeypatch):
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    guard = embed.BudgetGuard(tmp_path / "b.json", cap=5)
    ok, refused = [], []
    lock = threading.Lock()

    def worker():
        try:
            n = guard.reserve(1, "test")
            with lock:
                ok.append(n)
        except embed.BudgetExceeded:
            with lock:
                refused.append(1)

    ts = [threading.Thread(target=worker) for _ in range(25)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(ok) == [1, 2, 3, 4, 5] and len(refused) == 20


def test_fake_and_real_vectors_never_share_cache_keys(paths):
    fake = embed.get_client("fake")
    local = embed.get_client("local", base_url="http://127.0.0.1:9/v1", **paths)
    assert fake.key("same text", None) != local.key("same text", None)
    assert fake.key("same text", embed.Q_RETRIEVE) != local.key("same text", embed.Q_RETRIEVE)


ALLOWED_LOG_KEYS = {"ts", "backend", "endpoint", "n_inputs", "instruction", "purpose", "status", "latency_ms",
                    "usage", "dimensions", "error", "model", "attempt"}


def test_call_log_has_no_text_or_header_fields(paths):
    stub = Stub("ok")
    try:
        c = embed.get_client("local", base_url=stub.base, **paths)
        with pytest.raises(Exception):
            c.embed(["मेरा फोन चोरी हो गया"], purpose="test")   # stub returns {} -> bad response
    finally:
        stub.close()
    rows = [json.loads(x) for x in open(paths["log_path"], encoding="utf-8") if x.strip()]
    assert rows, "no call-log entry written"
    for r in rows:
        extra = set(r) - ALLOWED_LOG_KEYS
        assert not extra, f"unexpected call-log fields {extra}"
        assert "मेरा फोन" not in json.dumps(r, ensure_ascii=False)


@pytest.mark.xfail(strict=False, reason="SEC-27: error bodies that echo the input are written to the call log")
def test_error_body_echoing_input_is_not_logged(paths):
    stub = Stub("echo422")
    secret_text = "पड़ोसी ने मेरे भाई को मारा, उसका नाम रमेश"
    try:
        c = embed.get_client("local", base_url=stub.base, **paths)
        with pytest.raises(Exception) as ei:
            c.embed([secret_text], purpose="test")
    finally:
        stub.close()
    raw = open(paths["log_path"], encoding="utf-8").read()
    assert "रमेश" not in raw, "complaint text from the error body reached model_calls.jsonl"
    assert "रमेश" not in str(ei.value)


@pytest.mark.xfail(strict=False, reason="SEC-16.4: api base URL should be https:// except loopback")
def test_api_backend_requires_https_for_remote_hosts(paths):
    with pytest.raises(ValueError):
        embed.get_client("api", base_url="http://api.example.invalid/v1", **paths)
