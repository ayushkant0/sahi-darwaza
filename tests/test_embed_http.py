"""HTTP-path tests for the local and api backends against a tiny in-process fake server (no real network)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from sahi.embed import ApiNotAllowed, BudgetExceeded, EmbedError, get_client
from sahi.embed.budget import read_call_log
from sahi.embed.client import HttpBackend, _fake_vector

SECRET = "sk-test-SECRET-do-not-leak-123"


class FakeServer:
    def __init__(self):
        self.requests: list[dict] = []
        self.mode = "ok"          # ok | 500 | badjson | wrongcount
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if outer.mode == "500":
                    self._send(500, {"error": f"boom {SECRET}"})
                    return
                if outer.mode == "badjson":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b"not json")
                    return
                inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
                if outer.mode == "wrongcount":
                    inputs = inputs[:-1]
                data = [{"object": "embedding", "index": i, "embedding": (_fake_vector(t) * 3.0).tolist()}
                        for i, t in enumerate(inputs)]
                data.reverse()        # client must sort by index
                self._send(200, {"object": "list", "data": data, "model": "param2-embedding",
                                 "usage": {"prompt_tokens": 7 * len(inputs), "total_tokens": 7 * len(inputs)}},
                           extra={"X-Request-Id": "req-1", "Set-Cookie": "sess=abc"})

            def _send(self, code, obj, extra=None):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.t.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.close()


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setenv("SAHI_ROOT", str(tmp_path))       # no .env, no shared files
    monkeypatch.delenv("SAHI_ALLOW_API", raising=False)
    monkeypatch.delenv("SAHI_API_BUDGET", raising=False)
    return {"cache_path": str(tmp_path / "c.sqlite"), "log_path": str(tmp_path / "calls.jsonl"),
            "budget_path": str(tmp_path / "budget.json")}


def test_local_http_path_batching_cache_and_log(server, paths):
    c = get_client("local", base_url=server.base, cache_path=paths["cache_path"], log_path=paths["log_path"])
    texts = [f"शिकायत {i}" for i in range(40)]
    v = c.embed(texts, purpose="index")
    assert v.shape == (40, 2048)
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
    assert np.allclose(v[5], _fake_vector(texts[5]), atol=2e-3)      # order preserved despite reversed data
    assert [len(r["body"]["input"]) for r in server.requests] == [32, 8]
    r0 = server.requests[0]
    assert r0["path"] == "/v1/embeddings"
    assert r0["body"]["model"] == "param2-embedding"
    assert "instruction" not in r0["body"]                          # omitted when None
    assert "Authorization" not in r0["headers"]
    # cached now: no new requests
    c.embed(texts[:10] + ["नया"], instruction=None, purpose="query")
    assert len(server.requests) == 3 and server.requests[2]["body"]["input"] == ["नया"]
    c.embed(["with instruction"], instruction="Retrieve text based on user query.", purpose="query")
    assert server.requests[3]["body"]["instruction"] == "Retrieve text based on user query."
    log = read_call_log(paths["log_path"])
    assert len(log) == 4
    for e in log:
        for k in ("ts", "backend", "endpoint", "n_inputs", "instruction", "purpose", "status", "latency_ms", "usage"):
            assert k in e
        assert e["backend"] == "local" and e["endpoint"] == "/v1/embeddings" and e["status"] == 200
    assert log[0]["n_inputs"] == 32 and log[0]["usage"]["total_tokens"] == 224


def test_original_text_is_sent_not_normalised(server, paths):
    c = get_client("local", base_url=server.base, cache_path=paths["cache_path"], log_path=paths["log_path"])
    c.embed(["  spaced   out\ttext "])
    assert server.requests[0]["body"]["input"] == ["  spaced   out\ttext "]


def test_api_refused_without_allow(server, paths, monkeypatch):
    monkeypatch.setenv("PARAM_API_KEY", SECRET)
    c = get_client("api", base_url=server.base, **paths)
    with pytest.raises(ApiNotAllowed):
        c.embed(["x"])
    assert isinstance(ApiNotAllowed("x"), BudgetExceeded)
    assert server.requests == []


def test_allow_api_in_dotenv_is_ignored(server, paths, tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(f"SAHI_ALLOW_API=1\nPARAM_API_KEY={SECRET}\n")
    c = get_client("api", base_url=server.base, **paths)
    with pytest.raises(ApiNotAllowed):
        c.embed(["x"])
    assert server.requests == []


def test_api_auth_budget_counting_and_cap(server, paths, monkeypatch):
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    monkeypatch.setenv("SAHI_API_BUDGET", "2")
    monkeypatch.setenv("PARAM_API_KEY", SECRET)
    c = get_client("api", base_url=server.base, **paths)
    assert SECRET not in repr(c) and SECRET not in repr(c._backend)
    c.embed(["first"], purpose="eval")
    assert server.requests[0]["headers"]["Authorization"] == f"Bearer {SECRET}"
    c.embed(["first"])                                   # cache hit: no budget spent
    c.embed(["second"])
    with pytest.raises(BudgetExceeded):
        c.embed(["third"])
    assert len(server.requests) == 2
    st = json.load(open(paths["budget_path"]))
    assert st["used"] == 2 and st["inputs_sent"] == 2 and st["usage_totals"]["total_tokens"] == 14
    assert [a["status"] for a in st["attempts"]] == [200, 200]
    raw_log = open(paths["log_path"]).read()
    assert SECRET not in raw_log and SECRET not in json.dumps(st)


def test_api_never_retries_and_counts_failures(server, paths, monkeypatch):
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    monkeypatch.setenv("PARAM_API_KEY", SECRET)
    server.mode = "500"
    c = get_client("api", base_url=server.base, **paths)
    with pytest.raises(EmbedError) as ei:
        c.embed(["x"])
    assert ei.value.status == 500
    assert SECRET not in str(ei.value)                  # body echo scrubbed
    assert len(server.requests) == 1                    # no retry
    st = json.load(open(paths["budget_path"]))
    assert st["used"] == 1 and st["attempts"][0]["status"] == 500
    log = read_call_log(paths["log_path"])
    assert log[0]["status"] == 500 and SECRET not in json.dumps(log)


def test_api_connection_refused_counts_once(paths, monkeypatch):
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    c = get_client("api", base_url=f"http://127.0.0.1:{port}/v1", **paths)
    with pytest.raises(EmbedError):
        c.embed(["x"])
    st = json.load(open(paths["budget_path"]))
    assert st["used"] == 1 and st["attempts"][0]["status"] == "connect_error"


def test_corrupt_budget_file_refuses(server, paths, monkeypatch):
    monkeypatch.setenv("SAHI_ALLOW_API", "1")
    open(paths["budget_path"], "w").write("{oops")
    c = get_client("api", base_url=server.base, **paths)
    with pytest.raises(BudgetExceeded):
        c.embed(["x"])
    assert server.requests == []


@pytest.mark.parametrize("mode", ["badjson", "wrongcount"])
def test_bad_responses_raise_and_do_not_cache(server, paths, mode):
    server.mode = mode
    c = get_client("local", base_url=server.base, cache_path=paths["cache_path"], log_path=paths["log_path"])
    with pytest.raises(EmbedError):
        c.embed(["a", "b"])
    assert c.cache.stats()["rows"] == 0


def test_refuses_rerank_and_score_endpoints():
    for base in ("http://127.0.0.1:1/v1/rerank", "http://127.0.0.1:1/v1/score", "http://h/score/v1"):
        with pytest.raises(ValueError):
            HttpBackend("local", base)


def test_request_uncached_returns_headers_without_cookies(server, paths):
    c = get_client("local", base_url=server.base, cache_path=paths["cache_path"], log_path=paths["log_path"])
    v, meta = c.request_uncached(["probe"], purpose="parity")
    assert v.shape == (1, 2048) and meta["status"] == 200
    assert meta["headers"].get("X-Request-Id") == "req-1" or meta["headers"].get("x-request-id") == "req-1"
    assert not any("cookie" in k.lower() for k in meta["headers"])
    assert c.cache.stats()["rows"] == 0                 # bypasses the cache
