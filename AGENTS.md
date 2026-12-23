# AGENTS.md — 手机遥控台（phone-remote）

> 给 AI 编码代理的项目说明书。目标：**用最少的轮次和 token 完成一次正确改动**。
> 完整技术档案在 `README.md`（约 3500 行），是权威但**不要整篇读**——按需 grep 章节。

## 1. 这是什么

在电脑网页上点按钮，通过 USB/adb 自动操控安卓手机（传音 XOS / Android 17），
一键触发「重要日卡片」「智慧建议卡片」等场景，并自动识别、裁切、入库卡片截图。

- 后端：Python 3.12，标准库 `http.server`，零 Web 框架。入口 `main.py`（薄入口，转发到 `app/server.py`）
- 前端：Vue 3 + TypeScript + SCSS + Vite（`web-src/` → 构建产物写入 `web/`）
- 设备层：`adbutils` + 平台自带 `uiautomator dump`（**不用 uiautomator2**，见 §7）

运行：
```bash
python main.py                 # 127.0.0.1:8765，自动开浏览器
python main.py --port 9000 --no-open
```

## 2. 目录结构 —— 先看这里

2026-12 已把原先 5500 行的根 `main.py` 按职责拆分并把根目录 80+ 个平铺模块归包；**新的 import 一律用 `app.*` 路径**。根目录只剩兼容入口 `main.py`。

| 路径 | 职责 |
|---|---|
| `main.py` | 薄入口：旧的 `python main.py ...` 命令照常可用；`--card-art-worker` 转给 `app/cards/card_art_worker.py` |
| `app/server.py` | HTTP 服务（**只绑 127.0.0.1**）、路由、静态资源、启动/自动开浏览器（`cli()` / `main()`） |
| `app/runtime/registry.py` | 场景注册表 `SCENARIOS`（72 个场景）、参数定义、`_life_card` 等场景工厂、`SCENARIOS_BY_ID` |
| `app/runtime/context.py` | 会话/事件状态（`Session` / `_SESSIONS` / `_lock`）、设备发现与型号/环境缓存、`_scenarios_json` / `_allowed_params` |
| `app/runtime/confirm.py` | `_confirm_impl`、截图入库、抠图子进程派发、`_ask_impl`、`_module_takes` |
| `app/runtime/runner.py` | `_run_scenario`、`_EmitLogger`、语言快照恢复、重试/取消、`_pause_sec` 等执行调度 |
| `app/devices/` | `phone_ctl`（设备控制层：dump 解析/控件查找/点击滑动/回首页）、`fast_clock`、`locale_switch`、`sms_mock`、`apk_share`、`brain_packages`、`brain_mmkv`、`transfer_apps` |
| `app/cards/` | `card_inject`（mock 直投）、`card_probe`（自动认卡）、`card_gallery`（落盘）、`card_thumbs`（WebP 缩略图）、`card_art_worker`（抠图子进程）、`freq_control` |
| `app/domain/` | `train_routes`、`train_quota`、`flight_routes`、`flight_state`、`kplc_api`、`kplc_site`、`tce_county`、`trip_environment`、`fixtures`、`run_history`、`locale_kit` |
| `app/infra/` | `runtime_paths`、`app_log`、`app_version`（版本唯一来源）、`ffmpeg_tool`、`updater`、`github_update` |
| `app/scenarios/` | 52 个场景模块（保留 `scenario_*.py` 命名；注册表 72 个场景，部分由工厂生成），每个暴露 `run(dev, emit, **kwargs)`；`scenario_aviation_common.py` / `scenario_privacy_common.py` 是共享骨架 |
| `web-src/src/` | 前端源码：`actions/`（按职责拆分）、`components/`、`stores/core.ts`（唯一响应式状态）、`styles/`（37 个 partial） |
| `web/` | 前端**构建产物**（改前端只改 `web-src/` 再 build） |
| `tests/` | 离线单测（31 个模块、330+ 用例，含包边界架构护栏）；`test_event_persist.py` 是连真机的脚本，不算离线套件；`tests/run_offline.py` 一键跑离线套件 |
| `tools/` | 诊断/采集/素材工具：`dump_ui.py` / `grep_log.py` / `dex_grep.py` / `collect_*.py` / `make_card_art.py` / `seed_important_days.py` 等 |
| `tools/build/` | `build_exe.py`（PyInstaller onedir）、`release.py`（构建 setup + 增量清单 + 发布） |
| `docs/` | 深度调查（卡片复现、多设备、总结卡、节日卡、异常天气等） |
| `desktop/` `installer/` `assets/` | C#/.NET 10 WPF + WebView2 桌面壳、Inno Setup 安装器、图标等资源 |

**依赖方向（不要制造环）**：`registry → context → confirm → runner → server`；`app/scenarios/*` 只依赖 `app/devices` / `app/cards` / `app/domain` / `app/infra`，**不反向导入** `app.runtime` 或 `app.server`。

**不要看（噪音，会大量浪费 token）**

- `_*.py`（仓库根一次性探针脚本）——已被 `.gitignore` 的 `/_*` 排除，物理存在时 grep 会扫到。查任何东西都请显式限定路径（`app/`、`tests/`、`web-src/src/`）。
- `_backup_web_*/`、`.dsh-tmp/`、`_*_shots/`、`*_log*.txt`、`androguard.db*`、`apks/`、`dist/`、`build/`
- `web/`（构建产物）

**路径约定**：模块搬到 `app/<层>/` 后，源码根 = `Path(__file__).resolve().parents[2]`，**不要**再写 `Path(__file__).parent` 当仓库根。需要定位资源/状态文件优先用 `app/infra/runtime_paths.py` 的 `resource_path()` / `state_dir()` / `state_path()`（frozen 与源码模式都兼容）。跨模块访问模块对象（如 `freq_control`）用 `import app.cards.freq_control as freq_control`。

## 3. 铁律

1. **只绑 `127.0.0.1`**（`app/server.py` 的 `HOST`）。改成 `0.0.0.0` 会让同局域网任何人操控插着的手机，绝对不能改。
2. **不要手改 `web/`**（构建产物），改前端一律改 `web-src/` 再 `npm run build`。
3. **`DESKTOP_WAIT_SEC = 90` / `LOCK_RENDER_SEC = 30`（`app/scenarios/scenario_birthday.py` 顶部）不要调小** —— 这台 X6766 上等不够就是不出卡。
4. **默认 `wait_sec = 60` 不要调小** —— 卡片生成必需，参数下限就是 5。
5. **`input text` 不支持中文**，事件名必须 ASCII（`gen_name()`）。中文需装 ADBKeyboard。
6. 场景运行会**改手机系统时间**，跑完手机停在过去，属预期行为。
7. 新增场景时**不要写死 `unsupported_note`**：能否跑取决于机型，应由前端按 `/api/status` 的 `modelInfo` 实时置灰（`app/runtime/registry.py` 里有注释说明）。
8. **不要删除/覆盖前端 UI 图片**：`web-src/public/cards/` 与 `web/cards/` 的素材（含各语言设计稿与 `*_171.png` 等实拍）是产品资产；改前端样式或构建不能把它们清掉。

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

**直投通道**（`app/cards/card_inject.py`）关键事实：

- 目标：`com.transsion.atomicbrain/.debug.DebugService`（新固件可回退 DemoHost `.RuleMockService`，见其 `resolve_channel()`）
- 关键参数：`action_type=mock_json` + `data_type=MOCK_INTENT` + base64 载荷
- 换页面的变体卡靠载荷顶层 `cardData.pageId` 实现（同一 TPK 出多张卡）
- 报 `filter by service not found` 时：调 `scenario_aviation_common.reset_tpk_registry()`
  （设备 Room 库只登记 133 条 TPK，APK `assets/prebuild_tpk` 有 156 条，`pm clear com.transsion.atomiccore` 会重新导入）

**卡片识别**（`app/cards/card_probe.py`）：先看锁屏原子卡片 `com.android.systemui:id/atomic_title`，
再回桌面在「智慧建议」小部件里**竖滑**翻轮播（横滑会翻桌面分页）。命中即截图入库。
关键词写在 `SCENARIOS[*]["card_keywords"]`，**顺序即优先级，具体的放前面，三语都写**。

## 5. 新增一个场景

1. 在 `app/runtime/registry.py` 的 `SCENARIOS` 加一项。必填 `id / title / tag / desc / module / params / specs`；
   可选 `group / retryable / icon / hidden / card_keywords / unsupported_note`。`module` 填已导入的场景模块对象（文件放 `app/scenarios/scenario_xxx.py`）。
2. 写 `app/scenarios/scenario_xxx.py`，暴露：

   ```python
   def run(dev: Device | None = None, emit=None, *, <场景参数>, control=None,
           confirm_fn=None, ask_fn=None) -> dict
   ```

   - `emit({"t": ..., ...})` 向前端推事件；`r.check()` 处理暂停/结束
   - 需要自动识别卡片时写 `r.card_hint`；锁屏卡在解锁前调 `r.note_lockscreen(dev)` 取证

3. 前端**通常不用改**——目录、搜索、筛选、折叠、参数行都由 `SCENARIOS` 驱动。
4. 改前端：`cd web-src && npm run build`（`vue-tsc --noEmit` + `vite build`，产物直接进 `../web/`）。
   只想快速看效果用 `npm run build:fast`（跳过类型检查），单跑类型检查用 `npm run typecheck`。
5. 前端开发可以直接 `npm run dev`（vite 5273）：`web-src/vite.config.ts` 挂了 `previewBackend()`
   —— 如果 8765 上跑的就是这份源码（`/api/version` 对得上、没有场景在跑）且 `main.py` 或 `app/` 下任一 `.py` 比进程新，
   它会自动另起一个 `main.py --desktop-child --port 0` 并把 `/api` 代理切过去，改后端不用手动重启。

## 6. 调试与验证命令

| 命令 | 用途 |
|---|---|
| `python tools/dump_ui.py` | 打当前界面控件树（`--all` 连无文案节点，`--shot x.png` 截图） |
| `python tools/grep_log.py` | 抓 logcat 按关键词分组（`--lines 5000`、`--kw foo bar`） |
| `python tools/dex_grep.py diffDays` | 在 apk 的 dex 里搜字符串（找规则实现） |
| `python tools/collect_important_days.py` | 批量采集重要日卡片（`--status` 看现状） |
| `python tools/make_card_art.py` | 卡片截图抠成透明圆角 PNG |
| `python tools/seed_important_days.py` | 预置五类 fixture 事件（每类首轮仍需走一次日历 UI） |
| `python tests/run_offline.py` | 跑全部离线单测（自动排除真机脚本，约 35s） |
| `python -m unittest tests.test_app_suggest tests.test_visha_music` | 只跑指定模块 |
| `cd web-src && npm run typecheck` | 前端类型检查（只改后端可跳过） |
| `cd web-src && npm run check` | 前端类型检查 + `node --test` 单测（`wheelPolicy`、`cardArt` 素材/图库规则、`cardGallery` 实拍追加策略） |
| `python tools/check.py` | 一键质量门禁：离线单测 + 入口冒烟 + 前端类型检查/单测（`--backend` / `--web` 可只跑一侧） |
| `python main.py --version` | 入口冒烟 |
| `python main.py --no-open --port 8799` | 启动冒烟（用不冲突的端口，**不要打断正在跑场景的 8765 实例**） |

构建/发版命令在 `tools/build/`：
`python tools/build/build_exe.py`（PyInstaller onedir）、`python tools/build/release.py`。`desktop/build.ps1` 内部已改为调这两个新路径。
打包后至少对 `dist/手机遥控台/手机遥控台.exe` 做 frozen 冒烟：`--version`、隔离 `PHONE_REMOTE_STATE` + 不冲突端口启动，检查 `/api/version` 的 `frozen:true`、`/api/scenarios`、静态卡片及 WebP 缩略图，并核对 `_internal/web` 与源 `web/` 哈希一致（步骤见 README「打包产物的最小冒烟」）；不要打断在用实例。

需要临时验证时，**写到 `tools/_tmp_*.py`**（已被 gitignore），不要污染根目录。

**测试注意**：9 个测试会 patch 运行时内部函数，patch 目标必须指向**实际查找该全局名的属主模块**：例如 `app.server._adb_devs`、`app.runtime.context.get_device`、`app.runtime.runner._run_scenario`。只 patch `main.*` 或错误模块不会生效（Python 的 `from x import y` 是值绑定，patch 模块对象属性才共享）。改完测试记得用 `tests/run_offline.py` 跑全量。

**给 AI 代理的推荐闭环**：先读本文件 → 看目标模块和相邻测试 → 小步修改（改前端只动 `web-src/`，要更新 `web/` 就跑 `npm run build`）→ 跑 `python tools/check.py`（只改后端可加 `--backend`，只改前端可加 `--web`）。CI 配置在 `.github/workflows/ci.yml`，用的是同一个入口。

**架构护栏**（`tests/test_architecture.py`）：用 AST 检查模块导入，叶子包 `devices/cards/domain/infra/scenarios` 不得导入 `app.runtime` 或 `app.server`；`registry → context → confirm → runner → server` 各层只能依赖更低的层；`app/**/__init__.py` 不放 import。门禁因此失败时，先看是不是把纯逻辑放进了错误层或造成了反向依赖；不要删护栏绕过。纯策略拆到独立文件（如 `web-src/src/lib/wheelPolicy.ts`）并配零额外依赖的 `node --test`，比塞在组件里更容易被 AI 修改和验证。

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
  **必须再调一次 `r.confirm()`** —— 截图 / 抠图 / `card_gallery.record` 全在 `app/runtime/confirm.py:_confirm_impl` 里，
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
- **未出卡重试不再 `pm clear`，只重启 launcher 进程**：识别轮内与重试前置走
  `freq_control.apply_clear(dev, "launcher")`（`app/cards/freq_control.py`）= `am force-stop launcher3` + HOME 重新拉起，
  保留小部件布局；重试阶梯按 `RETRY_LADDER`（同在 `app/cards/freq_control.py`）取档，默认档全是 `"launcher"`。
  `"clear"`（`pm clear launcher3`，会把智慧建议小部件删成 2x2 图标格）和
  `"deep"`（连 atomiccore 一起 `pm clear`，`cardsCount` 归 0）**有毒**，都需重启手机才能恢复，只在用户显式要求时才用。
- **总结类/节日卡失败不清任何缓存**：`no_cache_clear` 只轮询等待，
  一旦清了 launcher 反而再也认不到卡。
- **规则总开关 `atomic_switch_item_*` 关成 0 → 整条规则静默跳过**：logcat 只有一行
  `TAB.RuleSetting: isRuleSkip:ruleId=10011 key=atomic_switch_item_one_click_taxi value=0`，
  连能力判定都不做。`app/scenarios/scenario_app_suggest.py` 的 `APP_SWITCH` 列了已知开关（一键打车/一键点餐/Visha 音乐），
  `ensure_rule_switch()` 在每轮发事件前读一次并置 1。
- **AppSuggestAbility 的 country 是 per-package 写死的**（yango 只有 `country=["PK"]`，无 allow_all_country），
  OOBE=NG 的设备必须 mock 国家码：`scenario_app_suggest.py` 的 `APP_COUNTRY`；
  `scenario_life_card.py` 的 `ensure_mock_country(dev, r, country, *, restart_brain=True)`（`ensure_country_cn` 是薄包装）。
- **DemoHost 被 Hiber 冻结时 `am start-service` 回 `Error: Not found; no service started.`**（进程还在）：
  `scenario_app_suggest._fire_and_watch` 失败后调 `card_inject.warm_demo_host(dev, r, force=True)` 再重发。
- **CloudActivity 的「更新云端数据」按钮在首屏下方**，要先上滑：`app/scenarios/scenario_visha_music.py` 的 `_find_cloud_control` / `_usable_bottom` / `refresh_cloud_config`（Visha 云端配置拉不到时靠它自愈）。
- **生活组卡片的云环境已切到正式**：`app/scenarios/scenario_life_card.py` 的 `PROD_CLOUD_CARDS` / `prepare_prod_cloud`
  （旧的 `TEST_CLOUD_CARDS` 已改名；`prepare_test_cloud` 仍留给防偷窥/17.1 公告等确实要走测试云的场景，别删）。
- **AtomicBrain 多版本包**：`brain_packages.ensure_installed()` 按卡片需要的调试能力挑包、缓存按 APK 内容复用，
  用在 `scenario_atomic_mock` / `scenario_power_restore` / `scenario_power_saving` / `scenario_smart_traffic`。

## 8. Token / 轮次效率约定（给代理的硬性工作方式）

1. **先定位再读**：用 grep 按符号/字符串定位行号，再只读那一段（`README.md` 3500 行，整文件读一次就烧掉几千 token）。
2. **搜索必须限定路径**：永远带上具体目录或 `include` 过滤（`app/` / `tests/` / `web-src/src/`），不要在仓库根裸搜。
3. **一次改一处**：改前先读目标段落，改完不要全量重读验证；用 `git diff --stat` 或针对性 grep 确认。
4. **三个以上互相独立的改动才拆分**；同一个文件的连续小改合并成一轮。
5. **贴日志只贴关键行**：用 `tools/grep_log.py` 过滤后再贴，不要把整段 logcat 塞进上下文。
6. **不要随便重启服务验证**：`python main.py` 有端口占用检测，重启会打断正在跑的场景。改后端代码才需要重启；冒烟请用独立端口和隔离的状态目录（`PHONE_REMOTE_STATE`）。
7. **不确定就查 `README.md` 对应章节**（grep 找标题再读那段），不要靠猜——
   这个项目里大量「看起来该这样」的写法都有反例记录在上面。
8. **写入文件前先读**（除新建文件）；**改完至少跑一次验证**（`python tests/run_offline.py` 或 `npm run typecheck`）。
9. 有离线单测的模块先跑增量：`python -m unittest tests.test_app_suggest tests.test_visha_music`；提交前跑 `python tools/check.py`（或只跑后端 `python tests/run_offline.py`，31 个离线模块、330+ 用例，约 35 秒；前端用 `cd web-src && npm run check`）。
10. **改后端路径/打包脚本时**，额外检查：`desktop/Program.cs` 读版本文件路径、`desktop/build.ps1` 调用的脚本路径、`tools/build/build_exe.py` 的 `ROOT`、`app/cards/card_art_worker.py` 的子进程启动方式、`web-src/previewBackend.mjs` 的过期检测目录。

## 9. 状态与约定

- 仓库已用 git 管理，`.gitignore` 已排除 `/_*`、`.dsh-tmp/`、`_backup_*/`、`fixtures.json`、`build/`、`dist/`、`web-src/node_modules/`。
- `fixtures.json` 是**运行时状态**，不进版本库；删掉即重新 seed。
- 有疑问优先看 `docs/` 下的调查报告，那里记录了「为什么最终选了这条路」。
- 前端依赖锁文件保留 `web-src/package-lock.json`（`npm ci`）；旧的 `pnpm-lock.yaml` 已归档，不要再混用两种包管理器。
