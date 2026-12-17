import csv

import pytest

from evaluation.calibrate import fit_thresholds
from evaluation.convert_crowd import convert as convert_crowd, map_language
from evaluation.convert_team import convert as convert_team
from evaluation.metrics import CostMatrix, crisis_metrics, macro_f1, pairwise_prf, purity_completeness, routing_metrics, wilson
from evaluation.perturb import PERTURBATIONS, perturb_items
from evaluation.run import guard_backend
from evaluation.scrub import scrub


def P(top, abstain=False, **kw):
    return {"top": top, "scores": [0.6] * len(top), "abstain": abstain, "clarify": None, "crisis": [], **kw}


def test_cost_matrix_rules():
    c = CostMatrix.load()
    assert c.cost("missing_person", "municipal_civic") == 3
    assert c.cost("missing_person", None) == 3
    assert c.cost("complaint_against_police", "local_police") == 3
    assert c.cost("consumer", "real_estate_rera") == 1
    assert c.cost("consumer", "local_police") == 2
    assert c.cost("not_a_complaint", None) == 0
    assert c.cost("consumer", "consumer") == 0


def test_routing_metrics_basic():
    items = [{"id": "a", "door": "consumer", "lang": "en"}, {"id": "b", "door": "missing_person", "lang": "hi"},
             {"id": "c", "door": "cyber_financial_fraud", "lang": "hi", "accept": ["economic_offences"]},
             {"id": "d", "door": "not_a_complaint", "lang": "en"}]
    preds = [P(["consumer"]), P(["municipal_civic", "missing_person"]), P(["economic_offences"]), P([], abstain=True)]
    m = routing_metrics(items, preds)
    assert m["top1_accuracy"] == 0.5
    assert m["top3_accuracy"] == 0.75
    assert m["severe_misroutes"] == 1
    assert m["coverage"] == 0.75
    assert m["decision_accuracy"] == 0.75   # abstaining on a non-complaint is right
    assert set(m["per_language"]) == {"en", "hi"}


def test_crisis_and_helpers():
    items = [{"id": "a", "door": "mental_health_crisis", "crisis": True, "text": "x", "lang": "en"},
             {"id": "b", "door": "consumer", "text": "y", "lang": "en"}]
    m = crisis_metrics(items, [P(["mental_health_crisis"], crisis=["self_harm"]), P(["consumer"])])
    assert m["crisis_recall"] == 1.0 and m["false_alarm_rate"] == 0.0
    assert wilson(0, 0) == (0.0, 0.0) and wilson(5, 10)[0] < 0.5 < wilson(5, 10)[1]
    assert macro_f1(["a", "b"], ["a", "a"]) == pytest.approx((2 / 3 + 0) / 2, abs=1e-3)
    assert pairwise_prf([["1", "2"]], [["1", "2", "3"]])["precision"] == 1.0
    pc = purity_completeness({"1": "x", "2": "x"}, {"1": "g", "2": "g", "3": "g"})
    assert pc["purity"] == 1.0 and pc["completeness"] == pytest.approx(2 / 3, abs=1e-3)


def test_scrub_keeps_fake_ids_only():
    t, n = scrub("Call 90000 12345 or 9876543210, upi refundhelp@okaxis and me@ybl, ₹1,20,000")
    assert "90000 12345" in t and "9876543210" not in t and "refundhelp@okaxis" in t and "me@ybl" not in t
    assert "₹1,20,000" in t and n == 2


def test_convert_crowd(tmp_path):
    p = tmp_path / "r.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Timestamp", "Which language are you writing in?", "Which script are you typing in?",
                    "Q1. An hour ago a man...", "Q12. Your 9-year-old son...", "Q19. Describe a real problem"])
        w.writerow(["t", "Tamil", "The language's own script", "என் பணம் போச்சு 9876543210", "மகன் காணவில்லை", ""])
        w.writerow(["t", "Hindi", "English letters (Roman)", "mera paisa CBI wale ne le liya", "", "real one"])
        w.writerow(["t", "Hindi", "English letters (Roman)", "mera paisa CBI wale ne le liya", "-", ""])
    out = tmp_path / "o.jsonl"
    stats = convert_crowd(p, out, tmp_path / "real.jsonl")
    rows = [__import__("json").loads(x) for x in out.read_text().splitlines()]
    assert stats["written"] == 3 and stats["duplicates"] == 1
    assert {r["lang"] for r in rows} == {"ta", "hi-Latn"}
    assert any(r.get("crisis") for r in rows if r["scenario"] == "Q12")
    assert all("9876543210" not in r["text"] for r in rows)
    assert map_language("Bengali", "English letters (Roman)")[0] == "bn-Latn"


def test_convert_team(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("id,text,lang,door,scenario,pair_id,notes,crisis,accept\n"
                 "#x,# comment,en,consumer,,,,,\n"
                 ",my fridge broke and shop refuses repair,en,consumer,,P1,,,\n"
                 ",bad door,en,nope,,,,,\n"
                 ",mujhe jeena nahi,hi-Latn,mental_health_crisis,,,,yes,\n", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    s = convert_team(p, out)
    assert s["written"] == 2 and s["errors"] == 1


def test_perturbations_deterministic():
    items = [{"id": "x", "text": "मेरे खाते से बिना बताए पैसे कट गए, बैंक कुछ नहीं कर रहा है।", "door": "banking_ombudsman", "lang": "hi"}]
    for k in PERTURBATIONS:
        a, b = perturb_items(items, k), perturb_items(items, k)
        assert a == b
    assert perturb_items(items, "romanise")[0]["text"].isascii()


def test_calibration_shapes():
    items = [{"door": "consumer", "lang": "en"}] * 40
    preds = [{"s1": 0.3 + i * 0.01, "s2": 0.25, "raw_top": ["consumer" if i > 5 else "insurance"]} for i in range(40)]
    th = fit_thresholds(items, preds)
    assert {"accept", "margin", "abstain"} <= set(th["default"]) and th["default"]["abstain"] <= th["default"]["accept"]
    assert "en" in th


def test_backend_guard(monkeypatch):
    with pytest.raises(SystemExit):
        guard_backend("api")
    monkeypatch.delenv("SAHI_ALLOW_FAKE", raising=False)
    with pytest.raises(SystemExit):
        guard_backend("fake")
    monkeypatch.setenv("SAHI_ALLOW_FAKE", "1")
    guard_backend("fake")
