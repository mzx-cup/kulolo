# 桌面首页、版本判定与断网约定

## 回到桌面首页

卡片在锁屏、通知栏、桌面都能出，但**桌面首页**（有「智慧建议」卡片区的那一页）
才是要交付的最终界面。所以每次截图确认卡片之前，所有场景都会先执行一次
`ensure_home_before_confirm()`：

1. `Device.at_launcher_home()` 先看焦点窗口是不是 launcher（~170ms，非 launcher 直接返回 False）
2. 是 launcher 才 `uiautomator dump` 一次，按**首页专属控件**判定：
   `tc_time`（时钟 widget）/ `tc_date`（日期）/ `tv_temperature`（温度）任一存在，
   或出现文本「智慧建议」，即为首页
3. 不是首页就按 `KEYCODE_HOME` 回首页，最多 3 次，每次都重新判定

> 走弯路记录：`page_indicator`（`content-desc="主屏幕"`）在**每一页都存在且完全一样**，
> 不能用；`dumpsys activity com.transsion.launcher3` 里三页的 `TrCellLayout` 坐标也完全
> 一致，`TrWorkSpace` 上没有 `scrollX` / `mCurrentPage`；`dumpsys activity top` 更不含页信息。
> 最后只剩「首页专属控件是否存在」这一条可靠信号（X6766 / X6765 双机实测一致）。

列表页上按 HOME **一次**即回首页，重复按也不会翻页，所以这一步很便宜。
回首页失败只记日志、**不判失败**——锁屏/通知栏类卡片本来就回不到桌面首页。

**未出卡重试时会多清一次桌面**：前端点「未出卡，重试」或上一次运行失败再跑时，
除了原本的 `pm clear com.transsion.atomicbrain` 和 `com.transsion.atomiccore`，
还会执行 `adb shell pm clear com.transsion.launcher3`（`Device.clear_atomic_services()`
现在遍历 `LAUNCHER_PKG / ATOMIC_PKG / ATOMIC_CORE_PKG`），把残留的卡片状态彻底清掉。
launcher 被清后会自己重启，实测清完首页控件仍齐全、`at_launcher_home()` 仍为 True。

## 不校验版本号（每次 ROM 升级都不该把场景锁死）

> **一条原则：能不能跑，取决于「包在不在、按钮在不在」，不取决于「版本号是多少」。**

代码里原本有 4 处硬编码校验，2026-11-21 全部拆掉或降级：

| 位置 | 原内容 | 现在 |
|---|---|---|
| `scenario_atomic_mock.py` | `ATOMIC_MIN_VERSION_CODE = 171000000` | **删除**，`ensure_installed()` 不再比 versionCode |
| `scenario_atomic_mock.py` | `ATOMIC_OK_SIZES = (53395133,)` | 改名 `ATOMIC_REF_SIZE`，只用于失败时给提示 |
| `scenario_app_suggest.py` | `TAXI_OK_SIZES` / `FOOD_OK_SIZES` | 改名 `TAXI_REF_SIZE` / `FOOD_REF_SIZE`，`_zip_broken(path, None)` |
| `scenario_life_card.py` | `XIMALAYA_OK_SIZES` | **删除**（死代码，从未被引用） |

### 为什么这条必须拆

拆之前，`ensure_installed()` 在某台 ROM 为 `17.00.00.113`（`versionCode=170000113`）
的设备上会这样跑：

1. `170000113 >= 171000000` 为 **False** → 判定「版本不够」，每次运行都去共享盘重装；
2. 共享盘那个包实测 **50558691 字节**，而 `ATOMIC_OK_SIZES` 期望 **53395133 字节**
   → 预检再报一次「疑似没传完」；
3. 于是**时间管理三张卡（闹钟延迟 / 提前打开 / 提前关闭）一点运行就报错**，
   而根因只是门槛自己写错了。

而且那个门槛想保护的东西压根不存在：扫三个 APK 的全部 dex，
`btn_mock_smart_traffic` / `btn_reset_smart_traffic_day_count` /
`btn_query_smart_traffic_state` **计数全是 0** —— 它想确认「有没有智能路况调试区」，
可这三个按钮在任何一个包里都没有。

### 现在的判定逻辑

`ensure_installed()`：

1. **包在 → 直接用**，只把 `versionName` 打进日志，不参与任何判断；
2. **包不在 → 才尝试从共享盘安装**，装失败时把 `adb` 的原始输出如实回传；
3. **真缺某个按钮时，由用到它的场景在运行时报错**，并在报错里说明缺哪个 rid
   （例如 `slide to btn_kplc_query` 超时），而不是提前用版本号猜。

`_zip_broken(path, ok_sizes=None)`：`ok_sizes` 默认 `None` 表示**不比对文件大小**。
共享盘上的包会被重新上传，把某个具体字节数当白名单，遇到任何一次重新上传
就会永远报「疑似没传完」。传 `None` 时只检查「读不读得到」这类真问题。

### 回归验证（2026-11-21，`adb -t 22` = Infinix X6766 `4426831000001993`）

设备上装的是 `versionCode=170000113`（低于已删除的门槛 `171000000`）：

| 场景 | 改前 | 改后 |
|---|---|---|
| 起床闹钟延迟卡片（`run_mock kind=delay`） | 报「版本不够」 | **OK** 38.8s，桌面确认 |
| 提前打开提示卡片（`kind=open`） | 报「版本不够」 | **OK** 38.6s，桌面确认 |
| 提前关闭提示卡片（`kind=close`） | 报「版本不够」 | **OK** 38.6s，桌面确认 |

日志现在是 `OK 已安装 17.00.00.113（不校验版本号，就地使用）`，
不再出现「从网络共享安装」那一趟空跑。

### 顺带修掉的另一个「一直报错」：时区写不进去

`_set_timezone()`（`scenario_power_outage.py`，被省电卡 / 恢复卡 / 停电卡共用）
原先用 `setprop persist.sys.timezone`。实测在 `uid=2000(shell)` 下这条命令
**被 SELinux 直接拒绝**（`Failed to set property ... See dmesg`），读回永远是原值，
于是「读回不一致就抛错」会让这两张卡一点运行就失败。

改法：优先 `cmd alarm set-timezone <TZ>`（走 AlarmManager 服务端接口，shell 有
`android.permission.SET_TIME_ZONE`，实测当场生效且能读回），`setprop` 降为兜底。
两条都不生效时才报错，并在报错里说明是权限问题。

## 时间管理卡片先断网

`wake_alarm_delay` / `alarm_early_prompt` / `alarm_early_close` 三个场景的**第一步**
（真实触发和 Mock 触发都一样）都是断网：

- `svc wifi disable` + `svc data disable`，然后 ping `8.8.8.8` 轮询最多 10 次确认真的不通
- 跑完整条触发流程后，在 `finally` 里 `svc data enable` + `svc wifi enable` 恢复，
  并等待网络回来（保证失败/异常路径也不会把设备留在断网状态）
