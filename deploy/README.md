# Deploying the live demo (Hugging Face Space, Docker SDK)

The event API stops at 6 pm on 17 Dec 2026, but judges look later. The live demo therefore runs the **open
weights of the same model** (`bharatgenai/Param2-Embedding-1.4B`, Apache-2.0) inside the Space, on CPU.

## What runs in the container

| Process | Bind | Role |
|---|---|---|
| `scripts/local_embed_server.py` | `127.0.0.1:8811` (hard-coded, never public) | Param 2 Embedding on CPU, `POST /v1/embeddings`, `GET /health` |
| `uvicorn sahi.app.server:app` | `0.0.0.0:7860` (the Space port) | the web app; calls the sidecar only through `sahi.embed` (backend `local`) |

- At start-up, `deploy/start.sh` imports every `data/index/*.npz` into the embedding cache.
  - Knowledge-pack and demo vectors are therefore never recomputed.
  - Each user request costs exactly **one** query embedding (about 1–3 s on 2 vCPU).
- `SAHI_ALLOW_API` is not set, so the `api` backend refuses. The Space can never touch the BharatGen key.
- The embedding sidecar is restarted automatically if it exits.

## Steps (coordinator only; nothing here creates or pushes anything)

1. Build the indexes locally with the real model (the local server must be running):
   ```bash
   source /home/netlab/Data/sahi-darwaza/env.sh
   python scripts/build_index.py engine     # exactly what Engine.load embeds (preferred, once sahi.engine exists)
   python scripts/build_index.py pack       # or the generic pack preset
   python scripts/build_index.py demo       # synthetic demo inbox
   ```
2. Stage the Space folder:
   ```bash
   bash deploy/assemble_space.sh            # -> /home/netlab/Data/space_build/sahi-darwaza-space
   ```
   - The script copies `src/`, `scripts/`, `data/{packs,index,demo}`, the `Dockerfile` and `start.sh`.
   - It generates `requirements.txt` from the venv (torch is installed separately from the CPU wheel index).
   - It pins the reviewed model revision.
   - It **scans the staged tree for any secret value from `.env`** and aborts if one is found.
   - It never copies `.env`, `data/runtime`, `data/cache` or `data/eval`.
3. On huggingface.co:
   - Create a new Space with the Docker SDK and the "CPU basic" (free, 16 GB) hardware.
   - In Settings → Variables and secrets, add the secret **`HF_TOKEN`**. It must be a read token for an account that has accepted the model's terms.
   - Hugging Face passes this secret to the build as a secret mount, and to the container as an environment variable.
4. Push the staged folder to the Space's git remote. Track `*.npz` with git-lfs if any index is over 10 MB.
5. Wait for the build, then check:
   - `https://<space>.hf.space/api/health`
   - the citizen page, in a private browser window

## Resource notes (CPU basic: 2 vCPU, 16 GB RAM)

- float32 weights need about 6 GB of RAM, which leaves ample head-room on 16 GB.
- bfloat16 halves the RAM, but on CPUs without native bf16 it is usually slower. See `docs/RUNTIME.md` for the numbers measured on the build laptop.
- To choose, set `SAHI_EMBED_DTYPE=bfloat16` as a Space variable.
- Torch threads default to `nproc`, which is 2 on CPU basic. Override with `SAHI_TORCH_THREADS`.

## Local Docker test (optional; needs about 10 GB of free disk under /home/netlab/Data and Docker)

```bash
cd /home/netlab/Data/space_build/sahi-darwaza-space
DOCKER_BUILDKIT=1 docker build --secret id=HF_TOKEN,env=HF_TOKEN -t sahi-space .
docker run --rm -p 7860:7860 -e HF_TOKEN sahi-space
```
