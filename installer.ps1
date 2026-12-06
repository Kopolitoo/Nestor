# Installe Python 3.12 (dans .python) et les bibliothèques de Nestor (dans .venv).
Set-Location $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    $uv = "$env:APPDATA\Python\Python315\Scripts\uv.exe"
    if (-not (Test-Path $uv)) { python -m pip install --user uv }
} else { $uv = "uv" }

$env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot\.python"
& $uv python install 3.12
if (-not (Test-Path .venv)) { & $uv venv .venv --python 3.12 }
& $uv pip install --python .venv\Scripts\python.exe -r requirements.txt
