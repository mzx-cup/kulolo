# 卫星通话、体验报告与位置感知卡片

**卫星通话卡片**（satellite_call · 玩机技巧卡片）

1. 前置检查：`getprop ro.tr_telephony.satellite.support` 必须输出 **1**，
   否则场景直接中止并提示「不支持卫星通话」
2. 确认 `settings get global satellite_mode_enabled` 为 **1**；不是 1 时自动置 1
3. 确认 `settings get global os_island_play_card_switch` 为 **1**（玩机技巧卡片开关）
4. `pm clear com.transsion.atomicbrain` 清理原子化模拟器
5. 先把系统时间设到 **09:58**，再断开 Wi-Fi / 数据 6 秒并重新连接
6. 把日期推到 **+3 天**、时间设为 **09:59:30**（不是 09:59:00，见下方「卡在
   ability 15 / 17」），保证从网络重连到 10:00 是 **>72h**
7. 回桌面保持亮屏，等待 **10:00** 正常触发
8. 桌面/锁屏出现卫星通话智慧建议卡片 → 截图确认

> 只有 X6766 能做这张卡：`ro.tr_telephony.satellite.support` 只有它是 `1`，
> LK7k（1647125633004405）与 X6765 都是空串。

### 真实规则链路出不了卡：卡在 ability 15 / 17

规则来自 `com.transsion.atomicbrain` 的 `assets/rule/SKILL_SATELLITE_CALL.json`
（`ruleId=10003`，`intent_id=transsion.intent.aitips.AITIPS_SKILL`，
`intent_sub_type=SATELLITE_CALL`）：

```json
{"active_abilities":[2],"abilities":[2,15,17,21,29,43],"logic_type":"AND","conflict_policy":"DROP",
 "rule_constraints":[
  {"ability":2,"description":"time ability","values":["10_00"]},
  {"ability":15,"description":"max count ability","values":["3"]},
  {"ability":17,"description":"net connect time ability","logic":"BIGGER","values":["3"]},
  {"ability":21,"description":"7 day min interval after last show","logic":"SMALLER","values":["7"],"extra":{"type":"DAY"}},
  {"ability":29,"description":"contry area ability","logic":"NOT_CONTAIN","values":["PK","TH","BD","ID","EG"]},
  {"ability":43,"description":"thirty day max count ability","values":["2"]}]}
```

六个 ability 是 **AND**，其中 ability 2 要求时间**正好落在 10:00 那一格**。
场景原来把时间精确设到 `09:59:00`，`cmd alarm set-time` 的跳变会把 10:00 这一次
`TimeTick` 吃掉，规则根本不会被评估。**要喂到 TimeTick 必须设到整分后 20~40 秒**
（如 `09:59:30`）再等它自然走到 10:00。

按这个手法复测（X6766，2027-03-29 09:58 重连 → 09:59:30 → 2027-04-01 10:00），
规则**确实被评估了**（`scenario_satellite.run()` 改完直接真机跑通这一段）：

```
2027-04-01 10:00:00.524 I/TAB.TimeTickDataProvider: dispatch event data, event type: TimeTickEvent
2027-04-01 10:00:00.527 I/TAB.BrainEventManager: TimeTickEvent: currentTime=10_00
2027-04-01 10:00:00.533 I/TAB.RuleSetting: isRuleSkip:ruleId=10003 key=atomic_switch_item_play_skill value=1
2027-04-01 10:00:00.534 I/TAB.MaxCountAbility: isAbilityMatch:value=3 count=0
2027-04-01 10:00:00.535 I/TAB.NetConnectedTimeAbility: isAbilityMatch:values=[3]
2027-04-01 10:00:00.536 I/TAB.RuleManager: isRuleMatch AND not match:sb=15,17, ruleId=10003
```

ability 2（time `10_00`）、21、29、43 都过，**只卡在 15 与 17**：

- **ability 15 `MaxCountAbility`**：`value=3 count=0` —— 要求「这张卡已经展示过
  **正好 3 次**」，本机是 0 次。这是个自指的计数器，没有前 3 次就永远到不了 3。
- **ability 17 `NetConnectedTimeAbility`**：要求联网时长 `BIGGER 3` 天，脚本
  只能伪造系统时间、伪造不了系统的联网时长账本。

两条都是硬性环境条件，脚本造不出来 —— 所以真实链路**从来没有下发过这张卡**。
卡面因此只能靠直投 render data 采集（下一节）。

### 直投 render data 出卡（卡面就是这么拿的）

X6766 的 atomicbrain 带调试服务，可以绕开规则引擎直接灌渲染数据：

```bash
am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
  -a brain.intent.action.DISPATCH_EVENT \
  --es action_type mock_json --es data_type MOCK_INTENT \
  --es request_id sat<ts> --es json_data <base64> --ez json_b64 true
```

载荷（`json_data` 解 base64 后）：

```json
{"intentId":"transsion.intent.aitips.AITIPS_SKILL","intentTimestamp":<ms>,"code":0,
 "serviceInstanceId":"transsion.intent.aitips.AITIPS_SKILL",
 "businessData":{"data":{"intentID":"transsion.intent.aitips.AITIPS_SKILL",
   "suggestion_title":"@tpk/strings/title_sat",
   "suggestion_subTitle":"@tpk/strings/sub_title_sat",
   "image_suggestion_icon":"@tpk_res/images.icon_sat",
   "image_suggestion_bg":"@tpk_res/images.bg_base",
   "suggestion_bgColor":"#FFFFFF"}},
 "dataVersion":1,"intentParams":{}}
```

关键点：**`suggestion_title` 填 TPK 占位符而不是写死文案**，TACS 会按当前
locale 去 `com.transsion.atomicbrain.aitips.skill.tpk` 的 `i18n/*.json` 里解析，
所以一条命令就能拿到三语卡面（切 `cmd locale set-device-locale` 再投即可）。

命中日志：

```
TACS-ServiceDispatchManager: handleTpkIntent: return isVerify=0,
  availableIntentInfo={AITIPS_SKILL, 00003, 0, ...}
TACS-DynamicManager: withoutBuddy: {AITIPS_SKILL, S:00003, 0, suggestions_launcher, 2*2,
  transsion.intent.aitips.AITIPS_SKILL, P:150000.0, 0}
```

回桌面后小部件区文本就是 `['无信号区域使用电话和短信。', '卫星通信', '操作按钮']`，
按 `card_box (639,241,1125,727)` 抠成 512 就是前端那张卡面。

> **LK7k 上这条路走不通**：`cmd package query-services --brief -a brain.intent.action.DISPATCH_EVENT`
> 返回 `No services found`，没有 `.debug.DebugService`。

### 卡面

三张已在 `web-src/public/cards`，米白渐变圆角卡 + 右下角小卫星插画：

| 语言 | 文件 | 字节 | 副标题 → 标题 |
| --- | --- | --- | --- |
| 中文 | `satellite_call_zh.png` | 176722 | 无信号区域使用电话和短信。 → **卫星通信** |
| English | `satellite_call_en.png` | 217869 | Make calls and text messages in no-signal areas. → **Satellite Communication** |
| العربية | `satellite_call_ar.png` | 207633 | إجراء مكالمات وإرسال رسائل نصية في مناطق لا توجد بها إشارة. → **الاتصال عبر الأقمار الصناعية** |

**体验报告卡片**（monthly_summary / yearly_summary · 体验报告卡片）

1. 月度总结：目标时间 = **下个月的第二个周一 08:59**（例：11-04 → 12-14 08:59）
2. 年度总结：目标时间 = **当年 12 月 25 日 08:59**
3. 极速直设系统时间 → **息屏 60 秒** → 上滑解锁 → 等待 **90 秒**让卡片渲染 → 截图确认

**跨国 / 跨城卡片**（位置感知卡片 · 一张卡一个场景）

> 这些卡以前挤在**一个** `cross_region` 里用 `method` 下拉切。但前端卡片库按
> **场景 id** 查卡面（`web-src/src/actions/cards.ts` 的 `artFor` → `cardLangArts`），
> 一个场景只能挂一张卡的图 —— 多张卡共用一个 id，其余的就永远显示不出卡面。
> 所以按 `festival_*` 的做法拆成多个场景（共用 `scenario_cross_region` 模块，
> 用 `hidden` 把 `method` 焊死），剩下 `cross_region` 只留真实定位链路。

**跨国卡是「一次触发、三张轮播」**：下发一次 `country_code=IN`、`city_code` 留空的
LocationEvent 后，桌面智慧建议槽会同时下发三张卡，纵向 swipe 逐屏翻就能依次看到。
三张卡各有一个场景 id、各挂自己那张卡面：

| 场景 id | 做法 | 出的卡 | 语言 |
|---|---|---|---|
| `cross_country_apps` | 发 LocationEvent，`country_code=IN`、`city_code` 留空 | 跨国 · 应用中心（**第 1 张**，`AITIPS_COUNTRY_APPS`，P=750100；卡上大字是 `Local Apps` / `App Center`，两张变体会交替出现） | 中 |
| `cross_country` | 同上 | 跨国 · 漫游流量（**第 2 张**，`CROSS_BORDER_DATA_TRAFFIC`，P=750050） | 中 · 阿 |
| `cross_country_translate` | 同上 | 跨国 · 面对面翻译（**第 3 张**，`AITIPS_COUNTRY_TRANSLATE`，P=750000） | 中 |
| `cross_city_delhi` | 同上，`city_code="1148"` | 跨城 · 德里 | 中 · 英 · 阿 |
| `cross_city_newdelhi` | 同上，`city_code="1057"` | 跨城 · 新德里 | 中 · 英 · 阿 |
| `cross_region` | 真实改定位：上海 (31.230416,121.473701) 亮屏 `wait_min` 分钟 → 新德里 (28.6139,77.209) 亮屏 `wait_min` 分钟 → 上滑回桌面 | 上面几张任意一张 | 跟随系统 |

> 三张卡的优先级：`CITY_INTRO` 750400 > `CITY_ATTRACTIONS` 750300 >
> `CITY_FOOD_INTRO` 750200 > `COUNTRY_APPS` 750100 > `CROSS_BORDER` 750050 >
> `COUNTRY_TRANSLATE` 750000。所以投 `city_code=1148/1057` 时，城际卡会盖在跨国卡前面
> —— 想看跨国三张就别带 city_code。
>
> 翻轮播只能用**纵向** swipe（`input swipe 790 600 790 300 400`，落在小部件
> 571-1005 × 220-654 内）；横向 swipe 会直接翻 launcher 页面。

`cross_country`（漫游流量）**没有英文版**：`en-US` 下 `CROSS_BORDER_DATA_TRAFFIC` 这条
intent 被 TACS 的 intentDefinition 白名单过滤（213 条白名单里没有它），改日期、改时段、
换区域（US / GB / AE / SG）、重启都试过，出不来。应用中心 / 面对面翻译这两张卡面目前
也**只有中文**素材（阿语、英语版同一次触发同样会轮播到，但没单独取证抠图）。

> **2026-12-18 补：TACS 意图定义缺行也会让这三张卡全部触发不出来。**
> 实测 X6765 4426913000852154（X6765-17.0.0.053SP01）的 TACS
> `intent_definition_info`（207 行，listVersion=20261202001100）里
> `CROSS_BORDER_DATA_TRAFFIC` 与 `CROSS_BORDER_DATA_TRAFFIC_V2` 两行都没有，
> 该机 brain 云规则 10114 发 V2 → logcat `handleCreateOrUpdateIntent:
> filter by intentDefinition` 直接丢弃、卡片永远不出来；它的 atomiccore APK
> `assets/prebuild_intent_definition/prebuild_intent_definition.json` 同样没有
> CROSS_BORDER（`pm clear com.transsion.atomiccore` 从 assets 重建也补不回来）。
> 对照机 0826B28000001233（17.0.0.056）两机都有 `CROSS_BORDER_DATA_TRAFFIC`（V2 无），
> 且 `prebuild_tpk_package_list.json` 有 serviceId 71368 / host `com.transtech.gotii` 那条；
> 它内置规则 10020 发 V1 → TACS 放行 → `com.transtech.gotii/com.transtech.gotii.AppWidget`
> 渲染出「漫游流量」白卡（serviceId 750050，不需要装 71368 的 TPK 包，hostPackageName
> 已是 gotii）。所以 `scenario_cross_region.` 现在会：投递遇 "Error: app is in background"
> 时先 `card_inject.warm_demo_host(dev, r, force=True)` 再重发一次（照 app_suggest 先例）；
> 投递后用 `_ensure_intent_defined` 按 method 查 `content://com.transsion.tcs.channel.provider/
> atomicCheckIntentId/<intentId>`（任一候选 result=1 通过，全 result=0 直接 `UiError`
> 说明是 TACS 定义表缺行/filter by intentDefinition，而不是干等超时只剩「桌面没有看到卡片」；
> 查询无结果按未知跳过）。单测 `tests/test_cross_region.py`。

也可以直接命令行跑（绕过后端）：`python scenario_cross_region.py --method mock_city_1148`，
`--method` 仍认原来的四个值。

- 发事件用 `am start-service -n <组件> -a core.intent.action.DISPATCH_EVENT`，
  组件由 `cmd package query-services --brief` 查出（XOS 17 的分块输出也认）。
  代码里直接用 `card_inject.resolve_channel(dev)` 拿 `(组件, action)`，省掉这段探测
- `location` 路径用 test provider 打点：`appops set 2000 android:mock_location allow` →
  `add-test-provider gps` → `set-test-provider-location` → `set-test-provider-enabled gps true`
- 收尾必须**先 `remove-test-provider gps` 再重开一次定位开关**（`settings put secure location_mode`
  先 0 再恢复原值）。顺序反了会让 gps provider 变成「不是 test provider」，之后 add/remove
  全部失效，mock 坐标就永久留在 `dumpsys location` 里（X6765 实测）
