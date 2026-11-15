$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $PSScriptRoot
$pythonCandidates = @(
    (Join-Path $projectDir ".venv311\Scripts\python.exe"),
    (Join-Path $projectDir ".venv\Scripts\python.exe")
)
$python = $pythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $python) { throw "Python virtual environment not found." }

# One process owns the document_gpu queue. This is intentionally fixed at one
# task because PP-StructureV3 can consume most of an 8GB GPU.
& $python -m celery -A worker.celery_app:celery_app worker `
    -Q document_gpu -c 1 --pool=solo --loglevel=INFO
