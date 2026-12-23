# 日常场景：重要日、闹钟、打车与点餐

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

1. 预热（参数「刷机预热」）**默认 0 = 跳过**：日常已用过的设备不需要再刷机预热，
   23:33 窗口内做一次息屏/亮屏/解锁转换就够（LK7k 实测 **3/3 = 100%**，每轮省 10 分钟）。
   只有刷机后首次才需要「系统时间调到周三 22:00、保持亮屏 10 分钟」生成使用/窗口数据
   —— 把参数改成 10~30 分钟即回到 QA 原配方（10/10）
2. 通过系统 `SET_ALARM` intent 直接创建并启用每天 04:01 的闹钟（不打开时钟 App）
3. 系统时间调到周三 23:33，先**做一次息屏/亮屏/解锁转换**（产生 screen_status
   感知记录），再**保持解锁亮屏活跃**（每 20 秒唤醒防息屏）到 23:40:30
   ——规则按 [23:30,23:40) 窗口桶的 screen/screenLock 感知记录判定
   （SleepLateMatchHelper `isCurrentWindowUnlockScreenActive` / StayUpUtils
   `isUnlockScreenActive`）；**窗口内必须发生过真实屏幕转换**：全程亮屏零转换时
   窗口桶没有 screen/screenLock 记录，恒 duration=0 endState=false 不出卡
   （旧配方「23:39 息屏等 60 秒」有记录但窗口末态 locked，同样不出卡）
4. 23:40:30 截图确认卡片（桌面智慧建议轮播；没有再展开通知栏确认一次）

> 闹钟会留在手机里，如不再需要请在时钟 App 里关闭；反复测试可能累积同一时间的
> 闹钟，请定期清理。

**预热 0 分钟（新默认值）实测（LK7k，2026-11-22）**：连跑 3 轮 **3/3 = 100%**，
> 每轮约 8.5 分钟（含 450s 活跃保持），三张卡都确认在桌面命中、无重试。与预热 10 分钟
> 的 10/10 等效 —— 预热只是「刷机后首次」建窗口数据用，日常设备可以省掉。

**真实链路触发成功率实测（X6766，2026-11）**：新日期 **10/10 = 100%**，达成
> 90% 目标。完整配方（mode c）批量验证：12 次真实触发 10 次出卡；2 次未出卡
> 均为「当日配额已被占用」——rule 20002 有每日一次频控（`BusinessDayCountAbility`
> key=YYYY-MM-DD-20002，maxCount=1，offsetHours=-5），当日已成功出过一次卡后
> 规则直接短路（`isRuleMatch AND not match:sb=2,49`），连 intentMatch 都不进，
> 属频控设计而非触发失败（其中 2026-12-16 的配额被此前的验证轮消耗，12-09 的
> 消耗者在更早的实验里、日志已失）。出卡证据：`isCurrentWindowUnlockScreenActive:
> duration=398650 endState=true` → `isUnlockScreenActive: windowActive=true` →
> 23:41:15 `RuleFrequencyControl … AITIPS_Wakeup_alarm_delay action=show`。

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

1. 由 brain_packages.py 检查当前包的规则、调试入口及按钮。三张闹钟 Mock 卡、
   停电省电、停电恢复、智能路况共用这个入口。已安装包满足要求时直接复用。
   否则在共享 apk 目录按清单包名筛选，从最近修改的文件开始检查。支持改名和同版本换包。
   安装采用 adb install -r -t -d，允许系统接受的测试包降级，保留数据，不自动卸载。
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
2. **先把 mock 国家码设成 `PK`**：TAXI 规则（10011）不靠 ability 29，但
   ability 9 `AppSuggestAbility` 的 extra.limit 给 `com.yandex.yango` 写死了
   `country=["PK"]` 且没有 `allow_all_country`；X6878 出厂 OOBE 国家是 `NG`，
   不设的话事件发出去也会被
   `AppSuggestAbility: isAbilityMatch:match=false ... country=NG` 直接拒掉，
   等多久都不会出卡（`logcat` 搜 `TAB.AppSuggestAbility` / `not match:sb=9, ruleId=10011`）。
   场景会自动用厂商调试页写 `et_mock_country=PK` 并重启 brain；**已经是 PK 就跳过**。
   点餐（TAKEOUT 10010）的 ability 9 里 foodpanda 没有 country 条目，不需要改。
   **同时确保规则总开关开着**：`settings get global atomic_switch_item_one_click_taxi`
   必须是 `1`。被关成 `0` 时 brain 的 `RuleSetting` 会直接
   `isRuleSkip:ruleId=10011 ... value=0` 把整条规则跳过（连能力判定都不做，
   日志里没有 `not match` 也查不到卡在哪）。场景每轮发事件前会读一次、
   不是 1 就 `settings put global ... 1` 并复核（`pm clear` 不会重置它）。
   点餐对应的是 `atomic_switch_item_one_click_order`（未写入时默认算开）。
3. 任何时间发送 `AppSuggestEvent`，`app_list=["com.yandex.yango"]`
4. **发完立刻回桌面**，在智慧建议小部件里**实时轮询**有没有出卡
   （参数「实时检查」，默认 10 秒）。窗口内一出现就收工，不干等满。
   卡片文案三语都认：
   - 中文 `出行时间` / `差不多该出发了`
   - 英文 `Ride Hailing` / `Time to get a ride`
   - 阿拉伯语 `طلب سيارة أجرة` / `حان وقت الحصول على رحلة`
5. **10 秒内没出卡**：清空 `launcher3` / `atomicbrain` / `atomiccore`
   三个包的数据（`pm clear`），等桌面重建后**按原步骤整轮重试一次**
   （回桌面亮屏 → 再发一次 `AppSuggestEvent` → 再实时检查 10 秒）。
   两轮都不出卡才判失败，提示检查 App 登录、系统时间与网络。
   第 2 轮清缓存不会动 mock 国家码（`com.example.tpk.client` 不在清理列表里）。
6. 桌面出现一键打车卡片 → 截图确认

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
