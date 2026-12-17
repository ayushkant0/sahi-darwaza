"""Linking tests (fake backend): store privacy, repeats -> escalation, hub guard, campaigns on the seed, radar shape."""
import importlib.util
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("SAHI_EMBED_BACKEND", "fake")
ROOT = Path(__file__).resolve().parents[1]

from sahi.linking import (ComplaintStore, find_duplicates, find_repeats, link_campaigns, load_config,  # noqa: E402
                          radar)
from sahi.linking.keys import stop_reason  # noqa: E402

NOW = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)


def _vec(seed, base=None, noise=0.0):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=2048) if base is None else base + noise * rng.normal(size=2048)
    return (v / np.linalg.norm(v)).astype(np.float32)


def _res(door, abstain=False):
    return {"doors": [{"door_id": door, "score": 0.8, "confidence": "high"}], "abstain": abstain, "lang": {"lang": "hi"}}


@pytest.fixture
def store(tmp_path):
    s = ComplaintStore(tmp_path / "c.sqlite", config=load_config("fake"), salt="test-salt")
    yield s
    s.close()


def test_store_hashes_ref_and_masks(store, tmp_path):
    cid = store.add("Mera number 9876543210 hai, paise kat gaye ₹4,999", _res("cyber_financial_fraud"), _vec(1),
                    complainant_ref="+91 98765 43210", location="Pune 411001", ts=NOW)
    c = store.get(cid)
    assert c.complainant_hash and "9876543210" not in c.complainant_hash
    assert c.complainant_hash == store.hash_ref("9876543210")          # phone forms normalise to one hash
    assert "9876543210" not in c.text_masked
    assert c.state == "Maharashtra" and c.status == "new"
    raw = (tmp_path / "c.sqlite").read_bytes()
    assert b"+91 98765 43210" not in raw
    with pytest.raises(ValueError):
        store.add("x", None, None, status="bogus")
    store.override(cid, "banking_ombudsman", by="officer1")
    assert store.get(cid).door == "banking_ombudsman" and store.get(cid).door_original == "cyber_financial_fraud"
    assert [h["kind"] for h in store.history(cid)] == ["add", "override"]


def test_repeat_chain_escalates(store):
    base = _vec(7)
    ids = []
    for k in range(4):
        ids.append(store.add(f"streetlight kharab hai {k}", _res("municipal_civic"), _vec(100 + k, base, 0.02),
                             complainant_ref="DEMO-1", ts=NOW - timedelta(days=20 - 5 * k)))
    store.add("unrelated", _res("consumer"), _vec(999), complainant_ref="DEMO-1", ts=NOW)   # same person, other issue
    store.add("someone else", _res("municipal_civic"), _vec(101, base, 0.02), complainant_ref="DEMO-2", ts=NOW)
    r = find_repeats(store, ids[-1], now=NOW)
    assert r.count == 4 and len(r) == 3 and r.recommendation == "escalate"
    assert r.days_open == pytest.approx(20, abs=0.1)
    r1 = find_repeats(store, ids[0], now=NOW - timedelta(days=19))
    assert r1.count == 4
    store.set_status(ids[-1], "resolved")
    assert find_repeats(store, ids[-1], now=NOW).recommendation == "none"


def test_two_complaints_follow_up_then_days_escalate(store):
    base = _vec(3)
    a = store.add("pension nahi aayi", _res("govt_services_grievance"), _vec(4, base, 0.02), complainant_ref="P", ts=NOW - timedelta(days=3))
    b = store.add("pension ab bhi nahi", _res("govt_services_grievance"), _vec(5, base, 0.02), complainant_ref="P", ts=NOW)
    assert find_repeats(store, b, now=NOW).recommendation == "follow_up"
    assert find_repeats(store, b, now=NOW + timedelta(days=12)).recommendation == "escalate"


def test_duplicates_need_place_and_window(store):
    base = _vec(11)
    a = store.add("truck ne bike ko takkar maari Chakan", _res("road_accident_traffic"), _vec(12, base, 0.02),
                  complainant_ref="W1", location="Chakan, Pune", ts=NOW)
    b = store.add("Chakan highway hit and run", _res("road_accident_traffic"), _vec(13, base, 0.02),
                  complainant_ref="W2", location="Chakan", ts=NOW + timedelta(hours=3))
    c = store.add("hit and run", _res("road_accident_traffic"), _vec(14, base, 0.02),
                  complainant_ref="W3", location="Sitabuldi, Nagpur", ts=NOW + timedelta(hours=2))
    d = store.add("hit and run Chakan", _res("road_accident_traffic"), _vec(15, base, 0.02),
                  complainant_ref="W4", location="Chakan", ts=NOW + timedelta(days=5))
    ids = {h.complaint_id for h in find_duplicates(store, a)}
    assert b in ids and c not in ids and d not in ids


def test_hub_guard_blocks_common_numbers(store):
    doors = ["banking_ombudsman", "consumer", "insurance", "telecom_spam", "cyber_financial_fraud", "govt_services_grievance"]
    for i in range(18):   # one customer-care line quoted in unrelated complaints across many doors
        store.add(f"Complaint {i}: called customer care 70000 00100, also 1930 and cybercrime.gov.in", _res(doors[i % 6]),
                  _vec(200 + i), complainant_ref=f"H{i}", ts=NOW - timedelta(days=i))
    camps = link_campaigns(store)
    assert len(camps) == 0
    assert "phone:+917000000100" in camps.hub_keys
    assert stop_reason("phone:1930") and stop_reason("domain:cybercrime.gov.in") and stop_reason("phone:+919999999999")
    assert stop_reason("phone:+919000041101") is None


def test_df_cap(store):
    cfg = load_config("fake", hub_df_cap_min=5, hub_df_cap_frac=0.1, hub_check_min_df=999)
    for i in range(8):
        store.add(f"loan app 90000 77777 call {i}", _res("cyber_harassment_extortion"), _vec(300 + i),
                  complainant_ref=f"D{i}", ts=NOW)
    for i in range(30):
        store.add(f"filler {i}", _res("consumer"), _vec(400 + i), complainant_ref=f"F{i}", ts=NOW)
    assert len(link_campaigns(store)) == 1
    assert len(link_campaigns(store, config=cfg)) == 0


def _seed_module():
    spec = importlib.util.spec_from_file_location("seed_demo", ROOT / "scripts/seed_demo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    from sahi.embed import get_client
    from sahi.linking import embed_for_linking
    m = _seed_module()
    items = m.build(random.Random(2026))
    assert 350 <= len(items) <= 600 and all(i["synthetic"] for i in items)
    path = tmp_path_factory.mktemp("seed") / "s.sqlite"
    s = ComplaintStore(path, config=load_config("fake"), salt="t")
    vecs = embed_for_linking(get_client(), [i["text"] for i in items])
    for it, v in zip(items, vecs):
        s.add(it["text"], m._gold_result(it), v, complainant_ref=it["complainant_ref"], location=it["location"],
              ts=NOW - timedelta(hours=it["age_hours"]), status=it["status"], cid=it["id"], synthetic=True,
              lang=it["lang"], meta={"gold": it["gold"]})
    yield s, items
    s.close()


def test_seed_is_safe_and_labelled():
    items = [json.loads(l) for l in (ROOT / "data/demo/seed_complaints.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(i["synthetic"] is True and i["source"] == "ai-drafted" for i in items)
    blob = " ".join(i["text"] for i in items)
    for banned in ("QuickRupee", "90000 12345", "9000012345", "refundhelp@okaxis"):
        assert banned not in blob
    assert len({i["lang"] for i in items}) >= 14


def test_campaigns_recovered_on_seed(seeded):
    from sahi.linking.metrics import evaluate
    s, _ = seeded
    r = evaluate(s)
    assert r["campaigns"]["purity"] >= 0.95
    assert r["campaigns"]["completeness"] >= 0.8
    assert r["hub_guard"]["hub_complaints_wrongly_merged"] == 0
    assert "phone:+917000000100" in r["hub_guard"]["hub_keys"]
    assert r["repeats"]["precision"] >= 0.95 and r["repeats"]["escalate_recommended"] >= 8


def test_radar_shape(seeded):
    s, _ = seeded
    r = radar(s, weeks=8, now=NOW)
    assert len(r["week_starts"]) == 8 and len(r["weekly_total"]) == 8
    assert all(len(v) == 8 for v in r["doors"].values())
    assert sum(r["weekly_total"]) == r["totals"]["in_window"]
    assert "cyber_financial_fraud" in [x["door"] for x in r["rising"]]
    assert r["campaigns"]["count"] >= 5 and r["repeats"] and r["repeats"][0]["count"] >= 3
    assert set(r["languages"]["all"]) >= {"hi", "en", "ta", "bn"}
    json.dumps(r)   # JSON-serialisable for /api/radar
