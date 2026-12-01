# 更新日志

## 2026-12-01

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
- 三条硬约束已写进模块注释：图片总量 < 总容量 10%（否则不发卡，本机可压缩量上限约 4.2G，
  规格里 B 档「>5GB」物理不可达）；单张图片 <50MB（否则被大文件扫描器抢）；视频压缩卡
  `type="24"` 产品侧写死 `return null`，本场景只做图片分支并在 `result.media` 里如实回报。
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
