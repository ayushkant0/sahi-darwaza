"""App API tests with the MOCK engine and MOCK store (no model, no network)."""
import pytest
from fastapi.testclient import TestClient

from sahi.app.mock import MockEngine, MockStore
from sahi.app.server import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(engine=MockEngine(), store=MockStore(), runtime_dir=tmp_path)
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path", ["/", "/assist", "/desk", "/radar", "/ivr", "/about", "/?ui=hi", "/about?ui=en"])
def test_pages_render(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert len(r.content) < 200_000
    body = r.text
    assert "<script>" not in body  # no inline executable scripts
    assert "{{" not in body  # all template tokens resolved
    assert "http://" not in body.replace("http://www.w3.org", "")


def test_ui_language_toggle(client):
    r = client.get("/?ui=hi")
    assert '<html lang="hi">' in r.text and "सही दरवाज़ा खोजें" in r.text
    assert "sahi_ui=hi" in r.headers.get("set-cookie", "")
    assert '<html lang="en">' in client.get("/?ui=en").text


def test_analyze_states(client):
    j = client.post("/api/analyze", json={"text": "abhi 1 ghante pehle OTP diya aur ₹20,000 ka fraud hua UPI se"}).json()
    assert j["golden_hour"] is True and j["doors"][0]["door_id"] == "cyber_financial_fraud"
    assert j["lang_label"]["code"] in ("hi-Latn", "en") and "door_meta" in j
    j = client.post("/api/analyze", json={"text": "mera paisa kat gaya"}).json()
    assert j["clarify"] and len(j["clarify"]["pair"]) == 2
    j2 = client.post("/api/analyze", json={"text": "mera paisa kat gaya", "clarify_answer": {"pair": j["clarify"]["pair"], "door": "banking_ombudsman"}}).json()
    assert j2["doors"][0]["door_id"] == "banking_ombudsman"
    j = client.post("/api/analyze", json={"text": "hello"}).json()
    assert j["abstain"] is True
    j = client.post("/api/analyze", json={"text": "I want to kill myself", "ui_lang": "hi"}).json()
    assert j["crisis"] and j["crisis"][0]["helplines"]


def test_analyze_validation(client):
    assert client.post("/api/analyze", json={"text": ""}).status_code == 422
    assert client.post("/api/analyze", json={"text": "x" * 5001}).status_code == 422
    assert client.post("/api/analyze", json={"text": "ok text", "lang_hint": "xx"}).status_code == 422
    assert client.post("/api/analyze", json={"text": "ok text", "ui_lang": "fr"}).status_code == 422
    assert client.post("/api/analyze", json={"text": "ok", "clarify_answer": {"pair": ["a", "b"], "door": "a"}}).status_code == 422
    assert client.post("/api/analyze", json={"text": "ok text", "lang_hint": "sat"}).status_code == 200


def test_doors_card_ivr_places_health(client):
    d = client.get("/api/doors").json()
    assert len(d["doors"]) >= 30 and d["icon_categories"]
    c = client.get("/api/card/cyber_financial_fraud/hi").json()
    assert c["blocks"] and c["door_id"] == "cyber_financial_fraud"
    for bad in ["/api/card/..%2F..%2Fetc/hi", "/api/card/cyber_financial_fraud/xx", "/api/card/nope/en", "/api/card/CYBER/en"]:
        assert client.get(bad).status_code == 404
    ivr = client.get("/api/ivr").json()
    assert ivr["tree"]["options"]
    assert isinstance(client.get("/api/places").json()["states"], dict)
    h = client.get("/api/health").json()
    assert h["engine"] == "mock" and h["store"] == "mock"
    mc = client.get("/api/model-calls").json()
    assert "total" in mc and "/v1/rerank" in mc["endpoints_never_called"]


def test_complaint_flow(client):
    a = client.post("/api/analyze", json={"text": "9876500001 se call aaya, OTP diya aur 30000 rs chale gaye"}).json()
    r = client.post("/api/complaints", json={"text": "9876500001 se call aaya, OTP diya aur 30000 rs chale gaye",
                                             "result_id": a["id"], "complainant_ref": "zz9", "location": "Bihar, Patna"})
    assert r.status_code == 200
    cid = r.json()["complaint_id"]
    inbox = client.get("/api/inbox").json()
    row = next(x for x in inbox["items"] if x["id"] == cid)
    assert row["badges"]["campaign"]  # shares the phone number with seeded complaints
    assert "9876500001" not in row["snippet"]  # masked
    det = client.get(f"/api/complaint/{cid}?officer_lang=hi").json()
    assert det["bridge"]["officer_lang"] == "hi" and det["linked"]["campaign"]
    assert client.post("/api/override", json={"complaint_id": cid, "door_id": "banking_ombudsman"}).json()["ok"]
    assert client.post("/api/override", json={"complaint_id": cid, "door_id": "../x"}).status_code == 422
    assert client.post("/api/status", json={"complaint_id": cid, "status": "assigned"}).json()["ok"]
    assert client.post("/api/status", json={"complaint_id": cid, "status": "bogus"}).status_code == 422
    det = client.get(f"/api/complaint/{cid}").json()
    assert [e["action"] for e in det["audit"]] == ["created", "override", "status"]
    assert client.get("/api/inbox?status=assigned").json()["count"] >= 1
    assert client.get("/api/inbox?door=nope").status_code == 422
    assert client.get("/api/complaint/nope-123").status_code == 404


def test_campaigns_radar(client):
    c = client.get("/api/campaigns").json()["campaigns"]
    assert c and c[0]["victims"] >= 2
    r = client.get("/api/radar").json()
    assert r["weeks"] and r["counts"] and "campaigns" in r and "unmatched" in r


def test_voice_note(client, tmp_path):
    ogg = b"OggS" + b"\x00" * 200
    r = client.post("/api/voice-note", content=ogg, headers={"content-type": "audio/ogg"})
    assert r.status_code == 200
    vid = r.json()["voice_note_id"]
    files = list((tmp_path / "uploads").glob("*.ogg"))
    assert len(files) == 1 and files[0].stem == vid
    assert client.post("/api/voice-note", content=b"<html>", headers={"content-type": "text/html"}).status_code == 415
    assert client.post("/api/voice-note", content=b"notogg" * 10, headers={"content-type": "audio/ogg"}).status_code == 415
    big = b"OggS" + b"\x00" * (5 * 1024 * 1024 + 10)
    assert client.post("/api/voice-note", content=big, headers={"content-type": "audio/ogg"}).status_code == 413
    r = client.post("/api/complaints", json={"text": "voice note complaint about wages not paid", "voice_note_id": vid})
    cid = r.json()["complaint_id"]
    assert client.get(f"/api/complaint/{cid}").json()["voice_note_id"] == vid
    g = client.get(f"/api/voice-note/{vid}")
    assert g.status_code == 200 and g.headers["content-type"].startswith("audio/ogg")
    assert "sandbox" in g.headers["content-security-policy"]
    assert client.get("/api/voice-note/../../etc").status_code == 404
    assert client.post("/api/complaints", json={"text": "abc def", "voice_note_id": "0" * 32}).status_code == 422
