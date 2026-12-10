FROM agentforge-backend:local

ARG NODE_VERSION=20.18.0

USER root
WORKDIR /app

RUN curl -fsSL --retry 3 --retry-delay 2 \
        "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.gz" \
        -o /tmp/node.tar.gz \
    && tar -xzf /tmp/node.tar.gz -C /usr/local --strip-components=1 \
    && rm -f /tmp/node.tar.gz \
    && node --version \
    && npm --version

COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

COPY index.mjs ./

ENV WECHAT_BRIDGE_DATA_DIR=/data \
    WECHAT_BRIDGE_CONTROL_HOST=0.0.0.0 \
    WECHAT_BRIDGE_CONTROL_PORT=8787

EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8787/health || exit 1

CMD ["node", "index.mjs"]
