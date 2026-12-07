# LotLens tasks for Windows PowerShell (same targets as the Makefile).
# Usage: .\make.ps1 setup | data | train | app-db | eval | build | dev | api | ui | test | docker | zip
param([string]$Target = "help")
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$Py = Join-Path $Root ".venv\Scripts\python.exe"

function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
}

function Invoke-Frontend([string[]]$Arguments) {
    Push-Location (Join-Path $Root "frontend")
    try { Invoke-Step "npm" $Arguments } finally { Pop-Location }
}

switch ($Target) {
    "setup"  { Invoke-Step "python" @("-m", "venv", ".venv"); Invoke-Step $Py @("-m", "pip", "install", "-r", "ml/requirements.txt"); Invoke-Frontend @("ci") }
    "data"   { Invoke-Step $Py @("ml/build_dataset.py"); Invoke-Step $Py @("ml/simulate.py") }
    "train"  { Invoke-Step $Py @("ml/train.py") }
    "app-db" { Invoke-Step $Py @("ml/export_app_db.py") }
    "eval"   { Invoke-Step $Py @("ml/evaluate.py") }
    "build"  { Invoke-Frontend @("run", "build") }
    "dev"    { Invoke-Frontend @("run", "build"); Invoke-Step $Py @("-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port", "8000", "--reload", "--reload-dir", "backend") }
    "api"    { Invoke-Step $Py @("-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port", "8000", "--reload", "--reload-dir", "backend") }
    "ui"     { Invoke-Frontend @("run", "dev") }
    "test"   { Invoke-Step $Py @("-m", "pytest", "-q", "backend/tests", "ml/tests"); Invoke-Frontend @("test") }
    "docker" { Invoke-Step "docker" @("build", "-t", "lotlens", "."); Invoke-Step "docker" @("run", "--rm", "-p", "8080:8080", "lotlens") }
    "zip"    { Invoke-Step $Py @("scripts/make_zip.py") }
    default  { Write-Output "Targets: setup data train app-db eval build dev api ui test docker zip" }
}
