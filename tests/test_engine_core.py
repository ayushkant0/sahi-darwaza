import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "engine"))
from engine_fakes import TopicClient, shim_text_ops  # noqa: E402

from sahi.engine import AnalyzeRequest, AnalyzeResult, Engine, EngineConfig  # noqa: E402

PACK = Path(__file__).parent / "fixtures" / "engine" / "pack_min"
CFG = EngineConfig(knn_k=3)


def make(tmp_path, thresholds=None, cfg=CFG):
    p = tmp_path / "pack"
    shutil.copytree(PACK, p)
    if thresholds:
        (p / "thresholds.json").write_text(json.dumps(thresholds))
    client = TopicClient()
    eng = Engine.load(p, client=client, config=cfg, learned_path=tmp_path / "learned.jsonl", text_ops=shim_text_ops())
    return eng, client


@pytest.fixture
def eng(tmp_path):
    return make(tmp_path)[0]


def an(eng, text, **kw):
    return eng.analyze(AnalyzeRequest(text=text, **kw))


def ids(res):
    return [d.door_id for d in res.doors]


def test_basic_route(eng):
    r = an(eng, "Someone stole my scooter yesterday, theft at night")
    assert ids(r)[0] == "local_police" and r.doors[0].confidence == "high" and not r.abstain
    kinds = {x.kind for x in r.doors[0].reasons}
    assert {"example", "mandate"} <= kinds
    assert len(r.ranking) == len(eng.door_ids) and r.margin > 0
    AnalyzeResult.model_validate(r.model_dump())


def test_one_model_call_and_cache(tmp_path):
    eng, client = make(tmp_path)
    n0 = client.requests
    r1 = an(eng, "upi fraud happened, otp link scam")
    r2 = an(eng, "upi fraud happened, otp link scam")
    assert r1.model_calls == 1 and r2.model_calls == 0 and client.requests == n0 + 1


def test_crisis_override(eng):
    r = an(eng, "I want to end my life, suicide is the only way")
    assert r.crisis and r.crisis[0].category == "self_harm"
    assert ids(r)[0] == "mental_health_crisis" and r.urgency.level == 3 and not r.abstain


def test_crisis_keyword_without_embedding(eng):
    r = an(eng, "aaaaaaaaa suicide")
    assert "gibberish" in r.quality_flags and r.model_calls == 0
    assert r.crisis and not r.abstain and ids(r)[0] == "mental_health_crisis"


def test_gibberish_no_model_call(eng):
    r = an(eng, "qwrtplkjhgf zxcvbnmsdf")
    assert r.abstain and r.abstain_reason == "quality:gibberish" and r.model_calls == 0 and r.doors == []


def test_not_a_complaint(eng):
    r = an(eng, "hello test hello namaste")
    assert r.abstain and r.abstain_reason == "not_a_complaint" and r.doors == []


def test_low_score_fallback(eng):
    r = an(eng, "the weather is pleasant and my cat sleeps all afternoon")
    assert r.abstain and r.abstain_reason == "low_score"
    assert ids(r)[:2] == ["legal_aid", "govt_services_grievance"]
    assert all(d.role in ("fallback", "maybe") for d in r.doors)


def test_conflict_guard(eng):
    r = an(eng, "my house theft happened, then police refused FIR and asked bribe at thana")
    assert ids(r)[0] == "complaint_against_police" and r.escalate_above_station


def test_sensitive(eng):
    r = an(eng, "my husband beats me and in-laws want dowry")
    assert ids(r)[0] == "domestic_violence" and r.sensitive


def test_multi_door(eng):
    r = an(eng, "Someone stole my bicycle, theft. Also the streetlight is broken and garbage everywhere")
    assert {"local_police", "municipal_civic"} <= set(ids(r))
    assert r.multi_door and len(r.clauses) >= 2


def test_clarify_and_answer(tmp_path):
    eng, _ = make(tmp_path, {"default": {"accept": 0.4, "margin": 0.5, "abstain": 0.2}})
    text = "bank debited my money, otp fraud"
    r = an(eng, text)
    assert r.clarify is not None and set(r.clarify.pair) == {"cyber_financial_fraud", "banking_ombudsman"}
    r2 = an(eng, text, clarify_answer={"pair": r.clarify.pair, "door": "banking_ombudsman"})
    assert r2.clarify is None and ids(r2)[0] == "banking_ombudsman" and r2.doors[0].confidence == "high"
    assert "cyber_financial_fraud" not in ids(r2) and r2.model_calls == 0
    r3 = an(eng, text, clarify_answer={"pair": r.clarify.pair, "door": None})
    assert r3.clarify is None and {"cyber_financial_fraud", "banking_ombudsman"} <= set(ids(r3))


def test_golden_hour(eng):
    r = an(eng, "upi fraud otp scam, lost money rs 20000 just now")
    assert ids(r)[0] == "cyber_financial_fraud" and r.golden_hour and r.urgency.level == 3
    old = an(eng, "upi fraud otp scam, lost money rs 20000 last year")
    assert not old.golden_hour


def test_per_language_thresholds(tmp_path):
    eng, _ = make(tmp_path, {"hi": {"accept": 1.5, "margin": 0.5, "abstain": 1.4},
                             "default": {"accept": 0.5, "margin": 0.03, "abstain": 0.3}})
    assert an(eng, "मेरे घर से चोरी हो गई, गहने चुरा लिए").abstain
    assert not an(eng, "someone stole my bag, theft").abstain


def test_learning_loop(tmp_path):
    eng, _ = make(tmp_path)
    text = "aliens took my cow from the field near the village"
    assert an(eng, text).abstain
    rec = eng.add_example("local_police", text, "en")
    r = an(eng, text)
    assert not r.abstain and ids(r)[0] == "local_police"
    assert (tmp_path / "learned.jsonl").read_text().count(rec["id"]) == 1
    assert eng.add_example("local_police", text, "en")["duplicate"]
    # reload picks it up
    eng2 = Engine.load(tmp_path / "pack", client=TopicClient(), config=CFG, learned_path=tmp_path / "learned.jsonl",
                       text_ops=shim_text_ops())
    assert ids(an(eng2, text))[0] == "local_police"
    assert eng.remove_example(rec["id"]) and an(eng, text).abstain
    eng3 = Engine.load(tmp_path / "pack", client=TopicClient(), config=CFG, learned_path=tmp_path / "learned.jsonl",
                       text_ops=shim_text_ops())
    assert an(eng3, text).abstain
    with pytest.raises(KeyError):
        eng.add_example("nope", "x y z", "en")


def test_nearest_examples(eng):
    res, vec = eng.analyze_with_vector(AnalyzeRequest(text="theft, someone stole my things"))
    assert vec.shape == (2048,)
    near = eng.nearest_examples(vec, lang="hi", k=3)
    assert near and all(n["lang"] == "hi" for n in near) and near[0]["door_id"] == "local_police"
    near2 = eng.nearest_examples(vec, lang="ta", k=2, fallback_langs=("hi", "en"))
    assert len(near2) == 2


def test_with_config_dims(eng):
    e2 = eng.with_config(eng.config.replace(dims=256))
    assert ids(an(e2, "streetlight broken, garbage in drain"))[0] == "municipal_civic"
    S = eng.score_vectors(np.stack([eng.embed_queries(["upi otp fraud"])[0][0]]))
    assert S.shape == (1, len(eng.door_ids))


def test_perf_1000_views(tmp_path):
    p = tmp_path / "pack"
    shutil.copytree(PACK, p)
    doors = ["local_police", "cyber_financial_fraud", "banking_ombudsman", "municipal_civic", "legal_aid"]
    with (p / "examples.jsonl").open("a") as fh:
        for i in range(1000):
            fh.write(json.dumps({"id": f"gen_{i}", "door": doors[i % 5], "kind": "positive", "lang": "en",
                                 "text": f"generated complaint number {i} theft upi garbage"}) + "\n")
    eng = Engine.load(p, client=TopicClient(), config=EngineConfig(), learned_path=None, text_ops=shim_text_ops())
    req = AnalyzeRequest(text="Someone stole my bicycle. Also the streetlight is broken and garbage everywhere")
    eng.analyze(req)
    ts = []
    for _ in range(15):
        r = eng.analyze(req)
        ts.append(r.timings_ms["total"] - r.timings_ms.get("embed", 0))
    assert sorted(ts)[len(ts) // 2] < 30, ts
