@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ==================================================
echo   doccraft-skills 一键安装程序（Windows）
echo ==================================================
echo.

set "PY_CMD="
where python >nul 2>nul
if %errorlevel%==0 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=python"
)

if not defined PY_CMD (
    where py >nul 2>nul
    if %errorlevel%==0 (
        py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
        if %errorlevel%==0 set "PY_CMD=py -3"
    )
)

if not defined PY_CMD (
    echo [提示] 未检测到 Python 3.9 及以上版本。
    echo.
    echo 如需在本地使用安装脚本和工具箱，请先安装 Python 3.9+：
    echo   1. 打开官网下载：https://www.python.org/downloads/
    echo   2. 安装界面底部务必勾选 "Add python.exe to PATH"
    echo.
    echo [免 Python 替代方案]（现在就能直接用）：
    echo   - 写稿/改稿提示词：打开 dist\bundles\ 复制「公文全流程.md」或「标书全流程.md」贴给大模型
    echo   - 公文/标书排版：直接打开 offline\templates\ 里的 4 套空白 Word 模板粘贴文字
    echo.
    pause
    exit /b 1
)

%PY_CMD% tools\install.py --auto %*
echo.
if %errorlevel%==0 (
    echo [完成] 已处理全部检测到的本地 Agent 工具。
) else (
    echo [异常] 安装过程出现问题，请查看上方提示信息。
)
echo.
pause
