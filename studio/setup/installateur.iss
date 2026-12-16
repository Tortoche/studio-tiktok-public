; StudioTikTok-Setup.exe. Built by studio/setup/construire_exe.py (pnpm exe), which passes Src (the files to embed),
; Sortie and Taches (the optional components, generated from composants.json).
; Silent install: /VERYSILENT /DIR="..." /DONNEES="..." [/TASKS="c_ytdlp,desktopicon"] [/PREREQUIS=0]
[Setup]
AppId={{6B1E2C47-9A0D-4F53-8E5B-57D1C2A9F3E1}
AppName=Studio TikTok
AppVersion={#Version}
DefaultDirName={autopf}\StudioTikTok
PrivilegesRequired=lowest
DisableDirPage=no
DisableProgramGroupPage=yes
OutputDir={#Sortie}
OutputBaseFilename=StudioTikTok-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
UninstallDisplayName=Studio TikTok
; the app's icon (the public export swaps it, see publier_public.py): also the icon of the uninstaller
SetupIconFile={#Src}\studio\app\public\icon.ico
UninstallDisplayIcon={app}\studio\app\public\icon.ico

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Raccourci sur le bureau"
#include Taches

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Studio TikTok"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\studio\app\lancer.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\studio\app\public\icon.ico"
Name: "{autoprograms}\Arrêter Studio TikTok"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\studio\app\arreter.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\studio\app\public\icon.ico"
Name: "{autoprograms}\Studio TikTok - compléter l'installation"; Filename: "powershell.exe"; Parameters: "{code:Commande} -Pause"; WorkingDir: "{app}"; IconFilename: "{app}\studio\app\public\icon.ico"
Name: "{autodesktop}\Studio TikTok"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\studio\app\lancer.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\studio\app\public\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\studio\app\lancer.vbs"""; WorkingDir: "{app}"; Description: "Lancer le Studio TikTok"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\studio\app\arreter.vbs"" /silencieux"; RunOnceId: "Arreter"

[UninstallDelete]
; what the install steps created inside the app; the data folder is never listed here
Type: filesandordirs; Name: "{app}\openfilm"
Type: filesandordirs; Name: "{app}\studio"
Type: filesandordirs; Name: "{app}\engine"
Type: files; Name: "{app}\dossier-donnees.txt"
Type: dirifempty; Name: "{app}"

[Code]
var
  PageDonnees: TInputDirWizardPage;
  Donnees: String;

procedure InitializeWizard;
begin
  PageDonnees := CreateInputDirPage(wpSelectDir, 'Dossier de données', 'Où ranger les données du studio ?',
    'Moteur 3D, banques gratuites, réglages et vidéos (plusieurs Go). La désinstallation les garde.', False, '');
  PageDonnees.Add('');
  PageDonnees.Values[0] := ExpandConstant('{param:DONNEES|}');
  if PageDonnees.Values[0] = '' then
    PageDonnees.Values[0] := GetPreviousData('Donnees', ExpandConstant('{localappdata}\StudioTikTok'));
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Donnees', PageDonnees.Values[0]);
end;

function Dans(Enfant, Parent: String): Boolean;
begin
  Result := Pos(Lowercase(AddBackslash(Parent)), Lowercase(AddBackslash(Enfant))) = 1;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var App, D: String;
begin
  Result := '';
  App := ExpandConstant('{app}');
  D := PageDonnees.Values[0];
  if (ExtractFileDrive(D) = '') or Dans(D, App) or Dans(App, D) then
    Result := 'Le dossier de données doit être un chemin complet, séparé du dossier du programme.'
  else if DirExists(App + '\.git') then
    Result := 'Ce dossier est un dépôt de développement (.git) : choisis-en un autre.';
end;

{ the arguments of powershell.exe: the mandatory components plus the optional ones that were ticked }
function Commande(Param: String): String;
var Taches, T, Liste: String; P: Integer;
begin
  Taches := WizardSelectedTasks(False) + ',';
  Liste := '';
  repeat
    P := Pos(',', Taches);
    T := Copy(Taches, 1, P - 1);
    Delete(Taches, 1, P);
    if Copy(T, 1, 2) = 'c_' then Liste := Liste + Copy(T, 3, Length(T)) + ',';
  until Taches = '';
  Result := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\studio\setup\install.ps1') +
    '" -Oui -Optionnels "' + Liste + '"';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Lignes: TArrayOfString; Code, Fenetre: Integer;
begin
  if CurStep <> ssPostInstall then exit;
  SetArrayLength(Lignes, 1);
  Lignes[0] := PageDonnees.Values[0];
  ForceDirectories(Lignes[0]);
  SaveStringsToUTF8File(ExpandConstant('{app}\dossier-donnees.txt'), Lignes, False);
  if ExpandConstant('{param:PREREQUIS|1}') = '0' then exit;
  DeleteFile(Lignes[0] + '\journaux\resume.txt');
  WizardForm.StatusLabel.Caption := 'Installation des composants (la fenêtre bleue montre la progression)...';
  if WizardSilent then Fenetre := SW_HIDE else Fenetre := SW_SHOW;
  if not Exec('powershell.exe', Commande(''), ExpandConstant('{app}'), Fenetre, ewWaitUntilTerminated, Code) then
    Log('powershell introuvable');
  Log('install.ps1 : code ' + IntToStr(Code));
end;

procedure CurPageChanged(CurPageID: Integer);
var Lignes: TArrayOfString; Memo: TNewMemo; I: Integer; Texte: String;
begin
  if CurPageID <> wpFinished then exit;
  Texte := 'Aucun composant vérifié. Menu Démarrer : « Studio TikTok - compléter l''installation ».';
  if LoadStringsFromFile(PageDonnees.Values[0] + '\journaux\resume.txt', Lignes) then
  begin
    Texte := '';
    for I := 0 to GetArrayLength(Lignes) - 1 do Texte := Texte + Lignes[I] + #13#10;
  end;
  WizardForm.FinishedLabel.Caption := 'Bilan de l''installation :';
  WizardForm.FinishedLabel.Height := ScaleY(20);
  Memo := TNewMemo.Create(WizardForm);
  Memo.Parent := WizardForm.FinishedPage;
  Memo.SetBounds(WizardForm.FinishedLabel.Left, WizardForm.FinishedLabel.Top + ScaleY(24),
    WizardForm.FinishedLabel.Width, ScaleY(150));
  Memo.ReadOnly := True;
  Memo.ScrollBars := ssBoth;
  Memo.WordWrap := False;
  Memo.Text := Texte;
  WizardForm.RunList.Top := Memo.Top + Memo.Height + ScaleY(8);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var Lignes: TArrayOfString; App: String; Code: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    App := ExpandConstant('{app}');
    if LoadStringsFromFile(App + '\dossier-donnees.txt', Lignes) and (GetArrayLength(Lignes) > 0) then
      Donnees := Trim(Lignes[0]);
    { the nightly backup task, only if it runs this copy of the studio }
    StringChangeEx(App, '''', '''''', True);
    Exec('powershell.exe', '-NoProfile -Command "$t = Get-ScheduledTask ''Studio TikTok - Sauvegarde'' -ErrorAction SilentlyContinue; ' +
      'if ($t -and ($t.Actions[0].Arguments + $t.Actions[0].Execute).Contains(''' + App + '\'')) { $t | Unregister-ScheduledTask -Confirm:$false }"',
      '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
  if (CurUninstallStep = usPostUninstall) and (Donnees <> '') and DirExists(Donnees) then
    if SuppressibleMsgBox('Supprimer aussi tes données (vidéos, moteur 3D, banques, clés et réglages) ?' + #13#10 + Donnees + #13#10#13#10 +
      'Cette suppression est définitive.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      { only the studio's own entries: the chosen folder may hold other things }
      DelTree(Donnees + '\projets', True, True, True);
      DelTree(Donnees + '\town-story-engine', True, True, True);
      DelTree(Donnees + '\assets-libres', True, True, True);
      DelTree(Donnees + '\outils', True, True, True);
      DelTree(Donnees + '\journaux', True, True, True);
      DelTree(Donnees + '\sauvegarde', True, True, True);
      DeleteFile(Donnees + '\usage.jsonl');
      DeleteFile(Donnees + '\reglages.env');
      RemoveDir(Donnees);
    end;
end;
