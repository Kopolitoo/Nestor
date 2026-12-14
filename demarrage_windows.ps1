# Démarrage de Nestor avec Windows (session de l'utilisateur, sans fenêtre).
#   .\demarrage_windows.ps1            -> met le raccourci « Nestor » dans le dossier Démarrage
#   .\demarrage_windows.ps1 -Retirer   -> le retire
# Pas besoin des droits administrateur. Une seule instance : si Nestor tourne déjà, la seconde
# s'arrête d'elle-même (port déjà pris).
#
# Pourquoi un raccourci (comme Vocea) et plus la clé HKCU\...\Run : lancé par la clé Run,
# pythonw.exe n'a pas de nom et apparaissait comme « Program » dans Gestionnaire des tâches →
# Applications de démarrage. Le raccourci y apparaît sous le nom « Nestor ».
param([switch]$Retirer)

$demarrage = [Environment]::GetFolderPath("Startup")
$raccourci = Join-Path $demarrage "Nestor.lnk"

# Anciennes entrées « Maison » (clé Run et son état activé/désactivé) : toujours retirées.
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Maison" -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" -Name "Maison" -ErrorAction SilentlyContinue

if ($Retirer) {
    Remove-Item $raccourci -ErrorAction SilentlyContinue
    Write-Host "Nestor ne démarrera plus avec Windows."
    return
}
$pythonw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
$script = Join-Path $PSScriptRoot "demarrer_nestor.pyw"
if (-not (Test-Path $pythonw)) { throw "Introuvable : $pythonw (lancez d'abord installer.ps1)" }
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($raccourci)
$lnk.TargetPath = $pythonw
$lnk.Arguments = "`"$script`""
$lnk.WorkingDirectory = $PSScriptRoot
$lnk.IconLocation = (Join-Path $PSScriptRoot "nestor\nestor.ico") + ",0"
$lnk.Description = "Nestor - assistant local (domotique, notes) pour Vocea et Prunel"
$lnk.Save()
Write-Host "Nestor démarrera avec Windows : $raccourci"
