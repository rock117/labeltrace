# 优先用本地已有短名镜像；缺失时先跑 scripts/ensure-base-images.*
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=100 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn

# apt 多镜像回退。宿主机若设了 HTTP_PROXY=127.0.0.1:…，构建容器内必须清掉，否则全失败。
RUN set -eux; \
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy || true; \
    export http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy=; \
    KEY=/usr/share/keyrings/debian-archive-keyring.pgp; \
    write_sources() { \
      host="$1"; \
      printf '%s\n' \
        'Types: deb' \
        "URIs: http://${host}/debian" \
        'Suites: trixie trixie-updates' \
        'Components: main' \
        "Signed-By: ${KEY}" \
        '' \
        'Types: deb' \
        "URIs: http://${host}/debian-security" \
        'Suites: trixie-security' \
        'Components: main' \
        "Signed-By: ${KEY}" \
        > /etc/apt/sources.list.d/debian.sources; \
    }; \
    rm -f /etc/apt/sources.list; \
    ok=0; \
    for host in mirrors.aliyun.com mirrors.tuna.tsinghua.edu.cn mirrors.ustc.edu.cn deb.debian.org; do \
      echo "apt via $host"; \
      write_sources "$host"; \
      if apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=30 \
            -o Acquire::https::Timeout=30 update \
         && DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=5 \
            install -y --no-install-recommends ffmpeg; then \
        ok=1; \
        break; \
      fi; \
      rm -rf /var/lib/apt/lists/*; \
    done; \
    test "$ok" -eq 1; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 服务器 compose 传 ASSIST_ORT_GPU=1：换成 onnxruntime-gpu（与 CPU 包互斥）
ARG ASSIST_ORT_GPU=0

COPY requirements.txt .
RUN set -eux; \
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy || true; \
    export http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY=; \
    pip install -r requirements.txt \
    || pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
    || pip install -r requirements.txt -i https://pypi.org/simple/; \
    if [ "$ASSIST_ORT_GPU" = "1" ]; then \
      pip uninstall -y onnxruntime; \
      pip install onnxruntime-gpu \
        || pip install onnxruntime-gpu -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
        || pip install onnxruntime-gpu -i https://pypi.org/simple/; \
    fi

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN sed -i 's/\r$//' /docker-entrypoint.sh && chmod +x /docker-entrypoint.sh

RUN mkdir -p /data/blobs

EXPOSE 8000

ENTRYPOINT ["/docker-entrypoint.sh"]
