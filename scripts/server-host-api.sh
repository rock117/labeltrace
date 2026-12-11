#!/usr/bin/env bash
# 在服务器宿主机跑 LabelTrace API（与 docker-compose.host-api.yml 配套）。
# 用法（REMOTE_DIR 下）：
#   bash scripts/server-host-api.sh
#   bash scripts/server-host-api.sh --install-deps   # 首次：venv + requirements + 可选 torch
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

INSTALL_DEPS=0
for arg in "$@"; do
  case "$arg" in
    --install-deps) INSTALL_DEPS=1 ;;
    -h|--help)
      echo "Usage: $0 [--install-deps]"
      exit 0
      ;;
  esac
done

if [[ ! -f .env ]]; then
  echo "Missing backend/.env — copy from .env.example and set absolute paths for this server."
  echo "  DATABASE_URL=...@127.0.0.1:15432/labeltrace"
  echo "  BLOB_LOCAL_ROOT=$ROOT/backend/data/blobs"
  echo "  INGEST_ALLOW_ROOTS=...  (宿主机绝对路径)"
  echo "  PLATFORM_ADMINS=..."
  echo "  ASSIST_ORT_DEVICE=cuda   # 有 GPU 时"
  exit 1
fi

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  INSTALL_DEPS=1
fi
# shellcheck disable=SC1091
source .venv/bin/activate

if [[ "$INSTALL_DEPS" -eq 1 ]]; then
  pip install -U pip
  pip install -r requirements.txt
  echo "Optional .pt GPU: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124"
  echo "                   pip install ultralytics --no-deps"
fi

command -v ffmpeg >/dev/null || {
  echo "ffmpeg not in PATH (抽帧需要)" >&2
  exit 1
}

alembic upgrade head
echo "API http://0.0.0.0:8001/docs  (web 容器经 host.docker.internal 反代)"
exec uvicorn app.main:app --host 0.0.0.0 --port 8001
