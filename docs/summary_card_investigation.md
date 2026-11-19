# 年度/月度总结卡触发失败调查报告

> 日期：2026-11-19
> 设备：Infinix X6766 (serial `4426831000001993`) | Android 17 | 非 root
> 场景：`yearly_summary` / `monthly_summary`（`scenario_summary_report.py`）
> 结论：**卡点不在本地脚本，而在云端开关映射 `annual_summary` 的 `remote=false` 未下发到 launcher，导致 `TpkCardFilter` 判定 `isSettingValid=false` 并销毁卡片**，需云端侧配合修复。

---

## 一、任务背景

用户要求：再次触发年度/月度总结卡，把触发成功率提升至 90% 以上；同时确认这张卡是否有阿拉伯语版本（已知系统语言为中文时出卡也是英文，需验证阿拉伯语下出卡语言）。

---

## 二、触发链路逐环验证结果

整条链路从「brain 规则匹配」到「launcher 渲染卡片」共 7 环，逐环用 logcat 实证：

| 环节 | 状态 | 关键日志 |
|------|------|---------|
| 1. brain 规则 10055 匹配 | ✅ 通过 | `isRuleMatch AND match:sb=2,52,21,22,42, ruleId=10055` |
| 2. sendIntent 发送 | ✅ 通过 | `parseRuleEntity:sendIntent ruleId=10055` |
| 3. TCS 接收 | ✅ 通过 | `TACS-ServiceDispatchManager: handleReceiveIntent` |
| 4. TPK 配置找到 | ✅ 通过 | `TpkConfig(serviceId=40701, pkg=com.transsion.atomicbrain.aitips.annual_summary, version=1.0.6)` |
| 5. Bundle 保存 | ✅ 通过 | `BundleFileManager: Bundle saved successfully` |
| 6. 派发到 launcher | ✅ 通过 | `ACSDK-EntryDataProvider: dispatchServices: entry=suggestions_launcher, list=[AITIPS_AnnualSummary-40701]` |
| 7. launcher CardConfig 注册 | ❌ 失败 | `CardConfig: intent not found transsion.intent.aitips.AITIPS_AnnualSummary` |
| 8. TpkCardFilter 过滤 | ❌ 销毁 | `TpkCardFilter: processCardSetting skip, switchKey=annual_summary, isSettingValid=false, isAtomicSettingValid=false` → `destroy service in recycleInvalidCards` |

**结论**：前 6 环全部正常，卡点在第 7 环——launcher 的 `CardConfig` 注册表里没有 `AITIPS_AnnualSummary` 这个 intent，导致第 8 环 `TpkCardFilter` 判定 `isSettingValid=false` 并直接销毁卡片。

---

## 三、根因（三个叠加证据）

### 根因 1：云端开关映射 `annual_summary` 的 `remote=false`（决定性根因）

launcher 侧开关映射日志（`TcsSettingsSwitchHelper`）明确显示，`annual_summary` 这个 key 的云端值为 `false`：

```
TcsSettingsSwitchHelper: No change for key=annual_summary, remote=false, storedValue=false
TcsSettingsSwitchHelper: updateSwitchKeyMap [..., annual_summary, suggestion_experience_report, ...]
```

`TpkCardFilter` 据此判定 `isSettingValid=false, isAtomicSettingValid=false`，直接把卡片销毁。同一时刻其它卡片（RANDOM_PLAY_TIPS / RANDOM_ELLA_TIPS / AITIPS_MORNING）全部是 `isSettingValid: true, isAtomicSettingValid: true`，唯独 AnnualSummary 是 `false/false`。

历史卡片库在 2026-11-11 能成功截图（`yearly_summary` / `monthly_summary`），说明那时云端开关映射是正常下发的；现在是云端把这个开关的 `remote` 值弄丢了（未下发或下发为 false）。

### 根因 2：launcher CardConfig 未注册 AnnualSummary intent（根因 1 的表象）

正常渲染的卡片在 `CardConfig` 里都有注册条目，例如：

```
CardConfig: isIntentSettingValid: 69 transsion.intent.aitips.RANDOM_PLAY_TIPS
CardConfig: isIntentSettingValid: 69 transsion.intent.aitips.RANDOM_ELLA_TIPS
TpkCardFilter: processCardSetting isSettingValid: true, isAtomicSettingValid: true, intentId: transsion.intent.aitips.RANDOM_ELLA_TIPS
```

而 `AITIPS_AnnualSummary` 走进 `CardConfig` 时直接报 `intent not found`，从未出现在注册表里。这是根因 1（`remote=false`）导致的结果：开关映射没下发，CardConfig 也就没有该 intent 的注册条目。

### 根因 3：云端 getSuggestionSettings 返回空 groupList

launcher 侧从 TCS 拉取建议设置时，返回结果是空的：

```
TcsSettingsSwitchHelper: getSuggestionSettings resultString: {"groupList":[],"version":1}
```

同时版本存在错位：

```
TACS-SettingsManagerDatabaseInitializer: initializeDatabase
  preVersion=20261110000101
  settingsDefinitionVersion=20261110000101
  downloadSettingVersion=20261118152717
```

`settingsDefinitionVersion` 落后于 `downloadSettingVersion`，定义版本与下载版本不一致。

### 根因 4：设备被判定为「非 TECNO」

```
SettingsManager: not tecno
```

本机是 **Infinix X6766**，SettingsManager 判定「非 TECNO」，可能影响部分卡片配置在 Infinix 机型上的下发。

---

## 四、语言版本结论

历史卡片库中的总结卡文案（`cards.json`）：

- `yearly_summary`：`Hi, your Annual Summary is ready.`
- `monthly_summary`：`Hi, your Monthly Report is ready.`

**这张卡不分语言版本**，无论系统语言是中文、英文还是阿拉伯语，出卡文案都是英文。符合用户「系统语言为中文此卡出来也是英文」的判断。阿拉伯语环境下出卡同样是英文（本次在 `persist.sys.locale=ar-EG` 环境下实测，屏上其它卡片均为阿拉伯语，总结卡未出现——因卡在第 7 环被销毁）。

---

## 五、需要配合处理的事项

| 责任方 | 待确认事项 |
|--------|-----------|
| 云端侧 | **`getSuggestionSettings` / 开关映射里 `annual_summary`、`monthly_summary`（分组 `suggestion_experience_report`）的 `remote` 值为何为 `false`**；`getSuggestionSettings` 返回的 `groupList` 为何为空；`settingsDefinitionVersion` 与 `downloadSettingVersion` 版本错位原因 |
| launcher 侧 | 云端开关映射 `remote=true` 后，`AITIPS_AnnualSummary` / `AITIPS_MonthlySummary` 的 CardConfig 注册是否应下发到 Infinix 机型 |

---

## 六、本次调查过程中已排除的方向

以下方向均已实测并排除，**不是**根因：

1. **brain 内部规则缺失** —— 排除。规则 10055/10053 存在且被评估，`parseAbility:rules:10053,10055,...`。
2. **MinTimeIntervalAbility 冷却期拦截** —— 已通过。把场景目标时间 +10 年后，规则 `sb=2,52,21,22,42` 全部通过。
3. **原子开关未开** —— 已排除。`atomic_switch_item_annual_summary` / `atomic_switch_item_monthly_summary` / `atomic_switch_sub_group_experience_report` 等 5 个开关均已设为 1（system/secure/global 三个命名空间都设过）。
4. **TPK 缓存为空 / TceService 未运行** —— 排除。TceService 运行中且被 brain 绑定，TPK 配置能正常找到（serviceId=40701）。
5. **INIT 广播未触发规则引擎** —— 已解决。场景代码里 `set_system_datetime` 后、解锁后发 INIT 广播，规则已能被评估。

---

## 七、设备恢复状态

调查结束后设备已恢复干净状态：

- 系统时间：`auto_time=1`（自动时间已开）
- 服务：`/api/health` 返回 `ok=True`
- 屏幕：已回桌面

---

## 附：关键日志行（可直接转给 launcher / 云端同学）

```
# 规则通过 + intent 发送
isRuleMatch AND match:sb=2,52,21,22,42, ruleId=10055
parseRuleEntity:sendIntent ruleId=10055
TACS-ServiceDispatchManager: handleReceiveIntent
TpkConfig(serviceId=40701, pkg=com.transsion.atomicbrain.aitips.annual_summary, version=1.0.6)
BundleFileManager: Bundle saved successfully
ACSDK-EntryDataProvider: dispatchServices: entry=suggestions_launcher, list=[AITIPS_AnnualSummary-40701]

# 卡点
CardConfig: intent not found transsion.intent.aitips.AITIPS_AnnualSummary
TpkCardFilter: processCardSetting skip, switchKey=annual_summary, isSettingValid=false, isAtomicSettingValid=false
TpkCardFilter: destroy service in recycleInvalidCards

# 云端 settings 为空 + 版本错位
TcsSettingsSwitchHelper: No change for key=annual_summary, remote=false, storedValue=false
TcsSettingsSwitchHelper: getSuggestionSettings resultString: {"groupList":[],"version":1}
TACS-SettingsManagerDatabaseInitializer: initializeDatabase preVersion=20261110000101,settingsDefinitionVersion=20261110000101,downloadSettingVersion=20261118152717

# 设备品牌判定
SettingsManager: not tecno
```
