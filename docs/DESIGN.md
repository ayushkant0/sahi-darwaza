# Sahi Darwaza (सही दरवाज़ा): design draft v2

> Every complaint, in any Indian language, sent to the right door, with what belongs together connected.
> BharatGen Embeddathon 2026. Param 2 Embedding is the only AI model. Status: **design only, nothing built yet.**

---

## 1. The problem, in one paragraph

India's justice and grievance system fails at its first step: **intake**.

- People do not know which door to knock on: police station, cyber cell, consumer commission, labour office, municipality, family court, legal aid or women's helpline.
- Police stations turn people away over "jurisdiction", even though BNSS Section 173 obliges them to register a Zero FIR.
- Complaints arrive in 22+ languages and scripts, and in Hinglish.
- Victims of the same scam file separately in different states and languages, so nobody connects them.
- People who complain again because nothing happened are treated as duplicates and discarded.
- Matters that never needed a court or a police station end up there anyway, adding to about 5 crore pending court cases.
- Cyber financial fraud has a golden hour: 24 lakh complaints were filed on the national portal in 2025, and about ₹8,189 crore has been saved through fast reporting.

**Getting intake right is the cheapest lever in the whole pipeline.**

## 2. Who it serves (four layers)

| Layer | Who | What they need from us |
|---|---|---|
| **Citizens (direct)** | Smartphone users in any language: elderly, women, students, migrants, rural users | "Where do I go, what do I bring, what are my rights?" in their own language |
| **Assisted intake** (reaches people who cannot type) | CSC operators (Tele-Law runs through thousands of CSCs), DLSA paralegal volunteers, NGOs, ASHA/Anganwadi workers, 112/1930 call-takers, police help desks | A fast form: type what you hear and get the doors plus a printable or WhatsApp slip |
| **Departments** | Police station desk, cyber cell, women & child desk, grievance cells (CPGRAMS/state portals), municipal call centres | A sorted inbox: right unit, urgency, duplicates, linked scams, and meaning shown even when they can't read the language |
| **Oversight** | SP/DGP, DLSA, I4C, state grievance commissioners | What's rising, which complaints keep coming back unresolved, cross-state scam campaigns |

**One engine with four screens.** The engine is also an API, so any existing portal (CPGRAMS, state police, 112 dispatch) can call it. That is how it scales beyond our own UI.

## 3. Situations we must handle

Each situation maps to features (section 5). Together these form the scenario test suite.

| # | Situation | Language | What should happen | Features |
|---|---|---|---|---|
| S1 | Retired teacher in Nagpur lost ₹2.4 lakh to a "digital arrest" video call an hour ago | Marathi | **Golden-hour banner first**: call 1930 now and report on cybercrime.gov.in, with a checklist (UTR, time, account). Then cyber financial fraud. | F5, F6, F1 |
| S2 | Migrant worker from Bihar in Tiruppur, unpaid wages for 2 months | Hindi/Bhojpuri; local officers read Tamil | Labour office and Samadhan portal, **not police**. The Tamil officer sees the meaning bridge. | F1, F10 |
| S3 | Woman facing beatings plus dowry demand, written in romanised Hinglish | Hinglish | **Multi-door** result: police, Protection Officer (PWDVA) and 181. **Sensitive mode**: masked in shared views. | F2, F16 |
| S4 | 16-year-old being sextorted on Instagram | English/Hinglish | Crisis-aware: cyber (non-financial), child protection (1098, POCSO), Tele-MANAS. Never "no answer". | F4, F1 |
| S5 | Farmer sold fake seeds by a dealer | Kannada | Consumer commission (NCH 1915) and agriculture department. **Civil, not criminal**: keeps it out of the police queue. | F1 |
| S6 | Tenant's deposit not returned | Gujarati | Rent authority, civil court or Lok Adalat/mediation. Shows free legal aid eligibility. | F1, F11 |
| S7 | Loan-app harassment: 300 victims, 9 states, 8 languages, same phone numbers | many | **Campaign linker** merges them into one case for the cyber cell and I4C. | F8 |
| S8 | Same person complains about a broken streetlight a 5th time | Hindi | Municipality, not police. **Repeat means unresolved, so escalate.** Never drop it as a duplicate. | F7, F1 |
| S9 | 12 witnesses report the same road accident | mixed | **Incident merge**: one incident with 12 witnesses. | F9 |
| S10 | Elderly woman who cannot read, at a CSC | Bundeli (dialect) | The operator types what they hear. Her voice note is attached raw for a human, never transcribed. A slip is printed. | assisted mode |
| S11 | Complaint in Santali (Ol Chiki script) | Santali | Routing still works through cross-lingual matching. Content falls back to Hindi/English plus universal icons and numbers. | F1, §6 |
| S12 | "I don't want to live any more" | any | **Crisis override**: Tele-MANAS 14416 and 112 first, no matter what else matches. | F4 |
| S13 | "mera paisa kat gaya" (my money got deducted), too vague | Hinglish | **Clarify, don't guess**: "Did someone trick you into paying, or did the bank deduct it?" | F3 |
| S14 | Spam, abuse, "hello test" | any | "This doesn't look like a complaint." Rate-limited. | F17 |
| S15 | Complaint against the local police itself (bribe, refusal to file FIR) | any | **Conflict-of-interest guard**: SP, Police Complaints Authority or anti-corruption. **Never back to the same station.** | F13 |
| S16 | Caste atrocity | Hindi | Police plus SC/ST Act special provisions, legal aid, National Commission for Scheduled Castes. | F1, F11 |
| S17 | Senior citizen abandoned by children | Odia | Maintenance Tribunal (Senior Citizens Act 2007) and Elderline 14567. | F1 |
| S18 | Phone stolen | Telugu | CEIR/Sanchar Saathi block, plus e-FIR for theft. | F1, F11 |
| S19 | Builder delay | English | RERA. Consumer commission as an alternative. | F1 |
| S20 | Chit fund / Ponzi collapse | Bengali | Economic offences wing. Many victims, so the campaign linker applies. | F1, F8 |
| S21 | Drug peddling near a school | Punjabi | Police and the MANAS 1933 narcotics helpline. Option to report anonymously. | F1, F11 |

> Every helpline number here must be checked against an official source before shipping (marked VERIFY in content files).

## 4. Product surfaces

- **A. Citizen "Right Door"** (mobile-first web app, under 200 KB, works on 2G)
  - Choose a language (or it is auto-guessed from the script), then describe the problem.
  - Shows up to 3 doors with "why" (the nearest example complaints), plus next steps, rights cards, a documents checklist and helplines.
  - A copy/WhatsApp/print slip.
  - Icon picker for low-literacy users.
- **B. Assisted Intake** (CSC, PLV, NGO, call-taker)
  - Same engine with a keyboard-first fast form.
  - Optional raw voice-note attachment for a human.
  - Prints a slip in the citizen's language with the Zero FIR rights text: "show this at the police station".
- **C. Desk Console** (police, cyber cell, grievance cell)
  - Inbox sorted by unit and urgency.
  - Duplicate and repeat badges, linked-campaign badge.
  - Meaning bridge for languages the officer can't read.
  - One-click override, which feeds back into routing.
  - Sensitive cases masked.
  - Audit trail.
- **D. Oversight Radar**
  - Rising clusters by week, new unmatched themes, top unresolved repeats.
  - Campaign map (states and languages per scam).
- **E. Engine API**: `/route`, `/link`, `/similar`, `/explain`, with taxonomy loaded from **packs** (YAML): police, cyber, municipal, consumer, legal aid, per state. A new department adds a pack, not code.

## 5. Engine features

Everything uses Param 2 vectors plus plain, non-AI code: rules, regex, arithmetic, BM25.

| ID | Feature | How (no second model) |
|---|---|---|
| **F1** | Door routing | Each door has three **views**: (a) official mandate text, (b) 10–20 example complaints in 2+ languages, (c) "not this door" counter-examples. The query is embedded with an instruction. Score = max similarity per view, combined. **kNN voting** over examples, plus a margin between the top-2 doors. Thresholds tuned **per language** on the dev set (the model's similarity scores vary across languages). |
| **F2** | One complaint, many doors | Rule-based clause split (। . ? ! and/aur/और/तथा/ani…). Route each clause, then merge the doors with reasons per clause. Also run the whole text. |
| **F3** | Clarify, don't guess | When the top-2 margin is under a threshold, look up a hand-written **confusion-pair table** (e.g. cyber fraud vs bank dispute) and ask a pre-written multiple-choice question in the user's language. Re-route with the answer. |
| **F4** | Safety overrides | Crisis prototypes (self-harm, imminent violence, child in danger, sexual assault, missing person) plus a multilingual crisis word list. **Asymmetric**: a low bar to escalate, and crisis cases can never land on "no answer". Fixed top banner with 112/14416/1098/181. |
| **F5** | Urgency score 0–3 | Similarity to urgency prototypes, plus rule signals: time words (abhi, just now, आज, இன்று…), a money amount, minors, weapons, ongoing threat. |
| **F6** | Golden-hour lane | Cyber financial fraud plus recency gives 1930 first, a 4-item checklist, and "ask your bank to freeze". |
| **F7** | Repeat detection | Same complainant (hashed phone/ID) plus similarity ≥ τ plus same door means a **repeat**. Shows the count and age, and **escalates** after N repeats or X days. Different people about the same thing is handled by F9. |
| **F8** | Scam campaign linker | Regex extracts phone numbers, UPI IDs (`x@bank`), URLs/domains, bank accounts, IFSC, app names (gazetteer) and amounts. Builds an **entity graph** plus semantic edges for the same modus operandi (similarity ≥ τ_mo). Connected components become campaigns, each showing states, languages, total loss and first/last seen. |
| **F9** | Incident merge | Semantic similarity plus a time window plus a location string match (pincode/district gazetteer) gives one incident with many reports. |
| **F10** | Meaning bridge | For an officer who can't read the script: the door label in the officer's language, the **3 nearest example complaints written in the officer's language**, the extracted fields, and a **rule-based transliteration** into the officer's script (Aksharamukha / indic-transliteration) so names and places are readable. No translation. |
| **F11** | Rights and next-steps cards | Curated, cited, static content per door per language: Zero FIR, e-FIR, legal aid eligibility (LSA Act s.12), documents to carry, timelines. Shown, never generated. |
| **F12** | Open-set discovery | Complaints below every door's threshold go to an "unmatched" pool and are clustered weekly. Oversight names a cluster, which becomes a new door or examples. Also powers the radar. |
| **F13** | Conflict-of-interest guard | A "complaint against an official/police" door with a high-priority rule: it overrides the station door and goes to the SP, the Police Complaints Authority or anti-corruption. |
| **F14** | Law lookup (stretch) | Retrieve BNS/BNSS sections (official English and Hindi texts) as "possibly related sections". Clearly not legal advice. |
| **F15** | Learning from officers | An override appends the complaint as a new example for the correct door. Routing improves instantly with no training. Changes are versioned and reversible. |
| **F16** | Privacy | Regex PII masking (phone, Aadhaar pattern, account numbers, emails) in shared views. Sensitive doors (sexual violence, POCSO, DV) are restricted to their desk. Data minimisation. Can run on-prem from the open weights (DPDP Act angle). |
| **F17** | Input quality | Too short, gibberish (script/character rules) or "not a complaint" (similarity to non-complaint prototypes such as greetings, tests, ads) gets a gentle prompt. Rate limiting stops floods. A flood of near-identical texts is flagged for a human (a spam campaign or a real mass incident). |

## 6. Workarounds for the restricted items (safe now; riskier ones wait for the Doubts answers)

### Voice input (any speech recognition is a model, so not allowed)
1. **Assisted mode**: a human (CSC operator, paralegal, call-taker, desk officer) types what they hear. This is how intake already works in India, and it is fully within the rules.
2. **Raw voice note** attached to the complaint for a *human* officer to listen to. Never transcribed.
3. **IVR/DTMF tree** ("press 1 for money fraud…") generated from the same taxonomy: no AI, and it works on any phone. We ship a clickable simulator plus the tree as JSON, ready for any IVR system.
4. **Icon picker** (pictograms per door group) narrows the doors before any text.
5. *Ask in Doubts*: the user dictating with their own phone keyboard (Gboard etc.) happens outside our product. Until confirmed, we neither mention nor rely on it.

### Translation (no translation model inside the product)
1. **We don't translate; we match meaning across languages.** That is exactly what the model is for.
2. **All output is curated content** stored per language. Sources are official multilingual material (NALSA, cybercrime.gov.in, RBI, state police), with Hindi and English written by us. Fallback chain: user's language, then Hindi, then English, with universal icons and helpline numbers always shown.
3. **Meaning bridge** (F10) for officers: examples instead of a translation.
4. **Transliteration** (rule-based, deterministic) lets an officer *read* a script. It is not translation.
5. *Ask in Doubts*: is build-time machine translation of **static** UI text and cards allowed if labelled and reviewed? Until confirmed, no.

### Language detection (no langdetect or fastText)
1. **Explicit language picker** (also sets the output language), remembered on the device, with a default from the browser locale.
2. **Unicode script blocks**: Devanagari, Bengali-Assamese, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Ol Chiki (Santali), Meetei Mayek, Perso-Arabic, Latin.
3. **Hand-written rules within a script**: Assamese has ৰ/ৱ; Marathi has आहे/च्या/मध्ये; Nepali has छ/को/हो; Hindi has है/का/में; Urdu vs Sindhi/Kashmiri by their extra letters; Hinglish by a romanised function-word list (hai, nahi, mera, kya…). Deterministic and documented, and their accuracy is reported in the evaluation.

### Reranking (no reranker; /v1/rerank and /v1/score are never called)
1. **Multi-view max-similarity** with the same model (mandate, examples, counter-examples).
2. **Two-stage using one model**: recall with the first 256 dimensions, then rescore with the full vector. Same embedding call, sliced.
3. **Hybrid fusion with BM25** (a lexical formula, not a model) via reciprocal rank fusion. Kept only if the ablation proves it helps.
4. **Rule boosts**: entity overlap, location/time match.
5. **Clarifying questions** (F3) instead of a reranker.

## 7. Saving the API budget (100 per key)

> First check the dashboard: is "100" requests, credits/₹ or thousands of tokens? The plan below works for the worst case of 100 requests.

- **Phase 0: no API.** Run the **open weights** (`bharatgenai/Param2-Embedding-1.4B`, Apache-2.0; HF gated: click "agree" and use an HF token) on a free GPU.
  - Options: **Kaggle** (2× T4, 30 h/week), **Colab** T4, or raigad if it's reachable (it timed out today, possibly needs the campus network/VPN).
  - This laptop can't run it: no GPU, about 3 GB RAM free, and `/home` is 100% full with 2.1 GB left.
  - Use the Transformers path with `dtype=float16` on T4, because T4 and the 2080 Ti lack fast bf16.
  - Output: an **embedding factory** notebook that writes `vectors.npy` plus a manifest (text sha256, instruction, dims, model revision, dtype).
- **Phase 1: probe with 1–3 API calls.**
  - One request with a **list** of about 32 fixed parity sentences, including the `instruction` and `dimensions` fields.
  - This tells us: whether a batch counts as one request, the response `usage` field (the cost unit), and **parity** with the local vectors (expect cosine ≥ 0.99).
- **Phase 2: decide.**
  - If parity holds, keep the open-weight index and declare it plainly in the README.
  - If budget allows, re-embed the final knowledge base through the API in a few large batches so "the event API" is literally the source.
- **Phase 3: live queries.**
  - Through the API only during final testing, behind a sha256 **cache** (the same text never costs twice).
  - A **budget guard** keeps a counter file with a hard stop at 80% and a dry-run mode.
  - Every call is logged, which also produces the "every model call" table for the README.
- **After 6 pm the API dies**, and judges look later (results 18 or 22 Dec). The live demo switches to **self-hosted** weights.
  - Free option: a Hugging Face Space (CPU, 16 GB RAM) running the model in fp32 for queries only (about 1–3 s per query); the knowledge-base vectors are precomputed.
  - Fallback: an offline mode with precomputed vectors for about 100 demo queries, plus a screen recording.
- *Ask in Doubts*: is self-hosting the open weights OK for development and for the post-deadline demo? It is the same model, and our rules reading says yes.

## 8. Evaluation design ("your benchmark is lying" proof)

**Data:**
- **Knowledge base**: doors, mandates and examples. Kept strictly separate from the test data.
- **Dev set** for tuning thresholds, and a **locked test set** that is used once at the end.
- **Team-written** Hindi, English and Hinglish complaints.
- **Crowd-written** complaints from friends via a Google Form, in their native languages. Goal: 8+ languages and 20 complaints each.
- **IN22-Conv** (CC-BY-4.0, 1,503 sentences × 23 languages, expert translated): a cross-lingual sanity matrix covering all 22 languages. Labelled as general domain.
- **Robustness copies**, generated by rules: typos, missing matras, romanisation, code-mixing, truncation, ALL CAPS, emoji/SMS-speak.
- **Hard negatives** for duplicates: same scam type but a different incident; same words but a different meaning.

**Metrics:**
- Routing: top-1/top-3 accuracy and macro-F1, **per language**.
- **Severe-misroute rate**, from a cost matrix (e.g. assault sent to the consumer door counts as severe).
- **Crisis recall** (target: 100%).
- Abstain-versus-accuracy curve.
- Duplicate and repeat precision/recall/F1.
- Campaign purity and completeness.
- Language-ID rule accuracy.
- Latency, and API calls used.

**Baselines and ablations:**
- Majority class; keyword/BM25.
- Instruction vs no instruction.
- 2048 vs 1024 vs 256 dimensions.
- Mandate-only vs examples-only vs multi-view.
- With vs without hybrid; with vs without clarify.

**Honesty:**
- A failure gallery.
- Limitations stated plainly (team-written data, small crowd set, Manipuri weak per the model card).
- Scripts to reproduce every number.

## 9. Scale, sovereignty, robustness

- **Volume math**: 24 lakh cyber complaints a year is about 6,600 a day, or 0.08 per second. CPGRAMS receives about 1.4 lakh a month. **One modest GPU covers national volume.** Param 2 does 688 docs/s on an H100 (model card); a T4 is lower but still far above need.
- **Storage**: 1 crore complaints × 256 dimensions × fp16 is about 5 GB. HNSW (FAISS) gives millisecond search.
- **Sovereign/on-prem**: open weights under Apache-2.0 run inside a state data centre, so no citizen data leaves (DPDP Act).
- **Packs per state/department** (YAML): doors, examples, helplines and content per language. Adding a state means adding data, not code.
- **Accessibility**: large fonts, high contrast, screen-reader labels, icons, under 200 KB pages, an offline-capable PWA, and an SMS/WhatsApp-sized slip.
- **Trust**: every route shows its reasons (nearest examples plus scores), an audit log, officer overrides recorded, and a "this is not legal advice" notice.
- **Abuse resistance**: rate limits, flood detection (F17), and no LLM, so no prompt injection.

## 10. Scope tiers (to finalise)

| Tier | Items |
|---|---|
| **MUST** (the submission stands on these) | F1 routing (multi-view, kNN, per-language thresholds) · F4 safety overrides · F5/F6 urgency and golden hour · F7 repeat-means-escalation · F8 campaign linker · F11 cards (Hindi/English plus helplines) · F16 masking · Citizen UI · Desk Console · evaluation suite · README with the model-call table · budget guard and cache |
| **SHOULD** | F2 multi-door · F3 clarify · F13 conflict guard · F10 meaning bridge plus transliteration · F15 learning loop · F17 input quality · Assisted mode plus slip · language/script rules · Radar (basic) |
| **COULD** | F9 incident merge · F12 open-set discovery · F14 BNS lookup · IVR simulator · icon picker · per-state pack demo |
| **ROADMAP** (README only) | WhatsApp/SMS/IVR channels · CCTNS/NCRP/CPGRAMS integration · state rollouts · more crowd-sourced languages |

## 11. Draft door taxonomy (v0, about 30 doors)

**Police side**
- Emergency (112)
- Local police station: theft, assault, threats
- Cyber financial fraud (1930, cybercrime.gov.in)
- Cyber non-financial: harassment, fake profile, sextortion
- Women safety (181/112)
- Domestic violence (Protection Officer, PWDVA)
- Child protection (1098, POCSO)
- Missing person
- Road accident/traffic
- Lost/stolen phone (CEIR) plus e-FIR
- Economic offences (chit fund/Ponzi)
- Human trafficking/bonded labour
- Drugs (MANAS 1933)
- SC/ST atrocity
- Complaint against police/officials (SP, Police Complaints Authority, anti-corruption)

**Non-police side**
- Consumer (NCH 1915, e-Daakhil)
- Banking/digital payments (RBI CMS)
- Insurance (Bima Bharosa)
- Telecom fraud calls (Chakshu, Sanchar Saathi)
- Labour/wages (Samadhan)
- Municipal civic
- Electricity
- Land/revenue
- Rent/tenancy
- Family/matrimonial (family court, mediation)
- Senior citizen maintenance (Elderline 14567)
- Real estate (RERA)
- Government services/schemes (CPGRAMS)
- Mental health crisis (Tele-MANAS 14416)
- Free legal aid (NALSA 15100, Tele-Law)
- Not a complaint

*(VERIFY every number and URL.)*

## 12. Questions for the Techfest Doubts section

1. May we run the **open Param 2 Embedding weights** (HF `bharatgenai/Param2-Embedding-1.4B`) ourselves for development and for a live demo after the API closes? It is the same model.
2. Is a **trained lightweight classifier on top of Param 2 vectors** (e.g. logistic regression) allowed, or only similarity/kNN? (Our default is kNN.)
3. Are non-AI algorithms fine: **BM25** lexical scoring, clustering (HDBSCAN/agglomerative), rule-based transliteration?
4. May **static UI text and info cards** be machine-translated *at build time* (labelled, reviewed), with no translation inside the product?
5. Does a user dictating with **their own phone keyboard** count as a model in our product?
6. Is the deadline 6 pm or 9 pm on 17 Dec? (The BharatGen GitHub checklist says 9 pm.)
7. Does a batched request (a list of inputs) count as one unit of the 100-unit API budget?
