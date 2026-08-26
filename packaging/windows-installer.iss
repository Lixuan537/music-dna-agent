#define AppName "Music DNA Agent"
#define AppVersion "0.3.0"
#define AppPublisher "Music DNA Agent"
#define AppExeName "Music DNA Agent.exe"

[Setup]
AppId={{F6DA8D2C-3487-45D7-BD53-CDEB798D4D11}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\release
OutputBaseFilename=Music-DNA-Agent-v0.3.0-beta.1-windows-x64
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExeName}

[Files]
Source: "..\dist\Music DNA Agent\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut / 创建桌面快捷方式"; GroupDescription: "Shortcuts / 快捷方式"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch Music DNA Agent / 启动软件"; Flags: nowait postinstall skipifsilent
