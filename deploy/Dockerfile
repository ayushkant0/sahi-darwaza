# Sahi Darwaza: Hugging Face Space (Docker SDK, "CPU basic": 2 vCPU, 16 GB RAM).
#
# One container runs two processes:
#   1. scripts/local_embed_server.py  - the open Param 2 Embedding weights on 127.0.0.1:8811 (never exposed)
#   2. sahi.app.server:app            - the web app on 0.0.0.0:7860 (the only public port)
#
# Knowledge-pack and demo vectors are precomputed (data/index/*.npz) and seeded into the embedding cache at
# start-up, so a live request costs exactly one query embedding on CPU. The BharatGen event API is never
# used here (SAHI_ALLOW_API is not set, so the api backend refuses).
#
# Build context = the folder produced by deploy/assemble_space.sh (repo subset + these deploy files).
# Space secret required: HF_TOKEN (read token of an account that accepted the model's terms on HF).

FROM python:3.12-slim

ARG MODEL_REVISION=""
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    SAHI_ROOT=/home/user/app \
    PYTHONPATH=/home/user/app/src \
    HF_HOME=/home/user/.cache/hf \
    HF_HUB_DISABLE_TELEMETRY=1 \
    SAHI_EMBED_BACKEND=local \
    SAHI_LOCAL_EMBED_URL=http://127.0.0.1:8811/v1 \
    SAHI_EMBED_DTYPE=float32 \
    SAHI_MODEL_REVISION=${MODEL_REVISION} \
    TOKENIZERS_PARALLELISM=false

RUN apt-get update && apt-get install -y --no-install-recommends curl tini && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user
USER user
WORKDIR /home/user/app

# CPU-only torch first (the default PyPI wheel would pull ~3 GB of CUDA libraries), then everything else.
COPY --chown=user requirements.txt ./requirements.txt
RUN pip install --user --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --user --no-cache-dir -r requirements.txt
ENV PATH=/home/user/.local/bin:$PATH

COPY --chown=user src ./src
COPY --chown=user scripts ./scripts
COPY --chown=user data ./data
COPY --chown=user deploy/start.sh ./start.sh

# Bake the weights into the image at build time (faster wake-up from sleep). HF Spaces expose secrets to
# the build through a secret mount; the token is never written to a layer. If this step is skipped
# (no secret at build time), start.sh downloads the weights at run time instead.
RUN --mount=type=secret,id=HF_TOKEN,mode=0444,required=false \
    if [ -f /run/secrets/HF_TOKEN ]; then \
      HF_TOKEN="$(cat /run/secrets/HF_TOKEN)" python scripts/download_model.py ${MODEL_REVISION:+--revision $MODEL_REVISION} \
      || echo "build-time model download failed; start.sh will retry at run time"; \
    else echo "no HF_TOKEN build secret: weights will be downloaded at start-up"; fi

EXPOSE 7860
HEALTHCHECK --interval=60s --timeout=10s --start-period=600s CMD curl -fsS http://127.0.0.1:7860/api/health || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash", "./start.sh"]
