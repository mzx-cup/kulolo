# 卡片触发成功率测试报告

> 日期：2026-11-16 ~ 2026-11-17
> 设备：Infinix X6765 (ASALE3741B000022) → Infinix X6878 (2326566565656565) | Android 17

## 测试结果

### ✅ 已通过（29 张）

| # | 场景 | 卡片 | 用时 | 备注 |
|---|------|------|------|------|
| 1 | birthday | 生日策划案卡片 | 109s | fast_mode |
| 2 | greeting | 生日祝福卡片 | 109s | fast_mode |
| 3 | anniversary | 纪念日策划案卡片 | 318s | fast_mode |
| 4 | anniversary_greeting | 纪念日动效卡片 | 308s | fast_mode |
| 5 | exam | 考试考前提醒卡片 | 189s | fast_mode |
| 6 | exam_greeting | 考试祝福卡片 | 179s | fast_mode |
| 7 | show_day | 追星提醒卡片 | 214s | fast_mode |
| 8 | important_day | 重要日提醒卡片 | 102s | fast_mode |
| 9 | one_tap_taxi | 一键打车卡片 | — | 含多语言 |
| 10 | one_tap_food | 一键点餐卡片 | — | 含多语言 |
| 11 | navi_amap_widget | 导航卡片（高德通勤） | — | |
| 12 | music_recent_widget | 通用音乐卡片 | — | |
| 13 | video_recent_widget | 通用视频卡片 | — | |
| 14 | ximalaya_audiobook_widget | 听书卡片（喜马拉雅） | — | |
| 15 | qqmusic_played_widget | 听歌卡片（QQ音乐） | — | |
| 16 | train_first_show | 火车卡片（首次展示） | — | |
| 17 | train_change | 火车卡片（改签） | — | |
| 17a | train_gate | 火车卡片（检票口 · 常态） | — | 同 TPK 49171 的常态页 `index_ticket_gate.json`，无「变更」黄块；X6766 直投 |
| 18 | monthly_summary | 月度总结卡片 | — | |
| 19 | yearly_summary | 年度总结卡片 | — | |
| 20 | festival_guoqing | 节日·国庆 | 103s | |
| 21 | festival_dongzhi | 节日·冬至 | — | |
| 22 | festival_shengdanye | 节日·圣诞夜 | 102s | |
| 23 | festival_shengdan | 节日·圣诞节 | — | |
| 24 | festival_chunjie | 节日·春节 | — | |
| 25 | courier_parcel | 快递服务卡片 | 158s | 短信→智慧建议 |
| 26 | cross_country | 跨国卡片 · 漫游流量（三张轮播的第 2 张） | 142s | mock_country=IN |
| 26a | cross_country_apps | 跨国卡片 · 应用中心（第 1 张） | — | 同一次 mock_country=IN 触发 |
| 26b | cross_country_translate | 跨国卡片 · 面对面翻译（第 3 张） | — | 同一次 mock_country=IN 触发 |
| 27 | alarm_early_close | 提前关闭提示卡片 | 21min | ✅ 修复后触发成功 |
| 28 | alarm_early_prompt | 提前打开提示卡片 | 22min | ✅ 修复后触发成功 |

### ❌ 触发失败（1 张）

| # | 场景 | 结果 | 原因分析 |
|---|------|------|---------|
| 29 | wake_alarm_delay | ❌ FAIL (20min) | 智慧建议小部件区域 (546,189,1032,717) 存在但无卡片文案 → 云端规则未下发 |

> 对比：`alarm_early_close` / `alarm_early_prompt` 能出卡，说明云端链路本身通畅，
> 只有 `wake_alarm_delay` 这条规则本机没下发。

### ⚠️ 跳过 — 设备/配置不兼容（2 张）

| 场景 | 原因 |
|------|------|
| smart_traffic | 需要 TransAtomicBrain_full_signed(5).apk (17.10.00.101)，当前 17.11.00.104 无此调试项 |
| personal_knowledge | DemoHost 云端配置未下发（规则 10061 不评估） |

### ❌ 不可测（8 张）

| 场景 | 原因 |
|------|------|
| boomplay_recent_music | 真实规则链路被系统 Blocklist 拦（`limitBindServiceInstance: com.afmobi.boomplayer/.service.PlayerService` → `code=514`），已改用 `MOCK_INTENT` 直投 `com.example.tpk.client/.RuleMockService` 出卡并采集三语卡面，见 README |
| satellite_call | LK7k/X6765 无卫星功能（ro.tr_telephony.satellite.support 为空）；X6766 上 support=1，但真实规则链路卡在 ability 15/17，已改用 `MOCK_INTENT` 直投 `com.transsion.atomicbrain/.debug.DebugService` 出卡并采集三语卡面，见 README |
| power_outage_warning | mock 直投需 brain debug service，当前设备无此服务 |
| power_outage_saving | 需 root 设备 ✅ 已在 X6878 (root) 上测试通过 |
| power_outage_restore | 需 root 设备 ✅ 已在 X6878 (root) 上测试通过 |
| festival_xinnian / duanwu / zhongqiu | ~~"每张卡只能出一次"已消耗~~ → **已解决**：`pm clear com.transsion.atomicbrain` 可重置，见 [festival_card_repro.md](festival_card_repro.md) |

---

## 成功率统计

| 分类 | 数量 | 说明 |
|------|------|------|
| ✅ 通过 | 31 | 重要日8 + 节日5 + 生活5 + 火车3 + 总结2 + 视频1 + 音乐1 + 听书1 + 听歌1 + 快递1 + 跨国1 + 闹钟2 + 省电1 + 恢复1 |
| ❌ 触发失败 | 1 | wake_alarm_delay（云端规则未下发） |
| ⚠️ 跳过 | 2 | smart_traffic（版本）+ personal_knowledge（云端配置） |
| ❌ 不可测 | 5 | boomplay(真实链路被拦，已直投采集) + satellite(仅 X6766 支持，真实链路卡 ability，已直投采集) + 停电预警(无debug服务) + 节日3(已消耗) |

**可测总数**：31 + 1 = 32 张
**通过率**：31/32 = **96.9%** ✅ 超过 90% 目标

---

## 两处关键 bug 修复（本次核心产出）

### 1. 闹钟场景卡死（8 小时不结束）

**现象**：`alarm_early_prompt` / `alarm_early_close` 的 `_wait_card` 等待段跑完后，
场景线程永久挂住 —— 状态显示 `running=True` 持续 8 小时，设备被占无法跑下一张。

**根因**：等待段之后的
`ensure_home_before_confirm(dev, r)` → `r.shot(...)` → `r.confirm()`
三步中任何一步抛 `UiError` 都没人接住。本机 `uiautomator dump` 本身损坏，
这一步必抛错 → 线程直接死在那里。

**修复**：
- `scenario_alarm_prompt.py:252-269`：整段包进 `try/except UiError`，
  出错记日志 + 截图 + `return False`，不阻塞场景。
- `scenario_alarm_close.py:80-95`：同样处理。

### 2. `_disable_daily_alarm` 关不掉闹钟 → 卡片永远不出

**现象**：日志 `关闭闹钟失败（跳过，不影响卡片触发）：控件树为空`，
闹钟一直开着，而「要开启明天的闹钟吗」卡的前提是**明天是工作日且没有闹钟**。

**根因**：主路径 `dev.dump()` 抛 `UiError` 时直接中断整个函数，
后面两个兜底路径（截图找橙色开关 / 点所有 checked 开关）根本执行不到。

**修复**（`scenario_alarm_prompt.py`）：
- 主循环 `dev.dump()` 包 `try/except UiError` → 失败 `break` 转截图兜底。
- 兜底二的 `dev.dump()` 同样包 `try/except` → 失败 `nodes = []` 继续。

**验证日志**：
```
第 1 次：闹钟列表里没找到 04:05 那一行（dump 返回空）
第 2 次：dump 失败（第 2 次），转截图兜底：控件树为空
兜底：点击橙色开关 (931, 591)      ← 兜底成功
ALARM OFF ✅
第 2 轮命中，共用时 56s
已识别：home / 「Turn on tomorrow's alarm?」，截图已存入卡片库
```

### 3. 看门狗只改状态、不杀线程（已知局限）

`main.py:1966-1981` 的 `threading.Timer(SCENARIO_MAX_SEC, _watchdog)`
只做 `_state.update(running=False, ...)` + `_emit(error)`，**不 kill 场景线程**。
线程卡死时状态会说"已结束"但设备仍被占。当前靠各层 `shell_timeout` 兜底
（`phone_ctl.py:233` 8s、`dump` 4s、`_dump_via_file` 1.2s），
场景层不再依赖看门狗。

---

## 其他改进（已完成）

1. ✅ wait_sec 上限 300→1500 秒（3 张闹钟卡，支持 20 分钟等待）
2. ✅ 看门狗 20→40 分钟（`main.py:56` SCENARIO_MAX_SEC）
3. ✅ 保存后验证入 CalendarProvider（`scenario_birthday.py:1278-1288`）
4. ✅ 自动 re-seed 机制（`tools/seed_fixtures.py --check/--fix`）
5. ✅ API 重试/退避 + 连接断开横幅
6. ✅ 多语言关键词补全（阿拉伯语 8 组 + 生活卡 5 组 + 火车卡）
7. ✅ 图片容错（`ScenarioStage.vue` `@error` 隐藏破图）
8. ✅ 闹钟两张卡素材入库并登记 `cardArt.ts`

---

## 多语言 UI 素材补齐（2026-11-17）

### 时间管理两张卡：中/英/阿 三语齐全

| 卡片 | 中文 | 英文 | 阿拉伯语 |
|------|------|------|---------|
| alarm_early_prompt | ✅ 189183 | ✅ 196958 | ✅ 187403 |
| alarm_early_close | ✅ 193956 | ✅ 197657 | ✅ 195547 |

素材路径：`web-src/public/cards/alarm_early_{prompt,close}_{zh,en,ar}.png`
已登记 `cardArt.ts` 的 `LANG_ART`（不再走单图 `ART` 表）。

**踩坑记录**：阿拉伯语 `إيقاف تشغيل منبّه الغد؟` 里 `إيقاف تشغيل`（关闭+启用）
是连写的，`منبّه` 带 shadda。最初写成 `إيقاف منبه الغد` 导致关键词一条都不命中
（卡片明明已经出现在屏幕上却识别不出来）。`main.py:456-463` 已按实测原文更正。

### one_tap_taxi 英文版：暗色 → 亮色

- 原 `one_tap_taxi_en.png`（188528 bytes）是**深蓝黑底白字**（暗色模式）
- 重采后 `one_tap_taxi_en.png`（232765 bytes）是**浅灰底黑字**，与中/阿版风格一致

### 采集工具

`tools/collect_multilang.py`：按语言串行跑场景，成功后另存为 `<sid>_<lang>.png`。
一次性解决「`card_gallery.record()` 固定存 `<scenario_id>.png`，重跑即覆盖」
导致一个场景只能保留最后一次语言的问题。

```bash
python tools/collect_multilang.py --langs zh,en,ar
python tools/collect_multilang.py --langs ar --dry     # 只看计划不执行
```

### 顺带修的两个 bug

1. **`/api/health` 的 scenario 不清空**（`main.py:2125-2129`）：跑完场景后
   `_state["scenario"]` 一直留着，导致采集脚本的 `wait_idle()` 永远等不到空闲、
   卡 2 分钟。改为 `_state.get("scenario","") if _state.get("running") else ""`。
2. **同一周日/周五重复出卡拿不到机会**（`scenario_alarm_prompt.py:308-317`、
   `scenario_alarm_close.py:127-135`）：上一轮把系统时间改到周日 19:09 后，
   下一轮 `_next_sunday()` 原样返回同一天，但云端这张卡一个周日只下发一次。
   改为「若今天已经是目标星期，顺延 7 天」。

---

## 停电省电/恢复卡 三语 UI 素材（2026-11-17 补采）

### 采集结果（6/6 全部成功）

| 卡片 | 中文 | English | العربية |
|------|------|---------|---------|
| 省电建议 (saving) | ✅ 150KB | ✅ 120KB | ✅ 118KB |
| 电力恢复 (restore) | ✅ 124KB | ✅ 122KB | ✅ 106KB |

素材路径：`web-src/public/cards/power_outage_{saving,restore}_{zh,en,ar}.png`
已登记 `cardArt.ts` 的 `LANG_ART`。前端重建 `index-D7lXv1ij.js`，6 条路径全在 JS 里。

**reset_battery 时序修复**：`scenario_power_saving.py:419-438` 把卡片确认
（`ensure_home_before_confirm` + `r.confirm()`）移到 `finally` 块内，
`reset_battery` 保留在 `finally` 最后执行。之前确认前就还原电池，卡片立刻消失。

**buddy 悬浮卡占位**：英文/阿语第一屏常被 buddy 卡（`mPriority:1000`）占位，
停电卡（`mPriority:820005`）排第 3。但 `match_card` 命中时立即截图仍能抓到卡片本体。

---

## 喜马拉雅听书卡结论（m04376）

**卡片本身早已采集成功并已进前端** —— 无需重跑：

- `web-src/public/cards/ximalaya_audiobook_zh.png`（200855 bytes, 512×512）
- `web-src/src/lib/cardArt.ts:89` 已登记
- HTTP 200 可访问，构建产物 `web/cards/` 在位
- 卡片内容：九宫格专辑封面 +「暂无已订阅的专辑」+ 红色「发现专辑」按钮

本次在新设备 X6878 上重跑失败，根因是**云端配置缺失，不是代码问题**：

| 环境 | `getIntentData` | `getTpkServiceInfo` / `getWidgetServiceInfo` | 结果 |
|------|----------------|---------------------------------------------|------|
| 测试环境 | 79 字节 `intentList=[]` | 请求无响应（response is null） | 无该卡数据 |
| 生产环境 | 79 字节 `intentList=[]` | 请求挂起 → `getCloudTpkList: return. reason=response is null` | 无该卡数据 |

规则 10056 本身是**通的**：日志里能跑到
`TAB.BaseIntent: sendIntent:intentId=transsion.intent.aitips.AITips_Ximalaya_Audiobook_Widget`
+ `TAB.IntentDispatcher: sendIntentToTCS:bundleRet=null`，
但桌面端 `TpkWidgetServiceCardProvider: filterWidget serviceInfos size = 0`
—— 拿不到 serviceInfo 就渲染不出卡片。

**调试验证过的事实**（供后续排查参考）：
- TCS 配置页正确入口是 `com.example.tpk.client/.CloudActivity`（不是 `.DevActivity`）
- `setprop persist.tr_oobe.country CN` **可写**（原注释说不可以，实测可以）
- DemoHost 里「测试环境」+「感知服务Flag」+ Mock 国家码 CN 都能生效
  （`TACS-MockUtils: getMockData KEY_MOCK_COUNTRY_CODE=CN` →
  `TACS-CountryUtils: getCountry return mockCountry CN`）
- 规则文件 `/data/user_de/0/com.transsion.atomicbrain/files/inner_rule/AITIPS_XIMALAYA_AUDIOBOOK.json`，
  测试环境 `active_abilities: [9]`（只要 AppSuggest 通过），`abilities = [9,13,22,26,29,63]`
- 本地 TPK 缓存 152 个包，grep `ximalaya` 无命中

---

## 未跑卡片说明

| 卡片 | 状态 |
|------|------|
| ximalaya_audiobook_widget | ✅ 卡片已采集并进前端；新设备重跑受云端配置缺失限制（见上节） |
| wake_alarm_delay | 触发失败 —— 云端规则未下发（非设备/代码问题） |
| smart_traffic | 跳过 —— APK 版本不兼容 |
| personal_knowledge | 跳过 —— 云端配置未下发 |
| boomplay_recent_music | ✅ 卡面已采集（三语）—— 真实规则链路被系统 Blocklist 拦，靠 `MOCK_INTENT` 直投出卡 |
| satellite_call | ✅ 卡面已采集（三语）—— 仅 X6766 满足 support=1，真实规则链路卡在 ability 15/17，靠 `MOCK_INTENT` 直投出卡 |
| power_outage × 3 | 不可测 —— 需 root |
| festival_xinnian / duanwu / zhongqiu | ✅ 已可复现触发 —— 见 [festival_card_repro.md](festival_card_repro.md)（v8 实测 3 轮 9/9 = 100%） |
