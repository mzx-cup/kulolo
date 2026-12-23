# 手机遥控台

在电脑网页上点一个按钮，通过 USB / adb 自动操控安卓手机，一键触发「重要日卡片」「智慧建议卡片」等场景，自动识别、裁切并入库卡片实拍。
前端是 Vue 3 + TypeScript + SCSS（Vite），后端是 Python 3.12 标准库 HTTP 服务，Windows 桌面版是 C# / .NET 10 WPF + WebView2。

本文件是仓库入口：只放快速上手、架构速览、质量门禁、安全底线和文档导航。各场景的踩坑、调查证据和实现细节已按主题放到 [文档中心](docs/README.md)。给 AI 编码代理的项目约定见 [AGENTS.md](AGENTS.md)。

## 快速开始

要求：Python 3.12；手机打开开发者选项 → USB 调试，插线后在手机弹窗点「允许」。运行后端不需要 Node；改/构建前端才需要 Node 24 与 `npm ci`。

```powershell
# 在仓库根；已有 .venv 可跳过前两行
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py                          # 127.0.0.1:8765，自动打开浏览器
.venv\Scripts\python.exe main.py --port 9000 --no-open    # 不自动开浏览器
.venv\Scripts\python.exe main.py --version                # 入口冒烟
```

- HTTP 服务只绑 `127.0.0.1`；场景执行、截图和状态留在本机，手机必须先授权 USB 调试。
- 隔离验证或冒烟请用独立端口和临时 `PHONE_REMOTE_STATE`；不要在 8765 正在跑场景时重启它。
- 前端开发可 `cd web-src && npm ci && npm run dev`（Vite `127.0.0.1:5273`，API 代理见专题文档）；生产构建写回 `web/`。

## 架构速览

```text
浏览器 / WPF(WebView2)
        │ HTTP 127.0.0.1
main.py → app/server.py（生命周期）+ app/webapi/（http_io / reads / writes）
        → app/runtime/（registry → context → confirm → runner; catalog 是场景目录真相源）
        → app/devices/ · app/cards/ · app/domain/ · app/infra/ · app/scenarios/（52 个模块，注册表 72 个场景）
前端源码 web-src/ → 构建产物 web/；桌面宿主 desktop/ + 安装器 installer/ + 工具 tools/
```

| 位置 | 职责 |
|---|---|
| `main.py`、`app/server.py`、`app/webapi/` | 薄入口兼容旧命令；HTTP 生命周期与读写路由混入（只绑 `127.0.0.1`） |
| `app/runtime/` | Session/事件、设备选择与能力、确认入库、重试/取消执行、设备状态账本收尾；`catalog/` 的 10 个分组数据模块汇入 `registry.py` 门面 |
| `app/devices/`、`app/cards/`、`app/domain/`、`app/infra/`、`app/scenarios/` | 设备控制/P0 可测性模块、直投/认卡/卡片库、领域与运行历史、版本/更新/诊断包、场景实现；叶子包不得反导 runtime/server |
| `web-src/` → `web/` | 唯一响应式状态、控制台/舞台/卡片页、迷你窗、37 个 SCSS partial；`web/` 仅由 `npm run build` 生成 |
| `desktop/`、`installer/`、`tools/build/` | WPF 宿主、Inno Setup、PyInstaller onedir、增量清单与签名发布 |
| `tests/`、`docs/` | 离线门禁（行为快照、架构护栏、真实 HTTP 契约、诊断包、Signing 等）与专题文档 |

依赖方向 `registry → context → confirm → runner → server`；`app/scenarios/*` 只依赖设备/卡片/领域/基础层。模块边界、72 场景规范化快照和 HTTP 路由契约都由测试守住；详细结构、可测性基础和扩展方法见 [架构、质量门禁与可测性基础](docs/topics/architecture-and-quality.md)。

## 质量门禁与常用命令

在仓库根执行（PowerShell 若拦截 `npm.ps1`，用 `npm.cmd`）：

```powershell
python tools/check.py                  # 一键门禁：后端离线单测 + 入口冒烟 + 前端类型检查/单测
python tools/check.py --backend        # 只跑后端门禁
python tools/check.py --web            # 只跑前端门禁（需先在 web-src 执行 npm ci）
python tests/run_offline.py            # 单跑后端离线套件（跳过真机脚本；含架构/快照/HTTP 契约/签名测试）
python main.py --version               # 单跑入口冒烟
cd web-src; npm.cmd run check          # 前端 vue-tsc --noEmit + node --test 单测
cd web-src; npm.cmd run test:e2e       # 浏览器 E2E：用已构建的生产 web/ + 离线 API 替身，默认本机 Edge
cd web-src; npm.cmd run build          # 改前端后重建生产 web/
```

- 本地门禁不连手机、不重启已运行实例、不写 `web/`（`build` 除外）。`tools/check.py` 不含浏览器 E2E。
- GitHub Actions [checks 工作流](.github/workflows/ci.yml) 在 Windows 上先跑同一门禁，再跑浏览器 E2E；[release 工作流](.github/workflows/release.yml) 由版本标签触发签名发布。
- 测试失败先查归属与越界，不放宽架构护栏或删改行为契约换通过。环境相关失败与未执行步骤要在交付中说明。

## 安全底线（改代码前先读）

1. **网络只绑 `127.0.0.1`**。不要改成 `0.0.0.0`，否则同局域网可操控插着的手机。
2. **不要手改 `web/` 构建产物，不要删除/覆盖前端 UI 图片**：`web-src/public/cards/` 与 `web/cards/` 下的设计稿、多语言素材、`*_171.png` 等实拍是产品资产。构建前确认目录不多于 `public`，构建后核对文件数与哈希；实拍在沉浸图库只能追加在素材之后，不能替换设计稿。
3. **不要调小等待时间**：默认 `wait_sec=60`、`DESKTOP_WAIT_SEC=90`、`LOCK_RENDER_SEC=30` 是实机出卡必需。场景运行会改手机系统时间，跑完停在过去是预期行为。
4. **不要打断在用实例**：原有 8765 后端、桌面宿主、Vite 5273 可能正在跑真机场景。验证用独立端口与独立状态目录，验完只清自己的进程树和临时状态。
5. **不要提交或记录凭据**：正式 Windows 发布必须签名；PFX/base64/密码只通过环境变量或 GitHub Actions secrets 提供。未签名本地构建只供内部调试，不当作已签名 Release。诊断包外发前人工检查；离线回放/前端 fixture 只用合成数据。

## 打包与发布

```powershell
python tools/build/build_exe.py                     # 本地 onedir：dist/手机遥控台/
.venv\Scripts\python.exe -m pip install -r requirements-build.txt   # 构建额外依赖（PyInstaller）
python tools/build/release.py --no-publish --sign  # 官方本地产物：后端/桌面宿主/安装包全部 Authenticode 签名并校验
```

正式发布：维护者配置仓库 Actions secrets `PHONE_REMOTE_SIGN_PFX_BASE64`、`PHONE_REMOTE_SIGN_PASSWORD`，版本号与 `CHANGELOG.md` 就绪后推送 `v<版本>` 标签；[release 工作流](.github/workflows/release.yml) 校验标签、跑门禁与 E2E、构建并严格校验签名，先建 GitHub Release 草稿，传齐签名安装包、`phone-remote-update.json`、`SHA256SUMS.txt`、发布说明后再公开。缺凭据、证书不受信任或任一签名/哈希校验失败都会失败关闭。具体环境变量、签名顺序、产物清单与本地冒烟见 [Windows 桌面宿主、打包与发版](docs/topics/desktop-and-release.md)。

## 文档导航

完整索引（含历史调查报告）：[docs/README.md](docs/README.md)。按任务选读：

| 我要做的事 | 先读 |
|---|---|
| 理解后端分层、改门禁用例、看设备回放/能力矩阵/状态账本/诊断包/E2E | [架构、质量门禁与可测性基础](docs/topics/architecture-and-quality.md) |
| 改控制台/卡片素材/抠图/前端构建，排查卡片识别与 adb | [卡片识别、素材与前端构建](docs/topics/cards-and-assets.md) |
| 改桌面壳、打包、发版、更新升级 | [Windows 桌面宿主、打包与发版](docs/topics/desktop-and-release.md) |
| 查安装依赖、adb daemon、文件位置、性能与坑 | [开发参考](docs/topics/development-reference.md) |
| 改界面/轮次/触发语言/新增场景/极速模式/启动 | [界面、触发语言与开发工作流](docs/topics/frontend-and-workflow.md) |
| 日常卡片：[重要日/闹钟/打车点餐](docs/topics/scenarios-daily.md)、[Visha](docs/topics/scenarios-visha.md)、[导航听歌视频](docs/topics/scenarios-lifestyle.md)、[BoomPlay](docs/topics/scenarios-boomplay.md) | 对应场景专题 |
| 出行与位置：[火车](docs/topics/scenarios-trains.md)、[快递/航班](docs/topics/scenarios-courier-and-flight.md)、[航空附属卡](docs/topics/scenarios-aviation-transfer.md)、[卡片变体](docs/topics/scenarios-card-variants.md)、[卫星/报告/位置](docs/topics/scenarios-satellite-and-location.md) | 对应场景专题 |
| 系统与内容：[停电](docs/topics/scenarios-power-outage.md)、[智能路况/异常天气](docs/topics/scenarios-traffic-and-weather.md)、[个人知识库](docs/topics/scenarios-personal-knowledge.md)、[低存储](docs/topics/scenarios-storage-saving.md)、[首页/版本/断网约定](docs/topics/scenarios-platform-behaviors.md) | 对应场景专题 |

## 给维护者与 AI 的一页速查

- **改后端**：先定位所属层与相邻测试；新增场景在 `app/runtime/catalog/` 对应分组数据模块注册（新分组才改 `registry.py` 汇总）。有意改场景数据后审阅差异并 `python -m tests.registry_snapshot --write`；只挪文件不改行为时快照必须不变。详见 [AGENTS.md](AGENTS.md)。
- **改前端**：只改 `web-src/`，纯规则抽到 `web-src/src/lib/` 配 `node --test`；改完 `npm run check` 与 `npm run build`，核对 UI 图片哈希。
- **改发布链**：`tools/build/release.py` 负责签名编排与 GitHub 元数据；`tools/build/signing.py` 只从环境读凭据，严格验证实际落盘签名者与 `Valid` 状态；`tools/build/build_exe.py --sign` 在写 `_manifest.json` 前签后端主程序。
- **提供新证据**：记录版本、命令、时间、端口/状态目录、关键结果与未验证边界；不要把另一会话或旧进程的输出算进本批结果。详细约定与历史调查证据看 [文档中心](docs/README.md)。
