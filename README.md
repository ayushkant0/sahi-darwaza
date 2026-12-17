# Sahi Darwaza · सही दरवाज़ा

**Write your problem in any Indian language. Sahi Darwaza tells you which door to knock on: police station, cyber cell, consumer forum, labour office or free legal aid. It also connects complaints that belong together.**

[![Live demo](https://img.shields.io/badge/Live%20demo-open-0b7a5f?style=flat-square)](#try-it) [![Model](https://img.shields.io/badge/AI%20model-Param%202%20Embedding%20only-252b8f?style=flat-square)](#every-model-call) [![No LLM](https://img.shields.io/badge/LLM%2Ftranslation%2Fspeech-none-5a5d82?style=flat-square)](#every-model-call) [![Languages](https://img.shields.io/badge/tested%20in-TODO%20languages-f5a600?style=flat-square)](#languages-tested) [![Licence](https://img.shields.io/badge/licence-Apache--2.0-blue?style=flat-square)](#credits-and-licences)

BharatGen Embeddathon 2026 · Techfest, IIT Bombay. **Param 2 Embedding is the only AI model in the product.** It finds and shows the right door. It never writes text.

![TODO: screenshot. A Marathi complaint about a "digital arrest" call. Red 1930 golden-hour banner on top, "Cyber financial fraud" as the door, the 4-item checklist, and the slip.](extra/screenshots/citizen_marathi.png)

## The problem, with one example

India's grievance and justice system often fails at the first step: **intake**.

- People don't know which door to knock on.
- Police stations turn people away over "jurisdiction", even though BNSS §173 requires a **Zero FIR**.
- Matters that never needed police end up at the police station.
- Victims of the same scam file separately in different states and languages, so nobody connects them.
- A person who complains a fifth time is discarded as a "duplicate".

> **Example.** A retired teacher in Nagpur types in Marathi:
> *"एक तासापूर्वी व्हिडिओ कॉलवर एक माणूस CBI अधिकारी असल्याचे सांगत होता. त्याने मला धमकावून १ लाख २० हजार रुपये ट्रान्सफर करायला लावले."*
> <!-- TODO: replace with the exact text and output from the running product -->
>
> Sahi Darwaza shows:
> 1. 🔴 **Golden hour: call 1930 now** and report on cybercrime.gov.in, with a checklist (transaction ID/UTR, time, account, screenshots).
> 2. Door: **Cyber financial fraud** (not the local police station queue). Free help: **15100** (NALSA legal aid).
> 3. A **slip** in Marathi script/Hindi/English to show at any police station, with the Zero FIR right printed on it.
>
> On the desk side, this complaint is **linked** to [TODO n] earlier complaints in Hindi, Tamil and Bengali that share the same UPI ID. That makes one scam campaign, not [TODO n] separate cases.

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

| | Link | Works after the event API closes (17 Dec, 18:00)? |
|---|---|---|
| **Live demo** (open Param 2 weights, self-hosted) | TODO URL | **Yes.** Type anything. It runs the same open-weight model ([parity](#every-model-call)). |
| **Replay demo** (always on, static) | TODO GitHub Pages URL | Yes: [TODO n] prepared complaints in [TODO n] languages, real outputs |
| **90-second video** | [extra/demo.mp4](extra/demo.mp4) TODO | — |

Try these (copy-paste):

| Language | Text | Expected door |
|---|---|---|
| Hinglish | `mera beta school se ghar nahi aaya, 8 baj gaye, kahin nahi mil raha` | Missing person (crisis banner first) |
| Hindi | `ठेकेदार ने दो महीने से मज़दूरी नहीं दी` | Labour office, **not police** |
| English | `ATM didn't give cash but ₹10,000 was debited, bank not refunding for 12 days` | Bank → RBI ombudsman (**not** cyber fraud) |
| TODO Tamil/Bengali from the crowd set | | |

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
- **Why it works across languages:** Param 2 puts a Tamil complaint and a Hindi example of the same problem close together, so ~500 Hindi/English examples route complaints in [TODO n tested] languages.

## Every model call

**Param 2 Embedding (`param2-embedding`, BharatGen) is the only model.** All calls go through one file, [`src/sahi/embed/`](src/sahi/embed/). It caches by `sha256(model | instruction | text)` and logs every network call to `data/runtime/model_calls.jsonl`. A live count is at `GET /api/model-calls`.

| # | When | Text sent | Endpoint | Calls | Cached? |
|---|---|---|---|---|---|
| 1 | Build the index (`scripts/build_index.py`, once) | Door mandates (en/hi), example and counter-example complaints, crisis and urgency prototypes. Documents get **no** instruction. | `POST /v1/embeddings` | TODO n texts in TODO n requests (batches of 32) | Yes, on disk. The app never re-embeds the pack at start-up. |
| 2 | Each analysis (`POST /api/analyze`) | The user's complaint, plus up to 6 clauses if it is long, with instruction `"Retrieve text based on user query."` | `POST /v1/embeddings` | **1 request** with 1–TODO texts; **0** if seen before | Yes |
| 3 | Clarifying answer, desk submit, officer override (learning) | Nothing new: these reuse the vector from #2 | — | **0** | — |
| 4 | Synthetic desk inbox (`data/demo/`, once) | 385 synthetic complaints | `POST /v1/embeddings` | TODO | Yes |
| 5 | Evaluation (`python -m evaluation.run`) | Dev and test complaints | `POST /v1/embeddings` | TODO | Yes |
| 6 | Parity check (`scripts/parity_check.py`) | TODO 32 fixed sentences, sent to both the event API and the open weights | event API + local | TODO 1 API request | — |

**Where the model runs.**
- Two backends serve the **same open-weight model**, and the code path is identical:
  - the BharatGen event API (`https://api-3cf4b59f.bharatgen.com/v1`, used until 17 Dec 18:00);
  - [`bharatgenai/Param2-Embedding-1.4B`](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) (Apache-2.0), served by `scripts/local_embed_server.py` with the same `/v1/embeddings` request shape.
- Parity on TODO n sentences: mean cosine **TODO** (min TODO) between API and local vectors.
- API requests used in total: **TODO / 100**.

**Not model calls** (plain code, listed so nothing is hidden):
- Unicode script-range language guess, plus function-word rules.
- Regex entity extraction: phone, UPI, URL, account, IFSC, ₹ amount, time words.
- PII masking.
- Clause splitting on punctuation and conjunctions.
- Cosine similarity, kNN vote and margins.
- Crisis/urgency word lists.
- The connected-components campaign graph.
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

| Language | Script | Test complaints (n) | Written by | Top-1 door | Top-3 door |
|---|---|---|---|---|---|
| Hindi | Devanagari | TODO | team | TODO | TODO |
| English | Latin | TODO | team | TODO | TODO |
| Hinglish | Latin | TODO | team | TODO | TODO |
| TODO (crowd languages with n ≥ 10) | | | native speakers (Google Form) | | |
| Other languages with n < 10 | | TODO (merged) | | TODO | TODO |

For the submission form: **"Languages tested on" = TODO** (only languages with ≥ 10 human-written test complaints).

## Results

Full report: [`evaluation/REPORT.md`](evaluation/REPORT.md). Every number is reproducible with `python -m evaluation.run`.

- **Test data is human-written only:** by the two of us (hi/en/Hinglish) and by native speakers through a public form, in TODO n languages.
- The knowledge-pack examples are separate.
- We checked for leakage: no test complaint is within cosine 0.95 of any pack example (TODO).

| Metric (test set, n = TODO) | Keyword search (BM25) | **Sahi Darwaza** |
|---|---|---|
| Right door, top-1 (31 doors) | TODO | **TODO** (95% CI TODO) |
| Right door in top 3 | TODO | **TODO** |
| Right group (police / cyber / civil / civic / welfare / legal / crisis) | TODO | **TODO** |
| **Severe misroute** (e.g. assault sent to the consumer forum) ↓ | TODO | **TODO** |
| **Crisis recall** (crisis complaints that got the emergency banner) | — | **TODO** (n = TODO) |
| Scam campaign linking, pairwise F1 (shared phone/UPI across languages) | — | **TODO** |
| Abstains / asks a question instead of guessing | — | TODO % |
| Latency per analysis, p50 / p95 (CPU, open weights) | — | TODO / TODO ms |

**Measured but not used:** TODO (e.g. 256 vs 2048 dimensions, BM25 fusion, mandate-only routing).
**Where it fails:** [failure gallery](evaluation/REPORT.md#failures) (TODO).

## Limitations

- **Output is in Hindi and English only.** A Tamil user is routed correctly from Tamil text, but reads the cards in English/Hindi. Helpline numbers and icons are language-free. Translating cards needs human translators; we did not use machine translation.
- **Knowledge-pack examples were drafted with AI help** and reviewed by us (TODO n reviewed). The test data is human-written. The two are kept apart and checked for overlap.
- **Small test set** in most languages (see n above). **Manipuri** is weak in the model itself (model card), and **romanised non-Hindi text** (Tanglish, Banglish) is weak: TODO measured.
- **Very short complaints** ("fraud", "paisa gaya") get a clarifying question, not a door.
- **Not legal advice.** It points to the right office and the citizen's rights; officers decide.
- **Helpline numbers and URLs** were checked against official pages on 17 Dec 2026 (85 of 89 confirmed; the 4 unconfirmed are marked `verified: false`). Unverified items are hidden.
- **No voice input**, because speech recognition is a model. People who can't type are served through **assisted intake** (an operator types what they hear) and the icon picker.
- **The desk demo inbox is synthetic.** Repeat detection needs a complainant reference, such as a hashed phone number, which a real portal provides.

## Future plans

- **Plug into existing portals** as an API (`/api/analyze`): CPGRAMS, state police citizen portals, NCRP/1930, 112 dispatch, Tele-Law CSCs. Intake gets better without anyone switching apps.
- **On-premise and sovereign:** the open weights run inside a state data centre, so no citizen data leaves (DPDP Act). Scale (TODO measured throughput) covers national volume: ~6,600 cyber complaints a day is under 0.1 per second.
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

TODO: verify every command on a clean clone. Using the event API instead (only until 17 Dec 18:00): set `SAHI_EMBED_BACKEND=api`, `PARAM_API_KEY=…`, `SAHI_ALLOW_API=1`.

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
extra/             screenshots, demo video
```

## Credits and licences

- **Model:** [Param 2 Embedding](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) by BharatGen (Apache-2.0).
- **Data:**
  - Door mandates, helplines and cards cite official sources: cybercrime.gov.in, NALSA, National Consumer Helpline, RBI CMS, Sanchar Saathi, state police and others. The full list is in [`docs/CREDITS.md`](docs/CREDITS.md) (TODO).
  - IN22-Conv (AI4Bharat, CC-BY-4.0), used for the 22-language cross-lingual check and the language-ID rule accuracy.
- **Libraries:** FastAPI, Uvicorn, Pydantic, NumPy, PyYAML, httpx, regex, indic-transliteration, rank-bm25 and scikit-learn (evaluation baselines), Transformers and PyTorch (local model server only), pytest. Versions and licences are in `requirements.txt` and [`docs/CREDITS.md`](docs/CREDITS.md).
- **Code licence:** Apache-2.0 ([`LICENSE`](LICENSE)). The Param 2 Embedding model weights are not in this repo; they are Apache-2.0 from BharatGen on Hugging Face. Helpline names and numbers are public information from the government sources listed in `data/packs/core/doors.yaml`.

## How we used AI tools (honest disclosure)

- **Code** was written with an AI coding assistant (Claude Code), which the rules allow. None of it runs inside the product.
- **Knowledge-pack content** (door descriptions, example complaints, cards) was drafted with AI help and then reviewed by the team. Each item is marked `source: ai-drafted | team | official` in the pack files. TODO counts.
- **Test data is never AI-written.** It comes from the team and from native speakers (Google Form, [questions](docs/google_form.md)).
- **Inside the running product: Param 2 Embedding only.**

## Team

TODO: team name, members, Techfest Team ID (TM-…) and Competition ID (BGA-…). In person or online.
