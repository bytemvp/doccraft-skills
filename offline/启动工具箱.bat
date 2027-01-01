@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   doccraft-skills 本机零联网网页工具箱（Windows）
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
    echo [提示] 本机未检测到 Python 3.9 及以上版本，无法启动网页工具箱。
    echo.
    echo [免 Python 直接使用方式]：
    echo   1. 公文与标书空白排版模板：直接双击打开 offline\templates\ 里的 .docx 文件，粘贴时选「只保留文本」
    echo   2. 写稿与审校提示词：打开 ..\dist\bundles\ 复制「公文全流程.md」或「标书全流程.md」贴给大模型
    echo.
    pause
    exit /b 1
)

%PY_CMD% "%~dp0toolbox.py" %*
pause
