# 快递与航班提醒卡片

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

**航班出行卡片**（flight_reminder · 出行&快递服务）

> **真实短信链路要先过 `persist.sys.fans.support == "1"` 这道门。** 非 FANS 出厂机
> 以前必然不出卡；现在 root 机由 `trip_environment.ensure_fans_pipeline()` 自动
> setprop 补齐，补不上（没 root）才会失败。详见下方「为什么必须 FANS ROM」里的
> 2026-11-30 更正段。没有 root 的机器仍建议用 mock 直投，三语言都能出卡。

#### 直投主路（`mode=mock`，默认，不需要 FANS ROM）

`scenario_flight.py` 的 `run(..., mode="mock")` 三步：

1. `pm clear com.transsion.launcher3` + `pm clear com.transsion.atomicbrain`
   —— 这张卡的 `mPriority=590000`，默认排在轮播第 2、3 位，不清就滑不到第一屏
2. 把带完整渲染字段的 `MockIntentEvent` 投给
   `com.transsion.atomicbrain/.debug.DebugService`，TACS 按 `serviceId=65376`
   从 APK 预置目录（`assets/prebuild_tpk/com.transsion.atomicbrain.aitips.flightreminder.tpk`）
   加载 TPK 渲染成卡，日志 `loadTPK: dir=.../files/tpk/65376`
3. 回桌面竖向滑轮播找卡，命中即截图

TPK 65376 的 11 个渲染字段（**必须放在 `businessData.data` 里**，放 `cardData` 无效）：

| 字段 | 含义 | 中文示例 |
|---|---|---|
| `tvFlightNo` | 航班号 | `MU9191` |
| `tvFromCityName` / `tvFromTerminal` | 出发城市 / 航站楼 | `上海虹桥` / `T2` |
| `tvToCityName` / `tvToTerminal` | 到达城市 / 航站楼 | `北京首都` / `T2` |
| `tvDepartsTime` / `tvArrivesTime` | 起飞 / 到达时间 | `15:00` / `17:25` |
| `tvCheckIn` | 值机提示（右上角） | `办理值机` |
| `tvSeparator` | 箭头 | `→` |
| `checkInVisibility` / `separatorVisibility` | 上面两项是否显示 | `visible` / `visible` |

命令模板与快递卡完全相同，只换 intent 与字段：

```
am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
  -a brain.intent.action.DISPATCH_EVENT \
  --es action_type mock_json --es data_type MOCK_INTENT \
  --es request_id <任意> --es json_data <BASE64> --ez json_b64 true
```

四个必踩的坑（与快递卡同一套）：
1. **只能 `am start-service`**，不能 `start-foreground-service` —— DebugService 不调
   `startForeground()`，5 秒后抛 `ForegroundServiceDidNotStartInTimeException` 并弹
   「Application Error」抢焦点。
2. **JSON 必须 base64，开关是 `--ez json_b64 true`（布尔）**。明文 JSON 经
   PowerShell→adb→设备 sh 三层解析会被吃掉引号，报 `JSONException: Unterminated object`；
   写成 `--es json_b64` 则 `Bundle.getBoolean("json_b64")` 取到 false，不解码。
3. **`pm clear` 完立刻投会失败**：`Error: app is in background uid UidRecord{... bg:+453ms ...}`。
   `card_inject.inject()` 内置了 4 次重试（等 2 秒 + `monkey` 唤醒包）。
4. **`pm clear launcher3` 后焦点常被通知栏抢走**（`mCurrentFocus=Window{... NotificationShade}`），
   这时怎么滑都滑不到卡。`card_inject.wait_card()` 每轮先确认焦点在 launcher，
   不在就用 `KEYCODE_WAKEUP` → 上滑 → `KEYCODE_MENU` → `cmd statusbar collapse` → `KEYCODE_HOME` 拉回来。

三语言实测（X6766 full 包，每轮 4~5 步 `ok: true`）：
中文 `MU9191 → 办理值机` / `上海虹桥 T2` / `15:00` / `北京首都 T2` / `17:25`；
英语 `MU9191 → Check in` / `Shanghai Hongqiao T2` / `Beijing Capital T2`；
阿拉伯语 `MU9191 ← تسجيل الوصول`（**RTL 下箭头反向**）/ `شنغهاي هونغتشياو T2` / `بكين العاصمة T2`。
分别在第 3、2、4 屏命中。

判定出卡：桌面智慧建议出现 `办理值机`（英 `Check in`，阿 `تسجيل الوصول`）或航班号。
**卡片本体真实像素边界 `(639,238)-(1125,724)`**（1208x2644，即 486x486），
`uiautomator` 给的范围只框住文字，裁图会切掉图标和背景。

#### 真实链路（`mode=sms` / `mode=auto` 的前半段）

用户的原始口径：**起飞时间往前推 24 小时（或 6 小时），把设备时间调到那一刻的前一分钟，
息屏 1 分钟跨过整点，再亮屏上滑解锁**，然后用 sms-mock 技能写一条航班短信进收件箱。

`scenario_flight.py` 的 `_run_real()` 完整实现这条流程：

1. 清空收件箱（**出行卡要求收件箱里只有一条短信**；改签 / 退款 / 延误卡不受此限）
2. `set_system_datetime(起飞前 N 小时前 1 分钟)`
3. `appops set com.android.shell WRITE_SMS allow`
4. 调技能脚本发短信：
   ```
   powershell.exe -NoProfile -ExecutionPolicy Bypass `
     -File D:\Users\admin\.dsh\skills\sms-mock\scripts\send-sms.ps1 `
     -Body "<航班短信>" -Sender 95530 -Serial <设备SN> -SkipRoot
   ```
   （技能脚本自己会 `adb root` 并 throw，非 root 设备必须 `-SkipRoot`；正文里不能有单引号）
5. 息屏 `off_sec`（默认 70 秒）跨过那个整点
6. `KEYCODE_WAKEUP` → 上滑解锁 → 回桌面 → 盯 12 秒找卡

> **为什么必须 FANS ROM**（2026-11-21 字节码级定位）
>
> `rule/engine/flight/FlightManager.isEnabled()`（`classes6.dex` @ `code_off=106648`）：
> ```
> [0] field FeedbackUtils.IS_FANS_ROM      # 静态字段
> [2] if-eqz -> 18                          # false 直接返回 0
> [8] const-string "transsion.intent.aitips.AITIPS_Flight_Reminder"
> [10] RuleManager.shouldSkipByIntentList
> [14] if-nez -> 18
> [16] const/4 v0, #1                       # return true
> [18] const/4 v0, #0
> ```
> 即 `isEnabled() = IS_FANS_ROM && !shouldSkipByIntentList(...)`。
> 而 `IS_FANS_ROM` 在 `FeedbackUtils.<clinit>`（`classes12.dex` @ `code_off=161396`）里定义为
> ```
> "1".equals(SystemProperties.get("persist.sys.fans.support", "0"))
> ```
> `onSmsExtract` / `onChange` / `onRefund` 三者的字节码形状完全一样：
> ```
> [5]  invoke FlightManager.isEnabled
> [9]  if-eqz -> 14      # 不满足直接 return-void
> [11] invoke data/flight/FlightManager.onXxx
> ```
> **非 fans 版 ROM 时它一声不响地 return，连一行日志都不打** —— 这就是「短信提取全绿、
> 然后什么也没发生」的确切原因。`logcat` 里只能看到
> `SmsRegexExtractManager: ... scene=flight extractOk=true` 之后就没有下文。
>
> 装 full 包（`adb install -r -d TransAtomicBrain_full_signed(5).apk`）只解决
> `debug.DebugService` 直投能力，**解决不了这道属性门槛**：门槛读的是 ROM 属性
> `persist.sys.fans.support`，非 root 下 `setprop` 会被 property_contexts 拒绝
> （`Failed to set property 'persist.sys.fans.support' to '1'`）。
>
> **2026-11-30 更正：root 机上这道门槛可以直接补。** `setprop persist.sys.fans.support 1`
> 能成功并落盘 `/data/property/persistent_properties`，`IS_FANS_ROM` 每次现读属性，
> 不重启 atomicbrain 就生效。所以 `scenario_flight` 的真实链路入口现在先调
> `trip_environment.ensure_fans_pipeline(dev, r)` 自动补齐，补不上（没 root）才报错。
> `app/runtime/context.py` 的 `_device_fans()`（10 秒缓存）读到的仍是跑之前的原始状态，只用于前端展示。

`mode=auto`（默认）先走真实链路，没出卡再自动降级直投；
`mode=sms` 只走真实链路（先自动补 fans 属性；没 root 补不上就报错，不会静默降级）。

> **别把「日志说已派发」当成出卡**。`card_inject.wait_card()` 在桌面没滑到卡、
> 但 logcat 里有 `handleTpkIntent` 时会返回一句
> `已派发到智慧建议轮播（未在轮播第一屏）` 且 **`box=None`**。场景里必须用
> `found is not None and box is not None` 才算真的出卡 —— 之前漏了这个判断，
> 让一次没出卡的运行误报成了 `path='sms'` 成功。
> 另外 `tacs_tail()` 必须 `grep -v adbd`：adbd 会把执行过的 shell 命令行写进日志，
> 那条命令行本身就带着 `handleTpkIntent|loadTPK`，不过滤就会命中自己造成误报。
