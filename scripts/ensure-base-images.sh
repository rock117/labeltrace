#!/usr/bin/env bash
# Prefer local base images; if missing, pull via China mirrors and retag to short names.
# Usage:
#   bash scripts/ensure-base-images.sh
#   LOCAL_ONLY=1 bash scripts/ensure-base-images.sh   # never pull; exit 1 if required missing
# Optional: DOCKER_MIRRORS=m.daocloud.io/docker.io/library,dockerproxy.net/library
# Optional: NODE_IMAGE=node:22-alpine  (when bookworm-slim absent)

set -euo pipefail

LOCAL_ONLY="${LOCAL_ONLY:-0}"
NODE_IMAGE="${NODE_IMAGE:-node:22-bookworm-slim}"

if [[ -n "${DOCKER_MIRRORS:-}" ]]; then
  IFS=',' read -r -a MIRRORS <<< "$DOCKER_MIRRORS"
elif [[ -n "${DOCKER_MIRROR:-}" ]]; then
  MIRRORS=("$DOCKER_MIRROR")
else
  MIRRORS=(
    "m.daocloud.io/docker.io/library"
    "docker.m.daocloud.io/library"
    "dockerproxy.net/library"
    "docker.1ms.run/library"
    "hub.rat.dev/library"
    "docker.xuanyuan.me/library"
  )
fi

# nginx 已改为 Node 静态服务，不再要求 nginx 镜像
IMAGES=(
  "python:3.12-slim"
  "postgres:16-alpine"
  "${NODE_IMAGE}"
)

has_local() {
  docker image inspect "$1" >/dev/null 2>&1
}

ensure_one() {
  local img="$1"
  if has_local "$img"; then
    echo "[local] $img"
    return 0
  fi

  # 前端：bookworm 缺失时可回退 alpine（需调用方把 NODE_IMAGE 也设成 alpine）
  if [[ "$img" == "node:22-bookworm-slim" ]] && has_local "node:22-alpine"; then
    echo "[local] node:22-alpine (use NODE_IMAGE=node:22-alpine for web build)"
    return 0
  fi

  if [[ "$LOCAL_ONLY" == "1" ]]; then
    echo "[missing] $img (LOCAL_ONLY=1, will not pull)" >&2
    return 1
  fi

  local ok=0 mirror remote
  for mirror in "${MIRRORS[@]}"; do
    mirror="${mirror%/}"
    remote="${mirror}/${img}"
    echo "[pull ] ${remote} -> ${img}"
    if docker pull "$remote"; then
      docker tag "$remote" "$img"
      echo "[tag  ] ${remote} -> ${img}"
      ok=1
      break
    fi
  done

  if [[ "$ok" -eq 0 ]]; then
    echo "[retry] docker.io/${img}"
    docker pull "$img"
  fi
}

echo "Docker mirrors: ${MIRRORS[*]}  LOCAL_ONLY=${LOCAL_ONLY}  NODE_IMAGE=${NODE_IMAGE}"
missing=0
for img in "${IMAGES[@]}"; do
  if ! ensure_one "$img"; then
    missing=1
  fi
done

if [[ "$missing" -eq 1 ]]; then
  echo >&2
  echo "Required base images missing on this host. Cannot build without pull." >&2
  echo "Need at least: python:3.12-slim, postgres:16-alpine, and a Node 22 image (${NODE_IMAGE} or node:22-alpine)." >&2
  exit 1
fi

echo "Base images ready."
