# Visha 音乐建议卡片

### Visha 音乐建议（2×2）

场景 `visha_music_suggest`（生活组），实现为 `scenario_visha_music.py`。
当前验收使用**正式环境**（原子化模拟器 → 调试功能 → 生产环境）；如手机先前切到测试环境，先选回生产环境，再触发云端数据更新。
前提为已安装支持此卡的 Visha（`com.transsion.magicshow`）、具备音乐卡使用资格。
需求图写有登录要求，但当前真机 Visha 4.17.0.088 的资格实现无需登录；以实际接口结果为准。
运行先处理 Visha 首次启动的“开始”、协议确认与系统允许权限，并确认本地文件访问开关；已开启的权限不会被反向关闭。
兼容旧版标题首页和新版 `main_local_player` 首页。随后调用 `content://com.transsion.magicshow.smartcard`，method=`query`、arg=`music_reactivate`。
明确返回 `is_can_show_music=false` 时，自动准备 `/sdcard/Music/Visha_Music_Test.wav`（缺失时生成两秒测试音频），
扫描媒体库、进入 Visha 播放，再打开音乐搜索页并返回，最多三轮，每轮重新查询资格。
真机记录器在打开音乐搜索时即记一次 SEARCH，不再额外输入和提交，以减少键盘切换及 USB 往返。
明确返回不通过时先补足使用资格，仍不通过则保留状态并报出 Provider 结果。无需登录；首次协议和授权按用户已授权的操作自动完成。
Visha 4.17.0.097 的 Provider 新增签名权限 `ACCESS_SMARTCARD`，普通 adb shell 无法直接读取；
此时完成正常本地播放和搜索，再投递原生推荐事件，通过本轮 `SmartCardProvider` 的原子服务查询日志确认 `canShow`，不把权限拒绝误当成资格失败或资格通过。
没有明确字段时保留未知并继续由设备规则判定。整个资格准备不清缓存、不改时间、不重置频控。

1. 发送事件前先定位桌面现有的 **2×2 智慧建议**。当前页缺少小部件时才有限次翻页，
   仍找不到则在投递前停止。定位后只在小部件内上下翻堆叠。
2. 发 `AppSuggestEvent`，`app_list=["com.transsion.magicshow"]`；列表内排名为 1。
   需求中的 TOP2 / TOP8 按应用推荐排名理解，不是卡片轮播位置。
3. 用户习惯分支使用上述单包推荐事件。实体耳机验收按新流程准备至少 3 个本地音乐或视频，
   一个月内在 Visha 完成收藏、搜索或分享任一类至少 3 次，且 Visha 前台使用时长超过 30 分钟。
   先发推荐事件，再连接蓝牙或有线耳机。多包推荐示例为
   `{"app_list":["com.sdu.didi.psnger","com.tencent.qqmusic","com.transsion.magicshow"]}`，
   每个包名须为独立的数组元素，Visha 位于 TOP8。现有一键参数也可模拟耳机状态作调试。
   复用项目的显式组件 `start-service` 通道，避免前台服务超时崩溃。
4. 默认实时检查 60 秒，在当前页的 2×2 智慧建议中找卡，命中后通过 `pre_hit`
   直接裁切入库并保留当前桌面页。识别必须同时命中
   `com.transsion.magicshow:id/smart_suggest_title` 和智慧建议宿主，结果固定记录为 `actual_layout=2×2`。
   不点击卡片（点击会消失）、不清桌面或原子服务数据。
5. 前端不展示触发日期选项，固定自动检测：仅本轮事件之后、同一线程的 Visha 10104 失败日志确认 `DayCountAbility` 满额时，
   顺延设备日期一天再重试。如果新的测试日也确认满额，继续逐天检查，最多顺延三天。
   其它卡的频控、旧日志、渲染失败均不触发换日。
   本轮原生规则若报告最小触发间隔，程序按日志中最后一次触发的时间计算下一次可触发的时刻，
   推进设备时间后再试一次。识别并截图入库后保留触发时刻，方便在手机上查看。
   若只验证当前设备时间，可通过接口传 `auto_retry=0`。

按最新验收说明，两条触发路径共享每天 **2 次**的出卡额度。此外卡片存在 **60 分钟**、有效曝光 **30 分钟**，点击后消失并跳转音乐播放器。
2026-12-03 LK7k（Visha 4.17.0.092）验证：播放本地测试音频并搜索后返回 `SEARCH>=3` 与有效 `local_play` 地址；
前端同一路由 `/api/scenario/visha_music_suggest` 自动识别当天满额，顺延至 12-04 后出卡，
结果 `confirmed_ok=true, retry_rounds=1, shifted=1`，未清缓存或重置原生计数。
2026-12-03 后续 LK7k（Visha 4.17.0.097）重试：首次通知已允许，文件访问开关确认开启；本地测试音频播放及音乐搜索后，
应用和 brain 实际查询均返回 `canShow=true, SEARCH>=3`，且生成有效 `local_play` 地址。
当时 TACS 报 `filter by service not found`，测试环境更新意图定义至 `20261203161141`，
但 WidgetService 请求三次重试后仍 `response=null`，服务列表缺少 `581277`。未清缓存、未换日、未直投。
前端同一路由的连续验证另受 LK7k USB 断连（`AdbError: closed`）阻断，不能将这些步骤记为一键出卡成功。
随后切到生产环境，LK7k 于当天 16:55 成功下载 WidgetService 版本 `20261203110811`，更新日志含 `581277` 和 `suggestions_launcher`。
同日一键复测遇到 USB 断连及音乐列表控件超时；单独发送原生推荐事件后，规则 10104 日志仍显示 16:26:30 起算的两小时间隔限制。
事件送达只表示投递成功，
不代表使用资格 / 习惯 / 频控通过。当前识别真机中文文案“音乐与视频 / 尽享精彩时刻”，
并同时校验 Visha 资源 ID 与智慧建议宿主，使英语与阿拉伯语也可识别。
英文和阿拉伯语会先刷新当前语言的正式环境配置。若原生渲染日志报告 WidgetService 或意图定义缺失，
一键运行会自动刷新对应正式配置，收到成功响应后按原生规则重试一次。
沉浸页提供中文、英文、阿拉伯语的 `visha_music_actual_*.png` 真机图。用户图二留作设计参考。
2026-11-25 真机 LK7k 继续排查结论：

- Visha 版本为 4.17.0.088；当前规则只使用首页既有的 2×2 智慧建议。
- brain 的 `VishaMusicIntent` 读取上述 Provider 的 `is_can_show_music`；不是登录状态检查。
- Visha 的 `MusicVideoReactivateEvaluator` 要求近 30 天 `FAVORITE` / `SHARE` / `SEARCH` 任一类操作 ≥3 次，
  且 `SmartCardDeepLinkFactory` 能构造有效地址。Provider 另检查 `ro.tranos.version` 数值至少 1710；本机为 `hios17.1.0`。
- 从音乐页打开搜索、返回，重复 3 次，实测接口由 false 变 true，`hit_reasons=SEARCH>=3`，
  `deepLinkUri=visha://com.transsion.magicshow/local_play?media_id=23&kind=audio&from_card=smart_card&resume_progress=false`。
  不需要输入搜索词、发送分享或登录；本机已有可用本地音乐及播放记录。
- 再发 AppSuggestEvent，规则 10104 已 `canShow=true` 并 `sendIntent`，但 TACS 报
  `filter by intentDefinition, intentId=transsion.intent.aitips.AITIPS_Visha_Music`。
  对应反编译分支仅在运行时意图表按该 ID 查不到定义时进入，与账号无关。
- 本机 `com.transsion.atomiccore` 17.00.00.102 的预置定义版本 20261118001102 共 214 条，
  不含 Visha 意图；157 个预置 TPK 也没有 Visha / magicshow / 设计稿文字。
  预置资源不足，但不必更换 APK：后续按用户提供的测试环境更新流程已成功补齐云端配置（见下）。
- 安装的 brain 预置 `VISHA_MUSIC.json` / `VISHA_MUSIC_HABIT.json` 的日上限写为 2，与需求图每天 3 次不同。
  10104 为 AppSuggest 排名前 2 且耳机状态 0；10103 为耳机 1/2、使用时段排名前 8（time_limit=30）。
  因此单包 AppSuggest 只保证前 2 的输入，不保证带耳机的使用时段排名、资格或渲染资源。

**测试环境更新后真实出卡（LK7k，2026-11-25）**：

1. 原子化模拟器 → 调试功能 → 选择“测试环境”并开启“感知服务Flag”，确认两个 checked 都为 true。
2. 用户明确授权本次清理：依次 `adb shell pm clear com.transsion.atomicbrain`、
   `adb shell pm clear com.transsion.atomiccore`，均返回 Success。不要在普通场景运行时默认清数据。
3. 点击“拉BRAIN进程”，确认 brain / core 已启动；点击“更新TCSCONFIG”和“触发TCS更新云端数据”并等待。
   首次 `Card_CtrCloudService` 报 GAID not ready 不等于所有更新失败，TACS 后续云端请求已 code=0。
4. 测试环境意图定义版本更新至 `20261124161305`，TPK 列表至 `20261124123149`，
   WidgetService 至 `20261123163756`。云端下发 `AITIPS_Visha_Music`、serviceId=`581277`，
   通过 Visha 自身的 `com.transsion.audio.smartcard.SmartSuggestAppWidgetProvider` 渲染，**不是缺失的独立 TPK**。
5. 在 Visha 资格 `SEARCH>=3` 已满足的前提下，先投 `HEADSET_PLUG state=0,type=1`，
   再投 `AppSuggestEvent app_list=[com.transsion.magicshow]`，规则 10104 canShow=true，TACS 成功 dispatch。
6. 真机首页 **2×2** 智慧建议真实显示红色“音乐与视频 / 尽享精彩时刻”。
   这是当前 ROM / Visha 4.17.0.088 的实际布局，不能把它描述成设计稿宽卡。实拍已按本机串号入库，未点击消费卡片。
   默认耳机参数为“模拟未连接”，对应本机已验证的真实链路。
