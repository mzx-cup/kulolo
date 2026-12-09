; 手机遥控台 —— Inno Setup 6 安装脚本
;
; 不要直接双击编译。用 `python release.py` 调它，release.py 会传进来：
;   /DAppVersion=1.7.2          版本号（唯一来源是 app_version.py）
;   /DSourceDir=dist\手机遥控台  onedir 产物目录
;   /DOutputDir=dist\release    安装包输出目录
;   /DSetupBaseName=setup_v1.7.2
;
; 设计要点
; --------------------------------------------------
; * **装到用户目录**（%LOCALAPPDATA%\Programs\手机遥控台），不弹 UAC。
;   内部工具装在 Program Files 里，每次升级都要管理员，反而更麻烦。
; * **UsePreviousAppDir**：新版 setup 会自动找到上次装的目录并原地覆盖。
; * **CloseApplications**：安装前让 Windows 重启管理器把正在跑的旧版关掉，
;   装完再自动拉起来（RestartApplications）。否则新版 exe 会被占用写不进去。
; * **不碰 %APPDATA%\phone-remote**：设备记录、截图、记账都在那儿，升级/卸载
;   都不删 —— 重装后设备列表还在。
; * 卸载时顺手清掉升级过程留下的 .old-* / .update-stage。

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
; VersionInfoVersion / ProductVersion 必须是纯数字（"1.7.3beta" 编译不过），
; release.py 会额外传一份 numeric_version()（如 "1.7.3.0"）。单独编译时兜底：
#ifndef AppVersionNumeric
  #define AppVersionNumeric "0.0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\手机遥控台"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\release"
#endif
#ifndef SetupBaseName
  #define SetupBaseName "setup"
#endif

#define AppName "手机遥控台"
#define AppExe "手机遥控台.exe"
#define AppId "{{6F2C9B4E-3D18-4C7A-9E51-2B7D8A4F0C63}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} v{#AppVersion}
AppPublisher=Archermind
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; 用户目录安装：不需要管理员，升级不用再输密码
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#OutputDir}
OutputBaseFilename={#SetupBaseName}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} v{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 安装前请旧版退场，装完再拉起来
CloseApplications=yes
RestartApplications=yes
AllowNoIcons=yes
; 版本号写进 exe 的资源，方便右键看属性
VersionInfoVersion={#AppVersionNumeric}
VersionInfoCompany=Archermind
VersionInfoDescription={#AppName} 安装程序
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersionNumeric}
; 目录里的已装文件先记下来，卸载时删干净
UsePreviousAppDir=yes
UsePreviousGroup=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
; 整个 onedir 全量铺进去。安装包本身走本地共享盘/局域网，264 MB 几秒钟；
; 日常小版本更新**不用**跑它，走程序里「检查更新」只下变化的几 MB。
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 清单只在安装时有用，运行时不需要，但留着方便排查版本
Source: "{#SourceDir}\_manifest.json"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "立即运行 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 升级过程留下的临时文件（Inno 只删它自己装进去的）
Type: filesandordirs; Name: "{app}\.update-stage"
Type: filesandordirs; Name: "{app}\_internal\_adb_tmp"
Type: files; Name: "{app}\.update-plan.json"
Type: files; Name: "{app}\.update.log"
Type: files; Name: "{app}\.update-done.json"
; 注意：不要删 {localappdata}\Programs\{#AppName} 之外的任何东西；
; 状态目录 %APPDATA%\phone-remote 有意保留（那里面有设备记录和截图）。

[Code]
{ 装完提示一句状态保存在哪，免得用户以为卸载会丢设备记录。 }
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    { 预留：以后要迁移旧状态可以在这里做 }
  end;
end;
