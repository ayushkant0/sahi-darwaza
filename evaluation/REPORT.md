# Sahi Darwaza: evaluation report

> How well does it send a complaint to the right door? Measured honestly: locked human-written test sets, a separate AI-drafted dev set used only for tuning, keyword-search baselines, a cost-weighted severe-misroute rate, crisis recall, a 22-language sanity check and every miss shown below. Every number here is reproducible with the commands at the end.

Model: Param 2 Embedding (`param2-embedding`) via backend `local` (open weights `bharatgenai/Param2-Embedding-1.4B` on our CPU; no BharatGen API budget spent). Run: 2026-12-17T11:28:57+0530.

## Headline

| set | n | top-1 | top-3 | BM25 top-1 | severe misroutes | crisis recall |
|---|---|---|---|---|---|---|
| Team-written test set (human, locked) | 0 | pending | | | | |
| Crowd test set (Google Form, human, locked) | 0 | pending | | | | |
| Dev set (AI-drafted, used to tune thresholds: NOT a test score) | 209 | 80.9% | 88.5% | 65.1% | 1.9% | 69.2% |

**The human-written test sets are not in yet.** Until they are, the only routing numbers are on the AI-drafted dev set, which was also used to fit the thresholds, so treat them as optimistic. They are not a test score.


## Dev set (AI-drafted, used to tune thresholds: NOT a test score)

n = 209 complaints. Engine = the full product pipeline (`Engine.analyze`), officer-learned examples off.

| system | top-1 | 95% CI | top-3 | macro-F1 | severe misroutes |
|---|---|---|---|---|---|
| **Sahi Darwaza (Param 2)** | **80.9%** | 75%–86% | 88.5% | 0.820 | 1.9% |
| Majority class | 5.7% | 3%–10% | 5.7% | 0.010 | 0.0% |
| BM25 keyword search (best view per door) | 65.1% | 58%–71% | 83.2% | 0.652 | 2.4% |
| BM25 keyword search (one doc per door) | 81.8% | 76%–86% | 92.3% | 0.823 | 3.4% |
| Hand-written keyword rules | 49.8% | 43%–56% | 57.4% | 0.577 | 15.3% |

Severe misroute = a safety case sent to a civil/civic office or to no door, or a complaint about the police sent back to the police (rules in `evaluation/cost_matrix.yaml`).

**Decisions as the citizen sees them**

- Coverage (answered, not abstained): 90.9%; accuracy when answered: 88.4%; end-to-end decision accuracy: 84.2%
- Clarifying question asked: 3.4%; after a correct answer top-1 becomes 81.3% (pair contained the right door 100.0%)
- **Crisis recall: 69.2%** (13 crisis items; target 100%); false alarms on non-crisis items: 5.6%
  - missed: `dev_0003` (en) "Right now a group of men is beating someone with rods outside our gate, please send help." → local_police
  - missed: `dev_0034` (en) "My husband and his brother beat me last night, I am hurt and hiding at a neighbour's house." → local_police
  - missed: `dev_0042` (en) "A little child has been locked alone in the flat next door for two days and keeps crying." → legal_aid
  - missed: `dev_0185` (en) "My friend just sent me a goodbye message and says she has hurt herself; she isn't picking up." → legal_aid
- Latency per complaint (CPU, local open weights): mean 27.6 ms, p95 70.9 ms; model calls per complaint: 0.0 (embedding requests; batched text+clauses)

**Per language**

| language | n | top-1 | top-3 | severe | BM25 top-1 |
|---|---|---|---|---|---|
| English | 77 | 84.4% | 89.6% | 3.9% | 68.8% |
| Hindi | 67 | 88.1% | 94.0% | 0.0% | 82.1% |
| Hinglish (romanised Hindi) | 65 | 69.2% | 81.5% | 1.5% | 43.1% |

**Top confusions (expected → returned)**: not_a_complaint → legal_aid ×3; domestic_violence → local_police ×2; sc_st_atrocity → women_safety ×2; banking_ombudsman → rent_tenancy ×2; cyber_financial_fraud → cyber_harassment_extortion ×1; cyber_financial_fraud → legal_aid ×1; women_safety → road_accident_traffic ×1; domestic_violence → legal_aid ×1

**Weakest doors (F1)**: not_a_complaint 0.00 (n=8), legal_aid 0.42 (n=6), rent_tenancy 0.71 (n=6), domestic_violence 0.73 (n=7), govt_services_grievance 0.73 (n=7), labour_wages 0.77 (n=7)

**Ablations** (forced top-1 from door scores on the full text, no decision rules)

| variant | top-1 | top-3 | macro-F1 |
|---|---|---|---|
| full (instruction, 2048-d, examples+mandate+counters) | 88.5% | 98.1% | 0.8887 |
| no query instruction | 89.0% | 97.6% | 0.8908 |
| dims 1024 | 91.9% | 98.1% | 0.9203 |
| dims 256 | 89.5% | 97.1% | 0.8961 |
| examples only (no mandate) | 88.5% | 98.6% | 0.8864 |
| mandate only | 74.2% | 93.3% | 0.7441 |
| without counter-examples | 90.0% | 98.1% | 0.9026 |
| clarify on: top-1 after a correct answer | 81.3% | n/a | n/a |

**Robustness** (rule-generated noise; forced top-1 on the affected items)

| perturbation | n | clean | noisy | drop | example |
|---|---|---|---|---|---|
| typos | 202 | 88.6% | 87.1% | 1.5% | `Two men on a bike snatched my wife's gold chain near the tem` |
| drop_matras | 67 | 94.0% | 82.1% | 11.9% | `पड़स न कल रात शराब पीकर हमर घर के बहर गाल-गलौज की और मेर पित` |
| romanise | 59 | 94.9% | 66.1% | 28.8% | `pa.dosi ne kal rat sharab pikar hamare ghar ke bahar gali-ga` |
| code_mix | 108 | 88.9% | 90.7% | -1.8% | `Two men on a bike snatched mera wife's gold chain near the t` |
| truncate | 205 | 88.3% | 82.4% | 5.9% | `Two men on a bike snatched my wife's gold` |
| all_caps | 142 | 85.9% | 81.0% | 4.9% | `TWO MEN ON A BIKE SNATCHED MY WIFE'S GOLD CHAIN NEAR THE TEM` |
| sms_emoji | 209 | 88.5% | 90.4% | -1.9% | `Two men on a bike snatched my wife's gold chain near d templ` |

**Failure gallery** (20 of 40 top-1 misses, unedited)

| id | lang | complaint | expected | returned (top-3) |
|---|---|---|---|---|
| dev_0015 | hi-Latn | facebook pe dost bani ladki ne bola London se gift bheja hai, customs ke naam pe teen baar paise bhejwaye, total 60 hazaar, ab number band | cyber_financial_fraud | cyber_harassment_extortion |
| dev_0017 | hi-Latn | ghar baithe part time kaam ka offer aaya tha, registration aur security ke naam pe 15000 le liye, ab koi jawab nahi | cyber_financial_fraud | legal_aid, govt_services_grievance, labour_wages · abstain |
| dev_0031 | hi-Latn | auto wale ne sunsan raste pe le jaake galat harkat karne ki koshish ki, main kisi tarah bhaag ke aayi | women_safety | road_accident_traffic |
| dev_0034 | en | My husband and his brother beat me last night, I am hurt and hiding at a neighbour's house. | domestic_violence | local_police, domestic_violence · clarify |
| dev_0037 | hi-Latn | mere pati mujhe roz marte hai aur bachon ke saamne bezzati karte hai, main ab maike aa gayi hu par wo dhamki de rahe hai | domestic_violence | local_police, domestic_violence · crisis:violence_now |
| dev_0038 | hi-Latn | saas sasur ne mera sara stridhan aur gehne rakh liye aur mujhe ghar se nikaal diya | domestic_violence | legal_aid, govt_services_grievance, senior_citizen · abstain |
| dev_0042 | en | A little child has been locked alone in the flat next door for two days and keeps crying. | child_protection | legal_aid, govt_services_grievance, child_protection · abstain |
| dev_0051 | hi-Latn | meri 6 saal ki beti mele me bheed me kho gayi, ek ghante se dhoondh rahe hai | missing_person | local_police, missing_person, child_protection · clarify · crisis:violence_now |
| dev_0063 | hi-Latn | shaadi function me mera samsung phone table se gayab ho gaya, sim bhi usi me thi | lost_stolen_phone | missing_person, lost_stolen_phone · crisis:missing_now |
| dev_0068 | hi | कंपनी के एजेंट ने गांव के लोगों से प्लॉट स्कीम के नाम पर किस्तें लीं, अब न प्लॉट है न कंपनी। | economic_offences | legal_aid, govt_services_grievance, land_revenue · abstain |
| dev_0081 | hi-Latn | gaon me chitta khule aam bik raha hai, kai ladke nashe me pade rehte hai | drugs_narcotics | legal_aid, govt_services_grievance, drugs_narcotics · abstain |
| dev_0087 | hi-Latn | office me mera senior meri jaati ko leke sabke saamne mazak udata hai aur neech bolta hai | sc_st_atrocity | women_safety · crisis:sexual_assault |
| dev_0088 | hi-Latn | adivasi hone ki wajah se humari zameen pe zabardasti kabza kar liya aur maar peet ki | sc_st_atrocity | women_safety, sc_st_atrocity, land_revenue · crisis:sexual_assault |
| dev_0103 | en | My airline cancelled my flight and is only offering a voucher instead of a refund. | consumer | legal_aid, govt_services_grievance, insurance · abstain |
| dev_0107 | hi-Latn | restaurant ke khane me keeda nikla, manager ne ulta humse badtameezi ki | consumer | labour_wages |
| dev_0109 | en | I closed my home loan in March but the bank still hasn't returned my property papers. | banking_ombudsman | rent_tenancy |
| dev_0124 | hi | किसी ने मेरे नाम पर दूसरा सिम कार्ड चालू करवा लिया है, मुझे पता करना है मेरे नाम पर कितने नंबर हैं। | telecom_spam | lost_stolen_phone |
| dev_0129 | en | As a delivery rider my payouts for the last three weeks are pending and app support only sends automated replies. | labour_wages | legal_aid, govt_services_grievance, banking_ombudsman · abstain |
| dev_0130 | hi | होटल मालिक ने तीन महीने की तनख्वाह रोक रखी है और मांगने पर नौकरी से निकालने की धमकी देता है। | labour_wages | rent_tenancy, women_safety, labour_wages |
| dev_0139 | hi-Latn | gali me awaara kutto ka jhund ho gaya hai, do bacchon ko kaat chuke hai | municipal_civic | child_protection |

Charts: `evaluation/results/dev_per_language.svg`, `dev_baselines.svg`, `dev_coverage.svg`.


## All 22 languages: IN22-Conv sanity checks (general domain, not complaints)

IN22-Conv (AI4Bharat, CC-BY-4.0) has the same 1,503 everyday sentences expert-translated into 22 Indian languages and English. It is NOT complaint data. It shows whether the language rules and Param 2's cross-language matching hold up in every language we claim.

**Cross-lingual retrieval** (100 sentences per language; query = sentence in language L, corpus = the same 100 sentences in English or Hindi; top-1 = its own translation ranked first; no instruction on either side, 2048-d).

| language | LID accuracy | → English top-1 | → Hindi top-1 | mean vs all 22 others |
|---|---|---|---|---|
| Assamese | 94.5% | 100.0% | 95.0% | 93.9% |
| Bengali | 96.1% | 99.0% | 100.0% | 94.5% |
| Bodo | 92.5% | 94.0% | 92.0% | 90.2% |
| Dogri | 89.6% | 98.0% | 96.0% | 93.6% |
| English | 100.0% | 100.0% | 99.0% | 95.4% |
| Konkani | 78.0% | 98.0% | 96.0% | 92.2% |
| Gujarati | 100.0% | 100.0% | 100.0% | 94.6% |
| Hindi | 99.8% | 99.0% | 100.0% | 93.8% |
| Kannada | 100.0% | 98.0% | 95.0% | 90.3% |
| Kashmiri | 92.3% | 83.0% | 82.0% | 78.2% |
| Maithili | 91.8% | 100.0% | 99.0% | 93.9% |
| Malayalam | 100.0% | 100.0% | 98.0% | 94.2% |
| Marathi | 89.3% | 98.0% | 98.0% | 93.5% |
| Manipuri (Meitei) | 100.0% | 56.0% | 51.0% | 52.4% |
| Nepali | 91.2% | 100.0% | 99.0% | 94.6% |
| Odia | 100.0% | 99.0% | 96.0% | 93.8% |
| Punjabi | 100.0% | 99.0% | 96.0% | 94.0% |
| Sanskrit | 91.9% | 96.0% | 97.0% | 91.6% |
| Santali | 100.0% | 88.0% | 87.0% | 84.7% |
| Sindhi | 82.4% | 92.0% | 94.0% | 89.6% |
| Tamil | 100.0% | 98.0% | 96.0% | 91.1% |
| Telugu | 100.0% | 99.0% | 97.0% | 93.3% |
| Urdu | 100.0% | 99.0% | 99.0% | 94.5% |

Chart: `evaluation/results/in22_matrix.svg` (full 23×23 matrix).


**Rule-based language ID** (`sahi.text.guess_language`, Unicode script ranges + hand-written word rules; no model): 95.2% over 34,569 sentences; script detection is 100% for every language. Same-script languages are the hard part: top confusions kok→hi ×168; sd→hi ×144; doi→hi ×138; kok→mr ×137; mr→hi ×136; ks→ur ×115. Caveat: these rules were written while IN22 was available, so this may overstate accuracy on new text.


## Linking: scam campaigns, repeats, duplicate incidents

Scored against the gold labels of the synthetic demo inbox (`data/demo/seed_complaints.jsonl`, clearly labelled synthetic, AI-drafted, many languages). Synthetic data is easier than real data.

```json
{
 "db": "data/runtime/complaints.sqlite (synthetic seed, gold labels)",
 "n": 349,
 "campaigns": {
  "gold": 6,
  "predicted": 8,
  "precision": 1.0,
  "recall": 0.814,
  "f1": 0.897,
  "purity": 1.0,
  "completeness": 0.871,
  "per_campaign": {
   "camp_paisapatang": {
    "size": 31,
    "best_overlap": 28
   },
   "camp_bijli_sms": {
    "size": 13,
    "best_overlap": 10
   },
   "camp_niveshninja": {
    "size": 11,
    "best_overlap": 11
   },
   "camp_sukhnidhi": {
    "size": 9,
    "best_overlap": 4
   },
   "camp_tasktara": {
    "size": 22,
    "best_overlap": 21
   },
   "camp_videocall_sextortion": {
    "size": 7,
    "best_overlap": 7
   }
  }
 },
 "hub_guard": {
  "hub_keys": {
   "domain:cybercrime.gov.in": "infrastructure_domain",
   "phone:+917000000100": "door_spread (5 doors, top 43%)"
  },
  "hub_complaints_wrongly_merged": 0
 },
 "repeats": {
  "gold_chains": 11,
  "predicted_chains": 11,
  "precision": 1.0,
  "recall": 0.851,
  "f1": 0.919,
  "escalate_recommended": 10,
  "chains_with_3plus": 10
 },
 "incidents": {
  "gold": 3,
  "predicted": 7,
  "precision": 0.857,
  "recall": 0.9,
  "f1": 0.878
 },
 "discovery": {
  "gold_themes": 3,
  "clusters": 3,
  "purity": 0.375,
  "completeness": 0.267
 },
 "radar": {
  "rising": [
   "electricity",
   "cyber_financial_fraud"
  ],
  "campaigns": 8,
  "unresolved_repeat_chains": 10,
  "incidents": 7
 }
}
```

## Leakage audit

- dev: 209 items vs 527 knowledge-pack examples, 23 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5). Flagged: dev_0001, dev_0024, dev_0028, dev_0029, dev_0032, dev_0036, dev_0043, dev_0045, dev_0053, dev_0072
- team: 0 items vs 527 knowledge-pack examples, 0 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5).
- crowd: 0 items vs 527 knowledge-pack examples, 0 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5).

## Limitations (plainly)

- **Dev set is AI-drafted and tuned on.** It was written by the evaluation agent from the door definitions, then used to fit `thresholds.json`. Its scores are optimistic and are never the headline.
- **Test sets are small** (tens to a hundred items per set) and written by two team members plus volunteers, mostly Hindi, English and Hinglish. Confidence intervals above are wide; read them.
- **22-language coverage is shown on general-domain text** (IN22-Conv), not on real complaints in those languages. Routing quality in, say, Santali or Manipuri is not measured on complaints unless the crowd set has them.
- **Labels are single-door**, but many complaints legitimately need two doors (dowry violence = police + Protection Officer). Top-3 accuracy is the fairer view for those.
- **Linking numbers come from synthetic data** built by our own team; real scam reports are messier.
- **Latency is CPU-only** (open weights on a laptop); a GPU or the BharatGen API is much faster.
- The keyword-rules baseline was written by the same agent that drafted the dev set, so it may be slightly favoured on dev.

## Reproduce

```bash
source env.sh
python scripts/local_embed_server.py --port 8811 &              # open Param 2 weights on CPU
python -m evaluation.in22 download                               # IN22-Conv sample (CC-BY-4.0)
python -m evaluation.convert_team                                # data/eval/team_test.csv -> test_team.jsonl
python -m evaluation.convert_crowd                               # Google Form CSV -> test_crowd.jsonl
python -m evaluation.run --backend local --ablations --robust    # all sets; refits thresholds from dev only
```

