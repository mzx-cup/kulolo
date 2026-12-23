# 生活卡片：导航、听歌、视频、音乐与听书

### 生活卡片（导航 / 听歌 / 视频 / 音乐 / 听书）

这七张卡在分组 **`生活`** 下，共用 `scenario_life_card.py` 一套实现，差异全在
模块顶部的 `CARDS` 字面量里（包名、规则号、时长门槛、时间窗、是否需要耳机）。

| 场景 id | 卡片 | 规则 | 前置条件 |
| --- | --- | --- | --- |
| `navi_amap_widget` | 高德通勤卡（查路线 / 回家 / 去公司） | 10057 | 高德已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `navi_tencent_widget` | 腾讯通勤卡（回家 / 设置家 / 去公司 / 设置公司） | 10062 | 腾讯地图已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `navi_baidu_widget` | 百度通勤卡（现在打车 / 回家 / 去公司） | 10059 | 百度地图已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `qqmusic_played_widget` | 我喜欢（真机文案「喜欢」） | 10044 / 10023 | QQ 音乐已装、前台满 30 分钟且未在播放；带耳机时检查常用记录 |
| `video_recent_widget` | 为你推荐 / 精彩视频 | 10102 | 白名单视频 App 之一 + 没在放视频 + 10:00~22:00 + 当天 ≤ 2 次 + 距上次出卡 ≥ 2 小时 |
| `music_recent_widget` | 为你推荐 / 专属音乐 | 10043 / 10042 | 白名单音乐 App 之一、未在播放音频、10:00–22:00、当天 ≤ 2 次、距上次出卡 ≥ 2 小时 |
| `ximalaya_audiobook_widget` | 最近订阅 / 暂无已订阅的专辑 / 发现专辑 | 10056 | 喜马拉雅已装 + 前台满 30 分钟 |

通勤三卡（2026-12-03 更新）：高德 10057、腾讯 10062、百度 10059 的当前固件预置规则均为
能力 21 `2 HOUR`、能力 22 `2`（每日最多两次），另要求近 7 天前台累计超过 30 分钟。
X6765 三条真实规则日志均已输出 `value=2 count=0` 和 `value=2 type=HOUR`，之后卡在能力 26、usage=0；
按用户要求不额外等待 90 分钟积累时长，也不以强制出卡或修改计数验证频控。
自动化按 PD 独立限制周一至周五 `[07:00,10:00)`、`[17:00,19:00)`，投递前（含服务预热后的重试）再次复核设备时间。
冷却结束若落在窗口外，只向前寻找下一个有效窗口；满额后跳下个工作日，周五满额跳到周一。
修复旧代码把 11:xx 冷却结束时间拨回当天 07:30、以及冷却结束落到周末的问题。
三张通勤卡各自核验宿主包名，避免“回家 / 去公司”等共用文案导致认错地图；窗口外残留卡不判成功。
不清缓存、不重置计数、不用框架通用跳日；模块内部依据本轮能力 21/22 证据处理，避免重复顺延。
X6765 已完成 9 组仅调时间的补救路径回放：上午冷却结束移到当天 17:00、周五晚冷却移到周一 07:00、
周五满额移到周一 08:00。回放未投递推荐事件、未制造真实满额状态，测试后恢复测试开始时的设备时间。
这验证的是调度逻辑；真实“第三次展示被拒绝”未验证。ROM 自行在周末出卡仍是端侧缺陷，工具不修改固件规则。

喜马拉雅听书卡（2026-12-03 X6765 真机验证）：预置 `AITIPS_XIMALAYA_AUDIOBOOK.json`
规则 10056 的能力 21 为 **2 HOUR**，能力 22 为 **每天最多 2 次**；能力 26 为近 7 天前台累计超过 30 分钟。
先观察当前智慧建议，有卡直接入库，不再设到 12:00 或重投事件。没有卡时保持当前时间评规则，
只有明确的能力 21 拦截才顺延到上次出卡 + 2 小时并留 2 分钟余量；能力 22 且本轮计数满额才顺延一天。
补救后先重新观察卡片，避免时间变化已触发出卡却继续投递；不重启桌面、不清缓存、不重置计数。
取消框架层的日期选择与通用重试，避免模块已顺延后框架再次跳时；未识别时同样不自动校时回拨，
保留异步卡片的有效时间，可在设备面板手动恢复自动校时。
本次一键运行实际走完能力 21 → 能力 22 → 下一天出卡，`confirmed_ok=true`。
再次运行（含旧页面 `trigger_no=3` 残留）识别 `existing_card=true`，未调时间或投递事件。
沉浸页保留未登录/空订阅卡，并新增已登录订阅《都市狂枭》的真实封面卡 `ximalaya_audiobook_subscribed_zh.png`。

**视频卡和音乐卡的包名可以让用户自己选**（抽屉里的「用哪个 App」参数，键名 `pkg`）。
留空 = 自动，按 `CARDS[key]["prefer"]` 的顺序挑：优先用**已装的**第一个；都没装
就按同样顺序去盘上**找包装**（装上了就用它，见下一节）；盘上也找不到才退回写死的
`app`。音乐卡顺序是 网易云 → 酷狗 → 酷我 → YouTube Music，视频卡是抖音 → B站 →
快手 → 腾讯视频 → 爱奇艺 → 优酷。

⚠️ 兜底那一跳必须说话。`prefer` 里一个都没装、盘上也没有它们的包时，代码会退回
`info["app"]`（YouTube 系），这时一定要打一行：
`优先用的 com.netease… / com.kugou… / com.kuwo… 一个都没装，盘上也没有它们的安装包 —— 只能退回已装的 com.google.android.apps.youtube.music。`
否则用户看到卡片跳 YouTube，只会以为选包逻辑没生效，又回到「我明明装了网易云」这个报障上。
（测试机 `ASALE3741B000022` 就是这样：`pm list packages` 里没有 `com.netease.cloudmusic`，
共享盘 `apk/` 里也没有网易云的包 —— 13 个可识别包里只有 QQ 音乐、喜马拉雅等，所以它必然
退回 YouTube Music。这不是 bug，是环境缺包。）

⚠️ 「盘上有包就装」必须排在「退回兜底的 YouTube」**之前**。旧实现是"prefer 里一个
已装的都没有，就直接用兜底 App"，而 YouTube 系列在国内机器上恰好装着，结果用户
在表单里选了网易云、卡片点开还是跳 YouTube —— 这正是被报障的那个现象。

这一层是修一个真实事故：原来两张卡都写死 `app`（YouTube Music / YouTube）并且
"`_pkg_installed` 命中就直接 `return`"，`alt_apps` 只有在主包**没装**时才会被遍历。
国内机器上 YouTube 系列往往装着但打不开（没网 / 没登录），于是白名单里用户真正
在用的 App 一次都选不到，卡片推荐的是一个点不开的 App。现在 `_ensure_installed()`
先看用户显式选的 `pkg`，再走 `prefer`，最后才退回写死的 `app`。

⚠️ **`prefer` 和 `alt_apps` 的分工不能混，混了会装错包。**
- `prefer` = 「这张卡希望跳哪个 App」，**只有它**能触发「盘上有包就装」。
- `alt_apps` = 「主包没装时的退路」，**只在包已经装着时复用**，绝不触发下载安装。

曾经把两者拼成一个 `cands` 列表去扫描共享盘，副作用是：高德通勤卡（`navi`，
`prefer` 为空）`alt_apps` 写了百度/腾讯，于是点「高德通勤」会去装**百度地图**，
再用 `com.baidu.BaiduMap` 发 `AppSuggestEvent`。但 10057 的 ability 9 白名单
（`extra.app_rank=10`）**只有 `com.autonavi.minimap`**，百度/腾讯各有自己的规则
10059 / 10062 —— 装了也过不了，必然不出卡。所以 `navi` 的 `alt_apps` 现在是空元组，
高德没装时由 `_ensure_installed()` 按主包名去盘上装高德。

**选了没装的 App 会自动从共享盘装**（`apk_share.py`）。共享盘上的文件名是人手工起的
（`yango_full.apk` / `Ximalaya_android.apk` / `Didi_8.0.20_arm64.apk`），按文件名猜包名
必然猜错，所以 `apk_share.find(package)` 直接读每个安装包自己的 `AndroidManifest.xml`
（Android 二进制 AXML，用标准库 `struct` 解析，不依赖 androguard），拿真实 `package`
比对；XAPK 没有 `AndroidManifest.xml`，包名从里面的 `manifest.json` 读，安装时拆包走
`adb install-multiple`（base 包必须排第一，否则 `INSTALL_FAILED_INVALID_APK`）。
扫描范围是共享盘 `apk/` 加本地 `phone-remote/apks/`（后者默认不存在，手工放包用），
限 3 层、25 秒预算，一次全扫 1~2 秒能认出 13 个包。找不到就报错并把**盘上现有能认出
的包名列出来**，别让人对着「没装」四个字猜。

2026-12-03 媒体卡频控与安装包更新：

| 卡片 | 当前固件规则 | 日上限 | 最小间隔 | 有效时段 |
| --- | --- | --- | --- | --- |
| QQ 音乐 | 10044（习惯分支） | 2 | 无能力 21，不套用 2 小时 | 全天 |
| 通用音乐 | 10043 | 2 | 2 小时 | 10:00–22:00 |
| 通用视频 | 10102 | 2 | 2 小时 | 10:00–22:00 |

三张卡固定由模块读取本轮规则证据处理频控，取消框架层日期选择和通用跳日/刷新桌面。
当天满额：QQ 音乐顺延至次日 00:00，通用音乐/视频顺延至次日 10:00；冷却到期落在 22:00 之后时，
也顺延到次日 10:00，不能回拨到当天早上。保留原有缓存、计数与出卡时间，不自动重启 brain 来修改国家条件。
指定 App 始终按真实包名找包、下载到本机、校验后安装，再把同一包名投给 AppSuggestEvent，不回退到另一个 App。
XAPK 会统计内部所有分包的 ABI，再拆包安装；只有预装占位包的 Instagram 不算可用客户端。

#### 通用视频卡提示缺少视频模板（服务 `84845`）

规则 `10102` 已下发 `AITIPS_video_Recent`，且 TACS 返回 `filter by service not found` 时，
场景会在目标手机上自动按顺序执行下面两条命令。这会清除原子感知和原子卡片服务的本地数据，
包括原子感知已有的频控记录。

```bash
adb shell pm clear com.transsion.atomicbrain
adb shell pm clear com.transsion.atomiccore
```

两条命令都返回 `Success` 后，场景等待原子卡片服务重新加载预置模板，然后用原来选定的 App 重试一次。
清除失败或重试仍未出卡时，场景报告失败原因并结束。

更新后的完整客户端不能因为 dumpsys 的 Hidden system packages 仍保留旧 stub 而被误判未安装。

酷我已按用户要求从选项与自动候选中取消；旧页面提交两个历史包名均在操作手机前报错，要求重新选择。
保留的 **12 个应用**（含独立 QQ 音乐）均已在共享盘就绪，完整清单、SHA256、架构与来源见
`docs/media-apk-inventory.json`。本次验证 QQ 音乐、酷狗和用户提供的 Instagram XAPK 自动安装成功。
共享盘新补齐的安装包均先校验真实包名、native ABI 与 ZIP CRC，32 位错误版本未发布到目录。
频控验证未积累使用时长：QQ 音乐真机日志为 `value=2 count=0`，之后停在 usage=0；
另完成 7 组仅调设备时间的补救路径回放，未制造真实满额、未投递媒体卡，结束恢复回放前设备时间。

⚠️ `AndroidManifest.xml` 里根元素名是小写的 `manifest`（不是 `AndroidManifest`），
写错会让每个 APK 都静默返回 `None`；AXML 的字符串池起点要用 `unpack_from("<H", data, 2)[0]`
（偏移 4 处那个 4 字节是**整个文件长度**），取错会报 `unpack_from requires a buffer`。

⚠️ **卡片点开后跳到哪个 App，由触发时 `app_list` 里传的包名决定**，不是 TPK 里写的。
音乐卡 TPK（`assets/prebuild_tpk/com.transsion.atomicbrain.aitips.music.recommend.tpk`，
serviceId 35059）的 `actions.cardClick.packageName` 写死 `com.afmobi.boomplayer`，
但实测点卡片时 ActivityTaskManager 起的是 `cmp=<app_list 里那个包>`，
`logcat` 里一条 boomplayer 的 START 都没有 —— brain 侧按推断结果覆盖了 TPK 的字段
（brain dex 里有 `cannot resolve inference click target: ` 这条串，指向这条推断链）。
所以「点卡跳错 App」不需要改 TPK、不需要重打包 core，把用户选的那个 App 真的装上
就对了。全部 157 个 TPK 里只有这一个带硬编码 `packageName`。

⚠️ **媒体三卡（QQ 音乐 / 通用音乐 / 视频）跑完会真的点一次卡，核对落点**
（`scenario_life_card._verify_click_target`，常量 `CLICK_TARGET_CARDS = MEDIA_CARDS`）。
原因：CO7 实测「带耳机 + 酷狗」规则 10042 通过、卡片图也是酷狗，点开却起的是
YouTube Music —— 只看规则日志（`AppUsagePeriod` 的 `usage_app`）挡不住这种错。
做法：用 `card_probe.card_box` 量到的卡片框中心 `input tap`，12 秒内每 0.5 秒轮询
`dumpsys window` 的 `mCurrentFocus` 取包名（`com.transsion.launcher3` /
`com.android.systemui` / `com.android.permissioncontroller` / `android` 不算
「打开了应用」），轮不到就退回 `logcat -d -s ActivityTaskManager:I` 里 `START`
的 `cmp=` 包名。无论结果一律 `KEYCODE_HOME` 回桌面。落点包名与所选 App 不等就抛
`卡片跳转目标与所选 App 不一致：点开后实际打开的是 X，预期 Y（规则 Z）`，
整轮判失败。**校验放在 `r.confirm()` 入库之后**：入库要的是「卡片出现那一刻」的
桌面截图，先点卡会把手机带进 App、卡片也可能被消费掉；卡片图照样入库，因为卡片本身
没问题，有问题的是它点开的 App。量不到卡片框或点完没有任何前台变化时只记日志、
不判失败（避免误杀）。

⚠️ 下拉里每个包都必须**逐条核对过在对应规则的白名单里**，否则能力 9 直接不过：
10043（音乐）95 条、10102（视频）59 条。已知**不在**白名单的常见包：
`com.tencent.qqmusic`（QQ 音乐，音乐卡不能用，它走的是另一条 10044）。

⚠️ 导航三张卡的 ability 9 白名单是**一个包**，不通用，别互相顶替：
10057 只认 `com.autonavi.minimap`、10062 只认 `com.tencent.map`、
10059 只认 `com.baidu.BaiduMap`。它们的 `apk` 也都写死到共享盘的 arm64 包，
互不兜底。

**出卡成功后一律不自动恢复系统时间**（`app/runtime/runner.py` 的 `_keep_time_after_run`）。
这条规则对**所有卡**生效，不再是音乐卡 / 视频卡的特例：卡能看见的前提就是「设备时间
还停在触发时刻」。后端收尾的默认动作是把 `auto_time` 置回 1，联网 NITZ 几秒内就把
时钟拉回真实时间 —— 带存活期的卡（音乐卡 / 视频卡：置顶 15 分钟、存在 60 分钟）当场
过期从智慧建议里消失，重要日 / 节日这类按日期定的卡也会跟着错位，表现就是
「跑完了但看不到卡」。所以收尾判断改成看**这一轮到底出没出卡**，出卡就把时钟留在原地，
日志里提示「出卡成功，先不恢复系统时间」，看完卡点设备面板的「恢复自动校时」
（`POST /api/device/restore-time` → `fast_clock.restore_auto_time`）才回到真实时间。

不收的条件只有两个：`confirmed_ok is False`（自动识别判定没出卡）、或者场景直接抛异常 /
被结束（`_run_ok` 为假）。这两种情况照常恢复，免得把时钟白停在假日期上、害得后面按真实
日期算窗口的卡（航班/火车/节日）静默落空。不走自动识别的卡 `confirmed_ok` 是 `None`
（不知道出没出卡），按成功算 —— 与结算口径 `sess.prev_run.update(ok=...)` 一致。

QQ 音乐和通用音乐可在卡片上选择「带耳机」或「不带耳机」。不带耳机发送
`AppSuggestEvent`，对应规则 10044 / 10043。带耳机先检查手机的实时音频输出，
确认已连接后发送 `HEADSET_PLUG`，对应规则 10023 / 10042。有线耳机传
`state=1,type=1`，蓝牙耳机传 `state=2,type=2`。通用音乐在耳机事件前发送
`AppSuggestEvent`，向能力 19 提供推荐排名。QQ 音乐仍由固件检查常用记录和前台时长。

卡片文案是云端 TCS 下发的，跟 UI 稿对不上：真机出的是 QQ 音乐自己注册的
`com.tencent.qqmusiccom.MIUIWidgetProviderILike` 小部件，标题是「我喜欢」→「喜欢」，
而不是 UI 稿的「已播歌曲」。同族的 `MIUIWidgetProviderRecentPlay` 在日志里一次都没被选中，
provider 映射本地无可改配置（`assets/prebuild_widget_service/prebuild_widget_service.json`
里搜不到任何 MUSIC 条目），所以「最近播放」这个样式在测试机上换不出来。

**共同链路**：发 `AppSuggestEvent`（`app_list=[包名]`）→ atomicbrain 的规则引擎
把推荐列表塞进 `ExtraWrapper` → 各 ability 依次判定 → 全过就 `sendIntent` 给桌面
→ launcher3 的「智慧建议」小部件渲染卡片。规则细节是从 APK 的
`assets/rule/*.json` 反编译出来的，真机上用 `logcat -d | grep 'TAB\.'` 能看到
`TAB.RuleManager: isRuleMatch AND match/not match:sb=... ruleId=...`。

**真机上必须知道的坑**（改这个模块前先看，全是踩过的）：

1. **`sb=` 列表里最后一个编号才是失败的那个**，前面的都是已经通过的。
   所以 `not match:sb=9,13,22,26 ruleId=10057` 的意思是「9/13/22 都过了，
   卡在 26（前台时长）」，而不是「9 一开始就失败」。模块里的 `_fire_probe()`
   按这个语义取 `blocked`，`_handle_blocker()` 再按编号做对应补救
   （21 → 时钟推过「上次出卡 + 间隔」，22 → 日期推到下一天，
   26 → 保持前台攒时长，18 → 投 HEADSET_PLUG，29 → mock 国家码，57 → 暂停播放）。
   **注意别只取「最后一条」not match 行**：同一条规则在一段日志里可能出多条
   （成功后的二轮评估只打 `sb=9` 这种很短的列表），会把真正的失败能力覆盖掉。
   `_fire_probe()` 改成取「元素最多」的那条，原始候选都放在返回值的 `blocked_all` 里。
2. **brain 的 `AppUsageCollector` 只在 App 失焦时结算会话**。保持前台不切走
   时 usage 一直是上一次结算的旧值（实测卡在 19468 二十多分钟不动），
   跳系统时间也刷不出来（`cmd alarm set-time` 之后 usage 完全不变）。
   所以 `_accumulate()` 结尾必须发一次 `KEYCODE_HOME`，这一步不能省。
3. **国家码必须是 CN**。生活组这几张卡都带 ability 29 `CountryArea CONTAIN ["CN"]`，
   而真机出厂 OOBE 国家是 `NG`（`persist.tr_oobe.country`，**只读、setprop 会失败**）。
   厂商在 `com.example.tpk.client/.CloudActivity`「调试功能」页留了 Mock 国家码入口
   （`et_mock_country` + `btn_save_dev_options`），写进 SharedPreferences 由
   `DeviceInfoHelper.getCountry()` 优先读走 —— 但**有静态缓存，写完必须
   `am force-stop com.transsion.atomicbrain` 重启才生效**。
   `ensure_country_cn()` 把这一整套（含转竖屏）都做了；`ensure_mock_country(dev, r, "PK")`
   是可传目标国家的通用版（一键打车用它）。
   **能力 9 内部也有国家限制**：TAXI 10011 的 `extra.limit` 给 `com.yandex.yango`
   写了 `country=["PK"]`（没写 `allow_all_country`）——这种不走 ability 29，
   `sb=` 里看到的是 `not match:sb=9, ruleId=10011`，只能靠 mock 国家码 PK 救。
   遇到「包在白名单里但 match=false」优先看 `AppSuggestAbility: isAbilityMatch`
   那行的 `country=...` 与 `allowAllCountry=...`。
4. **能力 21（`MinTimeIntervalAbility`）记的是「上次成功出卡的时刻」，不是间隔数**。
   日志里 `isAbilityMatch:formatStr=2026-11-28 14_02_00` + `value=2 type=HOUR`
   表示「上次出卡时间 = 11-28 14:02，要求间隔 2 小时」，必须
   `now - formatStr >= 2h` 才放行。这个时刻存在 brain 自己的库里，**把系统时间
   调回真实日期不会让它变小** —— 之前跑测把时钟推到过未来并出过卡，之后按真实
   日期跑就永远卡在 21。所以补救只能是「把时钟往前拨过 formatStr + 间隔」，
   `_bump_clock_for_interval()` 就是这么做的（越过后还要落回规则的 10:00~22:00
   时间窗，否则接着卡能力 2）。`formatStr` 读到 `1970-01-01` 表示 brain 重启后
   记录归零，此时 21 无条件通过。
   音乐卡的能力组合是 **9 / 18 / 2 / 21 / 22 / 57**，全天候能撞上的典型序列是
   21（不到 2 小时）→ 22（当天 2 次已满）→ 次日 12:00 才通，所以一张音乐卡跑
   两分钟以上是正常的，别以为卡死了。
5. **规则总开关被关掉 = 规则静默跳过（`isRuleSkip`）**。`Settings.Global` 里
   每张卡有一个 `atomic_switch_item_*` 开关；值 `0` 时 `RuleSetting` 打一行
   `isRuleSkip:ruleId=<id> key=... value=0`，`RuleManager` 直接跳过该规则，
   事件照进 `BrainEventManager` 却**不做任何 ability 判定** —— 表现和「能力全过
   但没出卡」完全不同：日志里既没有 `not match` 也没有 `match`。
   一键打车是 `atomic_switch_item_one_click_taxi`（10011），点餐是
   `atomic_switch_item_one_click_order`（10010，没写时默认 1）。
   `scenario_app_suggest.ensure_rule_switch()` 每轮发事件前读并置 1。
   `pm clear com.transsion.atomicbrain` **不会**重置这个开关（它存在 global settings）。
6. **`am start-service` 偶发 `Not found; no service started.`**：DemoHost 进程
   还在、`query-services` 也查得到，但被 `Usf_Hiber` 冻结成 Frozen 时，
   `am start-service` 会先打 `Starting service: Intent ...` 再跟一句
   `Error: Not found; no service started.`（logcat 同期有
   `Usf_Hiber ... transition from Frozen to Running`）。`_fire_and_watch()`
   收到失败后先 `card_inject.warm_demo_host(dev, r, force=True)` 强制重启并拉到
   前台，再重发一次；两次都失败才按原样降级成警告。
7. **控件树里的文案是 XML 转义过的**，卡片里的换行写成 `&#10;`
   （实测音乐卡：`Music for &#10;You`、`为你推荐&#10;专属音乐`）。
   `phone_ctl.dump()` 现在在建 `Node` 时就把 `text` / `content-desc` 反转义
   （`xml_unescape()`，`&#10;` → 换行、`&amp;` → `&`），`card_probe.match_any()`
   再把两边空白折叠成单个空格 —— **两处缺一不可**：不反转义的话
   `Music for you` 中间夹着五个字符永远命中不了；只反转义不折叠的话，
   跨行关键词（`Music for you`）仍然拼不起来。中文卡之所以一直能认到，
   只是因为「专属音乐」恰好落在换行之后。
8. **规则没进评估集合 = 装错 brain 构建，不是能力判定问题**。brain 只加载
   自己 `assets/rule/` 里带的规则，被覆盖安装过精简构建时，那批规则**一行日志
   都不会打** —— 现象和「评估了但没有结论」一模一样，但处理方式完全不同。
   实测：覆盖版 `17.11.00.104` 的 assets 里只有 75 条规则、**没有**
   `AITIPS_VIDEO_RECENT.json`，于是 10102 从来不出现；回退到系统预装的
   `17.00.00.119`（82 条）后 `parseAbility:rules:` 里立刻重新出现 10102，
   卡片当场渲染出来。
   排查与修复：
   ```
   # 1) 看规则到底有没有被解析（有 10102 才说明进了评估集合）
   adb logcat -d -v time | Select-String "parseAbility:rules:"
   # 2) 看当前 brain 是系统预装还是被覆盖安装
   adb shell dumpsys package com.transsion.atomicbrain | Select-String "codePath|versionName"
   # 3) 回退到系统预装版，再重启 brain
   adb shell pm uninstall-system-updates com.transsion.atomicbrain
   adb shell am force-stop com.transsion.atomicbrain
   ```
   `_fire_probe()` 的返回值里带 `rule_seen`（日志里有没有 `ruleId=<id>`），
   `_brief_blocked()` 在 `blocked is None and not rule_seen` 时直接给这条提示。
   **千万别用 `pm clear com.transsion.atomicbrain` 去「治」不出卡**：它会把
   `10097~10104` 这批规则的注册/配置一起清掉，规则直接不再评估，比原来更难查。
9. **`isRuleMatch AND match:` 那一行不带 `ruleId`**，`not match` 才有。真机原样：
   ```
   I/TAB.RuleManager: isRuleMatch AND match:sb=9,18,2,21,22,57,        <- 没有 ruleId
   I/TAB.RuleManager: isRuleMatch AND not match:sb=9, ruleId=10102    <- 才有
   ```
   原来的正则要求 match 行必须带 `ruleId=(\d+)`，于是**整条规则全通过也被判成没通过**，
   对外报的却是「规则没有给出判定结果」/「卡在能力 21：未知能力」—— 这就是最初那条
   `!! UiError: 通用音乐卡片 没出卡` 的另一半根因。现在 `_RE_MATCH` 的 ruleId 是可选组
   （`(?:ruleId=(\d+))?`），归属交给 `_segments_for_rule()` 切出来的段判定：段里出现的
   `match:` 就算这条规则的（段 = 本规则的 `isRuleSkip:ruleId=` 界桩到下一条界桩）。
   改这里之前先确认两件事：match 行确实不带 ruleId、能力 21 取「本规则判定行之前」的时刻。

**QQ 音乐这张卡要用 arm64 的包**：官方下载站那两个（`QQMusic_20.9.9.8_official.apk`
197930211 字节、APKPure `QQMusic_20.6.0.8`）的 native 库**只有 `armeabi-v7a`**
（159 个 `.so`），而 X6765 只有 `arm64-v8a`，装必失败
`INSTALL_FAILED_NO_MATCHING_ABIS: Failed to extract native libraries, res=-113`。
Pad 版（`dldir1v6.qq.com/.../10162781.apk`）能装但是包名 `com.tencent.qqmusicpad`，
不在任何规则白名单里。y.qq.com 下载页只有这三个 APK 入口，应用宝 / 豌豆荚 /
apkpure 也都抓不到 `com.tencent.qqmusic` 的直链。

所以共享目录里放的是**从测试机现装实例里 pull 出来的 base.apk**：
`QQMusic_20.9.5.8_arm64.apk`（202419558 字节，versionCode 7508，161 个 `.so`
全是 `arm64-v8a`）。它是 `pm path com.tencent.qqmusic` 那个
`/data/app/~~kWfUigT9jg2sGcHHzvgFlQ==/.../base.apk` 原样拉下来的，
包名与签名都没动，`adb install -r -t -d` 能直接装回去。

模块会先数 APK 里的 `lib/<abi>/` 条目，ABI 对不上就直接报清楚原因，不会白等一轮。

**共享盘上现在这四个 App 的安装包都在**（2026-11-23 补齐，都是 arm64-v8a 单 APK，
`adb install -r -t -d` 能直接装，X6765 实测全部 `Success`）：

| 文件 | 字节 | 包名 | 版本 |
|---|---|---|---|
| `QQMusic_20.9.5.8_arm64.apk` | 202419558 | `com.tencent.qqmusic` | 20.9.5.8 (7508) |
| `Didi_8.0.20_arm64.apk` | 76449476 | `com.sdu.didi.psnger` | 8.0.20 (1208002005) |
| `Railway12306_5.9.6.8_arm64.apk` | 179817557 | `com.MobileTicket` | 5.9.6.8 (280) |
| `Umetrip_8.6.8_arm64.apk` | 188517889 | `com.umetrip.android.msky.app` | 8.6.8 (700) |

> 滴滴/12306/航旅纵横是从应用宝（`a.app.qq.com/o/simple.jsp?pkgname=<包名>`）的
> 详情页里抽的 CDN 直链下的。同一个版本号在应用宝上有两份包，先下的那份 `lib/` 里
> 只有 `armeabi-v7a`（`com.sdu.didi.psnger_8.0.20.apk`，72881811 字节），X6765 装必报
> `INSTALL_FAILED_NO_MATCHING_ABIS`，所以留的是 arm64 那份。apkpure / apkmirror 在
> 本机网络下全 403，小米商店的下载按钮已改成「维护中」，只有应用宝这条路通。

> 安装全程只用网络共享上的安装包，不需要任何 Google 账号密码；后端装完用 `pm path`
> 校验，两个 App 都已在 X6765 上实测装好并成功触发卡片。
> 共享上的旧 `yango.apk`（195772416 字节）是上传中途截断的坏包，已被 `yango_full.apk` 取代。
