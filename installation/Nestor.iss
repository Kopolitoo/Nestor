; Installateur de Nestor (Nestor-<version>-setup.exe), fait avec Inno Setup 6
; (https://jrsoftware.org/isinfo.php), sur le modèle de ceux de Prunel et de Vocea.
;
; Copie Nestor dans le dossier de l'utilisateur (%LOCALAPPDATA%\Programs\Nestor : pas besoin
; d'être administrateur, et Nestor peut y écrire ses réglages, son journal et son historique),
; puis lance installer.ps1 qui télécharge Python 3.12 et les modules.
; Ajoute Nestor au menu Démarrer, au bureau et au démarrage de Windows (cochés : les rappels
; ne sonnent que si Nestor tourne).
; Désinstallation : « Paramètres > Applications ». Les fichiers personnels ne sont jamais
; effacés : notes et agenda (Documents\Nestor), clés des appareils (config\appareils.yaml),
; historique de la consommation (donnees\), journal (logs\nestor.log).
;
; Fabriqué par installation\fabriquer.ps1 (sur GitHub, voir .github/workflows/installateur.yml) :
;   ISCC.exe /DAppVersion=0.1.0 /DSource=<dossier du dépôt> /DOutputFolder=<dossier> Nestor.iss
; Le dossier source est une copie propre du dépôt (rien d'ignoré par .gitignore) et contient
; outils\uv\uv.exe et Nestor.exe, fabriqués par fabriquer.ps1.
;
; Enregistré en UTF-8 AVEC BOM : Inno Setup lit alors correctement les lettres accentuées.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Source
  #define Source ".."
#endif
#ifndef OutputFolder
  #define OutputFolder "..\build\installateur"
#endif

[Setup]
; Identifie Nestor dans Windows : ne jamais le changer, sinon une mise à jour serait un
; deuxième programme.
AppId={{F76ED94B-6804-4611-8BF4-4BA51E457FA5}
AppName=Nestor
AppVersion={#AppVersion}
AppVerName=Nestor {#AppVersion}
AppPublisher=Nestor
AppPublisherURL=https://kopol.xyz
AppSupportURL=https://github.com/Kopolitoo/Nestor/issues
VersionInfoVersion={#AppVersion}
; Pour l'utilisateur seul, sans droits d'administrateur : {autopf} = %LOCALAPPDATA%\Programs.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Nestor
; Le moins de pages possible (chaque clic coûte un effort au regard) : ni dossier, ni
; dossier du menu Démarrer à choisir ; la seule page avant la copie est celle des cases
; (bureau, démarrage de Windows), dont le bouton devient « Installer ».
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
ShowLanguageDialog=no
; Nestor est fermé par le [Code] ci-dessous, sans demander.
CloseApplications=no
WizardStyle=modern
SetupIconFile={#Source}\nestor\nestor.ico
UninstallDisplayIcon={app}\Nestor.exe
UninstallDisplayName=Nestor
; Python et les modules, téléchargés après la copie : environ 150 Mo.
ExtraDiskSpaceRequired=157286400
OutputDir={#OutputFolder}
OutputBaseFilename=Nestor-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
fr.Environnement=Téléchargement de Python et des modules de Nestor (une ou deux minutes, environ 100 Mo)…
fr.EnvironnementRate=L'installation de Python et des modules de Nestor n'a pas réussi (connexion Internet ?).%n%nLe détail est dans %1.%n%nPour réessayer : menu Démarrer > Nestor - outils > Réparer l'installation de Nestor.
fr.Demarrage=Démarrer Nestor avec Windows (conseillé : les rappels ne sonnent que si Nestor tourne)
fr.Autres=Autres options :
fr.Journal=Nestor avec le journal
fr.Reparer=Réparer l'installation de Nestor
fr.Cles=Récupérer les clés des appareils Tuya
fr.Ouvrir=Ouvrir Nestor

[Tasks]
; Raccourci sur le bureau, coché (la case garde le dernier choix lors d'une mise à jour).
Name: "bureau"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; Démarrage avec Windows : coché, Nestor est un service qui tourne en fond (rappels, synchro).
Name: "demarrage"; Description: "{cm:Demarrage}"; GroupDescription: "{cm:Autres}"

[InstallDelete]
; Le code : vidé avant la copie, pour qu'aucun ancien fichier ne reste.
Type: filesandordirs; Name: "{app}\nestor"

[Files]
; Le programme. Uniquement des fichiers suivis par git : la copie du dépôt faite sur GitHub
; ne contient aucun fichier personnel (voir .gitignore).
Source: "{#Source}\nestor\*.py"; DestDir: "{app}\nestor"; Flags: ignoreversion
Source: "{#Source}\nestor\*.html"; DestDir: "{app}\nestor"; Flags: ignoreversion
Source: "{#Source}\nestor\nestor.ico"; DestDir: "{app}\nestor"; Flags: ignoreversion
Source: "{#Source}\outils\lanceur\*"; DestDir: "{app}\outils\lanceur"; Flags: ignoreversion
Source: "{#Source}\outils\recuperer_cles.py"; DestDir: "{app}\outils"; Flags: ignoreversion
Source: "{#Source}\outils\recuperer_cles.bat"; DestDir: "{app}\outils"; Flags: ignoreversion
Source: "{#Source}\outils\uv\uv.exe"; DestDir: "{app}\outils\uv"; Flags: ignoreversion
Source: "{#Source}\graphisme\nestor.svg"; DestDir: "{app}\graphisme"; Flags: ignoreversion
; L'exemple de configuration ; config\appareils.yaml (clés des appareils) est personnel,
; écrit par Nestor, et reste.
Source: "{#Source}\config\appareils.exemple.yaml"; DestDir: "{app}\config"; Flags: ignoreversion
Source: "{#Source}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\installer.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\lancer.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\lancer_console.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\Nestor.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Nestor.exe (outils\lanceur) lance « pythonw -m nestor » sans fenêtre noire ; grâce à lui,
; Windows affiche « Nestor » et son icône (et non « pythonw » ou « Program ») dans le menu
; Démarrer et dans les applications au démarrage. Avec --ouvrir, il ouvre aussi la page.
Name: "{autoprograms}\Nestor"; Filename: "{app}\Nestor.exe"; Parameters: "--ouvrir"; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"
Name: "{autodesktop}\Nestor"; Filename: "{app}\Nestor.exe"; Parameters: "--ouvrir"; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"; Tasks: bureau
Name: "{userstartup}\Nestor"; Filename: "{app}\Nestor.exe"; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"; Tasks: demarrage
; Les outils, dans un dossier à part du menu Démarrer.
Name: "{autoprograms}\Nestor - outils\{cm:Journal}"; Filename: "{app}\lancer_console.bat"; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"
Name: "{autoprograms}\Nestor - outils\{cm:Cles}"; Filename: "{app}\outils\recuperer_cles.bat"; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"
Name: "{autoprograms}\Nestor - outils\{cm:Reparer}"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\nestor\nestor.ico"

[Run]
; Dernière page : « Ouvrir Nestor » (coché), seulement si Python et les modules sont là.
Filename: "{app}\Nestor.exe"; Parameters: "--ouvrir"; WorkingDir: "{app}"; Description: "{cm:Ouvrir}"; Flags: nowait postinstall skipifsilent; Check: EnvironnementPret

[UninstallDelete]
; Ce qui a été téléchargé ou fabriqué après la copie. Les fichiers personnels restent :
; config\appareils.yaml, donnees\, logs\nestor.log, et Documents\Nestor (notes, agenda).
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\.python"
Type: filesandordirs; Name: "{app}\nestor"
Type: filesandordirs; Name: "{app}\outils\__pycache__"
Type: files; Name: "{app}\logs\installation.log"
Type: dirifempty; Name: "{app}\logs"
Type: dirifempty; Name: "{app}\config"
Type: dirifempty; Name: "{app}\donnees"
Type: dirifempty; Name: "{app}\graphisme"
Type: dirifempty; Name: "{app}\outils\uv"
Type: dirifempty; Name: "{app}\outils\lanceur"
Type: dirifempty; Name: "{app}\outils"
Type: dirifempty; Name: "{app}"

[Code]
var
  EnvironnementOk: Boolean;

// Le PowerShell 64 bits de Windows ({sysnative} : l'installateur est un programme 32 bits).
function PowerShell: String;
begin
  if IsWin64 then
    Result := ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe')
  else
    Result := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
end;

// Ferme chaque Nestor lancé depuis ce dossier (le pythonw.exe du .venv et le Python de
// .python) : on ne peut pas remplacer les fichiers d'un programme en marche. Un Nestor
// lancé depuis un autre dossier n'est pas touché.
procedure FermerNestor;
var
  Dossier, Commande: String;
  ResultCode: Integer;
begin
  Dossier := AddBackslash(ExpandConstant('{app}'));
  StringChangeEx(Dossier, '''', '''''', True);
  Commande := '-NoProfile -Command "$d = ''' + Dossier + '''; '
    + 'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) } | '
    + 'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  if Exec(PowerShell, Commande, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Sleep(1000);
end;

// Lance installer.ps1 dans une fenêtre visible (on y voit l'avancement du téléchargement).
procedure InstallerEnvironnement;
var
  ResultCode: Integer;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('Environnement');
  WizardForm.ProgressGauge.Style := npbstMarquee;
  EnvironnementOk := Exec(PowerShell,
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer.ps1') + '" -SansPause',
    ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
  WizardForm.ProgressGauge.Style := npbstNormal;
  if not EnvironnementOk then
    SuppressibleMsgBox(FmtMessage(CustomMessage('EnvironnementRate'), [ExpandConstant('{app}\logs\installation.log')]),
      mbError, MB_OK, IDOK);
end;

function EnvironnementPret: Boolean;
begin
  Result := EnvironnementOk and FileExists(ExpandConstant('{app}\.venv\Scripts\pythonw.exe'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  FermerNestor;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    InstallerEnvironnement;
end;

function InitializeUninstall: Boolean;
begin
  FermerNestor;
  Result := True;
end;
