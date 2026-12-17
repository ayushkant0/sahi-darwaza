# Embedding runtime (owner: runtime agent)

**Param 2 Embedding is the only model.**

- Every model call goes through `sahi.embed` (contract: docs/CONTRACTS.md §2).
- Every model call is logged to `data/runtime/model_calls.jsonl`.
- Only `/v1/embeddings` is ever called. `/rerank` and `/score` are refused by construction.

## Backends (`SAHI_EMBED_BACKEND`)

| Backend | What it is |
|---|---|
| `local` (default) | Our sidecar server running the open weights `bharatgenai/Param2-Embedding-1.4B` at `http://127.0.0.1:8811/v1`. |
| `api` | The BharatGen event API (`PARAM_API_BASE`). It is guarded as described below. |
| `fake` | Deterministic char-n-gram hashing, for unit tests only. It uses an in-memory cache and writes no log, so it never touches shared files. |

Guards on the `api` backend:
- `SAHI_ALLOW_API=1` must be set in the real shell environment. A `.env` file cannot switch it on.
- A budget counter is kept in `data/runtime/api_budget.json`.
  - The cap is `SAHI_API_BUDGET` (default 80).
  - Every HTTP attempt is counted *before* it is sent.
  - The counter file is updated under a file lock.
- There are **no retries**.
- Once the cap is reached, the client raises `BudgetExceeded`. Without `SAHI_ALLOW_API=1`, it raises `ApiNotAllowed`, which is a subclass of `BudgetExceeded`.

Cache: `data/cache/embeddings.sqlite`.
- Uses WAL mode and is safe to share between processes.
- Key: `sha256(model|instruction|NFC+whitespace-collapsed text)`.
- Each entry stores the full 2048-d vector as float16. Texts are never stored.
- Vectors come back identical whether they are fresh or cached.
- Only cache misses are sent, in batches of 32.

Additions beyond the contract:
- `client.embed_with_info()` returns `(vecs, {requests, cache_hits, misses})`, which can feed `AnalyzeResult.model_calls`.
- `client.plan()` reports how many requests a set of texts would need, without making a call.
- `summarize_call_log()` aggregates the call log for `/api/model-calls`.
- `python -m sahi.embed status|health|sync-budget N --yes`.

## Running the local server

```bash
source .venv/bin/activate && export PYTHONPATH=src
nohup python scripts/local_embed_server.py --port 8811 --dtype float32 --threads 20 \
  > data/runtime/local_embed_server.log 2>&1 &
python -m sahi.embed health
```

What the server does:
- Binds 127.0.0.1 only and reads the HF cache offline (`HF_HUB_OFFLINE=1`).
- Accepts at most 32 inputs per request and truncates each input at 2048 tokens.
- Runs one forward pass at a time, behind a lock.
- Embeds with the model's own `encode()` helper.
- Before loading, verifies the pinned revision and the sha256 of every code-defining file.

## Measured on this laptop (i7-14700K, 28 threads, AVX2, no AVX-512; 17 Dec 2026)

Batch figures are for 32 texts of about 45 tokens each.

| dtype | threads | 1 short query (median) | batch of 32 | texts/s | RSS after load | peak RSS |
|---|---|---|---|---|---|---|
| float32 | 8 | 623 ms | 10.8 s | 3.0 | | |
| float32 | 16 | 471 ms | 8.4 s | 3.8 | | |
| **float32** | **20** | **475 ms** | **7.6 s** | **4.2** | **7.5 GB** | **9.0 GB** |
| float32 | 28 | 1735 ms | 11.0 s | 2.9 | | |
| bfloat16 | 20 | 455 ms | 19.9 s | 1.6 | 2.0 GB | 4.4 GB |

- float32 and bfloat16 vectors agree with a minimum cosine of 0.99998.
- bfloat16 has the same short-query latency, but its batches are 2.6× slower. This CPU has no native bf16 support.
- We run **float32 with 20 threads**. Use bf16 only if RAM runs short.
- Loading the weights from the page cache takes about 3–7 s.
- 28 threads is slower because the E-cores stall the synchronisation barriers.

Sanity check (documents with no instruction):
- "मेरा मोबाइल फ़ोन चोरी हो गया" vs "My mobile phone was stolen": **0.966**
- The same Hindi sentence vs its Tamil equivalent: **0.887**
- Phone theft vs garbage complaints (unrelated): about **0.50**

## Remote-code security review (commit 87559b19396cd2de69b45854e4b148fb06fa047c)

I read both files in full before running any code from the snapshot.

**`configuration_param2_embedding.py`** (17 lines)
- A `LlamaConfig` subclass with three extra fields.

**`modeling_param2_embedding.py`** (262 lines)
- Contains only PyTorch layers: RMSNorm, GQA attention with RoPE, a SwiGLU MLP, a latent-attention pooler and a masked-mean pooler.
- `encode()` does only tokenisation and tensor work.
- **No** network calls, subprocess, `eval`/`exec`, dynamic imports, pickle or `torch.load`, file writes or obfuscation.
- `import os` is present but unused.
- The `from_pretrained` override only calls `super()`, then casts the pooler to float32.
- The static scanner's 4 hits were all benign: two in the docstring example and two in that override.

**Other files**
- `config.json`: its `auto_map` points only at these two files.
- The tokenizer is a stock `PreTrainedTokenizerFast`, so we load it **without** `trust_remote_code`.
- The weights are `model.safetensors` only (146 BF16 tensors and 14 F32 tensors), with no pickle files.
- The hashes are pinned in `sahi.embed.config.REVIEWED_CODE_SHA256`.

**Verdict: safe to load.**

## Scripts

| Script | What it does |
|---|---|
| `scripts/download_model.py [--audit]` | Gated download into HF_HOME using HF_TOKEN from `.env`. Prints file sizes and a static scan. |
| `scripts/probe_api.py --yes` (with `SAHI_ALLOW_API=1`) | **One** API request: 16 parity sentences, no instruction. Saves `data/runtime/probe_api.npz`. Refuses if a probe result already exists. **Coordinator only.** |
| `scripts/parity_check.py` | Embeds the same 16 sentences locally and reports the per-sentence cosine against the probe. |
| `scripts/build_index.py pack\|engine\|demo\|texts\|import\|info` | Builds precomputed float16 `.npz` indexes in `data/index/`. `import` seeds the cache from them, which the deployment uses. |
| `deploy/` | Dockerfile, start.sh, assemble_space.sh (includes a secret scan) and a README for a Hugging Face Docker Space. Prepared only, not deployed. |
