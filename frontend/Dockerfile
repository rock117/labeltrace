# 默认官方短名；离线/服务器可用已有镜像覆盖：
#   docker compose build --build-arg NODE_IMAGE=node:22-alpine web
ARG NODE_IMAGE=node:22-bookworm-slim
FROM ${NODE_IMAGE} AS build

WORKDIR /app
COPY package.json package-lock.json ./

# 国内 npm 源 + 重试；清掉宿主机注入的 127.0.0.1 代理
RUN set -eux; \
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy || true; \
    export http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY=; \
    npm config set fetch-retries 5 \
    && npm config set fetch-retry-mintimeout 20000 \
    && npm config set fetch-retry-maxtimeout 120000 \
    && npm config set fetch-timeout 300000 \
    && ok=0; \
    for reg in \
      https://registry.npmmirror.com \
      https://mirrors.cloud.tencent.com/npm/ \
      https://registry.npmjs.org; do \
      echo "npm ci via $reg"; \
      if npm ci --registry="$reg"; then ok=1; break; fi; \
      echo "npm ci failed on $reg, trying next..."; \
    done; \
    test "$ok" -eq 1

COPY . .
RUN npm run build

# 运行期同样用 Node（不依赖 nginx 镜像；内置 docker-serve.mjs 反代 /api）
FROM ${NODE_IMAGE}

WORKDIR /app
ENV NODE_ENV=production \
    PORT=80 \
    STATIC_ROOT=/app/dist \
    API_HOST=api \
    API_PORT=8000

COPY --from=build /app/dist /app/dist
COPY docker-serve.mjs /app/docker-serve.mjs

EXPOSE 80
CMD ["node", "docker-serve.mjs"]
