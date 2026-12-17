#!/usr/bin/env bash
# Container entrypoint for the Hugging Face Space: embedding sidecar on 127.0.0.1:8811 + app on 0.0.0.0:7860.
set -u
cd "${SAHI_ROOT:-/home/user/app}"
mkdir -p data/runtime data/cache

THREADS="${SAHI_TORCH_THREADS:-$(nproc)}"
LOG=data/runtime/local_embed_server.log

# 1. Weights: baked into the image at build time, or downloaded now with the HF_TOKEN Space secret.
if ! python - <<'EOF' 2>/dev/null
import os
import pathlib, sys
from huggingface_hub import try_to_load_from_cache
p = try_to_load_from_cache("bharatgenai/Param2-Embedding-1.4B", "config.json",
                           revision=os.environ.get("SAHI_MODEL_REVISION") or None)
sys.exit(0 if isinstance(p, str) and (pathlib.Path(p).parent / "model.safetensors").exists() else 1)
EOF
then
  echo "[start] weights not in image; downloading (needs the HF_TOKEN Space secret)"
  python scripts/download_model.py ${SAHI_MODEL_REVISION:+--revision $SAHI_MODEL_REVISION} \
    || echo "[start] WARNING: model download failed; only precomputed vectors will be served"
fi

# 2. Seed the embedding cache with the precomputed knowledge-pack / demo vectors (no model needed for them).
if ls data/index/*.npz >/dev/null 2>&1; then
  python scripts/build_index.py import data/index/*.npz || echo "[start] WARNING: index import failed"
fi

# 3. Embedding sidecar, restarted if it ever exits. Bound to 127.0.0.1 only (hard-coded in the server).
(
  while true; do
    echo "[start] launching local_embed_server (threads=$THREADS, dtype=${SAHI_EMBED_DTYPE:-float32})" >>"$LOG"
    python scripts/local_embed_server.py --port 8811 --threads "$THREADS" --dtype "${SAHI_EMBED_DTYPE:-float32}" \
      --min-free-mb 1500 >>"$LOG" 2>&1
    echo "[start] local_embed_server exited ($?); restarting in 10 s" >>"$LOG"
    sleep 10
  done
) &

# 4. The app starts immediately; with the seeded cache it serves pack data at once and query embeddings
#    as soon as /health reports "ok" (typically 1-3 minutes on CPU basic).
exec python -m uvicorn sahi.app.server:app --host 0.0.0.0 --port 7860 --workers 1 --proxy-headers \
  --forwarded-allow-ips='*'
