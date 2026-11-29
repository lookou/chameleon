; Inno Setup 6 安装脚本。由 build_win.py 调用：ISCC /DMyVersion=… /DMyOutput=… /DMySource=… installer.iss
; 默认装在当前用户自己的目录，不需要管理员权限；装完不联网、不写注册表以外的系统位置。
#define MyName "审计脱敏与还原"
#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif
#ifndef MySource
  #define MySource "..\dist\审计脱敏与还原"
#endif
#ifndef MyOutput
  #define MyOutput "审计脱敏与还原-setup"
#endif

[Setup]
AppId={{6F2B9C1E-4D7A-4E8B-9A35-7C1D2E3F4A5B}
AppName={#MyName}
AppVersion={#MyVersion}
AppVerName={#MyName} {#MyVersion}
AppPublisher={#MyName}
VersionInfoVersion={#MyVersion}
DefaultDirName={autopf}\{#MyName}
DefaultGroupName={#MyName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename={#MyOutput}
SetupIconFile=icon\app.ico
UninstallDisplayIcon={app}\{#MyName}.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

#if FileExists(CompilerPath + "Languages\ChineseSimplified.isl")
[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#elif FileExists(CompilerPath + "Languages\Unofficial\ChineseSimplified.isl")
[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\Unofficial\ChineseSimplified.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："

[Files]
Source: "{#MySource}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyName}"; Filename: "{app}\{#MyName}.exe"
Name: "{group}\卸载 {#MyName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyName}"; Filename: "{app}\{#MyName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyName}.exe"; Description: "立即打开 {#MyName}"; Flags: nowait postinstall skipifsilent

; 卸载只删程序本身。用户的项目、词库、映射表在用户文件夹下的“审计脱敏”里，卸载时不动。
