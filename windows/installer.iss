; ==============================================================================
; ADEET AI — PROFESSIONAL WINDOWS INSTALLER SCRIPT
; Inno Setup 6 Script for Adeet AI v2.0.2 (x64)
; ==============================================================================

#define MyAppName "Adeet AI"
#define MyAppVersion "2.1.2"
#define MyAppPublisher "Adeet"
#define MyAppURL "https://github.com/Adeet01/Adeet-AI"
#define MyAppExeName "AdeetAI.exe"
#define SourceDir "C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"

[Setup]
#ifdef TestInstall
AppId={{7E2D4B19-3A04-4E81-9F11-ADEET0000001}
AppMutex=Local\AdeetAI_TestInstall_Mutex
DefaultDirName={localappdata}\Programs\AdeetAI_Test
OutputBaseFilename=Adeet-AI-Setup-v2.1.2-TEST
#else
AppId={{9B7F1C42-7E81-4C5A-BF9E-0E6F831D8D20}
AppMutex=Local\AdeetAI_SingleInstance_Mutex
DefaultDirName={localappdata}\Programs\AdeetAI
OutputBaseFilename=Adeet-AI-Setup-v2.1.2
#endif
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir={#SourceDir}\release_build
SetupIconFile={#SourceDir}\app.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#MyAppExeName}
VersionInfoVersion=2.1.2.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Adeet AI — Personal Agents (Dots), Computer Use & Desktop Control Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\dist\AdeetAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\*.log"
Type: files; Name: "{app}\*.tmp"

[Code]
function WriteCloseHelperPs(): string;
var
  PsPath: string;
  Script: string;
begin
  PsPath := ExpandConstant('{tmp}\adeet_close.ps1');
  if not FileExists(PsPath) then
  begin
    Script :=
      'param([string]$AppDir, [string]$Mode)' + #13#10 +
      '$d = $AppDir.TrimEnd(''\'').ToLower() + ''\''' + #13#10 +
      '$appProcs = @(Get-Process -ErrorAction SilentlyContinue | Where-Object {' + #13#10 +
      '  try { $p = $_.Path; if (-not $p) { return $false }; $fn = [System.IO.Path]::GetFileName($p).ToLower(); ($fn -eq ''adeetai.exe'' -or $fn -eq ''qtwebengineprocess.exe'') -and $p.ToLower().StartsWith($d) } catch { $false }' + #13#10 +
      '})' + #13#10 +
      'if ($Mode -eq ''check'') { if ($appProcs.Count -gt 0) { exit 42 }; exit 0 }' + #13#10 +
      'if ($Mode -eq ''graceful'') {' + #13#10 +
      '  $appPids = @($appProcs | ForEach-Object { [int]$_.Id })' + #13#10 +
      '  $l5000 = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess' + #13#10 +
      '  if ($l5000 -and ($appPids -contains [int]$l5000)) {' + #13#10 +
      '    try { Invoke-WebRequest -UseBasicParsing -Uri ''http://127.0.0.1:5000/api/system/shutdown'' -Method POST -TimeoutSec 2 -ErrorAction SilentlyContinue | Out-Null } catch {}' + #13#10 +
      '  }' + #13#10 +
      '  Add-Type -TypeDefinition @"' + #13#10 +
      'using System;' + #13#10 +
      'using System.Runtime.InteropServices;' + #13#10 +
      'public class AdeetWinClose {' + #13#10 +
      '  public delegate bool EnumProc(IntPtr h, IntPtr l);' + #13#10 +
      '  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);' + #13#10 +
      '  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);' + #13#10 +
      '  [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint msg, IntPtr w, IntPtr l);' + #13#10 +
      '}' + #13#10 +
      '"@ -ErrorAction SilentlyContinue' + #13#10 +
      '  if ($appPids.Count -gt 0) {' + #13#10 +
      '    $cb = [AdeetWinClose+EnumProc]{' + #13#10 +
      '      param($h, $l)' + #13#10 +
      '      $wpid = 0' + #13#10 +
      '      [AdeetWinClose]::GetWindowThreadProcessId($h, [ref]$wpid) | Out-Null' + #13#10 +
      '      if ($appPids -contains $wpid) { [AdeetWinClose]::PostMessageW($h, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null }' + #13#10 +
      '      return $true' + #13#10 +
      '    }' + #13#10 +
      '    [AdeetWinClose]::EnumWindows($cb, [IntPtr]::Zero) | Out-Null' + #13#10 +
      '  }' + #13#10 +
      '  foreach ($pr in $appProcs) { try { $pr.CloseMainWindow() | Out-Null } catch {} }' + #13#10 +
      '  exit 0' + #13#10 +
      '}' + #13#10 +
      'if ($Mode -eq ''force'') {' + #13#10 +
      '  foreach ($pr in $appProcs) { try { Stop-Process -Id $pr.Id -Force -ErrorAction Stop } catch {} }' + #13#10 +
      '  Start-Sleep -Milliseconds 900' + #13#10 +
      '  $left = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { try { $p = $_.Path; if (-not $p) { return $false }; $fn = [System.IO.Path]::GetFileName($p).ToLower(); ($fn -eq ''adeetai.exe'' -or $fn -eq ''qtwebengineprocess.exe'') -and $p.ToLower().StartsWith($d) } catch { $false } })' + #13#10 +
      '  if ($left.Count -gt 0) { exit 1 }; exit 0' + #13#10 +
      '}' + #13#10;
    SaveStringToFile(PsPath, Script, False);
  end;
  Result := PsPath;
end;

function RunCloseHelper(const AppDir, Mode: string): Integer;
var
  PsPath, Params: string;
begin
  Result := -1;
  PsPath := WriteCloseHelperPs();
  Params := '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + PsPath + '" "' + RemoveBackslashUnlessRoot(AppDir) + '" ' + Mode;
  if not Exec('powershell.exe', Params, '', SW_HIDE, ewWaitUntilTerminated, Result) then
  begin
    Result := -1;
  end;
end;

function HasInstallDirProcesses(const AppDir: string): Boolean;
begin
  Result := False;
  if not DirExists(AppDir) then Exit;
  Result := (RunCloseHelper(AppDir, 'check') = 42);
end;

procedure RequestGracefulAppClose(const AppDir: string);
begin
  if not DirExists(AppDir) then Exit;
  RunCloseHelper(AppDir, 'graceful');
end;

function ForceCloseRemainingInstallProcesses(const AppDir: string): Boolean;
begin
  Result := True;
  if not DirExists(AppDir) then Exit;
  Result := (RunCloseHelper(AppDir, 'force') = 0);
end;

function WaitUntilInstallDirClear(const AppDir: string; MaxMs: Integer): Boolean;
var
  Elapsed: Integer;
begin
  Elapsed := 0;
  while Elapsed < MaxMs do
  begin
    if not HasInstallDirProcesses(AppDir) then
    begin
      Result := True;
      Exit;
    end;
    Sleep(500);
    Elapsed := Elapsed + 500;
  end;
  Result := not HasInstallDirProcesses(AppDir);
end;

function CloseAdeetForLifecycle(const ActionLabel: string; const IsSilent: Boolean; out FailureMsg: string): Boolean;
var
  AppDir: string;
  Choice: Integer;
begin
  Result := True;
  FailureMsg := '';
  AppDir := ExpandConstant('{app}');
  if not HasInstallDirProcesses(AppDir) then Exit;

  { Step 1: Graceful shutdown via localhost shutdown endpoint + WM_CLOSE }
  RequestGracefulAppClose(AppDir);
  if WaitUntilInstallDirClear(AppDir, 4000) then Exit;

  { Step 2: Legacy AdeetAI v2.0.1 kept running after WM_CLOSE due to its main loop }
  if not IsSilent then
  begin
    Choice := MsgBox(
      'Adeet AI or one of its background processes is still running in:' + #13#10 +
      AppDir + #13#10 + #13#10 +
      'Your conversations, database, settings, and API keys are stored separately and will remain untouched.' + #13#10 + #13#10 +
      'Click OK to close the remaining Adeet AI process cleanly and continue ' + ActionLabel + ', or Cancel to close it manually first.',
      mbConfirmation,
      MB_OKCANCEL
    );
    if Choice <> IDOK then
    begin
      FailureMsg := 'Adeet AI is still running in ' + AppDir + '. Please close Adeet AI completely and try again.';
      Result := False;
      Exit;
    end;
  end;

  if ForceCloseRemainingInstallProcesses(AppDir) and WaitUntilInstallDirClear(AppDir, 2500) then
  begin
    Result := True;
    Exit;
  end;

  FailureMsg :=
    'Setup was unable to close all Adeet AI processes running from:' + #13#10 +
    AppDir + #13#10 + #13#10 +
    'Please close AdeetAI.exe and QtWebEngineProcess.exe in Task Manager, then run Setup again.';
  Result := False;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ErrText: string;
  DataDir, BakDir, DbFile, CfgFile: string;
begin
  NeedsRestart := False;
  if not CloseAdeetForLifecycle('installation', WizardSilent(), ErrText) then
  begin
    Result := ErrText;
    Exit;
  end;
  DataDir := ExpandConstant('{localappdata}\Adeet AI');
  if DirExists(DataDir) then
  begin
    BakDir := DataDir + '\backups_pre_upgrade';
    ForceDirectories(BakDir);
    DbFile := DataDir + '\adeet_memory.db';
    CfgFile := DataDir + '\config.json';
    if FileExists(DbFile) then FileCopy(DbFile, BakDir + '\adeet_memory.db.bak', False);
    if FileExists(CfgFile) then FileCopy(CfgFile, BakDir + '\config.json.bak', False);
  end;
  Result := '';
end;

function InitializeUninstall(): Boolean;
var
  ErrText: string;
begin
  Result := CloseAdeetForLifecycle('uninstallation', UninstallSilent(), ErrText);
  if (not Result) and (not UninstallSilent()) then
  begin
    MsgBox(ErrText, mbError, MB_OK);
  end;
end;
