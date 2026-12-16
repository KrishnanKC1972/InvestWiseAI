# Start the backend with the supported project environment.
# Usage: .\start.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "The supported .venv was not found. Create it with: uv venv .venv --python 3.14; .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
    exit 1
}

Push-Location $root
try {
    & $python -m uvicorn app.main:app --app-dir backend --reload --port 8000
}
finally {
    Pop-Location
}
