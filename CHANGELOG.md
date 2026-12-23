# 更新日志

## 2026-12-23

### v1.8.0：每小时自动检查更新与工程质量升级

- 自动检测更新调整为：启动时检查一次，应用常驻期间每小时自动检查一次；手动检查同样计入一小时节拍，关闭开关后立即停止自动检查。检查与下载继续在后台运行，不弹窗、不打断正在进行的卡片任务。
- 更新与安装链路完善：GitHub 正式版整包下载支持断点重试、按声明大小与 SHA-256 校验，安装前再次校验；重启时由独立脚本结束旧宿主与后端、静默覆盖安装并自动打开新版本，失败则重新拉起旧版本，并通过结果文件回读更新状态。
- 改进界面细节与可读性：优化控制台、任务中心和更新界面，补充设备状态账本、诊断包下载入口与今日概览图表；修复舞台滚轮带动整页、底部 Dock 拖动漂移、鼠标光标不一致及弹出锚点偏移等问题，卡片素材实拍只追加不覆盖。
- 提升可维护性与可测性：后端按职责拆分并保留兼容入口，场景目录按分组维护且用快照锁定；新增离线单测、真实 HTTP 契约、前端单测与浏览器 E2E、统一质量门禁，以及设备录制回放、能力矩阵、显式状态账本和单次运行脱敏诊断包。
- 完善发布流程：补充 Windows 代码签名编排与 GitHub Release 草稿发布工作流，发布前自动构建、回归和校验产物；本地开发继续保留独立端口与状态目录的隔离验证方式。

## 2026-12-22

### v1.7.12：独立版运行中退出与场景停止修复

- 独立版可在执行任务时直接关闭，退出时终止本窗口启动的后端及子进程。
- 修复刚开始运行时结束请求可能丢失、暂停后结束及识别重试吞掉取消信号的问题。锁屏渲染等待可中断，ADB 命令增加超时保护。
- 合入本轮重要日配置、跨日处理、出行与音乐卡片更新，以及传神工作卡片和卡面处理改进。

## 2026-12-18

### v1.7.11：出行卡统一正式环境、火车卡离线兜底与低存储稳定性

- 出行类卡片（航班、火车、机场、行李转盘、接机等）统一改为自动切到并确认正式云环境运行，运行结束不再切回设备原来的环境；前端目录、筛选栏、最近使用和运行舞台在卡片标题旁用小字标注「正式环境 / 测试环境」，出行场景不再显示「跟随设备环境」。
- 删除已下线的「航班延误提醒」卡片及其前端参数、卡图、最近记录和频控配置。
- 火车检票口变更卡改为正式环境真实链路：一键运行自动切到正式环境，写入 12306 短信建立常态卡，然后等待正式环境公布新检票口并识别变更卡；不再用测试接口覆盖检票口、不做 mock 直投，并移除「新检票口」参数。
- 火车出行首张卡与换乘卡新增「云端不可用时」选项：云端车次接口不可用时默认离线兜底（按手机当前时间 +4 小时生成当日车次，仅凭 12306 短信出卡，卡面不含检票口/晚点信息），也可选「严格：直接报错」；云端返回的真实失败原因会直接提示，不再误报成「暂未找到车次」。
- 智能路况只保留真实链路并加强稳定性：运行前先校验设备是否支持天气注入并同步天气名称，移除 mock 直投和未出卡清当日计数；规则 10058 当天额度已满时自动顺延到可用日，不再把旧轮播卡当成本轮出卡。
- 低存储建议卡（图片压缩 / 视频压缩）完善分档与会话状态：按可用空间选择图片或视频素材并核对可压缩量，A 档按素材总量达到标称容量 10% 判定；必须匹配本轮 sendAtomicCoreData 派发日志才算成功，避免误认旧轮播卡；命中频控时保留 PhoneMaster 状态并自动顺延 7 天重试，不再通过 pm clear 清掉频控状态。
- 视频类智慧建议卡默认不再替用户暂停正在播放的视频：能力 57 拦截时只报告原因并结束本轮；需要播放中出卡时可在参数「播放中怎么办」选择「自动暂停播放后出卡」。
- 应用建议卡（一键打车、一键点餐、Visha 音乐等）补齐自愈：自动打开被关闭的规则总开关、按需 mock 国家码、在 DemoHost 被冻结时重新预热并重发；Visha 云端配置拉取失败时自动到云配置页刷新数据。
- 跨境外流量与 AtomicBrain 多版本：root 机缺少 TACS 意图定义时快速失败并提示原因（非 root 机已有定义时正常出卡）；原子化模拟、省电、充电恢复、智能路况等场景会按所需的调试能力挑选并复用匹配的 AtomicBrain 安装包。
- 修复未出卡重试会清空桌面小部件布局的问题：默认只重启 launcher 进程（保留智慧建议小部件布局），不再 pm clear launcher 数据；总结类、节日类卡片失败时也不再清缓存。
- 发版与桌面链路：更新安装脚本改为等待数秒后强制结束残留的旧宿主/后端及同目录进程，再校验 SHA-256、静默安装并重新拉起主程序，失败时回到旧版本而不是窗口消失，全程单独写 install-script.log；安装器升级清理旧版残留文件；开发模式支持前端 dev server 自动代理到隔离后端，无需手动重启后端。
- 界面细节：简化节日卡片标题、优化目录与筛选栏的环境标签布局、统一异常重试与卡片状态展示；补充并更新离线单测（含离线火车兜底、多版本 AtomicBrain 选择、跨境外流与更新链路）。

## 2026-12-15

### v1.7.10：修好「更新后不自动重启」，组合任务与小窗联动

- **修复程序内更新点「重启并完成更新」后没自动重启**：旧安装脚本等待旧进程退出最多 30 秒，超时就抛错跳过安装，也不重新打开程序；现在给旧进程短暂退出宽限，超时直接结束旧进程，再静默安装并始终重新启动主程序，失败时会回到旧版本而不是窗口消失。安装脚本单独写日志（`github-update\install-script.log`），排障时能看到每一步。
- 此前 1.7.8 及更早版本的自动更新脚本会被系统 PowerShell 执行策略拦截（1.7.9 起已改）；装过 1.7.6~1.7.8 的机器请手动安装一次 v1.7.10 安装包，之后即可正常使用程序内更新。
- 桌面宿主增加后端看门狗：后端进程意外退出时自动重新拉起并刷新页面，1 分钟内最多重启 3 次，写入 `%LOCALAPPDATA%\PhoneRemoteDesktop\backend-watchdog.log`。
- 遥控小窗改版：透明合成画布配合页面圆角，折叠/展开改为右下角锚定的连续动画；折叠球与标题栏都能拖动并记住位置；启用小窗时主窗口自动最小化；小窗里补上卡图缩略图、SVG 图标和更顺手的按钮反馈。
- 执行控制台改为可拖拽高度的底部抽屉（折叠 / 半开 / 全开 / 停靠页面），折起时收进底部 Dock；打开抽屉时自动让出「最近使用」，卡片超出宽度时两端渐隐。
- 新增组合任务面板（我的收藏 / 组合任务）：多张卡片按顺序加入，支持多台设备一起执行、调整顺序、取消后续，参数可随步骤保存。
- 控制台折叠与多机：普通触发只跟顶栏设备，多机运行浮层只保留进度、结果和单机控制，离线设备保留在组合名单里不自动改派。
- 航班值机在候选班次都没查到时会补充查询 Trip.com 公开时刻表；数据源暂时不可用时继续尝试下一班，并把关闭过的抵达行程直接拦下、不再反复写短信。
- 卡片识别成功后先结算再后台截图入库，截图链路全部加上超时，后端日志补回 `evt:log` 记录；多设备掉线会实时标记「已断开」，切换设备会跳到该设备正在运行的卡片或上次停留的卡片。

## 2026-12-14

### v1.7.9：修好「重启后没更新成功」，小人改为每次随机一个动作

- **修复程序内更新「点重启并完成更新」后版本没变**：安装脚本被系统 PowerShell 执行策略拦下（事件 4100「禁止运行脚本」），窗口关了但什么都没装。现在拉起安装脚本时带 `-ExecutionPolicy Bypass`，实测能装到新版本并自动重启。
- 更新窗口、后台下载悬浮条、桌面开屏三处小人不再按状态来回切换动作：每次出现（弹窗打开、悬浮条出现、程序启动）只随机挑一个动作播到底。抽签会避开上一次的动作，帧率一并放慢（弹窗与悬浮条 1.4~1.6 秒一轮，开屏 4.5~6 帧/秒），按精灵图每行真实帧数（6 / 4 / 5）取值。
- 五张 17.1 公告卡（交通管制预警、交通恢复、停电恢复、停水预警、停水恢复）卡面重新抠图：不再把轮播里相邻那张卡露出的橙色边角和桌面背景烤进素材。
- 公告卡场景稳定性：等待公告拉取时按系统实际调度延迟顺延超时，不再早退；写 mock 字段改为整段清空后输入（原先只删到行末，残留换行会写入失败）；打开调试页时自动打开公告相关日志开关。
- 源码版与已装版区分更可靠：`/api/version` 增加 `runtime_version`，避免把另一个版本的旧进程误认成自己的服务；更新窗口与自动检查不再因「不是安装版」而跳过。
- 17.1 公告场景跑完不再强制切回正式云环境（原先会额外打开一次调试页，偶发卡住）。

## 2026-12-12

### v1.7.8：17.1 公告卡 UI 图、航班 24 小时窗口与更新小人修复

- 交通管制预警、交通恢复、停电恢复、停水预警、停水恢复五张 17.1 公告卡片补上卡面 UI 图（LK7K 真机实拍抠图），不再退回 SVG 图标。
- 航班值机提醒「起飞前 24 小时」原先必须手填次日起飞日期，留空必然报错；现在留空自动取次日，在 X6765 上实测 24 小时与 6 小时两个选项都能一键运行出卡。
- 更新窗口与后台下载悬浮条里的小人换成 Codi（原 Miyu 画风偏旧）：按精灵图每行真实帧数（6/4/5 帧）重排动画，改为只动 transform，状态抖动加了 0.7 秒稳定期，不再闪烁；安装向导插画同步换人。
- 运行历史写入加了跨进程文件锁与带 PID 的临时文件名，避免多开后台时互相抢 run_history.tmp。

## 2026-12-11

### v1.7.7：停水卡重试与后台下载

- 停水预警、停水恢复在公告源暂时返回空数据时自动改用其他探测日期重新拉取；公告展示时间以真实返回的窗口为准。
- 在 LK7K 上实际验证两张停水卡可触发并识别桌面实卡。
- 更新安装包可在后台下载；关闭更新窗口后显示 Miyu 悬浮进度条，下载期间仍可正常运行卡片场景。

## 2026-12-11

### v1.7.6：双更新来源

- 更新界面可在 GitHub Release 与局域网共享盘之间切换下载来源，并记住选择；自动检测、自动下载都使用所选来源。
- 共享盘使用 `apk` 同级的 `phone-remote-release` 专用目录，安装包在下载后仍校验大小和 SHA-256。
- 包含 v1.7.5 的五张 17.1 公告卡片、可爱开屏与安装向导界面。

## 2026-12-11

### v1.7.5：17.1 公告卡片

- 新增交通管制预警、交通恢复、停电恢复、停水预警、停水恢复五张 17.1 卡片；自动切换测试环境、设置对应国家与城市、拉取公告，并在展示时间窗内确认智慧建议实卡。
- 停电恢复同时识别 `power_outage_restore` 与 `power_outage_restoration` 两种公告类型；跨天展示窗口按完整日期处理。
- 这五张卡只在 17.1 设备上开放，一键运行时会给出版本限制提示。此前桌面启动、安装向导和更新界面的改版也包含在此安装包中。

## 2026-12-10

### v1.7.4：Windows 桌面版

这一版把「双击 exe 开窗」这件事补完了：C# / .NET 10 + WebView2 的桌面宿主管窗口和进程生命周期，
Python 只管手机，前端 Vue 产物不变。装完双击就是独立窗口，不再拉起浏览器。

- **独立桌面窗口**：双击「手机遥控台」开窗，宿主启动 Python 后端、等健康检查通过再加载页面；
  关窗时收尾后台进程，不留孤儿。窗口、任务栏、快捷方式和安装包统一用**库洛米图标**。
- **重复双击唤起已有窗口**：第二次双击不再弹「已打开」对话框，而是把已经开着的窗口抬到最前。
- **一键开发预览**：源码目录双击 `dev-preview.cmd` 就开一个带 Vite 热更新的桌面窗口，
  不用手敲命令、不用记端口。
- **改从 GitHub 更新**：顶栏「更新」改为只读 GitHub Releases 的正式版（预发布和 draft 一律跳过），
  下载整包 → 校验大小与 SHA-256 → 退出并原地覆盖安装 → 自动重启。GitHub API 限流时
  退到网页跳转 + 同一 Release 里的 `phone-remote-update.json` 清单，照样能拿到版本和校验值。
- **更新与场景互斥**：有场景在跑时拒绝更新，更新进行中也拒绝派发新场景，避免替换 exe 打断正在出的卡。
- **启动失败不再只有一行 0x8000FFFF**：WebView2 用户数据目录按「AppData → 临时目录 → 程序目录」
  逐个试，全不可用时把每个候选的真实失败原因一起报出来；诊断日志也按同样顺序找可写位置。

已知限制：程序内更新只覆盖安装包这条路径，共享盘的增量更新仍保留给旧渠道使用。

## 2026-12-09

### v1.7.3beta：安装包 + 增量升级

这是给「安装包 + 程序内增量升级」这套分发方式做的验证版，功能与 v1.7.2 一致。

- **目录式打包**：`build_exe.py` 默认产出 `dist/手机遥控台/`，主程序只有 ~8 MB，
  其余依赖在 `_internal/`。这样日常改代码只会变 exe 和前端产物，升级不用重下整包。
- **程序内更新**：顶栏新增「更新」按钮，检查 → 下载 → 校验 sha256 → 原地替换 →
  自动重启。被占用的 dll 交给后台 PowerShell 等进程退出后替换。
  实测相邻版本通常只需下 7~10 MB。
- **重启后立刻知道结果**：写入 `.update-done.json` 标记，新进程启动时读取并上报
  `done`，浮层不会空转等 5 分钟。
- **预发布版本号**：`1.7.3beta` 与正式版 `1.7.3` 数字段相同但排序更低，
  装了 beta 的机器在正式版发布后仍能收到更新。
- **发版一条命令**：`python release.py`（校验版本 → 自动构建前端 → 构建 onedir →
  打安装包 → 只推变化的 blob）。
- **安装路径可选**：安装向导第一页就是「选择目标位置」，可以点「浏览」换目录；
  改到新目录时会问一句要不要删掉旧目录，静默安装不自动删（`/DIR=` 指定即可）。
  目录写不进去（如 `Program Files`）会先拦一下 —— 程序内更新要原地覆盖文件，
  装到没写权限的位置以后就只能每次重下安装包。
- **选目录时能当场新建文件夹**：「浏览」改名为「浏览 / 新建...」，点开的是 Windows
  原生的文件夹选择框，工具栏里带「新建文件夹」，不用先去资源管理器建好再回来选。
- **向导外观**：左栏大图和右上角小图换成本程序的粉色图标版（由
  `installer/make_wizard_art.py` 从 `assets/app.png` 生成，1x/2x 两套），
  背景色 #FFF8FB，欢迎页不再被跳过，并把安装说明和「新建文件夹」写进了文案。
- 设备记录、截图、卡片库仍在 `%APPDATA%\phone-remote`，升级和卸载都不动。

### v1.7.2：隐私合规三卡 + 按云环境查出行 + 顶栏日夜图标

- **新增三个场景**（分组「隐私合规」，场景 60 → 63）：
  - `enable_app_lock` 开启应用锁（规则 28773，启动白名单应用 `com.wave.personal` 触发）；
  - `enable_dual_system` 开启双系统（规则 10222，打开 xhide / vault 触发）；
  - `anti_peek_notice` 建议开启防窥通知（规则 28774，按第 1 / 2 / 3 次节点验证，周末顺延工作日）。
  三张卡共用 `scenario_privacy_common.py`，**默认只走真实规则链路**：没派发就自动换下一天再试
  （最多 3 天），额度耗尽直接报「额度已用完，请重置手机」，**真实通道不直投、不兜底**；
  直投渲染作为「触发方式」里另一个需要显式选择的选项。
- **出行卡改按设备当前云环境查询**（`trip_environment.cloud_environment_type`）：测试云走
  `test-os-atomic`，正式云走 `os-atomic`，火车短信 / 检票口变更 / 航班一起生效；航班候选
  增加了在线班次补充，航线留空时先查上海出发、找不到再扩到全国。
- **Visha 音乐卡补英语 / 阿语**：识别三语真机卡面；英语和阿语会先切到正式环境刷新云端配置，
  原生报告最小触发间隔时按日志推算下一次可触发时刻再试一次。
- **DemoHost 缺包自愈**：从共享目录按文件名找 `*demohost*.apk`（忽略大小写、取最新修改），
  安装前校验完整性与包名，不再写死某一版安装包。
- **前端**：
  - 顶栏主题切换由圆球换成**日 / 夜图标**（深色显示弯月 + 小星星，浅色显示小太阳，颜色跟主题主色渐变）；
  - 主题选择器改成**六张迷你窗口预览卡**（底色 + 主色光斑 + 顶栏 + 卡片），选中态打勾；
  - 卡片洞察页历史记录改为**按天分组**，加成功 / 失败 / 平均耗时小结条，分类与结果筛选换成
    自绘 `SelectMenu`（原生下拉的白色浮层在深色界面里太突兀）；
  - 参数浮层：`mode=mock` 时隐藏城市 / 日期 / 车次等查询字段，手填行程统一收进「手填行程」组。
- **分发方式改成安装包 + 增量升级**（以后不用每次重下 200 MB exe）：
  - `build_exe.py` 默认产出**目录式** `dist/手机遥控台/`（exe 只 ~8 MB，其余在 `_internal/`）；
  - 新增 `release.py`：校版本 → 构建 → 用 Inno Setup 打 `setup_v<版本>.exe` → 只把变化的
    文件按 sha256 推到共享盘渠道，日常发版通常只上传 7~10 MB；
  - 新增 `updater.py` + 顶栏「更新」按钮：程序内检查/下载/校验/原地替换/自动重启，
    被占用的 dll 交给后台 PowerShell 等进程退出后替换；
  - 重启后浮层立刻显示「已更新到 vX」，不会空转等 5 分钟（`.update-done.json` 标记）；
  - `release.py` 发现 `web-src/` 比 `web/` 新时会自动 `npm run build`，不会带着旧界面发版；
  - 设备记录、截图、卡片库都在 `%APPDATA%\phone-remote`，升级和卸载都不动。
- **其它**：`fast_clock.set_datetime` 新增 `pulse` 开关（不需要强制日期变化广播时可关掉）；
  省存储两卡静态预览统一成同款真机卡面；`scenario_personal_knowledge` 复用 `card_inject.ensure_demo_host`。
- 测试：`python -m unittest discover -s tools -p 'test_*.py' -t .` **124 个用例全绿**。

## 2026-12-04

### v1.7.1 发版前收尾
- `tools/test_visha_music.py` 的 `test_localized_cloud_refresh_uses_production_button`
  一直报 `TypeError: expected string or bytes-like object, got 'Mock'`：
  `refresh_localized_config()` 先用 `dev.shell("date ...")` 取设备时间再 `shlex.quote`，
  测试没给 `dev.shell` 设返回值，Mock 对象直接被当成时间字符串。补
  `dev.shell.return_value = "12-04 14:00:00.000"` 后通过。
- `.gitignore` 补 `web-src/.build-temp/`（Vite 构建的 `node-compile-cache`，
  540 个文件 2.97MB，属临时目录，不该进版本库）。
- 排除手工真机脚本 `tools.test_event_persist`（模块级 `dev = Device()`，discover 一导入
  就会真机跑 content insert）后，`python -m unittest discover -s tools -p 'test_*.py' -t .`
  共 114 个用例全绿。

## 2026-12-03

### 火车检票口变更：共享额度按「本次需要的下发次数」判断 + 残留行程自愈
- 用户报 X6765 上 `train_gate_change` 报
  「2026-12-04 全国 12 条候选路线 暂未找到正点、已公布原检票口且写短信窗口在当天的合格车次。」。
- 真因有两层，都不是选车代码写错：
  1. **TACS 日限 2 次与「一张变更卡要两次下发」冲突。** 原生先发常态卡、再把
     `gateChangeCard=true` 的变更卡发一次，两次都算同一个 intentId
     （`transsion.intent.aitips.AITIPS_Train_Reminder_China`）。device 日志里
     `I/TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by limit,
     intentId=transsion.intent.aitips.AITIPS_Train_Reminder_China 2 in day` 就是第二次被丢。
     旧逻辑只在 `used >= 2` 时才顺延，used=1 时照样直接跑，到变更卡那一步必然被拦。
  2. **测试环境只有「当天」公布检票口。** 2026-12-03 全部有检票口（G15 检票口10A、10B /
     G2890 检票口呈贡昆明南站 5B / C2229 检票口22A、22B）；2026-12-04 全部 status=SUCCESS
     但 `ticketChecker`、`estDeptime` 全空；2026-12-05 起直接 FAILED
     「火车正晚点查询失败」。所以「额度满 → 顺延次日」这条路在当前测试环境永远选不出车。
- `train_quota.py` 新增 `needed_slots(scenario_id)`：`train_gate_change` 要 2 次，其余 1 次；
  `prepare_run` 改成按 `used + slots <= DAILY_LIMIT` 判断，日志追加「本次需要 N 次」。
  顺延次日 `_next_trip` 失败时不再把「次日没车」原样抛出，改成明确报
  「当天共享额度已用 X/2，本次运行需要 N 次下发…测试环境只公布当天的检票口，请清掉手机上的
  当天额度记录后重跑，或改用 mock 模式验证卡片样式」。
- `scenario_train_gate_api.py` 新增 `_clear_stale_trip(dev, r, number, gate, depart)`：
  写新短信前先看残留行程，若 `shown_gate` 已等于本次目标检票口，先
  `train._wipe_train_sms` 删同车次短信、再 `train._purge_train_set` 清 TRAIN_SET。
  不清的话原生 `republishIfChanged` 判「没变」直接 skip，`wait_for_main_card` 的
  基线校验也永远对不上原检票口（旧报错：
  「G2890 等待 180 秒后仍未确认常态卡显示原检票口 呈贡昆明南站 5B（手机拉取=呈贡昆明南站 5B，
  展示记录=13A13B）」）。同时把这类残留写进 wait_for_main_card 的超时提示。
- X6765 真机复跑验证（清额度后连跑两轮都成功）：第 2 轮日志出现
  「发现上一轮残留：G2890 的展示检票口已经是 13A13B，先清掉残留行程与同车次短信再重新写行程」，
  TRAIN_SET 4 → 0，第 3 屏命中「13A13B」，入库
  `train_gate_change@4426913000852154.png`（512×512，卡面 G2890 / 13:06 / 昆明南 / 13A13B · 变更）；
  全程 logcat 无 `filter by limit`，运行后额度 1/2。
- `tools/test_train_quota.py` 补 2 条用例：gate_change 需要 2 个槽位；只剩 1 次时报
  「本次运行需要 2 次下发」且不动手机时钟。10 条用例全绿。

### Visha 音乐建议卡：首次授权自愈、云配置刷新、额度与渲染失败分开报
- `scenario_visha_music.py` 从「投两个事件、等卡出现」的 220 行版本重写成 531 行：
  自动定位 2×2 智慧建议投 `AppSuggest` / `HEADSET_PLUG` 之后，把「有没有资格」
  「今天额度还剩几次」「是不是渲染失败」分开查清楚再报，不再一律归成「规则没命中」。
  注册表 `retryable: False`、`no_cache_clear: True`，参数只有 `headset` 与 `wait_sec`。
- 识别文案 `CARD_KEYWORDS = ("音乐与视频", "尽享精彩时刻")`，并同时校验资源 ID 与
  宿主身份，不会仅凭这两句通用文案误认别的卡。
- **首次授权自愈**：`prepare_first_launch()` 处理通知栏、启动 Visha、再用
  `am start -a android.settings.MANAGE_APP_ALL_FILES_ACCESS_PERMISSION -d package:...`
  打开「所有文件访问」；已开启不反向关闭。`_allow_first_launch_dialog()` 只点
  Visha 自己的说明页（`tv_start` / `os_auto_aj_right_btn`，文案「开始/Start/同意/Agree」）
  与 `permissioncontroller` 的 `permission_allow*`，不误点其它应用的弹窗。
- **资格前置**：`prepare_music_eligibility()` 先校验 `ro.tranos.version` ≥ 17.1
  （否则报「Visha 音乐卡要求系统至少 17.1」）；缺
  `/sdcard/Music/Visha_Music_Test.wav` 时用 `wave` 现造 2 秒 440Hz 音频并
  `MEDIA_SCANNER_SCAN_FILE`。真机在「打开搜索页」时就记 SEARCH，不用真的输入，
  所以走「打开搜索页 → 返回」最多 3 轮重查资格。
- `query_music_eligibility()` 识别 Visha 4.17.0.097 新增的签名权限：输出含
  `Permission Denial` + `ACCESS_SMARTCARD` 时返回 `provider_protected=True`，
  既不当成资格失败也不当成通过。
- `query_native_eligibility()` 解析 logcat 里 `SmartCardProvider` 的查询行
  （`arg=music_reactivate`、`canShow=true|false`、`hit=`、`deepLink=`）；
  `renderer_failure()` 把 `filter by service not found` /
  `filter by intentDefinition` 翻成可操作提示。
- 英语 / 阿语下 `refresh_localized_config()` 会打开 DemoHost，校验 `rb_prod`
  已选正式环境后点 `btn_update_tcs_cloud_data`，等
  `getIntentDefinition/getWidgetService response code=0`（35 秒超时，失败只提示不阻断）。
- 额度：新增 `class VishaQuotaError(UiError)`。本轮规则 10104 确认
  `DayCountAbility` 满额时抛它，由入口决定顺延一天；
  `day_quota_exhausted()` 改成按「本轮时间戳 + 同线程相邻失败行」判定，
  避免别的卡的频控日志让它误换日。
- `run()` 重排：先定位 2×2 智慧建议 → `card_inject.resolve_channel` 若是 DemoHost
  先 `am start` 并 `wait_focus`（桌面后台启动会被拦）→ 记 `since` →
  `_deliver` 只对 `Error: Not found; no service started.` 重试 → 投事件 →
  1 秒后查原生资格 / 额度 / 渲染失败 → 找卡；未命中再整体复查一遍才
  `diagnose_rule_miss`，避免把「额度满」「渲染失败」误报成「规则没命中」。

### 液态玻璃光学层：RGB 位移贴图 + 共享内阴影
- 新组件 `web-src/src/components/GlassOptics.vue`：
  `bevelMap(width, height, radius, bevel)` 逐像素生成位移贴图
  （R 存 X 位移、G 存 Y 位移、128 为中点，
  `bend = 110 * depth^2 * (3 - 2*depth)`），`canvas.toDataURL()` 交给
  `<feImage>` + `<feDisplacementMap>`。参考 shuding/liquid-glass 与
  rdev/liquid-glass-react 的做法；**贴图是静态的，指针移动只改 CSS 光照**，
  不逐帧重算。
- 两个镜头：`pr-glass-card` = `bevelMap(192,176,16,13)`（scale .085）、
  `pr-glass-dock` = `bevelMap(236,54,27,12)`（scale .09）。`onMounted` 里先要求
  UA 匹配 `/\b(?:Chrome|Chromium)\//` 且不含 `Android`，再
  `CSS.supports("backdrop-filter","url(#pr-glass-card)")`，任一不满足就整层不挂
  （有些引擎语法通过但渲染不出 SVG 背景滤镜）。
- 新样式 `web-src/src/styles/_glass-optics.scss`：新增 `--lens-wash` /
  `--lens-edge-light` / `--lens-edge-color` /
  `--lens-press: cubic-bezier(.2,1.45,.5,1)`，浅色主题单独覆盖；
  面板类（`.panel` / `.catnav` / `.catalog` / `.stage-card` / `.dockbar-shell` /
  `.modal-card` / `.theme-menu` / `.sel-menu` / `.params-pop` / `.toast` /
  `.rt-card` / `.metric-card`）共用一套 `--glass-inner` 内阴影。
- 只有两个「焦点面」用位移：
  `@media (min-width:761px) and (pointer:fine) and (forced-colors:none)` 内给
  `.stage-card.is-center` 上
  `backdrop-filter: url("#pr-glass-card") blur(6px) saturate(1.55)`、`.dockbar-shell`
  上 `url("#pr-glass-dock") blur(5px) saturate(1.6)`。列表和普通面板只共享玻璃质感，
  不各挂一层 SVG 背景滤镜（每个都挂会明显掉帧）。
- `.range-switch button` / `.sel-btn` 补 `position:relative; overflow:hidden`、
  按下 `scale: .97 .92`、hover 的 `::after` 径向高光；`App.vue` 的 `GLOW_SEL`
  加 `.metric-card` / `.range-switch button` / `.sel-btn`，涟漪选择器同步。

### 参数浮层重排：行程类场景按「填什么」分组，不再按接口顺序
- 起因：后端注册表里 `dep_city` / `arr_city` 常被 `main.py` 末尾「缺才补」的逻辑
  挤到最后一行，用户在浮层里翻不到；`MAX_H` 只有 430px，6 个以上字段就开始滚。
- `ParamsPop.vue`：`MAX_H` 430 → 560（注释「够放下 6~7 行字段，再高就压住半张卡」）。
  新增 `TRIP_GROUPS` 五组 —— 行程（`flight_source` / `flight_no` / `train_no` /
  `train_station` / `changed_train_no` / `travel_date`）、卡片选项（`new_gate` /
  `lead_hours` / `delay_minutes` / `baggage_no` / `trigger_app`）、按路线查询
  （`dep_city` / `arr_city`，默认收起）、手填行程（`MANUAL_FLIGHT_KEYS` 那 12 个）、
  高级设置（`mode` / `sms_writer` / `drop_other` / `wait_sec` / `off_sec` /
  `auto_retry` / `reset_freq`，默认收起）。
- `tripSettings` 计算属性：`id` 以 `train_` 开头，或属于 `flight_reminder` /
  `flight_delay` / `transfer_ride` / `airport_security` / `baggage_carousel`
  这五个才套行程分组，其它场景继续用通用 `GROUPS` 七组
  （数据来源 / 车次·航班 / 城市 / 手填行程 / 日期与时间 / 运行方式 / 等待与频控）。
- `TRIP_LABELS` 改口语：`travel_date` → 「出发日期」、`wait_sec` → 「找卡超时」、
  `baggage_no` → 「行李转盘」；`TRIP_PLACEHOLDERS` 给 `travel_date`「留空使用手机
  当天」、`new_gate`「留空自动生成」、`baggage_no`「填写转盘编号」。
  `flight_no` 的占位符随 `flight_source` 切「留空自动查询」/「填写航班号」。
- `web-src/src/actions/params.ts` 导出 `MANUAL_FLIGHT_KEYS`
  （`depart_hour` / `depart_minute` / `arrive_hour` / `arrive_minute` / `from_city` /
  `from_code` / `from_terminal` / `to_city` / `to_code` / `to_terminal` /
  `checkin_table` / `baggage_no`）。`HIDE_WHEN_AUTO` 特意**排除** `baggage_no`
  ——自动查询也可能要手工指定转盘。`isVisibleParam` 里 `train_gate_change` 隐藏
  `new_gate`（变更卡不需要自填新口），三个航班场景纳入手填白名单，
  `flight_source === "manual"` 时反过来隐藏 `dep_city` / `arr_city`。
- 火车额度提示：`ParamsPop` 里 `autoTrainQuota = computed(() => usesTrainQuota(...))`，
  行程分组顶部提示「本次会消耗共享额度」。`run.ts` 启动文案改成
  「正在启动共享额度检测…」/「已启动，正在核对手机上的共享额度…」。
- `LogEvent` 增 `train_rollover_date` / `requested_travel_date`：后端顺延次日时把
  `travel_date` 回填成实际跑的日期（只回填「当前值等于被请求日期」的情况，
  用户中途改过就不覆盖）。Visha 场景不显示 `shiftNote`（`isVisha` 判断）。

### 火车短信按站对查 12306：候选车次不再靠手填
- 新模块 `train_routes.py`（7.8KB）：`STATION_URL` / `QUERY_INIT` / `QUERY_Z` 走
  12306 公开余票接口，站名电报码从 `station_name.js` 取（3423 站，磁盘缓存 30 天），
  `http.cookiejar` + UA 维持会话。
- `search(day, dep_city, arr_city, limit=40)`：默认取 40 条候选，注释写明白
  「取 8 条经常凑不出白天班次」。填了车次号只在结果里排序优先，**不跨线路顶替**。
- `scenario_train_sms._pick_trip(rows, day, r, after=None, window=None)`：逐条
  `query_trip(no, from_station, day)`（测试接口只覆盖部分车次，查不到就跳过）、
  跳过 `depart - WRITE_LEAD_MINUTES` 跨日的车、改签要求 `depart > after` 且
  `<= after + window`；优先 `8 <= depart.hour <= 21`，凑不出白天班次才退回最早。

### 生活卡规则窗口自愈：先把手机拨进有效时段再投事件
- 起因：媒体卡和通勤卡有规则窗口（音乐卡 10:00~22:00、通勤只认工作日
  07~10 / 17~19），手机停在窗口外时投了事件也不出卡，日志里只看到「规则没命中」。
- `scenario_life_card.py` 新增 `COMMUTE_CARDS`（`navi` / `tencent_navi` /
  `baidu_navi`）、`MEDIA_CARDS`（`qqmusic` / `music` / `video`）、
  `RULE_CONTROLLED_CARDS = COMMUTE_CARDS | MEDIA_CARDS | {"audiobook"}`。
- `next_available_time(info, target)` 按 `info["window"]` 找最早的未来时刻，
  `weekday_only` 的转 `next_commute_time()`（只向前找周一至周五的
  `[07,10)` / `[17,19)`，最多找 8 天）。
- `ensure_rule_window(dev, info)` / `ensure_commute_window(dev, info)`：
  `fast_clock.read_clock_text` 拨表后**回读校验**
  `next_available_time(info, actual) == actual`，不满足就
  `UiError("设备尚未进入有效时段，停止投递事件")`，不再白跑一轮。
- 音乐卡窗口从 `None` 改成 `((10,0),(22,0))`；`QQMUSIC_KEYWORDS` 加「喜欢」；
  `prefer` / `alt_apps` 去掉酷我（官方包名与固件白名单不一致，
  `main.py` 的 `_MUSIC_PKG_PARAM` 同步删掉该选项）。

### 抠图收框：先按行列背景占比把「小部件框」收成「卡片本体框」
- `tools/make_card_art.py` 新增
  `_trim_to_card(rgb, tol=48.0, max_shrink=0.18, frac=0.5)`：
  取四角 `k = max(2, min(8, min(h,w)//20))` 的中位色当背景，
  逐行 / 列算背景占比，从四边往里收到第一行占比 `< frac` 为止；背景过亮
  （`bg.mean() > 0.9`）、收到小于 `w*0.5` / `h*0.5`、或收缩超过
  `max_shrink` 都返回 `None`（宁可不收也不误裁）。
- 注释记录为什么不用逐像素洪泛：卡片顶上常探出吉祥物，洪泛会把外接框撑回原样。
- 接在 `cutout_rgb()` 渲染前：`tight = _trim_to_card(rgb)` 后按 `ty0:ty1` /
  `tx0:tx1` 裁一刀再抠。`cardArt.ts` 的 `storage_saving_video` 条目里实测差 1px
  （人工量 `(562,168)-(1013,619)`，`_trim_to_card` 量得 `(563,169)-(1014,620)`）。

### 其它
- `card_inject.py`：`dispatch_command` 的 `extras` 若是 `str` 先包成 `[extras]`
  （否则 `" ".join` 会把字符串拆成逐字符）；`find_card_by_swipe` 命中后用
  `card_box(nodes, want)` 把「小部件整体框」收成「卡片本体框」再交出去
  （否则标题「智慧建议」会被裁进素材）。
- `apk_share.py` 的 ABI 统计支持 XAPK：`zf.namelist()` 里出现 `manifest.json` 时，
  对每个内层 `.apk` 用 `zipfile.ZipFile(io.BytesIO(zf.read(name)))` 再统计
  `lib/<abi>/*.so`。旧写法只看外层，XAPK 会被判成「无 native 库」而绕过 32/64 位挡板。
- `trip_environment.py`：`preserves_sms_frequency` 的集合加 `transfer_ride`
  （接驳卡会重复写短信、重复消耗行程频控）。
- `web-src/src/actions/cards.ts`：
  `SHOT_ONLY = new Set(["storage_saving_img", "storage_saving_video"])`，
  有实拍时 `zoomGallery()` 只返回实拍一格；
  `zoomLabel` 副标题「真机实拍 · 锁屏/桌面识别」。`immersiveGallery` 给
  `ximalaya_audiobook_widget` 加「未登录 / 暂无订阅」与「已登录并订阅 · 真机实拍」两格
  （新素材 `ximalaya_audiobook_subscribed_zh.png`）。
- `oobe.ts` 三张停电卡说明从「默认直投、real 才要 root」改成「默认 real、需 root；
  只验证渲染可临时改直投」，`ROOT_REQUIRED_IDS` 文案「真实触发需要 root」。
  `ScenarioStage.vue` / `_stage.scss` 的「未完成」注释改成「目前没有这样的场景，
  视频卡已实现」，`.stage-dots` 加 `overflow-x:auto`、`max-width:48%`。
- `docs/media-apk-inventory.json`：`verified_on: 2026-12-03`，12 个 App，
  `removed_by_user: ["酷我音乐"]`，含 `sha256` / `abi` / `allowlisted`。
- 新增纯 Mock 回归测试（都不连真机）：`tools/test_audiobook_flow.py`（已出卡不跳时间 /
  不发事件，日志不能借其它规则误判成功）、`tools/test_commute_schedule.py`（窗口只向前、
  跨周末跳下周一、包名隔离）、`tools/test_media_rules.py`（媒体卡频控、选包顺序、
  Instagram 占位包）、`tools/test_train_quota.py`（gate_change 要 2 槽位）。

## 2026-12-02

### 省存储两卡：实拍图抠干净；沉浸页只看真机实拍
- 用户报「图片省存储 / 视频省存储的真机实拍图抠图有脏边」+「沉浸页只放真机实拍，
  不要素材库 UI 图」。
- 脏边根因不在 `tools/make_card_art.py`：那两张归档实拍
  （`%APPDATA%/phone-remote/cards/storage_saving_{img,video}@1647125633004405.png`）
  修好之前是「小部件框直接裁 + 画圆角」，框比卡片本体大一圈，桌面蓝灰壁纸被当成
  卡片内容烤进了 alpha **内侧** —— `defringe_rgba` 只改 RGB 不动 alpha，救不了不透明
  壁纸，所以修入库链路没能回头救它们。
- 新增 `tools/repair_card_shot.py`：把这类「壁纸已烤进不透明像素」的成品重抠一遍。
  色键 `B - R >= 22` 判蓝灰壁纸（不用四角中位色 —— 这张卡左上是白卡片，中位色会
  把白当背景），只保留与图像四边连通的连通域，取最大剩余连通域当卡片，量出
  bbox 后补顶部被截掉的 `w - h` 像素、`_nearest_fill` 填色、`_render_boxed` 重画
  圆角输出 512×512。原图备份成 `*.png.bak`，重复跑自动跳过（避免二次重采样更糊），
  `--force` 才重来。
- 两张归档图实测 bbox 均为 `(17,0,494,463)`（477×463，顶部被截 14px），修完
  149076 / 149253 字节，`_erode(al>=250, 2)` 边缘统计 dark 占比 **0.00%**（修前四周
  一圈 15~19px 实心壁纸）；深底合成肉眼已无蓝边。
- 沉浸页：`web-src/src/actions/cards.ts` 新增 `SHOT_ONLY`（`storage_saving_img` /
  `storage_saving_video`）。有实拍时 `zoomGallery()` **只返回实拍那一格**，不再把
  示意素材图垫在前面；`zoomLabel()` 的副标题同步成「真机实拍 · 桌面/锁屏识别」。
  其它卡片「素材在前、实拍追加」的行为保持不变（那条是为多语言卡定的，别改回去）。
- 前端已 `npm run build`，`web/assets/index-Dojyfl-I.js`。

### 停电三卡：预警卡真机跑通；省电/恢复卡在 X6765 上是 ROM 结构性不可达
- 预警卡（64379）：默认日期从 `2026-10-15` 改到 **2026-12-01**（D+1=12-02 有
  `NAIROBI REGION / SYOKIMAU` 公告），写入 `scenario_power_outage.py` 常量与注释。
  真机全流程复跑通过（X6765）：常住区 KE-30/Nairobi 注入 41.6s → `pm clear` 两包 →
  息屏 60s → 亮屏解锁，第 12 秒 `TACS-ExternalProvider: handleGetTpkPackage, serviceId: 64379`
  派发，确认入库「已派发到智慧建议轮播」。**没有走直投。**
- 省电卡（64380）/ 恢复卡（64381）：真实分支整段重写，删掉 `open_debug_page / scroll_to_kplc /
  check_kplc_fields / mock_battery / query_kplc` 五连（`com.transsion.atomicbrain/.debug.Test`
  在 17.00.00.124 上根本不存在），改成：解锁 → 拨目标日 12:29 → `pm clear` 两包 →
  **断网** → `brain_mmkv.write_kplc_cache()` 写 `brain_SP` 的 5 个 kplc 键（含一条
  `county="KE-30"`、时间窗覆盖触发点的公告）→ DebugService query 通道注入
  `BATTERY_LEVEL`/`BATTERY_CHARGER` → 拨到 12:30（恢复卡 16:30）→ 息屏 10s → 解锁 → 等卡。
  新增 `_set_network() / inject_battery() / verify_battery_injection() /
  write_outage_cache() / diagnose_rule_support()`，`--mode` 默认从 `auto` 改成 `real`，
  `auto` 一律按 `real` 处理（旧的「先直投失败再退真实」已删除，失败直接报错）。
- 新模块 `brain_mmkv.py`：读写 `/data/user_de/0/com.transsion.atomicbrain/files/mmkv/brain_SP`
  （MMKV：`[u32 size][u32 seed]` + 逐条 `varint(keyLen)+key+varint(recLen)+payload`；
  字符串记录内层再带 `varint(valLen)`，长整型记录 `recLen=6` 时 payload 就是 6 字节 varint；
  `.crc` 前 4 字节 = `crc32(data[4:4+size])` 小端）。写入前 `am force-stop` + `kill -9`，
  写完 `chown` 回 app uid、`chmod 700`、`sync` 再拉起。
- **为什么省电/恢复在这台机器出不来（已在错误文案与 README 里写清，不静默降级）**：
  ① 真实 KPLC 公告的 `county` 只有 `""` 或 `PARTS OF XXX COUNTY`，匹配不上 `KE-\d+`，
  64380/64381 要求的 STRONG 不可能成立；② `aitips/b;->f(ruleId)` 的 sparse-switch 表里没有
  这两个 ruleId，key 为空 → 恒 `return true`（skip，真机日志 `isRuleSkip:ruleId=64380 key= value=1`），
  意图阶段 `business/k;->h()` 不执行；③ 设备 `tpk_package/` 158 项里没有 64380/64381 的 TPK，
  只能借 64379 的 `index_v2/index_v3` 页渲染（直投能出卡正是因为这个）。
- `main.py` 三张停电卡：预警卡默认 2026-12-01；省电/恢复默认 2026-12-02 12:30 / 16:30，
  desc 与 specs 全部按「只走真实链路 + ROM 限制」重写；`build/手机遥控台.spec` 的 datas
  补 `flight_routes.json`。`python -m unittest tools.test_flight_api tools.test_train_gate_api`
  → 28 tests OK（含本轮新增 4 条：取消顺延记忆、手填不记忆、检票口按城市对挑车次）。

### 出行卡不再钉死一趟航班/车次：按「始发城市 → 终点城市」自动搜真实班次
- 用户报：预选航班被取消后，卡片仍固定去找那一趟已取消的航班；虽然用的是真实航班，
  但不会自己换下一班，前端也没地方改航线。
- 航班侧：`scenario_flight_api.prepare` 早已支持按城市对取候选、跳过已取消班次、
  出卡成功才 `remember_flight`。这次把**所有**航班场景都接上：
  `airport_security` 以前写死 `DEFAULT_FLIGHT_NO/DEFAULT_FROM_CITY/DEFAULT_TO_CITY`
  且不走 `prepared_data`（连测试 PUSH 都不写），现在加 `dep_city`/`arr_city`/`flight_no`
  三个参数，走 `prepared_data(phase="checkin")`，真实航班由城市对自动选出。
  `baggage_carousel` 的 `flight_no` 默认值从 `FM9103` 改成空——非空默认会盖住城市对自动搜索。
- 行李转盘：自动查询模式下「接口没公布 BaggageID」以前直接抛错整条线路失败，
  现在跳过这班继续试候选池的下一班（用户点名指定航班号时才直接报错）。
- **手填模式补齐（易安检 / 行李转盘）**：以前只有航班值机提醒和接驳卡能切
  「手动填写测试行程」，易安检与行李转盘写死 `source="query"`，前端却把
  `depart_hour/from_city/...` 一整组手填字段照样显示出来 —— 填了也不生效。
  现在两个场景的 `run()` 都加 `flight_source` + 手填字段，透传进
  `prepared_data(source="manual")`；`web-src/src/actions/params.ts` 的
  `isVisibleParam` 把 `airport_security` / `baggage_carousel` 也纳入手填白名单
  （自动查询时隐藏那组字段，切手填才露出来）。
- 行李转盘手填还多一个 `baggage_no` 参数：手填行程的航班号未必在测试接口里，
  转盘号必须用户自己给；`prepare` 的 manual 分支会把它写进 `BaggageID`，
  没填时明确报「请把转盘号也填上」而不是静默换班。
  另外 `baggage_carousel.run` 的 `flight_no` 默认值从 `"FM9103"` 改成空串
  （与注册表一致，否则代码调用方不传时仍会盖住城市对自动搜索）。
- 火车侧：`train_transfer_ride` / `train_gate_change` / `train_gate` 的 `run()` 补上
  `dep_city`/`arr_city` 形参并向下透传（以前注册表给了参数、模块不认，点运行就
  `TypeError: run() got an unexpected keyword argument`）。`scenario_train_gate_api`
  新增 `_pick_gate_trip()`：按站对查 12306 → 逐条用 `/api/train/status` 验当天计划 →
  跳过写短信窗口跨日的车次 → **跳过没有公布原检票口的车次**（变更卡必须有旧口可比）→
  优先 08:00~21:00 发车。`main.py` 的 `airport_security` 注册表同步加三个参数与「航线」spec。
- 实测：`prepare(2026-12-02,'','query',...,dep_city='重庆',arr_city='北京')` → CZ2003 14:20；
  上海→北京 → CA1532 14:00；`_pick_gate_trip` 在重庆→成都的 12306 候选里选中 C6073 08:47。
  `python -m unittest tools.test_flight_api tools.test_train_gate_api` 24 tests OK。
- `README.md` 新增「航班/火车按始发城市→终点城市自动搜真实班次」小节。

### 图片省存储卡：目标量按容量档位自适应（256G 机上原本扫出量也不发卡）
- 现象：LK7k（标称 256G）上扫描跑通、`conformSize 23 3151501770`，但
  `LowRemindManager` 紧跟着打 `showType  release`，一张卡都不发。
- 根因：发卡判定是 **img/video 与档位阈值 T 比较后的互斥选择**——`img>=T 且 video<T` 发图片卡、
  `img<T 且 video>=T` 发视频卡、**两者同侧（都过或都不够）就 release**。
  LK7k 的 T=5G（标称 256G 落 `>=256G → 5G` 档），旧代码写死 `TARGET_COMPRESS_BYTES=3.15G`，
  3.15G < 5G、video 0 < 5G，两个都不过 → 不发。
- 修法：`scenario_storage_saving.py` 删掉写死的 3.15G，新增 `_tier_threshold(nominal_total)`
  （`<64G→1G / <128G→2G / <256G→3G / ≥256G→5G`，与视频场景同一套）和 `TARGET_MARGIN=1.2`，
  目标可压缩量 = 档位阈值 × 1.2；result 里输出 `nominal_total_bytes / tier_threshold_bytes /
  target_compress_bytes`。
- 顺带修「认错卡」：`CARD_KEYWORDS` 只留图片词（视频卡会一直挂在智慧建议轮播里，
  混进来会把上一轮的视频卡认成本场景成功）；另外加 `ANY_KEYWORDS`，没出图片卡时
  报告同屏实际看到的是哪张。
- LK7k 三档复跑（图片 18.19G / 可压缩 6.00G / 扫描行 `startFinish2 0`）：
  A 可用 56.2%、B 35.3%、C 14.7%，三档都出「图片压缩 6.00 GB / 90.27 GB/256 GB」。
- `README.md` 三档闸门段补「容量档位阈值」三条要点与 LK7k 实测表；`main.py` 的 specs
  改成「图片压缩 3.6~6 GB（按机型档位）」/「可压缩量≥档位阈值 · 图片总量<总容量10% · 3/7 天频控」。

### 视频省存储卡片做出来了（推翻「产品侧写死不发」的旧结论）
- 上一版把 `lowstorage/j;->l()` 尾段读成「`type="24"` 命中就 `return-object v17`（null），
  视频卡永远发不出」，2026-12-02 在 TECNO LK7k 上用真实链路触发成功，卡面
  「视频压缩 / 5.46 GB / 93.99 GB/256 GB」。BB86–BB90 的实际语义是
  `type=="" → null`、`"23" → image_compress_size`、`否则("24") → video_compress_size`，
  然后照常 `new Bundle` → `u;->l(type,size,jumpType)` 发卡。**旧结论作废。**
- `scenario_storage_saving_video.py` 从占位改成完整实现：复用图片场景的素材 / 水位 /
  灭屏 / 找卡骨架，素材换成 `imageio_ffmpeg` 自带的 ffmpeg 现造
  `testsrc2 1280x720@40M CBR` 的 210 秒 mp4（单条约 1.05GB，编码约 6 秒），推到
  `/sdcard/Movies/StorageSaving/` 再 `scan_volume` 入库；闸门是「视频总量 < 总容量 10%」，
  档位阈值 `_tier_threshold()` 复刻 `1G/2G/3G/5G` 四段（LK7k 标称 256G → 5G，
  X6766/X6895 标称 128G → 3G）。
- `main.py`：`storage_saving_video` 去掉 `wip_note`，补回 `card_keywords`、
  `band/hour/wait_sec/scan_sec/reset_freq` 五个参数（band 是 inline 的那一项）与 specs；
  trigger_no 的摘除条件从「只 storage_saving_img」改成两条都摘。
- `freq_control.py`：登记 `"storage_saving_video": ("day", 1, 2)`。
- `scenario_storage_saving.py`：`_wait_card()` 支持传入 keywords / tag（视频场景复用），
  步骤标题跟着 tag 走；新增 `_set_log_tags()`（`setprop log.tag.LowStorageScan VERBOSE`
  等）和 `_scan_detail()`（把 `remindSize / startScanImp / scanFinish / conformSize` 打进结果）。
- 前端：`web-src/public/cards/storage_saving_video.png`（A 档真机实拍按卡片本体
  451×451 紧框 `(562,168)-(1013,619)` 裁成 512×512 透明圆角）+ `cardArt.ts` 的 `ART` 条目。
- 实测（LK7k，标称 256G，视频可省 7.55GB / 阈值 5.0GB）：A 档可用 56.3%、B 档 35.4%、
  C 档 14.8%，三档都出「视频压缩」卡；`startFinish2` 分别是 1 / 1 / 1
  （下标是 `m.i` 列表下标，不是 type）。
- 排查手法：`i2.k()` 的日志 tag 是**各模块自己的 tag**（`V/LowStorageScan`），
  不是 `pm.debug`；`setprop log.tag.LowStorageScan VERBOSE` 之后
  `remindSize / conformSize / startScanImp` 全部可见 —— 这是之前一直「看不到 conformSize」的根因。
- `README.md`：「视频卡为什么发不出来」整节改成「视频卡：type=«24» 是能发出来的」，
  场景表 / 文件表同步更新。

### 离线航班索引 flight_routes：测试接口不支持的「按城市对搜」自己建表
- 背景：`/api/flight/detail` 只接受完整航班号，不带 `flightNo` 直接 400，
  前缀 / 通配一律 `NOT_FOUND`，所以「填重庆→成都就去找真实航班」没法实时搜。
- 新模块 `flight_routes.py`：`candidates(dep_city, arr_city)` 从离线索引取候选，
  按计划起飞时刻排序，每项 `{"no", "dep_t", "arr_t"}`；`normalize_city()` 把
  「重庆市 / 重庆北 / 上海虹桥机场」收敛成索引里的城市名（先精确匹配，再找最长前缀）。
- 数据 `flight_routes.json`（385KB，`build_exe.py` 用 `--add-data` 打进包）：
  2026-12-02 用 10 个航司前缀 × 1-9999 号段逐号打 `/api/flight/detail` 收来，
  **3862 个城市对 / 11376 条航班时刻**（同号不同日期会重复，只做候选排序用）。
- 索引只用来挑候选航班号，真正的计划起降时间仍以 `prepare()` 当次查询接口为准
  ——接口按日期实时编排，索引里的时刻仅供参考。不打进包的话，打包版按城市对搜航班
  会退化成「没有这条城市对」。

## 2026-12-01

### 易安检预约卡：出了卡却判「识别不了」，三个断点一起修
- 用户报「航班易安检的识别有问题，明明已经出卡了，还是说识别不了」，贴的日志里
  `card_probe` 反复刷「当前屏不是目标卡：易安检预约 / 查询到待出行航班，预约易安检，过检更快速 / 立即预约」，
  紧接着又是「第 N 屏是空屏」「第 N 屏与之前某屏重复」。
- **根因一：real 分支借用了「等航班值机卡」的盯卡判据。** `scenario_airport_security` 的 real 分支
  走 `scenario_flight._run_real`，而它内部写死 `find_card_fast(dev, (flight_no,))` +「值机 / check in」文案判据。
  易安检卡面既没有航班号也没有「值机」二字，于是整个观察窗口（≥60s）都在刷「不是目标卡」，
  等到窗口跑完才轮到 `card_inject.wait_card` 再找一遍 —— 那几行日志就是这么来的。
  修法：`_run_real` 新增可选 `probe_keywords / probe_words / probe_tag / probe_step`（默认 None = 老行为，
  航班值机与延误完全不受影响），易安检传自己的 `CARD_KEYWORDS`、`probe_words=()` 并拿回 `card_hit`；
  只有它没认出时才回退到原来的 `wait_card`。
- **根因二：直投/短信出卡后没告诉 main.py「已认出」。** 场景跑完不设 `r.pre_hit`，`_confirm_impl` 仍从头
  重扫最多 90 秒（重扫会把轮播划走），于是「卡明明在桌面上」和「报没出卡」同时成立。
  `scenario_aviation_common.run_card` 现在命中即塞 `r.pre_hit = card_probe.CardHit(...)`，
  `run_generic` 再补一次 `r.confirm()`；`scenario_airport_security` 的 real/mock 两条路都补上。
  连带 `train_card / train_gate / train_variant / train_transfer / transfer_variant` 这些走 `run_generic` 的
  直投场景现在也会真正入库一次（此前只是自证成功）。
- **根因三：`wait_card` 交出来的框是小部件整体框。** `find_card_by_swipe` 返回 `find_widget(nodes)`，
  包含了「智慧建议」标题和周边，拿它抠图会把标题裁进素材。现在命中后用 `card_probe.card_box()`
  收成卡片本体框再返回（实测 436×436，原来是整块小部件）。
- 实测（X6765）：mock 直投 25s 出卡、`confirmed_ok=true`、`card_box=[571,487,1007,923]`；
  real 短信链路同样 `ok=true / confirmed_ok=true / path=sms`。单测 `python -m unittest discover -s tools` 56 个全过。

### 检票口变更：修掉「链路全跑完却没出卡」，失败不再一律报“未识别到”
- 用户报「火车检票口变更为什么出不了卡了」。真机（Infinix_X6765）复现后确认**服务端覆盖本身没问题**，
  问题有三处：
- **① 覆盖接口有两个缓存键。** 带 `status=dep` 落 `train:variflight:station:<站>:<日期>:<车次>:dep`，
  不带 `status` 落同前缀的 `:ALL`，写哪个只覆盖哪个，手机端用哪个不确定。
  `scenario_train_gate_api.py` 现在两个键各写一次再分别回查（回查不等直接停，不进入调时）。
  回滚同理：**拿查询响应当“恢复体”会把覆盖值恢复回去**，必须显式写回真实检票口。
- **② 没确认测试环境就开跑。** 补 `require_test_environment()`：`getCloudEnv` 不含
  `cloud_environment_type=1` 就停在出发前、且不改服务端。无 `com.transsion.permission.atomiccore.safe`
  的机器（如 TECNO_LK7k）抛 SecurityException，单独报“adb shell 无权读取环境”，不误报成“在用生产环境”。
- **③ 失败原因全被糊成一句话。** 轮询里除 `card_probe`，另取 logcat 作独立证据：
  `gate_read()` 解析 `parseTrainStatus: data=` 的 `gate`/`shown_gate`，
  `trip_dropped()` 认 `outside window`/`removeTripByKey`/`checkTrain:invalid`。
  四种文案分开：日志已 `gateChangeCard=true`（卡发了没识别到）/ 手机仍拿旧口（另一个键或没连测试环境）/
  行程被原生窗口清掉（**不会再发请求，旧代码在这里误报成卡片识别问题**）/ 根本没 `parseTrainStatus`。
- 实测：X6765 真机 12A12B → 13A13B，125.3s 命中「13A13B / 变更」，`RESULT OK`。
- 单测补 4 个：生产环境拒写、权限被拒文案、`gate_read`/`trip_dropped` 解析、旧口必须报“手机仍在使用原检票口”。

### 接驳建议卡：真实链路重写 + 航班取消自动换班 + 前端可手填航班
- 用户报「航班取消后卡片出不来，但它只会固定找那一趟被取消的航班；前端也不能手动填航班信息」。
- **根因一：`scenario_transfer_ride.py` 的 real 分支硬编码 `FM9101` + 18:15**，走
  `scenario_flight._run_real` 只写短信、没有 `prepared_data`，所以航班计划态/到达态全靠手机自己撞；
  而 2026-12-01 实测 `FM9101` 正是 `FlightState='提前取消'`，这条链路注定出不了卡。
- **根因二：识别关键词是直投词，不是原生卡词。** 真实卡的标题来自 TPK i18n 的 `flight_arrived`=「航班已抵达」，
  旧 `PROBE_KEYWORDS` 只有我们自己 `tvTitle` 填的「接驳建议」，永远命中不了（第一次真机跑到 120s 超时
  才发现，日志里卡其实已经 `action=hide` 出现过）。现在 `PROBE_KEYWORDS` 前置「航班已抵达」，
  `CARD_KEYWORDS` 同步加。
- 重写后的真实链路：`flight_api.prepared_data(phase="checkin")` 准备计划态 PUSH → 写短信 →
  等 logcat `source=PUSH` → 置 `FlightState="到达"` 并回读 → 同日调到到达后 6 分钟 →
  轮询 `find_card_fast` → 截图入库，跑完 finally 恢复服务端。
- **取消判定 `scenario_flight_api.is_cancelled()`**：只认 `FlightState` 文案含“取消”/“Cancel”。
  实测当天 `FlightCancelTime` 与 `FlightStateNum` 都是 `None`，按这俩字段判会漏掉“提前取消”。
  自动查询时候选池从 3 班扩到 8 班（`DEFAULT_CANDIDATES`），逐班查，已取消的记进 `skipped` 继续下一班；
  显式填的航班号插到最前，**但它当天取消时不报错，出的是下一班的卡**；全取消才报错并指路“手动填写测试行程”。
  `/api/flight/detail` 只支持按航班号查（不带 `flightNo` 或按城市/时间一律 400），候选池是唯一可行的自动搜寻方式。
- **前端手填**：`transfer_ride` 的 `params` 补齐 `flight_source`（自动查询/手动填写）、`flight_no`、
  `travel_date`、`sms_writer`、起降时间、起降城市/三字码/航站楼、`checkin_table`、`wait_sec`(25→120)；
  `web-src/src/actions/params.ts` 的 `isVisibleParam` 白名单加 `transfer_ride`，
  手填字段跟着 `flight_source === "manual"` 显隐。`trip_environment.preserves_sms_frequency` 补 `transfer_ride`
  （已接短信+测试 PUSH，重试会重复写短信、重复消耗频控）。
- **等 PUSH 的窗口从 40s 放到 75s（`PUSH_WATCH_SEC`）。** 短信写入后固件会先自己 `queryOnce` 一轮，
  偶尔先拿到一版 QUERY 数据判 `Stale(source=QUERY)` 拒收，隔十几秒重查才认我们写的 PUSH；
  40s 窗口实测会误报「手机尚未采纳航班 PUSH」。等待期间若看到 Stale，会把计划态覆盖再写一次刷 TTL。
  超时报错也接上了 `scenario_flight._sms_failure_hint`，不再只甩一段 logcat。
- 实测：X6765 自动查询 32s 出卡（FM9101 取消 → 换 MU5137，卡面「航班已抵达 / 可选择适合你的接驳方式 / 打车 / 公交地铁」）；
  手填 MU5138 HGH→TFU 30s 出卡；经 Web API 下发手填参数再跑两轮（CA1502 / 自动查询）同样出卡。
- 单测补 2 个：取消自动跳下一班、候选全取消报可操作错误。

### 素材：抠图后统一去黑边（defringe），春节卡黑弧修掉
- 病根：真机截图里卡片常常贴在**黑底**上（深色主题、锁屏、截图边），按几何重画 alpha 时
  卡片最外那一圈像素的 RGB 已经被黑底污染，而它们的 alpha 是 255 —— 所以卡片圆弧外缘
  会留一圈黑描边 / 黑抗锯齿。实测 `festival_chunjie.png` 顶边 `y=0` 整行平均亮度只有 20
  （不透明黑线），`y=1` 是 206 的暗边，`y=2` 才回到正常的 (255,123,105)。
- 修法：`tools/make_card_art.py` 新增 `defringe_rgba(art, band=2)` —— 先把 `alpha >= 250`
  的区域按 8 邻域腐蚀 `band` 次得到「干净核心区」，核心区外的像素用**由外向内的
  最近邻逐圈填充**（取 8 邻域已知像素均值）覆盖 RGB。**alpha 一个像素都不动**，
  所以不改卡片轮廓、不缩边、不糊字；band=2 既清掉最外黑线，又保住卡片自带 1~2px 亮描边。
- 挂点：`cutout_rgb()` 内嵌的 `render()` 末尾、`_render_boxed()` 末尾各接一次
  `return defringe_rgba(result)` —— 真机采集（`cutout_png(png, box=hit.box)`）和离线
  `--src/--box` 两条路都经过。
- 实测：`festival_chunjie.png` 顶边不透明暗像素从 1953 降到 782（剩下的全是卡面本体深色，
  不用管），白底 / 深底 + 8 倍放大对照：圆弧外黑边全消，卡面（灯笼 / 星星 / 文案）一像素未变。
- 顺带把春节那张**卡片库实拍**也修了：`festival_chunjie@1647125633004405.png` 原图不只是
  黑边，裁切框左右各带进约 18px、底部约 50px 的**蓝色壁纸**（alpha 全是 255，defringe 管不到）。
  用 color-key（暖色判据 `R > B + 12 且 R > 80`，再从四条边洪泛判背景）取出真实卡片形状 →
  紧框 `(17, 0, 492, 462)` → 居中补成正方 → 512 + 圆角 alpha → 再过一遍 defringe，得到干净的 253001B。

### 前端：沉浸页把「真机实拍」追加在素材后面，不再顶掉素材
- 用户反馈「一键运行到英语，沉浸页的 UI 图就被替换成英语了」。根因不在灯箱，在取图链：
  `web-src/src/actions/cards.ts` 的 `artFor()` 顺序是 `cardLangArts()[0] → shotOf() → cardArt()`，
  **没有多语言素材的卡（比如火车出发提醒）就走实拍优先**——上次跑什么语言截到什么图，
  缩略图和舞台卡就跟着变成那个语言。灯箱 `zoomGallery()` 更彻底：只返回 `cardLangArts()` 或
  `immersiveGallery()`，**根本没有实拍的位置**。
- 改法：实拍降级为**额外一格追加**。多语言卡 → 中 / 英 / 阿后面再 push 一张「真机实拍」；
  单图卡 → 「素材图」+「真机实拍」两张并列。永远不会用实拍顶掉任何一张素材。
  新增私有 `shotSlot()` 统一构造这一格（带 `shot: true`）。
  注意 `cardLangArts()` 返回的是 `LANG_ART` 里的**同一个数组**，必须先 `[...arr]` 拷一份再 push，
  否则会污染模块级常量、切几次灯箱副本越堆越多。
- 样式：`_cards.scss` 新增 `.lightbox .card-zoom-item.is-shot` —— 虚线描边 + 更暗的角标，
  一眼分得出「这不是随仓库走的素材图」。`CardZoom.vue` 两处的 `:class` 改成按 `a.shot` 判断：
  实拍那一格给 `is-shot`，其余仍走 `lang-<语种>`。
- 入库带语言：`card_gallery.record()` 新增 `lang: str = ""`（空串不写字段，老数据保持原样），
  `main.py` 的 `_confirm_impl` 入库前用 `locale_kit.locale_family(locale_switch.read_locale(dev))`
  读当前语言传进去。`/api/cards` 里新记录就带 `lang: "zh" | "en" | "ar"`，方便以后按语言取图。
- 火车卡补英文素材：`train_first_show` / `train_change` 从 `ART`（单图）迁到 `LANG_ART`（按语言整组）。
  `train_first_show` 现有中 / 英两张（英文版来自 2026-12-01 在 X6765 上跑英语那次自动入库的实拍，
  站名仍是中文——短信里本来就是中文站名）；`train_change` 目前**只有中文**：真机没跑过英文版，
  不硬编假图，只登记一条 zh（单条 LANG_ART 也有用：缩略图会锁死静态中文素材，不再被实拍顶掉）。
- 验收（headless Chrome 打 DOM）：火车出发提醒灯箱 3 格（中文 / English / 真机实拍）、
  火车改签 2 格（中文 / 真机实拍）、春节 2 格（素材图 / 真机实拍）、火车检票口 3 格（中 / 英 / 阿）
  回归正常；侧栏缩略图 `train_first_show` 已锁 `./cards/train_first_show_zh.png?w=96`。

### 提速：图片压缩卡第二次运行直接复用上一轮素材（不再删了重推）
- 病根：`_top_up_images()` 一进来就 `_clean_media_dir()`（`rm -rf /sdcard/DCIM/Camera/StorageSaving`），
  把上一轮造好的 500 张 / 约 9GB 素材全删掉，再 PIL 现造母本 → `adb push` → 逐张 `cp` →
  全卷 `scan_volume`，光补素材就 8~10 分钟。`/api/run-history` 里同一台机器
  `storage_saving_img` 三条成功记录 617s / 128s / 127s，差距正是「素材在不在设备上」。
- 改成**先量再决定**：`_top_up_images()` 先用 `_image_bytes()` 量 MediaStore 图片总量、
  用新增的 `_dir_image_stats()` 量上一轮残留张数/字节。残留已够目标 → 直接复用并
  `r.ok("直接复用上一轮留下的 N 张素材…")`；不够 → 只补差额，成品图编号从残留张数
  接着往后排（`_push_copy_script` 改成 `sh ss_gen.sh <n> <out0> <tpl0>`，母本与成品
  各一个起点），母本则 `rm -rf` 后重造另一套，避免新旧图字节相同被「重复文件清理」卡抢位。
  只有残留自己撑破「图片总量 < 总容量 10%」这道硬闸门才清掉重来。
- 坑：`rm -rf` 之后 MediaStore 里已删条目的 `_size` 还在，`_image_bytes()` 会虚高
  （实测删完仍报 0.09GB、`limit` 0.04GB 直接判超闸门），所以清理后必须补一次
  `_media_scan()`；同理，盘上有残留但 MediaStore 没收录时先补扫一次再判断。
- 实测（X6765）：残留够 → 2.3s 直接复用、旧图 md5 未变；残留不够（差 2 张）→ 17.6s
  只新拷 `img0002/0003`、旧的 `img0000/0001` 原样保留；闸门不足 → 清空后补扫、
  重新造 2 张出卡素材。
- 顺手补了个老缺口：`run()` 在 `_wait_card()` 认到卡之后**直接 `ok=True` 返回，从不调
  `r.confirm()`**，而 `main.py:_confirm_impl` 才是「截图 → 抠成透明圆角 → `card_gallery.record`」
  的执行者（它靠 `r.pre_hit` 短路入库）。所以这张卡一直是「报成功但卡片库里没有实拍图」，
  前端只能退回设计稿。现在照 `scenario_life_card.py:1186-1195` 的写法，认到卡后补一次
  `r.confirm()`；入库失败只记日志、不改判定（卡确实已经在桌面上认到了）。
  实测：整场 54s，`/api/cards` 里 `storage_saving_img` 从无到有（512×512 RGBA，159KB，
  「图片压缩 / 3.16 GB / 38.71 GB/256 GB」）。
- `README.md`「素材与水位怎么造」补了一条「上一轮留下的素材直接复用」的说明。

### 工具与素材：离线抠图、素材入库体检、锁屏截图不再被 10 秒息屏吃掉
- `tools/make_card_art.py` 新增离线模式：`--src <整屏截图> --box l,t,r,b --out <名字>`，
  不连手机、不跑场景，直接复用 `cutout_png(png, box=...)` 出 512×512 透明圆角 PNG，
  写进 `web-src/public/cards/`。整屏图必须给 `--box`——不给就只能靠 top-hat 认描边，
  会退化成「整屏缩成一张方图」；框不是正方的会提示产物短边补底色。
  README「卡片素材」章节补了用法。
- `card_gallery.record()` 增加尺寸体检：`max(w,h) > 1600` 或长短边比 `> 2` 的图
  直接不收（返回 `{}`，调用方按「没图」处理）。起因是抠图分支被跳过时，
  1208×2644 的锁屏整屏图被当成卡片素材入库、又拷进 `web-src/public/cards/`，
  前端 512 的坑里塞进全屏图，缩到 36px 什么也看不清。
- `scenario_satellite.py` / `scenario_festival.py`：`dev.stayon(True)` 从解锁之后
  提前到**亮屏之后、等 8 秒渲染之前**。锁屏界面的息屏阈值是 WindowManager 的
  10 秒覆盖值（`mUserActivityTimeoutOverrideFromWindowManager=10000`），
  `settings` 里的 `screen_off_timeout` 管不到它；而「等 8 秒渲染 + 截图约 2 秒」
  正好越过 10s，屏幕会在截图时自己灭掉，之后的上滑全落在灭屏状态、永远解不开锁。
- 5 张阿语 / 英文重要日卡面重新压缩（1.6~1.7 MB → 390~430 KB），
  `web/cards/` 与 `web/assets/` 构建产物同步轮换。
- `docs/festival_card_repro.md`：Ella 包名更正为 `com.transsion.aivoiceassistant`
  （旧文档写作 `com.transsion.ella`，实机上没有这个包）。
- `tools/test_calendar_navigation.py`：`device()` 给 `_ctl_gate` / `_ctl_sleep`
  显式返回 0.0 —— `_focus_or_close_shade` 的 deadline 会做
  `deadline += dev._ctl_gate()`，Mock 默认返回 Mock 会 TypeError。
- 验证：`python -m unittest discover -s tools -p 'test_*.py' -t .` 50 个测试全 OK。

### 修：点「导航卡片（高德通勤）」会去下载百度地图、并用百度包名发事件
- 根因在 `scenario_life_card.py` 的 `_ensure_installed()`：
  `cands = list(dict.fromkeys(prefer + list(info.get("alt_apps") or ())))`
  把 `alt_apps` 也拼进了「盘上有包就装」的候选表（beb6292 为音乐/视频卡加的），
  于是 `navi` 的 `alt_apps=("com.baidu.BaiduMap","com.tencent.map")`、
  `prefer` 为空时，第一步就去共享盘装百度地图，返回 `com.baidu.BaiduMap`
  并塞进 `AppSuggestEvent` 的 `app_list`。
- 但 10057（`AITIPS_COMMUTE_WIDGET_AMAP.json`）的 ability 9 白名单
  （`CONTAIN` + `extra.app_rank=10`）**只有 `com.autonavi.minimap`**；
  百度/腾讯各有自己的规则 10059 / 10062。所以这是双重错误：装错包，且必然
  过不了 ability 9、不出卡。
- 修法：`cands` 只由 `prefer` 构成（`cands = prefer`），`alt_apps` 退回它
  原本的语义——只在**已经装着**时复用（函数末尾那个循环），永不触发安装。
  同时把 `navi` 的 `alt_apps` 清空成 `()`：导航三张卡的白名单不通用。
  高德没装时走主包分支（`app_path = on_disk.get(app) or apk_share.find(app)`）
  按包名装高德，找不到就报错并把盘上能认出的包列出来。
- 影响面：音乐卡 / 视频卡的 `prefer` 优先选包行为不变（它们的 `prefer` 与
  `alt_apps` 本来就同组）；听书卡 `prefer` 为空，仍然一次盘扫描都不做。
- 验证：`tools/_tmp_verify_pick.py` 用假 dev / 假 `apk_share` 断言 ——
  高德没装且盘上三个包都在时只装 `com.autonavi.minimap`；只有百度包时报
  `UiError` 而不装百度；音乐卡仍能按 `prefer` 装网易云；听书卡扫描 0 次。
- ⚠️ 只改了后端 Python，**要重启 `python main.py` 才生效**。

### 提速：进日历遇到「新功能提醒」弹窗，从 85 秒缩到 10 秒
- 病根不是点击慢，而是**迟迟轮不到点**：旧 `_select_calendar_day` 用
  `dev.wait_nodes(timeout=8, settle=0.8, rid="dateTitle")` 循环 6 轮，弹窗整页盖住时
  每轮都干等到超时，直到某一轮超时后才 dump 并关弹窗（实测 84.75s 才关掉）。
- 新增 `scenario_birthday._dismiss_popup_fast(dev, r, nodes)`：在**已有控件树**上找
  `btn_negative` → `btn_positive` → 文案兜底（且必须 `_in_dialog()` 为真，页面横幅不点），
  点完不再 dump。判定规则与 `_dismiss_popups` 完全一致，只是少一次收尾 dump。
- `_select_calendar_day` 的等待循环改成**每轮只 dump 一次、先试弹窗**，命中就
  `time.sleep(1.0); continue`（实测 0.5s 时弹窗还在树里，等 1s 一次 dump 就能拿到干净页）。
- `launch_calendar(dev, timeout=10.0, check_timetable=True)` 新增 `check_timetable` 参数；
  选日期路径传 `False`，省掉一次约 2 秒的课表探测 dump。
- 实测（X6765 / X6766）：有弹窗 84.75s → 10.6s / 12.28s；无弹窗 9.1s → 7.0s / 7.91s。
  整场 `show_day` 回归 step2「打开日历并选中 12月21日」ms=6921。
- 复现弹窗：`pm clear com.transsion.calendar` 重置引导开关（不删日历事件），冷启动必弹
  17 节点弹窗树（texts 含「新功能提醒」「支持下拉切换到详细月视图，快来体验吧！」「确定」，
  有 `btn_positive`、无 `dateTitle`）。
- 覆盖面：`ensure_calendar_ready` / `_select_calendar_day` 是四条重要日出卡路径
  （策划案 / 祝福 / 节日 / 极速 fixture）公用的入口，改一处即全部生效。

### 重要日卡片：Ella 被禁用导致桌面卡不出，场景入口自动自愈
- 根因：重要日规则（如 `BIRTHDAY_D3` / rule_id=10047）的 ability13 只校验
  “ella app installed”——被 `pm disable-user` 的包 installed 仍为 true，规则照样放行；
  但运行时 brain 的 `EllaSceneDetectHelper` 去查
  `com.transsion.aivoiceassistant.SceneDetectProvider` 拿到 `Unknown authority`，
  `ImportantDayIntent` 的 `intentMatch` 恒为 false，**锁屏卡正常、桌面智慧建议槽位一直空**。
- 新增 `scenario_birthday.ensure_ella_enabled(dev, r)`：`pm enable --user 0
  com.transsion.aivoiceassistant` 幂等启用，判据用 `dumpsys package` 的 `enabled=1`
  （非 root 机型命令会抛 `SecurityException` 但仍返回 0，看 stdout 会误判）。
- 接入四处 run 入口：`scenario_birthday.py`、`scenario_greeting.py`（含极速通道）、
  `scenario_festival.py`、`scenario_satellite.py`。**不能只放 `_prepare`**——
  极速模式会跳过 `_prepare`。
- 实测（X6765 / root）：`pm disable-user` 后 `enabled=3` → 调 helper → 回到 `enabled=1`；
  整场 `sb.run()` 也验证了入口自愈生效。非 root 机型只会记一条警告（`SecurityException`
  被吞），失败路径（包不存在）同样只记警告并返回 false，不中断场景。

### 出行线（火车 / 航班 / 接驳 / 行李转盘）改走真实链路，默认不再直投
- 新增 `trip_environment.py`：统一判定“要不要测试环境”（`train_*` / `flight_*` /
  `airport_security` / `baggage_carousel` / `transfer_ride`），在 root 机上自动
  `setprop persist.sys.fans.support=1`，不再要求出厂 FANS ROM；同时校验设备默认网络与
  测试域名解析——电脑能查不代表手机能查，Wi-Fi 亮着但没连时 `TrainChinaUtils` 会立刻
  `fetchTrainStatus:onError`。
- 新增 `sms_mock.py`：复现 SmsMock.exe 内嵌的 `send-sms.ps1`（UTF-8 无 BOM 临时脚本
  推到手机，按设备时间 `content insert` 写 `content://sms/inbox`，带
  `date_sent/read/seen/type/restricted=0`）。只删本轮临时脚本，不清用户短信收件箱；
  要求 adb 已 root，未 root 直接给可读报错，不静默降级。
- 新增 `scenario_train_sms.py`：火车首次展示 / 改签 / 接驳 / 常态检票口统一入口，
  `POST /api/train/status` 查真实车次，按 fans 选发件人（12306 / 10690300）。
- 新增 `scenario_train_gate_api.py`、`scenario_flight_api.py`、`flight_state.py`：
  检票口变更与航班值机 / 延误 / 行李转盘改由测试接口准备 PUSH 与计划态，`finally` 里
  原样恢复服务端字段并回读；航班行程只从 MMKV 有效区读最后一条 `flight_trips`
  （`decode_trips` 解 varint，不把过期尾部当当前状态）。
- `scenario_flight.py` 重写（357 行）：`mode` 只保留 `sms` / `mock`，旧 `auto` 一律按
  `sms` 执行；参数换成航班号、航线、值机柜台、出发 / 到达时刻、出发日期，
  `lead_hours` 仅 6 / 24；延误卡改按**预计**起飞时间跨节点。
- `scenario_baggage_carousel.py` 从“仅直投”改成短信链路：到达前 1 分钟写短信等
  `source=PUSH`，再把服务端改成“到达”并回读，调到到达后 6 分钟等原生转盘卡。
- `transfer_apps.py` 新增 `ensure_real()`：真实链路上两个打车 App 都没装时自动装
  滴滴（76MB 单 APK，比 388MB 的支付宝 XAPK 快一个量级）。
- `main.py` 从火车 / 航班相关场景的参数表里统一摘掉 `trigger_no` / `auto_retry` /
  `day_offset`：这些卡由系统时间与短信新鲜期决定触发点，不再“顺延几天测第几次”。

### 频控保护：火车 / 航班短信运行不动系统时间与缓存
- `main.py` 新增 `_preserve_trip`：`preserves_sms_frequency()` 为真的运行强制
  `trigger_no=1`、`auto_retry=False`、不给频控顺延，并叠加 `no_cache_clear`；
  失败时保留原状态直接报错，**不回退直投、不清缓存、不刷新桌面、不换航班 / 车次**。
- 前端 `actions/oobe.ts` 新增 `tripRequiresRoot()`：设备 `is_root=false` 时这些场景
  直接置灰并提示“需要 root 手机”，不再等运行到一半才失败。

### 异常天气卡片：18 种天气代码 × 白天 / 夜空两套卡面（新场景）
- 新增 `scenario_abnormal_weather.py` 与 `main.py` 场景 `abnormal_weather`（分组
  `路况天气`）：读测试天气 App（.035 补丁版，接口已指向本机反代）的 72 小时预报，
  把所选天气码写进预报的前两个小时，再刷新天气、通知规则引擎、等桌面卡片
  （规则 10008，关键词“未来 1 小时内预计有”）。
- 前置：`python tools/local_weather_mock.py --port 8899 --tls` 加
  `adb reverse tcp:8899 tcp:8899`；配套 `tools/patch_weather_apk.py`（改 dex 常量，
  替换地址必须等长 40 字节且以 `/` 结尾）、`tools/make_mock_cert.py`、
  `tools/collect_abnormal_weather.py`。
- 卡面 36 张（18 码 × 白天 / 夜空），前端图库按 `group` 分段；日夜皮肤靠调系统时间
  切换，`tools/collect_apifox_weather.py` 抓 18 种云图素材。实测 5/5 成功、单次约 25 秒。

### 卡片数据页：运行记录落盘后端 + 六组统计图
- 新增 `run_history.py`：`state_path("run_history.json")` 原子写 + 线程锁合并，最多留
  800 条；后端新增 `GET/POST /api/run-history`，场景结束时在 `finally` 里
  `record_run(serial, snapshot, SCENARIOS)` 落盘，切台或断线都不丢记录。
- `DismissPage.vue` 改名 `CardInsightsPage`（DockBar 文字“消失”→“卡片”），引入
  ECharts（`echarts ^6.1.0`，按需 Bar / Line / Pie + CanvasRenderer）：7 / 30 天、
  分类 / 触发方式 / 结果 / 搜索筛选，成功率与活跃天数、使用趋势（次数 / 成功率）、
  卡片表现 TOP8、触发方式环形图、平均耗时、失败排名、24 小时活跃度、最近记录导出与
  分批查看更多；趋势时间轴支持缩放、日期输入与快捷范围，拖动期间延后重绘。
- 新增 `actions/analytics.ts`：旧 localStorage 记录一次性迁移到后端（成功才删本地），
  运行中每 5 秒节流重拉。

### 前端：玻璃材质统一、四套主题换色、指针倾斜节流
- 新增 `_glass-finish.scss` 并由 `main.scss` 引入：统一 `--radius-xl`（30px）一族的圆角，
  以及 `--glass-edge` / `--glass-rim` / `--glass-inner` / `--glass-surface`（`color-mix` 58%）
  / `--glass-overlay`（86%）一套玻璃材质，浅色主题单独覆盖。
- `_tokens.scss` 把 rose / mint / violet / midnight 四个主题的 `--jade` 系改成互不撞色
  的配色（`#7fe0c4` 薄荷绿 / `#b6a8ff` 紫 / `#a8f0b8` 浅绿）。
- `App.vue`：指针 hover 改 `requestAnimationFrame` 节流，`prefers-reduced-motion` 下
  关掉倾斜与涟漪，拖拽 / 回弹期间不倾斜，涟漪加 900ms 兜底移除（`.dock-btn` /
  `.stage-icbtn` 也纳入）。
- `_dismiss.scss` 从 570 行重写为 187 行的卡片数据页样式；`SelectMenu.vue` 用 canvas
  量最长选项宽度，修“B · 剩余 20%~50%”被折行；`CardZoom.vue` 支持按 `group` 分段。

### 稳定性：dump 熔断、礼拜模式改 logcat、Windows 端口独占
- `phone_ctl.py`：`uiautomator dump` 连续失败 2 次进入 25 秒熔断（再调直接抛可读的
  “控件树读取已熔断”），单次改单轮 + 2.5 秒轮询、总预算 6 秒——LK7k 上连续 3~4 次
  dump 会把 adbd 打崩、整机从 adb 掉线，旧实现一次识别能耗掉 100 秒以上。
- `scenario_worship_mode.py`：礼拜时刻识别主路径从控件树改成 logcat
  （`MuslimAlarmFragment: alarmTime`，一次 0.64 秒，对一次 dump 的 4~6 秒），另用
  `settings get global zen_mode == 0` 快速反证礼拜模式已关闭；最多 2 轮。
- `scenario_birthday.py`：新增 `_calendar_detail()` 判详情页（`btn_more` 且无
  `qv_title`，或标题含“事件详情”等三语），焦点离开日历时重新拉起日历而不是盲按返回，
  修“从日程详情返回后日期越选越乱”。
- `main.py`：Windows 上 `Server.allow_reuse_address = False` 并在 `server_bind` 设
  `SO_EXCLUSIVEADDRUSE`，避免两个实例同时监听同一端口。

### 其它
- `scenario_life_card.py`：一键导航卡从 5 张扩到 7 张，新增腾讯地图（10062）与百度地图
  （10059），与高德同一时间窗（工作日 07:00-10:00 / 17:00-19:00、前台满 30 分钟），
  关键词含品牌词与阿语；新增卡面 `one_tap_navigation_{tencent,baidu}_zh.png`。
- `scenario_train_gate.py` / `scenario_train_transfer.py` / `scenario_train_card.py`
  补 `train_no` / `train_station` / `travel_date` 等参数并透传；`train_change_zh`、
  `train_first_show_zh` 两张卡面重新导出，`web/` 构建产物同步轮换。
- `.gitignore` 增加 `web-src/.vitetmp/`、`web-src/.tmp-build/`（把 TMP / TEMP 指到
  仓库内，绕开 `%TEMP%` 被拒导致 esbuild 清理失败）。
- 新增 7 个单测：`tools/test_flight_api.py`、`test_flight_state.py`、`test_run_history.py`、
  `test_sms_mock.py`、`test_train_gate_api.py`、`test_trip_frequency.py`、
  `test_calendar_navigation.py`（`python -m unittest` 直接跑）；`AGENTS.md` 场景数 29 → 37。
- 文档：`README.md` 新增“异常天气卡片”“视频/图片省存储卡片”两章、检票口变更的接口
  自动流程、dump 熔断与 logcat 优先的实测记录；新增
  `docs/abnormal-weather-adb-audit.md` 与三张卡面接触表。

### 视频/图片省存储卡片：PhoneMaster 低存储「图片压缩」卡（新场景）
- 新增 `scenario_storage_saving.py`：PhoneMaster 自己发的卡（`serviceId=00211`、
  `intentId=transsion.intent.aitips.AITIPS_STORAGE`、卡名 `Aitips_Storage`），走**真实链路**，
  不直投。链路是「灭屏 → `ClientTaskService run task=ur.i` → `GlobalScanManager` 跑
  `IMAGE_COMPRESS` → 结果写 sp → 解锁回桌面由 launcher 从 TACS 拉卡」。
  实测发卡发生在解锁后 9 秒 ~ 2 分钟，和「锁屏满 2 分钟」没有必然关系。
- 三档按**可用占比**（`n6.b()/n6.g()`，分母把 /data 总量向上取整到 2 的幂 GB，
  本机 99.4G → 128G）分 A >50% / B 20%~50% / C <20%，三档实测均出卡。
- 素材：PC 端 PIL 现造 **N 张互不相同**的 19MB 随机噪声 JPEG → 推到 `/data/local/tmp/ss_src/`
  → 设备端逐张 `cp` 到自建目录 `/sdcard/DCIM/Camera/StorageSaving/` → `content call ... scan_volume` 入库。
  **每张必须不一样**：同一张母本 cp 出 N 份会被重复文件扫描器聚成「重复文件清理 9.50 GB」卡，
  抢在图片压缩分支之前命中（本轮踩过，businessDataLen=739）。
  水位靠 `/data/local/tmp/ss_f*.bin` 的 1G 填充块增删。**填充块必须放 /data/local/tmp**：
  放 /sdcard 会被 LARGE_FILE / 重复文件扫描器抢先命中，发出「大文件清理」「重复文件清理」卡。
- 三条硬约束已写进模块注释：图片总量 < 总容量 10%（否则不发卡，128G 机可压缩量上限约 4.2G，
  规格里 B 档「>5GB」在这台机器上物理不可达——**256G 机上限约 8.4G，够得着 5G 档**）；
  单张图片 <50MB（否则被大文件扫描器抢）；视频压缩卡 `type="24"`
  产品侧写死 `return null`，本场景只做图片分支并在 `result.media` 里如实回报。
  > 后两条 2026-12-02 各被推翻一次：视频卡其实能发（见同日「视频省存储卡片做出来了」），
  > 目标可压缩量也改成了按容量档位自适应（见同日「图片省存储卡：目标量按容量档位自适应」）。
- 找卡：智慧建议是竖向轮播，天气卡（`mPriority:690000`）优先级高于存储卡（`180000`），
  只 dump 当前屏会一直判「没出卡」。改用 `card_probe.find_card_fast(..., flips=3)`
  在卡位里竖滑 2~3 张（实测第 3 屏才翻到）。
- `main.py`：新增场景 `storage_saving`（分组 `存储清理`，参数 band/hour/wait_sec/scan_sec/reset_freq）；
  `freq_control.py` 登记 ("day", 1, 2)（同档 3 天、换档 7 天频控，顺延一天即可重试）。
- 卡片上方那一行改成「存储档位」：新增通用的 **`inline: true` 参数标记**（`main.py` 的
  `band` 声明它，前端 `inlineTopOf()` 先找带标记的 `select`，找不到才退回 `trigger_no`；
  `isInlineParam()` 同时认键名和标记，`ParamsPop.vue` 据此不重复渲染）。省存储卡同时从参数表里
  摘掉 `trigger_no`——它的频控是 PhoneMaster 自己的 sp（同档 3 天 / 换档 7 天），场景默认
  `pm clear` 已复位，跟「顺延设备日期测第几次」无关；`auto_retry` 保留（卡慢且常被天气卡挤掉），
  摘掉的只是前端展示，`_allowed_params` 照旧放行。
- `README.md`：新增「视频/图片省存储卡片」整章，记三档闸门、素材与水位的造法，
  以及 `startFinish2` 的下标不能用来推 type 这个坑。

### 省存储卡拆成「图片 / 视频」两条场景，视频那条标未完成
- 原单场景 `storage_saving` 拆成 `storage_saving_img`（图片省存储卡片，模块仍是
  `scenario_storage_saving.py`，参数、频控 `("day", 1, 2)`、inline 的「存储档位」全部照旧）
  和 `storage_saving_video`（视频省存储卡片）。
- 新增 `scenario_storage_saving_video.py`：**占位模块**，`run()` 直接抛 `UiError` 讲清原因。
  > ⚠️ 下面这条「产品侧写死」的结论 **2026-12-02 已推翻**（是尾段指令读反了，视频卡能发），
  > 见本文件顶部的「视频省存储卡片做出来了」。
  视频卡发不出来是产品侧写死的 —— `lowstorage/j;->l()` 的 compress 分支尾段比完 `type="23"`
  又比 `"24"`，命中就 `return-object v17`（null），根本走不到 `u;->l(...)`；扫描侧
  `ns/b0` 还要求真实可解码的视频容器（fallocate 的假 mp4、screenrecord 的小视频都过不了，
  实测 `VIDEO_COMPRESS` 2 毫秒 FINISHED）。
- 新增通用场景字段 **`wip_note`**（`main.py` 的 `_scenarios_json()` 透传）：表示「功能本身
  还没做出来」，和 `unsupported_note`（「这台机型跑不了」）分开。前端据此在舞台卡上渲染
  `.stage-wip` 中性灰虚线说明块、目录里打 `.card-wip` / `.catnav-wip`、「最近使用」条打
  `.recentbar-wip`「未完成」小标并变灰，
  运行按钮文案改「未完成」并禁用；`onRun()` / `HeroPanel.onRun()` / Ctrl+Enter 三个入口都拦。
  配色刻意用 `--ink-3` 而不是 `--amber`：后者在 6 套主题里是粉/薄荷/紫/青，会被读成强调色。
- 图片卡上了前端素材图：C 档真机实拍按卡片本体 486×486 紧框 `(639,576)-(1125,1062)` 裁成
  512×512 透明圆角，存 `web-src/public/cards/storage_saving_img.png`，并登记进
  `lib/cardArt.ts` 的 `ART`（场景目录缩略图 / 舞台卡 / 卡片面板都走这张）。
- `freq_control.py` 只登记 `storage_saving_img`；视频那条没实现，不需要自动重试。
- `README.md`：存储那张整章改成「图片/视频省存储卡片」，补「视频卡为什么发不出来」一节、
  `wip_note` 与 `unsupported_note` 的区别，文件表加 `scenario_storage_saving_video.py`。

## 2026-11-23

### 通用音乐卡：按包名选 App + 共享盘自动装包（修「选了网易云却跳 YouTube Music」）
- 新增 `apk_share.py`：在共享盘按**包名**（不是文件名）解析安装包——标准库解 AXML 读
  AndroidManifest 的 package，XAPK 读 manifest.json；带扫描缓存、ABI/分包排序、
  本地 `apks/` 手工包兜底。共享盘文件名与包名毫无关系（yango_full / Didi_8.0.20_arm64），
  写死路径必错，故按包名扫描。
- `scenario_life_card.py`：`_ensure_installed` 重写——选了 App 但没装时去共享盘找包装上
  （APK / XAPK 真装，XAPK 走 install-multiple）；自动模式改为「已装 prefer → 盘上有包的
  prefer 就装 → 已装 info[app] → alt_apps」，不再静默退回 YouTube Music。
  修的问题根因：卡片点击跳的是触发时 app_list 里的包名，旧顺序永远退回
  YouTube Music（国内机恰好装着）。
- `main.py`：音乐卡新增 pkg 参数（下拉五选一：自动（优先网易云）/ 网易云 / 酷狗 / 酷我 /
  YouTube Music；com.tencent.qqmusic 不在 10043 白名单，走 10044 故不列入）。
- `card_inject.py`：`build_payload` / `inject` 支持 actions（businessData.actions.cardClick），
  mock 直投也能保住「点卡片跳目标 App」（否则回落到 TPK 写死的 boomplayer）。
- `README.md`：补 apk_share 机制、AXML 解析的两个坑、「点开跳哪个 App 由触发时
  app_list 决定，不是 TPK 里写的」等结论。

### 火车出行卡：通用版六种 UI 形态 + has-cache 死局自愈
- 新增 `scenario_train_variant.py`：同一张通用火车卡（serviceId 36092）的六个 TPK page
  （index / 2info / 3word / depart_time / gate / seat），宿主按 cardData.pageId 取页。
- `scenario_train_card.py`：修「TRAIN_SET 残留同车次、旧行程发车时间还在未来」的
  has cache 死局（checkTrain 的过期清理永远不成立）——自动删短信 + 推 400 天清理 + 重发。
- 新增 `tools/check_train_deadlock.py`：上述死局的回归脚本（打桩制造死局后验证自愈）。
- 新增卡面 `train_ui_*.png` 六张（zh）。

### 接驳建议卡：按已装 App 选页（打车 / 公交地铁按钮）
- 新增 `transfer_apps.py`：按滴滴、支付宝安装状态决定走哪个 page（都装 → index、
  只装滴滴 → index_taxi_only、只装支付宝 → index_transit_only；都没装卡不出现），
  支持从共享盘装/卸。依据 TransferRideIntent.resolvePageId() 反编译结论。
- 新增 `scenario_transfer_variant.py`：40503 三套 page 的形态说明与校验。
- 新增卡面 `transfer_ride_taxi_only_zh` / `transfer_ride_transit_only_zh`。

### 其它场景与基建
- `scenario_power_outage.py`：时区/时间补救与 mock 流程增强；`scenario_battery.py`
  触发与找卡流程增强；`scenario_courier.py` 取件码卡注入与自愈流程调整；
  `scenario_airport_security.py` 补 ability 13（AppInstallCheck）不过时的提示。
- `phone_ctl.py`：adb 传输层掉线识别统一进 _TRANSPORT_DOWN_RE（WinError 1005x /
  中文报错），避免 USB 抖动被误判成缺包/无通道。
- `fast_clock.py` / `locale_switch.py` / `freq_control.py` / `card_probe.py`：
  时钟快拨、语言切换、频率控制与卡面识别小步增强。
- 新增 `AGENTS.md`：仓库协作约定（_*.py 是临时噪音、grep 限定路径等）。

### 前端（web-src / web）
- 参数类型新增 select（types/api.ts、actions/params.ts）：音乐卡出卡时可下拉选音乐 App。
- DevicePanel / ModalRetry / oobe / api / cardArt：设备面板、重试弹窗、OOBE 流程与
  卡面绘制增强。
- 新增阿拉伯语跨城卡面 `cross_city_*_ar` 三张；web/ 构建产物同步更新。
