# Windows PowerShell launcher (untested on Windows in this release). Usage: .\development\start.ps1 run
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { Write-Error "Python 3.11+ not found"; exit 2 }
& python "$root\development\run.py" @args
exit $LASTEXITCODE
