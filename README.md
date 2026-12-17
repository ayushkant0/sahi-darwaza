# Sahi Darwaza · सही दरवाज़ा

**Write your problem in any Indian language. Sahi Darwaza tells you which door to knock on: police station, cyber cell, consumer forum, labour office or free legal aid. It also connects complaints that belong together.**

[![Model](https://img.shields.io/badge/AI%20model-Param%202%20Embedding%20only-252b8f?style=flat-square)](#every-model-call) [![No LLM](https://img.shields.io/badge/LLM%2Ftranslation%2Fspeech-none-5a5d82?style=flat-square)](#every-model-call) [![Languages](https://img.shields.io/badge/routing-hi%20·%20en%20·%20Hinglish%20%7C%2022%20langs%20cross--lingual-f5a600?style=flat-square)](#languages-tested) [![Licence](https://img.shields.io/badge/licence-Apache--2.0-blue?style=flat-square)](#credits-and-licences)

BharatGen Embeddathon 2026 · Techfest, IIT Bombay. **Param 2 Embedding is the only AI model in the product.** It finds and shows the right door. It never writes text.

**In 30 seconds**

| | |
|---|---|
| **Problem** | People don't know which office handles their problem, so they are sent from place to place. After an online fraud, the first hour (when calling 1930 can freeze the money) is lost. |
| **You do** | Write the problem in your own words, in any Indian language, English or Hinglish. |
| **You get** | The right door (out of 31), the number to call, what to take with you, and a slip to show at the police station. If it is not sure, it asks one simple question. Danger always shows **112** first. |
| **AI inside** | Only Param 2 Embedding, which compares meanings. No chatbot, no translation, no speech model. |
| **Try it** | [Replay demo](https://ayushk500-sahi-darwaza.static.hf.space/) (no install) · slides ([PDF](extra/Sahi_Darwaza_slides.pdf), [PPTX](extra/Sahi_Darwaza_slides.pptx)) · [results](#results) |

![Citizen page on a phone: a complaint routed to its door, with the helplines, the checklist and the slip.](extra/screenshots/citizen_hi_mobile_result.png)

![Department desk: inbox sorted by door and urgency, with repeat and campaign badges (synthetic data).](extra/screenshots/desk_en_desktop.png)

## The problem, with one example

India's grievance and justice system often fails at the first step: **intake**.

- People don't know which door to knock on.
- Police stations turn people away over "jurisdiction", even though BNSS §173 requires a **Zero FIR**.
- Matters that never needed police end up at the police station.
- Victims of the same scam file separately in different states and languages, so nobody connects them.
- A person who complains a fifth time is discarded as a "duplicate".

> **Example.** A retired teacher in Nagpur types in Marathi:
> *"एक तासापूर्वी व्हिडिओ कॉलवर एक माणूस CBI अधिकारी असल्याचे सांगत होता. त्याने मला धमकावून १ लाख २० हजार रुपये ट्रान्सफर करायला लावले."*
> (Real output of the running product on this exact text: language detected `mr`, door `cyber_financial_fraud`, golden hour on.)
>
> Sahi Darwaza shows:
> 1. 🔴 **Golden hour: call 1930 now** and report on cybercrime.gov.in, with a checklist (transaction ID/UTR, time, account, screenshots).
> 2. Door: **Cyber financial fraud** (not the local police station queue). Free help: **15100** (NALSA legal aid).
> 3. A **slip** in Marathi script/Hindi/English to show at any police station, with the Zero FIR right printed on it.
>
> On the desk side, complaints that share a phone number, UPI ID or website are **linked** across languages, so the desk sees one scam campaign instead of many separate cases (see the synthetic desk inbox and the linking numbers in [Results](#results)).

## What it does

- **Routes:** reads a complaint in any of 22 Indian languages, English or Hinglish, and sends it to the right door out of 31.
- **Never leaves you without help:** if it isn't sure, it asks one clarifying question instead of guessing. A crisis (self-harm, a child in danger, violence happening now) always shows emergency numbers first.
- **Connects** repeat complaints (a repeat means unresolved, so it escalates instead of discarding) and scams that share a phone number, UPI ID or website across languages.

## Who it's for

| Who | What they get |
|---|---|
| **Citizens** on a phone: elderly people, women, migrants, students | "Where do I go, what do I bring, what are my rights?" Shown in Hindi/English with language-free helpline numbers, from a complaint written in their own language |
| **Assisted intake**: CSC/Tele-Law operators, legal-aid paralegals, NGOs, 112/1930 call-takers | The operator types what they hear and gets the door plus a printable/WhatsApp **slip** (people who can't type are served this way) |
| **Department desks**: police help desk, cyber cell, grievance cell | A sorted inbox by door and urgency, with repeat and campaign badges, sensitive cases masked, and one-click override |

## Try it

**Replay demo (always on, free):** https://ayushk500-sahi-darwaza.static.hf.space/. This is the real interface with **recorded** answers of the real engine, for 26 example complaints in 15 languages and scripts (including friends' Telugu and Maithili messages). Pick one from the list at the top. It is built by `scripts/build_replay.py` and calls no model. To type your own text, run the live app as described next.

**Full guide to every page and button:** [`docs/GUI_GUIDE.md`](docs/GUI_GUIDE.md).

**Live app:** run it on any laptop with the open Param 2 weights ([How to run](#how-to-run), CPU only, ~8 GB RAM). It keeps working after the event API closes, because the local weights give the same vectors as the API ([parity](#every-model-call)). Pages: `/` citizen, `/assist` assisted intake, `/desk` department desk, `/radar` oversight, `/ivr` phone menu, `/about`.

Try these (copy-paste):

| Language | Text | Expected door |
|---|---|---|
| Hinglish | `mera beta school se ghar nahi aaya, 8 baj gaye, kahin nahi mil raha` | Missing person (crisis banner first) |
| Hindi | `ठेकेदार ने दो महीने से मज़दूरी नहीं दी` | Labour office, **not police** |
| English | `ATM didn't give cash but ₹10,000 was debited, bank not refunding for 12 days` | Bank → RBI ombudsman (**not** cyber fraud) |
| Tamil | `என் கைப்பேசி இன்று காலை பேருந்தில் திருடப்பட்டது` | Lost/stolen phone (CEIR block) |
| Bengali | `বাড়িওয়ালা আমার জমা দেওয়া টাকা ফেরত দিচ্ছে না` | Rent/tenancy (deposit) |

> Demo data note: the desk inbox is **synthetic** (clearly labelled). Please don't type real names or numbers.

---

## How it works

```mermaid
flowchart LR
  T["Complaint text<br/>(any language / script)"] --> N["Rules: normalise, script → language guess,<br/>split clauses, extract phone/UPI/URL/₹/time"]
  N --> E["Param 2 Embedding<br/>1 request (full text + clauses)"]
  E --> C{"Crisis?<br/>prototypes + word lists"}
  C -- yes --> B["Emergency banner first<br/>(112 / 14416 / 1098 / 181)"]
  C --> R["Route: similarity to each door's<br/>mandate + examples + counter-examples<br/>(kNN vote, top-1 vs top-2 margin)"]
  R -- "margin small" --> Q["Ask 1 clarifying question<br/>(pre-written, no AI)"]
  R --> D["Top 3 doors + reasons<br/>+ cards (next steps, documents, rights)"]
  D --> S["Slip: print / WhatsApp<br/>with Zero FIR text"]
  D --> K["Desk store"]
  K --> L["Repeat → escalate<br/>Shared phone/UPI/URL + similar MO → campaign"]
```

- **The only model is Param 2 Embedding.** Everything else is plain code: Unicode script ranges, regex, word lists, cosine similarity, kNN voting, margins, graph connected components, and rule-based transliteration.
- **Knowledge pack** (`data/packs/core/`): 31 doors, each with an official mandate, 12–16 example complaints (hi/en/Hinglish) and 2–4 "not this door" counter-examples. It also holds crisis prototypes, clarifying questions, and cards per door with official source links. Adding a department means adding data, not code.
- **Why it works across languages:** Param 2 puts a Tamil complaint and a Hindi example of the same problem close together, so ~500 Hindi/English examples route complaints in other languages too: cross-lingual matching is ≥ 92% top-1 in 19 of 22 scheduled languages (IN22).

## Every model call

**Param 2 Embedding (`param2-embedding`, BharatGen) is the only model.** All calls go through one file, [`src/sahi/embed/`](src/sahi/embed/). It caches by `sha256(model | instruction | text)` and logs every network call to `data/runtime/model_calls.jsonl`. A live count is at `GET /api/model-calls`.

| # | When | Text sent | Endpoint | Calls | Cached? |
|---|---|---|---|---|---|
| 1 | Build the index (`scripts/build_index.py`, once) | Door mandates (en/hi), example and counter-example complaints, crisis and urgency prototypes. Documents get **no** instruction. | `POST /v1/embeddings` | 925 texts in 29 requests (batches of 32) | Yes, on disk. The app never re-embeds the pack at start-up. |
| 2 | Each analysis (`POST /api/analyze`) | The user's complaint, plus up to 6 clauses if it is long, with instruction `"Retrieve text based on user query."` | `POST /v1/embeddings` | **1 request** with 1–7 texts; **0** if seen before | Yes |
| 3 | Clarifying answer, desk submit, officer override (learning) | Nothing new: these reuse the vector from #2 | — | **0** | — |
| 4 | Synthetic desk inbox (`data/demo/`, once) | 385 synthetic complaints (348 distinct texts; repeats share a vector) | `POST /v1/embeddings` | 348 texts in 11 requests | Yes |
| 5 | Evaluation (`python -m evaluation.run`) | Dev and test complaints, IN22 sentences, robustness variants | `POST /v1/embeddings` | 1 request per complaint (batched for IN22) | Yes |
| 6 | Parity check (`scripts/parity_check.py`) | 16 fixed sentences (en, hi, Hinglish, Tamil, Bengali, Santali), sent to both the event API and the open weights | event API + local | **1 API request** (265 tokens) | — |

**Where the model runs.**
- Two backends serve the **same open-weight model**, and the code path is identical:
  - the BharatGen event API (`https://api-3cf4b59f.bharatgen.com/v1`), used for one parity request;
  - [`bharatgenai/Param2-Embedding-1.4B`](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) (Apache-2.0), served by `scripts/local_embed_server.py` with the same `/v1/embeddings` request shape.
- Parity on 16 sentences in 6 languages/scripts: mean cosine **0.99999** (min 0.99998) between API and local vectors; pairwise-similarity Spearman 0.9999. Same at 1024 and 256 dimensions. Report: [`evaluation/results/parity_api_vs_local.json`](evaluation/results/parity_api_vs_local.json) (from `scripts/parity_check.py`).
- Event API used in total: **1 request, 265 tokens, cost 0.0265 of the 100 credit**. Everything else ran on the identical open weights, locally.

**Not model calls** (plain code, listed so nothing is hidden):
- Unicode script-range language guess, plus function-word rules.
- Regex entity extraction: phone, UPI, URL, account, IFSC, ₹ amount, time words.
- PII masking.
- Clause splitting on punctuation and conjunctions.
- Cosine similarity, kNN vote and margins.
- Crisis/urgency word lists.
- The connected-components campaign graph, and average-linkage clustering of Param 2 vectors (scikit-learn `AgglomerativeClustering`, a plain distance algorithm, not a model) to suggest new themes on the radar.
- Rule-based transliteration (`indic-transliteration`).
- BM25 is used **only as an evaluation baseline**; it does not run in the product.

**Never used anywhere:**
- LLMs, translation models or APIs.
- Speech recognition (including the browser's).
- Language-ID models (langdetect/fastText/cld3).
- OCR, re-rankers, other embedding models.
- `/v1/rerank`, `/v1/score`.

**Check it yourself:** `python scripts/audit_rules.py` is a static scanner (stdlib only, no network). It fails if any of the following appears anywhere in the published repo:
- an LLM, other embedder, re-ranker, speech, translation, language-ID or OCR library;
- a browser AI API;
- a call to any endpoint except `/v1/embeddings`;
- an HTTP model call outside `sahi.embed`;
- a secret.

It also runs as a test (`tests/test_rules_audit.py`).

## Languages tested

Every product input language is accepted: the 22 scheduled languages, English and Hinglish. The UI and the cards are in **Hindi and English**. Helpline numbers and icons are language-free.

Two kinds of evidence, kept apart:

**1. Routing (31 doors), Hindi / English / Hinglish.**

| Language | Script | Dev set (AI-drafted, used for tuning) n · top-1 · top-3 | Human-written test (teammate) n · top-1 |
|---|---|---|---|
| Hindi | Devanagari | 67 · 92.5% · 97.0% | collection in progress |
| English | Latin | 77 · 92.2% · 93.5% | collection in progress |
| Hinglish | Latin | 65 · 83.1% · 84.6% | 6 · 50.0% (3 misses shown below) |
| **Telugu** | Telugu | none (the pack has **no Telugu examples**) | **12 · 83.3%** (top-3 91.7%) by a native speaker |
| Maithili | Latin | none | 1 · 0% (abstained: romanised Maithili) |

**2. All 22 scheduled languages (IN22-Conv, AI4Bharat, 100 sentences each):** Param 2 matches a sentence to its own English translation at top-1 **≥ 92% in 19 of 22 languages** (Kashmiri 83%, Santali 88%, Manipuri 56%), and our rule-based language guess is right **95.2%** of the time on average. Because routing compares meaning, not words, a Tamil or Bengali complaint lands near the Hindi/English examples of the same problem (see the Tamil and Bengali rows in [Try it](#try-it)). Full table: [`evaluation/REPORT.md`](evaluation/REPORT.md).

For the submission form, **"Languages tested on" = Hindi, English, Hinglish, Telugu** (routing on human-written complaints), **plus all 22 scheduled languages for cross-lingual matching** (IN22).

## Results

Full report: [`evaluation/REPORT.md`](evaluation/REPORT.md). Every number is reproducible with `python -m evaluation.run`.

- **Human-written test data:** the teammate's list, collected over WhatsApp, is locked (`data/eval/test_team.jsonl`) and labelled with the door the writer chose. A friend wrote 12 Telugu complaints, each under a title of their own (for example "ఇంట్లో దొంగతనం", theft at home). We assigned the door from that title only, and the title is not part of the test text (`data/eval/crowd_labelled.jsonl`, `label_source` on every row). One Maithili message is labelled by us. More replies re-run in one command: `python -m evaluation.convert_whatsapp && python -m evaluation.run`.
- **Dev set:** 209 AI-drafted complaints used to tune thresholds. It is **not** a test score and is shown only so you can see the baselines and the effect of each rule.
- Leakage check: every dev complaint is compared to the 527 pack examples (shared 5-grams, trigram Jaccard); 24 share at least one 5-gram, max Jaccard 0.55. Listed in the report.

| Metric | BM25 keyword search | **Sahi Darwaza** |
|---|---|---|
| Right door, top-1 (31 doors), **dev**, n = 209 | 64.6% (best view) · 81.8% (one doc per door) | **89.5%** (95% CI 85–93%) |
| Right door in top 3, dev | 84.2% · 92.8% | **92.8%** (raw door scores: 98.1%) |
| **Severe misroute** (e.g. assault sent to a civil office), dev ↓ | 2.4% · 2.9% | **1.0%** |
| **Crisis recall**, dev (crisis complaints that got the emergency banner) | — | **13 / 13**, false alarms 6.6% |
| Right door, top-1, **human test** (teammate, Hinglish), n = 6 | 33.3% | **50.0%** (n is far too small to conclude anything) |
| Right door, top-1, **human test** (friends: 12 Telugu + 1 Maithili), n = 13 | **7.7%** | **76.9%** (top-3 84.6%; Telugu alone 10/12) |
| Scam campaign linking on the synthetic inbox (6 gold campaigns, 349 complaints) | — | precision **1.00**, recall 0.81, F1 **0.90** |
| Abstains or asks a question instead of guessing, dev | — | 7.7% abstain, 2.4% clarify |
| Latency per analysis, CPU, open weights, uncached (mean / p95) | — | **638 / 968 ms** (cached: 4 / 10 ms) |

**The 3 human-test misses**, unedited. We keep the writer's label even where our answer is defensible:
- "Traffic police ne overspeeding ka galat chalan kata" → we said *road/traffic*; label *local police*.
- "1000 do nahi to bag me smuggling ka saman rakh kar andar kar dunga" (a policeman threatening) → we said *complaint against police*; label *local police*.
- "Galti se 20000 bhej diye, QR scan karke 19800 return kar do" (a scam message) → we asked *fraud or bank error?* with *bank* first; label *cyber fraud*.

**Measured but not used** (dev, forced top-1 from raw door scores): 1024 dims 91.9% vs 2048 dims 89.0%, within noise, so we kept full size; no query instruction 89.5%; mandates only 74.2%, so the example complaints matter; dropping counter-examples 90.0%.
**Robustness** (dev, rule-generated noise): typos −1.5 pts, SMS spellings/emoji +1.4, code-mixing 0, missing matras −10.4, **romanising Hindi −28.8** (biggest weakness), truncation −5.9.
**Where it fails:** the failure gallery in [`evaluation/REPORT.md`](evaluation/REPORT.md) lists every miss.

### Safety stress tests: emergencies and false alarms

A wrong emergency banner scares people and floods desks. A missed one is worse. So we measured both on three extra sets of hard cases, using `python -m evaluation.stress`. They contain figurative "violent" words ("bijli wale ne jaan nikaal di"), old incidents, old fraud losses, real emergencies (often phrased indirectly), fresh fraud, and look-alike doors.

All three sets were written by separate AI agents that could not see our pack or dev set. **Sets 1 and 2 were then used to find and fix errors. Set 3 was written after all fixes and measured once, so set 3 is the honest number.**

| Set | n | Top-1 door | Crisis recall | Crisis false alarms | Golden-hour recall | Golden-hour false alarms |
|---|---|---|---|---|---|---|
| 1 (used for fixes) | 181 | 88.9% | 36/36 | 2.1% | 18/20 | 0/161 |
| 2 (used for fixes) | 150 | 83.3% | 31/35 | 0.0% | 13/15 | 1/135 |
| **3 (unseen)** | 150 | **80.0%** | **23/40** | **1.8%** | **12/15** | **3/135** |
| 3, engine before these fixes | 150 | 79.3% | 22/40 | 2.7% | 12/15 | 5/135 |

What we changed (17 Dec):
- Removed keywords that fired on ordinary complaints ("gayab", "mil nahi raha", "phone band", "kho gaya", "goli", "zabardasti").
- A prototype-only alarm now needs the router to agree.
- An emergency door on top, plus "happening now" wording, raises the banner.
- An incident mentioned only with an old date ("do saal pehle") no longer raises one.
- The golden-hour alert no longer fires on old losses ("pichhle saal", "mahina ho gaya"), on "abhi tak" ("till now") or on "no money lost".

**Honest result:** false alarms fell. On unseen text, the detector still misses about 4 in 10 emergencies that are described indirectly, child-protection cases most often. So the design does not rely on it:
- Every page shows a permanent **"In danger? Call 112"** bar.
- Most missed emergencies are still routed to an emergency door, whose card lists its helpline: 14 of the 19 misses on set 3 before the last change.

## Limitations

- **Output is in Hindi and English only.** A Tamil user is routed correctly from Tamil text, but reads the cards in English/Hindi. Helpline numbers and icons are language-free. Translating cards needs human translators; we did not use machine translation.
- **Knowledge-pack examples were drafted with AI help** (527, all marked `ai-drafted`) and spot-checked by us. The human test sets (team, friends) are human-written. The two are kept apart and checked for overlap. The dev set and the three safety stress sets are AI-drafted and labelled as such.
- **Small test set** in most languages (see n above). **Manipuri** is weak in the model itself (model card), and **romanised text is the weakest input**: machine-romanised Hindi drops top-1 by 29 points on dev (Hinglish as people really type it does better: 83%). Romanised Tamil/Bengali was not measured.
- **Emergency detection is word- and example-based.** On unseen text it catches about 6 in 10 indirectly described emergencies (see [stress tests](#safety-stress-tests-emergencies-and-false-alarms)). The 112 bar is therefore always visible, and we would add many more real (anonymised) emergency messages before any deployment.
- **Very short complaints** ("fraud", "paisa gaya") get a clarifying question, not a door.
- **Not legal advice.** It points to the right office and the citizen's rights; officers decide.
- **Helpline numbers and URLs** were checked against official pages on 17 Dec 2026 (85 of 89 confirmed; the 4 unconfirmed are marked `verified: false`). Unverified items are hidden.
- **No voice input**, because speech recognition is a model. People who can't type are served through **assisted intake** (an operator types what they hear) and the icon picker.
- **The desk demo inbox is synthetic.** Repeat detection needs a complainant reference, such as a hashed phone number, which a real portal provides.

## Future plans

- **Plug into existing portals** as an API (`/api/analyze`): CPGRAMS, state police citizen portals, NCRP/1930, 112 dispatch, Tele-Law CSCs. Intake gets better without anyone switching apps.
- **On-premise and sovereign:** the open weights run inside a state data centre, so no citizen data leaves (DPDP Act). Measured on a 20-core CPU: ~0.5 s per complaint and ~4 complaints/s in batches, which covers national volume: ~6,600 cyber complaints a day is under 0.1 per second.
- **Channels:** WhatsApp/SMS. An IVR "press 1 for money fraud" tree built from the same door taxonomy (`ivr.yaml`, try it at `/ivr`), so it works on any phone without AI.
- **Packs per state and department,** with local helplines and offices, and cards translated by human translators into all 22 languages.
- **Officer feedback loop:** each override becomes a new example, so routing improves without training.
- **Oversight radar:** rising complaint themes, unresolved repeats, cross-state scam campaigns for SPs, DLSA and I4C.

## How to run

Requires Python 3.11+ and ~8 GB RAM (the model runs in fp32 on CPU; no GPU needed).

```bash
git clone https://github.com/ayushkant0/sahi-darwaza && cd sahi-darwaza
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add HF_TOKEN (the model repo is gated: click "agree" on Hugging Face first)

# 1. Start the open-weight Param 2 server (downloads ~6 GB once)
python scripts/local_embed_server.py --port 8811 &
# 2. Build the index (embeds the knowledge pack once; cached)
python scripts/build_index.py
# 3. Run the app
uvicorn sahi.app.server:app --port 8000      # open http://127.0.0.1:8000
# 4. Reproduce the evaluation
python -m evaluation.run --backend local
pytest -q                                      # unit tests (no model needed)
```

**Department desk:** with no PIN it opens only on the same machine (`127.0.0.1`). For any shared or public deployment, set `SAHI_DESK_PIN` (and `SAHI_HASH_SALT`).

Using the event API instead (only while your team's event key is active): set `SAHI_EMBED_BACKEND=api`, `BHARATGEN_API_KEY=…` (the older name `PARAM_API_KEY` also works), `SAHI_ALLOW_API=1`.

## Repo layout

```
src/sahi/
  embed/     the ONLY place a model is called (cache + call log + budget guard)
  text/      rules: script/language guess, clause split, entity regex, PII masking, transliteration
  kb/        loads the knowledge pack and its vectors
  engine/    routing, crisis, urgency, golden hour, clarify
  linking/   repeats, duplicates, scam campaigns
  app/       FastAPI server + static pages (citizen, assisted intake, desk, about)
data/packs/core/   doors, examples, crisis, clarify, cards (with official sources)
data/eval/         human-written test data (team + crowd)
data/demo/         synthetic desk inbox (labelled synthetic)
evaluation/        evaluation code, results and REPORT.md
scripts/           local model server, index build, parity check
tests/             unit tests
extra/             slides (PPTX + PDF), screenshots, demo video
```

## Credits and licences

- **Model:** [Param 2 Embedding](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) by BharatGen (Apache-2.0).
- **Data:**
  - Door mandates, helplines and cards cite official sources: cybercrime.gov.in, NALSA, National Consumer Helpline, RBI CMS, Sanchar Saathi, state police and others. The full list is in [`docs/CREDITS.md`](docs/CREDITS.md).
  - IN22-Conv (AI4Bharat, CC-BY-4.0), used for the 22-language cross-lingual check and the language-ID rule accuracy.
- **Libraries:** FastAPI, Uvicorn, Pydantic, NumPy, PyYAML, httpx, regex, indic-transliteration, rank-bm25 (evaluation baseline only), scikit-learn (clustering of Param 2 vectors on the radar; no learned model), Transformers and PyTorch (local model server only), pytest. Versions and licences are in `requirements.txt` and [`docs/CREDITS.md`](docs/CREDITS.md).
- **Code licence:** Apache-2.0 ([`LICENSE`](LICENSE)). The Param 2 Embedding model weights are not in this repo; they are Apache-2.0 from BharatGen on Hugging Face. Helpline names and numbers are public information from the government sources listed in `data/packs/core/doors.yaml`.

## How we used AI tools (honest disclosure)

- **Code** was written with an AI coding assistant (Claude Code), which the rules allow. None of it runs inside the product.
- **Knowledge-pack content** (door descriptions, example complaints, cards) was drafted with AI help and then spot-checked by the team. Each example is marked with its source; all 527 example complaints are `ai-drafted`. Helpline numbers come from official pages.
- **The human test sets are never AI-written.** The team and native-speaker sets come from plain WhatsApp/SMS replies ([the messages we sent](docs/HELP_US_TEST.md), [the 18 situations and answer key](docs/google_form.md)). The dev set and the stress sets are AI-drafted and marked so.
- **Inside the running product: Param 2 Embedding only.**

## Team

**Team Galat Number** (a wrong-number team building the right-door app): **Ayush Kant** and **Rajiv Kumar**, IIT Bombay. In person.
