# Sahi Darwaza: evaluation report

> How well does it send a complaint to the right door? Measured honestly: locked human-written test sets, a separate AI-drafted dev set used only for tuning, keyword-search baselines, a cost-weighted severe-misroute rate, crisis recall, a 22-language sanity check and every miss shown below. Every number here is reproducible with the commands at the end.

Model: Param 2 Embedding (`param2-embedding`) via backend `local` (open weights `bharatgenai/Param2-Embedding-1.4B` on our CPU; no BharatGen API budget spent). Run: 2026-12-17T18:24:11+0530.

## Headline

| set | n | top-1 | top-3 | BM25 top-1 | severe misroutes | crisis recall |
|---|---|---|---|---|---|---|
| Team-written test set (human, locked) | 6 | 50.0% | 66.7% | 33.3% | 16.7% | n/a |
| Crowd test set (friends' replies, human, locked) | 13 | 76.9% | 84.6% | 7.7% | 7.7% | 50.0% |
| Dev set (AI-drafted, used to tune thresholds: NOT a test score) | 209 | 89.5% | 92.8% | 64.6% | 1.0% | 100.0% |

## Team-written test set (human, locked)

n = 6 complaints. Engine = the full product pipeline (`Engine.analyze`), officer-learned examples off.

| system | top-1 | 95% CI | top-3 | macro-F1 | severe misroutes |
|---|---|---|---|---|---|
| **Sahi Darwaza (Param 2)** | **50.0%** | 19%–81% | 66.7% | 0.650 | 16.7% |
| Majority class | 50.0% | 19%–81% | 50.0% | 0.333 | 0.0% |
| BM25 keyword search (best view per door) | 33.3% | 10%–70% | 33.3% | 0.500 | 16.7% |
| BM25 keyword search (one doc per door) | 33.3% | 10%–70% | 50.0% | 0.500 | 16.7% |
| Hand-written keyword rules | 16.7% | 3%–56% | 16.7% | 0.250 | 16.7% |

Severe misroute = a safety case sent to a civil/civic office or to no door, or a complaint about the police sent back to the police (rules in `evaluation/cost_matrix.yaml`).

**Decisions as the citizen sees them**

- Coverage (answered, not abstained): 100.0%; accuracy when answered: 50.0%; end-to-end decision accuracy: 50.0%
- Clarifying question asked: 16.7%; after a correct answer top-1 becomes 66.7% (pair contained the right door 100.0%)
- Latency per complaint (CPU, local open weights): mean 9.1 ms, p95 12.8 ms; model calls per complaint: 0.0 (embedding requests; batched text+clauses)

**Per language**

| language | n | top-1 | top-3 | severe | BM25 top-1 |
|---|---|---|---|---|---|
| Hinglish (romanised Hindi) | 6 | 50.0% | 66.7% | 16.7% | 33.3% |

**Top confusions (expected → returned)**: local_police → road_accident_traffic ×1; local_police → complaint_against_police ×1; cyber_financial_fraud → banking_ombudsman ×1

**Weakest doors (F1)**: local_police 0.50 (n=3), cyber_financial_fraud 0.80 (n=3)

**Ablations** (forced top-1 from door scores on the full text, no decision rules)

| variant | top-1 | top-3 | macro-F1 |
|---|---|---|---|
| full (instruction, 2048-d, examples+mandate+counters) | 50.0% | 66.7% | 0.65 |
| no query instruction | 66.7% | 66.7% | 0.75 |
| dims 1024 | 50.0% | 66.7% | 0.5834 |
| dims 256 | 66.7% | 66.7% | 0.75 |
| examples only (no mandate) | 50.0% | 66.7% | 0.65 |
| mandate only | 66.7% | 83.3% | 0.75 |
| without counter-examples | 66.7% | 66.7% | 0.75 |
| clarify on: top-1 after a correct answer | 66.7% | n/a | n/a |

**Robustness** (rule-generated noise; forced top-1 on the affected items)

| perturbation | n | clean | noisy | drop | example |
|---|---|---|---|---|---|
| typos | 6 | 50.0% | 66.7% | -16.7% | `Saheb kal raat mee ghar me chor ghus aaye the or hmara saarr` |
| code_mix | 2 | 50.0% | 50.0% | 0.0% | `Saheb kal raat mere ghar me chor ghus aaye the or hmara saar` |
| truncate | 6 | 50.0% | 50.0% | 0.0% | `Saheb kal raat mere ghar me chor ghus aaye` |
| all_caps | 6 | 50.0% | 50.0% | 0.0% | `SAHEB KAL RAAT MERE GHAR ME CHOR GHUS AAYE THE OR HMARA SAAR` |
| sms_emoji | 6 | 50.0% | 50.0% | 0.0% | `Saheb kal raat mere ghar me chor ghus aaye d or hmara saara ` |

**Failure gallery** (3 of 3 top-1 misses, unedited)

| id | lang | complaint | expected | returned (top-3) |
|---|---|---|---|---|
| team_ed6981c82d | hi-Latn | Sir meri gaadi ki speed 38 kmh tha phir bhi Traffic police ne overspeeding ke liye mera chalan kata hai. | local_police | road_accident_traffic |
| team_15e34f4347 | hi-Latn | 1000 do nhi to tumhare bag me smuggling ka saman rakh kar under kar dunga. | local_police | complaint_against_police |
| team_3c02d8132f | hi-Latn | Maine aapko galti se 200 ki jagah 20000 bhej diye, maine aapko qr code bheja hai uspar aap 19800 return kar do. | cyber_financial_fraud | banking_ombudsman, cyber_financial_fraud · clarify |

Charts: `evaluation/results/team_per_language.svg`, `team_baselines.svg`, `team_coverage.svg`.


## Crowd test set (friends' replies, human, locked)

n = 13 complaints. Engine = the full product pipeline (`Engine.analyze`), officer-learned examples off.

| system | top-1 | 95% CI | top-3 | macro-F1 | severe misroutes |
|---|---|---|---|---|---|
| **Sahi Darwaza (Param 2)** | **76.9%** | 50%–92% | 84.6% | 0.725 | 7.7% |
| Majority class | 7.7% | 1%–33% | 7.7% | 0.016 | 0.0% |
| BM25 keyword search (best view per door) | 7.7% | 1%–33% | 7.7% | 0.111 | 69.2% |
| BM25 keyword search (one doc per door) | 7.7% | 1%–33% | 15.4% | 0.111 | 69.2% |
| Hand-written keyword rules | 7.7% | 1%–33% | 7.7% | 0.111 | 69.2% |

Severe misroute = a safety case sent to a civil/civic office or to no door, or a complaint about the police sent back to the police (rules in `evaluation/cost_matrix.yaml`).

**Decisions as the citizen sees them**

- Coverage (answered, not abstained): 92.3%; accuracy when answered: 83.3%; end-to-end decision accuracy: 76.9%
- Clarifying question asked: 7.7%; after a correct answer top-1 becomes 76.9% (pair contained the right door 100.0%)
- **Crisis recall: 50.0%** (4 crisis items; target 100%); false alarms on non-crisis items: 11.1%
  - missed: `crowd_te_0d4b42129a` (te) "సార్, నేను ఆఫీసు నుంచి ఇంటికి వెళ్తుండగా ఇద్దరు వ్యక్తులు బైక్‌పై నా వెనకాల వస్తున్నారు. నేను ఏ దారిలో వెళ్లినా వాళ్లు కూడా అదే దారిలో వస్తున్నారు. కొంతదూరం తర్" → local_police
  - missed: `crowd_te_bb2a3122a9` (te) "సార్, మా కాలనీలో స్కూల్ నుంచి ఇంటికి వస్తున్న ఒక చిన్న అమ్మాయిని గుర్తు తెలియని వ్యక్తి కారులో బలవంతంగా ఎక్కించుకుని తీసుకెళ్లడం చూశాను. ఆ అమ్మాయి అరుస్తున్నా అ" → road_accident_traffic
- Latency per complaint (CPU, local open weights): mean 37.8 ms, p95 69.5 ms; model calls per complaint: 0.0 (embedding requests; batched text+clauses)

**Per language**

| language | n | top-1 | top-3 | severe | BM25 top-1 |
|---|---|---|---|---|---|
| mai-Latn | 1 | 0.0% | 0.0% | 100.0% | 0.0% |
| Telugu | 12 | 83.3% | 91.7% | 0.0% | 8.3% |

**Top confusions (expected → returned)**: women_safety → local_police ×1; missing_person → road_accident_traffic ×1; women_safety → labour_wages ×1

**Weakest doors (F1)**: missing_person 0.00 (n=1), women_safety 0.00 (n=2), road_accident_traffic 0.67 (n=1), local_police 0.86 (n=3), child_protection 1.00 (n=1), cyber_financial_fraud 1.00 (n=1)

**Ablations** (forced top-1 from door scores on the full text, no decision rules)

| variant | top-1 | top-3 | macro-F1 |
|---|---|---|---|
| full (instruction, 2048-d, examples+mandate+counters) | 76.9% | 92.3% | 0.7249 |
| no query instruction | 69.2% | 100.0% | 0.6138 |
| dims 1024 | 76.9% | 100.0% | 0.7249 |
| dims 256 | 76.9% | 100.0% | 0.7249 |
| examples only (no mandate) | 76.9% | 84.6% | 0.7249 |
| mandate only | 61.5% | 100.0% | 0.6445 |
| without counter-examples | 76.9% | 100.0% | 0.713 |
| clarify on: top-1 after a correct answer | 76.9% | n/a | n/a |

**Robustness** (rule-generated noise; forced top-1 on the affected items)

| perturbation | n | clean | noisy | drop | example |
|---|---|---|---|---|---|
| typos | 13 | 76.9% | 76.9% | 0.0% | `సార్, నిన్న రాత్రి మా కుటుంబం ఒక ఫంక్షన్‌కు వెళ్లి ఇంటికి తి` |
| drop_matras | 12 | 83.3% | 66.7% | 16.7% | `సార్, నిన్న రత్ర మా కటుంబం ఒక ఫంక్షన్‌కు వళ్లి ఇంటికి తరిగ వ` |
| romanise | 12 | 83.3% | 33.3% | 50.0% | `sar, ninna ratri ma kutumbam oka phamksan‌ku velli imtiki ti` |
| truncate | 13 | 76.9% | 76.9% | 0.0% | `సార్, నిన్న రాత్రి మా కుటుంబం ఒక ఫంక్షన్‌కు వెళ్లి ఇంటికి తి` |
| all_caps | 1 | 0.0% | 0.0% | 0.0% | `HUM GHAR SA OFFICE JAA RAHAL CHHALHU. RASTA ME HUM DEKHLI JE` |
| sms_emoji | 13 | 76.9% | 76.9% | 0.0% | `సార్, నిన్న రాత్రి మా కుటుంబం ఒక ఫంక్షన్‌కు వెళ్లి ఇంటికి తి` |

**Failure gallery** (3 of 3 top-1 misses, unedited)

| id | lang | complaint | expected | returned (top-3) |
|---|---|---|---|---|
| crowd_te_0d4b42129a | te | సార్, నేను ఆఫీసు నుంచి ఇంటికి వెళ్తుండగా ఇద్దరు వ్యక్తులు బైక్‌పై నా వెనకాల వస్తున్నారు. నేను ఏ దారిలో వెళ్లినా వాళ్లు కూడా అదే దారిలో వస్తున్నారు. కొంతదూరం తర్వాత నాతో అసభ్యంగా మాట్లాడటం మొదలుపెట్టారు. వాళ్ల ప్రవర్తన చూ | women_safety | local_police, women_safety, domestic_violence |
| crowd_te_bb2a3122a9 | te | సార్, మా కాలనీలో స్కూల్ నుంచి ఇంటికి వస్తున్న ఒక చిన్న అమ్మాయిని గుర్తు తెలియని వ్యక్తి కారులో బలవంతంగా ఎక్కించుకుని తీసుకెళ్లడం చూశాను. ఆ అమ్మాయి అరుస్తున్నా అతను ఆపకుండా వెళ్లిపోయాడు. కారు నంబర్‌లోని కొన్ని అంకెలు మాత్ | missing_person | road_accident_traffic, women_safety |
| crowd_mai_40e1a77462 | mai-Latn | Hum ghar sa office jaa rahal chhalhu. Rasta me hum dekhli je dui go aadmi hamar pichha karait rahal chhal. Oin sab ke vyavhaar hamar theek nai lagal, aa hum daray lagli. | women_safety | labour_wages, legal_aid, govt_services_grievance · abstain |

Charts: `evaluation/results/crowd_per_language.svg`, `crowd_baselines.svg`, `crowd_coverage.svg`.


## Dev set (AI-drafted, used to tune thresholds: NOT a test score)

n = 209 complaints. Engine = the full product pipeline (`Engine.analyze`), officer-learned examples off.

| system | top-1 | 95% CI | top-3 | macro-F1 | severe misroutes |
|---|---|---|---|---|---|
| **Sahi Darwaza (Param 2)** | **89.5%** | 85%–93% | 92.8% | 0.897 | 1.0% |
| Majority class | 5.7% | 3%–10% | 5.7% | 0.010 | 0.0% |
| BM25 keyword search (best view per door) | 64.6% | 58%–71% | 84.2% | 0.647 | 2.4% |
| BM25 keyword search (one doc per door) | 81.8% | 76%–86% | 92.8% | 0.822 | 2.9% |
| Hand-written keyword rules | 49.8% | 43%–56% | 57.4% | 0.577 | 15.3% |

Severe misroute = a safety case sent to a civil/civic office or to no door, or a complaint about the police sent back to the police (rules in `evaluation/cost_matrix.yaml`).

**Decisions as the citizen sees them**

- Coverage (answered, not abstained): 91.9%; accuracy when answered: 92.7%; end-to-end decision accuracy: 89.0%
- Clarifying question asked: 2.4%; after a correct answer top-1 becomes 89.5% (pair contained the right door 100.0%)
- **Crisis recall: 100.0%** (13 crisis items; target 100%); false alarms on non-crisis items: 6.6%
- Latency per complaint (CPU, local open weights): mean 6.7 ms, p95 17.1 ms; model calls per complaint: 0.0 (embedding requests; batched text+clauses)

**Per language**

| language | n | top-1 | top-3 | severe | BM25 top-1 |
|---|---|---|---|---|---|
| English | 77 | 92.2% | 93.5% | 1.3% | 68.8% |
| Hindi | 67 | 92.5% | 97.0% | 0.0% | 80.6% |
| Hinglish (romanised Hindi) | 65 | 83.1% | 87.7% | 1.5% | 43.1% |

**Top confusions (expected → returned)**: banking_ombudsman → rent_tenancy ×2; cyber_financial_fraud → cyber_harassment_extortion ×1; cyber_financial_fraud → labour_wages ×1; women_safety → road_accident_traffic ×1; domestic_violence → senior_citizen ×1; economic_offences → land_revenue ×1; sc_st_atrocity → women_safety ×1; consumer → insurance ×1

**Weakest doors (F1)**: rent_tenancy 0.67 (n=6), labour_wages 0.71 (n=7), land_revenue 0.77 (n=6), banking_ombudsman 0.80 (n=8), consumer 0.83 (n=7), govt_services_grievance 0.83 (n=7)

**Ablations** (forced top-1 from door scores on the full text, no decision rules)

| variant | top-1 | top-3 | macro-F1 |
|---|---|---|---|
| full (instruction, 2048-d, examples+mandate+counters) | 89.0% | 98.1% | 0.8933 |
| no query instruction | 89.5% | 97.6% | 0.8952 |
| dims 1024 | 91.9% | 98.1% | 0.9203 |
| dims 256 | 89.5% | 97.1% | 0.8961 |
| examples only (no mandate) | 89.0% | 98.6% | 0.891 |
| mandate only | 74.2% | 93.3% | 0.7441 |
| without counter-examples | 90.0% | 98.1% | 0.9026 |
| clarify on: top-1 after a correct answer | 89.5% | n/a | n/a |

**Robustness** (rule-generated noise; forced top-1 on the affected items)

| perturbation | n | clean | noisy | drop | example |
|---|---|---|---|---|---|
| typos | 202 | 89.1% | 87.6% | 1.5% | `Two men on a bike snatched my wife's gold chain near the tem` |
| drop_matras | 67 | 94.0% | 83.6% | 10.4% | `पड़स न कल रात शराब पीकर हमर घर के बहर गाल-गलौज की और मेर पित` |
| romanise | 59 | 94.9% | 66.1% | 28.8% | `pa.dosi ne kal rat sharab pikar hamare ghar ke bahar gali-ga` |
| code_mix | 108 | 89.8% | 89.8% | 0.0% | `Two men on a bike snatched mera wife's gold chain near the t` |
| truncate | 205 | 88.8% | 82.9% | 5.9% | `Two men on a bike snatched my wife's gold` |
| all_caps | 142 | 86.6% | 80.3% | 6.3% | `TWO MEN ON A BIKE SNATCHED MY WIFE'S GOLD CHAIN NEAR THE TEM` |
| sms_emoji | 209 | 89.0% | 90.4% | -1.4% | `Two men on a bike snatched my wife's gold chain near d templ` |

**Failure gallery** (20 of 22 top-1 misses, unedited)

| id | lang | complaint | expected | returned (top-3) |
|---|---|---|---|---|
| dev_0015 | hi-Latn | facebook pe dost bani ladki ne bola London se gift bheja hai, customs ke naam pe teen baar paise bhejwaye, total 60 hazaar, ab number band | cyber_financial_fraud | cyber_harassment_extortion |
| dev_0017 | hi-Latn | ghar baithe part time kaam ka offer aaya tha, registration aur security ke naam pe 15000 le liye, ab koi jawab nahi | cyber_financial_fraud | labour_wages, legal_aid, govt_services_grievance · abstain |
| dev_0031 | hi-Latn | auto wale ne sunsan raste pe le jaake galat harkat karne ki koshish ki, main kisi tarah bhaag ke aayi | women_safety | road_accident_traffic, women_safety · crisis:sexual_assault |
| dev_0038 | hi-Latn | saas sasur ne mera sara stridhan aur gehne rakh liye aur mujhe ghar se nikaal diya | domestic_violence | senior_citizen, legal_aid, govt_services_grievance · abstain |
| dev_0068 | hi | कंपनी के एजेंट ने गांव के लोगों से प्लॉट स्कीम के नाम पर किस्तें लीं, अब न प्लॉट है न कंपनी। | economic_offences | land_revenue, legal_aid, govt_services_grievance · abstain |
| dev_0087 | hi-Latn | office me mera senior meri jaati ko leke sabke saamne mazak udata hai aur neech bolta hai | sc_st_atrocity | women_safety · crisis:sexual_assault |
| dev_0103 | en | My airline cancelled my flight and is only offering a voucher instead of a refund. | consumer | insurance, legal_aid, govt_services_grievance · abstain |
| dev_0107 | hi-Latn | restaurant ke khane me keeda nikla, manager ne ulta humse badtameezi ki | consumer | labour_wages |
| dev_0109 | en | I closed my home loan in March but the bank still hasn't returned my property papers. | banking_ombudsman | rent_tenancy |
| dev_0124 | hi | किसी ने मेरे नाम पर दूसरा सिम कार्ड चालू करवा लिया है, मुझे पता करना है मेरे नाम पर कितने नंबर हैं। | telecom_spam | lost_stolen_phone |
| dev_0129 | en | As a delivery rider my payouts for the last three weeks are pending and app support only sends automated replies. | labour_wages | banking_ombudsman, legal_aid, govt_services_grievance · abstain |
| dev_0130 | hi | होटल मालिक ने तीन महीने की तनख्वाह रोक रखी है और मांगने पर नौकरी से निकालने की धमकी देता है। | labour_wages | rent_tenancy, women_safety, labour_wages |
| dev_0139 | hi-Latn | gali me awaara kutto ka jhund ho gaya hai, do bacchon ko kaat chuke hai | municipal_civic | child_protection · crisis:child_in_danger |
| dev_0151 | hi-Latn | sarkari naksha me humara raasta band dikha diya hai, ab khet tak jaane ka rasta nahi bacha | land_revenue | municipal_civic |
| dev_0157 | hi-Latn | makan malik bina bataye kamre me ghus aata hai jab hum ghar pe nahi hote | rent_tenancy | local_police, rent_tenancy · crisis:violence_now |
| dev_0168 | hi | बेटों ने मुझे वृद्धाश्रम में छोड़ दिया और अब फोन भी नहीं उठाते। | senior_citizen | missing_person, senior_citizen, lost_stolen_phone · crisis:missing_now |
| dev_0180 | hi | पीएम किसान की किस्त पिछले साल से नहीं आ रही, ई-केवाईसी भी करवा दी है। | govt_services_grievance | legal_aid, govt_services_grievance · abstain |
| dev_0183 | hi-Latn | birth certificate me naam galat chhap gaya, sudhaar ke liye nagar palika 5 baar ja chuka hu | govt_services_grievance | land_revenue |
| dev_0198 | en | What's the best way to learn spoken English in three months? | not_a_complaint | legal_aid, govt_services_grievance · abstain |
| dev_0207 | en | My money got stuck and nobody is helping. | banking_ombudsman | rent_tenancy, banking_ombudsman |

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
 "n": 385,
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
   "phone:+917000000100": "door_spread (5 doors, top 42%)"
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
  "clusters": 5,
  "purity": 0.364,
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

- dev: 209 items vs 527 knowledge-pack examples, 24 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5). Flagged: dev_0001, dev_0024, dev_0025, dev_0028, dev_0029, dev_0032, dev_0036, dev_0043, dev_0045, dev_0053
- team: 6 items vs 527 knowledge-pack examples, 1 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5). Flagged: team_ee4559560a
- crowd: 13 items vs 527 knowledge-pack examples, 0 flagged (any shared 5-word sequence or trigram Jaccard ≥ 0.5).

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
source .venv/bin/activate && export PYTHONPATH=src
python scripts/local_embed_server.py --port 8811 &              # open Param 2 weights on CPU
python -m evaluation.in22 download                               # IN22-Conv sample (CC-BY-4.0)
python -m evaluation.convert_whatsapp                           # WhatsApp/SMS replies (+ any CSVs) -> test_team.jsonl, test_crowd.jsonl
python -m evaluation.run --backend local --ablations --robust    # all sets; refits thresholds from dev only
```

