"""Unit tests for sahi.embed with the fake backend (no network, no model)."""
import multiprocessing as mp
import os

import numpy as np
import pytest

from sahi.embed import (DIM, MODEL_ID, Q_RETRIEVE, SqliteCache, cache_key, get_client, normalize_for_key,
                        truncate)
from sahi.embed.client import FAKE_MODEL_TAG


@pytest.fixture
def fake():
    return get_client("fake")


def test_contract_surface(fake):
    assert fake.backend == "fake"
    assert fake.model_id == MODEL_ID == "param2-embedding"
    assert Q_RETRIEVE == "Retrieve text based on user query."
    assert DIM == 2048


def test_shape_norm_order_determinism(fake):
    texts = ["mera paisa kat gaya", "मेरा फ़ोन चोरी हो गया", "garbage not collected", "ᱡᱚᱦᱟᱨ"]
    v = fake.embed(texts, purpose="test")
    assert v.shape == (4, 2048) and v.dtype == np.float32
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
    v2 = get_client("fake").embed(list(reversed(texts)))
    assert np.allclose(v, v2[::-1], atol=1e-6)


def test_empty_list_and_bad_inputs(fake):
    assert fake.embed([]).shape == (0, 2048)
    with pytest.raises(TypeError):
        fake.embed("a single string")
    with pytest.raises(TypeError):
        fake.embed(["ok", 3])
    with pytest.raises(ValueError):
        fake.embed(["ok", "   \n "])


def test_cache_hits_and_dedupe(fake):
    v1, info1 = fake.embed_with_info(["a b c", "a  b   c", "x y z", "a b c"])
    assert info1 == {"requests": 1, "cache_hits": 0, "misses": 2}
    assert np.allclose(v1[0], v1[1]) and np.allclose(v1[0], v1[3])
    v2, info2 = fake.embed_with_info(["x y z", "a b c"])
    assert info2["requests"] == 0 and info2["cache_hits"] == 2
    assert np.allclose(v2[0], v1[2])


def test_instruction_changes_key_not_fake_vector(fake):
    assert fake.key("hello") != fake.key("hello", Q_RETRIEVE)
    _, info = fake.embed_with_info(["hello"], instruction=Q_RETRIEVE)
    _, info2 = fake.embed_with_info(["hello"])
    assert info["misses"] == 1 and info2["misses"] == 1


def test_batching_of_misses():
    c = get_client("fake", batch_size=32)
    texts = [f"complaint number {i}" for i in range(70)]
    _, info = c.embed_with_info(texts)
    assert info["requests"] == 3 and info["misses"] == 70
    assert c.plan(texts) == {"texts": 70, "unique": 70, "cached": 70, "misses": 0, "requests": 0}


def test_normalised_key():
    a = "निमस्ते   दुनिया\n"
    assert normalize_for_key(a) == normalize_for_key("निमस्ते दुनिया")
    assert cache_key(MODEL_ID, None, "x") != cache_key(FAKE_MODEL_TAG, None, "x")
    # NFC: decomposed vs composed forms share a key
    assert cache_key(MODEL_ID, None, "é") == cache_key(MODEL_ID, None, "é")


def test_truncate():
    v = get_client("fake").embed(["the first fairly long complaint about a stolen phone",
                                 "the second complaint about unpaid wages for two months"])
    t = truncate(v, 256)
    assert t.shape == (2, 256)
    assert np.allclose(np.linalg.norm(t, axis=1), 1.0, atol=1e-5)
    assert np.allclose(t[0], v[0, :256] / np.linalg.norm(v[0, :256]), atol=1e-6)
    assert truncate(v[0], 512).shape == (512,)
    with pytest.raises(ValueError):
        truncate(v, 0)
    with pytest.raises(ValueError):
        truncate(v, 4096)


def test_sqlite_cache_persists_float16(tmp_path):
    p = tmp_path / "c.sqlite"
    c1 = get_client("fake", cache_path=str(p))
    v1 = c1.embed(["persist me", "and me"])
    c1.close()
    c2 = get_client("fake", cache_path=str(p))
    v2, info = c2.embed_with_info(["persist me", "and me"])
    assert info["requests"] == 0 and info["cache_hits"] == 2
    assert np.array_equal(v1, v2)        # identical whether fresh or cached (float16 round-trip)
    st = c2.cache.stats()
    assert st["rows"] == 2 and st["groups"][0]["model"] == FAKE_MODEL_TAG
    import sqlite3
    con = sqlite3.connect(p)
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    cols = [r[1] for r in con.execute("PRAGMA table_info(emb)")]
    assert "text" not in cols            # never stores complaint text
    blob = con.execute("SELECT vec FROM emb LIMIT 1").fetchone()[0]
    assert len(blob) == 2048 * 2


def _worker(path, start, q):
    c = get_client("fake", cache_path=path)
    v = c.embed([f"shared text {i}" for i in range(start, start + 60)])
    q.put(v.shape[0])


def test_sqlite_cache_multi_process(tmp_path):
    p = str(tmp_path / "mp.sqlite")
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=_worker, args=(p, s, q)) for s in (0, 20, 40, 0)]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(60)
        assert pr.exitcode == 0
    assert sorted(q.get() for _ in procs) == [60, 60, 60, 60]
    assert SqliteCache(p).stats()["rows"] == 100


def test_fake_default_does_not_touch_shared_files(tmp_path, monkeypatch):
    monkeypatch.setenv("SAHI_ROOT", str(tmp_path))
    c = get_client("fake")
    c.embed(["no files please"])
    assert not (tmp_path / "data").exists()


def test_backend_from_env(monkeypatch):
    monkeypatch.setenv("SAHI_EMBED_BACKEND", "fake")
    assert get_client().backend == "fake"
    monkeypatch.setenv("SAHI_EMBED_BACKEND", "bogus")
    with pytest.raises(ValueError):
        get_client()


def test_similar_texts_closer_than_unrelated(fake):
    v = fake.embed(["my phone was stolen", "my phone got stolen", "the water supply is dirty"])
    assert v[0] @ v[1] > v[0] @ v[2]
