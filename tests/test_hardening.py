"""Regression tests for the Dec-17 hardening: desk lock without a PIN, PII masking, recency words."""
from fastapi.testclient import TestClient

from sahi.app.mock import MockEngine, MockStore
from sahi.app.server import create_app
from sahi.text import extract_entities, mask_pii


def _client(tmp_path, pin=None):
    return TestClient(create_app(engine=MockEngine(), store=MockStore(), runtime_dir=tmp_path, desk_pin=pin))


def test_desk_open_only_locally_without_pin(tmp_path):
    with _client(tmp_path) as c:
        assert c.get("/api/inbox").status_code == 200                     # local judge run
        r = c.get("/api/inbox", headers={"x-forwarded-for": "203.0.113.9"})
        assert r.status_code == 401                                       # behind a proxy = remote
        r = c.post("/api/desk/login", json={"pin": "x"}, headers={"x-forwarded-for": "203.0.113.9"})
        assert r.status_code == 403


def test_desk_requires_pin_when_set(tmp_path):
    with _client(tmp_path, pin="4321") as c:
        assert c.get("/api/inbox").status_code == 401
        assert c.post("/api/desk/login", json={"pin": "4321"}).status_code == 200
        assert c.get("/api/inbox").status_code == 200


def test_mask_aadhaar_pan():
    assert "1234" not in mask_pii("aadhaar 1234 5678 9012") and "[AADHAAR" in mask_pii("aadhaar 1234 5678 9012")
    assert mask_pii("pan card abcpe1234f kho gaya") == "pan card [PAN] kho gaya"


def _rec(t):
    e = extract_entities(t)
    e = e[0] if isinstance(e, tuple) else e
    return e.recency_hours


def test_recency_words():
    assert _rec("abhi tak refund nahi aaya") is None                    # "till now", not "now"
    assert _rec("पिछले साल फ्रॉड हुआ था, अभी तक पैसा नहीं मिला") == 8760.0
    assert _rec("ek mahina ho gaya complaint kiye") == 720.0
    assert _rec("ek ghante me 85000 nikal liye") == 1.0
    assert _rec("abhi 10 min pehle OTP diya") == 0.0
