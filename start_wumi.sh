#!/usr/bin/env bash
# WUMI 5.2 特别版 Linux/macOS 启动器
set -euo pipefail
cd "$(dirname "$0")"
PY="${WUMI_PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[WUMI] 未找到 $PY，请安装 Python 3.10+ 或设置 WUMI_PYTHON"
  exit 1
fi
exec "$PY" run_wumi.py "$@"
