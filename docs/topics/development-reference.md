# 开发参考：依赖、文件、性能与注意事项

## 依赖

- Python 3.12（仅此一项需要已安装）
- adbutils、Pillow（`pip install adbutils pillow`，本机已装）
- **adb 本体**（`adb` 可执行文件，不在 pip 里）：
  macOS `brew install --cask android-platform-tools`，装完在 `/opt/homebrew/bin/adb`。
  Homebrew Python 受 PEP 668 保护，pip 要加 `--user --break-system-packages`
  （或直接用 conda 的解释器）。
- 手机：开发者选项 → USB 调试开启，插线后在弹窗点「允许」

零 pip 新装；uiautomator2 因 Android 17 兼容问题未使用，
控件定位走平台自带 `uiautomator dump`。

### adb daemon 必须由宿主机起（不要让它落在沙箱里）

`adb` 客户端连不上 5037 时会**自己拉一个 daemon**。如果这个客户端跑在
Codex / 其它 seatbelt 沙箱里，拉起的那份 daemon 有两个后果：

1. 它拿不到 USB（IOKit 被 seatbelt 挡：`usb_osx.cpp:168 Unable to create an
   interface plug-in`），`adb devices` 是空列表；
2. 它却占住了 `127.0.0.1:5037`，于是**宿主机上的 adb 也变成空列表**。

也就是说「USB 访问不了」往往不是 USB 的问题，而是有人把 daemon 起在了错误的上下文里。
本机用 LaunchAgent 把 daemon 钉在宿主侧（`~/Library/LaunchAgents/com.kulolo.adb-daemon.plist`，
`adb -L tcp:5037 nodaemon server`，KeepAlive 崩溃自愈）：

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.kulolo.adb-daemon.plist  # 装载
launchctl bootout   gui/$(id -u)/com.kulolo.adb-daemon                              # 卸载
launchctl list | grep kulolo                                                        # 看状态
```

daemon 已经在跑时，沙箱里的 `adb start-server` 是空操作，不会再抢走 5037。
`runtime_paths.find_adb()` 另外补了 `/opt/homebrew/bin/adb`、`/usr/local/bin/adb`
的硬编码回退——GUI 从 Finder 启动、或沙箱把 PATH 精简成 `/usr/bin:/bin` 时，
`shutil.which("adb")` 是 `None`，不补这一步会表现为「检测不到设备」。

**只想用不改前端的话，不需要 Node**：`web/` 里已经是构建好的产物，
`python main.py` 直接打开就能用。只有改前端界面时才需要 Node 20+：

```bash
cd web-src
npm install       # 首次
npm run build     # 类型检查（vue-tsc）+ 打包，产物直接写进 ../web/
npm run dev       # 可选：热更新调试，5273 端口，/api 自动代理到 8765
```

前端技术栈：Vue 3 + TypeScript + SCSS + Vite。样式由原来的单个
`style.css`（2600+ 行）拆成 `web-src/src/styles/` 下的 17 个 partial，
视觉与原版逐像素一致；逻辑按职责拆到 `src/actions/`（目录、运行、设备、
截图、主题、会话）与 `src/stores/core.ts`（唯一一份响应式状态）。

## 文件

| 文件 | 职责 |
|---|---|
| `phone_ctl.py` | 设备控制层：dump 解析、控件查找、点击/滑动/滚轮闭环、桌面首页判定与回首页、清原子化服务 |
| `fast_clock.py` | 极速系统时间：`cmd alarm set-time`，带权限探测、校验和旧界面回退 |
| `fixtures.py` | fixture 事件登记 / 更新；`fixtures.json` 按设备串号保存 |
| `scenario_birthday.py` | 策划案场景 + fixture 快路径 + 可复用动作库（唤屏/选日期/建生日/改系统时间/息屏解锁） |
| `scenario_greeting.py` | 祝福卡片场景：fixture 快路径 + 旧流程兼容，`PHONE_REMOTE_LEGACY=1` 可切回旧查找/复用逻辑 |
| `scenario_alarm.py` | 起床闹钟延迟：先断网 + 预热默认 0（可调 10~30）+ SET_ALARM 每日闹钟 + 周三 23:33 起做一次息屏/亮屏/解锁转换再保持解锁亮屏活跃到 23:40:30 等卡片（规则按 [23:30,23:40) 窗口的 screen/screenLock 感知记录判定，窗口内必须发生过真实屏幕转换）；支持 Mock 触发 |
| `scenario_alarm_prompt.py` | 提前打开提示：先断网 + 关闭每天 04:05 闹钟 + 周日 19:09 桌面等待；支持 Mock 触发 |
| `scenario_alarm_close.py` | 提前关闭提示：先断网 + 保持每天 04:05 闹钟开启 + 周五 19:09 桌面等待；支持 Mock 触发 |
| `scenario_atomic_mock.py` | Mock 触发：装 TransAtomicBrain → 点 mock 按钮 → 回桌面出卡（不改时间、不建闹钟） |
| `scenario_app_suggest.py` | 生活服务：一键打车（Yango）/ 一键点餐（foodpanda）；共享路径装包，XAPK 自动拆包 install-multiple |
| `scenario_satellite.py` | 玩机技巧：卫星通话卡片，支持检查 + 清原子化模拟器 + 断网重连 + 3 天 09:59:30 等 10:00（真实链路卡 ability 15/17，卡面靠直投采集） |
| `scenario_summary_report.py` | 体验报告：月度总结（下月第二个周一 08:59）/ 年度总结（当年 12-25 08:59） |
| `scenario_cross_region.py` | 位置感知：跨国 / 跨城卡片（LocationEvent 直发，或上海→新德里定位切换） |
| `scenario_power_outage.py` | 停电建议：停电预警卡片。**主路 `mode=mock`（默认）** 用 `card_inject` 直投 `AITIPS_Power_outage`（TPK 64379），不需要 root / 联网 / KPLC 公告；`mode=real` 才是原来的 root 链路（注入内罗毕常住区 → 清原子化 → 目标日 11:49 → 息屏 60s → 解锁出卡），`mode=auto` 先真链路失败后兜底直投 |
| `scenario_power_saving.py` | 停电建议：停电省电提醒卡片。**主路 `mode=mock`（默认）** 用 `card_inject` 直投 TPK 64379 的 `pages/index_v2.json`（`cardData.pageId` 换页），不需要 root / KPLC 公告 / 改时区 / mock 电量；`mode=real` 才是原来的 root 链路（mock 电量 30% + KPLC 查公告 → 时间 12:30 → 息屏 10s → 解锁出卡） |
| `scenario_power_restore.py` | 停电建议：停电恢复卡片。**主路 `mode=mock`（默认）** 直投 TPK 64379 的 `pages/index_v3.json`，不需要 root；`mode=real` 才是原链路（先清电池 mock 避免 conflict_group 抢卡 → KPLC 查公告 → 时间 16:30 → 息屏 10s → 解锁出卡）。**英文标题必须 `Power restoration`**，`Power restored` 会被 TPK 截断成 `Power restore…` 导致识别不上 |
| `scenario_smart_traffic.py` | 路况天气：智能路况卡片。**只走真实链路**：自动选包 + 天气 App + 12 点前 + 模拟天气 + 1 分钟后重复闹钟上滑关闭，不打开调试页（直投 `direct` 与调试页 `mock` 触发方式已删除） |
| `scenario_abnormal_weather.py` | 路况天气：异常天气卡片 18 种（规则 10008）。**走本机反代**：天气 App `.035` 补丁包把 Retrofit Base URL 指向 `https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/`，`tools/local_weather_mock.py --tls` 改写 `/weather/hours` 前两条与 `/v2/realtime` 的 `timeZ`，再刷新天气 → 发 `WeatherTipsEvent` → 识别桌面「未来 1 小时内预计有 X。」卡片。采集脚本 `tools/collect_apifox_weather.py --variant {day,night}`；产物 `web-src/public/cards/abnormal_weather_<code>_{day,night}_zh.png`（白天/夜空两套，靠设备时钟切换皮肤；每次运行自动同步时钟偏移与定位权限）。详见 `docs/abnormal-weather-adb-audit.md` |
| `scenario_personal_knowledge.py` | 隐私合规：个人知识库授权卡片（蓝色底图，规则 10061）。DemoHost 云端配置 → 清原子服务重置 6 次额度 → 关闭个人知识库服务 → 拨到关闭后第 1/4/6/36/72/108 天 12:35 → 息屏亮屏解锁出卡；判定用多帧蓝色占比 + logcat 派发，不按控件树文字 |
| `scenario_privacy_common.py` | 隐私合规三卡的共享执行骨架（`stage_offsets` + `run_stages`）。真实通道（默认 `mode=real`）：拨到目标节点傍晚 → 执行动作 → 读 logcat 判定真实派发，没派发就换下一天再试（默认连续 3 天），额度耗尽（ability 15 / 本机 3 次用完）直接报「额度已用完，请重置手机」，**真实通道不直投**；`mode=mock` 只把同 intentId 的 TPK 直投进 TACS，不拨时间、不吃额度 |
| `scenario_app_lock.py` | 隐私合规：开启应用锁提醒（规则 28773，`AITIPS_Application_Lock`）。启动白名单金融应用 `com.wave.personal` 产生 `AppForegroundEvent … APP_LOCK_STATE` 触发规则；默认只走真实链路，直投仅作显式选项 |
| `scenario_dual_system.py` | 隐私合规：开启双系统提醒（规则 10222，`AITIPS_DUAL_SYSTEM`）。打开 xhide / vault（`com.xui.xhide/.SecBoxActivity`）产生 `XHIDE_STATE` 触发规则；首次使用要求设密码时需先在手机上初始化，场景不代设；默认只走真实链路 |
| `scenario_anti_peek_notice.py` | 隐私合规：建议开启防窥通知（规则 28774，`AITIPS_Anti_Peeping_notice`）。按「第 1 / 2 / 3 次」节点触发，后续优先按首次后 7 天 / 30 天；缺前序记录时先验证前序并点掉上一张卡，遇周末顺延工作日；进度按 Android ID 落盘区分设备 |
| `card_inject.py` | 智慧建议卡片的公共直投通道：`am start-service` 把 `MockIntentEvent` 灌给 MOCK 入口（`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId` 取 APK 预置 TPK 渲染成卡 —— 绕开规则引擎与感知器。入口组件**运行时探测**：`resolve_channel()` 先看 atomicbrain 的 `.debug.DebugService`（老固件），没有就改走 DemoHost `com.example.tpk.client/.RuleMockService`，缺包时 `ensure_demo_host()` 自动从共享盘安装文件名含 `demohost`（忽略大小写）、扩展名为 `.apk` 且修改时间最新的安装包，安装前校验文件完整性和包名，两个入口都没有才报错。含 `device_lang` / `inject` / `dispatch_ok` / `dispatch_error` / `clear_atomic` / `find_card_by_swipe`（小部件里竖滑翻轮播）/ `wait_card`；所有走直投的场景共用这套通道 |
| `scenario_courier.py` | 出行&快递服务：快递服务卡片。**主路**把 `MockIntentEvent` 直投 MOCK 入口（组件由 `card_inject.resolve_channel` 挑，`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId=03074` 加载 APK 预置 TPK 渲染成卡，绕开短信与规则引擎；**备路**保留用户口径的「插短信 → 17:58 息屏 2 分钟 → 解锁」，当前固件下几乎不出卡（`onBusEvent` 守卫 + 云端未下发 TPK），只作尽力尝试。`mode=auto` 先备路后主路兜底 |
| `scenario_flight.py` | 出行&快递服务：航班出行卡片（`serviceId=65376`）。**主路** mock 直投，三语言各实测出卡；**备路**保留用户口径的「发航班短信 → 起飞前 24h/6h 前 1 分钟 → 息屏 1 分钟 → 解锁」，真实链路在 `rule/engine/flight/FlightManager.isEnabled()` 里被 `IS_FANS_ROM`（属性 `persist.sys.fans.support=1`）门控，现在由 `trip_environment.ensure_fans_pipeline()` 在 root 机上自动 setprop 打开（不要求出厂 FANS 版），补不上才报错。`mode=auto` 先真实后直投 |
| `scenario_aviation_common.py` | 航空三张附属卡（易安检 / 行李转盘 / 接驳建议）的公共直投骨架：`run_card`（投卡 + 滑轮播找卡）、`run_generic`（统一 `run()`）、`reset_tpk_registry`（`pm clear com.transsion.atomiccore` 重建 TPK 注册表）。某张卡直投后报 `filter by service not found` 时，用 `reset_tpk_registry` 即可 —— 设备 Room 库只登记 133 条 TPK，APK `assets/prebuild_tpk` 有 156 条，clear 之后 `prebuildTpkToDownloadInfo` 会重新导入 |
| `scenario_airport_security.py` | 出行&快递服务：易安检预约卡片（`serviceId=01468`）。mock 直投 `AITIPS_Airport_Security`。真实规则 `rule_id=10099` 里带 `app installed check ability`（`values=["com.eg.android.AlipayGphone"]`），所以真实链路**必须装了支付宝**才出卡 —— 这就是「下了支付宝才出易安检」的代码级出处；直投不经过规则引擎，没装支付宝也能出。卡片 `onClickCard` / `onClickReserve` 都是 `alipays://` deeplink，没装支付宝点了没反应。`trigger_app` 参数（`resolve_alipay`）可自动装/卸支付宝 |
| `scenario_transfer_variant.py` | 出行&快递服务：接驳建议卡的 UI 变体（`transfer_ride_taxi_only` / `transfer_ride_transit_only`，也含 `index` 那一页）。**只换 `cardData.pageId`、不动设备**，用来复现「只装滴滴 → 底部只剩打车」「只装支付宝 → 底部只剩公交地铁」。共用 `scenario_transfer_ride` 的 intentId / 文案 / 关键词，只是 `variant_keywords()` 按页收窄 |
| `transfer_apps.py` | 接驳 / 易安检两条链路的 App 前置：`resolve()`（接驳，装/卸滴滴+支付宝并返回 pageId）、`resolve_alipay()`（易安检，只管支付宝）、`ensure_alipay()`（共享盘 XAPK 自动装）、`ensure_didi()`（共享盘 `Didi_8.0.20_arm64.apk` 自动装）、`_uninstall()`。全部只用 `pm path` 查、`adb install/uninstall` 动手，**不碰下载** |
| `scenario_baggage_carousel.py` | 行李转盘（`serviceId=22568`）：SmsMock 短信 → 原生 FlightService → 到达状态/转盘卡。测试接口提供 PUSH、已到达及真实 BaggageID；同日调到到达后，完成后恢复服务端数据，保留设备频控，无直投兜底 |
| `scenario_transfer_ride.py` | 出行&快递服务：接驳建议卡片（`serviceId=40503`）。**真实链路**：`flight_api.prepared_data` 准备计划态 PUSH → 写航班短信 → 置 `FlightState=到达` → 同日调到到达后 6 分钟等原生 `FlightManager` 发卡，跑完恢复服务端；支持「自动查询真实航班（跳过已取消班次）」和「手动填写测试行程」两种航班来源。mock 直投仍保留，渲染字段 `tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel`。规则 `rule_id=10100` 只有一条恒满足的空条件，但它只在航班抵达后由 `FlightManager` 发出 |
| `scenario_train_transfer.py` | 出行&快递服务：火车待出行接驳卡片。**就是 `scenario_transfer_ride.py` 那张卡的火车变体**（同一个 TPK 40503、同一个 intentId），只是把 `tvTitle` 换成 TPK i18n 里现成的 `train_arrived`「火车将发车」。复用 `scenario_aviation_common.run_generic`，实测三语各 3 轮全中 |
| `scenario_train_gate.py` | 出行&快递服务：火车检票口变更卡片（`serviceId=49171`，`AITIPS_Train_Reminder_China`）。**不是新卡**，是 TPK `trainreminder_China` 换 page 到 `index_ticket_gate_change.json`；切页靠载荷顶层 `cardData.pageId`。黄方块控件 `tvGateChangeChip` 贴在 `tvGateNo` 右边。`change=False` 出无黄方块的常态页。火车四条真实入口全被 fans 挡，只有直投。实测 5/5 = 100%，约 26 秒 |
| `scenario_flight.py` 的 `variant="delay"` | 出行&快递服务 / `flight_delay` 场景：航班延误卡片。同样是 TPK `65376` 换 page 到 `index_depart_delay.json`，黄方块控件 `tvStatus` 贴在 `tvDepartsTime` 右边，同时 `checkInVisibility`/`separatorVisibility` 变 `gone`。延误分支被 `IS_FANS_ROM` 挡，`run()` 里强制 `mode="mock"`。实测 5/5 = 100%，约 31 秒 |
| `scenario_life_card.py` | 生活：导航（高德 / 腾讯 / 百度）/ 听歌 / 视频 / 音乐 / 听书七张卡。一套 `CARDS` 配置驱动：装包（含 ABI 预检）→ mock 国家码 CN 并重启 brain → 设系统时间 → 发 `AppSuggestEvent` → 读 `TAB.*` 日志定位失败的那个 ability → 按编号补救（21 时钟推过「上次出卡+间隔」/ 22 推日期 / 26 攒前台时长 + HOME 结算 / 18 投 HEADSET_PLUG / 57 暂停 / 29 mock 国家码）→ 回桌面盯小部件。QQ 音乐因只有 v7a 库，64 位机上会直接给出 ABI 不匹配的说明 |
| `locale_kit.py` | 三语词表与解析：月份/星期/阿拉伯-印度数字归一化、日期格候选、UI 标签表、RTL 方向判定 |
| `locale_switch.py` | 触发语言切换：`cmd locale set-device-locale` 即时生效（不重启），并还原语言列表；老系统退回重启路径 |
| `tools/seed_important_days.py` | 一次性预置生日/纪念日/考试/观演日/重要日五类 fixture |
| `main.py` | 兼容入口（薄）：转发到 `app/server.py`；旧的 `python main.py ...` 命令照常可用 |
| `app/server.py` / `app/runtime/*` | HTTP 服务（**只绑 127.0.0.1**）+ 场景注册表/设备上下文/确认入库/执行调度 |
| `app/devices/` `app/cards/` `app/domain/` `app/infra/` | 设备控制、卡片链路、领域数据、基础设施（详见文首「代码结构」） |
| `app/scenarios/` | 52 个场景模块（沿用 `scenario_*.py` 命名） |
| `web/` | 前端**构建产物**（`index.html` + `assets/`）：场景目录 + 工作台 + 实时画面，深浅双主题 |
| `web-src/` | 前端源码：Vue 3 + TypeScript + SCSS + Vite；改前端只改这里，再 `npm run build` |
| `assets/app.ico` | 应用图标（9 个尺寸，16~256），`tools/build/build_exe.py` 打包时自动带走 |
| `assets/icon-source.jpg` | 图标源图：库洛米插画 |
| `tools/make_icon.py` | 由源图重新生成 `app.ico` / `app.png`（`python tools/make_icon.py`） |
| `tools/gms_guard.py` | **LK7k 防自动重置守护**：GMS 被重新启用就再次 `pm disable-user`，同时盯前台窗口，命中 ZTP `FactoryResetActivity` 就按 BACK。`--once` 单次排查，默认常驻；日志 `_gms_guard/guard.log` |
| `tools/install_gms_guard.ps1` | 把 `gms_guard.py` 挂到当前用户「启动」文件夹并立刻拉起；`-Status` 看状态，`-Uninstall` 移除。不需要管理员 |
| `tools/check_train_deadlock.py` | **火车卡 has cache 死局自愈的回归**：打桩 `_fans_rom=False` + 让 `CLEAR_TRAIN_CHECK` 空操作，造出「残留行程发车在未来」的死局，跑 `scenario_train_card.run()`，断言走了自愈（删短信 → `TRAIN_SET size=0` → 重发）且卡片出得来。`python tools/check_train_deadlock.py --wait 40`，跑完自动恢复设备时间与收件箱 |
| `scenario_storage_saving.py` | 存储清理：PhoneMaster 低存储「图片压缩」卡片（`AITIPS_STORAGE` / `00211`，场景 id `storage_saving_img`）。按可用空间分 A/B/C 三档（>50% / 20%~50% / <20%），自造可压缩图片素材 + `/data/local/tmp` 填充块调水位，再「改时间 → 进 Phone Master → 灭屏等扫描 → 解锁」出卡 |
| `scenario_storage_saving_video.py` | 存储清理：PhoneMaster 低存储「视频压缩」卡片（同 `AITIPS_STORAGE` / `00211`，场景 id `storage_saving_video`）。与图片那条同骨架，素材换成 `imageio_ffmpeg` 现造的 1280x720@40M 真 mp4（`/sdcard/Movies/StorageSaving/`），闸门是「视频总量 < 总容量 10%」 |
| `fixtures.json` | 设备 fixture 登记（首次 seed 后自动生成；可删除重置） |

## 性能

极速路径实测（Windows + adb over USB，Infinix X6765 / Android 17）：

| 阶段 | 耗时 |
|---|---|
| fixture 查询 + 标题/日期更新 | ~3~5s |
| 直设系统时间 | ~0.1s |
| 息屏等待 | **默认 60s（卡片生成必需，不要调小）** |
| 唤醒 + 截图 + 确认 + 解锁 | ~5~8s |
| **单轮总计** | **约 70~85s** |
| 首次 seed（走一次日历 UI + 60s 等待） | 约 2 分钟，仅一次 |

旧路径需要设置页滚轮 + 日历 UI 建事件，通常 2 分钟以上，且新弹窗会让整轮失败；
极速路径不再依赖日历/设置 UI，弹窗基本不再出现在关键路径上。60 秒卡片等待
本身保留，省掉的是前面几十秒的 UI 准备和设置页操作。

历史 dump 成本（Windows + adb over USB，Infinix X6878）：

| 操作 | 耗时 |
|---|---|
| `uiautomator dump`（拿控件树） | **~2400ms** ← 唯一的大头 |
| `input tap` / `keyevent` | ~140ms |
| `dumpsys window \| grep mCurrentFocus` | ~170ms |
| `screenshot` | ~500ms |

dump 慢是因为每次都要在设备侧起一个 JVM，换 `--compressed` 或写文件再读都无效。
所以提速思路是**少 dump**，而不是把单次 dump 变快：

1. 切 Activity 时先用 ~170ms 的**焦点轮询**（`wait_focus`）等窗口出现，再 dump 一次；
2. `wait_nodes` 在"命中那一次 dump"里把整棵树带回来给后续 `find` 复用，
   `settle` 让常见情况只需一次 dump（旧写法是"dump 失败→再 dump"，每次白等 2.4s）；
3. 关弹窗、读 `img_right`、读 `text_title` 等全部复用已有控件树；
4. 滚轮闭环每轮滑 10 格（旧版 5 格 + 每轮 sleep 0.6s），日/分钟滚轮从 6 轮降到 1-3 轮；
5. 三个日期滚轮 + 两个时间滚轮改成**一次 dump 读全部、批量收敛**（`set_wheels`），
   并复用 `wait_nodes` 已抓好的树做首轮读取，滚轮段落 dump 次数近乎砍半；
6. 解锁轮询把锁屏与焦点查询合并成一次 `dumpsys`（`window_info`），每次省 ~0.17s；
7. 砍掉几十处固定 `sleep`（2.5s/2s/1.5s），改成"短沉降 + 命中即走"；
8. `wm size`、设备型号缓存一次，避免整条流程反复往返。

### dump 熔断 + logcat 优先（LK7k / Android 17 实测）

上面那套"少 dump"的思路建立在「dump 虽然慢但拿得到」这个前提上。LK7k
（`1647125633004405`）不满足这个前提：单次 dump **4~6s**、而且常常只写出半个
XML（文件 1916 字节、没有 `</hierarchy>`），`--compressed` 直接报
`null root node`；连续 dump 3~4 次还会把设备侧 adbd 打崩（`device not found`，
只能 `adb kill-server; adb start-server` 救回来，手机侧 USB 接口一度整个消失）。

所以 `phone_ctl.Device` 加了**熔断**，场景层改成**其它信号优先**：

| 层 | 机制 |
|---|---|
| `Device._dump_via_file` | 默认只跑 **1 轮**、轮询窗口 2.5s（原来 2 轮 × 5s）；失败不刷日志 |
| `Device.dump` | 连续 2 次读不到 → `_dump_fail_until = now + 25s`，期间**直接抛 `UiError`**（`[info] 控件树连续 N 次读不到，暂停 dump 25s`）；`/dev/tty` 分支再加 6s 总预算，到点就放弃 |
| `scenario_worship_mode._dump_retry` | 默认次数 **8 → 2**，去掉每轮 0.8s 的 sleep。**任何调用方都必须把 `[]` 当"读不到"、立刻走 logcat / 固定坐标兜底** |
| `at_launcher_home` | dump 抛 `UiError` 时 `return True`（刚按过 HOME、焦点在桌面就当它是首页）——否则回首页会反复重试 |

礼拜模式场景因此换掉了三处"靠 dump 判断"：

1. **读礼拜时刻**：`_read_clock_home` 不再 `sleep 4.0` + dump，改成
   `_wait_clock_logcat()` 轮询 `logcat -d -b all`（0.64s/次），等
   `MuslimAlarmFragment: alarmTime: HH:MM` 满 6 条立刻走人。只有不足 5 个时刻时
   才补一次 `_dump_retry(tries=2)` 兜底。
2. **判断穆斯林时钟开关**：`checkMuslimClock:state=1` 出现在 logcat 里就说明总开关
   是开的，直接跳过「更多 → 穆斯林时钟设置页」那两次 dump。
3. **判断卡片是否派发**：`_trigger_once` 里原来的 `sleep(wait_sec)`（10s）死等，
   改成 `_wait_card_logcat()` 轮询 `sendTrackingBundle:intentId=... action=show` /
   `onCardExposed CardConfig[...]`，一出现就往下走（卡片多在解锁后 2~4s 派发）；
   超时才继续认卡。认卡本身先走 `find_card_fast`（不翻页、~2.5s），只有 logcat
   确认派发时才多翻 2 屏。

另外两处廉价判定也顺手加上了：

- `_worship_mode_on` 先读 `settings get global zen_mode`（0.07s）：`0` ⇒ 礼拜模式
  必关（只用它证否；`1` 也可能是别的勿扰，不作正证）。命中就完全跳过
  `am start` + 两次 dump 的设置页往返。
- `_ensure_tacs_ready` 在意图定义与 TPK 服务 `18808` 都在时**跳过重建**
  （`pm clear` + 3s 静置 + 查询轮询是这里最大的固定开销，而重建是幂等的）。

场景里的固定 `sleep` 也压了一轮：断网/恢复 `settle` 5s → 2s、`_ensure_tacs_ready`
的查询间隔 2.0s → 1.2s 且改成"先查再睡"。

## 注意

- **卡片确认前先回桌面首页**：所有场景在截图确认卡片之前都会把界面拉回
  桌面首页（有「智慧建议」卡片区的那一页），判定依据是首页专属控件
  `tc_time` / `tc_date` / `tv_temperature` / 文本「智慧建议」，详见上文
- **未出卡重试会清 launcher3**：点「未出卡，重试」时除清理 atomicbrain /
  atomiccore，还会 `pm clear com.transsion.launcher3`，桌面会短暂重启
- **时间管理三个场景先断网**：`wake_alarm_delay` / `alarm_early_prompt` /
  `alarm_early_close` 第一步会关掉 Wi-Fi 和数据，跑完（含异常）自动恢复
- **设备自动重连**：后端每次查询都实时枚举 adb（不缓存），拔插/换机后前端
  3~5 秒内自动识别到新设备，无需重启服务；顶栏设备状态一栏是按钮，可点击立即重测。
  检测不到时若 adb 卡死会自动 `start-server` / 必要时 `kill-server` 恢复，前端会在
  断开/恢复切换时提示一次
- **fixture 是可修改的测试事件**：每种卡片类型只有一个 fixture，每次运行会改它的
  姓名和日期；不要把它改成你自己的真实日历事件。`fixtures.json` 按设备串号隔离，
  删掉即可重新 seed
- **日历 extendedproperties 写保护**：重要日类型不能通过普通 content insert 新建，
  所以本工具采用「一次 UI seed + 后续更新 fixture」；如果某系统连 provider 更新
  也不刷新卡片，请把该类型用旧 UI 路径跑一次，或反馈场景日志
- **Ella 被禁用会让重要日桌面卡静默消失**：规则里的 ability13 只校验
  「ella app installed」，`pm disable-user --user 0 com.transsion.aivoiceassistant`
  之后 installed 仍为 true、规则照样放行，但运行时 `EllaSceneDetectHelper` 查
  `SceneDetectProvider` 会拿到 `Unknown authority`，`ImportantDayIntent` 的
  `intentMatch` 恒为 false —— 表现是**锁屏卡正常、桌面智慧建议槽位一直空**。
  四个重要日场景（birthday / greeting / festival / satellite）的 `run()` 入口已经
  调 `scenario_birthday.ensure_ella_enabled()` 自动 `pm enable`（幂等；非 root 机型
  会吞掉 `SecurityException` 只记警告）。手动排查：
  `adb shell dumpsys package com.transsion.aivoiceassistant | grep -m1 -o 'enabled=[0-9]'`
  （1=enabled、2=disabled-user⋯）
- **进日历先关「新功能提醒」弹窗，别用 `wait_nodes` 干等**：`pm clear com.transsion.calendar`
  （只重置引导开关、不删事件）之后首次进日历会弹一层整页盖住的引导弹窗，控件树里没有
  `dateTitle`。旧写法先用 `wait_nodes(timeout=8)` 等标题、超时才 dump 关弹窗，6 轮下来
  **实测 84.75 秒**才轮到点「确定」。现在是 `ensure_calendar_ready()` 里 dump 一次 →
  `_dismiss_popup_fast()` 在**已有树**上找 `btn_negative`/`btn_positive`/文案兜底点掉 →
  等 1.0s 再 dump 确认，四个重要日场景共用，实测降到 10~12 秒。要点：
  点完必须等 `1.0s`（0.5s 时弹窗还在树里，白 dump）。
- **事件名由程序自动生成**（`gen_name()`），前端不再提供姓名输入框；
  生成的都是 ASCII，因为 `input text` 不支持中文（中文需装 ADBKeyboard）
- 日期以**手机时钟**为基准计算（场景本身会改手机时间，两个时钟会错位）
- **日历视图会自动收敛**：停在「我的课表」子页会自动按返回键回到主界面；
  停在年视图（`dateTitle` 是 `2026` 这种年份）会自动点「{年}年{月}月」格子下钻到月视图。
  两者都不成立时才报错并提示手动切换。
- 运行期间脚本会临时开 `svc power stayon usb` 防止息屏；结束后保持亮屏方便查看
  卡片现场，可在手机设置或重新拔插后手动关闭常亮
- 想要 60fps 实时画面：用 scrcpy。程序会自动在 PATH、已知路径
  （如 `D:\APPS\scrcpy-win64-*\scrcpy.exe`、`D:\tools\scrcpy\`）以及常见目录下查找；
  也可用 `python main.py --scrcpy <路径>` 或环境变量 `SCRCPY_PATH` 指定
- 结束后手机时间停留在过去，需要手动把「自动设置时间」开关打开恢复
- **LK7k 会「自己恢复出厂」**：不是系统 bug，是 Google Zero Touch（GMS 企业零触碰）
  周期性拉起 `com.google.android.gms/.enterprise.zerotouch.ui.FactoryResetActivity`。
  Shell 无权单独禁该组件（`SecurityException: Shell cannot change component state`），
  只能整包禁用：`adb shell pm disable-user --user 0 com.google.android.gms`。
  该状态写在 `/data`，重装/OTA 后可能被重置，所以用 `tools/install_gms_guard.ps1`
  装一个开机自启的守护兜底（详细分析见 `docs/festival_card_repro.md` §7）
