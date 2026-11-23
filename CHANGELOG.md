# 更新日志

## 2026-11-23

### 通用音乐卡：按包名选 App + 共享盘自动装包（修「选了网易云却跳 YouTube Music」）
- 新增 `apk_share.py`：在共享盘按**包名**（不是文件名）解析安装包——标准库解 AXML 读
  AndroidManifest 的 package，XAPK 读 manifest.json；带扫描缓存、ABI/分包排序、
  本地 `apks/` 手工包兜底。共享盘文件名与包名毫无关系（yango_full / Didi_8.0.20_arm64），
  写死路径必错，故按包名扫描。
- `scenario_life_card.py`：`_ensure_installed` 重写——选了 App 但没装时去共享盘找包装上
  （APK / XAPK 真装，XAPK 走 install-multiple）；自动模式改为「已装 prefer → 盘上有包的
  prefer 就装 → 已装 info[app] → alt_apps」，不再静默退回 YouTube Music。
  修的问题根因：卡片点击跳的是触发时 app_list 里的包名，旧顺序永远退回
  YouTube Music（国内机恰好装着）。
- `main.py`：音乐卡新增 pkg 参数（下拉五选一：自动（优先网易云）/ 网易云 / 酷狗 / 酷我 /
  YouTube Music；com.tencent.qqmusic 不在 10043 白名单，走 10044 故不列入）。
- `card_inject.py`：`build_payload` / `inject` 支持 actions（businessData.actions.cardClick），
  mock 直投也能保住「点卡片跳目标 App」（否则回落到 TPK 写死的 boomplayer）。
- `README.md`：补 apk_share 机制、AXML 解析的两个坑、「点开跳哪个 App 由触发时
  app_list 决定，不是 TPK 里写的」等结论。

### 火车出行卡：通用版六种 UI 形态 + has-cache 死局自愈
- 新增 `scenario_train_variant.py`：同一张通用火车卡（serviceId 36092）的六个 TPK page
  （index / 2info / 3word / depart_time / gate / seat），宿主按 cardData.pageId 取页。
- `scenario_train_card.py`：修「TRAIN_SET 残留同车次、旧行程发车时间还在未来」的
  has cache 死局（checkTrain 的过期清理永远不成立）——自动删短信 + 推 400 天清理 + 重发。
- 新增 `tools/check_train_deadlock.py`：上述死局的回归脚本（打桩制造死局后验证自愈）。
- 新增卡面 `train_ui_*.png` 六张（zh）。

### 接驳建议卡：按已装 App 选页（打车 / 公交地铁按钮）
- 新增 `transfer_apps.py`：按滴滴、支付宝安装状态决定走哪个 page（都装 → index、
  只装滴滴 → index_taxi_only、只装支付宝 → index_transit_only；都没装卡不出现），
  支持从共享盘装/卸。依据 TransferRideIntent.resolvePageId() 反编译结论。
- 新增 `scenario_transfer_variant.py`：40503 三套 page 的形态说明与校验。
- 新增卡面 `transfer_ride_taxi_only_zh` / `transfer_ride_transit_only_zh`。

### 其它场景与基建
- `scenario_power_outage.py`：时区/时间补救与 mock 流程增强；`scenario_battery.py`
  触发与找卡流程增强；`scenario_courier.py` 取件码卡注入与自愈流程调整；
  `scenario_airport_security.py` 补 ability 13（AppInstallCheck）不过时的提示。
- `phone_ctl.py`：adb 传输层掉线识别统一进 _TRANSPORT_DOWN_RE（WinError 1005x /
  中文报错），避免 USB 抖动被误判成缺包/无通道。
- `fast_clock.py` / `locale_switch.py` / `freq_control.py` / `card_probe.py`：
  时钟快拨、语言切换、频率控制与卡面识别小步增强。
- 新增 `AGENTS.md`：仓库协作约定（_*.py 是临时噪音、grep 限定路径等）。

### 前端（web-src / web）
- 参数类型新增 select（types/api.ts、actions/params.ts）：音乐卡出卡时可下拉选音乐 App。
- DevicePanel / ModalRetry / oobe / api / cardArt：设备面板、重试弹窗、OOBE 流程与
  卡面绘制增强。
- 新增阿拉伯语跨城卡面 `cross_city_*_ar` 三张；web/ 构建产物同步更新。
