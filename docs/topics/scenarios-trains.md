# 火车卡片：首次展示、改签与待出行接驳

### 火车卡片（首次展示 / 改签 / 待出行接驳）

三个场景在 **`生活`** 分组下，共用 `scenario_train_card.py`，差异在 `--kind`
（`first` / `change` / `transfer`）。

| 场景 id | kind | 卡片 | 本机状态 |
| --- | --- | --- | --- |
| `train_first_show` | `first` | G3357 / 重庆北 → 成都东 / 06:40 PM | ✅ 出卡 |
| `train_change` | `change` | 同上（日期换成改签后的那天） | ✅ 出卡 |
| `train_transfer_ride` | `transfer` | 火车出发提醒 + 接驳 | ✅ 出卡（root 机自动开 `persist.sys.fans.support`、两个接驳 App 都没装时自动装滴滴，见下文「接驳卡的开关现在会自动打开」） |

**火车卡不走 `AppSuggestEvent` 规则**，规则目录（`assets/rule/*.json`，81 个文件）
里根本没有火车规则。它是一条独立的短信管线：写 12306 短信 → `SmsDataPercept`
观察者扫到 → `SmsRegexExtractManager` 用 `struct_train_cn_trip_generic` 正则解析
→ `SmsExtractEvent` → `EventManager.saveTrainBooking` → `TrainUtils.saveTrainData`
入库 → 之后靠 `TimeTickEvent` 每分钟驱动 `checkTrain()` 到点发 intent。

**时间轴**（以发车 18:40 为例，两个时刻都算好了才出卡）：

    12:25  写短信（必须落在发车前 6 小时内，否则 saveTrainData 不入库）
    15:40  派发 TimeTickEvent → checkTrain 命中 depart-3h → 出卡

**四个必须知道的坑**（全是真机试出来的，改这个模块前先看）：

1. **发件人要跟着 `persist.sys.fans.support` 走，两边相反。**
   `TrainUtils.saveTrainData` 里有一条
   「`!IS_FANS_ROM && FANS_SENDER_SET.contains(senderId)` → 打日志后 **return**」，
   而 `TrainUtils.init()` 硬编码 `FANS_SENDER_SET.add("12306")`：
   - **FANS ROM（`persist.sys.fans.support=1`）**：发件人必须 `12306`，否则走 China 管线的
     那条会把它当「不是中国管线的短信」丢掉（`saveTrainData:skip sender not owned by
     china pipeline.`），国际线也被 `contains` 判死。
   - **非 FANS ROM**：发件人填 `12306` 反而不入库，填 `10690300` 之类的普通号码才会入库。

   模块用 `_fans_rom(dev)` 读这个属性自动选 `SENDER_FANS` / `SENDER_NON_FANS`，
   两台机器都能直接跑。日志分别是 `saveTrainData:not fans rom,but 12306 train.`
   （丢弃）和 `saveTrainData: departTime=... size=1`（入库）。
2. **去重只看车次号、不看日期 —— 撞上了会自动自愈。** `saveTrainData` 遍历 `TRAIN_SET`，
   拿到缓存里的 `train_no` 跟当前的比，相同就 `saveTrainData:has cache trainNo=<x>`
   直接 return（反编译 `classes16.dex` 字节 218-286 确认过）。所以换一天写短信照样被拦。
   唯一可靠的清法是借 `checkTrain` 自己的过期清理：「当前时间 − 发车时间 > 1 小时」的行程
   会被移出 `TRAIN_SET`。

   第二轮重试前模块自己会做三件事（顺序不能反）：

   ```
   _wipe_train_sms(dev, r)       # ① content delete 掉收件箱里所有含 G3357 的短信
   _purge_train_set(dev, r, depart)  # ② 时间推到 新发车 + 400 天 → 派 TIME_TICK → 等 TRAIN_SET size=0
   重发新短信                      # ③ 时间拨回 write_at，insert_sms 一条新行程
   ```

   - **① 必须删短信**：感知器按 `date` 增量扫，TRAIN_SET 清空后那条旧短信会被**重新解析**、
     死局立刻复发。`content delete --uri content://sms --where "body LIKE '%G3357%'"`
     在 shell 上直接生效（无需 root）。
   - **② 推 400 天而不是「旧行程发车 1 天后」**：旧行程的发车时间可能比新行程更远，
     按旧行程 +1 天推得不够就清不掉；+400 天保证任何残留行程都已发车超 1 小时。
     清成功会打 `checkTrain: TRAIN_SET size=0（残留行程已清空）`。
   - **② 派 tick 必须确认送达**（`_tick`）：刚改过系统时间的那一次
     `am start-service` 会被系统拒，回显末尾多一行 `Error: app is in background uid null`，
     服务根本没起来、`checkTrain` 不会跑、logcat 一片空白。而 `checkTrain` 在 `TRAIN_SET`
     为空时**一行日志都不打**（入口 `Set.isEmpty` 直接 return，反编译 `classes16.dex` 确认），
     于是「没日志」既可能是「已清空」也可能是「tick 没送达」。
     `_tick()` 以 `BrainEventManager: TimeTickEvent` / `onBusEvent: ... TimeTickEvent`
     作为回执，8 秒没回执就重派（最多 3 次），确认送达后「没日志」才能安全地读作「集合已空」。
   - 只在 `attempt > 1` 时触发，正常情况一次就过，不多花这几秒。

   `CLEAR_TRAIN_CHECK` 那条 mock 通道：FANS ROM 上清的是当前使用的那份
   （`clearTrainCheckDataForDebug: TRAIN_SET cleared`）**直接有效**；非 FANS ROM 上
   清的是 `TrainChinaUtils` 的 `TRAIN_CHECK_DATA_CHINA`，而真正在用的是 `TrainUtils`
   的 `TRAIN_CHECK_DATA`，**清不到** —— 所以仍保留它当尽力而为，真正的兜底是上面三步。

   > 已知边界：如果新行程的 `date` 与旧行程完全相同（同一天同一时刻），删掉后重发**不会**
   > 被再次解析（感知器按 date 去重）。正常流程里 `_pick_day` 会每天 +1 天，碰不到；
   > 万一撞上，`_MAX_DAY_TRIES` 的下一轮会换日期，仍然能自愈。
3. **出卡时刻是发车前 3 小时，不是 6 小时。** `checkTrain` 里
   `v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)`：`v13` 为真才判
   `depart-6h`（主卡）和 `depart-4h`（检票口），`!v13` 判的是 `depart-3h`
   （走 `sendIndiaTrainIntent`，但渲染出来的还是 `AITIPS_Train_Reminder`，
   文案与主卡一致）。所以「3 小时」这个数字恰好跟 FANS 无关，是本任务能跑通的关键。
4. **必须手动派发 `TimeTickEvent`，且只能走 DemoHost 的 `RuleMockService`。**
   `am start-service -n com.example.tpk.client/.RuleMockService
   -a core.intent.action.DISPATCH_EVENT --es data_type TIME_TICK
   --es action_type listener --es json_data '{}'`。
   **改完系统时间后的第一次派发常常被拒**（回显末尾 `Error: app is in background uid null`），
   所以模块统一走 `_tick(dev, r)`：派一次、等 `TimeTickEvent` 回执、没回执重派。
   出卡前那次 `TIME_TICK` 也用它 —— 只 log 回显异常就继续，会漏掉「卡片根本没被驱动」的情况。
   改用 `com.transsion.atomicbrain/.debug.DebugService` 会报
   `Error: Not found; no service started`（新型号 release 包已把那个服务裁掉，
   本机 `query-services -a brain.intent.action.DISPATCH_EVENT` 直接 `No services found`）。

**接驳卡的开关现在会自动打开**：`AITIPS_Transfer_Ride` 只由
`TrainChinaCardPublisher.sendTransferRide` 发出，它的唯一上游是
`TrainChinaUtils.syncFansTripCards` ← `checkTrainOnWorker` ← `TrainChinaUtils.checkTrain`，
而 `EventManager.onBusEvent(TimeTickEvent)` 用 `shouldRunChinaTrainPipeline()`
（这个方法体就是 `return FeedbackUtils.IS_FANS_ROM`，smali 只有两条指令）
在国内线 / 国际线之间分流。开关为假时永远走 `TrainUtils.checkTrain`，
China 那条线一步都不执行，接驳卡/退票/停运都出不来。

2026-11-30 在 X6765（root）上实测推翻了以前的一条结论：

```
adb shell setprop persist.sys.fans.support 1     # 退出码 0
adb shell getprop persist.sys.fans.support      # → 1
adb shell cat /data/property/persistent_properties   # 落盘，重启仍在
```

也就是说 `persist.sys.fans.support` **不是只读的，root 机可以直接写**
（以前看到的 `Failed to set property ... See dmesg` 是非 root 的 shell 用户
被 SELinux 挡住时的报错，不是属性本身只读）。而且 `FeedbackUtils.IS_FANS_ROM`
是每次判定现读属性、不是构造期缓存 —— 同一台机器上 atomicbrain 进程 PID 没变，
setprop 之后当场就走 China 管线（logcat 里能看到 `TAB.TrainChinaCardPublisher:
sendTrainIntent`），**不需要 force-stop / 重启原子服务**。

所以四条真实链路（火车首次/改签/接驳、检票口变更、航班短信、行李转盘）的入口
统一改成调用 `trip_environment.ensure_fans_pipeline(dev, r)`：已经是 `1` 直接过；
为空但设备 root 就自动 `setprop` 并读回校验；既不为 1 又不是 root 才抛
`UiError`，文案说明需要 root 而不是「需要 FANS ROM」这种用户改不了的事。
`app/runtime/catalog/` 里原来的 `unsupported_note` 字段保留（当前无调用点），文案同步改口径。

发件人也跟着这个属性走：`ensure_fans_pipeline` 把属性打开之后，
`scenario_train_sms._sender()` 读到 `1` 就会用 `12306`（而不是
`10690300`）—— 否则自动开完属性反而踩上面第 1 条「发件人反着填」的坑。

**接驳卡还有第二道门，和 fans 无关**：短信解析成功、TRAIN_SET 里也有行程，
但 `TrainChinaUtils.maybeSendTransferRide` 一进门先查
`PMUtils.isAppInstalled("com.sdu.didi.psnger")` / 支付宝，两个都没装就
`logcat` 打一行 `transferRide:skip no didi/alipay` 后直接 `return`，
`TransferRideIntent.resolvePageId()` 根本不会被调用，卡永远不出现。
直投那条路一直有 `transfer_apps.resolve` 管装/卸，但真实链路
（`scenario_train_sms.run`）原来完全没碰这一步 —— 2026-11-30 补上的
`transfer_apps.ensure_real()` 就是干这个：`trigger_app` 为空且两个都没装时
自动装滴滴（共享盘 `Didi_8.0.20_arm64.apk`，76MB 单 APK；支付宝是 388MB
的 XAPK，装起来慢一个量级所以不做默认），装完按 `index_taxi_only.json` 出卡。
`trigger_app` / `drop_other` 从 `app/runtime/catalog/` 的 `train_transfer_ride` 参数
经 `scenario_train_transfer` → `scenario_train_card` → `scenario_train_sms`
一路透传。同车次旧短信撞 `saveTrainData:has cache` 时，
`scenario_train_sms.write_and_parse()` 会自动删旧短信 + 把时间推到发车 400 天后
触发 TRAIN_SET 过期清理再重发（最多 3 次），不需要手工清库。

真实链路实测（X6765，2026-11-30）：两个 App 都没装的状态下跑
`train_transfer_ride`，54.0 秒出卡，`card_text` = `火车将发车 / 可选择适合你的
抵达方式 / 打车`，`page_used` = `index_taxi_only.json`。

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


---

## 火车待出行接驳卡片（train_transfer_ride）

**这不是一张新卡 —— 它是接驳建议 TPK `40503` 的火车变体。**

「火车将发车」这句文案本来就写在接驳建议 TPK 自己的 `i18n/zh-CN.json` 里：

```json
{"strings": {
  "card_title": "接驳建议",
  "flight_arrived": "航班已抵达",
  "choose_transfer": "可选择适合你的接驳方式",
  "train_arrived": "火车将发车",
  "choose_transfer_train": "可选择适合你的抵达方式",
  "taxi": "打车",
  "transit": "公交地铁"}}
```

`i18n/en-US.json` 对应 `train_arrived:"The train will depart"`、
`choose_transfer_train:"Choose the arrival method that suits you"`。
TPK 文件在 `D:\代码\.dsh-tmp\apkprobe\tpks\com.transsion.atomicbrain.aitips.flightshuttle.tpk`。

所以火车版 = **同一个 TPK 40503 / 同一个 intentId，只是把 `tvTitle` 填成
「火车将发车」、`tvSubtitle` 填成「可选择适合你的抵达方式」**。不需要新 TPK，
也不需要新的 intentId。

| 项 | 值 |
|---|---|
| 场景 id | `train_transfer_ride`（默认真实链路；两个接驳 App 都没装时自动装滴滴。下文「为什么不做真实链路」是 2026-11 之前的旧口径） |
| intentId | `transsion.intent.aitips.AITIPS_Transfer_Ride` |
| serviceId | `40503` |
| 渲染字段 | `tvTitle` / `tvSubtitle` / `tvTaxiLabel` / `tvTransitLabel` |
| 模块 | `scenario_train_transfer.py`（复用 `scenario_aviation_common.run_generic`） |
| 分组 / 图标 | 出行&快递服务 / `train` |

### 三语文案

| 字段 | 中文 | English | العربية |
|---|---|---|---|
| `tvTitle` | 火车将发车 | The train will depart | سيغادر القطار |
| `tvSubtitle` | 可选择适合你的抵达方式 | Choose how you arrive | اختر وسيلة الوصول |
| `tvTaxiLabel` | 打车 | Taxi | سيارة أجرة |
| `tvTransitLabel` | 公交地铁 | Transit | النقل العام |

> **英文必须缩短，别照抄 i18n。** TPK 的副标题只有两行、按钮宽度也固定，
> 直接抄 `Choose the arrival method that suits you` 会渲染成
> `Choose the arrival method that suits…`，`Ride-Hailing` 会变成
> `Ride-Haili…`。最终用的是 `Choose how you arrive` / `Taxi`。
> 中文和阿拉伯语照抄原文即可，宽度够。

### 为什么当年不做真实链路（2026-11-30 已过时）

> 下面这段是这台机器还没 root 时的结论，现在默认值已经改成 `mode=real`：
> `ensure_fans_pipeline()` 会自动 setprop，`transfer_apps.ensure_real()` 会在
> 滴滴/支付宝都没装时自动装滴滴，真实链路实测 54 秒出卡。保留这段是因为它解释了
> 那四条 `skip` 日志的出处，排查时还用得上。

火车那条真实链路（`AITIPS_Train_Reminder` / `36092`）在 `TrainManager` 里同样被
`persist.sys.fans.support` 挡死，反编译出来的日志串有四条：

```
updateTrainInfo:skip not fans rom.
refreshTrainStatus:skip not fans rom.
saveTrainData:not fans rom,but 12306 train.
transferRide:skip later fans trip trainNo=
```

当时这台测试机该属性为空、又没有 root，所以真实短信链路必然不出卡。
（2026-11-30 更新：X6765 上 root 可直接 setprop 打开，已有 `ensure_fans_pipeline` 自动补齐，
这条结论对 root 机不再成立。）
**直投不受影响** —— `TransferRideIntent` 本身不含 `IS_FANS_ROM` 引用
（只有 `FlightManager` 与 `TrainManager` 有）。

### 实测

设备 Infinix X6766（`ro.build.version.sdk=37`，已装 full 包）：

| 项 | 结果 |
|---|---|
| 出卡位置 | 第 3 屏（中文 / English / العربية 一致） |
| 卡片本体 | `(611,213)-(1153,801)`，与接驳建议卡完全相同 |
| 单轮耗时 | 约 31 秒 |
| 成功率 | **8/8 = 100%**（中文连跑 8 次） |

```bash
python scenario_train_transfer.py --wait-sec 40 --serial <SN>
```

### 采图必须用命中帧

这次踩过一个坑值得记下来：`wait_card` 返回后再单独 `screencap`，中间隔的
几百毫秒足够让智慧建议小部件轮播翻走 —— 第一版英文素材截到的其实是
**轮播切过来的航班卡（TV6402 办理值机）**。

正确做法是把截屏挂在 `Runner.shot` 钩子上：`find_card_by_swipe` 的顺序是
「dump → 命中 → `r.shot(tag)` → return」，`shot` 被调用那一刻画面还是那一帧。

```python
class R:
    def shot(self, tag):
        adb("shell", f"screencap -p -d {MAIN_DISPLAY} /sdcard/_hit.png")
        adb("pull", "/sdcard/_hit.png", path)
```

> `MAIN_DISPLAY` 从 `dumpsys SurfaceFlinger --display-id` 拿。X6766 有两个
> display（主屏 `4630946578623132546`、SPIDEV 副屏 `4630946705400921729`），
> `screencap` 必须带 `-d`，否则报 `Display Id '0' is not valid` 或拿到空白图。
