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
  echo "[提示] 未检测到 Python 3.9 及以上版本，无法启动网页工具箱。"
  echo "[免 Python 替代方案]：请直接使用 offline/templates/ 下的 4 套空白 .docx 模板与 dist/bundles/ 提示词。"
  exit 1
fi

exec "$PY_BIN" "$SCRIPT_DIR/toolbox.py" "$@"
