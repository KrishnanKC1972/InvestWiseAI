$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "The working environment .venv was not found. Create it with: uv venv .venv --python 3.14"
    exit 1
}

Push-Location $PSScriptRoot
try {
    & $python -m uvicorn app.main:app --reload --port 8000
}
finally {
    Pop-Location
}
