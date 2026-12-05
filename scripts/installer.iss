; Inno Setup 6 script for LUMINA. Build dist\LUMINA first (PyInstaller lumina.spec), then:
;   ISCC.exe scripts\installer.iss   ->  release\LUMINA_Setup.exe
; Program files go to Program Files; all user data (config.json, settings.json, logs,
; WebView2 profile) lives in %LOCALAPPDATA%\LUMINA, so the install folder is never written to.

#define MyAppName "LUMINA"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "LUMINA Visualizer"
#define MyAppExeName "LUMINA.exe"

[Setup]
AppId={{9F82B348-12A5-4E7B-89D1-3BC8F786B124}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
; Program Files needs admin; the dialog lets a standard user install just for themselves.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=LUMINA_Setup
SetupIconFile=..\assets\lumina.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\LUMINA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Drop stale bundled files from a previous version before copying the new build.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
; Start Menu entry: Windows Search finds "LUMINA" from here.
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Audio-reactive LED visualizer"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
; Ask a running LUMINA to quit cleanly (it also drops its tray icon) before files are removed.
Filename: "{app}\{#MyAppExeName}"; Parameters: "--stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopLUMINA"

[Registry]
; The in-app "Start with Windows" toggle writes this value; remove it so nothing points at a deleted exe.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "LUMINA"; Flags: uninsdeletevalue dontcreatekey

[Code]
// Runs before any file is copied. Ask the running LUMINA to quit (it waits up to 15 s), then force-close
// only what is still alive, e.g. an older build that cannot hear --stop. A locked LUMINA.exe or _internal
// would otherwise leave a stale or half-copied install.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Exe: String;
begin
  Result := '';
  Exe := ExpandConstant('{app}\{#MyAppExeName}');
  if FileExists(Exe) then
    Exec(Exe, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // Exits 128 and does nothing when the graceful stop already worked.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
