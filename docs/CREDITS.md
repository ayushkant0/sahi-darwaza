# Credits

## Knowledge: doors & sources

All door texts, cards and IVR prompts in `data/packs/core/` are **ai-drafted** (marked `source: ai-drafted`) and need team review. Helplines and portals were checked on 17 Dec 2026 against official pages; each entry has its `source_url` and `verified` flag. Unverified items are listed under `verification_notes` in `doors.yaml`.

- Official sources used: MHA ERSS (mha.gov.in, 112.gov.in); MWCD SHe-Box (shebox.wcd.gov.in, which lists 1930, 181, 1098, 15100, 112 and Tele-Law 14454); cybercrime.gov.in; NALSA (nalsa.gov.in); National Consumer Helpline (consumerhelpline.gov.in); PIB releases (Tele-MANAS 14416, PRID 1866498; Elderline 14567, PRID 1758880; NHAA 14566, PRID 1780741; e-Jagriti, PRID 2269994; NHAI 1033, PRID 2265867; Good Samaritan rules, PRID 1660551); RBI CMS (cms.rbi.org.in, 14448) and Sachet; IRDAI (bimabharosa.irdai.gov.in, policyholder.gov.in, 155255); Council for Insurance Ombudsmen (cioins.co.in); DoT Sanchar Saathi / CEIR; TRAI UCC FAQ (1909); NCB MANAS (1933, 14446); NCW (ncw.gov.in, 14490); NCSC (ncsc.nic.in); NCPCR; NHRC; CVC portal; Lokpal; CPGRAMS; RTI Online; SAMADHAN; EPFiGMS; PENCIL; SEBI SCORES; Digital Police portal; Meghalaya Police circular no. 3/2024 on FIRs under BNSS s.173/175.
- `gazetteers/states_districts.csv`: Wikipedia, "List of districts in India" (CC BY-SA 4.0), fetched 17 Dec 2026, parsed into state,district.
- `gazetteers/upi_handles.txt`: NPCI's member list could not be read by machine (the page is rendered by JavaScript), so the list was compiled from well-known PSP handles plus Wikipedia, "List of Unified Payments Interface applications" (CC BY-SA 4.0). Review before relying on it.
- `gazetteers/apps.txt`: a hand-made list of apps and platforms commonly named in complaints.

## Text rules (`sahi.text`)
- **indic_transliteration** (sanscript), MIT licence: rule-based transliteration between Indic scripts and to ISO 15919 / ITRANS Latin. https://github.com/indic-transliteration/indic_transliteration_py
- **regex** (mrab-regex), Apache-2.0: Unicode property regexes.
- Language-ID marker lists are hand-written. During development they were cross-checked (frequency lists, and accuracy measured) against public data, which is **not shipped** and not used at runtime:
  - FLORES-200 dev/devtest (Meta AI, CC-BY-SA-4.0), https://github.com/facebookresearch/flores
  - IndicCorp v2 samples for Bodo and Dogri (AI4Bharat), https://huggingface.co/datasets/ai4bharat/IndicCorpV2
- UPI PSP handle list: compiled by hand from public NPCI/bank app handles; extended at runtime from `data/packs/core/gazetteers/upi_handles.txt` if present.

## Evaluation data
- **IN22-Conv** (AI4Bharat; Gala et al., "IndicTrans2", TMLR 2023), CC-BY-4.0: https://huggingface.co/datasets/ai4bharat/IN22-Conv, read through the non-gated mirror https://huggingface.co/datasets/mteb/IN22-Conv (HF datasets-server API). Stored in `data/eval/in22/`; used for language-ID accuracy and the cross-lingual retrieval matrix. General-domain conversation, not complaints.
- **Dev set** `data/eval/dev.jsonl`: 209 items AI-drafted by the evaluation agent (`source: ai-drafted`), for threshold tuning only.
- **Team test set** `data/eval/test_team.jsonl`: written by hand by the two team members (never AI-drafted).
- **Crowd test set** `data/eval/test_crowd.jsonl`: messages written by volunteer native speakers (12 Telugu, 1 Maithili) and sent to us over WhatsApp; each is labelled from the writer's own title (`label_source` on every row); PII scrubbed. Converted by `evaluation/convert_whatsapp.py`.
- Libraries: rank-bm25 (Apache-2.0) for the BM25 baseline; indic-transliteration (MIT) for romanisation perturbations.

## Software (all free and open source)

Everything that runs in the product is open source. The only AI model is Param 2 Embedding (BharatGen, Apache-2.0).

| Package | Version | Licence | Used for |
|---|---|---|---|
| Param 2 Embedding (`bharatgenai/Param2-Embedding-1.4B`) | rev 87559b19 | Apache-2.0 | the only AI model: text to meaning vectors |
| FastAPI | 0.168.1 | MIT | web server and API |
| Starlette | 1.10.0 | BSD-3-Clause | web framework under FastAPI |
| Uvicorn | 0.58.0 | BSD-3-Clause | runs the app |
| Pydantic | 2.14.4 | MIT | request checks |
| NumPy | 2.5.5 | BSD-3-Clause | vector maths (cosine similarity, kNN) |
| PyYAML | 6.0.5 | MIT | reads the knowledge pack |
| httpx | 0.29.0 | BSD-3-Clause | calls `/v1/embeddings` |
| regex | 2026.12.10 | Apache-2.0 | Unicode-aware text rules |
| indic-transliteration | 2.7.4 | MIT | rule-based script conversion |
| scikit-learn | 1.10.0 | BSD-3-Clause | average-linkage clustering of Param 2 vectors on the radar (no learned model) |
| python-dotenv | 1.2.4 | BSD-3-Clause | reads `.env` |
| psutil | 7.2.2 | BSD-3-Clause | memory/CPU checks in the local model server |
| PyTorch (CPU) | 2.16.0 | BSD-3-Clause | runs the open Param 2 weights locally |
| Transformers | 5.27.1 | Apache-2.0 | loads the open Param 2 weights |
| safetensors | 0.8.0 | Apache-2.0 | weight file format |
| Accelerate | 1.16.0 | Apache-2.0 | model loading |
| huggingface_hub | 2.7.0 | Apache-2.0 | downloads the weights; uploads the static replay demo |
| rank-bm25 | 0.2.2 | Apache-2.0 | keyword-search baseline, **evaluation only** |
| pytest | 9.2.0 | MIT | tests only |

**Build-time tools (not part of the product):** python-pptx 1.0.2 (MIT) and Pillow 13.0 (MIT-CMU) to make the slides; LibreOffice (MPL-2.0) to export them to PDF; Playwright (Apache-2.0) with Chromium (BSD-3-Clause) for screenshots; Git (GPL-2.0).

**Hosting and services (not part of the product):** GitHub hosts the code; a Hugging Face static Space hosts the replay demo (plain HTML/JS, no model); the BharatGen event API was called once for the parity check; volunteer test messages arrived over WhatsApp.
