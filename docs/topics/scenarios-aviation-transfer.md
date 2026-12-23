# 航空三张附属卡：易安检、行李转盘、接驳建议

## 航空三张附属卡（易安检 / 行李转盘 / 接驳建议）

航班卡片周围其实还有三张同族卡，都挂在「出行&快递服务」分组下、都是 2×2 的 TPK 卡：

| 场景 id | 卡片 | intentId | serviceId | 预置规则 |
|---|---|---|---|---|
| `airport_security` | 易安检预约 | `transsion.intent.aitips.AITIPS_Airport_Security` | `01468` | 10099（需装支付宝） |
| `baggage_carousel` | 行李转盘 | `transsion.intent.aitips.AITIPS_Baggage_Carousel` | `22568` | **无** |
| `transfer_ride` | 接驳建议 | `transsion.intent.aitips.AITIPS_Transfer_Ride` | `40503` | 10100（航班抵达后发） |

三个模块共用 `scenario_aviation_common.py` 的骨架（`run_card` / `run_generic` /
`reset_tpk_registry`），只有 intent id、serviceId、三语文案、识别关键词四样不同。

### 第一次直投报 `filter by service not found` 怎么办

这是**最常见**的拦路石，而且和卡片本身没关系。日志长这样：

```
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: intentId=...AITIPS_Airport_Security, tpkConfig=null
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: intentId=...AITIPS_Airport_Security, widgetService=null
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by service not found, intentId=...AITIPS_Airport_Security
```

原因：TACS 宿主 `com.transsion.atomiccore` 的本地 Room 库里只登记了 **133** 条 TPK，
而 APK 的 `assets/prebuild_tpk` 有 **156** 条 —— 缺的那 23 条正好包含这三张卡
（还有 `75932` FLIGHT_VARIFLIGHT、`32792` TRAIN_VARIFLIGHT、`49171` Train_Reminder_China
等）。**TPK 文件本身都在 APK 里，只是运行时没登记。**

解法（`scenario_aviation_common.reset_tpk_registry` 已封装）：

```bash
adb -t <tid> shell "pm clear com.transsion.atomiccore"
# 之后 atomiccore 会自动跑 AssetsTpkDownloader.prebuildTpkToDownloadInfo 重新导入：
#   updateIntentDefinitionFromAssets done. newVersion=20261111001100, newList.size=200
# 清单一恢复 156 条，7 张卡全部可投。
```

注意 `card_inject.clear_atomic()` 只清 `com.transsion.launcher3` 与
`com.transsion.atomicbrain`，**不清 atomiccore**，所以这一步要单独做。
`run_card()` 里已经写了兜底：第一次没出卡就自动重建一次注册表再投。

### 为什么易安检要「装了支付宝才出」

`assets/rule/AITIPS_Airport_Security.json` 的原文：

```json
{
  "rule_id": "10099", "active_abilities": [61], "abilities": [13, 61],
  "logic_type": "AND", "conflict_policy": "DROP",
  "rule_constraints": [
    {"ability": 61, "description": "airport security empty ability",
     "logic": "EQUAL", "value_type": "Int",    "values": ["0"]},
    {"ability": 13, "description": "app installed check ability",
     "logic": "EQUAL", "value_type": "String", "values": ["com.eg.android.AlipayGphone"]}
  ]
}
```

ability 13 是 `AppInstallCheckAbility`。没装支付宝时真机打的是

```
TAB.AppInstallCheckAbility: isAbilityMatch:values=[com.eg.android.AlipayGphone] not match.
TAB.RuleManager: isRuleMatch AND not match:sb=13, ruleId=10099
```

**直投路径不经过规则引擎**，所以本机没装支付宝也能出卡 —— 三语素材就是这么采的。

反编译 `classes8.dex` 的 `AppInstallCheckAbility.isAbilityMatch()` 只有四步：
`getValues()` → 逐个字符串调 `PMUtils.isAppInstalled` → （有 `minVersionCode` 时再比
`PMUtils.getPkgVersionCode`）→ 打 `isAbilityMatch:value=… matched.` /
`isAbilityMatch:values=… not match.`。**全程只有包管理查询，没有任何下载、安装、
应用商店跳转的调用。** 同族的 `AirportSecurityAbility.isAbilityMatch()`（ability 61）
和 `TransferRideAbility`（ability 62）都只有两条指令、恒返回 true —— 所以「装没装」这件事
完全由 ability 13 决定，卡出不出来就看那个 App 在不在本机。

这不是易安检/接驳的特例：`assets/rule/*.json` 里带 ability 13 的规则有 32 条
（`AITIPS_COUNTRY_APPS`→`com.transsnet.store`、`AITIPS_COMMUTE_WIDGET_AMAP`→
`com.autonavi.minimap`、`SPOTIFY_RECENT_HABIT`→`com.spotify.music`、
`DIANPING`→`com.dianping.v1` ……），**「装了某个 App 才出这张卡」是整个引擎的通用设计**，
不是某个 TPK 写死的。

#### 点「立即预约」为什么也不跳

TPK 里 `onClickCard` 与 `onClickReserve` 是**同一个 action**：

```json
{"type": "activity", "action": "android.intent.action.VIEW",
 "uri": "alipays://platformapi/startapp?appId=2021001175631285&page=%2FsubPages%2FeSecurity%2FqueryForm&..."}
```

纯 `alipays://` deeplink。没装支付宝时既没有能接这个 scheme 的 Activity、也没有兜底
网页，所以**点整张卡和点「立即预约」都毫无反应**，不会弹应用商店。
（接驳卡的 `onClickTransit` 是同一机制，`alipays://platformapi/startapp?appId=200011235`；
`onClickTaxi` 则是显式 `componentName` 拉起滴滴的
`com.didi.sdk.app.launch.splash.SplashActivity`，没装同样点不动。）

#### 航班/火车按「始发城市 → 终点城市」自动搜真实班次

易安检、行李转盘、接驳卡、火车卡都不再钉死一趟航班/车次：

- 航班系（`flight_reminder` / `transfer_ride` / `baggage_carousel` / `airport_security`）
  都有 `dep_city` + `arr_city` 两个参数。填了城市对就由
  `scenario_flight_api.prepare` 从离线班次表 `flight_routes.json` 取候选，逐班查
  `/api/flight/detail`，**遇到已取消的班次自动顺延到下一班**；出卡成功的那班会记进
  `state_dir()/flight-last.json`，下次一键运行先试它、它被取消再换，不会永远卡在
  上海→北京那几个写死的候选上。城市对没有航班（如重庆→成都）直接报错并提示改坐火车，
  不会偷偷回退沪京。
- 这四个场景也都支持 `flight_source=manual`（前端「航班信息」下拉切到
  「手动填写测试行程」）：手填航班号 + 航线/起降时刻/航站楼/值机柜台，**接口里查不到
  那趟航班也能造出计划态行程**（`prepare` 的 manual 分支会拿真实接口里的同号航班做底，
  查不到就新建一行，再把用户填的字段覆盖上去）。手填模式不走城市对候选、不会被
  取消状态顺延，也不会写进 `flight-last.json`（手填的航班号未必是这条城市对的真实班次，
  记住会污染下次自动查询的首选）。
- 行李转盘在自动查询模式下会跳过「接口没公布转盘号」的班次，继续试下一班；
  切到手填模式时要求用户自己填「转盘号」，否则明确报错而不是静默换班。
- 火车系（`train_first_show` / `train_change` / `train_transfer_ride` /
  `train_gate_change` / `train_gate`）都有 `dep_city` + `arr_city`。填了就由
  `train_routes.search` 实时查 12306 按站对取车次，再用 `/api/train/status` 逐条验证；
  检票口变更卡还会额外跳过「接口没公布原检票口」的车次。留空则维持原来只认
  `train_no` + `train_station` 的老行为。

#### 抽屉里的「支付宝」参数

`scenario_airport_security.run(trigger_app=..., drop_other=...)` 由
`transfer_apps.resolve_alipay` 执行，三档：

| 取值 | 行为 |
|---|---|
| `""`（默认） | 不动设备，只在日志里说明「直投照样出卡，但真实链路会因 ability 13 不成立而不出卡」 |
| `alipay` | 共享盘 `Alipay_12.12.36.7600_APKPure.xapk` 自动安装（XAPK 走 `install-multiple`），装好后点「立即预约」真能跳 |
| `none` | 卸掉支付宝（`drop_other=1` 时才卸），复现「真实链路不出卡 + 点了没反应」 |

`run_generic` 为此新增了 `prepare(dev, r) -> str | None` 钩子：在 `clear_atomic` 和直投
**之前**调用，返回值不为空就当作本次要投的 pageId。装/卸 App 会弹窗、可能改语言，
所以钩子跑完会重取一次 `device_lang` 与文案。

### 三张卡都不受 fans 门槛限制

用 `dex2.py` 逐方法体 grep `IS_FANS_ROM`：`AirportSecurityIntent`（classes4.dex）与
`TransferRideIntent`（classes4.dex）的 8 个方法里**都没有**这个引用，只有
`rule/engine/flight/FlightManager.isEnabled()` 有。也就是说：

- **只有航班出行卡的真实短信链路**被 `persist.sys.fans.support` 门控（root 机可自动打开）；
- 易安检 / 行李转盘 / 接驳建议的直投完全不受影响；
- 但接驳建议的**规则**是 `FlightManager` 在航班抵达后发出的，所以它的真实链路
  也跟着一起被挡住（规则本身恒满足，问题在上游没人调它）。

### 三语言文案与出卡位置

三张卡的渲染字段（都在 `businessData.data` 里）：

| 卡片 | 字段 |
|---|---|
| 易安检 | `tvTitle` / `tvTerminal` / `tvSubtitle` / `btnReserve` |
| 行李转盘 | `tvFlightNo` / `tvBaggageNo` / `tvBaggageLabel` / `tvFromCode` / `tvToCode` / `tvDepartsTime` / `tvArrivesTime` |
| 接驳建议 | `tvTitle` / `tvSubtitle` / `tvTaxiLabel` / `tvTransitLabel` |

实测出卡屏数（轮播位置每次不同，靠竖滑找）：

| 卡片 | 中文 | English | العربية |
|---|---|---|---|
| 易安检 | 第 6 屏 | 第 3 / 7 屏 | 第 7 屏 |
| 行李转盘 | 第 1 屏 | 第 7 屏 | 第 7 屏 |
| 接驳建议 | 第 7 屏 | 第 7 屏 | 第 6 屏 |

> **英文标题要短。** TPK 的标题只容得下 10 个字符左右：`Easy Security Check` 会被
> 截成 `Easy Securit…`，`Security Check` 变成 `Security Che…`。素材最终用的是
> `Easy Check` / `Subtitle: Book fast screening for your flight`。同理
> `Baggage Carousel` 太长，只留 `Baggage`；`Ride-Hailing` 换成 `Taxi`。
> 阿语副标题也一样 —— 太长会被省略号吃掉，素材用的是短版。

### 认卡的坑：盯卡判据必须用这张卡自己的文案

易安检 / 行李转盘 / 接驳建议这类**附属卡**都复用「真实航班短信 → 出卡」那一段，
但**盯卡判据不能复用**。`scenario_flight._run_real` 默认按「航班号 + 值机」认卡，
对易安检卡（卡面只有「易安检预约 / 查询到待出行航班…/ 立即预约」，既无航班号也无「值机」）
会一路刷 `当前屏不是目标卡：易安检预约 / …`，硬等满整观察窗口才判失败 —— 现场表现就是
「明明已经出卡了，还是说识别不了」。

现在 `_run_real` 支持 `probe_keywords` / `probe_words` / `probe_tag` / `probe_step` 四个可选参数
（不传 = 老的航班值机/延误行为），附属卡请务必传自己的 `CARD_KEYWORDS` 并把 `probe_words=()`。

另外两条同样会导致「出了卡却报没出」：
- **场景跑完必须给 `r.pre_hit` 并 `r.confirm()`。** `app/runtime/confirm.py:_confirm_impl` 只认这两样；
  少了它就跑满 90 秒重扫（重扫会把轮播划走）。`scenario_aviation_common.run_card` 已统一补上。
- **`card_inject.wait_card` 返回的 box 必须是卡片本体框**（`card_probe.card_box()`），
  用 `find_widget()` 的整体框抠图会把「智慧建议」标题一起裁进素材。

### 接驳建议卡的三套 page

TPK 40503 里有三份页面配置，**真实链路按「滴滴 / 支付宝装没装」自己挑**：

| 文件 | 行为 | 真实链路什么时候用 |
|---|---|---|
| `pages/index.json` | 打车 + 公交地铁**都显示** | 两个 App 都装了（直投默认也是这套） |
| `pages/index_taxi_only.json` | `tvTransitLabel` 的 `visibility` = `gone` | 只装了滴滴 |
| `pages/index_transit_only.json` | `tvTaxiLabel` 的 `visibility` = `gone` | 只装了支付宝 |
| —— | **根本不出卡** | 两个都没装 |

挑页的逻辑在 `classes4.dex` 的 `TransferRideIntent.resolvePageId()`，逐条指令是：

```
PMUtils.isAppInstalled("com.sdu.didi.psnger")      → hasDidi
PMUtils.isAppInstalled("com.eg.android.AlipayGphone") → hasAlipay
  hasDidi && hasAlipay → "index.json"
  hasDidi             → "index_taxi_only.json"
  hasAlipay            → "index_transit_only.json"
  都没有               → null   → getCardData 直接 return，不出卡
```

`getCardData()` 里对应的日志串是 `getCardData: no didi/alipay, pageId null` ——
**「两个都没装就不出卡」是写死在业务代码里的判断，不是配置。** 同一段里也没有任何
下载/安装调用（`PMUtils.isAppInstalled` 就是 `getPackageManager().getPackageInfo()` 套了
try/catch），所以「装上滴滴才出打车那半个按钮」这件事，引擎从来不打算替你装。

#### 抽屉里的「用哪个 App 承接」参数

`scenario_transfer_ride.run(trigger_app=..., drop_other=...)` 与
`scenario_train_transfer.run(...)` 由 `transfer_apps.resolve` 执行：

| 取值 | 行为 | 落到哪一页 |
|---|---|---|
| `""`（默认） | 只看现状、不装不卸（＝真实链路行为），日志里报当前两个 App 的状态 | 按现状算 |
| `didi` | 确保有滴滴、`drop_other=1` 时卸掉支付宝 | `index_taxi_only.json` |
| `alipay` | 确保有支付宝、`drop_other=1` 时卸掉滴滴 | `index_transit_only.json` |
| `both` | 两个都确保装着 | `index.json` |
| `none` | `drop_other=1` 时两个都卸 | `index.json`（但真实链路此时不出卡） |

> 共享盘 `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk` 里两个包都有：
> 支付宝是 XAPK（`Alipay_12.12.36.7600_APKPure.xapk`，`install-multiple` 两个分包），
> 滴滴是单 APK（`Didi_8.0.20_arm64.apk`，76449476 字节）。`ensure_didi()` / `ensure_alipay()`
> 都能自动装；装不上才抛 `UiError` 并报共享路径与 `_zip_broken` 根因。
> 不想动设备也能看「只有打车」这一页 —— 走下面两个 UI 变体场景，它们只把 `cardData.pageId` 换掉。
>
> **实测（X6765 / 中文）**：只装支付宝、`trigger_app=""` 时 `resolve()` 现算出
> `index_transit_only.json`，出卡文案「接驳建议」，与真实链路一致；只装滴滴时同理走
> `index_taxi_only.json`。两个都没装时直投仍按 `index.json` 画出来（真实链路此时不出卡）。

| 场景 id | pageId | 版式 |
|---|---|---|
| `transfer_ride` | 按 `trigger_app` / 现状 | 主场景，默认 `index.json` |
| `transfer_ride_taxi_only` | `index_taxi_only.json` | 底部只剩「打车」，公交地铁 `gone` |
| `transfer_ride_transit_only` | `index_transit_only.json` | 底部只剩「公交地铁」，打车 `gone` |

前两个变体挂 `scenario_transfer_variant.py`（`hidden={"variant": ...}`），**只换 page、不动设备**；
`transfer_ride` 本体挂 `scenario_transfer_ride.py`，会按 `trigger_app` 真去装/卸 App。

真机 dump 验证过两张变体页的控件树：`taxi_only` 里只有 `接驳建议` + `打车`、`transit_only` 里
只有 `接驳建议` + `公交地铁` —— 缺失的那侧确实是 `gone`，不是被裁掉。`index.json` 那次 dump 时
轮播已经翻走（`wait_card` 命中后控件树被回收，`dump` 里一个文案都没有），所以「两个按钮都在」
这一条以真机截图为准，不拿那次 dump 当证据。

#### 航班抵达卡的真实链路（2026-12-01 重写）

`mode=real` 不再是「硬编码 FM9101 + 写条短信就赌它出卡」，而是和行李转盘同一套骨架：

1. `flight_api.prepared_data(phase="checkin")` 准备计划态 PUSH（自动查询或手填行程）；
2. 调到起飞前 6h1min 写航班短信，等手机自己 `queryOnce` 把行程记下来（见下面「等 PUSH 的窗口」）；
3. 把同一份 payload 置 `FlightState="到达"` 再写一次并回读；
4. 同日调到「到达 + 6 分钟」，回桌面等 `FlightManager` 自己发卡，`card_probe` 轮播找卡入
   库，跑完 finally 恢复服务端原数据。

**识别关键词必须是 `flight_arrived`「航班已抵达」，不是 `card_title`「接驳建议」。** 原生卡的标题
来自 TPK i18n 的 `flight_arrived`；`接驳建议` 只有直投（我们自己往 `tvTitle` 里填）时才出现。
第一版只按「接驳建议」找，真机跑满 120 秒认不到卡，而日志里卡其实 `action=hide` 出现过。
现在 `PROBE_KEYWORDS` 首项是「航班已抵达」，按钮词（打车/公交地铁）**故意不放进**识别条件 ——
它们在别的出行卡里也常见，拿来当判据会截错卡。

**等 PUSH 的窗口是 75 秒（`PUSH_WATCH_SEC`），不是 40 秒。** 短信写入后固件会先自己
`queryOnce` 一轮，偶尔先拿到一版 `dataUpdateSource=QUERY` 的数据并判 `Stale(source=QUERY)`
拒收，隔十几秒重查才认我们写的 PUSH。等待期间看到 Stale 会把计划态覆盖再写一次刷 TTL；
超时报错会带上 `scenario_flight._sms_failure_hint` 的解释，不再只甩一段 logcat。
