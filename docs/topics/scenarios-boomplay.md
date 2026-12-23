# BoomPlay 最近音乐卡片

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
# 通道 1：DemoHost 的 .RuleMockService（要装 com.example.tpk.client）
adb shell am start-service --user 0 \
  -n com.example.tpk.client/.RuleMockService \
  -a "core.intent.action.DISPATCH_EVENT" \
  --es "data_type" "AppSuggestEvent" --es "action_type" "listener" \
  --es "json_data" '{"app_list":["com.afmobi.boomplayer"]}'

# 通道 2：老固件的 TransAtomicBrain（.debug.DebugService 还在时才可用）
adb shell am start-service --user 0 \
  -n com.transsion.atomicbrain/.debug.DebugService \
  -a "brain.intent.action.DISPATCH_EVENT" \
  --es "data_type" "HEADSET_PLUG" --es "action_type" "listener" \
  --es "json_data" '{"state":1,"type":1}'
```

> **两条通道都统一用 `am start-service`，不要用 `am start-foreground-service`。**
> 后者对 atomicbrain 会在 5 秒后抛 `ForegroundServiceDidNotStartInTimeException:
> Context.startForegroundService() did not then call Service.startForeground()`，
> 然后弹「Application Error: com.transsion.atomicbrain」把桌面焦点抢走（X6765 实测已复现）；
> 对 RuleMockService 虽然能跑通，但没有必要冒前台服务超时的风险。
>
> **LK7k / X6765 上通道 2 不存在**：`cmd package query-services --brief -a
> brain.intent.action.DISPATCH_EVENT` 返回 `No services found`，所以事件类 mock
> （AppSuggestEvent / HEADSET_PLUG）在这些机器上只能走通道 1；而渲染数据类直投要走
> 下面「直投 render data」那条 `MOCK_INTENT` 通道。
>
> 代码里不用手写这套判断：`card_inject.resolve_channel()` 会按上表顺序探测，
> 挑到能用的那条返回 `(组件, action)`；DemoHost 缺失时先自动从共享盘装。

投递有没有送达，看 logcat 的 `TAB.DebugService: onAction:ACTION_DISPATCH_EVENT`
（通道 1 则是 `TAB.RuleMockProvider: call method=dispatchEvent`）。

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

### 真实规则链路出不了卡：卡在 BoomPlay 自己的播放记录

两台机器上 `logcat` 都显示规则走完了 ability，但 `RuleManager` 仍判
`isRuleMatch AND not match:sb=9,13,21,22,25, ruleId=10022`。
LK7k 上装好 BoomPlay 后更明确：`BOOMPLAY_RECENT`（rule 10015）的 13/18/19/21/22/25
全部 match，直到 `TAB.BoomPlayIntent: sendIntent:intentId=com.afmobi.boomplayer.recommend.Recent`
之后断在系统服务策略上：

```
tads.HostChannelProvider: call method=sendIntentData
tranpm/ServicePolicy: limitBindServiceInstance: com.afmobi.boomplayer/.service.PlayerService
    from com.transsion.atomicbrain to com.afmobi.boomplayer (SysCaller + Blocklist)
BoomPlayCommandCallback: onEvent ... code=514, desc=bind Boomplay service failed
W BoomPlayManager: getRecentPlaylist failed code:514
```

即 **原子大脑被系统 Blocklist 拦住，绑不上 BoomPlay 的 `PlayerService`，拿不到歌单**，
卡也就不会产生。已试过把 BoomPlay 加进 `deviceidle` 白名单、`set-standby-bucket active`、
把 BoomPlay 拉到前台，都不解除 Blocklist。

### 直投 render data 出卡（当前唯一可用路径）

绕开「规则引擎 → BoomPlayManager 取歌单」这一段，直接把渲染数据投给 atomicbrain 的
mock 入口，卡立刻就出来（serviceId 40690、priority 200000、`isIntentSettingValid: 78`）：

```bash
adb shell am start-foreground-service --user 0 \
  -n com.example.tpk.client/.RuleMockService \
  -a "core.intent.action.DISPATCH_EVENT" \
  --es data_type MOCK_INTENT --es action_type mock_json \
  --es request_id boomplay1 \
  --es json_data <base64(紧凑JSON)> --ez json_b64 true
```

`json_data` 解码后是 TCS 的 intent 结构，渲染字段放 `businessData.data`：

```json
{
  "intentId": "com.afmobi.boomplayer.recommend.Recent",
  "intentTimestamp": 1795332567572,
  "code": 0,
  "serviceInstanceId": "com.afmobi.boomplayer.recommend.Recent",
  "businessData": { "data": {
      "intentID": "com.afmobi.boomplayer.recommend.Recent",
      "suggestion_title": "最近播放",
      "suggestion_subTitle": "Lose Yourself - Eminem"
  }},
  "dataVersion": 1,
  "intentParams": {}
}
```

三语标题：zh「最近播放」/ en「Recently Played」/ ar「تم تشغيله مؤخرًا」。

> `am start-service` 和 `am start-foreground-service` **都能用**，代码里统一用
> `am start-service`（早先这里写过「必须 start-foreground-service、否则报
> `Error: Not found; no service started`」，实测在 X6765 / Android 17 上不成立：
> `RuleMockService` 用 start-service 同样能收到事件并打到 `TAB.RuleMockService:
> onStartCommand`）。真报 `Not found` 只有两种原因：组件写错，或那台机器上根本没装
> DemoHost。
>
> LK7k / X6765 出厂**没有** `com.transsion.atomicbrain/.debug.DebugService`
> （`query-services -a brain.intent.action.DISPATCH_EVENT` → `No services found`），
> 所以上面的通道 2 在多数机器上不可用；实际入口一律是 `com.example.tpk.client/.RuleMockService`
> （APK 从 X6766 pull 出来，38959021 B，`adb install -r -g` 即可）。
> `card_inject.resolve_channel()` 会在运行时探测两条通道并自动选，DemoHost 缺失时
> 自动从共享盘装，调用方不用关心本机是哪一种。

### 卡面

三语素材已入库：`boomplay_recent_zh.png` / `_en.png` / `_ar.png`（各 512×512 RGBA，
见 `web-src/public/cards`）。卡面是**墨绿磨砂渐变底 + 右上圆角 B logo + 左下两行文案**，
没有封面插图 —— 因为封面图由 brand 侧（BoomPlayManager 读歌单）传入，直投拿不到，
纯色底就是真机在本机环境下的真实形态。
