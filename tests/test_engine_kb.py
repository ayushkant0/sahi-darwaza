import json
import shutil
from pathlib import Path

import pytest

from sahi.kb import PackError, load_pack, validate_pack

PACK = Path(__file__).parent / "fixtures" / "engine" / "pack_min"


def test_load_fixture():
    p = load_pack(PACK, learned_path=None)
    assert len(p.doors) == 10 and p.doors["domestic_violence"].sensitive
    counters = [e for e in p.examples if e.kind == "counter"]
    assert counters and counters[0].door == "cyber_financial_fraud" and counters[0].listed_under == "banking_ombudsman"
    assert frozenset({"cyber_financial_fraud", "banking_ombudsman"}) in p.clarify
    assert {c.id for c in p.crisis} == {"self_harm", "violence_now"}
    assert 3 in p.urgency.levels and "weapons" in p.urgency.signals
    assert p.card("cyber_financial_fraud", "hi")[0] == "hi"
    assert p.card("local_police", "hi")[0] == "en"          # fallback chain
    assert p.thresholds == {}


def _copy(tmp_path):
    d = tmp_path / "p"
    shutil.copytree(PACK, d)
    return d


def test_errors_collected(tmp_path):
    d = _copy(tmp_path)
    with (d / "examples.jsonl").open("a") as fh:
        fh.write(json.dumps({"id": "bad1", "door": "nope", "kind": "positive", "lang": "en", "text": "x"}) + "\n")
        fh.write(json.dumps({"id": "bad2", "door": "local_police", "kind": "counter", "lang": "en", "text": "y"}) + "\n")
        fh.write("{not json\n")
    (d / "clarify.yaml").write_text("pairs:\n  - doors: [local_police, ghost]\n    question: {en: q}\n")
    with pytest.raises(PackError) as ei:
        load_pack(d, learned_path=None)
    msg = str(ei.value)
    assert "unknown door 'nope'" in msg and "belongs_to" in msg and "invalid JSON" in msg and "ghost" in msg
    p = load_pack(d, strict=False, learned_path=None)       # lenient: skips bad records
    assert not any(e.id.startswith("bad") for e in p.examples) and not p.clarify


def test_missing_doors_is_error(tmp_path):
    d = _copy(tmp_path)
    (d / "doors.yaml").unlink()
    assert any(i.severity == "error" for i in validate_pack(d))
    with pytest.raises(PackError):
        load_pack(d, strict=False, learned_path=None)


def test_thresholds_and_learned(tmp_path):
    d = _copy(tmp_path)
    (d / "thresholds.json").write_text(json.dumps({"_meta": {"x": 1}, "hi": {"accept": 0.6, "margin": 0.05, "abstain": 0.4}}))
    lp = tmp_path / "l.jsonl"
    lp.write_text(json.dumps({"id": "lx_1", "door": "local_police", "lang": "en", "text": "a b c"}) + "\n"
                  + json.dumps({"id": "lx_2", "door": "ghost", "lang": "en", "text": "d"}) + "\n"
                  + json.dumps({"op": "remove", "id": "lx_9"}) + "\n")
    p = load_pack(d, learned_path=lp)                        # bad learned rows are warnings only
    assert p.thresholds["hi"].accept == 0.6 and [e.id for e in p.learned] == ["lx_1"]
