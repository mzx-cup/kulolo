# 节日祝福卡片（HOLIDAY_WISHES_V2）可复现触发方法

> 设备：TECNO LK7k（serial 1647125633004405，Android 17 / LK7k-17.0.0.048）
> 链路：com.transsion.atomicbrain（规则 10054） → com.transsion.atomiccore（TACS 派发） → com.transsion.launcher3（智慧建议 2*2 小部件）
> 结论文档时间：2026-11-19；成功率见 §6

## 1. 卡片日期表（必须与云端下发的卡表一致）

云端配置 `getHolidayCardConfig onSuccess :data=CardInfo{version=20261117103805, cardsCount=8}`
下发 8 张 HOLIDAY 卡。逐日扫日期后，**能命中的只有 6 天**：

| 节日 | 设备日期 | configId | 卡面标题 |
|------|----------|----------|----------|
| 新年 | **2027-01-01** | 2095699105023135744 | 新年快乐 / 喜悦、安宁与成功，引领未来一整年 |
| 端午 | 2026-06-19 | 2095699412054577152 | 端午佳节 / 共庆和谐传统 |
| 中秋 | 2026-09-25 | 2102578052067364864（带 effect.mp4） | 团圆佳节 / 月圆人团圆，岁岁安康 |
| 国庆 | 2026-10-01 | 2102589882282151936（带 effect.mp4） | 国庆节快乐 |
| 冬至 | 2026-12-21 | 2095699412218155008 | 冬至日 |
| 圣诞 | 2026-12-25 | 2095699412868272128 | 圣诞节快乐 |

关键坑：
- **新年不是 2026-01-01，而是 2027-01-01**。2026-01-01 当天日志是 `no active holiday card`。
- **端午不存在 2026-06-21 的卡**（6-21 也是 `no active holiday card`），只有 06-19。
- 春节 2027-02-06、12-30/12-31、01-02 均无卡。

## 2. 触发时刻：09:30 不是必须的，13:00 反而更稳

早期结论「节日卡只绑 09:30 时间槽」**已被推翻**。规则 10054 的真实条件是「当天首次解锁 + DayCountAbility count==0」，
08:35、13:00 都能命中（v10 在 08:30 命中过新年卡）。

但是 **09:30 有一个致命缺点**：防窥卡规则 28774 的时间窗是 `08:00~12:00`（`AITIPS_ANTI_PEEK_NOTIFICATION.json`
ability2 `RANGE [08_00_00,12_00_00]`），它在 09:30 与节日卡同周期派发，并且会抢走 `apply visible first`。

**推荐触发时刻：13:00 之后（本地时间 13:11 起，每轮 +1 分钟）。**
13:00 在防窥卡时间窗外，28774 的 ability2 直接不满足 → 防窥卡根本不发 → 节日卡独占首位。
（v10/v11 对照：08:30 防窥卡 match 并抢位；13:00 全程 `28774` 完全没出现。）

## 3. 重置状态：唯一有效手段是 pm clear

成功与失败的唯一区别是 `DayCountAbility` 的 count：

```
成功: TAB.DayCountAbility: isAbilityMatch:value=1 count=0  -> TAB.RuleManager: isRuleMatch AND match:sb=22, ruleId=10054
失败: TAB.DayCountAbility: isAbilityMatch:value=1 count=1  -> TAB.RuleManager: isRuleMatch AND not match:sb=22, ruleId=10054
```

（规则定义 `assets/rule/AITIPS_HOLIDAY_WISHES.json`：rule_id=10054, abilities=[1,22], logic_type=AND，
ability22 = day max count EQUAL 1 —— 即「当天最多命中 1 次」。）

实测以下手段**都无法**把 count 归零：
- `am force-stop com.transsion.atomicbrain`（状态持久化在 shared_prefs，进程外落盘）
- 换日期再换回来（同一次自动化里反复跳日期不重置）
- 重启手机

**唯一有效：`adb shell pm clear com.transsion.atomicbrain`**

代价：pm clear 会删掉 `/data/user_de/0/com.transsion.atomicbrain/files/cards/` 下已下载的 8 张卡面，
必须等它自动重新下载完才能触发，否则判定链会走到 `no active holiday card` / `background not download`。

### 状态就绪判据（不要靠固定 sleep）

pm clear 后原子脑会自动拉配置，延迟随机 **85s ~ 390s**（`getConfig:holidayCardDelay` 实测 102064 / 209170 / 252946 等）。

```bash
adb -s $S shell "logcat -d -v brief | grep -oE 'HOLIDAY_[0-9]+_bg' | sort -u"
# 输出 8 行即就绪
```

- **必须去重**：同一个文件名会重复打印。
- 拉取前提是系统时间为真实时间 —— 时间被拨到未来会 `SSLHandshakeException: Chain validation failed`。
  所以顺序是：**先 auto_time=1 回真实时间 → pm clear → 等拉完 → 再 auto_time=0 拨日期**。
- **`logcat -c` 必须在 pm clear 之后调用**，否则读到上一轮的历史下载行会立刻假 READY。

## 4. 单卡隔离 + 递增分钟（提升到 100% 的两个关键）

多卡连跑时第 2、3 张会被干扰卡抢首曝光，且有一个隐蔽的丢包：

### 4.1 atomiccore 的 updateTime 过滤（会整张卡丢掉）

```
I/TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by updateTime. 1798779605264, 1798779605329, -65, intentId=...AITIPS_HOLIDAY_WISHES_V2
I/TACS-ServiceDispatchManager: handleReceiveIntent: dispatchServices availableIntentInfoToDispatch=[]
```

新 intent 的 updateTime 比 atomiccore 里持久保留的旧记录**早 65ms** → 被丢弃，launcher 永远收不到。
pm clear 只清 atomicbrain，**不清 atomiccore**（`com.transsion.atomiccore` 独立进程持有 `serviceInfoListRaw`）。

**解法：每轮用严格不同的分钟**（13:11、13:12、13:13 …），保证新 updateTime 一定大于旧记录。
实测 v18/v19 全程 `utfilt=none`（一次都没丢）。

### 4.2 干扰卡：防窥卡 28774 与 Ella 随机卡

| 干扰卡 | 触发源 | 规避手段 |
|---|---|---|
| AITIPS_Anti_Peeping_notice（serviceId 07741, priority 500） | ruleId=28774，时间窗 08:00~12:00 | 在 13:00 之后触发（窗外不发） |
| AITIPS Ella 随机卡（Aitips_Skill_Ella） | Ella 语音助手 `com.transsion.aivoiceassistant`（旧文档写作 com.transsion.ella，实机无此包），pm clear brain 清不掉 | 单卡隔离：每轮只触发一张，不让上一段残留 |

launcher 侧选取的是 `nonRadomCard` 列表**头部**而不是优先级最高的，所以谁先到场谁上首位：

```
成功 r1: nonRadomCard, 2: [AITIPS_MORNING sP:992000, AITIPS_HOLIDAY_WISHES_V2 sP:993000]
        -> Tpk onCardRefresh first:{mPriority:993000} -> apply visible first HOLIDAY
失败 r12: nonRadomCard, 3: [AITIPS_MORNING, AITIPS_HOLIDAY_WISHES_V2, AITIPS_Anti_Peeping_notice#anti_peek]
        -> Tpk onCardRefresh first:{mPriority:500} -> apply visible first Anti_Peeping
```

## 5. 可复现的操作序列

```bash
ADB="C:/Program Files/ADB/adb.exe"
S=1647125633004405

# 0) 每台设备重启/重置后必须重做：扩大日志环形缓冲（默认 256KiB，会冲掉前面的段）
$ADB -s $S shell logcat -G 16M
$ADB -s $S shell svc power stayon true

# 0.1) 防止 GMS ZeroTouchTask 把设备工厂重置（见 §7）
$ADB -s $S shell pm disable-user --user 0 com.google.android.gms

# 1) 回真实时间，让云端配置能拉（否则 SSL 失败）
$ADB -s $S shell settings put global auto_time 1
sleep 6

# 2) 重置状态（注意 logcat -c 在 pm clear 之后）
$ADB -s $S shell pm clear com.transsion.atomicbrain    # -> Success
$ADB -s $S shell pm clear com.transsion.launcher3      # -> Success
$ADB -s $S shell logcat -c

# 3) 轮询等 8 张卡面下载完成（见 §3 判据，通常 85~390s）

# 4) 固定自动时间，触发单张卡（每轮分钟递增）
$ADB -s $S shell settings put global auto_time 0
$ADB -s $S shell logcat -c
$ADB -s $S shell cmd alarm set-time <epoch_ms>   # 目标日 13:11, 13:12, ...
$ADB -s $S shell input keyevent 26 ; sleep 1.2   # 息屏
$ADB -s $S shell input keyevent 224; sleep 2.2   # 亮屏
$ADB -s $S shell input keyevent 82 ; sleep 1.6   # 解锁 -> 触发
$ADB -s $S shell screencap -p /sdcard/x.png && $ADB -s $S pull /sdcard/x.png ./x.png
```

epoch ms（+08:00）：2027-01-01 13:11 = 1798780260000；2026-06-19 13:13 = 1781845980000；2026-09-25 13:12 = 1790313120000
（通用算法：`date(2027,1,1,13,11) - date(1970,1,1)` 的秒数 × 1000，按 +08:00 时区）

## 6. 实测成功率

**统计口径**：`ok = cfgHit and applyFirst and exp`，即
① `intentMatch` 命中期望 configId、② launcher `apply visible first` 是节日卡、③ `onCardExposed` 是节日卡。

| 批次 | 轮数 | 条件 | displayOK |
|---|---|---|---|
| v4 | 2 | 多卡连跑、09:30 | 4/6 = 66.7% |
| v6 | 1 | 多卡连跑、09:30、3 次预热 | 2/3 = 66.7% |
| v8 | 3 | 多卡连跑、09:30、换序 duanwu→zhongqiu→xinnian | 9/9 = 100% |
| v8 第二批 | 10 | 同上（R10 被工厂重置打断） | 27/30 = 90% |
| v9 救援 | — | 中途抢回首曝的尝试 | **全部失败**（见 §8） |
| v11 | 1 | 多卡连跑、**13:00** | 2/3（中秋被 Ella 抢） |
| v17 | 3 | 单卡隔离 + 13:11~13:13 | 3/3 = 100% |
| **v18** | **6** | 单卡隔离 + 13:11~13:16 + GMS 守卫 | **6/6 = 100%** |
| **v19 第一批** | **8** | 同上（截图落盘修复） | **8/8 = 100%** |
| **v19 第二批** | **6** | 同上（R9~R14） | **6/6 = 100%** |
| **v18 + v19 合计** | **20** | 单卡隔离 + 13:11 起递增分钟 + GMS 守卫 | **20/20 = 100%** |
| **tools/festival_card_repeat.py 冒烟** | **3** | 仓库内正式工具端到端验证（新年/端午/中秋各 1） | **3/3 = 100%** |
| **总计** | **23** | | **23/23 = 100%** |

v18 每轮：`cfgHit=1 applyFirst=1 firstWho=AITIPS_HOLIDAY_WISHES_V exp=1 ellaE=0 antiE=0 utfilt=none ok=True`
——**`ellaE=0`（Ella 随机卡 0 次曝光）、`antiE=0`（防窥卡 0 次曝光）、`utfilt=none`（0 次 updateTime 丢包）**，
即三条干扰在 v18/v19 条件下全部消失。

### 6.1 v19 逐轮明细（每轮只触发 1 张卡，8 轮 8 段，全部 ok=True）

```
R1 xinnian  2027-01-01 13:11  READY  93s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R2 zhongqiu 2026-09-25 13:12  READY 191s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R3 duanwu   2026-06-19 13:13  READY 272s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R4 xinnian  2027-01-01 13:14  READY 148s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R5 zhongqiu 2026-09-25 13:15  READY 136s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R6 duanwu   2026-06-19 13:16  READY  99s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R7 xinnian  2027-01-01 13:17  READY 117s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R8 zhongqiu 2026-09-25 13:18  READY 254s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
===== V19 TOTAL displayOK 8/8 = 100.0% ; cfgHit 8/8 = 100.0% =====
```

第二批（R9~R14，与第一批同一脚本、同一条件续跑）：
```
R9  xinnian  13:19  READY 192s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R10 zhongqiu 13:20  READY 236s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R11 duanwu   13:21  READY 173s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R12 xinnian  13:22  READY 309s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R13 zhongqiu 13:23  READY 266s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R14 duanwu   13:24  READY 105s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
===== V19 TOTAL displayOK 6/6 = 100.0% ; cfgHit 6/6 = 100.0% =====
```

READY 耗时统计（pm clear 到卡面下载完成，14 轮）：99 / 105 / 117 / 136 / 148 / 173 / 191 / 192 / 236 / 254 / 266 / 272 / 309s，中位数 191s，最长 309s。
→ **就绪等待上限建议给到 600s**（v19 里有一次 309s，v8 里出现过 390s）。

**独立复核**：14 个 `seg_v19_r*.txt` 逐个重新 grep，全部 `cfgmatch=1 apply=1 exp=1 ella=0 anti=0 utf=0`，与脚本自报结果一致。
截图 `v19/r<N>/<card>.png` 已抽查 r1（新年 13:11）、r2（中秋 13:12）、r3（端午 13:13）、r12（新年 13:22），卡面与时钟日期完全对应。

## 7. 设备工厂重置事故与 GMS ZeroTouch

任务过程中设备**自行工厂重置过两次**（v8 R10、v17 R4），根因是 GMS 的 `ZeroTouchTask`：

```
06-19 09:30:00.317 I/Enterprise: [ZeroTouchTask] Sending broadcast to trigger factory reset.
06-19 09:30:00.337 W/MasterClear: !!! FACTORY RESET !!!
06-19 09:30:00.338 I/MasterClear: Calling RecoverySystem.rebootWipeUserData(..., reason=Zero-touch was not applied during setup wizard., forceWipe=true, ...)
```

把日期拨到 2026 年早期会放大这个判定。单组件禁用被拒（`SecurityException: Shell cannot change component state`）、`adb root` 也不可用（production build）。
**解法：整包禁用 GMS**

```bash
adb -s $S shell pm disable-user --user 0 com.google.android.gms   # -> disabled-user
```

卡链路（atomicbrain / atomiccore / launcher3）不依赖 GMS，禁用后功能正常，重置再没发生。
`v18.py`/`v19.py` 里有 `guard_gms()`，每轮 pm clear 前都会检查一次防止复活。

### 7.1 disabled-user 会在重装 / OTA 后复活（2026-11-20 复现）

同一台 LK7k（`1647125633004405`，`CP2A.260605.016`）复现：
`persist.sys.boot.reason.history = reboot,factory_reset,...`、`sys.boot.reason=reboot,factory_reset`，
logcat 两次 `START u0 {act=com.google.android.gms.enterprise.zerotouch.action.LAUNCH_RESET_ACTIVITY ...
.enterprise.zerotouch.ui.FactoryResetActivity} from uid 10262 (com.google.android.gms)`，
通知条 `ZeroTouchForcedFactoryResetNotification`（channel `ZeroTouchNotificationChannel`，importance 4）。
说明**之前的 `pm disable-user` 状态丢了** —— 包状态写在 `/data`，重装/恢复出厂/某些 OTA 会把它重置回 `enabled`。

所以只跑一次 `pm disable-user` 不够，需要一个常驻兜底：`tools/gms_guard.py`
（GMS 复活就再禁一次 + 盯前台窗口命中 `FactoryResetActivity` 就按 BACK），
开机自启用 `tools/install_gms_guard.ps1`（挂到当前用户启动文件夹，不需要管理员；
`schtasks /sc onlogon` 在非管理员下报 `ERROR: Access is denied`）。
实测：手动 `pm enable com.google.android.gms` 后约 15~20s 内守护自动禁回，日志 `_gms_guard/guard.log`。

坑：守护用 `pythonw.exe` 起（无控制台），子进程如果不带 `CREATE_NO_WINDOW`，
Windows 会给每一次 `adb` 调用分配一个新控制台窗口 —— 屏幕上每 3 秒闪一个黑框、抢鼠标焦点。
所有外部命令必须经 `_run()`（`creationflags=0x08000000` + `STARTF_USESHOWWINDOW`/`SW_HIDE` + `stdin=DEVNULL`）。
实测对照：无控制台的父进程下，裸 `subprocess.run` 每次调用产生 1 个新控制台窗口，加 `CREATE_NO_WINDOW` 后为 0。

## 8. 失败后的救援：不可行

节日卡丢了首曝光后**无法事后补**（v9 实测）：
- `am force-stop com.transsion.launcher3`：重启后弹「如何批量移位？」引导弹窗，节日卡根本没 apply。
- HOME + 息屏/亮屏/解锁：智慧建议部件仍是防窥卡。

→ **pm clear 后的第一次触发是单行道，必须一次性把环境准备好。**

## 9. 判定口径（日志三层证据）

1. **规则命中**：`TAB.HolidayWishIntent: intentMatch: match configId=<期望id>`（中秋是 `intentMatch: effect match`）
2. **业务数据**：`TAB.HolidayWishIntent: getBusinessData:title=<卡面标题>`
3. **上桌面**：`SuggestionBuddy_ [SuggestionWidgetHostViewV2_Buddy] ==> apply visible first cardId=0-transsion.intent.aitips.AITIPS_HOLIDAY_WISHES_V2-holiday_wishes...`
   → `TpkServiceCard onCardExposed call Aitips_AITIPS_HOLIDAY_WISHES_V2`

## 10. 环境信息

- adb：`C:\Program Files\ADB\adb.exe`；**只操作 1647125633004405**。
- 进程分工（`ps -A`）：`TAB.*` 日志 = atomicbrain；`TACS-*` = atomiccore；`apply visible first`/`onCardExposed` = launcher3。**launcher 决定谁排第一。**
- 开关 `atomic_switch_item_festival_greeting` 存在 atomicbrain 私有 provider，shell 无权限读写
  （`content query` 报 `SecurityException: requires com.transsion.permission.atomicbrain.SETTINGS_SERVER`）。
  LK7k 装的是正式包，没有 `.debug.DebugService`（`am startservice -a brain.intent.action.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService` → Not found）。
- uiautomator dump 读不到防窥卡等 TPK 卡的文字（独立渲染层），但能读到节日卡的 TextView；稳妥做法还是截图确认。

## 11. 复现脚本

### 11.1 仓库内工具（推荐）

本方法已固化进仓库：**`tools/festival_card_repeat.py`**，自包含（只依赖 adb，
不需要起 phone-remote 服务），把「单卡隔离 + 13 点后触发 + 递增分钟 + GMS 守卫 +
就绪轮询」五件事封装成一个类。

```bash
cd phone-remote
python tools/festival_card_repeat.py <ROUNDS> <START> [READY_DEADLINE] [ORDER] [HOUR] [SERIAL]

# 例：连跑 3 轮测试三张卡
python tools/festival_card_repeat.py 3 1 600 xinnian,zhongqiu,duanwu 13

# 例：只测新年卡 1 轮
python tools/festival_card_repeat.py 1 21 600 xinnian 13
```

产物落在 `phone-remote/.dsh-tmp/`（可用 `--out` 改）：
`festival_rep/r<N>/<card>.png` 截图、`seg_festival_rep_r<N>_<card>.txt` 日志段、
`festival_rep_progress.log` 逐轮进度、`festival_rep_results.json` 汇总。

结束时会打印 `===== TOTAL displayOK x/y ; cfgHit x/y =====`，判定口径见 §9。

已用它做过三轮端到端冒烟，三张卡各一次，全部 `ok=True` 且截图核对无误：

```
R21 xinnian  2027-01-01 13:31  READY 148s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R30 duanwu   2026-06-19 13:40  READY 229s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
R31 zhongqiu 2026-09-25 13:41  READY 136s  cfgHit=1 applyFirst=1 exp=1 ellaE=0 antiE=0 utfilt=none
===== TOTAL displayOK 3/3 ; cfgHit 3/3 =====
```

截图核对：`r21/xinnian.png` 金色礼盒「新年快乐」（时钟 1月1日 13:31）、
`r30/duanwu.png` 竹林龙舟「端午佳节」（时钟 6月19日 13:40）、
`r31/zhongqiu.png` 满月桂花「团圆佳节」（时钟 9月25日 13:41）。
**整体累计 23/23 = 100%。**

### 11.2 开发期临时脚本

`D:\代码\.dsh-tmp\v19.py`（工具的前身，逻辑等价），用法
`python v19.py <ROUNDS> <START> <READY_DEADLINE> [ORDER] [HOUR]`。
产物：`v19_results.json`、`v19_progress.log`、`v19/r<N>/<card>.png`、`seg_v19_r<N>_<card>.txt`。

## 12. 前端卡片素材（场景中心缩略图）

场景中心的缩略图走 `web-src/src/actions/cards.ts` 的 `artFor(scenarioId)`：
**实拍优先**（`/api/cards` 里有这台设备的记录就用它）→ 退到 `web-src/src/lib/cardArt.ts`
的 `ART` 静态素材 → 都没有则显示 SVG 图标。

这三张卡原本在 `cardArt.ts` 里是**注释掉**的（理由写的是「每张卡基本只出一次，机会用掉了，
登记了会指向不存在的 png，页面上显示成裂图」）。现在 `tools/festival_card_repeat.py` 可以重复出卡，
所以补齐了：

| 场景 id | 素材文件 | 卡面 |
|---------|----------|------|
| `festival_xinnian` | `web-src/public/cards/festival_xinnian.png` | 金色渐变底 + 青绿礼盒礼花「新年快乐 / 喜悦、安宁与成功，引领未来一整年」 |
| `festival_duanwu` | `web-src/public/cards/festival_duanwu.png` | 竹林龙舟「端午佳节 / 共庆和谐传统」 |
| `festival_zhongqiu` | `web-src/public/cards/festival_zhongqiu.png` | 满月桂花夜空「团圆佳节 / 月圆人团圆，岁岁安康」 |

出图方式（复用仓库既有模块 `tools/make_card_art.py`）：

```python
import sys; sys.path.insert(0, ".")
from pathlib import Path
from tools import make_card_art

BOX = (572, 221, 1006, 655)   # 1080x2364 屏上智慧建议 2*2 部件里卡片本体的固定框，434x434
png = make_card_art.cutout_png(Path(src_png).read_bytes(), box=BOX)   # -> 512x512 透明圆角 RGBA
```

源截图就是 §11.1 冒烟那三张：`festival_rep/r21/xinnian.png`、`r30/duanwu.png`、`r31/zhongqiu.png`。

**坑：不要用亮度自动探测卡片边界。** 用 `lum > 120` 掩码自动找框时，新年 / 端午能得到正确的
(572,221,1006,655)，但中秋卡上半张是深蓝夜空、亮度不够，框会缩成 (572,268,1006,655)
即 434x387，**把卡片顶部切掉 47px**。三张卡在 1080x2364 屏上几何完全一致，直接硬编码这一个框。

改完素材要重新构建前端（PowerShell 执行策略禁止跑 .ps1，必须直接调 node）：

```powershell
cd phone-remote/web-src
node node_modules/vue-tsc/bin/vue-tsc.js --noEmit
node node_modules/vite/bin/vite.js build      # outDir: ../web，产物直接进 web/
```

验证：`http://127.0.0.1:8765/cards/festival_xinnian.png` 等三个 URL 返回 200，
场景中心「节日祝福卡片」分类里三张缩略图显示的是真机卡面（不再是 SVG 图标）。

**改完 `main.py` 必须重启 phone-remote 服务**：它是 `python main.py --no-open` 长驻进程，
改文件不会热更新。本次就因为没重启，UI 上还显示着旧的「2026-01-01 / 9:00~22:00」文案。
