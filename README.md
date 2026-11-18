# 手机遥控台

在电脑网页上点一个按钮，通过 USB 自动操控安卓手机，一键触发各种「重要日卡片」场景。
左侧是场景目录（可搜索 / 筛选 / 折叠），中间调参数并运行，右侧看手机实时画面；
新增场景沿用同一套逻辑，加到 30+ 种也仍有条理。

**卡片自动识别 + 自动归位**

场景跑完不再弹「卡片出来了吗」让人点确认，改由后端自动判定（`card_probe.py`）：

1. 先看锁屏上的系统 UI 原子卡片（`com.android.systemui:id/atomic_title`）；
2. 回桌面首页，在「智慧建议」小部件里**竖滑轮播**一屏一屏翻（横滑会翻桌面分页，
   所以只能竖滑；实测一轮 4 张，翻满一圈自动收工），拿场景登记的
   `card_keywords` 去比控件树文案；
3. 命中就截图，裁成卡片本身（不是整屏），按场景 id 存进卡片库
   （`card_gallery.py`，落在 `%APPDATA%\phone-remote\cards`）；
4. 前端左侧目录卡片显示缩略图、「卡片实拍」面板显示大图，`/api/cards` 提供索引，
   `/api/cards/<场景id>.png` 提供图片。实拍图优先于设计稿，都没有就退回 SVG 图标。

识别关键词写在 `main.py` 的 `SCENARIOS[*]["card_keywords"]`。带随机名字的卡片
（如考试祝福「今天是Bday110871」）可以写成回调 `lambda r: (...)`，场景跑到一半把
名字塞进 `r.card_hint` 即可。没写关键词的场景跳过识别、按「已触发」放行。

**抠图工具**：`python tools/make_card_art.py`。把 `资源/图片资源/_incoming/` 里的
卡片截图（四周带桌面壁纸 / 黑边）抠成透明圆角 PNG，输出到
`web-src/public/cards/`。原理是用 top-hat 提取卡片自带的亮色描边 → 量外接框和
圆角半径 → 按几何重画 alpha，不靠颜色阈值猜（卡片浅绿渐变和灰壁纸的 RGB 距离
只有 ~32，任何容差都会同时漏进卡片和漏出背景）。

**多语言卡片素材（生活服务两张卡）**：一键打车 / 一键点餐都备了中 / 英 / 阿三张
`512×512` 透明圆角图，命名 `<场景id>_<语言>.png`（`one_tap_taxi_zh|en|ar.png`、
`one_tap_food_zh|en|ar.png`）。`cardArt.ts` 里用 `LANG_ART` 存成「一个场景一组图」：
- **场景中心缩略图固定用中文那张**（组内第一张），不走实拍图 —— 实拍图会随
  「上次跑场景时手机是什么语言」跳变，而产品要求缩略图恒定中文。
- **点缩略图展开的沉浸页（CardZoom 灯箱）一次陈列三张**，按中 → 英 → 阿顺序，
  每张带语言角标；阿语那张的角标走 RTL。
- 阿语文案的卡图必须真机切语言抓（`cmd locale set-device-locale ar-EG`），
  抓完记得把 `system_locales` 还回多语言列表；WinRT OCR 认不了阿语，
  校验以 `uiautomator dump` 的文本为准。

**批量采集重要日卡片**：`python tools/collect_important_days.py`（也可指定单个 id）。
串行触发「重要日卡片」分组的场景，每张真机卡片自动识别 + 裁切 + 抠图后按场景 id
存进卡片库，前端目录缩略图与「卡片实拍」面板会自动出现。`--status` 只看现状。

其中 **纪念日策划案卡片（anniversary）在 NOTE 系列机型上不支持**（实测轮播翻一圈
都不出卡），`main.py` 里给它标了 `unsupported_note = "NOTE 系列手机不支持"`：
前端目录打标、运行按钮禁用，采集脚本也跳过它。

**纪念日类卡片等待时长**：`desktop_wait_sec > 0` 的二次触发流程（纪念日动效卡等）
原本「回桌面等 60s + 亮屏等 8s」不够，卡片还没渲染完就截了图。现改为
`DESKTOP_WAIT_SEC = 90` / `LOCK_RENDER_SEC = 30`（`scenario_birthday.py` 顶部常量），
`main.py` 里两个纪念日场景的 `hidden.desktop_wait_sec` 也同步改成 90。
**不要调小** —— 这台 X6766 上等不够就是不出卡。

**输入法自动纠正兜底**：日历输入框常把 ASCII 名字纠成中文（实测
`Bday111760` → `B答应111760`），旧逻辑按 title 精确匹配找不到刚建的事件就整轮报错。
现在 `scenario_greeting._run_fast()` 在建事件前记下 `newest_event_id()`，
找不到就取 id 更大的最新那条事件（`_locate_after_seed()`），不再依赖标题文本。

**锁屏卡片取证**：重要日卡片是锁屏卡片，解锁后就没了。
`Runner.note_lockscreen(dev)` 在 `r.shot("锁屏卡片")` 那一刻把控件树文案和区域
存进 `r.lock_texts` / `r.lock_box`；`_confirm_fn` 先拿关键词比这份快照，命中就
从事件流里取当时那张锁屏截图（`_last_lockscreen_shot()`）裁切 + 抠图，
不会等回到桌面再补截（那时只剩桌面了）。

**构建前端**：`cd web-src && npm run build`（产物直接写进 `web/`）。
Vite 需要 esbuild 起子进程，若在某些受限环境里报 `spawn EPERM`，用
`npm run build` 并给该命令一次完整权限即可。

**adb daemon 日志目录**：内置 adb 36.0.0 起 daemon 时必定写 `<TEMP>\adb.log`。
某些机器上这个路径对 detached daemon 不可写，会报
`cannot open adb.log: Permission denied` 然后所有 adb 命令都连不上、设备「凭空消失」。
`main.py` 的 `_adb_devs()` 会在 `start-server` 真的失败时换到应用目录旁的
`_adb_tmp/`（见 `runtime_paths.adb_temp_dir()`）再试一次。注意不能用「Python 能不能
写 adb.log」来判断，实测 Python 能写但 adb 仍失败，必须看 start-server 的返回码。

**生日祝福卡片**（greeting）

1. 首次运行在「今天 + 1」建一个 fixture 测试事件（走一次日历 UI）
2. 之后只更新 fixture 的姓名/日期，不打开日历
3. 直接设置系统时间到生日当天，息屏等待、亮屏、截图锁屏卡片

**生日策划案卡片**（birthday）

1. 首次运行在「今天 + N 天」建一个 fixture「重要日 · 生日」事件
2. 之后只更新 fixture 的姓名/日期，不打开日历
3. 直接设置系统时间到生日前 3 天，息屏、亮屏
4. 锁屏出现「xx·生日 · 3 天后」策划案卡片

**起床闹钟延迟卡片**（wake_alarm_delay · 时间管理）

1. 刷机后首次：系统时间调到周三 22:00，保持亮屏 10 分钟，生成正常使用/窗口数据
   （参数「刷机预热」，日常已有数据可设为 0；只设置时间，不做额外预热校验）
2. 通过系统 `SET_ALARM` intent 直接创建并启用每天 04:01 的闹钟（不打开时钟 App）
3. 系统时间调到周三 23:39，**息屏等待 60 秒**到 23:40，再亮屏
4. 23:40 截图锁屏；没看到卡片则解锁并展开通知栏再确认一次

> 闹钟会留在手机里，如不再需要请在时钟 App 里关闭；反复测试可能累积同一时间的
> 闹钟，请定期清理。

**Mock 触发（三张时间管理卡片通用）**

三个时间管理场景的参数列表第一项都是「触发方式」，可选：

| 选项 | 行为 |
| --- | --- |
| 真实触发（改时间 + 建闹钟） | 上面各节描述的完整流程，会真的改系统时间、建闹钟、息屏等待 |
| Mock 触发（TransAtomicBrain 一键出卡） | 装测试 App → 点对应的 mock 按钮 → 回桌面即出卡，**不改系统时间、不建闹钟、不息屏等待** |

Mock 触发对应关系：

| 场景 | Mock 按钮 | 卡片 |
| --- | --- | --- |
| 起床闹钟延迟 `wake_alarm_delay` | MOCK 睡得有点晚卡 | 睡得有点晚 / 要将 07:30 的闹钟延后吗？ |
| 提前打开提示 `alarm_early_prompt` | MOCK 工作日开闹卡 | 明天是工作日 / 要开启明天的闹钟吗？ |
| 提前关闭提示 `alarm_early_close` | MOCK 休息日关闹卡 | 明天休息日 / 要关闭明天的闹钟吗？ |

Mock 触发流程（`scenario_atomic_mock.py`）：

1. 检查 `com.transsion.atomicbrain` 是否已安装；未装则从网络共享装
   `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\TransAtomicBrain_full_signed.apk`
2. `am start -n com.transsion.atomicbrain/.debug.Test` 打开调试页
3. 按 resource-id 点击对应 mock 按钮（`btn_mock_early_wakeup_alarm_delay` /
   `btn_mock_early_alarm_open` / `btn_mock_early_alarm_dismissal`）
4. 唤醒 → 上滑解锁 → 回桌面，等待并截图确认卡片（最多 30 秒）

> 注意：点完 mock 后调试 App 仍在前台，且屏幕常常已经熄灭或上锁；直接按 HOME
> 只会落到通知栏黑图。脚本内部已按「唤醒 → 上滑解锁 → HOME」的顺序处理。
> 也可以命令行直接跑：`python scenario_atomic_mock.py delay|open|close`。

**提前打开提示卡片**（alarm_early_prompt · 时间管理）

1. 创建每天 **04:05** 闹钟，然后在时钟 App 列表里把每日闹钟**关闭**（保留闹钟行）
2. 系统时间调到周日 **19:09**
3. 先**息屏等待 60 秒**，再亮屏解锁并**保持亮屏等待 60 秒**
4. 之后桌面「智慧建议」出现
   「明天是工作日 / 要开启明天的闹钟吗？」
5. 截图 → 前端确认

> 智慧建议是轮播/按天触发的：第一次最容易看到这张卡，重复跑同一天可能轮播到
> 「17 XOS」「Folax」等其他建议；测试多次时建议清理时钟 App 里多余的 04:05 闹钟。

**提前关闭提示卡片**（alarm_early_close · 时间管理）

1. 创建每天 **04:05** 闹钟，并保持每日闹钟**开启**
2. 系统时间调到周五 **19:09**
3. 先**息屏等待 60 秒**，再亮屏解锁并**保持亮屏等待 60 秒**
4. 之后桌面「智慧建议」出现
   「明天是休息日 / 要关闭明天的闹钟吗？」
5. 截图 → 前端确认

**一键打车卡片**（one_tap_taxi · 生活服务卡片）

1. 触发前检查 **Yango**（`com.yandex.yango`）是否已安装
   - 已安装：直接继续
   - 未安装：从网络共享直接装
     `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\yango_full.apk`
     （329467629 字节，普通 APK）→ `adb install -r -t -d <路径>`
2. 任何时间发送 `AppSuggestEvent`，`app_list=["com.yandex.yango"]`
3. **发完立刻回桌面**，在智慧建议小部件里**实时轮询**有没有出卡
   （参数「实时检查」，默认 10 秒）。窗口内一出现就收工，不干等满。
   卡片文案三语都认：
   - 中文 `出行时间` / `差不多该出发了`
   - 英文 `Ride Hailing` / `Time to get a ride`
   - 阿拉伯语 `طلب سيارة أجرة` / `حان وقت الحصول على رحلة`
4. **10 秒内没出卡**：清空 `launcher3` / `atomicbrain` / `atomiccore`
   三个包的数据（`pm clear`），等桌面重建后**按原步骤整轮重试一次**
   （回桌面亮屏 → 再发一次 `AppSuggestEvent` → 再实时检查 10 秒）。
   两轮都不出卡才判失败，提示检查 App 登录、系统时间与网络。
5. 桌面出现一键打车卡片 → 截图确认

**一键点餐卡片**（one_tap_food · 生活服务卡片）

1. 触发前检查 **foodpanda**（`com.global.foodpanda.android`）是否已安装
   - 已安装：直接继续
   - 未安装：从网络共享装
     `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\foodpanda.apk`
     （129913559 字节）。**这个文件是 XAPK**：内含 `manifest.json` +
     base `com.global.foodpanda.android.apk` + 19 个 `config.*.apk` 分包，
     **没有 AndroidManifest.xml**，所以 `adb install` 必然报
     `INSTALL_PARSE_FAILED_UNEXPECTED_EXCEPTION: ... AndroidManifest.xml`。
     脚本检测到 `manifest.json` 会自动解包到临时目录，按 base → ABI → 密度 →
     语言 的顺序，用 `adb install-multiple -r -t -d <20 个 apk>` 一次装完，装完删临时目录。
2. 午餐 **10:45~13:00**、晚餐 **17:00~19:00** 才会出现；场景会先把系统时间设到参数
   指定的窗口内时间
3. 发送 `AppSuggestEvent`，`app_list=["com.global.foodpanda.android"]`
4. **发完立刻回桌面**实时轮询（默认 10 秒），卡片文案三语都认：
   - 中文 `点餐时间` / `挑份喜欢的，准时开饭`
   - 英文 `Food Ordering` / `Time to grab a bite`
   - 阿拉伯语 `طلب الطعام` / `حان وقت تناول لقمة`
5. **10 秒内没出卡**：同样清缓存（`launcher3` / `atomicbrain` /
   `atomiccore`）后按原步骤整轮重试一次；两轮都不出才判失败。
6. 桌面出现一键点餐卡片 → 截图确认

### 生活卡片（导航 / 听歌 / 视频 / 音乐 / 听书）

这五张卡在分组 **`生活`** 下，共用 `scenario_life_card.py` 一套实现，差异全在
模块顶部的 `CARDS` 字面量里（包名、规则号、时长门槛、时间窗、是否需要耳机）。

| 场景 id | 卡片 | 规则 | 前置条件 |
| --- | --- | --- | --- |
| `navi_amap_widget` | 高德通勤卡（查路线 / 回家 / 去公司） | 10057 | 高德已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `qqmusic_played_widget` | 我喜欢（真机文案「喜欢」） | 10044 | QQ 音乐已装 + 前台满 30 分钟 + 没插耳机 + 没在放歌 |
| `video_recent_widget` | 为你推荐 / 精彩视频 | 10102 | 白名单视频 App 之一 + 当天出卡 < 3 次 + 没在放视频 |
| `music_recent_widget` | 为你推荐 / 专属音乐 | 10043 | 白名单音乐 App 之一 + 没插耳机 + 没在放音频 |
| `ximalaya_audiobook_widget` | 最近订阅 / 暂无已订阅的专辑 / 发现专辑 | 10056 | 喜马拉雅已装 + 前台满 30 分钟 |

听歌卡为什么不用 10023（`QQ_MUSIC`，耳机分支）：那条规则的 `active_abilities` 是
**18（HeadsetPlug）**，只认耳机插拔事件，必须投 `HEADSET_PLUG` 才会被评估；而且它还要
ability 19（`AppUsagePeriod`，跨天的习惯使用时段），测试机上攒不出来。10044
（`QQ_MUSIC_HABIT`）的 `active_abilities` 是 **9（AppSuggest）**，发 `AppSuggestEvent`
就会评估，只要攒够前台时长就能过，所以本模块走 10044、并把 `trigger` 设成 `app`。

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

**三个真机上必须知道的坑**（改这个模块前先看，全是踩过的）：

1. **`sb=` 列表里最后一个编号才是失败的那个**，前面的都是已经通过的。
   所以 `not match:sb=9,13,22,26 ruleId=10057` 的意思是「9/13/22 都过了，
   卡在 26（前台时长）」，而不是「9 一开始就失败」。模块里的 `_fire_probe()`
   按这个语义取 `blocked`，`_handle_blocker()` 再按编号做对应补救
   （22 → 日期推到下一天，26 → 保持前台攒时长，18 → 投 HEADSET_PLUG，
   29 → mock 国家码，57 → 暂停播放）。
2. **brain 的 `AppUsageCollector` 只在 App 失焦时结算会话**。保持前台不切走
   时 usage 一直是上一次结算的旧值（实测卡在 19468 二十多分钟不动），
   跳系统时间也刷不出来（`cmd alarm set-time` 之后 usage 完全不变）。
   所以 `_accumulate()` 结尾必须发一次 `KEYCODE_HOME`，这一步不能省。
3. **国家码必须是 CN**。五张卡都带 ability 29 `CountryArea CONTAIN ["CN"]`，
   而真机出厂 OOBE 国家是 `NG`（`persist.tr_oobe.country`，**只读、setprop 会失败**）。
   厂商在 `com.example.tpk.client/.CloudActivity`「调试功能」页留了 Mock 国家码入口
   （`et_mock_country` + `btn_save_dev_options`），写进 SharedPreferences 由
   `DeviceInfoHelper.getCountry()` 优先读走 —— 但**有静态缓存，写完必须
   `am force-stop com.transsion.atomicbrain` 重启才生效**。
   `ensure_country_cn()` 把这一整套（含转竖屏）都做了。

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

> 安装全程只用网络共享上的安装包，不需要任何 Google 账号密码；后端装完用 `pm path`
> 校验，两个 App 都已在 X6765 上实测装好并成功触发卡片。
> 共享上的旧 `yango.apk`（195772416 字节）是上传中途截断的坏包，已被 `yango_full.apk` 取代。

### 火车卡片（首次展示 / 改签 / 待出行接驳）

三个场景在 **`生活`** 分组下，共用 `scenario_train_card.py`，差异在 `--kind`
（`first` / `change` / `transfer`）。

| 场景 id | kind | 卡片 | 本机状态 |
| --- | --- | --- | --- |
| `train_first_show` | `first` | G3357 / 重庆北 → 成都东 / 06:40 PM | ✅ 出卡 |
| `train_change` | `change` | 同上（日期换成改签后的那天） | ✅ 出卡 |
| `train_transfer_ride` | `transfer` | 火车出发提醒 + 接驳 | ❌ 需 FANS ROM |

**火车卡不走 `AppSuggestEvent` 规则**，规则目录（`assets/rule/*.json`，81 个文件）
里根本没有火车规则。它是一条独立的短信管线：写 12306 短信 → `SmsDataPercept`
观察者扫到 → `SmsRegexExtractManager` 用 `struct_train_cn_trip_generic` 正则解析
→ `SmsExtractEvent` → `EventManager.saveTrainBooking` → `TrainUtils.saveTrainData`
入库 → 之后靠 `TimeTickEvent` 每分钟驱动 `checkTrain()` 到点发 intent。

**时间轴**（以发车 18:40 为例，两个时刻都算好了才出卡）：

    12:25  写短信（必须落在发车前 6 小时内，否则 saveTrainData 不入库）
    15:40  派发 TimeTickEvent → checkTrain 命中 depart-3h → 出卡

**四个必须知道的坑**（全是真机试出来的，改这个模块前先看）：

1. **发件人不能写 `12306`。** `TrainUtils.saveTrainData` 里有一条
   「`!IS_FANS_ROM && FANS_SENDER_SET.contains(senderId)` → 打日志后 **return**」，
   而 `TrainUtils.init()` 硬编码 `FANS_SENDER_SET.add("12306")` —— 也就是说
   在这台非 FANS ROM 的机器上，发件人填 12306 反而不入库，填 `10690300` 之类的
   普通号码才会入库。日志分别是 `saveTrainData:not fans rom,but 12306 train.`
   （丢弃）和 `saveTrainData: departTime=... size=1`（入库）。
2. **去重只看车次号、不看日期。** `saveTrainData` 遍历 `TRAIN_SET`，拿到缓存里的
   `train_no` 跟当前的比，相同就 `saveTrainData:has cache trainNo=<x>` 直接 return
   （反编译 `classes16.dex` 字节 218-286 确认过）。所以换一天写短信照样被拦。
   唯一可靠的清法是借 `checkTrain` 自己的过期清理：「当前时间 − 发车时间 > 1 小时」
   的行程会被移出 `TRAIN_SET`。模块在第二轮重试前会把时间推到旧行程发车 1 天后，
   派一次 `TIME_TICK` 让它自己清。`CLEAR_TRAIN_CHECK` 那条 mock 通道清的是
   `TrainChinaUtils` 的 `TRAIN_CHECK_DATA_CHINA`，本机走的是 `TrainUtils` 的
   `TRAIN_CHECK_DATA`，**清不到**，只能当尽力而为。
3. **出卡时刻是发车前 3 小时，不是 6 小时。** `checkTrain` 里
   `v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)`：`v13` 为真才判
   `depart-6h`（主卡）和 `depart-4h`（检票口），`!v13` 判的是 `depart-3h`
   （走 `sendIndiaTrainIntent`，但渲染出来的还是 `AITIPS_Train_Reminder`，
   文案与主卡一致）。所以「3 小时」这个数字恰好跟 FANS 无关，是本任务能跑通的关键。
4. **必须手动派发 `TimeTickEvent`，且只能走 `RuleMockService`。**
   `am start-foreground-service -n com.example.tpk.client/.RuleMockService
   -a core.intent.action.DISPATCH_EVENT --es data_type TIME_TICK
   --es action_type listener --es json_data '{}'`。
   改用 `com.transsion.atomicbrain/.debug.DebugService` 会报
   `Error: Not found; no service started`。

**接驳卡为什么出不来**：`AITIPS_Transfer_Ride` 只由
`TrainChinaCardPublisher.sendTransferRide` 发出，它的唯一上游是
`TrainChinaUtils.syncFansTripCards` ← `checkTrainOnWorker` ← `TrainChinaUtils.checkTrain`，
而 `EventManager.onBusEvent(TimeTickEvent)` 用 `shouldRunChinaTrainPipeline()`
（这个方法体就是 `return FeedbackUtils.IS_FANS_ROM`，smali 只有两条指令）
在国内线 / 国际线之间分流。非 FANS ROM 上永远走 `TrainUtils.checkTrain`，
China 那条线一步都不执行。`removeRefundedTrain`（退票消失）与 `cancelTrainData`
（停运取消）同样被这个开关门控，所以这三样在本机都做不到。
`persist.sys.fans.support` 是只读属性，`setprop` 报
`Failed to set property ... See dmesg for error reason`；`debug.feedback.user2fans`
虽然能 setprop 成功，但 brain 的 dex 里根本没有这个字符串，不是它认的 key。

模块对这三种情况的态度不一样：`first` / `change` 照常跑完整流程并盯卡；
`transfer` 一进 `run()` 就探测 `persist.sys.fans.support`，不为 `1` 直接抛
带原因的 `UiError`，同时在 `main.py` 里挂 `unsupported_note`，让前端提前标
「此机型不支持」，不假装成功。

**车次是怎么定的**：用户给的 `G3357 重庆北 18:40 开往成都东` 已用 12306 官方接口
核实过 —— `search.12306.cn/search/v1/train/search?keyword=G3357` 在多个日期都返回
`from_station=日照, to_station=成都东, train_no=47000G335701`（每天都有）；
`kyfw.12306.cn/otn/czxx/queryByTrainNo` 的 23 个站里，站序 16 = 重庆北
（arrive 18:32 / depart **18:40**），站序 23 = 成都东（21:38）。

**短信模板的正则依据**：三条模板都能被 brain 的 Kotlin 正则命中，其中购票那条是
`struct_train_cn_trip_generic`，实测抽出
`{'departdate':'10月25日','trainno':'G3357','seat':'06车11C','departure':'重庆北站','departtime':'18:40','arrival':'成都东'}`。
改签走 `struct_train_cn_change`（`scene=train_change`）。正文里的半角冒号由
`scenario_courier.insert_sms()` 负责转义成 `\:` —— 和快递卡是同一套注入手法。

**卫星通话卡片**（satellite_call · 玩机技巧卡片）

1. 前置检查：`getprop ro.tr_telephony.satellite.support` 必须输出 **1**，
   否则场景直接中止并提示「不支持卫星通话」
2. 确认 `settings get global satellite_mode_enabled` 为 **1**；不是 1 时自动置 1
3. 确认 `settings get global os_island_play_card_switch` 为 **1**（玩机技巧卡片开关）
4. `pm clear com.transsion.atomicbrain` 清理原子化模拟器
5. 先把系统时间设到 **09:58**，再断开 Wi-Fi / 数据 6 秒并重新连接
6. 把日期推到 **+3 天**、时间设为 **09:59**，保证从网络重连到 10:00 是 **>72h**
7. 回桌面保持亮屏，等待 **10:00** 正常触发
8. 桌面/锁屏出现卫星通话智慧建议卡片 → 截图确认

> 实机结论：X6766 上 support=1、satellite_mode_enabled=1、
> os_island_play_card_switch 原为 0 已置 1；清理 + 09:58 重连 + 日期 +3 天 +
> 10:00 后，桌面智慧建议仍显示「17 XOS」/「早上好·新闻晨报」，锁屏和通知栏
> 也没有卫星通话卡片。该卡片是桌面智慧建议，不是「玩机技巧」App 里的内容。
> X6765 的 support 为空，不满足条件 1。

**体验报告卡片**（monthly_summary / yearly_summary · 体验报告卡片）

1. 月度总结：目标时间 = **下个月的第二个周一 08:59**（例：11-04 → 12-14 08:59）
2. 年度总结：目标时间 = **当年 12 月 25 日 08:59**
3. 极速直设系统时间 → **息屏 60 秒** → 上滑解锁 → 等待 **90 秒**让卡片渲染 → 截图确认

**跨国 / 跨城卡片**（cross_region · 位置感知卡片）

`method` 可选四种：

| method | 做法 | 结果 |
|---|---|---|
| `mock_country` | 直接发 LocationEvent，`json_data={"country_code":"IN","city_code":""}` | 跨国卡片 |
| `mock_city_1148` | 同上，`city_code="1148"` | 跨城卡片 · 德里 |
| `mock_city_1057` | 同上，`city_code="1057"` | 跨城卡片 · 新德里 |
| `location` | 真实改定位：上海 (31.230416,121.473701) 亮屏 `wait_min` 分钟 → 新德里 (28.6139,77.209) 亮屏 `wait_min` 分钟 → 上滑回桌面 | 跨国 / 跨城卡片 |

- 发事件用 `am start-foreground-service -n <组件> -a core.intent.action.DISPATCH_EVENT`，
  组件由 `cmd package query-services --brief` 查出（XOS 17 的分块输出也认）
- `location` 路径用 test provider 打点：`appops set 2000 android:mock_location allow` →
  `add-test-provider gps` → `set-test-provider-location` → `set-test-provider-enabled gps true`
- 收尾必须**先 `remove-test-provider gps` 再重开一次定位开关**（`settings put secure location_mode`
  先 0 再恢复原值）。顺序反了会让 gps provider 变成「不是 test provider」，之后 add/remove
  全部失效，mock 坐标就永久留在 `dumpsys location` 里（X6765 实测）

**停电预警卡片**（power_outage_warning · 停电建议）

> **默认走直投，不需要 root、不需要联网、不需要 KPLC 公告。** 把
> `AITIPS_Power_outage` 的 intent 连同 TPK 渲染字段丢给 atomicbrain 的
> 调试服务（`action_type=mock_json` + `data_type=MOCK_INTENT`），TACS 按
> `serviceId=64379` 从 APK 预置目录加载 TPK 渲染成卡 —— 改个时间、几秒出卡，
> 三语言实测都是第 1~2 屏命中（见下面的「直投主路」）。
>
> 下面这一整套 root 流程（常住区注入 + KPLC 公告匹配）仍然保留，作为
> 「只走真实链路」模式；它才是真正复现用户使用路径的做法，但要 **root 版
> 设备**（`adb shell id` 要是 `uid=0(root)`）。要向
> `com.transsion.tranradionet/.tce.TceService` 发 action，该服务受 `signature|privileged`
> 的 `START_TCE_SERVICE` 保护，普通 `shell` 用户会被拒。

#### 直投主路（`mode=mock`，默认）

`scenario_power_outage.py` 的 `run(..., mode="mock")` 只做四件事：

1. `pm clear com.transsion.launcher3` + `pm clear com.transsion.atomicbrain`
   —— 清掉轮播里别的高优先级卡（应用文件夹 / Ximalaya / 早报）和曝光计时，
   不清的话这张卡常排在第 2、3 位，第一屏根本看不见
2. 系统时间调到目标日 11:49（极速直设，`settings put global auto_time 0` + `cmd alarm set-time`）
3. `am start-service -n com.transsion.atomicbrain/.debug.DebugService -a brain.intent.action.DISPATCH_EVENT
   --es action_type mock_json --es data_type MOCK_INTENT --es request_id <rid>
   --es json_data <base64> --ez json_b64 true`
4. 回桌面，在智慧建议小部件里竖滑找卡（`card_inject.find_card_by_swipe`）

载荷里 `businessData.data` 必须同时放 `intentID` 和渲染字段，键名照抄 TPK
`pages/index.json` 的 `@data/*`：

| 语言 | tvTitle | tvDate | tvTimeRange | tvSubtitle |
|---|---|---|---|---|
| 中文 | 停电预警 | 明天 | 09:00-17:00 | 请提前做好电力储备 |
| 英文 | Power Outage Alert | Tomorrow | 09:00-17:00 | Prepare backup power in advance |
| 阿拉伯语 | تحذير انقطاع التيار | غداً | ٠٩:٠٠-١٧:٠٠ | يرجى تجهيز مصدر طاقة احتياطي مسبقاً |

阿语下时间会被 TPK 渲染成阿拉伯数字并带 RTL 方向标记（`⁦٠٩:٠٠⁩-⁦١٧:٠٠⁩`）。

**四个必踩的坑**（都实测过，写在 `card_inject.py` 的模块 docstring 里）：

1. **只能 `am start-service`**。`start-foreground-service` 会因为 DebugService
   没调 `startForeground()`，5 秒后抛 `ForegroundServiceDidNotStartInTimeException`
   并弹「Application Error」抢焦点。
2. **载荷必须 base64**。明文 JSON 的引号会被 PowerShell → adb → 设备 sh 三层解析吃掉，
   报 `org.json.JSONException: Unterminated object`。
3. **`json_b64` 是布尔，要用 `--ez`**。字节码是 `Bundle.getBoolean("json_b64")`，
   用 `--es` 传字符串永远进不了解码分支（表现是 `eventData=null`）。
4. **渲染字段放 `businessData.data`**。放顶层 `cardData` 会被原样透传但不参与渲染，
   卡片退回 TPK 默认占位。

真机实测（X6878 / Android 17 / 1208x2644）：中文第 1 屏、英文第 2 屏、阿语第 2 屏命中，
单轮耗时约 10~30 秒（含两次 `pm clear`）。

#### 真实链路（`mode=real`，需 root）

流程（全程联网）：

1. 检查 root（不是 `uid=0(root)` 直接报错，别浪费后面几分钟）
2. 确认联网（ping `8.8.8.8`）
3. 时区改内罗毕、国家改 KE：`setprop persist.sys.timezone Africa/Nairobi` +
   `setprop persist.tr_oobe.country KE`
4. 先解锁回桌面 —— **`pm clear` 会清掉「今天首次解锁」标记，所以第一次解锁必须留给真正的触发**
5. **系统时间先调到目标日 11:49**（极速直设）——顺序很关键，见下面的「两个隐蔽前提」
6. 把 GPS mock 到内罗毕（`-1.286389, 36.817223`）—— 见下面的「两个隐蔽前提」
7. 注入内罗毕常住区证据（等价于 `设置常住区-0727.bat`，纯 adb 实现）：
   `pm grant` 定位权限 → `location_mode 3` → `SET_COUNTRY_OVERRIDE ke` →
   `RESET_COUNTY all` → 连灌 5 个已完成夜晚（前 1~5 天 23:00 EAT）的
   `INJECT_COUNTY_LOC --ef lat -1.286389 --ef lng 36.817223` → **补一个
   `time_ms=now` 的当前点位** → 等 10 秒 → `DUMP_COUNTY` 读
   `evidence dates=5` / `current points=N` → `QUERY_COUNTY --es business_id power_outage_alert`
8. `pm clear com.transsion.atomiccore` + `pm clear com.transsion.atomicbrain`
9. 息屏 60 秒 → 亮屏 → 上滑解锁 → 等卡片
10. `finally` 里还原 mock 定位（先 `remove-test-provider gps` 再 toggle `location_mode`，
    顺序反了 provider 会卡死）

**两个隐蔽前提（踩过坑，务必按这个顺序）**：

1. **证据日期是相对「设备当前日期」算的**。同样注入 `10-10~10-14` 这 5 夜，设备日期还在
   `11-05` 时 `DUMP` 也报 `evidence dates=5`，但 `TceCountyResidentMgr` 会说
   `resident=null/NONE`（夜里被 `cleanupExpiredGeoCache removed=2` 清掉了）。把设备时间拨到
   `10-15` 之后，**同样是这 5 夜**立刻变成 `resident=KE-30/HIGH`。所以必须先设时间再注入证据，
   反了就白跑。
2. **`dumpsys location` 的 last location 必须在内罗毕**。设备默认停在重庆
   （`last location=Location[network 29.677337,106.673920 ...]`），`resolveCounty` 会打
   `country mismatch profile=KE geocodeCountry=CN admin=Chong Qing Shi` →
   `status=COUNTY_RESOLVE_FAILED`，而且会写 **negative cache**
   （之后几次 `resolveCounty: negative cache hit` 都返回同一条），把注进去的 resident 证据整个丢掉。
   先 mock 到内罗毕（或至少补一个当前点位让 `current points>0`）才能让 GEO 反查落到 KE。

**真正的卡点不是清包、也不是时间，而是常住区（County Resident）**：

- 规则 `64379`（`AITIPS_Power_outage_warning`）的 5 条 ability 里 `29 = CONTAIN "KE"`
  要求常住区在肯尼亚。设备默认解析成 `recommendType=CURRENT, recommend=CN-CQ/重庆`，
  于是 `BlackoutIntent` 拿 `keywords=[重庆, CN-CQ]` 去查 KPLC，必然 `no matched outage`。
- **GPS mock 单独用不够，但它是必要的**：test provider 只改 `dumpsys location` 的
  `last location`，`TceCountyResidentMgr` 用的是自己 ingest 的「夜间证据」；可要是
  `last location` 停在重庆，`resolveCounty` 会因 `country mismatch` 写负缓存并把证据全丢。
  两个一起上才行：先 mock 到内罗毕，再灌 5 个夜晚。
- 注入完 5 个夜晚 + 当前点位后才变成 `recommendType=RESIDENT, recommend=KE-30/Nairobi`，
  `BlackoutIntent` 改成 `keywords=[Nairobi, KE-30]`，才查得到公告。

规则 64379（从 APK 的 `assets/rule/AITIPS_Power_outage.json` 解出）：

| ability | 条件 | 含义 |
|---|---|---|
| 1 | `EQUAL true` | 解锁触发 |
| 2 | `RANGE 08_00_00~23_59_59`（`time_type=DAY`） | 只在白天 8:00~23:59 |
| 36 | `EQUAL 1`（`after_hour=08`） | 当天 8 点后**第一次**解锁 |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 22 | `EQUAL 1` | 每天最多 1 次 |

同族另外两张卡（同一 APK 目录、`conflict_group: kplc_power_outage_active`，都已实现，
见下面的「停电省电提醒卡片 / 停电恢复卡片」）：
`AITIPS_Power_outage_saving.json`（64380，abilities 33/29/51/31：时段 + KE + 未充电 + 电量 ≤49%）、
`AITIPS_Power_outage_restoration.json`（64381，abilities 33/29/21：时段 + KE + 60 分钟间隔）。

**目标日期为什么是 2026-10-15**：KPLC 接口只返回近几天数据，且按 `area` 精确匹配几乎全空
（`area=Nairobi` / `area=Kiambu` 都 `total:0`），卡片实际是按 `region` 里的 `Nairobi` 匹配。
扫过 60 天历史后，`2026-10-15` 的次日恰有一条 `region="NAIROBI REGION"` /
`area="PART OF PANGANI"` / `06:00~14:00 UTC` 的公告，正好显示成卡片上的「明天 / 09:00-17:00」。
可用日期还有 10-01、10-10~10-15、10-23~10-31、11-02~11-04、11-06。

**判定卡片出没出**：优先看桌面控件树里有没有「停电预警」；**如果第一屏被别的卡片
（实测英语环境下是 Premier League）占了**，就退一步查 logcat —— 按下面顺序找第一个命中的行，
**取最靠前的那个证据**（`handleGetTpkPackage, serviceId: 64379` 最干净；`remoteList:` 那种整行
会同时含早安卡，看着像别人出卡）：

1. `handleGetTpkPackage, serviceId: 64379` —— 原子化按这个 serviceId 去取 TPK
2. `generateCardView loadView call: 0-...AITIPS_Power_outage` —— 已经在建视图
3. `onShow ServiceInfo(...AITIPS_Power_outage)` —— 展示过
4. `displayMap: [0-...AITIPS_Power_outage` / 兜底 `AITIPS_Power_outage`

实测：中文在第 25 秒从控件树直接看到「停电预警」；英语第 4 秒就在桌面命中 `Outage Alert`；
阿拉伯语第 12 秒走 logcat 兜底判定为「已派发到智慧建议轮播」。

三语言卡片实拍素材（512×512 透明圆角，裁自真机出卡那一屏的 `(639,238)-(1125,724)`）：
`web-src/public/cards/power_outage_{zh,en,ar}.png`，在前端按「灯箱三语并列」陈列。

**停电省电提醒卡片**（power_outage_saving · 停电建议）

> 同样需要 **root 版设备**（要 `setprop persist.*`、`pm clear`、`dumpsys battery`）。

规则 64380（`AITIPS_Power_outage_saving`，与预警卡共用 intent，靠
`businessData.tvData.tvTitle` 区分）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发（到点就触发） |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 51 | `EQUAL false` | **不在充电** |
| 31 | `EQUAL 49` | **电量 ≤ 49%** |

流程（全程联网，用户 m08836 指定）：

1. 检查/安装 `TransAtomicBrain_full_signed.apk`（版本 17.11.00.104 起才有 KPLC debug 区）
2. 时区改内罗毕、国家改 KE
3. **系统时间先调到目标日 12:29**（见下面「日期框自动带当天」）
4. 先解锁回桌面 → `pm clear atomiccore` + `pm clear atomicbrain`
5. `am start -n com.transsion.atomicbrain/.debug.Test`，滑到底部的「KPLC 停电卡片 debug」区
6. 确认 `et_kplc_area = MATASIA`、`et_kplc_date = 目标日`（都是自动带出来的，**不要手输**）
7. `dumpsys battery set level 30` + `set status 1` + **`unplug`**（只 set status 1 不够，
   `usb powered` 仍是 true 时规则 51 不成立）→ 点「Mock 电量=30」
8. 点「查询 KPLC API」，等 `text_kplc_result` 出现公告（含「未查询到」直接报错）
9. 时间拨到 **12:30**（落在停电区间内）→ 息屏 10 秒 → 亮屏上滑解锁 → 出卡
10. `finally` 里 `dumpsys battery reset` —— **不还原会污染后面所有跟电量相关的判断**

默认目标日 **2026-09-18**、区域 **MATASIA**：KPLC 该日有一条
`area="MATASIA, OLOIKA, NKOROI"` / `05:30~14:00 UTC`（= 08:30~17:00 EAT）的公告，
12:30 在停电中、16:30 在结束前 2 小时。

**停电恢复卡片**（power_outage_restore · 停电建议）

规则 64381（`AITIPS_Power_outage_restoration`）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发 |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 21 | `SMALLER 60 MIN` | 两张恢复卡之间至少 60 分钟 |

流程与省电卡相同，区别只有三点：

1. **不 mock 电量**（规则 64381 根本不看电量/充电状态）；
2. 时间拨到 **16:30**（公告结束前 2 小时），而不是 12:30；
3. **进流程第一件事就 `dumpsys battery reset`**。三张停电卡同属
   `conflict_group: kplc_power_outage_active`，先到的会把后来的 DROP 掉。
   上一轮省电卡留下的电池 mock 是**持久的**（`dumpsys battery set` 会一直覆盖真实电量），
   不清就会让省电卡一直先出，日志里能看到
   `TAB.BlackoutIntent: sendIntent: blocked by conflict_group, scenario=RESTORATION`。

**两条真机上踩出来的通用前提**：

1. **先设系统时间，再 `am force-stop` + `am start` 重启调试 App**。KPLC 日期框的默认值取的是
   「设备当天」，这样日期就自动是 `2026-09-18`，**完全不用手输** —— 键盘一弹出整个 KPLC 区块
   会滚出屏幕（`dumpsys input_method` 里 `mServedView=null`），此后再按记住的坐标点第二个
   输入框必然点错（实测把日期写进了 area）。
2. **`dumpsys battery set` 是持久的**，只有 `dumpsys battery reset` 能还原。跑完必须 reset。

判定出卡：先看桌面控件树里的卡片文案（中 `省电建议` / `电力恢复时间`、英 `Save Power` /
`Power Restoration`、阿 `توفير الطاقة` / `استعادة الطاقة`）；第一屏被别的卡占位时退一步查
`logcat -d -s TpkServiceCardProvider:D` 里带 `tvTitle` 且含对应语言关键词的行。
**注意日志会截断长标题**（阿拉伯语 `توفير الطاقة` 打成 `توفير ال***`），所以 logcat 侧要用
短词（`توفير` / `استعادة`）而不是完整标题。

三种语言实测（X6765 root 版，每轮 17~18 步 `ok: true`）：
中文 `省电建议` / `电力恢复时间`、英语 `Save Power` / `Power Restoration`、
阿拉伯语 `توفير الطاقة` / `استعادة الطاقة`，全部在第 0 秒就从控件树命中。

**快递服务卡片**（courier_parcel · 出行&快递服务）

两条路，一主一备：

- **主路（mock 直投，实测三种语言各出卡一次，几秒完成）**：把一条 `MockIntentEvent`
  直接投给 `com.transsion.atomicbrain/.debug.DebugService`，它转手交给
  `TACS-ServiceDispatchManager`，TACS 按 `serviceId=03074` 找到 **APK 里预置的**
  TPK `com.transsion.atomicbrain.aitips.pickup`（日志 `loadTPK: dir=.../files/tpk/03074`）
  渲染成卡。这条路**不碰短信、不碰 SmsDataPercept、不碰规则引擎**，文案由我们填。
  ```
  am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
    -a brain.intent.action.DISPATCH_EVENT \
    --es action_type mock_json --es data_type MOCK_INTENT \
    --es request_id <任意> --es json_data <BASE64> --ez json_b64 true
  ```
  四个必踩的坑：
  1. **只能 `am start-service`**，不能 `start-foreground-service` —— DebugService 不调
     `startForeground()`，用 foreground 会在 5 秒后抛
     `ForegroundServiceDidNotStartInTimeException` 并弹「Application Error」抢焦点。
  2. **JSON 必须 base64，且开关是 `--ez json_b64 true`（布尔）**。`--es json_data
     '{"k":"v"}'` 经 PowerShell→adb→设备 sh 三层解析会把双引号吃掉，报
     `JSONException: Unterminated object`；写成 `--es json_b64` 则
     `Bundle.getBoolean("json_b64")` 拿到 false，base64 不解码。
  3. **渲染字段必须放进 `businessData.data`**。放顶层 `cardData` 无效，卡片会退回 TPK
     默认占位 `A1-2345 / Delivery Notice / Pickup code / View Details`。
  4. 四个字段：`suggestion_title`（**大字**，取件码本身）/ `suggestion_subTitle`（上标题）
     / `suggestion_secondary_subTitle`（小字说明）/ `image_suggestion_icon`（按钮文案）。

- **备路（插短信，还原用户口径的四步流程，但当前固件下几乎不出卡）**：往短信库插一条
  短信，让 `taps_p_SmsDataPercept` 读到并派发。断点见下方引用块。

`mode=auto`（默认）先走备路四步，解锁后盯 10 秒；没出卡就自动走主路兜底，再盯 12 秒。
`mode=mock` 跳过发短信与息屏，改完时间直接投卡（调试用，5 步出卡）。

四步流程（备路，用户口径 m00524 / m00781）：

1. **改时间 → 17:16**
   `settings put global auto_time 0` + `cmd alarm set-time <epoch>`（极速路径）。
2. **发短信**（插 `content://sms/inbox`，正文用英文验证码模板）
   ```
   appops set com.android.shell WRITE_SMS allow
   content insert --uri content://sms/inbox \
     --bind 'address:s:+8619923975071' \
     --bind 'body:s:(Kilimall) Your verification code is 3375 (valid for 15 minutes). Do not share this code.' \
     --bind 'restricted:i:0' --bind 'date:l:<17:16 的 epoch_ms>' --bind 'read:i:0'
   ```
   插完立刻看 `logcat -d | grep SmsDataPercept`，必须出现
   `syncNewSms: done trigger=observer candidates=1 dispatched=1` —— 没有这句后面必然出不了卡。
3. **改时间 → 17:58**（发完等 42 分钟，参数「发完等」可调）。
4. **息屏 2 分钟 → 上滑解锁 → 回桌面**
   `input keyevent 223`（KEYCODE_SLEEP），确认 `mWakefulness=Asleep` 后等 120 秒；
   `input keyevent 224`（KEYCODE_WAKEUP）→ `input swipe 604 2100 604 700 300` 上滑解锁
   → 回桌面轮询「快递提醒」。息屏那一跳是**必需的**，插完短信直接回桌面看不到卡。

判定出卡：桌面智慧建议小部件里出现 `快递提醒` / `取件码`（英 `Express Delivery` /
`Pickup code`，阿 `إشعار التسليم` / `رمز الاستلام`）。**卡片本体真实像素边界是
(571,215)-(1005,649)**（1080x2364），`uiautomator` 给的 (613,259)-(964,608) 只框住文字，
裁图会把左上角图标和右边距切掉。

> **为什么插短信这条路几乎不出卡**（2026-11-26 逐层抓 logcat 定位，主路已完全绕开）
>
> 短信侧链路每次都正常，断点在卡片渲染这一环，有两条各自独立的断点：
>
> 1. **`onBusEvent` 的 pickup 分支被前置守卫挡掉**。插库后感知器、正则抽取全部正常：
>    ```
>    SMS percept extract complete id=N scene=express ruleId=remote_pickup_code_en_1
>    SmsExtractEvent sent id=N eventType=pickup_code ...
>    TAB.BrainEventManager: onBusEvent:{"eventName":"SmsExtractEvent",...}
>    ```
>    到此为止。反汇编 `EventManager.onBusEvent(SmsExtractEvent)`（classes11.dex
>    @ `code_off=97592`）可看到 `pickup_code` 的 hash 分支确实指向
>    `[215] getPickupCode` / `[219] getBody` / `[223] savePickupCodeData`，但
>    `[202] if-3d -> 8504` 是一条**运行时状态守卫**，不满足就 `goto 227` 跳过整个
>    switch 主体，MMKV 的 `pickup_code_data` 永远不被写入。
>    用 `data_type=SMS_REGULAR` mock 注入同样被这条守卫挡掉。
> 2. **云端没下发快递卡的 TPK 渲染服务**。
>    `TACS-DownloadManager: updateWidgetServiceFromCloud ... newList.size=53` 下发 53 条，
>    但 `loadWidgetServiceInfo: widgetServiceInfoMapDb=` 里只有 8 个 intentId，全是
>    天气/应用类，**没有 `transsion.intent.aitips.AITIPS_Express_Pickup`**：
>    `AITIPS_TODAY_WEATHER` / `AITIPS_UNUSUAL_WEATHER` / `AITIPS_TOMORROW_WEATHER` /
>    `AITIPS_COUNTRY_APPS` / `AITIPS_TRANSSION` / `AITIPS_DIANPING` /
>    `com.transsion.atomic.demo.news.SUGGESTION` / `com.transsion.atomic.demo.test.INTENT`。
>    运行时注册表的 8 个 serviceId 在 APK 预置的 155 条里**一个都找不到** —— 完全来自云端。
>
> **主路正是从这两处同时绕开**：直接给 TACS 投一条带完整 `businessData` 的 intent，
> `serviceId=03074` 的 TPK 在 `assets/prebuild_tpk/` 里（`operationStatus=1`），
> TACS 自己会从 APK 复制到 `/data/user/0/com.transsion.launcher3/files/tpk/03074` 并渲染。
> 规则引擎和 MMKV 都不参与。
>
> 历史上 11-14 / 11-15×2 / 11-18 共 4 次插短信真的出过卡，那几次没抓到
> `sendAtomicCard` 那一层，无法判断是走了别的通道还是当时云端配置里还带着 Express 服务
> （当前 `newVersion=20261112174451`）。

> **另一条坑：感知器有 600 秒新鲜度窗口**
> `syncNewSms: freshness filter skipped=1 windowMs=600000` —— 短信 `date` 距设备时间
> 超过 10 分钟就判 stale、`dispatched=0`，而且仍会更新 `lastSmsId`/`lastSmsDate`
> 把后续同日期短信一起堵死。场景的顺序刻意是「先把时间调到 17:16，紧接着就插」，
> `date` 与设备时间一致就不会触发；**但别在 18:00 才去补一条 17:16 的短信**。

> **三个真机上踩出来的硬条件**（少一个就静默失败，日志都不报错）：
> 1. **`appops WRITE_SMS` 必须是 allow**。默认是 reject，这时 `content insert` 照样返回
>    退出码 0、也不打印任何错误，但行根本不落库。场景每轮都会先设一遍再回读校验。
> 2. **必须显式 `--bind 'restricted:i:0'`**。不绑的话 provider 把行标成 `restricted=1`
>    （只有默认短信 App 能读），`SmsDataPercept` 的 `hits` 恒为 0，卡片永远不出。
>    绑 `creator` 没用，provider 会强制改写成 `com.android.shell`。
> 3. **每次触发都要换到下一天**。感知器按 `query=date>lastSmsDate` 增量扫，
>    同一天再插一条 `hits=0`（只在 `maxId==lastSmsId` 时补扫同 id 复用）。
>    场景会自动比对当天已有的短信，发现当天已经插过就自动 +1 天，并在日志里说明原因。
>
> 正文还有一个坑：`--bind` 是「列名:类型:值」三段式，**值里不能出现半角冒号**，
> 否则整条命令报 `Binding not well formed` 并退化成打印 usage。中文模板
> 「请于今日 21:00 前领取」里的 `21:00` 就会踩到，场景里用 `_shq()` 统一转义 `\:`。
>
> **中文正文不出卡**（实测）：`【菜鸟驿站】您的包裹已到站，取件码 8842，请及时领取。`
> 这类正文能让感知器 `dispatched=1`，但桌面只出「探索更多 17 XOS」卡。这张卡不是按
> 「取件码」三个字抽的，而是识别 `code is 3375` 这类英文验证码模式后把数字渲染成
> 「取件码」。目前只有英文 Kilimall 模板验证通过，所以 `DEFAULT_BODY` 固定用它。

## 回到桌面首页

卡片在锁屏、通知栏、桌面都能出，但**桌面首页**（有「智慧建议」卡片区的那一页）
才是要交付的最终界面。所以每次截图确认卡片之前，所有场景都会先执行一次
`ensure_home_before_confirm()`：

1. `Device.at_launcher_home()` 先看焦点窗口是不是 launcher（~170ms，非 launcher 直接返回 False）
2. 是 launcher 才 `uiautomator dump` 一次，按**首页专属控件**判定：
   `tc_time`（时钟 widget）/ `tc_date`（日期）/ `tv_temperature`（温度）任一存在，
   或出现文本「智慧建议」，即为首页
3. 不是首页就按 `KEYCODE_HOME` 回首页，最多 3 次，每次都重新判定

> 走弯路记录：`page_indicator`（`content-desc="主屏幕"`）在**每一页都存在且完全一样**，
> 不能用；`dumpsys activity com.transsion.launcher3` 里三页的 `TrCellLayout` 坐标也完全
> 一致，`TrWorkSpace` 上没有 `scrollX` / `mCurrentPage`；`dumpsys activity top` 更不含页信息。
> 最后只剩「首页专属控件是否存在」这一条可靠信号（X6766 / X6765 双机实测一致）。

列表页上按 HOME **一次**即回首页，重复按也不会翻页，所以这一步很便宜。
回首页失败只记日志、**不判失败**——锁屏/通知栏类卡片本来就回不到桌面首页。

**未出卡重试时会多清一次桌面**：前端点「未出卡，重试」或上一次运行失败再跑时，
除了原本的 `pm clear com.transsion.atomicbrain` 和 `com.transsion.atomiccore`，
还会执行 `adb shell pm clear com.transsion.launcher3`（`Device.clear_atomic_services()`
现在遍历 `LAUNCHER_PKG / ATOMIC_PKG / ATOMIC_CORE_PKG`），把残留的卡片状态彻底清掉。
launcher 被清后会自己重启，实测清完首页控件仍齐全、`at_launcher_home()` 仍为 True。

## 时间管理卡片先断网

`wake_alarm_delay` / `alarm_early_prompt` / `alarm_early_close` 三个场景的**第一步**
（真实触发和 Mock 触发都一样）都是断网：

- `svc wifi disable` + `svc data disable`，然后 ping `8.8.8.8` 轮询最多 10 次确认真的不通
- 跑完整条触发流程后，在 `finally` 里 `svc data enable` + `svc wifi enable` 恢复，
  并等待网络回来（保证失败/异常路径也不会把设备留在断网状态）

## 最近音乐卡片（BoomPlay）

`boomplay_recent_music`，分组 `BoomPlay`。按需求的做法拆成 7 步：

1. 频率控制校验（每天最多 2 次 / 触发后 2 小时冷却）
2. 需要时把系统时间往后拨（`2h` = 2 小时后，`next_day` = 隔天，`skip` = 不拨）
3. 进 Boomplay，随机播放一首歌约 10 秒
4. 回桌面，发 `AppSuggestEvent`（最近播放音乐卡片）
5. 打开系统蓝牙开关 + 发 `HEADSET_PLUG`（模拟连上蓝牙耳机，没有耳机也照发）
6. 等卡片出现，回桌面首页确认
7. 记账（`boomplay_music_state.json`，不入库、不进 git）

mock 投递是**双通道**的：

```bash
# 通道 1：需求给的原命令（要装 com.example.tpk.client/.RuleMockService）
adb shell am start-foreground-service --user 0 \
  -a "core.intent.action.DISPATCH_EVENT" \
  --es "data_type" "AppSuggestEvent" --es "action_type" "listener" \
  --es "json_data" '{"app_list":["com.afmobi.boomplayer"]}'

# 通道 2：通道 1 报 "Not found; no service started." 时自动改走 TransAtomicBrain
adb shell am start-service --user 0 \
  -n com.transsion.atomicbrain/.debug.DebugService \
  -a "brain.intent.action.DISPATCH_EVENT" \
  --es "data_type" "HEADSET_PLUG" --es "action_type" "listener" \
  --es "json_data" '{"state":1,"type":1}'
```

> 通道 2 **只能用 `am start-service`**。`am start-foreground-service` 会在 5 秒后抛
> `ForegroundServiceDidNotStartInTimeException: Context.startForegroundService()
> did not then call Service.startForeground()`，然后弹「Application Error:
> com.transsion.atomicbrain」把桌面焦点抢走（X6765 实测已复现）。

投递有没有送达，看 logcat 的 `TAB.DebugService: onAction:ACTION_DISPATCH_EVENT`。

### 出卡规则（已从规则引擎读出）

发一条 mock 事件后 `logcat` 会打印每条 rule 的每个 ability 判定，是唯一的真值来源。
这张卡对应 **`rule_id=10022`，开关 `atomic_switch_item_boomplayer_recent`**：

| ability | 类型 | 条件 |
|---|---|---|
| 9 | `AppSuggestAbility` | `values=[com.afmobi.boomplayer]`，`app_rank=2` → `app_list` 前 2 位里要有 boomplayer |
| 13 | `AppInstallCheckAbility` | 该包已安装 |
| 21 | `MinTimeIntervalAbility` | `type=HOUR, value=2` → 2 小时冷却 |
| 22 | `DayCountAbility` | `value=2` → 每天最多 2 次 |
| 25 | `PermissionCheckAbility` | `com.transsion.atomicbrain.action.BLUETOOTH` |

第 21、22 条正好就是需求里的频率控制（2 小时冷却 / 每天 2 次），代码里那套
`_freq_guard` / `_freq_record` 是跟它对齐的，改时间再触发的流程（2 小时后 / 隔天）
也是为了绕过这两条。

`app_rank=N` 的语义是「白名单 app 必须落在 `app_list` 的**前 N 位**」，
实测三种组合验证过：`["com.shazam.android"]`（size 1）match、
`["com.afmobi.boomplayer","com.shazam.android"]`（shazam 在 index 1）match、
`["boomplayer","boomplayer","com.shazam.android"]`（shazam 在 index 2）not match。

### 这张卡为什么还没出

两台机器上 `logcat` 都显示规则走完了 5 条 ability，但 `RuleManager` 仍判
`isRuleMatch AND not match:sb=9,13,21,22,25, ruleId=10022`，
而且**连 TransAtomicBrain 里官方的 `MOCK_APP_SUGGEST` 按钮也出不了这张卡**
（同一台机器上 `MOCK 睡得有点晚卡` 等闹钟 mock 是能出卡的，说明桌面出卡通路是好的）。

根因是 **`MinTimeIntervalAbility` 恒打印 `formatStr=1970-01-01 03_00_00`**，
即时间戳 0 —— 这张卡是「**最近**播放音乐」，必须先有真实的播放记录喂给规则引擎，
而 Boomplay 在本机永远 `error_tx`「无网络连接」、`music_name`「未知」、
`dumpsys media_session` 里 `state=STOPPED(1)`；设备本身 `wifi_on=1`、
`ping 8.8.8.8` 通、连 AdMob 广告都加载得出来，所以是 **Boomplay 自己的接口被墙 /
地区限制**，产不出播放记录。

也就是说：命令发对了、规则也读明白了，**卡在「Boomplay 播不了歌」这一环**。
换一台能正常播歌的机器（或给 Boomplay 通上它自己的服务），这张卡应该就能出来。

## 智能路况卡片（三条路径）

`smart_traffic`，分组 `路况天气`。这张卡有**三种触发方式**，用参数 `触发方式` 切换：
默认 `direct`（直投），另有 `mock`（调试页点按钮）与 `real`（天气记忆 + 闹钟）。

出卡规则 **`rule_id=10058`**（`assets/rule/SMART_TRAFFIC.json`，
`intent_id=transsion.intent.aitips.AITIPS_Road_conditions`）：

| ability | 类型 | 条件 |
|---|---|---|
| 2 | 时间窗 | `RANGE 00_00_00 ~ 11_59_59`，`extra={"time_type":"DAY","time_source":"dismiss_latch"}` —— **看末次闹钟 dismiss 的时刻，不看当前时间** |
| 22 | 日频控 | `EQUAL Int "1"`，key = `YYYY-MM-DD-10058`，每天 1 次 |
| 44 | 路况 latch | `EQUAL Boolean "true"`（active ability，智能路况触发闩） |
| 45 | 异常天气记忆 | `EQUAL Boolean "true"`（记忆里的今天要有白名单内的异常天气） |

异常天气白名单是 **`[7, 10, 12, 15]`**，用户给的中文名是
**7 = 暴雨 / 10 = 大雨 / 12 = 中雨 / 15 = 雷雨**，`abnormal_type` 下拉就用这套名字。
这个白名单**硬编码在 App 里，改不了**，所以只能往里挑值，不能让 App 接受别的值。

### direct 路径（默认，最快）

和停电卡的直投共用 `card_inject.py`：把 `AITIPS_Road_conditions` 的 intent 连同
TPK 渲染字段丢给 `com.transsion.atomicbrain/.debug.DebugService`，TACS 按
`serviceId=90819` 取 TPK 渲染，**绕开上面四条 ability 全部**。

```bash
python scenario_smart_traffic.py --method direct      # 或直接 python scenario_smart_traffic.py
```

渲染字段（TPK `pages/index.json` 的 `@data/*`）：

| 语言 | tvTitle | tvTemp | tvWeather | tvMessage |
|---|---|---|---|---|
| 中文 | 智能路况 | 24° | 暴雨 | 暴雨可能影响路况，请谨慎出行 |
| 英文 | Smart Traffic | 24° | Heavy rain | Heavy rain may affect the fare, keep enough balance. |
| 阿拉伯语 | حركة المرور الذكية | 24° | أمطار غزيرة | قد تؤثر الأمطار الغزيرة على الأجرة، يرجى الاحتفاظ برصيد كافٍ. |

这张卡的 TPK 自带下雨的 lottie 动态背景，截图上底色偏暗是正常的。
真机实测：中文第 3 屏、英文第 3 屏、阿语第 3 屏命中，单轮约 15~20 秒。

三语言实拍素材（512×512 透明圆角，同一裁切框 `(639,238)-(1125,724)`）：
`web-src/public/cards/smart_traffic_{zh,en,ar}.png`。旧的单图
`web-src/public/cards/smart_traffic.png` 已不再被引用（`cardArt.ts` 里
`ART.smart_traffic` 条目已删，改登记在 `LANG_ART.smart_traffic`）。

### mock 路径（调试页点按钮）

全程只动 test brain 调试页，不依赖真实天气：

1. 检查/安装 `TransAtomicBrain_full_signed(5).apk`（**必须这个包**：17.11.00.104 的调试页
   没有智能路况按钮，代码里靠 `versionCode >= 171000000` 判断，低了会覆盖安装）
2. 确认联网（`svc wifi enable` + ping 8.8.8.8，不动时区/国家）
3. `am force-stop` + `am start -n com.transsion.atomicbrain/.debug.Test`，滚到页面最底部的
   「智能路况」区
4. **先点「清理智能路况当日计数」** —— ability 22 一天只给 1 次，不先清后面评规则必 fail
5. 再点「MOCK 智能路况卡」，它会写异常天气记忆 + arm 末闹 dismiss 时刻 + 触发评规则
6. 回桌面，智慧建议出现「智能路况」

mock 按钮返回的文本会直接把四条 ability 的自检结论打出来，例如：
`天气快照已写入 WEATHER：date=2026-11-06 abnormalWeatherType=7(暴雨)，回读判定=true` /
`已 arm dismiss_latch=2026-11-06 08:30:00` / `今天(2026-11-06) abnormalWeatherType=7 ∈ 白名单，白名单=[7, 10, 12, 15]`。
实测三语言全通：中文 `智能路况` / 英语 `Smart Traffic` / 阿拉伯语 `حركة المرور الذكية`。

### real 路径（不碰 test brain）

按需求给的步骤走，**正常链路全程不打开调试页**：

1. 检查/安装同一个 APK
2. 打开天气 App 并下拉刷新一次（首次会依次弹 GDPR「同意」页和系统定位授权页，自动点掉）
3. 系统时间调到当天 12 点前（默认 11:28）
4. `logcat` 查 `WeatherMemorySimulator|isAbnormalFromMemory|ingest normalized.*weather|SmartTrafficWeatherJudge`
5. 发 `am startservice -n com.transsion.atomicbrain/.debug.DebugService -a brain.intent.action.DISPATCH_EVENT --es action_type simulate_weather_memory --es target_date <设备当天> --ei abnormal_type <7/10/12/15>`
6. 设「当前时间 + 1 分钟」闹钟 → 息屏等响 → 关闹钟 → 解锁回桌面

> 闹钟时间必须**现读设备时钟**再 +1 分钟。用流程开始时算好的时刻会落在过去
> （开天气 App + 刷新的耗时会让它过期），时钟会把它排到第二天。

**第 5 步那条命令在本版本 App 上不生效** —— `simulate_weather_memory` 这个 action 在
17.10.00.101 / 17.11.00.104 里都不存在，`DebugService` 收到会打
`E TAB.RuleActionHandler: handleTestDataAction: unknown action_type=simulate_weather_memory`。
全 dex 扫 `simulate` / `weather_memory` / `abnormal_type` / `target_date` 都是 0 命中；
本地 6 个 atomicbrain APK（含共享路径两个）全扫也都是 0 命中。所以代码里仍然**照原样发一次**
并把结果如实记进 `simulate_detail`，然后改走下面这条真正能生效的路子。

#### 真正生效的做法：直接改 MMKV 里的天气记忆

`activity` 的天气记忆存在
`/data/user_de/0/com.transsion.atomicbrain/files/mmkv/memory_current_status`，
键名 `memory.current.status.weather`，值的形状是

```json
{"fields":{"kind":"SUCCESS","hasDays":"1"},"eventTime":<ms>,"source":"debug",
 "provider":"com.rlk.weathers",
 "extra":"{\"kind\":\"SUCCESS\",\"weather\":{\"cityName\":\"Debug City\",\"days\":[{\"date\":\"YYYY-MM-DD\",\"weatherName\":\"大雨\",\"minTemperature\":24,\"maxTemperature\":29,\"currentAbnormalWeather\":{\"abnormalWeatherType\":10}}]}}"}
```

`extra` 里是**字符串化的 JSON**（所以文件里存的是 `\"abnormalWeatherType\"`，
校验时要搜不带引号的 `b"abnormalWeatherType"`）。App 是 DEBUGGABLE，`run-as` 能读写这个目录。

MMKV 文件格式：`[u32 actualSize][u32 seed]` + 逐条
`[varint keyLen][key][varint recordLen][varint valLen][val]`，
`recordLen = valLen + len(varint(valLen))`，**记录之间有 `0x00` 对齐填充要跳过**，
剩余补 `0x00` 到文件大小。同名 `.crc` 文件（4096 B）首 u32 =
`zlib.crc32(data[4:actualSize+4])`，其余 guard 区原样保留。
写入只能用 `adb push` 到 `/data/local/tmp` 再 `run-as cp` ——
`run-as cat >` 报 `Permission denied`，`run-as tee` 会被 adb 的 stdin 截断。

**必须同时满足五个条件，少一个都会被 App 自己追加的记录盖掉**（都是实测出来的）：

1. `pm disable-user --user 0 com.rlk.weathers` —— 冻住天气 App
2. `svc wifi disable` + `svc data disable` —— 断网，防天气云回刷
3. `am force-stop com.transsion.atomicbrain` + `pm disable-user --user 0 com.transsion.atomicbrain`
4. `run-as ... rm -f` 掉 `databases/` 下的 `taps_data_service*` / `weather_sdk_cache.db*` /
   `tds_data_service*`（`taps_data_service-wal` 是 geohash 记忆的回刷源头，`grep -rl geohash` 只命中它）
5. 写入时 `eventTime` 用**设备时钟** + 1 小时（`device_now_ms(dev) + MEMORY_TIME_LEAD_MS`），
   写完 `pm enable --user 0 com.transsion.atomicbrain` 再启动 App

注入之后**天气 App 与网络要继续冻着**，直到规则评完 —— 否则 App 重启后 10~20 秒内
就会追加一条 `source=com.rlk.weathers` 的记录把我们的盖掉（MMKV 同 key 后写赢，
`eventTime` 领先也没用）。所以 `inject_weather_memory(..., keep_frozen=True)`，
`run_real` 外层有 `restore_once()` 兜底还原（异常路径也不会把天气 App 留在禁用态）。

#### 闹钟这一环：必须「上滑关闭」+ 必须重复闹钟

响铃页 `com.transsion.deskclock/...AlarmActivity` **没有任何停止按钮**：
整屏只有时间、日期、robot 图标、橙色「10 分钟后提醒」（snooze）和底部「**上滑关闭**」。
`uiautomator dump` 在这个页面永远拿不到控件树（持续刷新）。

- **只有上滑关闭才算 dismiss**：`swipe(w/2, 0.93h → w/2, 0.35h, 300)`。
  按返回键只会得到 `onAlarmListData: dismissed alarm not in list`，
  **`MorningDismissLatch` 永远不 arm**，ability 44 恒不满足。
- **必须是重复闹钟**（`--eia ...DAYS 1,2,3,4,5,6,7`）。一次性闹钟响过就从列表消失，
  dismiss 时同样打 `dismissed alarm not in list`；重复闹钟响完顺延到明天、仍在列表里，
  才能得到 `isLastMorningAlarmDismissed=true` → `MorningDismissLatch: arm`。
- **设闹钟之前必须清掉历史闹钟**（`pm clear com.transsion.deskclock`）。
  设备上只要还堆着前几轮跑剩的闹钟，coordinator 判断「上午最后一个闹钟」时会选中别的条目，
  于是 dismiss 完仍然 `isLastMorningAlarmDismissed=false`，卡片出不来。

`MorningDismissLatch` 是**进程内**的闩，不落任何文件（全盘搜 `last_morning_alarm_dismiss`
只在 dex 里作为常量存在），所以 dismiss 之后必须立刻让规则评一次 —— 这也意味着
**`am force-stop com.transsion.atomicbrain` 就够了**：系统 1 秒内自动拉起，
`SmartTrafficDismissCoordinator` 重新订阅 `alarm_list`，完全不需要打开调试页界面。

#### 万一没出卡：自动清当日计数重试一次

ability 22 每天只给 1 次额度。第一次跑满 `wait_sec` 还没看到卡片时，
`retry_on_miss=True` 会进一次调试页点「清理智能路况当日计数」，
再重新注入天气记忆 + 重设闹钟跑第二遍。**只有这条重试路径会打开调试页**，正常链路不碰它。
另外 `clear_day_count()` 也能不开界面就把 `brain_SP` 里 `<YYYY-MM-DD>-10058`
的计数从 1 改回 0（brain_SP 的值是定长 int32、没有 `recordLen` 那层，改完同样要重算 `.crc`）。

#### 实测结果：三语言 × 两条路径全部通过

| 语言 | mock | real |
|---|---|---|
| 中文 `zh-Hans-CN` | 9 步，第 9 秒已触发 | 17 步，第 5 秒已触发 |
| 英语 `en-US` | 9 步，第 9 秒已触发 | 17 步，**第 0 秒桌面直接命中「Smart Traffic」** |
| 阿拉伯语 `ar-EG` | 9 步，第 9 秒已触发 | 17 步，第 12 秒已触发 |

`abnormal_type` 也逐值验过：7 暴雨、10 大雨、12 中雨都真机出过卡，
写进记忆的值与前端选的一致（`"abnormalWeatherType":10` / `weatherName":"大雨"`）。

卡片经常**不在第一屏**（被优先级更高的早安卡挤到轮播索引 3），
所以判定方式是「先看桌面控件树，5 秒后不行就查 logcat」——
命中 `TpkServiceCard onCardTrigger ... AITIPS_Road_conditions` /
`onCardExposed` / `LauncherPreAnalytics ... Aitips_AITIPS_Road_conditions` 任一即算已触发。

### 调试页的坑

- **`uiautomator dump /dev/tty` 在这台 X6766 / Android 17 上写出 XML 但不退出**，
  `adb shell` 会永久挂住。`Device.dump()` 现在首次探测 4 秒，超时就自动切「落盘式
  dump」（写到 `/data/local/tmp/_dsh_dump.xml` 再 `cat` 回来），之后整轮都走落盘。
- **调试页输入框一碰键盘就糟**：键盘弹起会让整块区域滚出屏幕（`mServedView=null`），
  之后按记的坐标点第二个框必定点错。改输入框后必须 `input keyevent 111` 收键盘再重新 dump。
- **设备的灭屏超时很短**：滚十几轮 swipe 走完可能自己黑屏，黑屏后 dump 直接报
  「控件树为空」。所以每轮滚屏、每次点按钮前都会先 `_ensure_awake()`（唤醒 + 解锁）。
- **装包会弹 Google Play 保护机制**（`PlayProtectDialogsActivity`），三个按钮是
  「发现未知应用时一律发送 / 本次发送 / **不发送**」，要点「不发送」，否则焦点被抢走。

## 个人知识库授权卡片（蓝色底图 / 隐私合规）

`personal_knowledge`，分组 `隐私合规`。这是规则 **`rule_id=10061`**
（`assets/rule/AITIPS_KNOWLEDGE_AUTHORIZATION.json`，
`intent_id=transsion.intent.aitips.AITIPS_Knowledge_Authorization`，
TPK `serviceId=66071`）派发的一张**蓝色底图自绘卡片**。

| ability | 类型 | 条件 |
|---|---|---|
| 1 | 解锁 | `EQUAL Boolean "true"`（active ability） |
| 2 | 时间窗 | `RANGE 12_30_00 ~ 23_59_00`，`time_type=DAY` |
| 15 | 总额度 | `EQUAL Int "6"`，**总共最多 6 次** |
| 22 | 日频控 | `EQUAL Int "1"`，每天 1 次 |

### 触发流程（`scenario_personal_knowledge.py`）

1. **DemoHost 云端配置**（不做这步，规则 10061 根本不评估）：装
   `DemoHost-16.02.00.000-3cff59d-0721-release_signed.apk`（包名其实是
   `com.example.tpk.client`），从主页进「调试功能」→ 勾「测试环境」+「感知服务Flag」
   → 点「更新TCSCONFIG」+「触发TCS更新云端数据」。全部按 `resource-id` 点，跨语言通用。
2. **清空原子服务缓存**：ability 15 的 6 次额度是**持久计数**，上一次把 6 个节点日全跑过
   之后就满了，再触发会被频控直接挡掉（logcat 里 10061 完全不评估）。所以每次开跑前
   `dev.clear_atomic_services()`（launcher3 + atomicbrain + atomiccore 一起清）重置额度
   和关闭基准时间；顺序必须在云端配置之前，因为 cloud config 也落在被清的包里。
3. **关闭个人知识库服务**：`设置 / 系统 / 增强服务 / 个人知识库服务`，或直达
   `PersonalKnowledgeActivity`。主开关里的 Switch 节点**不出现在控件树、也不可点**，
   要点整行容器 `toggle_switch` 的中心（RTL 下开关翻到左边，硬编码坐标会点空）。
   开→关会弹确认框，**必须点 `btn_negative`**（不是中文「关闭」文本）才会把
   `atomic_personal_knowledge_state` 从 1 写成 0 并落盘；只点开关不点确认则状态从不落盘。
4. 关闭当天记为 **T0**，把系统时间依次拨到 T0 + N 天的 **12:35**
   （N 只能是 `1 / 4 / 6 / 36 / 72 / 108`，`days` 参数逗号分隔；其它值会被拒绝）。
   实测非节点日 D+2 `blue=0.033` 不出卡，节点日 `blue=0.728` 出卡，门控严格。
5. 每个节点日：息屏 → 亮屏 → 上滑解锁 → 回桌面，智慧建议轮播里出现蓝色底图卡片。

### 判定为什么不能用控件树文字

这张卡是 TPK 自绘 View，**uiautomator 里没有文字**。桌面上同时会有另一张白底
「玩机技巧卡片」（文案「开启个人知识库，让服务更懂你。/ 立即开启」），按文本匹配会认错卡
（用户明确纠正过：白底那张不是要的卡，要的是**蓝色底图**那张）。所以场景用两条独立证据：

- **视觉**：连采最多 8 帧截图，取「智慧建议卡片区 `(611,213,1153,801)` 里蓝色像素占比」
  的最大值，> 0.5 即命中（判据 `b>r+45 & b>g+25 & b>120`）。
  蓝卡常落在轮播非首位（被早安卡挤到 index 3），单帧可能采到白底卡，多帧采样覆盖它。
- **系统日志**：`logcat` 里 `Aitips_AITIPS_Knowledge_Authorization`（athena ≥ 2）且
  `TpkServiceCard onCardTrigger` 含 `Knowledge`（≥ 1）—— 轮播没转到蓝卡那帧时靠它兜底，
  与智能路况卡「判定走 logcat」同源。

任一成立即算出卡。因此 `main.py` 里这个场景**故意不声明 `card_keywords`**，
自动识别会直接跳过（按已触发处理），由模块自己判定并 `emit` 一条 card 事件。
静态 UI 图取自真机节点日截图的蓝卡本体（按蓝色像素紧框裁切），抠成 512×512
透明圆角 `web-src/public/cards/personal_knowledge.png`，登记在 `cardArt.ts`。

### 实测结果：三语言 × 6 个节点日

| 语言 | 1 | 4 | 6 | 36 | 72 | 108 |
|---|---|---|---|---|---|---|
| 中文 `zh-Hans-CN` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 英语 `en-US` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 阿拉伯语 `ar-EG` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

阿拉伯语（RTL）下 `toggle_switch` 容器中心 `(604,478)` 三语不变，
`btn_negative` 文本变成 `إيقاف التشغيل` 但 rid 不变，所以按 rid + 控件树 bounds 点即可，
不需要为中文/阿语各写一套坐标。

## 界面

界面按「场景目录 / 工作台 / 实时画面」三块重做，场景数涨到 30+ 也不会挤：

- **场景目录**：搜索（`/` 或 `Ctrl+K`）、分组筛选、分组折叠、最近使用；
  窄屏（≤1280px）自动收成抽屉，点顶栏「场景目录」打开。
- **工作台**：选中场景 → 调参数 → 一键运行；运行时显示进度、用时、
  步骤序列和日志，可暂停 / 结束；底部参数条支持一键恢复默认。
- **实时画面**：自动刷新间隔可调，点击画面可放大；运行中显示 LIVE 扫描线；
  设备刚连上时会主动抓一帧，不用干等。
- **主题**：右上角切换「夜航」深色 / 「纸感」浅色，选择会记住。
- **设备胶囊**：顶栏只显示机型（如 `Infinix X6766`），串号放在 tooltip 里；
  接了两台以上时右侧出现可点的切换 chip，同样只显示机型。
- **快捷键**：`/` 或 `Ctrl+K` 搜场景，`↑/↓` 切换场景，`Ctrl+Enter` 运行，
  `Esc` 关闭抽屉 / 大图或清空搜索。
- **动效**：入场错峰、卡片悬浮、步骤盖章；确认/重试在右下角，成功/失败结算也是右下角小提示条，不遮全屏。
- **下拉菜单**：参数里的「下拉选项」是自绘的 listbox（`SelectMenu.vue`），
  不再用浏览器原生 `<select>`——原生的**选项浮层**由浏览器/系统绘制，CSS 够不着，
  永远是白底系统字体。自绘后触发器、浮层、圆角、高亮、hover、Esc 关闭、
  点外面关闭全部跟着主题走（深色「夜航」/ 浅色「纸感」都核对过计算样式）。

## 触发语言（中文 / 英语 / 阿拉伯语）

每个场景的参数末尾都有一个「触发语言」下拉：

| 选项 | 首选 tag | 实测落到 |
| --- | --- | --- |
| 中文 | `zh-Hans-CN` | `zh-Hans-CN` |
| 英语 | `en-US` | `en-US` |
| 阿拉伯语 | `ar-SA` | `ar-EG`（这台机器没编译 ar-SA） |

选中的语言和手机当前语言不同时，**开跑前会先把系统语言切过去，不需要重启手机**：

```bash
adb shell cmd locale set-device-locale ar-EG     # 2~3 秒后整机界面就换语言
adb shell settings put system system_locales "ar-EG,zh-Hans-CN,en-GB,en-US"
```

`cmd locale set-device-locale` 是 Android 13+ 的 shell 命令，走 LocaleManager 的
服务端接口，当场生效。它会把 `system_locales` 这个**语言列表**砸成单值，所以切完
再把原列表补回去（首选语言排第一）——这步不影响已经生效的界面语言，只是把用户
配的其它语言还原，下次开机也还是这个首选。

两个实机坑：

- **语言 tag 是枚举出来的**，不能凭空写。`cmd locale list-device-locales` 才能
  知道这台机器支持什么：X6766 有 `ar-EG`、**没有 `ar-SA`**（写 `ar-SA` 会直接
  `Error: Invalid locale tag`）。所以代码里有一张同语言候选表，按支持列表挑。
- 极少数机器（Android 12 及更早）没有 `cmd locale`，此时自动退回
  「写 `system_locales` + 整机重启」的老路，逻辑同样保留着。

已经一致就直接跳过，不会白切。切换失败（拔线、超时等）只记一条提示，仍按当前
语言把流程跑完，不会因为语言这一步把整轮废掉。

三套语言下 26 个场景都做过真机全量回归（Infinix X6766 / Android 17）：
阿拉伯语 26/26、英语 26/26 通过。**停电建议的三张卡是这台机器换成 root 版 X6765 之后
新增的第 27~29 个场景，中文 / 英语 / 阿拉伯语下也都逐张真机跑通过。
智能路况是第 30 个场景，mock 路径三语言都通过；real 路径的流程也三语言跑通，
但本版 App 出不了卡（原因见上一节）。**
**个人知识库授权卡片（蓝色底图）是第 31 个场景，中文 / 英语 / 阿拉伯语下
6 个节点日全部真机出卡（见上一节）。**

多语言下踩到并修掉的坑：

- **阿拉伯-印度数字**：`١٦` `٠٩:٤٦` 这类数字不是 ASCII，所有读文本再比数字的地方
  都要先过 `locale_kit.to_ascii_digits()`（日期格、`dumpsys alarm` 的
  `triggerTime`、设置页日期摘要都会变）。
- **RTL 翻转方向**：阿拉伯语下日历左滑是**上一个月**、右滑才是下一个月；
  控件也是镜像的（日历「添加」FAB 跑到左下角，闹钟开关跑到左侧）。
  换月统一走 `scenario_birthday._swipe_month()`，按 `system_locales` 判 RTL 再翻。
- **文案要三语齐全**：`locale_kit.UI_LABELS` 里存着「自动设置时间 / 日期 / 时间 /
  确定 / 弹窗按钮 / 重要日 / 各类型名」等中英阿三套写法；判断「是不是同一个标签」
  时用**包含匹配并取最短文本**——阿拉伯语的「时间」`الوقت` 是「自动设置时间」
  `تعيين الوقت تلقائيًا` 的子串，按控件顺序取第一个会错点自动时间那一行。
- **别靠截图找颜色**：闹钟开关改成按控件树的 `onoff` rid + 同行 `digital_clock`
  文本定位，不再扫橙色像素（RTL 下开关在左边，扫右边一个都找不到）。
- **`uiautomator dump` 会失败**：时钟 App 列表每秒刷倒计时，`dump` 报
  `could not get idle state`；现在 `Device.dump()` 会重试并改走 `--compressed`。

## 新增场景

在 `main.py` 的 `SCENARIOS` 里加一项即可，前端会自动出现在目录里，通常不用改
HTML / CSS / JS。除 `id / title / tag / desc / params / specs` 外，可按需加：

| 字段 | 作用 |
|---|---|
| `group` | 左侧目录分组名；不写则按 id 前缀推断 |
| `retryable` | 未触发时是否提供「下月同日重跑」；不写则节日场景 false、其余 true |
| `icon` | 卡片图标键：`cake` / `heart` / `exam` / `ticket` / `pin` / `lantern` / `spark` / `calendar` / `gift` / `star` / `moon` / `wave` / `flame` / `clock` / `car` / `food` / `satellite` / `music` / `road` / `parcel` |

分组会自动分配强调色；搜索、筛选、折叠、键盘切换都对新场景生效。

## 极速模式

旧流程的两个大头是「设置页改时间」和「日历 UI 建重要日」，每次都要多次
`uiautomator dump`（一次约 2.5s），遇到新弹窗还会中断。现在默认走极速路径：

1. **直设系统时间**：设备 shell 有 `SET_TIME` 时执行
   `settings put global auto_time 0` + `cmd alarm set-time <epoch_ms>`，
   实测约 **70ms**；设备不支持时自动回退到原来的设置页滚轮。设置前会先跳到
   前一天再跳回目标日，强制刷新锁屏卡片，避免同日期重复运行时看到旧卡。
2. **fixture 事件复用**：重要日类型存在 CalendarProvider 的
   `extendedproperties`（`ts_cal_event_type`），但系统只允许 sync adapter 写这张表，
   普通 App/shell 写不进去。所以每种类型首次仍走一次原日历 UI 建事件，随后在
   `fixtures.json` 里登记该事件；之后每次只 `content update` 它的
   `title / dtstart`（保留 duration、类型、提醒），不再打开日历。
3. **不启动日历、不校验焦点**：时间直设后再启动日历反而会引入弹窗和等待；
   实测锁屏卡片会自己响应 provider 时间变化。
4. **锁屏先行确认**：唤醒后保持亮屏，先截图锁屏卡片，再让前端确认，
   确认完才解锁（`wm dismiss-keyguard`，几十毫秒），截图/确认时卡片不会被滑走。
5. **等待默认 60 秒**：这台设备必须等 60 秒卡片才会生成，**不要调小**；
   参数范围 5~300 秒，保持默认 60 即可。极速路径省掉的是设置页/日历 UI
   的准备时间，60 秒的卡片生成等待无法省。
6. **重要日提醒不需要选类型**：`important_day`（无类型）首次 seed 时直接填名字，
   跳过类型下拉；fixture 按名称登记，后续同样只更新标题和日期。

首次运行每种卡片类型会走一次原 UI 建 fixture，**这一次是慢的**；登记成功后
后续都走极速更新。`fixtures.json` 按设备串号保存，多设备互不影响。

想一次把全部重要日类型都预置好（每种类型首轮仍会打开一次日历），可运行：

```bash
python seed_important_days.py
```

会依次处理生日、纪念日、考试日、观演日、重要日提醒；已有 fixture 的类型自动跳过。
之后这些类型的卡片设置名字/日期都不再打开日历。

想重置某台设备的 fixture，删掉 `fixtures.json` 对应条目即可；

```bash
python -c "import fixtures; fixtures.clear()"
```

会清空所有设备的登记，下次运行重新走 UI 建 fixture。

如果新的极速路径在某个特殊机型/系统上不工作，可设置
`PHONE_REMOTE_LEGACY=1` 临时回到旧的祝福卡片查找/复用流程；策划案卡片则删掉
`fixtures.json` 重新 seed。

## 启动

```
cd phone-remote
python main.py
```

会自动打开浏览器到 <http://127.0.0.1:8765>，点「一键运行」即可。

`python main.py --port 9000` 换端口，`--no-open` 不自动开浏览器，
`--scrcpy <路径>` 手动指定 scrcpy.exe。
若端口已被占用（说明已有一个实例在跑），会提示并直接打开那个地址。

## 打包成 exe

```
python build_exe.py
```

产物是 `dist/手机遥控台.exe`（单文件，双击即用，目标机不需要装 Python）。

图标取自 `assets/app.ico`（库洛米，9 个尺寸 16~256）；想换图标就把新图存成
`assets/icon-source.jpg` 后跑 `python tools/make_icon.py` 重新生成。

## 依赖

- Python 3.12（仅此一项需要已安装）
- adbutils、Pillow（`pip install adbutils pillow`，本机已装）
- 手机：开发者选项 → USB 调试开启，插线后在弹窗点「允许」

零 pip 新装；uiautomator2 因 Android 17 兼容问题未使用，
控件定位走平台自带 `uiautomator dump`。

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
| `scenario_alarm.py` | 起床闹钟延迟：先断网 + 10 分钟预热 + SET_ALARM 每日闹钟 + 周三 23:39 亮屏等待卡片；支持 Mock 触发 |
| `scenario_alarm_prompt.py` | 提前打开提示：先断网 + 关闭每天 04:05 闹钟 + 周日 19:09 桌面等待；支持 Mock 触发 |
| `scenario_alarm_close.py` | 提前关闭提示：先断网 + 保持每天 04:05 闹钟开启 + 周五 19:09 桌面等待；支持 Mock 触发 |
| `scenario_atomic_mock.py` | Mock 触发：装 TransAtomicBrain → 点 mock 按钮 → 回桌面出卡（不改时间、不建闹钟） |
| `scenario_app_suggest.py` | 生活服务：一键打车（Yango）/ 一键点餐（foodpanda）；共享路径装包，XAPK 自动拆包 install-multiple |
| `scenario_satellite.py` | 玩机技巧：卫星通话卡片，支持检查 + 清原子化模拟器 + 断网重连 + 3 天/10:00 |
| `scenario_summary_report.py` | 体验报告：月度总结（下月第二个周一 08:59）/ 年度总结（当年 12-25 08:59） |
| `scenario_cross_region.py` | 位置感知：跨国 / 跨城卡片（LocationEvent 直发，或上海→新德里定位切换） |
| `scenario_power_outage.py` | 停电建议：停电预警卡片。**主路 `mode=mock`（默认）** 用 `card_inject` 直投 `AITIPS_Power_outage`（TPK 64379），不需要 root / 联网 / KPLC 公告；`mode=real` 才是原来的 root 链路（注入内罗毕常住区 → 清原子化 → 目标日 11:49 → 息屏 60s → 解锁出卡），`mode=auto` 先真链路失败后兜底直投 |
| `scenario_power_saving.py` | 停电建议：停电省电提醒卡片（**需 root**；mock 电量 30% + KPLC 查公告 → 时间 12:30 → 息屏 10s → 解锁出卡） |
| `scenario_power_restore.py` | 停电建议：停电恢复卡片（**需 root**；先清电池 mock 避免 conflict_group 抢卡 → KPLC 查公告 → 时间 16:30 → 息屏 10s → 解锁出卡） |
| `scenario_smart_traffic.py` | 路况天气：智能路况卡片。**主路 `direct`（默认）** 用 `card_inject` 直投 `AITIPS_Road_conditions`（TPK 90819），绕开四条 ability；mock = 调试页清当日计数 + 点 mock 按钮；real = 天气 App + 12 点前 + 写 MMKV 天气记忆 + 1 分钟后重复闹钟上滑关闭，全程不碰 test brain |
| `scenario_personal_knowledge.py` | 隐私合规：个人知识库授权卡片（蓝色底图，规则 10061）。DemoHost 云端配置 → 清原子服务重置 6 次额度 → 关闭个人知识库服务 → 拨到关闭后第 1/4/6/36/72/108 天 12:35 → 息屏亮屏解锁出卡；判定用多帧蓝色占比 + logcat 派发，不按控件树文字 |
| `card_inject.py` | 智慧建议卡片的公共直投通道：`am start-service` 把 `MockIntentEvent` 灌给 `com.transsion.atomicbrain/.debug.DebugService`（`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId` 取 APK 预置 TPK 渲染成卡 —— 绕开规则引擎与感知器。含 `device_lang` / `inject` / `clear_atomic` / `find_card_by_swipe`（小部件里竖滑翻轮播）/ `wait_card`，快递·停电·路况三个场景共用 |
| `scenario_courier.py` | 出行&快递服务：快递服务卡片。**主路**把 `MockIntentEvent` 直投 `com.transsion.atomicbrain/.debug.DebugService`（`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId=03074` 加载 APK 预置 TPK 渲染成卡，绕开短信与规则引擎；**备路**保留用户口径的「插短信 → 17:58 息屏 2 分钟 → 解锁」，当前固件下几乎不出卡（`onBusEvent` 守卫 + 云端未下发 TPK），只作尽力尝试。`mode=auto` 先备路后主路兜底 |
| `scenario_life_card.py` | 生活：导航 / 听歌 / 视频 / 音乐 / 听书五张卡。一套 `CARDS` 配置驱动：装包（含 ABI 预检）→ mock 国家码 CN 并重启 brain → 设系统时间 → 发 `AppSuggestEvent` → 读 `TAB.*` 日志定位失败的那个 ability → 按编号补救（22 推日期 / 26 攒前台时长 + HOME 结算 / 18 投 HEADSET_PLUG / 57 暂停 / 29 mock 国家码）→ 回桌面盯小部件。QQ 音乐因只有 v7a 库，64 位机上会直接给出 ABI 不匹配的说明 |
| `locale_kit.py` | 三语词表与解析：月份/星期/阿拉伯-印度数字归一化、日期格候选、UI 标签表、RTL 方向判定 |
| `locale_switch.py` | 触发语言切换：`cmd locale set-device-locale` 即时生效（不重启），并还原语言列表；老系统退回重启路径 |
| `seed_important_days.py` | 一次性预置生日/纪念日/考试/观演日/重要日五类 fixture |
| `main.py` | 入口：零依赖 Web 后端（**只绑 127.0.0.1**）+ 场景注册表 + 自动开浏览器 |
| `web/` | 前端**构建产物**（`index.html` + `assets/`）：场景目录 + 工作台 + 实时画面，深浅双主题 |
| `web-src/` | 前端源码：Vue 3 + TypeScript + SCSS + Vite；改前端只改这里，再 `npm run build` |
| `assets/app.ico` | 应用图标（9 个尺寸，16~256），`build_exe.py` 打包时自动带走 |
| `assets/icon-source.jpg` | 图标源图：库洛米插画 |
| `tools/make_icon.py` | 由源图重新生成 `app.ico` / `app.png`（`python tools/make_icon.py`） |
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
