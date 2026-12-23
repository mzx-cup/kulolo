# Windows 桌面宿主、打包与发版

## Windows 桌面宿主（C# / .NET + WebView2）

从 v1.7.4 起，装好的程序不再拉浏览器，而是开一个自己的窗口。分成了三层：

```
desktop/（C# 宿主，管窗口和进程）  →  Python 后端（管手机）  →  Vue 前端（管界面）
```

**C# 宿主只做三件事**，一行手机逻辑都不碰：

1. 双击开窗 → 拉起 Python 后端 → 轮询 `/api/health` 等它就绪 → 加载页面；
2. 重复双击不再弹「已打开」，而是靠命名互斥量 `Local\PhoneRemoteDesktop`
   认出已开着的进程（开发预览用 `…Preview` 后缀，两者可同时开），
   再 Set 命名事件 `<同一个名字>Activate`，把窗口抬到最前；
3. 关窗时收尾自己拉起来的 Python 和 adb 子进程（只杀自己启动的，不动用户另开的）。

后端除了 index 页面之外还有 `/api/health` 和 `/api/update/*` 两组宿主专用路由。
安装版和源码版走同一套本地 API，区别只有两处：安装版在窗口内打开、源码版可选浏览器；
安装版的更新走 GitHub。

### 源码版：一键开发预览

改前端时不用手敲命令，直接双击仓库根目录的 `dev-preview.cmd`：

```
dev-preview.cmd          # 优先用 pwsh，没有就回退 powershell
```

它等价于 `powershell -NoProfile -File desktop\run.ps1 -Dev`，会做三件可重复执行的事：
`npm ci`（首次）、`npx vite --host 127.0.0.1 --strictPort`（起热更新）、`dotnet run`（开窗口）。
窗口里的页面指向 Vite 的 5273，`/api` 由 Vite 代理到 8765，改前端存盘即刷新。

只想要原生后端 + 不用 Vue 热更新时：

```
desktop\run.ps1                      # 生产路径：起后端，窗口指 http://127.0.0.1:8765
desktop\run.ps1 -Dev                 # 开发路径：先起 Vite，窗口指 5273
```

### 打独立 exe 的分工

| 命令 | 产物 | 说明 |
|---|---|---|
| `desktop\build.ps1` | `desktop\bin\Release\net10.0-windows\手机遥控台.exe` | 只编译 C# 宿主，约 330 KB |
| `python tools/build/build_exe.py` | `dist\手机遥控台\`（目录式，~264 MB） | 含 Python 后端与 ffmpeg/adb/scrcpy |
| `python tools/build/release.py` | `dist\release\phone-remote-setup-v<版本>.exe` | 把上面两者拼成安装包 |

`tools/build/build_exe.py` 会把 C# 宿主连同 `app.ico` 复制到 onedir 根目录，Python 后端进
`_internal/`，装完双击根目录那个 333 KB 的 exe 就是桌面窗口。

宿主读图标按「exe 同目录 `app.ico` → 内嵌资源 → 系统默认」三级回退，
所以任务栏、窗口标题和快捷方式用的都是同一张库洛米图。

### 启动失败怎么查

宿主在启动链路上任何一步失败，都会把原因写进 exe 同目录的
`last-startup-error.log`，同时窗口里显示可读的中文说明而不是只给一个 HRESULT：

- `0x8000FFFF (E_UNEXPECTED)` 是 WebView2 的兜底错误码，真正原因常常是
  **用户数据目录不可写**。宿主按四级候选逐个试——
  `%LOCALAPPDATA%\PhoneRemoteDesktop\WebView2` →
  同上 `-fallback` 后缀 → `%TEMP%\PhoneRemoteDesktop\WebView2` →
  程序目录 `.webview2\`——每级都先自己写一个探针文件确认可写，全失败时
  把**每个候选的异常类型和消息**一起报出来，不再只剩一个 HRESULT；
- `.webview2/` 是第四个候选的落点（已被 `.gitignore` 排除）。它一出现，
  说明前三级全不可用，本身就是一条诊断信息——正常用户机器上不该生成。

### 只改 C# 宿主时的验证闭环

```
dotnet build desktop\PhoneRemote.Desktop.csproj -c Release
powershell -NoProfile -ExecutionPolicy Bypass -File desktop\build.ps1   # 会顺带拷 app.ico
```

改完用 `dev-preview.cmd` 开一次窗口确认能加载页面，再跑 `python tools/build/release.py --skip-build`
只重打安装包。**不要手改 `dist/` 里的产物**，它们下次构建就被覆盖了。

## 打包 / 发版 / 升级

### 构建产物

```
python tools/build/build_exe.py            # 目录式：dist/手机遥控台/（推荐）
python tools/build/build_exe.py --onefile  # 单文件：dist/手机遥控台.exe（旧方式，~200 MB）
```

目录式的 `手机遥控台.exe` 只有 ~8 MB，其余都在 `_internal/`。**这是增量升级的前提**：
改代码时只有 exe（和 `_internal/web`）变字节，ffmpeg / adb / scrcpy 那些大文件
一个字节都不动，升级时不用重下。

### 打包产物的最小冒烟

构建后先对**打包产物本身**验收，不能只看源码测试：

1. `dist\手机遥控台\手机遥控台.exe --version` 应输出当前版本且退出码为 0；
2. 把 `PHONE_REMOTE_STATE` 指到一个空的临时目录，以 `--no-open --port <不冲突端口>` 启动，不要使用或重启 8765 的在用实例；
3. 请求 `/api/health`、`/api/version`、`/api/scenarios`、`/api/status` 均返回 200，`/api/version` 的 `frozen` 为 `true`、版本号一致；首页引用新 bundle，静态 `/cards/*.png` 与 `?w=96` 的 WebP 缩略图都能从 frozen 资源返回；
4. 对比 `_internal/web` 与源 `web/`：文件数一致且逐文件 SHA-256 相同（UI 素材不能缺）；`_manifest.json` 的版本、文件数、大小和根 exe 的 SHA-256 应对得上；
5. 结束时只终止本次启动的进程并清掉隔离状态目录，保留 8765、桌面宿主和 Vite 等在用进程。

图标取自 `assets/app.ico`（库洛米，9 个尺寸 16~256）；想换图标就把新图存成
`assets/icon-source.jpg` 后跑 `python tools/make_icon.py` 重新生成。

### 本地发版（共享盘渠道，默认不签名）

```
python tools/build/release.py
```

> 这条命令默认只构建 unsigned 产物并推共享盘渠道，适合内部测试；正式对外发布请用下文的 `--sign` 或 GitHub Release 工作流。

按顺序做这些事：

1. 校验 `app_version.VERSION` 在 `CHANGELOG.md` 里有对应的 `### v<版本>` 小节
   （没有就拒绝发版，防止忘了写更新日志）；
2. 如果 `web-src/` 的源码比 `web/` 的产物新，自动跑一次 `npm run build`
   （改完前端忘了构建，否则会带着旧界面发出去）；
3. `python tools/build/build_exe.py` 重新构建 onedir，并写出 `_manifest.json`（每个文件的 sha256）；
4. 用 Inno Setup 编译 `installer/phone-remote.iss` → `dist/release/setup_v<版本>.exe`；
5. 推到共享盘渠道 `phone-remote-release/`：
   ```
   update.json            最新清单（版本 / 更新日志 / 相对路径 → sha256）
   blobs/<sha256>         按内容寻址的文件块，只上传本地还没有的
   setup_v<版本>.exe      这一版的完整安装包
   setup.exe              最新安装包的稳定链接（首次安装用）
   history/update-<版本>.json
   ```

因为 blobs 按 sha256 存，**相邻版本里没变的文件一个字节都不上传**：第一次推
265 MB，之后每次通常只有 7~10 MB（exe + 前端产物）。

常用开关：

```
python tools/build/release.py --skip-build        # 已构建过，只重打安装包/重推清单（也不检查前端）
python tools/build/release.py --no-setup          # 只更新增量渠道，不重打安装包
python tools/build/release.py --dry-run           # 只打印这次会上传哪些 blob，不写文件
python tools/build/release.py --prune             # 清掉没有清单引用的旧 blob（保留最近 5 版）
python tools/build/release.py --to D:\tmp\rel     # 推到别的目录（本地测更新用）
```

渠道默认是共享盘，可用环境变量 `PHONE_REMOTE_UPDATE_URL` 覆盖（http/https
开头按 HTTP 渠道读，否则当本地/UNC 目录）。

### Windows Authenticode 签名与 GitHub Release（P2）

正式对外发布走这一节。签名由 `tools/build/signing.py` 调 Windows 自带的 PowerShell `Set-AuthenticodeSignature` / `Get-AuthenticodeSignature` 完成，不依赖 Windows SDK 或 signtool；PyInstaller、Inno Setup 与签名编排不需要人工在构建目录间搬文件。

#### 凭据与本地签名构建

签名材料只通过环境变量传入，不写进仓库、命令行参数或日志：

| 环境变量 | 作用 |
|---|---|
| `PHONE_REMOTE_SIGN_PFX_BASE64` | 首选（CI）：代码签名 PFX/P12（含私钥）的 base64 文本 |
| `PHONE_REMOTE_SIGN_PFX` | 本地替代：PFX/P12 文件路径；两项同时设置时优先用 base64 |
| `PHONE_REMOTE_SIGN_PASSWORD` | PFX 密码 |
| `PHONE_REMOTE_SIGN_TIMESTAMP_URL` | 可选：RFC 3161 时间戳地址；不设默认 `http://timestamp.digicert.com`，只有本地一次性自签测试才显式设为空 |

正式签名需要受信任的代码签名证书（Code Signing EKU + 私钥；客户端信任链、未过期、可访问时间戳服务）。装好构建依赖 `python -m pip install -r requirements-build.txt` 后：

```powershell
python tools/build/release.py --no-publish --sign
```

`--sign` 是显式开关：缺凭据、证书链不受信任、证书过期、时间戳失败或签名回读不是 `Valid` 都会让构建失败，不会悄悄发出未签名产物。流程与顺序：

1. `tools/build/build_exe.py --sign` 先构建 Python onedir，在写 `dist/手机遥控台/_manifest.json` **之前**签根程序 `手机遥控台.exe`；因此清单与后续增量哈希都对应已签名字节。
2. `desktop/build.ps1 -StageOnly` 复用这个后端组装 C# 宿主，签 `stage/app/手机遥控台.exe`，再用 Inno Setup 编译安装包。
3. 签最终的 `dist/release/setup_v<版本>.exe`，并在写 GitHub 更新清单前严格回读校验全部发布文件（dist 后端、stage 宿主、stage 内复制的后端、安装包；共四个文件）。
4. `prepare_github_asset` 产出 `dist/release/phone-remote-setup-v<版本>.exe`、`phone-remote-update.json`（`version` / `sha256` / `size` / `notes`）、`release-notes-v<版本>.md` 与 `SHA256SUMS.txt`；更新清单的哈希、大小对应**最终签名字节**。

签名实现特别检查落盘后的实际签名者指纹必须等于本次所用证书，防止 PE 里旧签名继续生效而误报成功。`--skip-build --sign` 不重签旧 dist：它只允许复用 `build_exe.py --sign` 已构建且能严格验证的产物，否则失败。离线测试可用 `tools/build/signing.py --allow-self-signed` 对自签、不受信任的临时测试文件做冒烟，但官方工作流从不使用该测试开关。

#### 推送版本标签自动发布

`.github/workflows/release.yml` 在 Windows Runner 上由 `v*.*.*` 标签触发：

1. 校验标签必须等于 `v` + `app_version.VERSION`；版本日志必须已写入 `CHANGELOG.md`，标签由维护者在版本提交就绪后手动推送。
2. 检查两个 Actions secrets 非空：`PHONE_REMOTE_SIGN_PFX_BASE64` 与 `PHONE_REMOTE_SIGN_PASSWORD`；缺任何一个、证书不受信任或签名失败都直接失败。绝对不要把 PFX、密码或 base64 文本提交到仓库、issue 或日志。
3. 安装 `requirements-build.txt`（运行时依赖 + 固定版本的 PyInstaller）、前端依赖与 Inno Setup 6；构建生产前端并跑完整 `tools/check.py` 和浏览器 E2E。
4. 执行 `python tools/build/release.py --no-publish --sign`；默认时间戳使用 DigiCert，如需更换可在仓库 Actions variables 配置 `PHONE_REMOTE_SIGN_TIMESTAMP_URL`。
5. 独立再跑 `tools/build/signing.py verify` 核对安装包、后端主程序、桌面宿主签名，并用 PowerShell 核对更新 JSON 的 `version`、`size`、`sha256` 与签名后安装包及 `SHA256SUMS.txt` 一致。
6. 用 `gh release create` 先建草稿并上传签名安装包、`phone-remote-update.json`、`SHA256SUMS.txt`、发布说明；附件齐全后才把草稿公开。任何前置步骤失败都不会产生半成品公开版本。

> 验证状态边界：无私有证书与仓库发布权限时只能做本地离线测试（见 `tests/test_release_signing.py`：严格/自签状态判定、真实签名回读与篡改拒绝、流程顺序、元数据校验和与工作流关键命令）；GitHub 托管 Runner 上首次真实签名的完整发布仍需维护者配置 secrets 后推送版本标签确认。

### 首次安装 vs 日常更新

- **第一次装**：双击渠道目录里的 `setup.exe`，按用户目录装到
  `%LOCALAPPDATA%\Programs\手机遥控台`，不弹 UAC。也可以直接用
  `setup_v<版本>.exe`（某一版的固定安装包）。
- **安装路径可选**：向导第一页就是「选择目标位置」，可直接编辑路径或点「浏览」。
  - 装到和旧版不同的目录时，会问一次**要不要把旧目录删掉**（默认不删）；
    静默安装不会弹出这个问询，也**不会**自动删旧目录（要删得自己清）。
  - 命令行可以用 `/DIR="D:\xxx"` 指定，`/VERYSILENT` 下同样生效。
  - 目录不可写（比如 `C:\Program Files`）会先弹确认框拦一下：
    程序内更新是原地覆盖 exe/dll，装到没写权限的位置以后每次升级只能重下安装包。
- **自动检查**：安装版启动时检查一次，常驻期间每小时自动检查一次；手动检查成功或失败也计入这一小时节拍（避免刚查过又重复请求）。设置里的「自动检测更新」关闭后停止后续自动检查和计时，重新打开会重新按上次尝试时间排期。自动检查只在后台发轻量版本请求；是否自动下载仍由「自动获取并下载」单独控制。
- **以后升级**：打开程序 → 右上角「更新」→「检查更新」。发现 GitHub 正式新版后下载整包安装器（约 120 MB，共享盘来源则读局域网安装包），按 Release 声明的大小与 SHA-256 校验；点「安装」再次校验并准备，点「重启并完成更新」后由独立 PowerShell 脚本等待旧窗口/后端退出，核对安装包哈希，静默覆盖安装并重新打开主程序；安装失败也会重新拉起旧版本。状态与脚本日志保存在状态目录的 `github-update/`。
  - 下载中断会自动重试（最多3次），校验失败或安装结果异常停在错误状态，不把旧版误报为更新成功；
  - 卡片、截图、运行历史与状态目录不被安装器覆盖。

设备记录、截图、卡片库都在 `%APPDATA%\phone-remote`，升级和卸载都不动它们。

### 已知坑：从 `D:\代码\...` 里直接跑安装包会失败

这台机器上 `D:\代码` 有一条企业安全策略写的显式 ACL
（`Everyone:(CI)(DENY)(DC)` + 一个未映射 SID 的写权限），安装包从该目录启动时，
Inno 的 setup loader 自解压阶段报
`Setup was unable to create the directory "...\Temp\is-XXXX.tmp" / Error 5: 拒绝访问`。
**安装包本身没问题** —— 从共享盘（UNC）或普通目录（`D:\xxx`）启动都正常。
要测安装就先把 setup.exe 拷到共享盘或 `D:\` 下的随便一个目录再双击。
