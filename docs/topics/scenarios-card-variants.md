# 卡片变体：同一个 TPK 换 page（检票口变更 / 航班延误）

## 卡片变体：同一个 TPK 换 page（检票口变更 / 航班延误）

「火车检票口变更」和「航班延误」**都不是新卡**，它们是既有 TPK 的另一个
page —— 卡片底部那个橙黄小方块（「变更」/「延误」）本来就是 TPK 里画好的，
只要让 TPK 渲染对应的 page 就会出现。

### 机制：载荷顶层发 `cardData.pageId`

```python
payload = {
    "intentId": intent_id,
    "intentTimestamp": stamp,
    "code": 0,
    "serviceInstanceId": intent_id,
    "businessData": {"data": {"intentID": intent_id, **data}},
    "cardData": {"pageId": page_id, "updateTime": stamp},   # ← 切页就在这里
    "dataVersion": 1,
    "intentParams": {},
}
```

`cardData` 与 `businessData` **平级**，都在顶层 —— 放进 `businessData.data`
里不会生效（那边只认渲染字段）。这一条在 `card_inject.build_payload()` 里的
写法是：

```python
if page_id:
    payload["cardData"] = {"pageId": page_id, "updateTime": stamp}
```

`inject(dev, r, intent_id, data, *, page_id=None, ...)` 把它透传下去。

这不是猜的 —— `TrainChinaCardPublisher.sendGateTrainIntent(JSONObject, Z)`
的字节码就是按那个 `Z` 布尔挑页名：

```
[147] if-0x38 -> 152
[149] const-string "index_ticket_gate_change.json"
[151] goto -> 177
[152] const-string "index_ticket_gate.json"
[154] invoke TrainChinaCardPublisher.getCardData
```

接着 `getCardData(Ljava/lang/String;)Lorg/json/JSONObject;` 里第一件事就是
`JSONObject.put("pageId", <pageId>)`，然后 `put("updateTime", ...)`、
`JsonDataParser.INSTANCE.addCallingPackage("com.transsion.atomicbrain")`、
`put("options", ...)`。我们直投时手工复现的就是这四步。

### 检票口变更的正式环境流程（2026-12-17 改）

前端 `train_gate_change` 默认 `mode=real`，由 `scenario_train_gate_api.py`
直接请求**正式**服务，不再使用测试环境，也不再调用 `/internal/test-data/train`
测试覆盖接口（正式环境没有该接口）。可填车次、出发站、出发日期；
新检票口参数已删除——正式环境只认车站实际发布的检票口。日期留空使用手机当前测试日，
不自动顺延、更换测试日。

流程：`ensure_prod_cloud` 切到并确认正式云环境 → `require_device_network` 检查默认网络与
正式域名解析 → `_ensure_tacs_train_intent` 确认 TACS 意图定义表有
`AITIPS_Train_Reminder_China` 行（缺行时 `pm clear com.transsion.atomiccore` 重建） →
`POST /api/train/status` 取得计划发车时间及原检票口 → 发车前183分钟写 12306 短信（SmsMock）
→ 等手机日志确认原检票口 → 到发车前180分钟确认常态卡记录了原检票口 → 调时到 90/90/75 分钟
系统广播刷新窗口 → 观察到正式环境公布的新检票口（`parseTrainStatus` 的 `gate`）→ 轮播里
识别带车次、新检票口与「变更」标记的卡。

**TACS 意图定义会被云端清单整表替换删行**（2026-12-17 X6765 实测）：缺
`AITIPS_Train_Reminder_China` 行时派发日志直接
`handleCreateOrUpdateIntent: filter by intentDefinition` 丢弃，卡片永不出——
即使 `parseTrainStatus` 已读到新检票口且 `gateChangeCard=true`。
`pm clear com.transsion.atomiccore` 会清掉 assets 版本标记，TACS 下次启动从 APK assets
重建两张表（实测 `result=0 → result=1`）；清的是渲染层 atomiccore，不是 atomicbrain，
行程与频控不受影响。但 `intent_limit_info` 在 atomiccore 的数据库里，所以重建必须在
`train_quota.prepare_run` 读额度之前做。

2026-12-01 修正的两处坑（都会表现成“链路全跑完但没出卡”）：

- **覆盖接口有两个缓存键，必须都写。** 带 `status=dep` 落
  `train:variflight:station:<站>:<日期>:<车次>:dep`，不带 `status` 落同一前缀的 `:ALL`。
  写哪个只覆盖哪个，手机端用哪个不确定；现在两个键各写一次再分别回查。
  回滚同理：**用查询响应做“恢复体”会把覆盖值恢复回去**，必须显式写回真实检票口。
- **失败必须分四类报，不能统一报“未识别到新检票口”。** 轮询里除了 `card_probe`，
  还解析 logcat 作为独立证据：`gate_read()` 取 `parseTrainStatus: data=` 里的
  `gate`/`shown_gate`，`trip_dropped()` 认 `outside window`/`removeTripByKey`/
  `checkTrain:invalid`。于是四种文案分别是：日志已 `gateChangeCard=true`（卡发了但没识别到）→
  手机仍拿旧口（另一个缓存键或没连测试环境）→ 行程被原生窗口清掉（不会再发请求）→
  根本没 `parseTrainStatus`（短信行程没入库或测试日不匹配）。
  最典型的误判是“行程被清理”：服务端覆盖一直有效，但手机 `TRAIN_SET` 里没有这趟车，
  它压根不发请求，旧代码却报“未识别到新检票口”，看起来像卡片识别问题。
- `getCloudEnv` 在无 `com.transsion.permission.atomiccore.safe` 的机器上抛 SecurityException
  （如 TECNO_LK7k），这种情况单独报“adb shell 无权读取环境”，不要误报成“手机在用生产环境”。
2026-12-03 补的两条真机结论（X6765 实测，改这条链路前务必先看）：

- **TACS 日限 2 次是「下发次数」不是「运行次数」，一张变更卡要吃掉 2 次。**
  原生先发常态卡、再把 `gateChangeCard=true` 的变更卡发一次，两次都算同一个
  `AITIPS_Train_Reminder_China`。次数不够时的日志是
  `I/TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by limit,
  intentId=transsion.intent.aitips.AITIPS_Train_Reminder_China 2 in day`——
  第二次被丢弃，轮播里永远没有变更卡。所以 `train_quota.needed_slots()` 让
  `train_gate_change` 要求 `used + 2 <= 2`（即当天必须还剩 2 次），
  只剩 1 次就顺延，顺延查不到车时明确报「本次运行需要 2 次下发」，不要当成选车失败。
- **测试环境只有「当天」公布检票口，因此「额度满 → 顺延次日」永远选不出车。**
  2026-12-03 当天各车都有 `ticketChecker`；12-04 一律 `status=SUCCESS` 但
  `ticketChecker`/`estDeptime` 全空；12-05 起直接 `FAILED`「火车正晚点查询失败」。
  遇到满额不要反复重试次日，先清掉手机上的 `intent_limit_info` 记录再跑当天。
- **残留行程会让同一趟车永远出不了变更卡。** 上一轮把 `shown_gate` 改成目标检票口后，
  原生 `republishIfChanged:skip ... shown=13A13B current=13A13B` 直接判定没变化，
  `wait_for_main_card` 也永远等不到「展示记录 == 原检票口」。`run()` 现在会在写新短信前
  调 `_clear_stale_trip()`：先 `_wipe_train_sms` 删同车次短信，再
  `_purge_train_set`（推 +400 天 + TIME_TICK）把 TRAIN_SET 清到 0，然后重写行程。

仅限国内火车管线 `persist.sys.fans.support=1`。没有原检票口时明确报错，不自动换日期/车次。
如服务端需要鉴权，可在启动后端前配置 `TRAIN_TEST_API_TOKEN`，不把令牌放入表单。
`mode=mock` 仍保留原来的页面直投调试方式。

火车首次展示、改签、接驳、常态检票口的 `real/sms` 入口由 `scenario_train_sms.py`
统一处理。`sms_mock.py` 复现 SmsMock.exe 内嵌 `send-sms.ps1`：UTF-8 无 BOM 临时
shell 脚本推到手机，按设备时间写入 `sms/inbox`，包含 `date_sent/read/seen/type/restricted=0`。
只删除本轮临时脚本，不清空用户短信收件箱。
如果本机安装 sms-mock skill，统一入口优先用该 skill 的 `-BodyFile` 写入（UTF-8 无 BOM），
不传 `-Cleanup`，先确认 root 再传 `-SkipRoot`；脚本失败直接报错，防止回退重复写入。
航班值机提醒默认 sms，旧 auto 参数也按 sms 执行，不再回退直投。默认6小时前窗口；
24小时前窗口需明确填写次日起飞日期，使触发点仍在手机当前测试日。
实机 17.00.00.122 排查：`Stale(source=QUERY)` 表示 `/api/flight/detail` 返回的
`data.dataUpdateSource` 不是 PUSH，与每日频控耗尽无关；`dataSource=VARIFLIGHT`
不能替代 PUSH。测试环境也需要订阅回调数据，仅写短信无法保证服务器返回 PUSH。
本机固件还要求首次行程入库不晚于起飞前6小时；晚入库不会补发该窗口的值机提醒。
默认短信改为“航班号，完整日期 时间，航线。”，避免旧格式让到达地正则吞掉年月，
将2026年11月26日错误解析成2027年1月26日。测试业务接口可以模拟 PUSH/计划状态，
它仍由原规则出卡，但不代表收到供应商真实推送。航班值机提醒的一键运行已接入该流程：
自动查询真实航班（航班号留空按候选池逐个查）或手动填写航线/时间/值机柜台；先保存原响应，
调用测试接口准备 PUSH/计划态并回读，再经 SmsMock 写短信、同日调时跨节点、确认桌面。
成功、失败、用户停止均在 finally 中恢复服务端原业务字段并回读；恢复文件保存在
`%APPDATA%/phone-remote/flight-api-recovery/`，异常退出或恢复失败时保留原响应供恢复。
手动行程是测试数据；自动查询也会临时模拟未起飞状态。已有行程/点击/频控状态不改写，
达到设备频控或原行程不满足窗口时仍会失败，不换日、清缓存或回退直投。
航班取消只认 `FlightState` 文案（含“取消”/“Cancel”）：实测 `FlightCancelTime` 与
`FlightStateNum` 当天都是 None，按这两个字段判会漏掉“提前取消”。自动查询时已取消的候选
记入 skipped 并继续查下一班（`scenario_flight_api.DEFAULT_CANDIDATES` 八班，也可显式填航班号
插到最前）；因此填了具体航班号但它当天取消时，出的是下一班的卡，不是报错。候选全被取消
才报错，并在文案里指路“航班信息改成手动填写测试行程”。
`/api/flight/detail` 只支持按航班号查询，不带 `flightNo`（或按城市/时间）一律 400，
没有“搜当天某城市所有航班”的入参，候选池是唯一可行的自动搜寻方式。
所有火车/航班短信运行均保留频控：不发 CLEAR_TRAIN_CHECK、不初始化或重启 brain、
不在失败后刷新桌面/清缓存/自动换日。移除了触发次数与自动重试/日期顺延选项。
短信测试还会检查手机的默认网络和测试域名解析：电脑查询成功不代表手机联网，
Wi-Fi 开关打开但未连接时，TrainChinaUtils 会立即返回 fetchTrainStatus:onError。
检票口变更遇到 saveTrainData:has cache 时不会删行程；正常进入 -180 分钟节点，
等待原生 checkTrain 刷新 gate/shown_gate，确认原检票口后才修改服务端的新检票口。
行李转盘已改为短信感知：查询真实航班/转盘号，测试 PUSH 计划态入库，再模拟 ARRIVED，
同日调到到达后6分钟，跨过原生轮询节点；需要非空 BaggageID，结束后恢复服务端原响应。
它由当前固件 FlightService 的原生领域分支发布，不依赖独立的规则 JSON，也不直投卡片。
航班延误也已接入短信：测试 PUSH 设为延误，保留计划时间并增加预计起降时间，
按预计起飞前6小时跨节点，要求桌面同时命中航班号与“延误”标记，结束恢复服务端。
值机/延误写入前只读 MMKV 有效区的最后 flight_trips，不会扫描过期尾部当作当前状态；
明确填写晚入库的航班会直接报出首次入库及节点时间，自动选择仅跳过业务时间不合格候选，
遇到点击、关闭或规则频控仍停止，不换航班绕过。新短信不会重建旧行程的 createdAt。
若 SmsDataPercept 明确报告本条短信 bulk-import skipped dispatch，则补写同一短信一次；
仅处理尚未投递感知的写入，不针对规则/频控失败重写，不清理短信或服务状态。

卡片数据页增加平均耗时、失败次数排名、24小时活跃度；运行记录支持搜索、结果筛选、
分批查看更多与导出筛选结果。趋势时间轴放大手柄，提供日期输入和快捷范围，
拖动期间延后后台数据重绘，切换趋势模式保留已选日期范围。
成功、失败收尾均保留本轮设备时间，避免自动校时跨日；恢复校时仍可由用户手动执行。
改签必须保留第一趟，再写入不同车次的“改签成功”短信；G12 10:00/G14 11:00
真机验证：07:00展示G12，写G14后10:01展示G14。10:01距11:00是59分钟，
因此按“第一班发车后、第二班临近发车”窗口处理，并非严格的第二班发车前3小时。
火车、航班与其附属卡在前端检测到 `root.is_root=false` 时统一置灰，后端同时检查
`adb shell id` 的 uid=0，防止绕过前端门禁。首次展示/改签中文素材已用本次真机卡面重新裁切。

### 两张卡的参数对照

| | 火车检票口变更 | 航班延误 |
|---|---|---|
| TPK | `trainreminder_China` **49171** | `flightreminder` **65376** |
| intentId | `transsion.intent.aitips.AITIPS_Train_Reminder_China` | `transsion.intent.aitips.AITIPS_Flight_Reminder` |
| 变体页 | `index_ticket_gate_change.json` | `index_depart_delay.json` |
| 常态页 | `index_ticket_gate.json` | `index.json` |
| 黄方块控件 | `tvGateChangeChip`（id 属性写成 `"tvStatus"`） | `tvStatus` |
| 方块定位 | `layout_constraintStart_toEndOf=@id/tvGateNo` | `layout_constraintStart_toEndOf=@id/tvDepartsTime` |
| 背景色 | `#33FF5F0F`（20% 透明橙） | `#33FF5F0F` |
| 文字色 | `#FF5F0F` | `#FF5F0F` |
| 图标 | `@tpk/assets/images/change.png`（236 B） | `@tpk/assets/images/delay_22.png` |
| 圆角 / 字号 | `cornerRadius=3dp` / `textSize=9dp` | `cornerRadius=3dp` / `textSize=8dp` |

> **火车卡要认准 49171。** `assets/prebuild_tpk` 里有三个火车 TPK：
> `36092` = `AITIPS_Train_Reminder`、`49171` = `AITIPS_Train_Reminder_China`、
> `32792` = `TRAIN_VARIFLIGHT`。「检票口 + 变更方块」这套页只存在于 **49171**。

### 变体页与常态页的差异

两张卡都只差 data 块里的几个字段，页结构完全一样：

```
变体: delayVisibility=visible   delay_bg_color=#33FF5F0F
      delay_text_color=#FF5F0F  delay_22_image=<图片>
常态: delayVisibility=gone      delay_bg_color=#00000000
      delay_text_color=#00000000 delay_22_image=""
```

航班延误页还额外把 `checkInVisibility` 与 `separatorVisibility` 设成 `gone`
—— 延误了就不再给「办理值机」入口，也不画那条分隔线。

### 检票口常态：同一张卡的另一半（场景 `train_gate`）

火车检票口这张卡实际上是**两种形态**，版式逐像素一致，只差 B15 右边那个橙黄
「变更」小方块画不画：

| | 场景 | 页 | data 块 |
|---|---|---|---|
| 变更（有黄块） | `train_gate_change` | `index_ticket_gate_change.json` | `delayVisibility=visible` + 橙底橙字 + `change.png` |
| **常态（无黄块）** | **`train_gate`** | **`index_ticket_gate.json`** | **`delayVisibility=gone` + 全透明 + 空图串** |

真实链路里 `TrainChinaCardPublisher.sendGateTrainIntent(JSONObject, Z)` 的 `Z`
就是这个开关：12306 短信解析出车次与检票口之后，**第一次出卡走常态**
（`Z=false`），只有检票口真的变了才补一张「变更」（`Z=true`）。所以常态不是
「另一张卡」，而是同一张卡先出现的那一版。

跑法（`app/runtime/catalog/` 里把 `change: False` 放进场景的 `hidden`，由
`_allowed_params` 自动带成默认值，前端不用多一个开关）：

```bash
python scenario_train_gate.py --normal --serial <SN> --wait-sec 40
```

```python
# 后端 / 前端走场景 id 即可
POST /api/scenario/train_gate  {"serial": "...", "wait_sec": 40}
#   → params 回显里能看到 "change": False
```

认卡关键词要换：常态卡上没有「变更」两个字了，只能靠 `("D7923", "检票口")`
（英文 `"Ticket gate"`、阿语 `"بوابة التذكرة"`）。**不要用「检票口」单独判**——
两种形态都有这三个字，会截错。

### 渲染字段

火车检票口变更（`businessData.data`）：

```python
{"tvTrainNo": "D7923", "tvDepartsTime": "09:30", "tvFromCode": "重庆西",
 "tvGateNo": "B15", "tvGateLabel": "检票口", "tvChangeLabel": "变更",
 "delayVisibility": "visible", "delay_bg_color": "#33FF5F0F",
 "delay_text_color": "#FF5F0F",
 "delay_22_image": "@tpk/assets/images/change.png"}
```

航班延误：

```python
{"tvFlightNo": "MU9191", "tvFromCityName": "上海虹桥", "tvFromTerminal": "T2",
 "tvToCityName": "北京首都", "tvToTerminal": "T2", "tvDepartsTime": "15:00",
 "tvArrivesTime": "17:20", "flightDelayedLabel": "延误",
 "delayVisibility": "visible", "delay_bg_color": "#33FF5F0F",
 "delay_text_color": "#FF5F0F",
 "delay_22_image": "@tpk/assets/images/delay_22.png",
 "checkInVisibility": "gone", "separatorVisibility": "gone"}
```

> 两个 TPK 都**只有 `zh-CN.json` 与 `en-US.json`，没有阿语 i18n**。
> 中文/英文能照抄 TPK 里的键值，阿语得自己填 —— `DELAY_LABEL` 与
> `scenario_train_gate.CARD_TEXTS["ar"]` 里就是这么来的。

### 只能直投：真实链路全被 fans 挡着

用户问过「是不是需要再写入短信才行」。答案是**不需要，而且写了也没用**：

火车卡四条真实入口全部带 fans 判定 ——

```
updateTrainInfo:skip not fans rom.
refreshTrainStatus:skip not fans rom.
saveTrainData:not fans rom,but 12306 train.
transferRide:skip later fans trip trainNo=
```

航班延误分支同理，走的是 `FlightManager.isEnabled()`，第一道门槛就是
`persist.sys.fans.support == 1`。所以在既非 FANS 版、又没有 root 的机器上，
**直投是唯一路径**；root 机由 `ensure_fans_pipeline` 自动补属性，真实链路可走。

顺带说一句：`D:\Users\admin\.dsh\skills\sms-mock\SKILL.md` 里完全没有提到
「检票口变更」或「延误」这两种场景 —— 它只讲通用的短信感知链路，
`samples/` 目录实际也是空的。

### 实测（设备 Infinix X6766 `ro.build.version.sdk=37`）

| | 火车检票口变更 | 火车检票口常态 | 航班延误 |
|---|---|---|---|
| 出卡位置 | 第 2 屏 | 第 2 屏 | 第 3 屏 |
| 单轮耗时 | 约 26 秒 | 约 27 秒 | 约 31 秒 |
| 成功率 | **5/5 = 100%** | **后端一键运行 1/1 命中** | **5/5 = 100%** |
| 卡片本体 | `(611,213)-(1153,801)` | 同左 | 同左 |
| 卡面裁切 | `(639,238,1125,724)` | `(639,241,1125,727)` | 同左 |

```bash
python scenario_train_gate.py --wait-sec 40 --serial <SN>     # 火车检票口变更
python scenario_train_gate.py --normal --wait-sec 40 --serial <SN>   # 火车检票口常态
python scenario_flight.py --mode mock --variant delay \
       --wait-sec 40 --serial <SN>                            # 航班延误
```

### 采图的两个坑

1. **裁切框必须用卡片本体 `(639,238,1125,724)`**，不能用 `wait_card` 返回的
   `box=(611,213,1153,801)` —— 后者是「智慧建议」控件的整体框，底部还带着
   「智慧建议」那行标签，裁出来会多一条字。第一版 `train_gate_change_zh.png`
   就是这么报废的（107943 B → 修正后 91866 B）。
2. **关键词必须用这张卡独有的文案**。第一次跑航班延误时用了「重庆」，结果
   命中了上一轮残留的火车卡（那卡上也有「重庆西」），截到的是火车卡。
   换成 `("MU9191", "延误")` 才对。
