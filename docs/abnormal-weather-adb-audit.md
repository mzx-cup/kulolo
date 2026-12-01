# 异常天气 ADB 采集记录（2026-11-27）

设备：Infinix X6766，串号 `7b34f7b8`。天气应用：`com.rlk.weathers` —— 预装版 `17.0.0.066`（前两节用它做 Dev Tools 尝试），
最终方案换成共享盘测试版 `17.0.0.035` 并打了 dex 补丁；atomicbrain：`17.00.00.124`。

> **最终结果：18 种异常天气 × 白天/夜空两套皮肤 = 36 张真机卡片，已全部出卡并接入前端图库。**
> 关键突破是用 2026-11-27 晚的 dex 补丁把测试包 `.035` 的 Retrofit Base URL 指向本机 HTTPS 反代，
> 由反代改写 `/weather/hours` 与 `/v2/realtime` 的报文来驱动卡片；再用**设备时钟**控制天气 App 的日夜皮肤，
> 同一链路跑两遍得到两套配色。见文末「最终方案」。
> 下方「Dev Tools 路线」是当晚早些时候的失败记录，保留作为审计证据。

## 结果

图片共 18 个代码，全部通过天气应用自带 Dev Tools 实际选中，并在 `DevTestSupport` 日志中确认写入；18 项均随后被小部件刷新覆盖。通过异常文案画面校验的卡片为 **0 张**，因此没有把普通多云卡片放进前端异常天气素材位置，也没有改动既有 `smart_traffic` 图片。
（此段为当晚早先 Dev Tools 路线的阶段性结论，最终 18 张已由文末方案采齐。）

## 证据和复现

逐项 JSON：`screenshots/abnormal_weather_20261127/results.json`。
每项两张截图：`<code>_dev.png` 为实际选中状态，`<code>_home.png` 为随后桌面画面。共 36 张，仅为排查证据。

运行脚本：

```powershell
python tools/collect_abnormal_weather.py --serial 7b34f7b8 --output screenshots/abnormal_weather_20261127
```

脚本针对当前 1208×2644 原生界面；逐项核对选项名称，遇到界面不匹配直接停止。默认出卡等待为 60 秒；若已从日志确定输入被覆盖，则以输入失效收口，不把普通天气图当成功卡图。

## 已确认的限制

- 两个生产包均拒绝 `run-as`，无法复用旧版 debug 包的 MMKV 写入方案；设备未发现 `su`。
- 天气数据和规则 provider 均拒绝 ADB shell UID 的直接访问。
- Dev Tools 入口在天气设置标题处连续点击进入。选择天气时只改下一小时 `wcode`，不改原有 `wdesc`。例如大雨 19 的日志仍显示 `wdesc=晴`、提示为“未来 1 小时内预计有 晴。”。
- 接着日志显示相同下一小时又恢复成真实天气代码，异常提示失效，桌面显示普通多云卡片。
- 安装了项目已有流程使用的 DemoHost 16.02 测试辅助包，并发送一次 `WeatherTipsEvent`。日志确认规则 10008 实际下发 `AITIPS_UNUSUAL_WEATHER`，但渲染仍取天气应用的真实数据。这与旧 `smart_traffic`（10058）不是同一场景，也不是同一套天气编码。
- 采集结束已停止天气进程以撤销内存测试值，退出常亮；没有修改系统日期、网络设置或清空应用数据。

## 后续条件

Apifox 已登录。按用户补充的操作步骤，测试包应从共享盘 `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\WeatherPro.apk` 安装，配置模拟接口中的定位城市期望，而不是根目录同名的“异常天气”接口。

已确认真正的 72 小时模拟接口为 `/weather/hours`（接口 ID `40442835`），其定位城市期望使用经度、纬度条件。当前返回内容已备份到 `screenshots/abnormal_weather_apifox_20261127/original_hours_mock.json`。先前查看根目录接口时启用的空脚本开关已恢复关闭；本轮没有保存新的天气期望正文。

### 安装测试版阻塞（补充步骤后的实测）

共享盘仅有一个天气 APK（58,036,237 字节），包名 `com.rlk.weathers`，版本 `17.0.0.035`，versionCode `170000035`，非 debuggable。手机生产固件预装版为 `17.0.0.066` / `170000066`。

三项设备返回：

```text
adb install -r -d ...WeatherPro.apk
INSTALL_FAILED_VERSION_DOWNGRADE: Update version code 170000035 is older than current 170000066

adb shell pm uninstall --user 0 com.rlk.weathers
Failure [only root can delete system app for a particular user]

adb root
adbd cannot run as root in production builds
```

卸载和安装均被系统拒绝；原天气应用仍位于 `/tr_region/app/WeatherPro/WeatherPro.apk`。不能把“已登录 Apifox”视为“手机已接入 Mock”。后续需要与当前固件兼容、签名兼容且 versionCode 不低于 `170000066` 的天气测试版，或可安装指定旧测试版的测试设备，才能继续验证 18 项实际出卡。前端未替换任何失败截图。

### 按用户要求继续沿用预装版验证

用户明确要求不再替换安装。已保留预装 `.066`，实际启动主页并下拉刷新，截图为 `screenshots/abnormal_weather_apifox_20261127/stock_refresh.png`。本次没有卸载、安装或修改网络配置。

对比两份 APK 的实际网络客户端构造代码，发现：

| 安装包 | 客户端实现 | 固定 Base URL | Retrofit 接口 |
|---|---|---|---|
| 预装 `.066` | `Lwo2;.<init>(Lma2;Lg20;)V` | `https://weather.transsion-os.com/` | `WeatherServiceApi` |
| 共享盘测试 `.035` | `Lbk2;.<init>(Lmu2;Lwb0;)V` | `https://m1.apifoxmock.com/` | `MockServiceApi` |

比较反汇编保存在 `tools/_tmp_weather_host_selection.txt`。当前包的域名是客户端构造时的常量；未找到可操作的服务器切换入口。当前刷新没有捕获到包含请求 URL 的 HTTP 日志，因此域名结论依据安装包代码对比，而非声称抓到了本次网络请求。

在“不更换安装包、当前非 root 固件、保持现有网络配置”的约束下，尚未找到将 Apifox 响应接入预装版的方法。此前原生 Dev Tools 的 18 项覆盖结果仍为 18 项回刷、0 项合格出卡，不能据此生成前端的 18 张异常天气素材。


---

## 最终方案：dex 补丁 + 本机 HTTPS 反代（18/18 通过）

上面三节记录的是当晚早先的两条失败路线（Dev Tools 改本地值、预装版无法接 Mock）。
最终把共享盘测试包 `.035` 的 Retrofit Base URL 改到本机反代，18 个代码全部出卡成功。

### 1. 为什么必须等一下再加一步「换包」

- 预装 `.066` 的域名 `https://weather.transsion-os.com/` 是**编译期常量**，无运行时切换入口。
- 共享盘测试包 `.035` 的域名 `https://m1.apifoxmock.com/` 同样是常量，但它在 `Lbk2;-><init>` 里以 `const-string` 引用，可原地改。
- `.035` 版本低于预装版，系统拒绝降级；改为**手动长按卸载预装天气 App**（用户操作）后即可安装。
  过程中 `pm uninstall --user 0` 与 `adb root` 均失败，只有用户在桌面上长按拖到卸载才行。

### 2. dex 原地补丁（工具 `tools/patch_weather_apk.py`）

复现：`python tools/patch_weather_apk.py`（源包 `tools/_tmp_weather_base.apk`，产物 `tools/_tmp_weather_patched7.apk`），
再用 uber-apk-signer 签名。ART 对 `classes2.dex` 的校验极严，必须**等长改写**：

- 目标字符串是 `string@18949`：`https://api.twibida.com/tcm/v1/instance/`（40 字节）。
- 替换成同样 40 字节、且以 `/` 结尾的 `https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/`
  （23 + 16 个 `a` + `/`）。首字符 `1` 小于原来的 `a`，string 表排序仍然成立。
- 在 dex 偏移 **1133950**（全文件唯一）把 `1a 01 0f 4a`（`const-string v1, string@18959`）的索引改成 18949。
- 重算 `dex[12:32] = sha1(dex[32:])`、`dex[8:12] = adler32(dex[12:])`，同步更新 zip local header(off 14) 与中央目录(off 16) 的 CRC。
- 用 uber-apk-signer 重新签名后 `adb install -r` 成功。

**教训（都真实踩过）**

- 缩短 `string_data`（v5 方案）会让 ART 报
  `Failure to verify dex file '...classes2.dex': String data shorter than indicated utf16_size 74`，
  随后 `NoClassDefFoundError: Lzq3` 崩溃。**长度必须完全一致。**
- 只补 `z` 到 40 字节（v6）能启动，但 Retrofit 抛
  `IllegalArgumentException: baseUrl must end in /: https://127.0.0.1:8899/zzzz...`。**必须保持尾斜杠。**
- 签名产物目录里的旧文件极易误判，**每次改完 dex 都要重新签名到新目录再做哈希比对**。

### 3. 本机 HTTPS 反代（`tools/local_weather_mock.py`）

- `adb reverse tcp:8899 tcp:8899`，App 通过 `https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/` 访问。
- 自签证书 `tools/_mock_tls_cert.pem` / `_mock_tls_key.pem`（`python tools/make_mock_cert.py` 生成，SAN 含 `127.0.0.1`）。
- 其余路径原样转发到 `https://m1.apifoxmock.com`；只改写两个报文：
  - `/weather/hours`：前两条 `wcode`/`wdesc` 取自 `tools/_mock_state.json`；**所有小时的 `time`/`timeZ` 重写成 `now + 600 + i*1800`**。
  - `/v2/realtime`：**只把 `data.realtime.timeZ` 改成当前时间**，保留原 `wcode=1`（晴）。
- **为什么 realtime 必须保留「晴」**：App 的 `nextHourAbnormal` 用 realtime 的 timeZ 当「当前小时」、`hours[0]` 当「下一小时」，两者都比对 `currentWcode`；若把 realtime 也改成目标天气，会得到
  `nextHourAbnormal skip reason=same_as_current`，卡片永不出。
- **为什么 realtime 的 timeZ 也必须刷新**：mock 的 `serverTime` 冻结在 `2026-11-27 18:18`，不刷新时 App 认为观测时间已过期，同样 `skip same_as_current`。
  正确状态下的日志是
  `addCurrentInfoToHours: 0.16666667, <now+1h>, <now+1h+10m>` 与
  `nextHourAbnormal hit ... tips=未来 1 小时内预计有 暴雪。`

### 3.5 日夜皮肤由「设备时钟」决定（不是系统深色模式）

卡面底色 / 图标（太阳 vs 月亮）/ 天空渐变都跟天气 App 自己的日夜判定走，而这个判定只读**手机本地时间**：

- 系统深色模式无效：`adb shell cmd uimode night no` + `settings put secure ui_night_mode 2` 后天气主页仍是夜空。
- 唯一可用改时钟方式：`adb shell cmd alarm set-time <epoch_ms>`（`adb shell date @x` 报 `Operation not permitted`，`adb root` 在 production build 上失败）。
  设到 `1795744800000`（2026-11-27 10:00 CST）即可得到蓝天白云白天皮肤。
- 改时钟后**必须** `adb shell pm clear com.rlk.weathers` 再重走隐私「同意」→ 定位权限「使用应用时」；
  只 `force-stop` 不够，App 会沿用本地缓存的小时表与旧皮肤。
- 反代侧要跟着设备时钟走：`tools/_mock_state.json` 的 `offset` 字段（秒）= `device_epoch - host_epoch`，
  `local_weather_mock.py` 用它把 `hours` 与 `realtime.timeZ` 平移到设备时间轴。
  `scenario_abnormal_weather.py` 每次运行前会调 `sync_clock_offset()` 重测并写回，所以一键运行可复现。
- 采完记得把自动时间打开：`settings put global auto_time 1` + `auto_time_zone 1`。

### 4. 采集与产物

- 启动反代：`python tools/local_weather_mock.py --port 8899 --tls`（需常驻，App 每次刷新都会请求）。
- 单个采集：`python tools/collect_apifox_weather.py --code 36 --serial 7b34f7b8 --variant day`（`--variant` 取 `day`/`night`，默认 `night`）。
  该脚本先校验 mock 的前两条小时预报确实是目标天气且时间在未来 1 小时内，再刷新天气、投递 `WeatherTipsEvent`、等待桌面卡片，命中后截图并裁切。
  `scenario_abnormal_weather.py` 检测到走本地反代时会自动把所选代码写入 `tools/_mock_state.json`，因此前端「异常天气卡片」场景选任意代码即可直接跑。
- 36 张产物（两套变体）：

  | 变体 | 证据（`screenshots/` 下） | 前端素材（`web-src/public/cards/` 下） |
  |---|---|---|
  | 夜空 | `abnormal_weather_apifox_20261127/<code>_verified.{png,json}` | `abnormal_weather_<code>_night_zh.png` |
  | 白天 | `abnormal_weather_day_20261128/<code>_verified.{png,json}` | `abnormal_weather_<code>_day_zh.png` |

  - 为兼容旧入口，白天采集会**额外**写一份 `abnormal_weather_<code>_zh.png`（当前等于白天版）。
  - 卡片框统一为 `[639, 542, 1125, 1028]`（智慧建议小部件区域），两套变体一致。
  - 拼版预览：`docs/abnormal-weather-contact-sheet-day.png` 与 `docs/abnormal-weather-contact-sheet-night.png`（各 6×3，带「天气 · 代码」标注）。
  - **底色校验**：取卡片上部区域平均亮度，白天 18 张全部 151.0–151.3，夜空 18 张全部 57.7–58.4，无一张串色。
- 前端：`web-src/src/lib/cardArt.ts` 的 `ABNORMAL_WEATHER` 18 项 + `immersiveGallery("abnormal_weather")`；
  构建命令（PowerShell，注意两点）：
  ```powershell
  cd web-src
  $env:TEMP='D:\代码\phone-remote\tools\_tmp_esb'; $env:TMP=$env:TEMP   # 否则 esbuild 清理临时目录报 Access is denied
  & 'D:\APPS\nodejs-v24.22.2\npm.cmd' run build                           # 直接写 npm 会被 ExecutionPolicy 拒绝
  ```

### 5. 18 个代码与文案（两套变体文案相同）

| 代码 | 天气 | 卡片文案 |
|---|---|---|
| 17 | 小雨 | 未来 1 小时内预计有 小雨。 |
| 18 | 中雨 | 未来 1 小时内预计有 中雨。 |
| 19 | 大雨 | 未来 1 小时内预计有 大雨。 |
| 21 | 雷阵雨 | 未来 1 小时内预计有 雷阵雨。 |
| 22 | 暴雨 | 未来 1 小时内预计有 暴雨。 |
| 23 | 大暴雨 | 未来 1 小时内预计有 大暴雨。 |
| 24 | 特大暴雨 | 未来 1 小时内预计有 特大暴雨。 |
| 25 | 暴风雨 | 未来 1 小时内预计有 暴风雨。 |
| 30 | 冻雨 | 未来 1 小时内预计有 冻雨。 |
| 41 | 雨夹雪 | 未来 1 小时内预计有 雨夹雪。 |
| 33 | 小雪 | 未来 1 小时内预计有 小雪。 |
| 34 | 中雪 | 未来 1 小时内预计有 中雪。 |
| 35 | 大雪 | 未来 1 小时内预计有 大雪。 |
| 36 | 暴雪 | 未来 1 小时内预计有 暴雪。 |
| 40 | 暴风雪 | 未来 1 小时内预计有 暴风雪。 |
| 31 | 冰雹 | 未来 1 小时内预计有 冰雹。 |
| 43 | 沙尘 | 未来 1 小时内预计有 沙尘。 |
| 126 | 龙卷风 | 未来 1 小时内预计有 龙卷风。 |

### 6. 复现注意事项

- 改 mock 的**时间**后必须 `adb shell pm clear com.rlk.weathers` 并重走隐私提示与定位授权，否则 App 会沿用本地缓存的小时表。
- 采白天版时手机时钟要拨到白天（见 3.5），采夜空版拨回夜间；两套素材不要在同一次采集里混采，统一按亮度复核。
- `collect_apifox_weather.py --variant day` 现在会顺带写 `abnormal_weather_<code>_zh.png`（白天缩略图），前端 `cardArt.ts` 的 `ABNORMAL_WEATHER` 缩略图用它。
- 截图务必 `adb shell screencap -p /sdcard/x.png` + `adb pull`；`adb exec-out screencap -p > file` 在 PowerShell 下会把 PNG 写坏。
- `adb install` 输出里的 `All files should be loaded. Notifying the device.` 是 stderr 噪音，成功与否看 `Success` 行。
- 反代必须保持运行；App 每次前台刷新都会重新请求 `/weather/hours` 与 `/v2/realtime`。
