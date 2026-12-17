"""Validate knowledge pack files: examples.jsonl, clarify/crisis/urgency.yaml."""
import json, re, sys, collections, pathlib, yaml
ROOT = pathlib.Path(__file__).resolve().parents[3]
PACK = ROOT / "data/packs/core"
BAN = ["QuickRupee", "90000 12345", "9000012345", "refundhelp", "okaxis", "1,20,000", "120000", "18,000", "40,000",
       "14,000", "Dubai", "दुबई", "9-year-old", "9 साल", "9 saal", "soap", "साबुन", "sabun", "parking", "पार्किंग वाले झगड़े",
       "stick", "ATM ₹10,000", "12 days", "12 दिन"]
TARGET = {"hi": 6, "en": 4, "hi-Latn": 4}
errs = []
def err(m): errs.append(m)

def door_ids():
    ids = []
    sec = False
    for line in (ROOT / "docs/CONTRACTS.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## 9"): sec = True; continue
        if sec and line.startswith("## "): break
        m = re.match(r"\|\s*([a-z_]+)\s*\|\s*(police|cyber|civil|civic|welfare|legal|crisis|meta)\s*\|", line)
        if sec and m: ids.append(m.group(1))
    return ids
IDS = door_ids()
if len(IDS) != 31: err(f"expected 31 door ids from CONTRACTS, got {len(IDS)}")
CRISIS = {"self_harm", "violence_now", "child_in_danger", "sexual_assault", "missing_now"}

rows = []
for i, line in enumerate((PACK / "examples.jsonl").read_text(encoding="utf-8").splitlines(), 1):
    if not line.strip(): continue
    try: rows.append(json.loads(line))
    except Exception as e: err(f"examples line {i}: bad json {e}")
seen = set(); cnt = collections.Counter(); cc = collections.Counter()
for r in rows:
    if r["id"] in seen: err(f"dup id {r['id']}")
    seen.add(r["id"])
    if r["door"] not in IDS: err(f"{r['id']}: unknown door {r['door']}")
    if r["lang"] not in TARGET: err(f"{r['id']}: bad lang")
    if r.get("source") != "ai-drafted": err(f"{r['id']}: source")
    if r["kind"] == "positive": cnt[(r["door"], r["lang"])] += 1
    elif r["kind"] == "counter":
        cc[r["door"]] += 1
        if r.get("belongs_to") not in IDS: err(f"{r['id']}: bad belongs_to")
        if r.get("belongs_to") == r["door"]: err(f"{r['id']}: counter belongs to same door")
    else: err(f"{r['id']}: kind")
    for b in BAN:
        if b.lower() in r["text"].lower(): err(f"{r['id']}: banned string {b!r}")
for d in IDS:
    for l, t in TARGET.items():
        if cnt[(d, l)] < t: err(f"{d}/{l}: {cnt[(d, l)]} < {t}")
    if cc[d] < 2: err(f"{d}: counters {cc[d]} < 2")

cl = yaml.safe_load((PACK / "clarify.yaml").read_text(encoding="utf-8"))["pairs"]
if len(cl) < 18: err(f"clarify pairs {len(cl)} < 18")
for p in cl:
    a, b = p["doors"]
    if a not in IDS or b not in IDS: err(f"clarify bad doors {p['doors']}")
    for k in ("en", "hi"):
        if not p["question"].get(k): err(f"clarify {p['doors']} question {k}")
    ds = [o["door"] for o in p["options"]]
    if ds != [a, b, None]: err(f"clarify {p['doors']} options {ds}")

cr = yaml.safe_load((PACK / "crisis.yaml").read_text(encoding="utf-8"))["categories"]
if {c["id"] for c in cr} != CRISIS: err("crisis ids mismatch")
for c in cr:
    for l in ("en", "hi", "hi-Latn"):
        if len(c["prototypes"][l]) < 6: err(f"crisis {c['id']} prototypes {l}")
        if len(c["keywords"][l]) < 5: err(f"crisis {c['id']} keywords {l}")
    for k in ("en", "hi"):
        if not c["banner"].get(k): err(f"crisis {c['id']} banner {k}")
    if not c["helplines"]: err(f"crisis {c['id']} no helplines")

ur = yaml.safe_load((PACK / "urgency.yaml").read_text(encoding="utf-8"))
for lv in (1, 2, 3):
    for l in ("en", "hi", "hi-Latn"):
        if len(ur["levels"][lv]["prototypes"][l]) < 4: err(f"urgency {lv}/{l}")
for s in ("weapons", "minors", "ongoing", "money_just_lost"):
    for l in ("en", "hi", "hi-Latn"):
        if not ur["signals"][s].get(l): err(f"signal {s}/{l}")

for fn in ("clarify.yaml", "crisis.yaml", "urgency.yaml"):
    t = (PACK / fn).read_text(encoding="utf-8")
    for b in BAN:
        if b.lower() in t.lower(): err(f"{fn}: banned {b!r}")

print(f"examples={len(rows)} doors={len(IDS)} positives={sum(cnt.values())} counters={sum(cc.values())} clarify={len(cl)} crisis={len(cr)}")
if errs:
    print("FAIL"); [print(" -", e) for e in errs]; sys.exit(1)
print("OK")
