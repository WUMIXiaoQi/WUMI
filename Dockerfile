# ===== 阶段 1：构建 Vue 前端 =====
FROM node:20-slim AS frontend
WORKDIR /fe
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build
# 产物在 /fe/../web/dist → /web/dist

# ===== 阶段 2：Python 应用 + 全套安全工具 =====
FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 系统工具 + 挖洞常用工具（使用国内镜像源加速）
RUN sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
        curl wget git ca-certificates \
        nmap \
        python3-pip \
        jq dnsutils iputils-ping netcat-openbsd \
        whatweb \
    && rm -rf /var/lib/apt/lists/*

# sqlmap（git 安装，多源尝试）
RUN git clone --depth 1 https://github.com/sqlmapproject/sqlmap.git /opt/sqlmap 2>/dev/null \
    || git clone --depth 1 https://gitee.com/mirrors/sqlmap.git /opt/sqlmap 2>/dev/null \
    || (echo "WARNING: sqlmap clone failed, skipping" && mkdir -p /opt/sqlmap) \
    && if [ -f /opt/sqlmap/sqlmap.py ]; then \
        printf '#!/bin/sh\nexec python3 /opt/sqlmap/sqlmap.py "$@"\n' > /usr/local/bin/sqlmap \
        && chmod +x /usr/local/bin/sqlmap; \
    fi

# ProjectDiscovery 工具：nuclei + httpx（从官方 release 拉二进制，避免装 Go）
# TARGETARCH 由 buildkit 自动注入(arm64/amd64)
ARG TARGETARCH
RUN set -eux; \
    NUCLEI_VER=3.3.7; HTTPX_VER=1.6.9; \
    cd /tmp; \
    (wget -q "https://github.com/projectdiscovery/nuclei/releases/download/v${NUCLEI_VER}/nuclei_${NUCLEI_VER}_linux_${TARGETARCH}.zip" -O nuclei.zip 2>/dev/null && echo "nuclei: github direct") || \
    (wget -q "https://ghproxy.com/https://github.com/projectdiscovery/nuclei/releases/download/v${NUCLEI_VER}/nuclei_${NUCLEI_VER}_linux_${TARGETARCH}.zip" -O nuclei.zip 2>/dev/null && echo "nuclei: ghproxy") || \
    echo "WARNING: nuclei download failed"; \
    (wget -q "https://github.com/projectdiscovery/httpx/releases/download/v${HTTPX_VER}/httpx_${HTTPX_VER}_linux_${TARGETARCH}.zip" -O httpx.zip 2>/dev/null && echo "httpx: github direct") || \
    (wget -q "https://ghproxy.com/https://github.com/projectdiscovery/httpx/releases/download/v${HTTPX_VER}/httpx_${HTTPX_VER}_linux_${TARGETARCH}.zip" -O httpx.zip 2>/dev/null && echo "httpx: ghproxy") || \
    echo "WARNING: httpx download failed"; \
    sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources; \
    apt-get update && apt-get install -y --no-install-recommends unzip; \
    (if [ -f nuclei.zip ] && unzip -tq nuclei.zip 2>/dev/null; then unzip -o nuclei.zip nuclei -d /usr/local/bin/ && chmod +x /usr/local/bin/nuclei && echo "nuclei installed"; else echo "WARNING: nuclei zip invalid, skipped"; fi); \
    (if [ -f httpx.zip ] && unzip -tq httpx.zip 2>/dev/null; then unzip -o httpx.zip httpx -d /usr/local/bin/ && chmod +x /usr/local/bin/httpx && echo "httpx installed"; else echo "WARNING: httpx zip invalid, skipped"; fi); \
    rm -f /tmp/*.zip; \
    apt-get purge -y unzip; rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -i https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple -r requirements.txt

# 更新 nuclei 模板（失败不阻断构建；未安装时跳过）
RUN if command -v nuclei >/dev/null 2>&1; then nuclei -update-templates -silent || true; fi

COPY . .

# 拷入前端构建产物（覆盖空的 web/dist）
COPY --from=frontend /web/dist /app/web/dist

# 工作区 + 数据目录（数据目录建议挂卷持久化）
RUN mkdir -p /work /app/data
ENV WORKER_WORK_ROOT=/work \
    DB_PATH=/app/data/autohunter.db

EXPOSE 18800

CMD ["sh", "/app/scripts/run-with-watchdog.sh"]
