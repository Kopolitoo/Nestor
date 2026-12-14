# Compile le lanceur Nestor.exe avec le compilateur C# fourni avec Windows (.NET Framework 4).
#   powershell outils\lanceur\compiler.ps1 [-Version 0.1.0] [-Sortie <dossier>]
# Par défaut, Nestor.exe va à la racine du dépôt, à côté de .venv (ignoré par git).
param([string]$Version = "0.0.0", [string]$Sortie = "")
$ErrorActionPreference = "Stop"
$ici = $PSScriptRoot
$racine = (Resolve-Path (Join-Path $ici '..\..')).Path
if (-not $Sortie) { $Sortie = $racine }
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
# Le numéro de version, dans un fichier à part (attribut AssemblyFileVersion).
$fichierVersion = Join-Path ([IO.Path]::GetTempPath()) 'NestorVersion.cs'
"[assembly: System.Reflection.AssemblyVersion(""$Version.0"")]`n[assembly: System.Reflection.AssemblyFileVersion(""$Version.0"")]" |
    Set-Content -Encoding UTF8 $fichierVersion
& "$fw\csc.exe" /nologo /target:winexe /optimize+ /codepage:65001 /out:"$Sortie\Nestor.exe" `
    /win32icon:"$racine\nestor\nestor.ico" /r:System.Windows.Forms.dll `
    "$ici\Nestor.cs" $fichierVersion
if ($LASTEXITCODE -ne 0) { throw "Échec de la compilation du lanceur" }
Write-Output "Compilé : $Sortie\Nestor.exe"
