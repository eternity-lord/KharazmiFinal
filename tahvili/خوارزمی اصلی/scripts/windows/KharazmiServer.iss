#define MyAppName "Kharazmi Server"
#define MyAppVersion "1.0.15"
[Setup]
AppId={{98E1E6AA-4682-4FC5-AFC5-1B078F7E3B73}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\KharazmiServer
DefaultGroupName=Kharazmi Server
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist\installer
#ifdef UPDATE_ONLY
OutputBaseFilename=KharazmiServer-Update
DisableDirPage=yes
#else
OutputBaseFilename=KharazmiServer-Setup
#endif
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\..\dist\KharazmiServer\*"; DestDir: "{app}\KharazmiServer"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\KharazmiService.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup-helper.ps1"; Flags: dontcopy
Source: "setup-helper.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "tcp-owners.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "firewall.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "AdminWizard.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "ShowAddress.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\docs\WINDOWS_INSTALLER_CUSTOMER_GUIDE.md"; DestDir: "{app}"; Flags: ignoreversion

Source: "RoundOldSessions.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "UpdateNotifier.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\KharazmiUpdateNotifier.exe"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
#ifndef CI_TEST
Root: HKLM64; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KharazmiServerUpdateNotifier"; ValueData: """{app}\KharazmiUpdateNotifier.exe"""; Flags: uninsdeletevalue
#endif

[Run]
#ifndef CI_TEST
Filename: "{app}\KharazmiUpdateNotifier.exe"; Flags: nowait skipifsilent runasoriginaluser
#endif

[Icons]
Name: "{group}\اصلاح مبلغ جلسات قبلی"; Filename: "{app}\KharazmiUpdateNotifier.exe"; Parameters: "--round-old"; WorkingDir: "{app}"
Name: "{group}\Check for server updates"; Filename: "{app}\KharazmiUpdateNotifier.exe"; Parameters: "--check"; WorkingDir: "{app}"
Name: "{group}\Create first admin"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\AdminWizard.ps1"" -Mode FirstAdmin"; WorkingDir: "{app}"
Name: "{group}\Reset password"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\AdminWizard.ps1"" -Mode ResetPassword"; WorkingDir: "{app}"
Name: "{group}\Show server address"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\ShowAddress.ps1"""; WorkingDir: "{app}"
Name: "{group}\Open data folder"; Filename: "{commonappdata}\KharazmiServer"
Name: "{group}\Customer guide"; Filename: "{sys}\notepad.exe"; Parameters: """{app}\WINDOWS_INSTALLER_CUSTOMER_GUIDE.md"""
Name: "{group}\Uninstall Kharazmi Server"; Filename: "{uninstallexe}"

[Code]
var
  DataDir: String;
  IsUpdate: Boolean;
  ResumeConfig: Boolean;
  PortPage: TInputQueryWizardPage;
  SelectedPort: Integer;

function SetupDataDir(): String;
begin
  Result := ExpandConstant('{commonappdata}\KharazmiServer');
#ifdef CI_TEST
  Result := ExpandConstant('{param:TESTDATADIR|}');
  if Result = '' then RaiseException('CI test data directory is required.');
#endif
end;

function InitDataDir(): Boolean;
begin
  DataDir := SetupDataDir();
  IsUpdate := FileExists(DataDir + '\gaj_db.db');
  ResumeConfig := False;
  Result := True;
end;

function InitializeSetup(): Boolean;
begin
  Result := InitDataDir();
#ifdef UPDATE_ONLY
  if not IsUpdate or not FileExists(DataDir + '\.env') then begin
    if not WizardSilent then
      MsgBox('This update requires an existing Kharazmi Server database and configuration. No data was changed.', mbError, MB_OK);
    Result := False;
  end;
#endif
end;

procedure InitializeWizard();
begin
  PortPage := CreateInputQueryPage(wpSelectDir, 'Server port',
    'Select the TCP port used on the private network.',
    'Use a port between 1 and 65535. Do not expose this server to the internet.');
  PortPage.Add('Port:', False);
  PortPage.Values[0] := '8000';
#ifdef CI_TEST
  PortPage.Values[0] := ExpandConstant('{param:TESTPORT|8000}');
#endif
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := IsUpdate and (PageID = PortPage.ID);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = PortPage.ID then begin
    SelectedPort := StrToIntDef(PortPage.Values[0], 0);
    if (SelectedPort < 1) or (SelectedPort > 65535) then begin
      MsgBox('Enter a port between 1 and 65535.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function InvokeHelper(Helper, ActionName: String; DeleteData: Boolean): Boolean;
var Params, UpdateValue: String; ExitCode: Integer;
begin
  if IsUpdate then UpdateValue := 'true' else UpdateValue := 'false';
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + Helper +
    '" -Action ' + ActionName + ' -DataDir "' + DataDir + '" -AppDir "' +
    ExpandConstant('{app}') + '" -Update ' + UpdateValue + ' -Port ' + IntToStr(SelectedPort);
  if DeleteData then Params := Params + ' -DeleteData';
  if ResumeConfig and (ActionName = 'Prepare') then Params := Params + ' -ResumeConfig';
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if SelectedPort = 0 then SelectedPort := StrToIntDef(PortPage.Values[0], 8000);
  if (SelectedPort < 1) or (SelectedPort > 65535) then begin
    Result := 'Invalid port.';
    exit;
  end;
  if not IsUpdate and FileExists(DataDir + '\.env') then begin
    if WizardSilent then begin
      Result := 'Existing configuration requires explicit interactive recovery.';
      exit;
    end;
    ResumeConfig := MsgBox('An existing configuration was found without a database. Reuse it to resume the interrupted installation? No configuration or key will be overwritten.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
    if not ResumeConfig then begin
      Result := 'Installation cancelled; existing configuration was preserved.';
      exit;
    end;
  end;
  ExtractTemporaryFile('setup-helper.ps1');
  if not InvokeHelper(ExpandConstant('{tmp}\setup-helper.ps1'), 'Prepare', False) then
    Result := 'Preparation failed. Stop other server processes and check the data directory. No database was intentionally modified.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var ExitCode: Integer; Params: String;
begin
  if CurStep = ssPostInstall then begin
    if not InvokeHelper(ExpandConstant('{app}\setup-helper.ps1'), 'Finalize', False) then
      RaiseException('Server startup failed. Check the service log. If a backup was created, look in: ' + DataDir + '\backups');
    if not IsUpdate and not WizardSilent then begin
      Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\AdminWizard.ps1') + '" -Mode FirstAdmin';
      if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, '', SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then
        RaiseException('First admin was not created. The server remains bound to localhost. Use the Create first admin shortcut to continue.');
      Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\ShowAddress.ps1') + '"';
      Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, '', SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode);
    end;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  DataDir := SetupDataDir();
  IsUpdate := True;
  SelectedPort := 8000;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var DeleteData: Boolean;
begin
  if CurUninstallStep = usUninstall then begin
    DeleteData := False;
    if not UninstallSilent then
      DeleteData := MsgBox('Delete ALL server data, backups and configuration? Choose No to keep them.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
    if not InvokeHelper(ExpandConstant('{app}\setup-helper.ps1'), 'Uninstall', DeleteData) then
      RaiseException('Could not stop or remove the service safely. Data has not been intentionally deleted.');
  end;
end;
