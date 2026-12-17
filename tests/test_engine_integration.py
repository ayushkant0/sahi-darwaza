"""End-to-end with the real sahi.embed fake backend and (if importable) the real sahi.text."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "engine"))
from engine_fakes import real_text_ops_or_none, shim_text_ops  # noqa: E402

from sahi.embed import get_client  # noqa: E402
from sahi.engine import AnalyzeRequest, AnalyzeResult, Engine  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PACK = Path(__file__).parent / "fixtures" / "engine" / "pack_min"
TEXTS = ["Someone stole my bicycle from outside my house last night",
         "upi scam hua, otp share kiya aur 5000 rs kat gaye abhi",
         "पति रोज़ मारता है और ससुराल वाले दहेज माँगते हैं।",
         "hello test", "I want to end my life"]


@pytest.mark.parametrize("ops_kind", ["real", "shim"])
def test_pipeline_fake_backend(ops_kind, tmp_path):
    ops = real_text_ops_or_none() if ops_kind == "real" else shim_text_ops()
    if ops is None:
        pytest.skip("sahi.text not importable yet")
    client = get_client("fake")
    eng = Engine.load(PACK, client=client, learned_path=tmp_path / "l.jsonl", text_ops=ops)
    for t in TEXTS:
        res, vec = eng.analyze_with_vector(AnalyzeRequest(text=t, ui_lang="hi"))
        AnalyzeResult.model_validate_json(res.model_dump_json())
        assert res.model_calls <= 1 and len(res.doors) <= 3
        assert res.abstain or res.doors or res.crisis
    assert eng.analyze(AnalyzeRequest(text=TEXTS[0])).model_calls == 0      # cached
    assert any(c.category == "self_harm" for c in eng.analyze(AnalyzeRequest(text=TEXTS[4])).crisis)


@pytest.mark.skipif(not (ROOT / "data/packs/core/examples.jsonl").exists(), reason="core pack not written yet")
def test_core_pack_loads_with_fake():
    ops = real_text_ops_or_none() or shim_text_ops()
    eng = Engine.load(ROOT / "data/packs/core", client=get_client("fake"), learned_path=None, text_ops=ops)
    assert len(eng.door_ids) >= 25
    res = eng.analyze(AnalyzeRequest(text="Someone stole my bicycle"))
    assert res.ranking
