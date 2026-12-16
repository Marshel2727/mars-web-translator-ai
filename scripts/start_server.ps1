$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$ServerDir = Join-Path $Root "server"
$Python = Join-Path $ServerDir "venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "Python virtual environment was not found: $Python"
}

Push-Location $ServerDir
try {
    & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally {
    Pop-Location
}
