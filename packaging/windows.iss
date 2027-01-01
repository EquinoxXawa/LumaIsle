[Setup]
AppId={{AC875173-B628-420D-9BD5-CE4CA81AF3F9}
AppName=LumaIsle
AppVersion={#AppVersion}
AppPublisher=LumaIsle
SetupIconFile={#Payload}\assets\brand\lumaisle.ico
DefaultDirName={localappdata}\Programs\LumaIsle
DefaultGroupName=LumaIsle
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AllowNoIcons=yes
DisableProgramGroupPage=no
Compression=lzma2/fast
SolidCompression=yes
RestartApplications=no
OutputDir={#OutputDir}
OutputBaseFilename=lumaisle-{#AppVersion}-windows-x64-setup
UninstallDisplayName=LumaIsle
UninstallDisplayIcon={app}\assets\brand\lumaisle.ico
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："; Flags: unchecked
Name: "autostart"; Description: "随 Windows 启动 LumaIsle（灵动岛开机自动显示）"; GroupDescription: "启动选项："; Flags: checkedonce

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\LumaIsle"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\run.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\brand\lumaisle.ico"
Name: "{group}\Uninstall LumaIsle"; Filename: "{uninstallexe}"
Name: "{autodesktop}\LumaIsle"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\run.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\brand\lumaisle.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "LumaIsle"; ValueData: """{app}\runtime\pythonw.exe"" -B ""{app}\run.pyw"""; Tasks: autostart

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\run.pyw"""; WorkingDir: "{app}"; Description: "Start LumaIsle"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
#include CleanupRules

[Code]
// Progress is advisory. Setup's exit code and installed files decide success.
var
  ProgressWindow, PreviousProgress: Integer;

function PostProgress(Window, Msg, Value, Extra: Integer): Boolean;
  external 'PostMessageW@user32.dll stdcall';

procedure InitializeWizard();
begin
  ProgressWindow := StrToIntDef(GetEnv('LUMAISLE_PROGRESS_HWND'), 0);
  PreviousProgress := -1;
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Current: Integer;
begin
  if (ProgressWindow = 0) or (MaxProgress <= 0) then exit;
  Current := Round(1000.0 * CurProgress / MaxProgress);
  if Current <> PreviousProgress then begin
    PreviousProgress := Current;
    PostProgress(ProgressWindow, $85A1, Current, 0);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  RunKey, Command, Expected: String;
begin
  if CurUninstallStep = usUninstall then begin
    RunKey := 'Software\Microsoft\Windows\CurrentVersion\Run';
    Expected := ExpandConstant('"{app}\runtime\pythonw.exe" -B "{app}\run.pyw"');
    if RegQueryStringValue(HKCU, RunKey, 'LumaIsle', Command) then
      if CompareText(Command, Expected) = 0 then
        RegDeleteValue(HKCU, RunKey, 'LumaIsle');
  end;
end;
