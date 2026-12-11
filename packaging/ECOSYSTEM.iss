; ECOSYSTEM — 生態系シミュレーションゲーム Inno Setup インストーラー定義
; 事前に packaging\build_exe.ps1 を実行し、dist\ECOSYSTEM\ECOSYSTEM.exe を生成してからコンパイルしてください。

#define MyAppName "ECOSYSTEM"
#define MyAppDisplayName "ECOSYSTEM — 生態系シミュレーションゲーム"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "ECOSYSTEM Project"
#define MyAppExeName "ECOSYSTEM.exe"

[Setup]
; 固定 GUID (アップデート時に同じアプリとして上書きインストールされるように変更しないこと)
AppId={{8F5E3B2A-7C41-4D9E-A62F-1C9A7E5B4D20}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppDisplayName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
; 標準構成: 管理者権限 (UAC 確認画面あり) で Program Files にインストールする。
; 学校の管理者権限なし PC 向けに配布する場合は、下の行を
;   PrivilegesRequired=lowest
; に変更すると、UAC なしでユーザー領域 ({localappdata}\Programs\ECOSYSTEM) にインストールできます。
PrivilegesRequired=admin
OutputDir=..\dist\installer
OutputBaseFilename=ECOSYSTEM_Setup
SetupIconFile=ecosystem.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppDisplayName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\ECOSYSTEM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
