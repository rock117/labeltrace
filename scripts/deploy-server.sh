#!/usr/bin/env bash
# Sync repo to remote (from .env.server) and docker compose up --build.
# Usage (repo root):
#   bash scripts/deploy-server.sh
#   bash scripts/deploy-server.sh --sync-only
# Requires: ssh, scp, tar; sshpass when SSH_PASSWORD is set.

set -euo pipefail

SYNC_ONLY=0
ENV_FILE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sync-only) SYNC_ONLY=1; shift ;;
    --env-file) ENV_FILE="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT/.env.server}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE — set SSH_HOST / SSH_USER / SSH_PASSWORD / REMOTE_DIR" >&2
  exit 1
fi

# shellcheck disable=SC1090
set -a
# strip CR for Windows-edited files
eval "$(sed 's/\r$//' "$ENV_FILE" | grep -E '^[A-Za-z_][A-Za-z0-9_]*=' || true)"
set +a

: "${SSH_HOST:?}"
: "${SSH_USER:?}"
: "${REMOTE_DIR:?}"
SSH_PORT="${SSH_PORT:-22}"
REMOTE_DIR="${REMOTE_DIR%/}"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Need '$1' on PATH" >&2; exit 1; }; }
need ssh
need scp
need tar

SSH_BASE=( -p "$SSH_PORT" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 )
SCP_BASE=( -P "$SSH_PORT" -o StrictHostKeyChecking=accept-new )
TARGET="${SSH_USER}@${SSH_HOST}"

remote() {
  if [[ -n "${SSH_PASSWORD:-}" ]]; then
    need sshpass
    SSHPASS="$SSH_PASSWORD" sshpass -e ssh "${SSH_BASE[@]}" "$TARGET" "$@"
  else
    ssh "${SSH_BASE[@]}" "$TARGET" "$@"
  fi
}

send() {
  local local_path="$1" remote_path="$2"
  if [[ -n "${SSH_PASSWORD:-}" ]]; then
    SSHPASS="$SSH_PASSWORD" sshpass -e scp "${SCP_BASE[@]}" "$local_path" "${TARGET}:${remote_path}"
  else
    scp "${SCP_BASE[@]}" "$local_path" "${TARGET}:${remote_path}"
  fi
}

echo "Deploy target: ${TARGET}:${REMOTE_DIR} (port ${SSH_PORT})"

STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="${TMPDIR:-/tmp}/labeltrace-deploy-${STAMP}.tgz"
REMOTE_ARCHIVE="/tmp/labeltrace-deploy-${STAMP}.tgz"

cleanup() { rm -f "$ARCHIVE"; }
trap cleanup EXIT

echo "Packing $ROOT -> $ARCHIVE"
tar -czf "$ARCHIVE" \
  --exclude=.git \
  --exclude=.env.server \
  --exclude=backend/.env \
  --exclude=backend/.venv \
  --exclude=backend/data \
  --exclude=frontend/node_modules \
  --exclude=frontend/dist \
  --exclude=frontend/.vite \
  --exclude=__pycache__ \
  --exclude=.pytest_cache \
  --exclude=.mypy_cache \
  --exclude=.ruff_cache \
  --exclude=.cursor \
  --exclude=agent-transcripts \
  --exclude='*.pyc' \
  --exclude=.DS_Store \
  -C "$ROOT" .

echo "Upload $ARCHIVE"
send "$ARCHIVE" "$REMOTE_ARCHIVE"

echo "Extract on server"
remote "set -euo pipefail
mkdir -p '$REMOTE_DIR'
tar -xzf '$REMOTE_ARCHIVE' -C '$REMOTE_DIR'
rm -f '$REMOTE_ARCHIVE'
mkdir -p '$REMOTE_DIR/backend/data/blobs' '$REMOTE_DIR/backend/data/ingest'
"

if [[ "$SYNC_ONLY" -eq 1 ]]; then
  echo "SyncOnly: skip docker compose."
  exit 0
fi

echo "docker compose (server/local-only) up -d --build"
remote "set -euo pipefail
cd '$REMOTE_DIR'
command -v docker >/dev/null || { echo 'docker not found on server' >&2; exit 1; }
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy || true
export http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy=
export LOCAL_ONLY=1
export NODE_IMAGE=node:22-alpine
if [ -f scripts/ensure-base-images.sh ]; then
  bash scripts/ensure-base-images.sh
fi
docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.server.yml ps
echo
echo \"Web:  http://${SSH_HOST}:38471\"
echo \"API:  http://${SSH_HOST}:8001/docs\"
"

echo "Done."
