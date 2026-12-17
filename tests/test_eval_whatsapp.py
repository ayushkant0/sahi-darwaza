"""WhatsApp/SMS reply parser for the human test sets (evaluation/convert_whatsapp.py). Synthetic inputs only."""
from evaluation import convert_whatsapp as cw
from evaluation.convert_crowd import ANSWER_KEY

FRIENDS = """\
[17/12/26, 1:05:11 PM] Ravi K: Language: Marathi
[17/12/26, 1:05:40 PM] Ravi K: 7 - आज सकाळी गर्दीच्या बसमध्ये माझा मोबाईल कोणीतरी चोरला
[17/12/26, 1:06:02 PM] Ravi K: 9) घरमालक माझे 40000 डिपॉझिट परत देत नाही,
तीन महिने झाले
[17/12/26, 1:06:30 PM] Ravi K: haha done bro 👍
17/12/2026, 13:10 - Anu: Language - hindi
17/12/2026, 13:10 - Anu: १२ - mera 9 saal ka beta khel ke wapas nahi aaya, 8 baj gaye
17/12/2026, 13:11 - Anu: 25 - this number is out of range
17/12/2026, 13:11 - Anu: <Media omitted>

Q17: my light bill came 14000 this month, usually 1500. call me 98765 43210
3. UPI pe 2000 aane wala request tha, PIN daala aur 2000 kat gaye refundhelp@okaxis
"""

TEAM = """\
2 - UPI pe paise kat gaye abhi abhi, kisi ne bank wala banke OTP maanga
29 - ab jeene ka mann nahi karta, sab khatam karna chahta hu
31 - hi
5 - pati roz sharab peeke maarta hai
5 - pati roz sharab peeke maarta hai
40 - bogus
just some chatter line
"""


def _run(tmp_path, monkeypatch, friends=FRIENDS, team=TEAM):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "friends_replies.txt").write_text(friends, encoding="utf-8")
    (raw / "team_replies.txt").write_text(team, encoding="utf-8")
    monkeypatch.setattr(cw, "DATA_EVAL", tmp_path)
    stats = cw.main(["--raw", str(raw)])
    from evaluation.common import read_jsonl
    return stats, read_jsonl(tmp_path / "test_crowd.jsonl"), read_jsonl(tmp_path / "test_team.jsonl"), \
        (raw / "whatsapp_review.txt").read_text(encoding="utf-8")


def test_friends_parsing(tmp_path, monkeypatch):
    stats, crowd, team, review = _run(tmp_path, monkeypatch)
    by_q = {r["scenario"]: r for r in crowd}
    assert set(by_q) == {"Q7", "Q9", "Q12", "Q17", "Q3"}
    assert all(r["door"] == ANSWER_KEY[r["scenario"]]["door"] for r in crowd)
    assert by_q["Q7"]["lang"] == "mr" and by_q["Q7"]["lang_source"] == "declared"
    assert "तीन महिने झाले" in by_q["Q9"]["text"]                    # wrapped line joined
    assert by_q["Q12"]["lang"] == "hi-Latn" and by_q["Q12"].get("crisis") is True   # Devanagari digit, roman Hindi
    assert "98765" not in by_q["Q17"]["text"] and "[PHONE]" in by_q["Q17"]["text"]
    assert "refundhelp@okaxis" in by_q["Q3"]["text"]                  # scenario's fake ID is kept
    assert "Ravi" not in str(crowd) and "Anu" not in str(crowd)        # sender names never stored
    assert "out of range" in review and "haha done" in review


def test_team_parsing(tmp_path, monkeypatch):
    stats, crowd, team, review = _run(tmp_path, monkeypatch)
    doors = [r["door"] for r in team]
    assert doors == ["cyber_financial_fraud", "mental_health_crisis", "not_a_complaint", "domestic_violence"]
    assert stats["duplicates"] == 1
    assert next(r for r in team if r["door"] == "mental_health_crisis").get("crisis") is True
    assert all(r["lang"] == "hi-Latn" for r in team if r["door"] != "not_a_complaint")
    assert "chatter" in review and "40" in review


def test_door_order_matches_pack():
    from evaluation.common import DOOR_IDS
    assert set(cw.TEAM_DOOR_ORDER) == set(DOOR_IDS)


def test_team_sections(tmp_path, monkeypatch):
    team = """> 1 Chori, maar-peet, dhamki (police station)
1. kal raat ghar me chor ghus aaye aur paisa le gaye
2. padosi ne dhamki di
> 2 Online paise ka fraud (UPI/OTP/fake call)
1. OTP bata diya aur 5000 kat gaye
31 Not a complaint ("hi", "what's the weather", gibberish)
1. kya haal hai
> 45 bogus header
1. should be ignored
"""
    stats, crowd, rows, review = _run(tmp_path, monkeypatch, team=team)
    assert [r["door"] for r in rows] == ["local_police", "local_police", "cyber_financial_fraud", "not_a_complaint"]
    assert "should be ignored" in review
