param(
    [string]$Target = "",
    [string]$Dir = "",
    [string]$Skills = "",
    [switch]$DryRun,
    [switch]$Uninstall,
    [switch]$Yes,
    [switch]$Doctor,
    [switch]$ListTargets
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

function Find-Python39 {
    foreach ($cmd in @("python", "python3")) {
        if (Get-Command $cmd -ErrorAction SilentlyContinue) {
            & $cmd -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) { return , @($cmd) }
        }
    }
    if (Get-Command "py" -ErrorAction SilentlyContinue) {
        & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { return , @("py", "-3") }
    }
    return $null
}

$py = Find-Python39
if (-not $py) {
    Write-Host "[提示] 未检测到 Python 3.9+。请前往 https://www.python.org/downloads/ 安装（勾选 Add python.exe to PATH）。" -ForegroundColor Yellow
    Write-Host "免 Python 可直接使用 dist\bundles\ 提示词合集和 offline\templates\ 空白 Word 模板。" -ForegroundColor Cyan
    exit 1
}

$argsList = @("tools\install.py")
if ($ListTargets) { $argsList += "--list-targets" }
elseif ($Doctor) { $argsList += "--doctor" }
elseif ($Target) {
    $argsList += @("--target", $Target)
    if ($Dir) { $argsList += @("--dir", $Dir) }
} else {
    $argsList += "--auto"
}

if ($Skills) { $argsList += @("--skills", $Skills) }
if ($DryRun) { $argsList += "--dry-run" }
if ($Uninstall) { $argsList += "--uninstall" }
if ($Yes) { $argsList += "--yes" }

if ($py.Count -eq 2) {
    & $py[0] $py[1] @argsList
} else {
    & $py[0] @argsList
}
exit $LASTEXITCODE
