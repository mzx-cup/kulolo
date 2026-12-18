# AGENTS.md — 手机遥控台（phone-remote）

> 给 AI 编码代理的项目说明书。目标：**用最少的轮次和 token 完成一次正确改动**。
> 完整技术档案在 `README.md`（约 3500 行），是权威但**不要整篇读**——按需 grep 章节。

## 1. 这是什么

在电脑网页上点按钮，通过 USB/adb 自动操控安卓手机（传音 XOS / Android 17），
一键触发「重要日卡片」「智慧建议卡片」等场景，并自动识别、裁切、入库卡片截图。

- 后端：Python 3.12，标准库 `http.server`，零 Web 框架。入口 `main.py`
- 前端：Vue 3 + TypeScript + SCSS + Vite（`web-src/` → 构建产物写入 `web/`）
- 设备层：`adbutils` + 平台自带 `uiautomator dump`（**不用 uiautomator2**，见 §7）

运行：
```bash
python main.py                 # 127.0.0.1:8765，自动开浏览器
python main.py --port 9000 --no-open
```

## 2. 目录地图 —— 什么该看，什么别看

**源码（可以读、可以改）**

| 路径 | 职责 |
|---|---|
| `main.py` | 入口 + HTTP 路由 + **场景注册表 `SCENARIOS`（第 417 行，注册 70 个场景）** |
| `phone_ctl.py` | 设备控制层：dump 解析、控件查找、点击滑动滚轮、回桌面首页 |
| `card_inject.py` | 卡片「mock 直投」公共通道（绕过规则引擎，见 §4） |
| `card_probe.py` | 卡片自动识别：滑智慧建议轮播 + 比对控件树关键词 |
| `card_gallery.py` / `card_thumbs.py` | 卡片库落盘 / 缩略图 WebP 派生 |
| `runtime_paths.py` | 只读资源 vs 可写状态的路径分离 |
| `brain_packages.py` | AtomicBrain 多版本包选择：按卡片需要的调试能力挑包并安装（`inspect_apk` / `ensure_installed`），缓存按 APK 内容复用 |
| `scenario_*.py` | 50 个场景模块（注册表 70 个场景，部分由 `_life_card` 等工厂生成），每个暴露 `run(dev, emit, **kwargs)` |
| `scenario_aviation_common.py` | 航空/火车三张附属卡的公共骨架（`run_generic` / `reset_tpk_registry`） |
| `web-src/src/` | 前端源码：`actions/`（按职责拆分）、`components/`、`stores/core.ts`（唯一响应式状态）、`styles/`（37 个 partial） |
| `tools/` | 正经工具脚本：`dump_ui.py` / `grep_log.py` / `dex_grep.py` / `collect_*.py` / `make_card_art.py`；20 个 `test_*.py` 离线单测（`test_event_persist.py` 是连真机的脚本，不算） |
| `docs/` | 5 篇深度调查（卡片复现、多设备、总结卡、节日卡、异常天气） |

**不要看（噪音，会大量浪费 token）**

- `_*.py`（仓库根，**1400+ 个一次性探针脚本、约 3.4 万行**）——已被 `.gitignore` 的 `/_*` 排除，但**物理存在，grep 会扫到**。查任何东西都请显式限定路径。
- `_backup_web_*/`、`.dsh-tmp/`、`_*_shots/`、`*_log*.txt`、`androguard.db*`、`apks/`
- `web/`（构建产物，改前端请改 `web-src/` 再 build）

## 3. 铁律

1. **只绑 `127.0.0.1`**（`main.py:89`）。改成 `0.0.0.0` 会让同局域网任何人操控插着的手机，绝对不能改。
2. **不要手改 `web/`**（构建产物），改前端一律改 `web-src/` 再 `npm run build`。
3. **`DESKTOP_WAIT_SEC = 90` / `LOCK_RENDER_SEC = 30`（`scenario_birthday.py` 顶部）不要调小** —— 这台 X6766 上等不够就是不出卡。
4. **默认 `wait_sec = 60` 不要调小** —— 卡片生成必需，参数下限就是 5。
5. **`input text` 不支持中文**，事件名必须 ASCII（`gen_name()`）。中文需装 ADBKeyboard。
6. 场景运行会**改手机系统时间**，跑完手机停在过去，属预期行为。
7. 新增场景时**不要写死 `unsupported_note`**：能否跑取决于机型，应由前端按 `/api/status` 的 `modelInfo` 实时置灰（见 `main.py:465-468` 注释）。

## 4. 架构：一张卡片的三种出卡路径

```
路径 A（真实链路）：感知事件 → RuleManager 评规则 → IntentFactory → 下发
路径 B（mock 直投）：am start-service → atomicbrain/.debug.DebugService
                    → TACS 按 serviceId 取 APK 预置 TPK → 渲染成卡
路径 C（真实规则 + 状态前置）：断网 / 改时间 / 攒前台时长 / mock 国家码 … 再等真实触发
```

**选路原则**

- 规则被 `IS_FANS_ROM`（ROM 属性 `persist.sys.fans.support=1`）挡死的卡 → 只能走 B
- 依赖短信新鲜期、常住区、当日额度等运行时状态的卡 → 优先 B，A 作兜底
- 规则只依赖时间/网络状态、且实测稳定的卡（如智能路况）→ 走 C，**不要引入直投**

**直投通道**（`card_inject.py`）关键事实：

- 目标：`com.transsion.atomicbrain/.debug.DebugService`
- 关键参数：`action_type=mock_json` + `data_type=MOCK_INTENT` + base64 载荷
- 换页面的变体卡靠载荷顶层 `cardData.pageId` 实现（同一 TPK 出多张卡）
- 报 `filter by service not found` 时：调 `scenario_aviation_common.reset_tpk_registry()`
  （设备 Room 库只登记 133 条 TPK，APK `assets/prebuild_tpk` 有 156 条，`pm clear com.transsion.atomiccore` 会重新导入）

**卡片识别**（`card_probe.py`）：先看锁屏原子卡片 `com.android.systemui:id/atomic_title`，
再回桌面在「智慧建议」小部件里**竖滑**翻轮播（横滑会翻桌面分页）。命中即截图入库。
关键词写在 `SCENARIOS[*]["card_keywords"]`，**顺序即优先级，具体的放前面，三语都写**。

## 5. 新增一个场景

1. 在 `main.py` 的 `SCENARIOS`（第 417 行）加一项。必填 `id / title / tag / desc / module / params / specs`；
   可选 `group / retryable / icon / hidden / card_keywords / unsupported_note`。
2. 写 `scenario_xxx.py`，暴露：

   ```python
   def run(dev: Device | None = None, emit=None, *, <场景参数>, control=None,
           confirm_fn=None, ask_fn=None) -> dict
   ```

   - `emit({"t": ..., ...})` 向前端推事件；`r.check()` 处理暂停/结束
   - 需要自动识别卡片时写 `r.card_hint`；锁屏卡在解锁前调 `r.note_lockscreen(dev)` 取证

3. 前端**通常不用改**——目录、搜索、筛选、折叠、参数行都由 `SCENARIOS` 驱动。
4. 改前端：`cd web-src && npm run build`（`vue-tsc --noEmit` + `vite build`，产物直接进 `../web/`）。
   只想快速看效果用 `npm run build:fast`（跳过类型检查），单跑类型检查用 `npm run typecheck`。
5. 前端开发可以直接 `npm run dev`（vite 5273）：`web-src/vite.config.ts:11` 挂了 `previewBackend()`
   —— 如果 8765 上跑的就是这份源码（`/api/version` 对得上、没有场景在跑）且根目录 `.py` 比进程新，
   它会自动另起一个 `main.py --desktop-child --port 0` 并把 `/api` 代理切过去，改后端不用手动重启。

## 6. 调试工具箱（先看这里，别自己写探针）

| 命令 | 用途 |
|---|---|
| `python tools/dump_ui.py` | 打当前界面控件树（`--all` 连无文案节点，`--shot x.png` 截图） |
| `python tools/grep_log.py` | 抓 logcat 按关键词分组（`--lines 5000`、`--kw foo bar`） |
| `python tools/dex_grep.py diffDays` | 在 apk 的 dex 里搜字符串（找规则实现） |
| `python tools/collect_important_days.py` | 批量采集重要日卡片（`--status` 看现状） |
| `python tools/make_card_art.py` | 卡片截图抠成透明圆角 PNG |
| `python seed_important_days.py` | 预置五类 fixture 事件（每类首轮仍需走一次日历 UI） |

需要临时验证时，**写到 `tools/_tmp_*.py`**（已被 gitignore），不要污染根目录。

## 7. 已踩过的坑 —— 别重新推导

- **`uiautomator dump` 约 2400ms，是唯一的大头**（设备侧起 JVM）。提速思路是**少 dump**，不是让 dump 变快：
  先用 ~170ms 的焦点轮询 `wait_focus` 等窗口，再 dump 一次；`wait_nodes` 把整棵树带回给后续 `find` 复用。
  换 `--compressed` 或写文件再读都无效。
- **不用 uiautomator2**：其 stub 在 Android 17(SDK37) 上 `UiDevice.getDisplaySizeDp()` 抛
  `ApplicationSharedMemory not initialized`。
- **桌面首页判定不能用 page_indicator**：XOS 每页都有且 content-desc 恒为「主屏幕」。
  也不能靠 `dumpsys`：各页坐标完全一致，`TrWorkSpace` 里没有 `mCurrentPage`。
  唯一可靠信号是首页专属控件：`tc_time` / `tc_date` / `tv_temperature` / 文本「智慧建议」。
- **闹钟开关别扫橙色像素**：RTL 下开关在左边。按控件树 `rid` + 同行 `digital_clock` 文本定位。
- **时钟 App 上 `dump` 会失败**（`could not get idle state`，倒计时每秒刷新）：`Device.dump()` 已内置重试 + `--compressed`。
- **日历 `extendedproperties` 写保护**：重要日类型只允许 sync adapter 写。所以采用「一次 UI seed + 后续 `content update` fixture」策略，`fixtures.json` **按设备串号隔离**。
- **日历「新功能提醒」弹窗别用 `wait_nodes` 干等**：`pm clear com.transsion.calendar` 后冷启动必弹整页引导层，树里没有 `dateTitle`；旧写法 `wait_nodes(timeout=8)` 循环 6 轮，**84.75 秒**才轮到关弹窗。现在 `ensure_calendar_ready()` 一次 dump → `_dismiss_popup_fast()` 复用同一棵树找 `btn_negative`/`btn_positive`/文案兜底（必须 `_in_dialog()`）→ 等 1.0s 再 dump，实测 10~12 秒。**点击后必须等 1.0s**，0.5s 时弹窗还在树里。
- **图片压缩卡别每轮删素材重推**：`scenario_storage_saving.py` 的 `_top_up_images()` 已改成「先量再决定」——
  `/sdcard/DCIM/Camera/StorageSaving/` 里上一轮的成品图就是素材，够用就直接复用（补素材从 8~10 分钟降到 2 秒），
  不够只补差额（成品编号接着残留张数往后排，母本必须重造成另一套，否则新旧图字节相同会被「重复文件清理」卡抢位）。
  只有残留撑破「图片总量 < 总容量 10%」才清空，**清完必须补一次 `scan_volume`**，否则 MediaStore 里已删条目的
  `_size` 还在、`_image_bytes()` 虚高。
- **认到卡 ≠ 已入库**：场景自己 `card_probe.find_card_fast()` 命中后只设 `r.pre_hit` 是不够的，
  **必须再调一次 `r.confirm()`** —— 截图 / 抠图 / `card_gallery.record` 全在 `main.py:_confirm_impl` 里，
  它靠 `pre_hit` 短路入库。漏了这一步的卡会「报成功但 `/api/cards` 里没有实拍图」（省存储卡就是这么漏的）。
- **抠图后必须 defringe，别只重画 alpha**：真机截图常贴黑底，卡片最外圈像素 RGB 被黑底污染但 alpha 仍是 255，
  只按几何画 alpha 会留一圈黑描边。`tools/make_card_art.py` 的 `defringe_rgba(band=2)` 已接在两个渲染入口末尾
  （`cutout_rgb()` 里的 `render()`、`_render_boxed()`），它会腐蚀出 `alpha>=250` 的核心区、把外面按由外向内
  最近邻逐圈填充，**alpha 一个像素都不动**。但**裁切框把壁纸裁进来时 defringe 救不了**（壁纸是不透明的，
  腐蚀碰不到），得先 color-key（`R > B + 12 且 R > 80`）+ 四边洪泛取真实卡片形状再 crop 重抠。
- **沉浸页实拍只能追加不能替换**：`web-src/src/actions/cards.ts` 的 `zoomGallery()` 里实拍（`shotOf()`）
  永远 push 在素材之后当额外一格，**不要改回「实拍优先」**——单图卡实拍优先会让跑完英语后缩略图/舞台卡
  整张变成英语（用户报的「沉浸页 UI 图被替换」就是这个）。`cardLangArts()` 返回的是 `LANG_ART` 里的同一个
  数组，追加前必须 `[...arr]` 拷一份。
- **Ella 被禁用 → 重要日桌面卡静默不出**：规则 ability13 只校验「ella installed」，`pm disable-user --user 0 com.transsion.aivoiceassistant` 后规则照样过，但运行时 `EllaSceneDetectHelper` 查 `SceneDetectProvider` 报 `Unknown authority`，`ImportantDayIntent` 的 `intentMatch` 恒 false（锁屏卡正常、桌面槽位空）。四个重要日场景 `run()` 入口已调 `scenario_birthday.ensure_ella_enabled()` 自愈；**不能只放 `_prepare`——极速模式跳过它**。
- **输入法会纠正 ASCII 名字**（`Bday111760` → `B答应111760`）：`scenario_greeting` 用 `newest_event_id()` 定位事件，不按标题匹配。
- **阿语卡片文案要照抄原文**：含 shadda 等变音符（`منبّه`），归一化后会匹配不上。WinRT OCR 认不了阿语，以 `uiautomator dump` 文本为准。
- **LK7k 会自己恢复出厂**：Google Zero Touch 拉起 `FactoryResetActivity`。Shell 无权禁组件，只能
  `pm disable-user --user 0 com.google.android.gms`，并用 `tools/install_gms_guard.ps1` 兜底。
- **时间管理三场景先断网**：`wake_alarm_delay` / `alarm_early_prompt` / `alarm_early_close` 第一步关 Wi-Fi 和数据，跑完自动恢复。
- **未出卡重试不再 `pm clear`，只重启 launcher 进程**：识别轮内 `main.py:3657`、重试前置 `main.py:4303` 走
  `freq_control.apply_clear(dev, "launcher")`（`freq_control.py:375`）= `am force-stop launcher3` + HOME 重新拉起，
  保留小部件布局；重试阶梯 `main.py:4383` 按 `RETRY_LADDER`（`freq_control.py:335`）取档，默认档全是 `"launcher"`。
  `"clear"`（`pm clear launcher3`，会把智慧建议小部件删成 2x2 图标格）和
  `"deep"`（连 atomiccore 一起 `pm clear`，`cardsCount` 归 0）**有毒**，都需重启手机才能恢复，只在用户显式要求时才用。
- **总结类/节日卡失败不清任何缓存**：`main.py:3571` 的 `no_cache_clear` 只轮询等待，
  一旦清了 launcher 反而再也认不到卡。
- **规则总开关 `atomic_switch_item_*` 关成 0 → 整条规则静默跳过**：logcat 只有一行
  `TAB.RuleSetting: isRuleSkip:ruleId=10011 key=atomic_switch_item_one_click_taxi value=0`，
  连能力判定都不做。`scenario_app_suggest.py:53 APP_SWITCH` 列了已知开关（一键打车/一键点餐/Visha 音乐），
  `ensure_rule_switch()`（`scenario_app_suggest.py:307`）在每轮发事件前读一次并置 1。
- **AppSuggestAbility 的 country 是 per-package 写死的**（yango 只有 `country=["PK"]`，无 allow_all_country），
  OOBE=NG 的设备必须 mock 国家码：`scenario_app_suggest.py:46 APP_COUNTRY`；
  `scenario_life_card.py:872 ensure_mock_country(dev, r, country, *, restart_brain=True)`（`:934 ensure_country_cn` 是薄包装）。
- **DemoHost 被 Hiber 冻结时 `am start-service` 回 `Error: Not found; no service started.`**（进程还在）：
  `scenario_app_suggest._fire_and_watch`（`:402`）失败后调 `card_inject.warm_demo_host(dev, r, force=True)`（`card_inject.py:565`）再重发。
- **CloudActivity 的「更新云端数据」按钮在首屏下方**，要先上滑：`scenario_visha_music.py:269 _find_cloud_control` /
  `:298 _usable_bottom` / `:307 refresh_cloud_config`（Visha 云端配置拉不到时靠它自愈）。
- **生活组卡片的云环境已切到正式**：`scenario_life_card.py:223 PROD_CLOUD_CARDS` / `:768 prepare_prod_cloud`
  （旧的 `TEST_CLOUD_CARDS` 已改名；`prepare_test_cloud`（`:773`）仍留给防偷窥/17.1 公告等确实要走测试云的场景，别删）。
- **AtomicBrain 多版本包**：`brain_packages.ensure_installed()` 按卡片需要的调试能力挑包、缓存按 APK 内容复用，
  用在 `scenario_atomic_mock` / `scenario_power_restore` / `scenario_power_saving` / `scenario_smart_traffic`。

## 8. Token / 轮次效率约定（给代理的硬性工作方式）

1. **先定位再读**：用 grep 按符号/字符串定位行号，再只读那一段（`main.py` 5400 行、`README.md` 3500 行，整文件读一次就烧掉几千 token）。
2. **搜索必须限定路径**：永远带上具体目录或 `include` 过滤，否则会命中 1400+ 个 `_*.py` 探针脚本。
3. **一次改一处**：改前先读目标段落，改完不要全量重读验证；用 `git diff --stat` 或针对性 grep 确认。
4. **三个以上互相独立的改动才拆分**；同一个文件的连续小改合并成一轮。
5. **贴日志只贴关键行**：用 `tools/grep_log.py` 过滤后再贴，不要把整段 logcat 塞进上下文。
6. **不要随便重启服务验证**：`python main.py` 有端口占用检测，重启会打断正在跑的场景。改后端代码才需要重启。
7. **不确定就查 `README.md` 对应章节**（grep 找标题行号再读那段），不要靠猜——
   这个项目里大量「看起来该这样」的写法都有反例记录在上面。
8. **写入文件前先读**（除新建文件）；**改完至少跑一次验证**（`python -c "import module"` 或 `npm run typecheck`）。
9. 有离线单测的模块跑一遍：`python -m unittest tools.test_app_suggest tools.test_visha_music`（`tools/test_*.py` 共 20 个 unittest 模块，`test_event_persist.py` 除外）；全量离线单测 235 个，几十秒跑完。

## 9. 状态与约定

- 仓库已用 git 管理，`.gitignore` 已排除 `/_*`、`.dsh-tmp/`、`_backup_*/`、`fixtures.json`、`build/`、`dist/`。
- `fixtures.json` 是**运行时状态**，不进版本库；删掉即重新 seed。
- 有疑问优先看 `docs/` 下的调查报告，那里记录了「为什么最终选了这条路」。
