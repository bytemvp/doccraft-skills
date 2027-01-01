#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PY_BIN=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
      PY_BIN="$cand"
      break
    fi
  fi
done

if [[ -z "$PY_BIN" ]]; then
  echo "[提示] 未检测到 Python 3.9 及以上版本。"
  echo "  - macOS 可运行：brew install python3 或到 https://www.python.org/downloads/ 下载安装包"
  echo "  - Linux / 国产系统可运行：sudo apt install python3（或 dnf/yum install python3）"
  echo ""
  echo "[免 Python 替代方案]"
  echo "  - 提示词：打开 dist/bundles/ 复制「公文全流程.md」或「标书全流程.md」"
  echo "  - 排版模板：直接用 WPS / LibreOffice 打开 offline/templates/ 下的 4 套空白 .docx 模板"
  exit 1
fi

if [[ $# -eq 0 ]]; then
  "$PY_BIN" "$SCRIPT_DIR/tools/install.py" --auto
else
  "$PY_BIN" "$SCRIPT_DIR/tools/install.py" "$@"
fi
