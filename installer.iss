; ============================================================
;  屏间观测 ReadScreen — Windows 安装包
;  用法: ISCC.exe installer.iss
;  依赖: 先运行 build_exe.bat 生成 dist\ReadScreenDir\
; ============================================================

#define AppName "屏间观测 ReadScreen"
#define AppVersion "1.6.1"
#define AppExe "ReadScreen.exe"

[Setup]
AppId={{8F3A2C14-6B7D-4E29-9A51-2C8D4F6B1E37}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=ReadScreen
AppPublisherURL=https://github.com/1231-citizen/ReadScreen-Desktop
AppSupportURL=https://github.com/1231-citizen/ReadScreen-Desktop/issues
; 按用户安装，不需要管理员权限
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\ReadScreen
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=ReadScreen-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} 安装程序
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
UsePreviousAppDir=no
CloseApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 / Create desktop shortcut"; GroupDescription: "附加任务 / Additional icons"
Name: "startmenu"; Description: "创建开始菜单快捷方式 / Create Start Menu shortcut"; GroupDescription: "附加任务 / Additional icons"

[Files]
Source: "dist\ReadScreenDir\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "运行 {#AppName} / Launch"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\data"