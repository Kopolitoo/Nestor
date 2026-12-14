# Installe (ou réinstalle) l'environnement de Nestor : Python 3.12 (dans .python) et ses
# modules (dans .venv).
#
# Lancé à la main (clic droit → Exécuter avec PowerShell) ou par l'installateur
# Nestor-<version>-setup.exe (avec -SansPause). Le journal de l'installation va dans
# logs\installation.log. Code de sortie : 0 si tout s'est bien passé, 1 sinon.
param([switch]$SansPause)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
Start-Transcript -Path logs\installation.log -Force | Out-Null

try {
    # uv installe Python et les modules. L'installateur le fournit dans outils\uv ;
    # sinon celui du PATH, sinon une installation par pip.
    $uv = "$PSScriptRoot\outils\uv\uv.exe"
    if (-not (Test-Path $uv)) {
        if (Get-Command uv -ErrorAction SilentlyContinue) { $uv = "uv" }
        else {
            $uv = "$env:APPDATA\Python\Python315\Scripts\uv.exe"
            if (-not (Test-Path $uv)) { python -m pip install --user uv }
        }
    }

    Write-Host "Nestor : installation de Python 3.12 et des modules (une ou deux minutes, environ 100 Mo à télécharger)..."
    $env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot\.python"
    # Python 3.12 dans .python : réinstallé seulement s'il manque. Le venv pointe sur le dossier
    # complet (cpython-3.12.N-…) et non sur le lien « cpython-3.12-… » que uv crée à côté :
    # Windows 11 refuse de recréer ce lien quand il existe déjà (« point de montage non
    # approuvé », erreur 448), et un lien cassé empêchait Python de démarrer (vu avec Vocea).
    function Trouver-Python {
        Get-ChildItem .python -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '^cpython-3\.12\.\d+-windows' -and (Test-Path "$($_.FullName)\python.exe") } |
            Sort-Object { [version]($_.Name -replace '^cpython-(3\.12\.\d+)-.*$', '$1') } | Select-Object -Last 1
    }
    $lien = ".python\cpython-3.12-windows-x86_64-none"
    $dossierPython = Trouver-Python
    if (-not $dossierPython) {
        if (Test-Path $lien) { cmd /c rmdir "$PSScriptRoot\$lien" | Out-Null }
        & $uv python install 3.12
        $codeUv = $LASTEXITCODE
        # Après avoir installé Python, uv crée le lien « cpython-3.12-… ». Sur certains
        # Windows 11, ce lien est refusé (« point de montage non approuvé », erreur 448) et uv
        # renvoie une erreur alors que Python est bien là : on ne se sert pas de ce lien.
        $dossierPython = Trouver-Python
        if (-not $dossierPython) { throw "Python 3.12 n'a pas pu être installé." }
        if ($codeUv -ne 0) { Write-Host "Lien « cpython-3.12 » refusé par Windows (sans importance) : Python est bien installé." }
    } else {
        Write-Host "Python 3.12 déjà installé : gardé ($($dossierPython.Name))."
    }
    # Le lien lui-même est retiré : ni uv ni le .venv ne passent par lui.
    if (Test-Path $lien) { try { cmd /c rmdir "$PSScriptRoot\$lien" | Out-Null } catch { } }

    # Le .venv : gardé s'il marche (sans arrêter le script si Python écrit une erreur).
    $pythonOk = $false
    if (Test-Path .venv\Scripts\python.exe) {
        $preference = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & .venv\Scripts\python.exe -c "import sys" 2>&1 | Out-Null
        $pythonOk = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = $preference
    }
    if (-not $pythonOk) {
        & $uv venv .venv --python "$($dossierPython.FullName)\python.exe" --clear
        if ($LASTEXITCODE -ne 0) { throw "L'environnement .venv n'a pas pu être créé." }
    }
    & $uv pip install --python .venv\Scripts\python.exe -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Les modules de requirements.txt n'ont pas pu être installés." }

    Write-Host "Installation terminée."
    $code = 0
}
catch {
    Write-Host "ERREUR : $($_.Exception.Message)" -ForegroundColor Red
    $code = 1
}
finally {
    Stop-Transcript | Out-Null
}

if (-not $SansPause) { Read-Host "Appuyez sur Entrée pour fermer" | Out-Null }
exit $code
