# 架构、质量门禁与可测性基础

## 代码结构（2026-12 重构后）

后端按层分包在 `app/` 下；根目录 `main.py` 只保留兼容入口（`python main.py ...` 的行为与旧版一致，实际转给 `app.server.cli()`）。`web/` 仍是构建产物，改前端只改 `web-src/`。

| 路径 | 职责 |
|---|---|
| `main.py` | 薄入口：兼容命令行参数，并把 `--card-art-worker` 转给 `app/cards/card_art_worker.py` |
| `app/server.py` | HTTP 服务生命周期（只绑 `127.0.0.1`）、启动/自动开浏览器；`Handler` 由下方 mixin 组合，并保留旧服务器测试用的关键模块别名 |
| `app/webapi/` | `http_io.py` 响应/请求体读写，`reads.py` 的 `ReadRoutesMixin` 负责 GET/状态/截图/静态资源，`writes.py` 的 `WriteRoutesMixin` 负责 POST/场景控制/设备恢复/更新 |
| `app/runtime/registry.py` | 场景目录门面：汇总各分组、补齐参数/描述等后处理、导出 `SCENARIOS` / `SCENARIOS_BY_ID`；新代码只从这里读最终目录 |
| `app/runtime/catalog/` | 场景目录数据源：`factories.py` 放共享参数与场景工厂；按分组拆分的 `important_days.py`、`festivals.py`、`daily_services.py`、`travel.py`、`train_travel.py`、`lifestyle_cards.py`、`reports_and_location.py`、`outages.py`、`weather_traffic.py`、`privacy_and_device.py` 各自导出 `SCENARIOS` |
| `app/runtime/context.py` | 会话/事件状态、设备发现与型号缓存（原 state + devices） |
| `app/runtime/confirm.py` | 确认入库与抠图派发（`_confirm_impl` 等） |
| `app/runtime/runner.py` | 场景执行调度、取消/重试、事件留档（`_run_scenario` 等） |
| `app/devices/` | `phone_ctl`、`fast_clock`、`locale_switch`、`sms_mock`、`apk_share`、`brain_packages`、`brain_mmkv`、`transfer_apps` |
| `app/cards/` | `card_inject`、`card_probe`、`card_gallery`、`card_thumbs`、`card_art_worker`、`freq_control` |
| `app/domain/` | `train_routes`、`train_quota`、`flight_routes`、`flight_state`、`kplc_api`、`kplc_site`、`tce_county`、`trip_environment`、`fixtures`、`run_history`、`locale_kit` |
| `app/infra/` | `runtime_paths`、`app_log`、`app_version`、`ffmpeg_tool`、`updater`、`github_update`、`diagnostics`（单次运行脱敏诊断包） |
| `app/scenarios/` | 52 个场景模块（保留 `scenario_*.py` 命名，每个暴露 `run(...)`） |
| `tests/` | 离线单元测试（`test_event_persist.py` 是连真机脚本，不在离线套件里） |
| `tools/` | 诊断/采集/素材工具；`tools/build/` 放 `build_exe.py` 与 `release.py` |

标准护栏命令（在仓库根执行）：

```bash
python tools/check.py                  # 推荐的一键门禁：后端离线单测+入口冒烟+前端类型检查/单测
python tools/check.py --backend        # 只跑后端门禁
python tools/check.py --web            # 只跑前端门禁（需已执行 cd web-src && npm ci）
python tests/run_offline.py            # 单跑全部离线单测（跳过真机脚本，含架构护栏）
cd web-src && npm run check            # 单跑前端类型检查 + node --test 单测
python main.py --version               # 单跑入口冒烟
python main.py --no-open --port 8799   # 启动冒烟：另开终端 curl http://127.0.0.1:8799/api/version
cd web-src && npm run build            # 前端改动后重建 web/
cd web-src && npm run test:e2e         # 可选浏览器 E2E：需已构建 web/ 和本机 Edge（先 npm ci）
```

以上只是本地可读测试，不连接手机、不重启已运行实例、不修改 `web/`。`tools/check.py` 不含浏览器 E2E；`npm run test:e2e` 使用已构建的 `web/` 和离线 API 替身。GitHub Actions 的 `checks` 工作流（`.github/workflows/ci.yml`）在 Windows 上先跑同一质量门禁，再跑浏览器 E2E。

模块间依赖方向：`registry → context → confirm → runner → server`，`app/scenarios/*` 只依赖设备/卡片/领域/基础层，不反向导入运行时或入口。场景目录在 `app/runtime/catalog/`：数据模块只能依赖叶子包与同目录的 `factories.py`，不得反向导入 `runtime` 门面或 `server`。

**模块边界由测试守住**：`tests/test_architecture.py` 用 AST 检查 `app/` 的导入——叶子包不得导入 `app.runtime`/`app.server`，runtime 各层只能向下依赖，场景目录只能共享 `factories.py`，所有包的 `__init__.py` 不写 import。修改代码时若触发失败，优先调整归属而不是放宽检查。

**注册表行为快照**：`tests/scenarios_snapshot.json` 锁定最终 72 个场景的完整规范化数据（含分组顺序、参数、描述、关键词、模块对象名与闭包）；`tests/test_scenarios_snapshot.py` 在每次离线门禁中比对。只挪动定义不改行为时快照应保持不变；若确实要改场景，先核对并审阅差异，再执行 `python -m tests.registry_snapshot --write` 更新快照，把快照变更和目录改动放在同一个提交里。

**HTTP 路由契约**：`tests/test_http_routes.py` 在 `127.0.0.1` 临时端口启动真实 `ThreadingHTTPServer`，用离线替身覆盖 GET/POST 路由分发、状态码、错误编码、缓存头、场景控制/确认、设备恢复与更新流程；只改 Handler 内部结构时先跑它，避免拆路由时悄悄改掉前端契约。现在 `app/server.py` 只保留生命周期，`Handler(ResponseMixin, ReadRoutesMixin, WriteRoutesMixin, BaseHTTPRequestHandler)` 由 `app/webapi/` 的三个 mixin 组合；测试 patch 的属主仍是 `app.runtime.context` / `app.runtime.runner` 与 `app.webapi.reads` / `writes`。共享的设备选择与最后发现时间存放在 `app.runtime.context`，不要让不同 mixin 各持一份快照。

### 可测性基础：设备回放、能力矩阵、设备状态账本

这三块都是纯增量，不改变现有场景的设备和网络行为：

- **设备交互录制/离线回放**（`app/devices/device_trace.py`）：`RecordingDevice(real_dev, redact={原文: 占位})` 是真实设备的透明代理，记录场景调用到的高层方法、参数、返回值/异常；`save(path, metadata={...})` 写出 JSON trace。`ReplayDevice(trace)` 完全不连 adb，默认严格比对方法名、顺序与参数，场景多调一次、少调一次或换参数都会显式报错；`VirtualClock` 接管 time.time/monotonic/sleep，等待型场景离线秒回。边界是只覆盖经代理走的高层 Device 调用，直接 subprocess、`dev.d`、私有属性不在录制内；`redact` 只做文本字面量替换，二进制返回值和未替换文本仍需人工审阅后再入库。仓内 `tests/fixtures/device_traces/battery_home.json` 是合成脚本由 Fake 设备录出的样例（不是真机数据，不含真实串号），`tests/test_device_trace.py` 用它验证正常回放、时间快进、参数漂移与调用耗尽，`tests/test_state_ledger.py` 用它验证电量场景成功/异常两条离线路径。
- **设备能力矩阵**（`app/devices/capabilities.py`）：把原来散在后端辅助函数和前端 ID 集合里的机型/系统/国家/root/系列前置条件集中为 `CapabilityRequirement` 声明（capability、require、when 参数条件、label、reason 模板、检查顺序）。`/api/scenarios` 的每个场景附带派生的 `requirements` 数组，不改最终目录数据；前端 `lib/capabilityPolicy.ts` 根据实时 `/api/status` 的 caps 和当前参数求首个阻断项，`actions/oobe.ts` 只做适配。以后新增门禁只改后端声明，不再到前端加场景 ID 白名单。
- **场景公共执行骨架 + 设备状态账本**（`app/devices/state_ledger.py`、`Runner.track/keep/restore`）：场景对设备的临时改动显式登记为 restore（默认跑完恢复）或 keep（有意保留及理由）。`_run_scenario` 每次尝试在独立 ContextVar 作用域里绑定账本，场景内部新建的 Runner 自动共享，不污染 `control` 字典；正常返回、用户停止、异常路径都会在 done 前按登记逆序执行恢复，单项失败只标记该项并继续其余恢复，重复 finish 幂等。`t="state"` 事件经前端 `lib/stateLedger.ts` 归约到 `state.deviceStates`，在「执行序列」面板下方的设备状态账本里显示「待恢复/已恢复/保留/恢复失败」及原因，并写入运行日志。当前以 `scenario_battery` 为参考接入：stayon、battery 自动恢复，low_power 因场景要求显式保留；其余场景暂保留各自 finally，逐个迁移并补离线回放测试，不做一次性大改。

### 单次运行诊断包（P1）与浏览器 E2E

- **诊断包**（`app/infra/diagnostics.py`）：每次运行结束（成功、失败或用户停止）在 `state_dir()/diagnostics/<16位hex>.zip` 落一个本地诊断包，默认只保留最新 50 个。包内含 `manifest.json`（类型、文件 SHA-256、脱敏版本）、`run.json`（本次运行快照与参数）、`events.jsonl`（按 id 排序的最近事件）以及失败/异常时的脱敏 traceback `error.txt`；不打包截图、APK、字节流、base64 或整个状态目录，也不会上传。设备串号只留不可逆指纹，手机号/验证码/邮箱/凭据/长数字/非回环 IP/URL 查询参数/用户目录名按规则替换，结果与日志有深度/长度上限。**自由文本只能尽力脱敏，对外分享前请人工检查。** 诊断包写入失败不改变运行结果或历史记录。运行历史记录的可选 `diagnosticId` 经 `lib/diagnostics.ts` 校验后，在「卡片 / 最近触发记录」里显示「诊断包 ↓」；`GET /api/diagnostics/<id>.zip` 返回 `application/zip`、`Content-Disposition: attachment`、`Cache-Control: no-store`，不存在或格式异常统一 404，不泄露路径。相关单测在 `tests/test_diagnostics.py`、`tests/test_diagnostics_runner.py`、`tests/test_run_history.py` 与 `tests/test_http_routes.py`。
- **浏览器 E2E**（`web-src/playwright.config.ts`、`web-src/e2e/`）：`npm run test:e2e` 用 Vite preview 在 `127.0.0.1:4179` 提供已构建的生产 `web/`，由 `e2e/mockApi.ts` 在浏览器进程内拦截全部 `/api/**`，只使用合成设备串号/事件，不连手机、不读写真实运行历史。当前 8 个用例覆盖：新控制台首屏、舞台卡片滚轮换卡不滚页、启动参数与执行序列/设备状态账本/完成回执、卡片页的诊断包下载入口，以及 Dock 整条/拖动锁图标/贴底拖动安全距、所有可见控件（含高优先级按钮）只使用 Anya 光标，以及用合成时钟验证自动检查更新启动即查、满一小时自动再查、随后每小时重复；`playwright.config.ts` 默认使用本机已装的 Edge（可用 `PW_CHANNEL` 改为已安装的 Playwright 渠道）。无头 Edge 会在发出请求前取消锚点的真实下载，因此下载用例检查 `href`/`download` 属性，并在页面内 `fetch` 同一地址校验 mock 的 ZIP 字节；真实 ZIP 头/字节与离线错误由后端 HTTP 契约测试覆盖。Playwright 的 `test-results/`、`playwright-report/` 不入库。

**给 AI 代理改代码**：项目约定见 `AGENTS.md`；改完至少跑 `python tools/check.py` 对应一侧。与视图无关的规则（例如舞台滚轮策略）抽到 `web-src/src/lib/` 的纯函数里，并用 `web-src/tests/*.test.ts` 的 `node --test` 用例覆盖，便于定位回归。现有前端用例还锁住产品资产与纯策略规则：`cardArt.test.ts` 检查静态卡片引用、各语言/版本顺序与回退，`cardGallery.test.ts` 用真实 `zoomGallery` 状态验证「实拍只追加在素材末尾、不替换设计稿」，`capabilityPolicy.test.ts` 检查能力要求判定与参数条件，`stateLedger.test.ts` 检查设备状态事件归约，`dockPosition.test.ts` 检查 Dock 底部安全距，`cursorAssets.test.ts` 检查 Anya 光标资源字节与热点，`updateCadence.test.ts` 锁住一小时到期/边界与时钟回拨处理；`e2e/update-cadence.spec.ts` 用合成时钟验证实际生产页面的重复检查节拍。
