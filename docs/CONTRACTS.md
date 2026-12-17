# Sahi Darwaza: interface contracts (source of truth for all agents)

Read `docs/DESIGN.md` for the why. This file is the **what**: module ownership, function signatures, file schemas. If you need a contract change, **do not edit another owner's module**. Write the request in your final report and the coordinator will change it.

## 0. Ground rules for every agent

1. **Event rules (hard; violating any loses the competition):**
   - **Param 2 Embedding is the ONLY AI model in the product.** No LLM, no other embedding model, no reranker, no speech recognition (including browser Web Speech API), no translation model or API, no ML language-ID (langdetect, fastText, cld3, lingua, polyglot…), no OCR, no spaCy/stanza/NLTK trained models, no sentiment/NER models. Non-AI algorithms are fine: regex, rules, BM25/TF-IDF, kNN over Param 2 vectors, clustering of Param 2 vectors (agglomerative/HDBSCAN/connected components), arithmetic.
   - **Never call `/v1/rerank` or `/v1/score`.** Only `/v1/embeddings`.
   - **Every model call goes through `sahi.embed`** (it logs to `data/runtime/model_calls.jsonl`). No other code may make HTTP calls to any model endpoint.
   - The BharatGen API has a **budget of 100 units per key**. Nobody except the coordinator spends it. Default backend is `local` (open weights) or `fake` (tests only).
   - Open-source libraries and public datasets are fine **with credit**: add every library/dataset you use to `deps/<your-agent>.txt` (one line: `package==version  # licence  # why`), and data sources to `docs/CREDITS.md` (append-only; create the section for your area).
   - Content drafted with AI assistance must be marked `"source": "ai-drafted"` (or `source: ai-drafted` in YAML) so the team can review it and the README can disclose it honestly. Test data must never be AI-drafted.
2. **Shell:** start every Bash command with `source /home/netlab/Data/sahi-darwaza/env.sh`. It sets caches and PYTHONPATH, activates `.venv`, and cds to the repo. `/home` is FULL; never write big files outside `/home/netlab/Data`.
3. **Ownership:** only edit files in the paths you own (section 1). Read anything.
4. **No git commits, no pushes, no network uploads.** The coordinator commits. Do not create GitHub repos, HF repos or Spaces.
5. **Dependencies:** base deps are installed (numpy, fastapi, uvicorn, pydantic, pyyaml, httpx, rank-bm25, scikit-learn, indic-transliteration, pytest, regex, python-dotenv). To add a small pure-Python dep: `uv pip install <pkg>` and record it in `deps/<agent>.txt`. Ask (in your report) before anything heavy (>50 MB).
6. **Secrets:** never print, log or commit `.env` contents or API keys. Read keys only via environment variables.
7. **RAM is scarce (about 4 GB free).** Only the runtime agent loads the model. Everyone else uses the HTTP embedding service or the `fake` backend.
8. **Tests:** put tests in `tests/test_<area>_*.py`. They must pass with `SAHI_EMBED_BACKEND=fake`.
9. **Final report:** what you built (files), how to run it, open issues, contract-change requests, risks you noticed outside your area.

## 1. Ownership map

| Area | Owner agent | Paths |
|---|---|---|
| Embedding runtime | `runtime` | `src/sahi/embed/**`, `scripts/local_embed_server.py`, `scripts/probe_api.py`, `scripts/parity_check.py`, `scripts/build_index.py`, `scripts/download_model.py`, `tests/test_embed_*` |
| Text rules | `textrules` | `src/sahi/text/**`, `tests/test_text_*` |
| Knowledge packs | `knowledge` | `data/packs/**`, `docs/CREDITS.md` (knowledge section) |
| Engine | `engine` | `src/sahi/kb/**`, `src/sahi/engine/**`, `tests/test_engine_*` |
| Linking and radar | `linking` | `src/sahi/linking/**`, `data/demo/**`, `tests/test_linking_*` |
| App and UI | `app` | `src/sahi/app/**`, `tests/test_app_*` |
| Evaluation | `eval` | `evaluation/**`, `data/eval/**`, `tests/test_eval_*` |
| Reviews | `rules-auditor`, `security`, `judge` | `reviews/<name>.md` only |

## 2. `sahi.embed` (runtime)

```python
from sahi.embed import get_client, truncate, Q_RETRIEVE

client = get_client()            # backend from env SAHI_EMBED_BACKEND: "local" | "api" | "fake"
vecs = client.embed(texts: list[str], *, instruction: str | None = None, purpose: str = "index")
# -> np.ndarray float32, shape (len(texts), 2048), each row L2-normalised. Order preserved.
# purpose: free-text tag for the call log, e.g. "index", "query", "eval", "parity".
# - Uses a persistent cache (sqlite, data/cache/embeddings.sqlite) keyed by sha256(model|instruction|normalised text).
#   Only cache misses are sent. Misses are sent in batches (default 32).
# - Every network call is appended to data/runtime/model_calls.jsonl:
#   {ts, backend, endpoint, n_inputs, instruction, purpose, status, latency_ms, usage}
# - backend "api": hard budget guard (data/runtime/api_budget.json, cap from SAHI_API_BUDGET).
#   Raises BudgetExceeded instead of calling. Also requires SAHI_ALLOW_API=1 in the environment.
# - backend "fake": deterministic char-n-gram hashing vectors, FOR UNIT TESTS ONLY. Never used by the app server
#   or by evaluation (both refuse to start on fake unless SAHI_ALLOW_FAKE=1).

truncate(vecs: np.ndarray, dims: int) -> np.ndarray   # keep first `dims` columns, re-normalise rows
client.model_id -> str      # "param2-embedding"
client.backend -> str       # "local" | "api" | "fake"
Q_RETRIEVE = "Retrieve text based on user query."
```

Local server: `python scripts/local_embed_server.py --port 8811` loads the open weights (`bharatgenai/Param2-Embedding-1.4B`, transformers, CPU) and serves an **OpenAI/BharatGen-compatible** `POST /v1/embeddings` with body `{"model": "param2-embedding", "input": str | [str], "instruction": str?, "dimensions": int?}` and response `{"data": [{"index": i, "embedding": [...]}], "model": ..., "usage": {...}}`. So the client code path for `local` and `api` is identical apart from the base URL and key.

## 3. `sahi.text` (textrules)

```python
normalize(text: str) -> str            # NFC, strip zero-width chars, collapse whitespace, keep emoji
detect_script(text: str) -> ScriptInfo # dataclass: main: str ("Devanagari","Bengali","Gurmukhi","Gujarati","Oriya","Tamil","Telugu",
                                       #   "Kannada","Malayalam","Ol_Chiki","Meetei_Mayek","Arabic","Latin","Other"), shares: dict[str,float]
guess_language(text: str, hint: str | None = None) -> LangGuess
    # dataclass: lang (BCP-47-ish: "hi","mr","ne","mai","bn","as","pa","gu","or","ta","te","kn","ml","sat","mni","ur","ks","sd",
    #   "en","hi-Latn" (romanised Hindi/Hinglish), "und"), confidence: float 0-1, script: str, method: "hint"|"script"|"rules"|"default",
    #   candidates: list[tuple[str,float]]. Rule-based ONLY.
split_clauses(text: str) -> list[str]  # rule-based on punctuation (. ? ! । ॥ ;) and conjunctions (and, aur, और, तथा, ani, आणि, …);
                                       # never returns empty strings; short fragments are merged into neighbours
extract_entities(text: str) -> Entities
    # dataclass with lists: phones (normalised +91XXXXXXXXXX), upi_ids, urls, domains, emails, bank_accounts, ifsc,
    #   amounts_inr (floats; understands ₹, Rs, rs., रुपये, lakh/लाख, crore/करोड़, k), card_last4, aadhaar_like (masked form only),
    #   time_refs (matched recency words like "abhi","just now","आज","1 hour ago" with a recency_hours estimate or None)
    # and .keys() -> set[str] of normalised linkable identifiers ("phone:+91…", "upi:…", "domain:…", "acct:…").
mask_pii(text: str) -> str             # replaces phones, emails, account numbers, Aadhaar-like numbers, card numbers with tokens
                                       # like [PHONE-…12] keeping the last 2 digits
transliterate(text: str, to_script: str) -> str   # rule-based (indic_transliteration), Indic-to-Indic and Indic-to-Latin; never raises
```

## 4. Knowledge pack schema (knowledge) at `data/packs/core/`

- `doors.yaml`:
```yaml
version: 1
doors:
  - id: cyber_financial_fraud          # snake_case, stable
    group: police | cyber | civil | civic | welfare | legal | crisis | meta
    police_side: true
    name: {en: "...", hi: "..."}
    mandate: {en: "2-5 sentences: what this door handles", hi: "..."}
    not_for: {en: "...", hi: "..."}           # optional
    helplines:
      - {name: {en: "...", hi: "..."}, number: "1930", url: "https://...", source_url: "https://official...", verified: true}
    portals: [{name: {en: "...", hi: "..."}, url: "https://...", source_url: "...", verified: true}]
    base_severity: 0..3
    sensitive: false        # restrict text visibility in shared views (sexual violence, POCSO, DV...)
    crisis: false
    escalate_above_station: false   # complaints against police/officials
    icon: "shield" | "money" | ...  # one word, for the UI icon picker
    ivr_path: [2, 1]                 # optional: menu path in the IVR tree
    source: ai-drafted | team | official
```
- `examples.jsonl`: `{"id": "ex_0001", "door": "<door_id>", "kind": "positive" | "counter", "lang": "hi" | "en" | "hi-Latn", "text": "...", "source": "ai-drafted"}`. Use 12–16 positives per door across hi/en/hi-Latn plus 2–4 counter-examples (texts that look like this door but belong elsewhere; add `"belongs_to": "<door_id>"`).
- `clarify.yaml`: `pairs: [{doors: [a, b], question: {en, hi}, options: [{label: {en, hi}, door: a}, {label: {en, hi}, door: b}, {label: {en: "Not sure", hi: "पता नहीं"}, door: null}]}]`
- `crisis.yaml`: `categories: [{id, banner: {en, hi}, helplines: [...same shape...], prototypes: {en: [...], hi: [...], hi-Latn: [...]}, keywords: {en: [...], hi: [...], hi-Latn: [...]}}]`
- `urgency.yaml`: `levels: {3: {prototypes: {en,hi,hi-Latn}}, 2: {...}, 1: {...}}`, `signals: {weapons: {...}, minors: {...}, ongoing: {...}}` (word lists per lang)
- `cards/<lang>/<door_id>.md`: next steps, documents to carry, rights (e.g. Zero FIR), timelines, with a **Sources** list of official URLs. Plain markdown, no HTML.
- `gazetteers/upi_handles.txt` (bank PSP handles), `gazetteers/states_districts.csv` (state,district), `gazetteers/apps.txt` (app/platform names relevant to complaints).
- `ivr.yaml`: menu tree for the IVR/DTMF simulator: `{prompt: {en, hi}, options: [{key: "1", label: {en, hi}, next: {...} | door: id}]}`.
- `ui_strings.yaml`: `{key: {en, hi}}` for all UI text.

## 5. Engine (engine): `sahi.engine`

```python
from sahi.engine import Engine
eng = Engine.load(pack_dir="data/packs/core", client=get_client())   # embeds pack views once (cached)
res: AnalyzeResult = eng.analyze(AnalyzeRequest(...))
res2 = eng.analyze(AnalyzeRequest(..., clarify_answer={"pair": [a, b], "door": a}))
```
Pydantic models in `sahi/engine/schema.py`:
```
AnalyzeRequest: text: str (1..5000 chars), lang_hint: str|None, ui_lang: "en"|"hi" = "en", channel: "citizen"|"assisted"|"desk" = "citizen",
                complainant_ref: str|None, location: str|None, ts: datetime|None, clarify_answer: dict|None
DoorHit: door_id, name (ui_lang), score: float, confidence: "high"|"medium"|"low", reasons: list[Reason], helplines, portals, sensitive: bool
Reason: kind: "example"|"mandate"|"rule"|"clause"|"clarify", text: str, lang: str|None, score: float|None
AnalyzeResult: id, lang: LangGuess-as-dict, text_masked, crisis: list[CrisisHit], urgency: {level:int 0..3, reasons:[str]},
               golden_hour: bool, doors: list[DoorHit] (max 3, sorted), multi_door: list[{clause, doors:[door_id]}],
               clarify: {pair:[a,b], question, options}|None, abstain: bool, abstain_reason: str|None,
               entities: dict, sensitive: bool, escalate_above_station: bool, model_calls: int, timings_ms: dict
```
Behaviour: crisis checks always run first and crisis can never be suppressed by abstain. Per-language thresholds load from `data/packs/core/thresholds.json` (written by eval; defaults if missing). `Engine.add_example(door_id, text, lang, source="officer")` implements the learning loop (persisted to `data/runtime/learned_examples.jsonl`).

## 6. Linking (linking): `sahi.linking`

```python
store = ComplaintStore(path="data/runtime/complaints.sqlite")
cid = store.add(text, result: AnalyzeResult, vector: np.ndarray, complainant_ref=None, location=None, ts=None, status="new") -> str
find_repeats(store, cid) -> list[RepeatHit]        # same complainant_ref (hashed) + similar + same door, with count and first_seen
find_duplicates(store, cid) -> list[DupHit]        # different complainants, same incident (semantic + time window + location)
link_campaigns(store) -> list[Campaign]            # entity graph (shared phone/upi/domain/acct keys) + semantic modus-operandi edges
discover_unmatched(store) -> list[Cluster]         # cluster abstained/low-confidence complaints
radar(store, weeks=8) -> dict                      # counts per door per week, rising doors, top unresolved repeats, campaigns summary
```
`data/demo/seed_complaints.jsonl` is a **synthetic, clearly labelled** demo inbox (400–600 items, many languages via cross-lingual design, with built-in campaigns, repeats and incidents) for the Desk and Radar demo. Mark each item `"synthetic": true`.

## 7. App (app): `sahi.app.server:app` (FastAPI)

Pages: `/` citizen, `/assist` assisted intake (print/WhatsApp slip), `/desk` desk console, `/radar` oversight, `/ivr` IVR simulator, `/about` (how it works, every model call, limitations).
API: `POST /api/analyze` (AnalyzeRequest → AnalyzeResult), `POST /api/complaints` (submit to the desk store), `GET /api/inbox`, `POST /api/override {complaint_id, door_id}`, `GET /api/campaigns`, `GET /api/radar`, `GET /api/doors`, `GET /api/card/{door_id}/{lang}`, `GET /api/ivr`, `GET /api/health`, `GET /api/model-calls` (aggregate counts only).
Constraints: no external CDNs (works offline; every asset self-hosted), pages under 200 KB, mobile-first, WCAG AA contrast, all user text escaped (no innerHTML with user data), input max 5000 chars, simple per-IP rate limit. UI languages: en and hi (strings from `ui_strings.yaml`), with an input-language picker listing English + all 22 languages + Hinglish.

## 8. Evaluation (eval)

`python -m evaluation.run --backend local` → `evaluation/results/*.json` + `evaluation/REPORT.md`. Data in `data/eval/`: `dev.jsonl` (for tuning), `test_team.jsonl`, `test_crowd.jsonl` (both human-written, locked), and `in22/` samples. Schema: `{"id","text","lang","door","scenario","source":"team"|"crowd"|"in22","pair_id"?}`. It writes `data/packs/core/thresholds.json` from **dev only**.

## 9. Canonical door ids (v1; use exactly these)

| id | group | police_side | notes |
|---|---|---|---|
| local_police | police | yes | theft (non-phone), assault, threats, trespass, property crime, ongoing violence |
| cyber_financial_fraud | cyber | yes | UPI/card/OTP/KYC/"digital arrest"/investment/job/task fraud with money lost online; 1930 + cybercrime.gov.in; golden hour |
| cyber_harassment_extortion | cyber | yes | online harassment, fake profiles, impersonation, morphing, sextortion, loan-app harassment, doxxing |
| women_safety | police | yes | stalking, sexual harassment (public/workplace: also POSH IC), eve-teasing; 181/112; sensitive |
| domestic_violence | police | yes | PWDVA: Protection Officer, 181, police; dowry harassment; sensitive |
| child_protection | police | yes | child abuse/POCSO, child labour, child marriage; 1098; sensitive |
| missing_person | police | yes | missing child/adult; crisis-level urgency |
| road_accident_traffic | police | yes | accidents, hit-and-run, rash driving, traffic issues |
| lost_stolen_phone | police | yes | CEIR / Sanchar Saathi block + e-FIR/lost report |
| economic_offences | police | yes | chit fund, Ponzi, deposit/investment collapse (offline/mass), large cheating |
| human_trafficking_bonded_labour | police | yes | trafficking, bonded/forced labour; sensitive |
| drugs_narcotics | police | yes | drug peddling/abuse reporting; MANAS 1933 |
| sc_st_atrocity | police | yes | SC/ST (Prevention of Atrocities) Act; police + special court + NCSC/NCST |
| complaint_against_police | legal | no | police refusing FIR, bribe, misconduct: SP / Police Complaints Authority; escalate_above_station |
| corruption_officials | legal | no | bribe/corruption by non-police officials: ACB / Lokayukta / CVC |
| consumer | civil | no | goods/services/e-commerce: NCH 1915, e-Daakhil |
| banking_ombudsman | civil | no | bank errors, failed ATM/UPI debits not reversed, charges, loan servicing: bank first then RBI CMS |
| insurance | civil | no | claim rejection/delay: insurer then Bima Bharosa / Insurance Ombudsman |
| telecom_spam | civil | no | spam/fraud calls and SMS reporting (no money lost): Chakshu / Sanchar Saathi |
| labour_wages | civil | no | unpaid wages, PF, illegal termination: Labour Commissioner, Samadhan portal |
| municipal_civic | civic | no | garbage, water, roads, streetlights, drainage: municipal body |
| electricity | civic | no | billing, meter, outages: DISCOM grievance forum |
| land_revenue | civil | no | land records, encroachment, mutation: Tehsildar/revenue + civil court |
| rent_tenancy | civil | no | deposit, eviction, rent disputes: rent authority / civil court / mediation |
| family_matrimonial | civil | no | divorce, maintenance, custody (non-violent): family court, mediation, legal aid |
| senior_citizen | welfare | no | maintenance and neglect by children: Maintenance Tribunal, Elderline 14567 |
| real_estate_rera | civil | no | builder delay or defects: State RERA |
| govt_services_grievance | civic | no | pensions, scheme benefits, certificates, govt office delays: CPGRAMS / state portal |
| mental_health_crisis | crisis | no | self-harm, suicidal thoughts, acute distress: Tele-MANAS 14416, 112; crisis: true |
| legal_aid | legal | no | needs a free lawyer or legal advice in general: NALSA 15100, Tele-Law, DLSA |
| not_a_complaint | meta | no | greetings, tests, ads, gibberish, questions unrelated to grievances |

Crisis categories (crisis.yaml ids): `self_harm`, `violence_now`, `child_in_danger`, `sexual_assault`, `missing_now`.
