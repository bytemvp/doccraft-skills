#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "=================================================="
echo "  doccraft-skills 一键安装程序（macOS）"
echo "=================================================="
echo ""
bash ./install.sh "$@"
echo ""
read -r -p "按回车键关闭窗口..."
