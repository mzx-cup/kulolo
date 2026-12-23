# 智能路况与异常天气卡片

## 智能路况卡片（只走真实链路）

`smart_traffic`，分组 `路况天气`。触发方式**只有真实链路一种**（天气记忆 + 闹钟）。
直投卡片（`direct`）与调试页 MOCK（`mock`）两种触发方式已删除（用户要求只保留真实链路；
老安装包触发的卡片没有动效），前端也没有「触发方式」下拉了。

出卡规则 **`rule_id=10058`**（`assets/rule/SMART_TRAFFIC.json`，
`intent_id=transsion.intent.aitips.AITIPS_Road_conditions`）：

| ability | 类型 | 条件 |
|---|---|---|
| 2 | 时间窗 | `RANGE 00_00_00 ~ 11_59_59`，`extra={"time_type":"DAY","time_source":"dismiss_latch"}` —— **看末次闹钟 dismiss 的时刻，不看当前时间** |
| 22 | 日频控 | `EQUAL Int "1"`，key = `YYYY-MM-DD-10058`，每天 1 次 |
| 44 | 路况 latch | `EQUAL Boolean "true"`（active ability，智能路况触发闩） |
| 45 | 异常天气记忆 | `EQUAL Boolean "true"`（记忆里的今天要有白名单内的异常天气） |

异常天气白名单是 **`[7, 10, 12, 15]`**，用户给的中文名是
**7 = 暴雨 / 10 = 大雨 / 12 = 中雨 / 15 = 雷雨**，`abnormal_type` 下拉就用这套名字。
这个白名单**硬编码在 App 里，改不了**，所以只能往里挑值，不能让 App 接受别的值。

### real 路径（唯一触发方式，不碰 test brain）

按需求给的步骤走，**正常链路全程不打开调试页**：

1. 先检查已装包的 SMART_TRAFFIC 规则和天气输入能力。服务或可写天气记忆任一可用就复用，否则再去共享目录找兼容包。
2. 打开天气 App 并下拉刷新一次（首次会依次弹 GDPR「同意」页和系统定位授权页，自动点掉）
3. 系统时间调到当天 12 点前（默认 11:28）
4. `logcat` 查 `WeatherMemorySimulator|isAbnormalFromMemory|ingest normalized.*weather|SmartTrafficWeatherJudge`
5. 按所选通道构造目标日天气并核对写入结果。
6. 设「当前时间 + 1 分钟」闹钟 → 息屏等响 → 关闹钟 → 解锁回桌面

> 闹钟时间必须**现读设备时钟**再 +1 分钟。用流程开始时算好的时刻会落在过去
> （开天气 App + 刷新的耗时会让它过期），时钟会把它排到第二天。

X6765 实测 17.10.00.009 虽然有 DebugService，但返回 unknown action_type。
遇到这个明确回执时排除该文件并重选。18.00.00.000 支持该命令。
若提示 empty weather json，应先刷新天气 App，不应换包。

#### 天气名称和异常类型

支持天气模拟的包（如 18.00.00.000）优先走服务，改变异常类型，卡面名称和温度可能沿用预报。
仅支持天气记忆的包（如 17.10.00.009）检查对应字段和实际读写权限，追加目标日天气记录，
同时设置 weatherName 和 currentAbnormalWeather.abnormalWeatherType，优先保留当天预报气温。
写入前校验数据，写入后读回核对。不清空日计数、闹钟或天气缓存数据库。

#### 闹钟这一环：必须「上滑关闭」+ 必须重复闹钟

响铃页 `com.transsion.deskclock/...AlarmActivity` **没有任何停止按钮**：
整屏只有时间、日期、robot 图标、橙色「10 分钟后提醒」（snooze）和底部「**上滑关闭**」。
`uiautomator dump` 在这个页面永远拿不到控件树（持续刷新）。

- **只有上滑关闭才算 dismiss**：`swipe(w/2, 0.93h → w/2, 0.35h, 300)`。
  按返回键只会得到 `onAlarmListData: dismissed alarm not in list`，
  **`MorningDismissLatch` 永远不 arm**，ability 44 恒不满足。
- **必须是重复闹钟**（`--eia ...DAYS 1,2,3,4,5,6,7`）。一次性闹钟响过就从列表消失，
  dismiss 时同样打 `dismissed alarm not in list`；重复闹钟响完顺延到明天、仍在列表里，
  才能得到 `isLastMorningAlarmDismissed=true` → `MorningDismissLatch: arm`。
- 保留已有闹钟。若另有更晚的上午闹钟，测试闹钟可能不符合末闹条件。

`MorningDismissLatch` 是**进程内**的闩，不落任何文件（全盘搜 `last_morning_alarm_dismiss`
只在 dex 里作为常量存在），所以 dismiss 之后必须立刻让规则评一次 —— 这也意味着
**`am force-stop com.transsion.atomicbrain` 就够了**：系统 1 秒内自动拉起，
`SmartTrafficDismissCoordinator` 重新订阅 `alarm_list`，完全不需要打开调试页界面。

#### 智能路况的真实日限额

规则 10058 每天 1 次。默认从设备当天开始，只读核对当日计数。
若无法读取，以本轮闹钟后的规则拒绝日志为准。确认满额后逐日检查，直到找到可用日期或手动停止。
不会清空频控，普通未出卡不会改日重试。
旧收藏中的 trigger_no、auto_retry、retry_on_miss、quota_policy 参数会被忽略。

#### 实测结果：三语言全部通过（历史；mock/direct 两条路径已删除）

| 语言 | real |
|---|---|
| 中文 `zh-Hans-CN` | 17 步，第 5 秒已触发 |
| 英语 `en-US` | 17 步，**第 0 秒桌面直接命中「Smart Traffic」** |
| 阿拉伯语 `ar-EG` | 17 步，第 12 秒已触发 |

`abnormal_type` 也逐值验过：7 暴雨、10 大雨、12 中雨都真机出过卡，
写进记忆的值与前端选的一致（`"abnormalWeatherType":10` / `weatherName":"大雨"`）。

卡片经常**不在第一屏**（被优先级更高的早安卡挤到轮播索引 3），
所以判定方式是「先看桌面控件树，5 秒后不行就查 logcat」——
命中 `TpkServiceCard onCardTrigger ... AITIPS_Road_conditions` /
`onCardExposed` / `LauncherPreAnalytics ... Aitips_AITIPS_Road_conditions` 任一即算已触发。

### 调试页的坑

- **`uiautomator dump /dev/tty` 在这台 X6766 / Android 17 上写出 XML 但不退出**，
  `adb shell` 会永久挂住。`Device.dump()` 现在首次探测 4 秒，超时就自动切「落盘式
  dump」（写到 `/data/local/tmp/_dsh_dump.xml` 再 `cat` 回来），之后整轮都走落盘。
- **调试页输入框一碰键盘就糟**：键盘弹起会让整块区域滚出屏幕（`mServedView=null`），
  之后按记的坐标点第二个框必定点错。改输入框后必须 `input keyevent 111` 收键盘再重新 dump。
- **设备的灭屏超时很短**：滚十几轮 swipe 走完可能自己黑屏，黑屏后 dump 直接报
  「控件树为空」。所以每轮滚屏、每次点按钮前都会先 `_ensure_awake()`（唤醒 + 解锁）。
- **装包会弹 Google Play 保护机制**（`PlayProtectDialogsActivity`），三个按钮是
  「发现未知应用时一律发送 / 本次发送 / **不发送**」，要点「不发送」，否则焦点被抢走。

## 异常天气卡片（18 种 × 白天/夜空两套 UI，走本机反代）

`abnormal_weather`，分组 `路况天气`，规则 **`rule_id=10008`**。App 的 `nextHourAbnormal`
拿 `/v2/realtime` 的 `timeZ` 当「当前小时」、`hours[0]` 当「下一小时」，两者都跟 `currentWcode` 比，
不同就出「未来 1 小时内预计有 X。」。所以只要能改接口报文，18 种天气都能稳定出卡。

预装包的 host 是编译期常量（`https://weather.transsion-os.com/`），没有运行时开关；
测试包 `.035` 的 `Lbk2;-><init>` 里 `const-string "https://m1.apifoxmock.com/"` 可以原地改成
`https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/`——**长度必须等长（40 字节）、URL 必须以 `/` 结尾**
（Retrofit 的 `baseUrl must end in /`；dex 里缩短 string_data 会让 ART 校验整个 dex 失败）。

```powershell
python tools/make_mock_cert.py                 # 自签 127.0.0.1 证书（10 年）
python tools/patch_weather_apk.py              # 改 dex + 重算 sha1/adler32 → tools/_tmp_weather_patched7.apk
# 再用 uber-apk-signer 重签并 adb install -r
adb reverse tcp:8899 tcp:8899
python tools/local_weather_mock.py --port 8899 --tls    # 常驻：App 每次刷新都会请求
python tools/collect_apifox_weather.py --code 36 --serial 7b34f7b8 --variant night
python tools/collect_apifox_weather.py --code 36 --serial 7b34f7b8 --variant day
```

反代的改写规则：`/weather/hours` 前两条 `wcode/wdesc` 换成 `tools/_mock_state.json` 里的代码、
时间从 `now+600` 起每 30 分钟排一条；`/v2/realtime` **只刷 `timeZ`、不改天气**（改成目标天气就会
`skip reason=same_as_current`，卡片永不出）。前端「异常天气卡片」场景会自动写这个 state 文件，
选任意代码即可直接跑。

**两套卡片 UI 靠「设备时钟」切换**（不是系统深色模式，也不是主题）：天气 App 的日夜皮肤只读手机本地时间，
`adb shell cmd alarm set-time <epoch_ms>` 是唯一可用的改时钟方式；拨到白天再 `pm clear com.rlk.weathers`
重走隐私同意 + 定位授权，就能采到蓝天底 / 太阳图标的白天版；拨回夜间同理得到深蓝星空底 / 月亮版。
改时钟后反代必须跟着平移，`tools/_mock_state.json` 的 `offset`（秒，= `device_epoch - host_epoch`）
由 `scenario_abnormal_weather.py` 每次运行前 `sync_clock_offset()` 自动重测写回。

36 张卡片（两套变体，各 18 个代码，512×512 裁切）：

| 变体 | 前端素材 | 证据帧 |
|---|---|---|
| 夜空（深蓝星空底 / 月亮） | `web-src/public/cards/abnormal_weather_<code>_night_zh.png` | `screenshots/abnormal_weather_apifox_20261127/<code>_verified.png` |
| 白天（蓝天渐变底 / 太阳） | `web-src/public/cards/abnormal_weather_<code>_day_zh.png` | `screenshots/abnormal_weather_day_20261128/<code>_verified.png` |

白天采集会额外写一份 `abnormal_weather_<code>_zh.png` 供旧缩略图入口使用。
拼版预览 `docs/abnormal-weather-contact-sheet-day.png` / `docs/abnormal-weather-contact-sheet-night.png`。
代码：17 小雨 / 18 中雨 / 19 大雨 / 21 雷阵雨 / 22 暴雨 / 23 大暴雨 / 24 特大暴雨 / 25 暴风雨 /
30 冻雨 / 41 雨夹雪 / 33 小雪 / 34 中雪 / 35 大雪 / 36 暴雪 / 40 暴风雪 / 31 冰雹 / 43 沙尘 / 126 龙卷风。

**一键运行成功率**（前端「异常天气卡片」直接点运行）：`scenario_abnormal_weather.py` 每次运行会自动
①`sync_clock_offset()` 同步反代时间轴、②`ensure_location_permission()` 兜底定位权限（`pm clear` 会清运行时权限，
权限丢了城市就空、永不出卡）、③最多 8 轮点掉协议页/权限弹窗直到天气主页就绪、④小部件连续 5 轮空则重启一次
launcher 并补投 `WeatherTipsEvent`。实测 5/5 连续成功，单张约 25 秒。

完整审计（含 Dev Tools 失败记录、dex 补丁细节、复现坑）见
`docs/abnormal-weather-adb-audit.md`。
