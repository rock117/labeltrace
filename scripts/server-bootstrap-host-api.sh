#!/usr/bin/env bash
# 在服务器上：确保 backend/.env、用 HOST_API_PYTHON 装依赖、安装并启动 systemd --user 单元 labeltrace-api。
# 由 deploy-server.ps1 -HostApi 经 SSH 调用；也可在 REMOTE_DIR 手工执行：
#   HOST_API_PYTHON=/home/cygy/miniconda3/envs/dl/bin/python \
#   bash scripts/server-bootstrap-host-api.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
PYTHON="${HOST_API_PYTHON:-/home/cygy/miniconda3/envs/dl/bin/python}"
API_PORT="${HOST_API_PORT:-8001}"
PLATFORM_ADMINS="${PLATFORM_ADMINS:-rock}"
ASSIST_ORT_DEVICE="${ASSIST_ORT_DEVICE:-cuda}"
INGEST_ALLOW_ROOTS="${INGEST_ALLOW_ROOTS:-/home/cygy;/home/jrx/hzk/labeltrace/backend/data/ingest}"
BLOB_ROOT="${BLOB_LOCAL_ROOT:-$ROOT/backend/data/blobs}"
WEIGHTS_DIR="${ASSIST_WEIGHTS_DIR:-$ROOT/backend/data/assist_weights}"

if [[ ! -x "$PYTHON" ]]; then
  echo "HOST_API_PYTHON not executable: $PYTHON" >&2
  exit 1
fi

echo "Using Python: $PYTHON ($("$PYTHON" -V 2>&1))"
"$PYTHON" -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())" \
  || echo "WARN: torch import failed in this env" >&2

mkdir -p "$BLOB_ROOT" "$WEIGHTS_DIR" "$ROOT/backend/data/ingest"

ENV_FILE="$BACKEND/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Creating $ENV_FILE"
  cat >"$ENV_FILE" <<EOF
DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:15432/labeltrace
BLOB_BACKEND=local
BLOB_LOCAL_ROOT=$BLOB_ROOT
JOB_BACKEND=pg
JOB_POLL_INTERVAL_SEC=0.5
JOB_LEASE_SEC=300
LOG_LEVEL=INFO
INGEST_ALLOW_ROOTS=$INGEST_ALLOW_ROOTS
PLATFORM_ADMINS=$PLATFORM_ADMINS
ASSIST_WEIGHTS_DIR=$WEIGHTS_DIR
ASSIST_ORT_DEVICE=$ASSIST_ORT_DEVICE
EOF
else
  echo "Keep existing $ENV_FILE"
fi

cd "$BACKEND"
echo "pip install -r requirements.txt (reuse env; will not uninstall torch)"
"$PYTHON" -m pip install -r requirements.txt
"$PYTHON" -m alembic upgrade head

UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"
UNIT="$UNIT_DIR/labeltrace-api.service"
TEMPLATE="$ROOT/scripts/systemd/labeltrace-api.service.in"
if [[ ! -f "$TEMPLATE" ]]; then
  echo "Missing $TEMPLATE" >&2
  exit 1
fi
sed -e "s|__REMOTE_DIR__|$ROOT|g" \
    -e "s|__HOST_API_PYTHON__|$PYTHON|g" \
    -e "s|__HOST_API_PORT__|$API_PORT|g" \
    "$TEMPLATE" >"$UNIT"
echo "Wrote $UNIT"

# SSH 非登录会话需要 runtime dir；linger 便于用户服务常驻
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [[ ! -d "$XDG_RUNTIME_DIR" ]]; then
  echo "WARN: $XDG_RUNTIME_DIR missing — try: loginctl enable-linger $(id -un)" >&2
fi
if command -v loginctl >/dev/null 2>&1; then
  loginctl enable-linger "$(id -un)" 2>/dev/null || true
fi

systemctl --user daemon-reload
systemctl --user enable labeltrace-api.service
systemctl --user restart labeltrace-api.service
sleep 1
systemctl --user --no-pager --full status labeltrace-api.service || true

echo
echo "Health:"
curl -sS -m 5 "http://127.0.0.1:${API_PORT}/health" || echo "(not up yet — check journalctl --user -u labeltrace-api)"
echo
