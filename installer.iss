; Inno Setup script - turns dist\SmartBreakReminder into Setup.exe
#define AppName "Smart Break and Task Reminder"
#define AppVersion "1.0.0"
#define ExeName "SmartBreakReminder.exe"

[Setup]
AppId={{B1E7A0C2-5D3F-4F8A-9C61-3A2E7D9F4B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Acelord
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputBaseFilename=SmartBreakReminder-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#ExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Per-user install: no administrator rights needed
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked
Name: "startup"; Description: "Start automatically when I sign in to Windows"; Flags: unchecked

[Files]
Source: "dist\SmartBreakReminder\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Registry]
; Same value name the app's own "Start with Windows" setting uses
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SmartBreakReminder"; ValueData: """{app}\{#ExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#ExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
