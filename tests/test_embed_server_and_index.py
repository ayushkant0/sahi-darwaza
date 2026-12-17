"""Tests for scripts/local_embed_server.py (with a stub model, no weights) and scripts/build_index.py."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from sahi.embed import MODEL_ID, cache_key, get_client
from sahi.embed.client import _fake_vector

ROOT = Path(__file__).resolve().parents[1]


def _load_server_module():
    spec = importlib.util.spec_from_file_location("local_embed_server_under_test",
                                                  ROOT / "scripts" / "local_embed_server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class StubTok:
    def __call__(self, texts, truncation=True, max_length=2048):
        return {"input_ids": [[0] * min(max_length, 1 + len(t.split())) for t in texts]}


class StubModel:
    def __init__(self):
        self.calls = []

    def encode(self, texts, tok, instruction=None, max_length=2048, dimensions=None):
        self.calls.append({"n": len(texts), "instruction": instruction, "dimensions": dimensions})
        v = np.stack([_fake_vector((instruction or "") + t) for t in texts])
        return v[:, :dimensions] if dimensions else v


@pytest.fixture
def srv():
    from fastapi.testclient import TestClient
    mod = _load_server_module()
    app = mod.build_app()
    return mod, TestClient(app)


def test_server_loading_then_ok(srv):
    mod, c = srv
    r = c.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "loading"
    r = c.post("/v1/embeddings", json={"model": MODEL_ID, "input": ["x"]})
    assert r.status_code == 503
    mod.S.model, mod.S.tok, mod.S.loaded = StubModel(), StubTok(), True
    r = c.post("/v1/embeddings", json={"model": MODEL_ID, "input": ["दो शब्द", "three words here"],
                                       "instruction": "Retrieve text based on user query."})
    assert r.status_code == 200
    j = r.json()
    assert [d["index"] for d in j["data"]] == [0, 1]
    assert len(j["data"][0]["embedding"]) == 2048
    assert j["usage"]["total_tokens"] == 3 + 4
    assert mod.S.model.calls[-1]["instruction"] == "Retrieve text based on user query."
    r = c.post("/v1/embeddings", json={"input": "single string", "dimensions": 256})
    assert r.status_code == 200 and len(r.json()["data"][0]["embedding"]) == 256
    assert c.get("/health").json()["status"] == "ok"


def test_server_validation(srv):
    mod, c = srv
    mod.S.model, mod.S.tok, mod.S.loaded = StubModel(), StubTok(), True
    assert c.post("/v1/embeddings", json={"input": ["x"] * 33}).status_code == 400
    assert c.post("/v1/embeddings", json={"input": []}).status_code == 400
    assert c.post("/v1/embeddings", json={"input": ["ok", "  "]}).status_code == 400
    assert c.post("/v1/embeddings", json={"model": "some-other-model", "input": ["x"]}).status_code == 400
    assert c.post("/v1/embeddings", json={"input": ["x"], "dimensions": 4096}).status_code == 422
    assert c.post("/v1/embeddings", json={"input": ["x"], "encoding_format": "base64"}).status_code == 400
    # there is no rerank / score endpoint and no docs surface
    for path in ("/v1/rerank", "/v1/score", "/docs", "/openapi.json"):
        assert c.post(path, json={}).status_code in (404, 405)


def test_server_binds_localhost_only():
    mod = _load_server_module()
    assert mod.HOST == "127.0.0.1"
    src = (ROOT / "scripts" / "local_embed_server.py").read_text()
    assert "--host" not in src and "0.0.0.0" not in src


def test_local_client_against_server_app(srv, tmp_path):
    """Full path: sahi.embed local backend -> (ASGI) server -> stub model."""
    mod, c = srv
    mod.S.model, mod.S.tok, mod.S.loaded = StubModel(), StubTok(), True
    client = get_client("local", base_url="http://testserver/v1", cache_path=str(tmp_path / "c.sqlite"),
                        log_path=str(tmp_path / "log.jsonl"))
    client._backend._http = c   # TestClient (httpx-style client) talks to the ASGI app in-process
    v = client.embed([f"text {i}" for i in range(35)], purpose="index")
    assert v.shape == (35, 2048)
    assert [x["n"] for x in mod.S.model.calls] == [32, 3]


def _run(args, env_extra):
    env = {**os.environ, **env_extra}
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "build_index.py"), *args], env=env,
                          capture_output=True, text=True, timeout=120)


def test_build_index_refuses_fake_and_builds_with_allow_fake(tmp_path):
    (tmp_path / "data").mkdir()
    src = tmp_path / "ex.jsonl"
    src.write_text("\n".join(json.dumps({"id": f"e{i}", "text": f"example complaint {i}"}) for i in range(5)) + "\n"
                   + json.dumps({"id": "dup", "text": "example complaint 1"}) + "\n")
    env = {"SAHI_ROOT": str(tmp_path), "SAHI_EMBED_BACKEND": "fake"}
    r = _run(["texts", "--input", str(src), "--name", "t1"], env)
    assert r.returncode != 0 and "FAKE" in (r.stdout + r.stderr)
    r = _run(["--allow-fake", "--dims", "256", "texts", "--input", str(src), "--name", "t1",
              "--instruction", "none", "--instruction", "retrieve"], env)
    assert r.returncode == 0, r.stderr
    z = np.load(tmp_path / "data" / "index" / "t1.npz")
    assert z["vectors"].dtype == np.float16 and z["vectors"].shape == (10, 256)   # 5 unique x 2 instructions
    assert np.allclose(np.linalg.norm(z["vectors"].astype(np.float32), axis=1), 1, atol=2e-3)
    meta = json.loads(str(z["meta"]))
    assert meta["backend"] == "fake" and meta["dims"] == 256 and meta["sources"][0]["sha256"]
    # fake indexes are never imported into the shared cache
    r = _run(["import", str(tmp_path / "data" / "index" / "t1.npz")], env)
    assert r.returncode == 0 and "skip" in r.stdout


def test_import_real_index_seeds_cache(tmp_path):
    texts = ["मेरा फोन चोरी हो गया", "garbage not collected"]
    vecs = np.stack([_fake_vector(t) for t in texts]).astype(np.float16)
    keys = [cache_key(MODEL_ID, None, t) for t in texts]
    idx = tmp_path / "real.npz"
    np.savez_compressed(idx, vectors=vecs, keys=np.array(keys), ids=np.array(["a", "b"]), texts=np.array(texts),
                        instructions=np.array(["", ""]),
                        meta=np.array(json.dumps({"backend": "local", "dims": 2048, "model": MODEL_ID})))
    cache = tmp_path / "cache.sqlite"
    r = _run(["import", str(idx), "--cache", str(cache)], {"SAHI_ROOT": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    # a local client pointing at a dead port is fully served from the seeded cache
    c = get_client("local", base_url="http://127.0.0.1:9/v1", cache_path=str(cache),
                   log_path=str(tmp_path / "l.jsonl"))
    v, info = c.embed_with_info(texts)
    assert info["requests"] == 0 and info["cache_hits"] == 2
    assert np.allclose(v, vecs.astype(np.float32), atol=1e-3)
