# 停电预警、省电与恢复卡片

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

**目标日期为什么是 2026-12-01**：规则 64379 查的是「目标日 D 的 D+1」公告，而 KPLC 只发布
未来约 5 天的公告（`kplc_api.fetch()` 实测 2026-12-07 起全 0）。`2026-12-01` 的次日有一条
`region="NAIROBI REGION"` / `area="SYOKIMAU"` / `county="PARTS OF MACHAKOS COUNTY"` /
`06:00~14:00 UTC`（= 09:00~17:00 EAT）的公告，按 `region` 匹配到 `Nairobi` 拿 WEAK 就够了
（64379 用 `d.d()`，只要 `!=NONE`）。**换日前先跑 `kplc_api.fetch()` 确认次日有公告**：
`2026-12-02`（D+1=12-03 有 10 条）也仍然可用。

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

> **只走真实链路（`mode=real`，默认）；`mode=mock` 只剩直投渲染调试，不参与一键运行。**
> 当前 X6765（atomicbrain 17.00.00.124）上这张卡的真实链路被 ROM 结构性挡住，见本节末尾的
> 「为什么这台机器出不来」。

省电卡不是独立 TPK —— 它就是**停电预警那张 TPK 64379 换到另一个 page**。TPK 包里一共
三个 page：

| page | 卡片 |
|---|---|
| `pages/index.json` | 停电预警（`tvDate` / `tvTimeRange` / `tvSubtitle`） |
| `pages/index_v2.json` | **省电建议**（`tvDescription` / `tvPowerSave`） |
| `pages/index_v3.json` | **电力恢复时间**（`tvTimeRange` / `tvSubtitle` / `tvSource`） |

换页靠载荷**顶层**的 `cardData.pageId`，`card_inject.build_payload()` 的第四个参数就是它：

```python
ci.inject(dev, r, ci.INTENT_OUTAGE,
          {"tvTitle": "省电建议",
           "tvDescription": "当前所在区域处于停电，建议您及时开启省电模式以保障日常使用。",
           "tvPowerSave": "开启省电模式"},
          page_id="index_v2.json")
```

这条路绕开「root + 联网查 KPLC 公告 + 改时区 + 注入电量」四重依赖，几秒出卡，
**只用来单独看这三种 page 的样式**。一键运行默认 `mode=real`；旧版 `mode=auto` 的
「先直投、失败再退真实」已删除 —— 失败会直接报错，不会静默降级成直投。

#### 真实链路（mode=real，默认）

> 需要 **root 版设备**（要 `setprop persist.*`、`pm clear`、写 `/data/user_de/0` 下的 MMKV）。

规则 64380（`AITIPS_Power_outage_saving`，与预警卡共用 intent，靠
`businessData.tvData.tvTitle` 区分）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发（到点就触发） |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 51 | `EQUAL false` | **不在充电** |
| 31 | `EQUAL 49` | **电量 ≤ 49%** |

流程（`scenario_power_saving.py` 的 `run()`，三步都必要）：

1. 装 `TransAtomicBrain`、时区改内罗毕、国家改 KE、解锁回桌面
2. 系统时间先调到目标日 **12:29** → `pm clear atomiccore` + `pm clear atomicbrain`
3. **断网**（`svc wifi disable` + `svc data disable`）。不断网时 atomicbrain 启动后
   50~60 秒就会真去拉 KPLC 接口，把刚写进去的缓存覆盖掉；而真实公告的 `county` 里
   永远没有 `KE-xx`，覆盖回去 64380 要求的 STRONG 就再也凑不出来。
4. `brain_mmkv.write_kplc_cache()` 写 `brain_SP` 的 5 个键：`kplc_outages_json`
   （一条 `county="KE-30"`、`outageDate=目标日`、时间窗覆盖 12:30 的公告）、
   `kplc_outages_fetch_time`（设备当前毫秒，规则要求 7 天内）、`kplc_outages_cache_date`
   （必须严格等于目标日）、`kplc_resident_area`、`kplc_location_semantic_json`
5. `inject_battery()` 走 DebugService 的 **query 通道**注入 `BATTERY_LEVEL=30` 与
   `BATTERY_CHARGER=false`（`dumpsys battery` 对 atomicbrain 无效，它读的是 provider）
6. 时间拨到 **12:30** → 息屏 10 秒 → 亮屏上滑解锁 → 出卡
7. `finally`：恢复网络 → `am force-stop atomicbrain`（query 注入只活在进程里）→
   `dumpsys battery reset` → 还原时区/国家

默认目标日 **2026-12-02**（`app/runtime/catalog/` 场景目录）；KPLC 只发布未来约 5 天的公告，
换日前先 `kplc_api.fetch()` 确认当天有公告。**注意**：写进去的公告只是「让规则引擎有
本地缓存可读」，规则的 ability 评估、`d.c()` 的 STRONG 判定、TPK 渲染仍然全是真的。

**为什么这台机器出不来（X6765 / atomicbrain 17.00.00.124）**：三条都是结构性死门，
不是脚本没写对 ——

1. 真实 KPLC 公告的 `county` 只有 `""` 或 `PARTS OF XXX COUNTY`、`noticeId` 是纯数字，
   永远匹配不上 `KE-\d+`，所以 64380/64381 要求的 STRONG 在真实数据下不可能成立
   （这也是要写缓存的原因）；
2. `aitips/b;->f(ruleId)` 的 sparse-switch 表里**没有 64380/64381**，取不到 `atomic_switch_item_*`
   键名 → key 为空 → `return true`（skip），意图阶段 `business/k;->h()` 根本不会执行。
   真机 logcat 就是 `isRuleSkip:ruleId=64380 key= value=1`；
3. 设备上**没有 64380/64381 自己的 TPK**（`tpk_package/` 158 项里 grep 不到），
   两张卡只能借 64379 的 `index_v2.json` / `index_v3.json` 渲染 —— 那正是直投在做的事。

所以 `mode=real` 在这台机器上会失败，并在错误里逐条列出上面三点（`diagnose_rule_support()`
会把 `isRuleSkip` 证据打到日志）。**不会静默降级成直投。**

**停电恢复卡片**（power_outage_restore · 停电建议）

> **只走真实链路（`mode=real`，默认）；`mode=mock` 只剩直投渲染调试。**
> 与省电卡同源，同样被 ROM 的 `isRuleSkip` + 无独立 TPK 挡住，见上节末尾。

```python
ci.inject(dev, r, ci.INTENT_OUTAGE,
          {"tvTitle": "电力恢复时间", "tvTimeRange": "17:00",
           "tvSubtitle": "请耐心等候", "tvSource": "基于KPLC官方渠道"},
          page_id="index_v3.json")
```

**英文标题必须用 `Power restoration`**，不能用 `Power restored` —— 后者在真机上会被
TPK 标题行截断成 `Power restore…`，`RESTORE_HINTS_EN` 里的词就匹配不上了（实测英文
第一次失败就是这个原因）。中文与阿语照抄 TPK page 的 data 块即可。

#### 真实链路（mode=real / auto 的后半段）

规则 64381（`AITIPS_Power_outage_restoration`）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发 |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 21 | `SMALLER 60 MIN` | 两张恢复卡之间至少 60 分钟 |

流程与省电卡相同，区别只有三点：

1. **不注入电量**（规则 64381 根本不看电量/充电状态）；
2. 时间拨到 **16:30**（公告开始 2 小时后、结束前），而不是 12:30。`d.f(..., hours=2)`
   要求 `now >= start + 2h` 且 `now < end`，缓存里那条公告的时间窗必须同时满足；
3. **进流程第一件事就 `dumpsys battery reset`**。三张停电卡同属
   `conflict_group: kplc_power_outage_active`，先到的会把后来的 DROP 掉。
   上一轮省电卡留下的电池 mock 是**持久的**（`dumpsys battery set` 会一直覆盖真实电量），
   不清就会让省电卡一直先出，日志里能看到
   `TAB.BlackoutIntent: sendIntent: blocked by conflict_group, scenario=RESTORATION`。

**两条真机上踩出来的通用前提**：

1. **写 MMKV 必须排在 `pm clear` 之后**：`pm clear com.transsion.atomicbrain` 会把
   `files/mmkv/brain_SP` 一起删掉，先写等于白写。写之前要 `am force-stop` + `kill -9`
   让进程放开 mmap，写完再拉起（`brain_mmkv.write_entries` 已经做好这条链）。
2. **`dumpsys battery set` 是持久的**，只有 `dumpsys battery reset` 能还原。跑完必须 reset。

#### 判定出卡（两路通用）

真实路径下先看 `TAB.RuleSetting: isRuleSkip:ruleId=64380 key= value=` 与
`TAB.RuleManager: isRuleMatch AND match:sb=...`，再看 `TAB.BlackoutIntent` 有没有
`matchPowerSaving:cache hit` / `sendIntent`；直投路径下**优先看桌面控件树里的卡片标题**：中 `省电建议` / `电力恢复时间`、
英 `Power saving` / `Power restoration`、阿 `توفير الطاقة` / `استعادة الكهرباء`。
第一屏被别的卡占位时退一步查 `logcat -d -s TpkServiceCardProvider:D` 里带 `tvTitle`
且含对应语言关键词的行。**注意日志会截断长标题**（阿拉伯语 `توفير الطاقة` 打成
`توفير ال***`），所以 logcat 侧要用短词（`توفير` / `استعادة`）而不是完整标题。

`ACSDK-W-Cs2*264379: checkDestroyJob:SUGGESTION_LAUNCHER=hide, checkCount=1` **不代表失败**，
只是卡片被轮播隐藏，继续滑小部件仍能翻到。

三种语言实测（X6766 非 root 版，`mode=mock` 各一轮）：

| 语言 | 省电卡 | 恢复卡 | 命中屏 | 耗时 |
|---|---|---|---|---|
| 中文 | `省电建议` | `电力恢复时间` | 省电第 1 屏 / 恢复第 1~2 屏 | ~30 秒 |
| 英文 | `Power saving` | `Power restoration` | 第 1 屏 | ~30 秒 |
| 阿语 | `توفير الطاقة` | `استعادة الكهرباء` | 第 1 屏 | ~30 秒 |

素材 `web-src/public/cards/power_outage_saving_{zh,en,ar}.png` 与
`power_outage_restore_{zh,en,ar}.png` 是**这一版 TPK 的实拍**（旧素材上英文还是
`Save Power` / `Battery Saver`，已经对不上，本轮重采过）。
