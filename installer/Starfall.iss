; Starfall-<version>-Setup.exe: a per-user installer (no administrator rights) built by tools\package.ps1 -Installer.
; It copies the release package, runs setup.ps1 (Python, the Freefall engine and the speech models, about 1 GB,
; each checksum-verified), and adds a Start Menu shortcut and the `starfall` command. Uninstall from Windows
; Settings > Apps, or with: starfall uninstall.
;
;   ISCC.exe /DAppVersion=0.1.0 /DSourceDir=<staged package> /DOutputDir=<dist> installer\Starfall.iss

#ifndef AppVersion
  #error Pass /DAppVersion=<version>
#endif

[Setup]
AppId={{16951452-0458-4E70-B7D4-1880A7DC75B6}
AppName=Starfall
AppVersion={#AppVersion}
AppVerName=Starfall {#AppVersion}
AppPublisher=Starfall contributors
AppPublisherURL=https://github.com/starsailor2/STARFALL
AppSupportURL=https://github.com/starsailor2/STARFALL/issues
AppUpdatesURL=https://github.com/starsailor2/STARFALL/releases
DefaultDirName={%USERPROFILE}\Starfall
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#if Ver >= 0x07000000
; A 64-bit Setup, so the PowerShell it runs is the 64-bit one.
SetupArchitecture=x64
#endif
#if Ver >= 0x06070000
; RedirectionGuard would be inherited by setup.ps1 and stop uv from following its own Python links
; ("untrusted mount point"). Setup runs as the user, not elevated, so the guard protects nothing here.
RedirectionGuard=no
#endif
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=Starfall-{#AppVersion}-Setup
SetupIconFile={#SourceDir}\desktop\starfall.ico
UninstallDisplayIcon={app}\desktop\starfall.ico
UninstallDisplayName=Starfall
LicenseFile={#SourceDir}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
CloseApplications=no

[Tasks]
Name: "codex"; Description: "Also use a ChatGPT plan through the Codex CLI (first: install Node.js, then run  npm install -g @openai/codex  and  codex login)"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Run]
Filename: "{app}\Starfall.cmd"; WorkingDir: "{app}"; Description: "Start Starfall now"; Flags: postinstall nowait skipifsilent shellexec runminimized

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\starfall.ps1"" stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopStarfall"
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\starfall.ps1"" unregister"; Flags: runhidden waituntilterminated; RunOnceId: "UnregisterStarfall"

[UninstallDelete]
; Everything setup.ps1 downloaded and your settings, voiceprint and logs (state\). API keys stay in Windows
; Credential Manager until you remove them there.
Type: filesandordirs; Name: "{app}"

[Code]
function PowerShell(const Arguments: String; Show: Integer): Integer;
var
  ResultCode: Integer;
begin
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -ExecutionPolicy Bypass ' + Arguments, ExpandConstant('{app}'), Show,
          ewWaitUntilTerminated, ResultCode) then
    Result := ResultCode
  else
    Result := -1;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  { Updating over a running Starfall: stop it first, or its files stay locked. }
  if FileExists(ExpandConstant('{app}\tools\starfall.ps1')) then
    PowerShell('-File "' + ExpandConstant('{app}\tools\starfall.ps1') + '" stop', SW_HIDE);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Arguments: String;
  Failed: Boolean;
  ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Downloading Python, the Freefall engine and the speech models (about 1 GB)...';
    Arguments := '-File "' + ExpandConstant('{app}\setup.ps1') + '"';
    if WizardIsTaskSelected('codex') then
      Arguments := Arguments + ' -Codex';
    if WizardSilent then
    begin
      Failed := PowerShell(Arguments, SW_HIDE) <> 0;
    end else begin
      { In a window, and it stays open on failure so the message can be read. }
      Failed := not Exec(ExpandConstant('{sys}\cmd.exe'), '/c ""' + ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe') + '" -NoProfile -ExecutionPolicy Bypass ' + Arguments +
        ' || (echo. & echo Setup stopped: read the message above. & pause & exit /b 1)"',
        ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0);
    end;
    if Failed then
      SuppressibleMsgBox('Setup could not finish (see the window it showed). Starfall finishes setting itself up ' +
        'the next time you start it, or run:  starfall setup', mbError, MB_OK, IDOK);
    PowerShell('-File "' + ExpandConstant('{app}\tools\starfall.ps1') + '" register', SW_HIDE);
  end;
end;
