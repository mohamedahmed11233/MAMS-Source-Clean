$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv/Scripts/python.exe'
Push-Location $projectRoot
try {
    & $pythonPath backend/manage.py check
    if ($LASTEXITCODE -ne 0) { throw 'Django checks failed' }
    & $pythonPath -m ruff check backend infrastructure/setup_env.py
    if ($LASTEXITCODE -ne 0) { throw 'Ruff checks failed' }
    & $pythonPath -m ruff format --check backend infrastructure/setup_env.py
    if ($LASTEXITCODE -ne 0) { throw 'Formatting checks failed' }
    Push-Location backend
    try {
        & $pythonPath -m pytest -m 'not integration'
        if ($LASTEXITCODE -ne 0) { throw 'Backend unit tests failed' }
    } finally { Pop-Location }
    & npm.cmd --prefix frontend test
    if ($LASTEXITCODE -ne 0) { throw 'Frontend tests failed' }
    & npm.cmd --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    & docker compose --env-file .env -f infrastructure/compose.yaml config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose validation failed' }
} finally { Pop-Location }
