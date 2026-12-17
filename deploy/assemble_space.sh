#!/usr/bin/env bash
# Stage a ready-to-push Hugging Face Space folder (Docker SDK). Does NOT create or push the Space.
#   source /home/netlab/Data/sahi-darwaza/env.sh && bash deploy/assemble_space.sh [OUT_DIR]
set -euo pipefail
ROOT="${SAHI_ROOT:-/home/netlab/Data/sahi-darwaza}"
OUT="${1:-/home/netlab/Data/space_build/sahi-darwaza-space}"
case "$OUT" in /home/netlab/Data/*) ;; *) echo "OUT must be under /home/netlab/Data (/home is full)"; exit 1;; esac

rm -rf "$OUT"; mkdir -p "$OUT/deploy" "$OUT/data"
cd "$ROOT"

# Code + data the app needs. Never: .env, .venv, data/runtime (logs, complaints), data/cache (may hold real
# user-query vectors), data/eval (locked test sets), .git.
rsync -a --exclude '__pycache__' --exclude '*.pyc' src scripts "$OUT/"
for d in packs index demo; do [ -d "data/$d" ] && rsync -a --exclude '__pycache__' "data/$d" "$OUT/data/"; done
cp deploy/Dockerfile "$OUT/Dockerfile"
cp deploy/start.sh "$OUT/deploy/start.sh"
cp deploy/space_README.md "$OUT/README.md"
[ -f LICENSE ] && cp LICENSE "$OUT/"
cat > "$OUT/.dockerignore" <<'EOF'
.env
.env.*
.git
**/__pycache__
data/runtime
data/cache
EOF

# requirements.txt from the working venv (torch is installed separately from the CPU index in the Dockerfile).
uv pip freeze --exclude-editable 2>/dev/null \
  | grep -viE '^(torch|nvidia-|triton|pytest|iniconfig|pluggy|pygments)([=@ ]|$)' > "$OUT/requirements.txt"

# Pin the reviewed model revision into the image build.
REV="$(python -c 'from sahi.embed import config; print(config.REVIEWED_REVISION or "")')"
[ -n "$REV" ] && sed -i "s/^ARG MODEL_REVISION=\"\"/ARG MODEL_REVISION=\"$REV\"/" "$OUT/Dockerfile"

# Secret scan: abort if any secret value from .env appears anywhere in the staged tree (values never printed).
python - "$OUT" <<'EOF'
import sys, pathlib
from dotenv import dotenv_values
out = pathlib.Path(sys.argv[1])
env = dotenv_values("/home/netlab/Data/sahi-darwaza/.env") if pathlib.Path("/home/netlab/Data/sahi-darwaza/.env").exists() else {}
secrets = [v for k, v in env.items() if v and len(v) >= 8 and any(s in k for s in ("KEY", "TOKEN", "SECRET"))]
bad = []
for p in out.rglob("*"):
    if p.is_file() and p.stat().st_size < 50_000_000:
        data = p.read_bytes()
        if any(s.encode() in data for s in secrets):
            bad.append(str(p.relative_to(out)))
if bad:
    print("ABORT: secret value found in", bad); sys.exit(1)
print(f"secret scan clean ({len(secrets)} secret value(s) checked)")
EOF

du -sh "$OUT"; ls "$OUT" "$OUT/data"
echo "Staged at $OUT. To publish (coordinator only): create a Docker Space, add the HF_TOKEN secret, then"
echo "  cd $OUT && git init && git lfs track '*.npz' && git add -A && git commit -m 'Sahi Darwaza Space' && git push <space-remote> HEAD:main"
