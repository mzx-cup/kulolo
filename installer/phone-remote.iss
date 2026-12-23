; 手机遥控台 —— Inno Setup 6 安装脚本
;
; 不要直接双击编译。用 `python tools/build/release.py` 调它，release.py 会传进来：
;   /DAppVersion=1.7.2          版本号（唯一来源是 app/infra/app_version.py）
;   /DSourceDir=dist\手机遥控台  onedir 产物目录
;   /DOutputDir=dist\release    安装包输出目录
;   /DSetupBaseName=setup_v1.7.2
;
; 设计要点
; --------------------------------------------------
; * **装到用户目录**（%LOCALAPPDATA%\Programs\手机遥控台），不弹 UAC。
;   内部工具装在 Program Files 里，每次升级都要管理员，反而更麻烦。
; * **安装路径可改**：默认是用户目录，但向导里一定会出现「选择目标位置」页
;   （DisableDirPage=no）。注意 Inno 默认是 auto —— 检测到同 AppId 已装过
;   就自动跳过这一页，升级时用户想换目录就没机会了。
; * **选中的目录自动补一层程序名**：用户选 D:\APP，实际装到 D:\APP\手机遥控台。
;   原生文件夹选择框不会像 Inno 自带对话框那样自动追加 DefaultDirName 的最后一段
;   （那是 AppendDefaultDirName 对自带框的行为），所以这里自己补。路径已经是
;   ...\手机遥控台 时不重复追加；静默安装（/DIR=，程序内更新）一律不追加 ——
;   那是调用方给定的最终目录，改了会把老用户的升级装到一层新子目录里。
; * **目标目录必须可写**：程序里的「更新」是原地替换 exe/dll，装到需要管理员
;   权限的目录会让每次更新都失败（或弹 UAC）。向导下一页时现场测一次可写性。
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
; 一直显示「选择目标位置」页。默认值 auto 会在检测到已安装后隐藏它，
; 升级时就没法换目录了；用户想要的是每次都能选。
DisableDirPage=no
; 开始菜单组固定，不额外弹一页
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

; —— 外观 ——
; 左栏与右上角使用 Codi 角色；生成脚本是 installer/make_wizard_art.py，
; 素材来源与 CC BY 4.0 署名见 assets/README.md。
; 逗号分隔的多分辨率写法：125%/200% 缩放时 Inno 会挑 @2x 的那张，不会糊。
WizardStyle=modern light windows11 hidebevels
WizardImageFile=wizard-big.png,wizard-big@2x.png
WizardSmallImageFile=wizard-small.png,wizard-small@2x.png
WizardImageAlphaFormat=defined
WizardBackColor=#FFF8FC
WizardImageBackColor=#FFF8FB
WizardSmallImageBackColor=#FFF8FC
; Inno 默认把欢迎页关掉；关掉就没有左栏大图可看了
DisableWelcomePage=no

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

[Messages]
ButtonNext=继续(&N) >
ButtonInstall=开始安装(&I)
ButtonFinish=完成(&F)
WelcomeLabel1=你好，欢迎来到 [name]！
WelcomeLabel2=准备把手机场景带到电脑上啦。%n%n接下来只要选好安装位置，就可以开始使用 [name]。安装时如果检测到正在运行的旧版，向导会协助关闭并在完成后重新打开。
WizardSelectDir=选择安装位置
SelectDirDesc=给手机遥控台找一个合适的位置。
SelectDirLabel3=程序会安装到下面的文件夹：
; 默认文案只说了「点浏览」。这里把「新建文件夹」也讲清楚 —— 见下面 [Code] 里
; 把「浏览」换成了系统原生的文件夹选择框，它工具栏里带「新建文件夹」。
SelectDirBrowseLabel=想换位置或新建文件夹？点击右边的“浏览 / 新建...”。%n%n选好后会自动建一个“手机遥控台”子文件夹；例如选择 D:\APP，会安装到 D:\APP\手机遥控台。
WizardSelectTasks=再加一个快捷入口
SelectTasksDesc=选择是否把快捷方式放到桌面。
SelectTasksLabel2=勾选后，桌面上会多一个打开手机遥控台的图标。
WizardReady=准备就绪
ReadyLabel1=都准备好啦！确认下面的设置，然后开始安装。
ReadyLabel2a=想调整位置或快捷方式，可以返回上一步；确认无误就点击“开始安装”。
ReadyLabel2b=点击“开始安装”，很快就能见面。
WizardInstalling=正在安装
InstallingLabel=正在把手机遥控台放进电脑，请稍候…
FinishedHeadingLabel=安装好啦，欢迎使用！
FinishedLabel=手机遥控台已经准备好了。可以从开始菜单打开，或勾选下方选项立即启动。
FinishedLabelNoIcons=手机遥控台已经准备好了。勾选下方选项即可立即启动。

[Tasks]
Name: "desktopicon"; Description: "在桌面放一个快捷入口"; GroupDescription: "快捷入口："; Flags: unchecked

[InstallDelete]
; 1.7.3 及更早是纯 Python onedir：可执行文件和 _internal\ 平铺在 {app} 根目录。
; 1.7.4 改成 C# 宿主 + backend\ 子目录，整套布局都变了 —— 新版里没有 {app}\_internal，
; 靠 [Files] 覆盖根本碰不到旧的那一份，不在这里显式删掉，升级完会留下约 250 MB 死文件。
; 同理根上的 _manifest.json 也是旧布局的产物（新版在 backend\_manifest.json）。
; 目录不存在时 Inno 会静默跳过，所以这几行对全新安装没有任何影响。
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\_manifest.json"
Type: filesandordirs; Name: "{app}\.update-stage"
; 1.7.9 及更早的安装包自带 ffmpeg（backend\_internal\imageio_ffmpeg 约 105 MB）。
; 1.7.10 起改成首次使用时按需下载，装新包时把老的那份一起清掉。
Type: filesandordirs; Name: "{app}\backend\_internal\imageio_ffmpeg"

[Files]
; 整个 onedir 全量铺进去。安装包本身走本地共享盘/局域网，264 MB 几秒钟；
; 日常小版本更新**不用**跑它，走程序里「检查更新」只下变化的几 MB。
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 清单只在安装时有用，运行时不需要，但留着方便排查版本
Source: "{#SourceDir}\_manifest.json"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\assets\README.md"; DestDir: "{app}\licenses"; DestName: "ARTWORK.md"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "安装好后打开 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 升级过程留下的临时文件（Inno 只删它自己装进去的）
Type: filesandordirs; Name: "{app}\.update-stage"
; adb daemon 的兜底日志目录。路径跟着 PyInstaller 的 _MEIPASS 走：
; 1.7.4 起后端在 backend\ 子目录里，所以是 backend\_internal\_adb_tmp；
; 旧布局那份在根 _internal\_adb_tmp，两行都留着（不存在时静默跳过）。
Type: filesandordirs; Name: "{app}\backend\_internal\_adb_tmp"
Type: filesandordirs; Name: "{app}\_internal\_adb_tmp"
Type: files; Name: "{app}\.update-plan.json"
Type: files; Name: "{app}\.update.log"
Type: files; Name: "{app}\.update-done.json"
; 注意：不要删 {app} 之外的任何东西；
; 状态目录 %APPDATA%\phone-remote 有意保留（那里面有设备记录和截图）。

[Code]
{ ------------------------------------------------------------------
  安装路径相关
  ------------------------------------------------------------------ }

var
  PrevInstallDir: String;     { 上一版装在哪（读注册表，可能为空） }
  RemovePrevDir: Boolean;     { 用户同意装完删掉旧目录 }
  PrevDirAskedFor: String;    { 已经为哪个目录问过，避免来回翻页重复弹窗 }

function TrimQuotes(const S: String): String;
begin
  Result := Trim(S);
  if (Length(Result) >= 2) and (Result[1] = '"') and (Result[Length(Result)] = '"') then
    Result := Copy(Result, 2, Length(Result) - 2);
end;

{ 从 Inno 的卸载登记里取安装目录。先试 InstallLocation，
  没有再退到 UninstallString（"<目录>\unins000.exe"）里剥。 }
function ReadInstallLocation(const Root: Integer; const Key: String; var Dir: String): Boolean;
var
  Val: String;
begin
  Result := False;
  if RegQueryStringValue(Root, Key, 'InstallLocation', Val) then
  begin
    Dir := RemoveBackslashUnlessRoot(TrimQuotes(Val));
    Result := Dir <> '';
    Exit;
  end;
  if RegQueryStringValue(Root, Key, 'UninstallString', Val) then
  begin
    Dir := RemoveBackslashUnlessRoot(ExtractFileDir(TrimQuotes(Val)));
    Result := (Dir <> '') and DirExists(Dir);
  end;
end;

function GetPrevInstallDir(): String;
var
  Key: String;
  D: String;
begin
  Result := '';
  { 和 [Setup] 里的 AppId 是同一个 GUID；注册表里的花括号只写一层 }
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F2C9B4E-3D18-4C7A-9E51-2B7D8A4F0C63}_is1';
  { 本程序默认按用户装（HKCU），但也兼容管理员安装写到 HKLM 的情况 }
  if ReadInstallLocation(HKCU, Key, D) then
    Result := D
  else if ReadInstallLocation(HKLM, Key, D) then
    Result := D;
end;

{ Path 是否等于 Prefix 或位于其下（大小写不敏感，按路径分隔符对齐）。 }
function PathStartsWith(const Path, Prefix: String): Boolean;
var
  P, Q: String;
begin
  Result := False;
  if Trim(Prefix) = '' then Exit;
  P := Lowercase(RemoveBackslashUnlessRoot(Path));
  Q := Lowercase(RemoveBackslashUnlessRoot(Prefix));
  if Q = '' then Exit;
  if Copy(Q, Length(Q), 1) = '\' then
    Result := Copy(P, 1, Length(Q)) = Q
  else
    Result := (P = Q) or (Copy(P, 1, Length(Q) + 1) = Q + '\');
end;

{ 目录可写性：若目录还不存在，就测它最近的已存在祖先。
  程序里的「更新」是原地覆盖 exe/dll，装到不可写的位置等于把更新废了。 }
function DirIsWritable(const Dir: String): Boolean;
var
  TestDir, TestFile: String;
begin
  Result := False;
  TestDir := RemoveBackslashUnlessRoot(Dir);
  while (TestDir <> '') and (not DirExists(TestDir)) do
  begin
    if ExtractFileDir(TestDir) = TestDir then
      Break;
    TestDir := ExtractFileDir(TestDir);
  end;
  if TestDir = '' then Exit;
  TestFile := AddBackslash(TestDir) + '.pr-write-test.tmp';
  if FileExists(TestFile) then
    DeleteFile(TestFile);
  Result := SaveStringToFile(TestFile, 'ok', False);
  if Result then
    Result := DeleteFile(TestFile);
end;

{ Program Files / Windows 这类目录，普通权限写不进去。 }
function NeedsAdminToWrite(const Dir: String): Boolean;
begin
  Result := PathStartsWith(Dir, ExpandConstant('{pf}'))
         or PathStartsWith(Dir, ExpandConstant('{pf32}'))
         or PathStartsWith(Dir, ExpandConstant('{pf64}'))
         or PathStartsWith(Dir, ExpandConstant('{win}'));
end;

{ ------------------------------------------------------------------
  「选中的目录下自动补一层程序名」
  ------------------------------------------------------------------
  用户选 D:\APP，实际装到 D:\APP\手机遥控台。原因：Inno 自带的浏览框会按
  AppendDefaultDirName 自动追加 DefaultDirName 的最后一段，但下面换成原生
  文件夹选择框后这个行为就没了；用户手输路径时也没有任何补全。这里统一补。

  不追加的几种情况：
  * 静默安装 / 显式给了 /DIR= —— 那是调用方（程序内更新、部署脚本）指定的
    最终目录，追加会把老用户升级到一层新的子目录里。
  * 就是上次装的目录 —— 原地升级。
  * 路径最后一段已经叫「手机遥控台」—— 避免 D:\APP\手机遥控台\手机遥控台。
  * 目录里已经有一份安装（有 exe）—— 老版本可能直接装在 D:\APP。 }

function HasDirParam(): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(Copy(ParamStr(I), 1, 5), '/DIR=') = 0 then
    begin
      Result := True;
      Exit;
    end;
end;

function ShouldAppendAppName(const Dir: String): Boolean;
var
  D: String;
begin
  Result := False;
  D := RemoveBackslashUnlessRoot(Trim(Dir));
  if D = '' then Exit;
  if WizardSilent() or HasDirParam() then Exit;
  if CompareText(D, PrevInstallDir) = 0 then Exit;
  if CompareText(ExtractFileName(D), '{#AppName}') = 0 then Exit;
  if FileExists(AddBackslash(D) + '{#AppExe}') then Exit;
  Result := True;
end;

function AppendAppFolder(const Dir: String): String;
begin
  Result := AddBackslash(RemoveBackslashUnlessRoot(Trim(Dir))) + '{#AppName}';
end;

{ ------------------------------------------------------------------
  「选择目标位置」页的浏览按钮
  ------------------------------------------------------------------
  Inno 自带的浏览框（TSelectFolderForm）只有一棵目录树，**没有「新建文件夹」**，
  用户想装到 A\新目录 只能先去资源管理器里建好再回来选，很别扭。

  BrowseForFolder(..., True) 打开的是 Windows 原生的文件夹选择框：工具栏里
  自带「新建文件夹」，还能直接粘贴路径。代价是它的外观跟 Inno 向导不同，
  但换来的是用户真正需要的功能。

  注意：原生框不会像自带框那样自动追加 DefaultDirName 的最后一段，所以选完
  在这里手动补一层程序名（规则见上面 ShouldAppendAppName）。 }
procedure DirBrowseClick(Sender: TObject);
var
  D: String;
begin
  D := RemoveBackslashUnlessRoot(WizardDirValue);
  if D = '' then
    D := ExpandConstant('{localappdata}\Programs');

  if BrowseForFolder('选择安装位置（可以点「新建文件夹」现建一个）', D, True) then
  begin
    D := RemoveBackslashUnlessRoot(D);
    if D <> '' then
    begin
      { 选完当场补一层，用户在下页之前就能看见最终会装到哪。 }
      if ShouldAppendAppName(D) then
        D := AppendAppFolder(D);
      { 写回输入框；WizardDirValue 读的就是这个字段，下一页的校验
        （是不是文件、能不能写）都会按新路径走。 }
      WizardForm.DirEdit.Text := D;
      WizardForm.DirEdit.SelStart := Length(D);
    end;
  end;
end;

procedure InitializeWizard();
var
  BtnW: Integer;
begin
  { 原来的按钮只写了「浏览」，而且宽度是固定的 75；换成系统对话框后文案要
    说清楚它能建目录。按钮加宽后把输入框相应收窄，免得两者重叠。 }
  BtnW := ScaleX(104);
  WizardForm.DirBrowseButton.Caption := '浏览 / 新建...';
  WizardForm.DirEdit.Width := WizardForm.DirEdit.Width - (BtnW - WizardForm.DirBrowseButton.Width);
  WizardForm.DirBrowseButton.Width := BtnW;
  WizardForm.DirBrowseButton.Left := WizardForm.DirEdit.Left + WizardForm.DirEdit.Width + ScaleX(8);
  WizardForm.DirBrowseButton.OnClick := @DirBrowseClick;
end;

function InitializeSetup(): Boolean;
begin
  PrevInstallDir := GetPrevInstallDir();
  RemovePrevDir := False;
  PrevDirAskedFor := '';
  Result := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  NewDir: String;
  OldDir: String;
  Msg: String;
  Writable: Boolean;
begin
  Result := True;
  if CurPageID <> wpSelectDir then Exit;

  NewDir := RemoveBackslashUnlessRoot(WizardDirValue);
  if NewDir = '' then Exit;

  { 手输路径也要补一层程序名（浏览按钮那里已经补过，不会重复补）。
    先改输入框再往下校验，用户返回上一页时看到的就是最终目录。 }
  if ShouldAppendAppName(NewDir) then
  begin
    NewDir := AppendAppFolder(NewDir);
    WizardForm.DirEdit.Text := NewDir;
    WizardForm.DirEdit.SelStart := Length(NewDir);
    WizardForm.DirEdit.SelLength := 0;
  end;

  if FileExists(NewDir) then
  begin
    MsgBox('「' + NewDir + '」是一个文件，不是目录。请换一个安装路径。',
      mbError, MB_OK);
    Result := False;
    Exit;
  end;

  { 装到写不进去的位置，程序里的「更新」就废了（exe/dll 要原地覆盖）。
    系统目录即使当前是管理员能写，也提醒一句：以后以普通权限运行时就更新不了。 }
  Writable := DirIsWritable(NewDir);
  if (not Writable) or NeedsAdminToWrite(NewDir) then
  begin
    if Writable then
      Msg := NewDir + ' 属于受保护的系统目录。现在能写是因为你在用管理员权限安装，' + #13#10 +
        '但程序平时是普通权限运行的，那时候「更新」写不进去，只能每次重下安装包。'
    else
      Msg := '这个目录写不进去：' + NewDir;
    Msg := Msg + #13#10#13#10 +
      '程序里的「更新」是原地覆盖安装目录里的文件，需要一个当前用户能写的目录。' + #13#10 +
      '默认的用户目录不需要管理员权限。' + #13#10#13#10 +
      '仍要装到这里吗？';
    if MsgBox(Msg, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDNO then
    begin
      Result := False;
      Exit;
    end;
  end;

  { 旧版本还在别的目录：问一次要不要顺手清掉，避免装出两份。
    静默安装没人能回答这个问题，一律不删 —— 删掉别的安装目录不可逆，
    交给部署的人自己决定（/DIR 指到旧目录就是原地升级，本来也不会走到这里）。 }
  OldDir := PrevInstallDir;
  if WizardSilent() then
  begin
    RemovePrevDir := False;
    if (OldDir <> '') and (CompareText(NewDir, OldDir) <> 0) then
      Log('检测到旧版本目录 ' + OldDir + '，静默安装不自动删除，需手动清理');
  end
  else if (OldDir <> '') and (CompareText(NewDir, OldDir) <> 0)
     and DirExists(OldDir)
     and FileExists(AddBackslash(OldDir) + '{#AppExe}')
     and (not PathStartsWith(NewDir, OldDir))
     and (not PathStartsWith(OldDir, NewDir))
     and (CompareText(PrevDirAskedFor, NewDir) <> 0) then
  begin
    PrevDirAskedFor := NewDir;
    Msg := '检测到旧版本装在：' + OldDir + #13#10 +
      '这次安装到：' + NewDir + #13#10#13#10 +
      '装完之后要把旧目录删掉吗？不删的话那些文件会一直留在原处（不影响新版本）。' + #13#10 +
      '设备记录、截图和卡片库都在 AppData 里，删不删都不受影响。';
    if MsgBox(Msg, mbConfirmation, MB_YESNO or MB_DEFBUTTON1) = IDYES then
      RemovePrevDir := True
    else
      RemovePrevDir := False;
  end
  else if CompareText(NewDir, OldDir) = 0 then
    RemovePrevDir := False;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OldDir: String;
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    OldDir := PrevInstallDir;
    if RemovePrevDir and (OldDir <> '') and DirExists(OldDir) then
    begin
      { 换了安装目录时，CloseApplications 管不到旧目录里正在跑的那份
        （它只看这次要装的文件），旧 exe 会锁住目录让删除失败。
        这里主动关掉它；[Run] 里「立即运行」是在本步骤之后才执行，
        所以不会误杀掉刚装好的新版。 }
      Exec('taskkill.exe', '/F /IM "{#AppExe}"', '', SW_HIDE,
        ewWaitUntilTerminated, Code);
      Sleep(800);

      if not DelTree(OldDir, True, True, True) then
      begin
        MsgBox('旧版本目录没能完全删掉：' + OldDir + #13#10#13#10 +
          '多半是有文件被占用（看进程列表里还有没有旧版在跑）。' + #13#10 +
          '可以手动删掉这个目录，不影响新版本使用；' + #13#10 +
          '设备记录、截图和卡片库都在 AppData 里，不会丢。',
          mbInformation, MB_OK);
      end;
    end;
  end;
end;
