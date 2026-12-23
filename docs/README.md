# 文档中心

仓库入口见 [根 README](../README.md)，给 AI/维护者的最短工作约定见 [AGENTS.md](../AGENTS.md)。
这里集中放深度资料：`topics/` 是当前维护的技术专题，`docs/` 根目录保留按日期成文的调查/测试记录（历史结论以当时设备、版本为准，不等于当前行为）。

## 当前技术专题（`topics/`）

| 想了解什么 | 文档 |
|---|---|
| 分层架构、单测/快照/HTTP 契约、设备回放、能力矩阵、状态账本、诊断包与浏览器 E2E | [架构、质量门禁与可测性基础](topics/architecture-and-quality.md) |
| 卡片自动识别与入库、素材语言与实拍、抠图去黑边、离线模式、前端构建与 adb daemon | [卡片识别、素材与前端构建](topics/cards-and-assets.md) |
| 生日问候/策划案、重要日、三个闹钟场景、一键打车与一键点餐 | [日常场景](topics/scenarios-daily.md) |
| Visha 2×2 音乐建议、测试环境与真机出卡记录 | [Visha 音乐建议卡片](topics/scenarios-visha.md) |
| 导航/听歌/视频/音乐/听书生活卡片、App 选择与安装、共享规则/能力/频控与踩坑 | [生活卡片](topics/scenarios-lifestyle.md) |
| 火车首次展示/改签、待出行接驳卡片及其短信/时间轴/频控细节 | [火车卡片](topics/scenarios-trains.md) |
| 卫星通话、月度/年度体验报告、跨国/跨城等位置感知卡片 | [卫星通话、体验报告与位置感知卡片](topics/scenarios-satellite-and-location.md) |
| 停电预警、省电提醒、恢复卡片，直投与真实规则前置、取证和出卡判定 | [停电预警、省电与恢复卡片](topics/scenarios-power-outage.md) |
| 快递服务与航班出行提醒（mock / 短信 / 真实链路、卡片像素边界） | [快递与航班提醒卡片](topics/scenarios-courier-and-flight.md) |
| 易安检、行李转盘、接驳建议三张航空附属卡与直投/文案/认卡细节 | [航空三张附属卡](topics/scenarios-aviation-transfer.md) |
| 同 TPK 换 `pageId` 的检票口变更/航班延误变体、流程、字段、实测与采图坑 | [卡片变体](topics/scenarios-card-variants.md) |
| 回桌面首页的判据与重试复位、版本号校验/时区失败、时间管理先断网 | [桌面首页、版本判定与断网约定](topics/scenarios-platform-behaviors.md) |
| BoomPlay 最近音乐卡片的规则、直投与卡面 | [BoomPlay 最近音乐卡片](topics/scenarios-boomplay.md) |
| 智能路况只走真实链路、异常天气 18 种 × 日夜两套 UI 的本机反代 | [智能路况与异常天气卡片](topics/scenarios-traffic-and-weather.md) |
| 个人知识库授权卡片触发、识别与多语言结果 | [个人知识库授权卡片](topics/scenarios-personal-knowledge.md) |
| PhoneMaster 低存储图片/视频卡片闸门、素材水位、频控与实测 | [图片/视频省存储卡片](topics/scenarios-storage-saving.md) |
| 控制台界面、触发语言（中/英/阿）、新增场景步骤、极速模式与启动方式 | [界面、触发语言与开发工作流](topics/frontend-and-workflow.md) |
| C#/.NET + WebView2 桌面宿主、构建产物/冒烟、本地打包、Authenticode 签名与 GitHub Release 工作流 | [Windows 桌面宿主、打包与发版](topics/desktop-and-release.md) |
| 依赖、adb daemon 宿主、文件去向、性能与已知注意事项 | [开发参考](topics/development-reference.md) |

通常先读根 README 的「快速开始 / 质量门禁 / 安全底线」，再按上表跳到具体场景或专题，不需要整篇顺序阅读。

## 专题调查报告与历史记录

| 文档 | 主题 / 时间 |
|---|---|
| [多设备并发改造方案](multi-device-plan.md) | 每设备一个 Session 的多设备并发设计、已知并发坑与进度浮层 |
| [年度/月度总结卡触发失败调查报告](summary_card_investigation.md) | 2026-11-19，X6766 / Android 17；云端开关映射导致 `TpkCardFilter` 销毁卡片 |
| [卡片触发成功率测试报告](card_test_report.md) | 2026-11-16 ~ 17，X6765 / X6878；已通过/失败场景的测试记录快照 |
| [异常天气 ADB 采集记录](abnormal-weather-adb-audit.md) | 2026-11-27，测试版天气 APK、本机 HTTPS 反代、设备时钟与 36 张卡片实采 |
| [节日祝福卡片可复现触发方法](festival_card_repro.md) | 2026-11-19，LK7k；规则 10054→TACS→launcher 链路、日期表与成功率 |

这些历史报告可能包含当时的真实设备标识或测试包信息，仅作调查证据与背景阅读；不要把其中的旧串号、旧版本或一次性实验条件写进样例、自动化夹具或新文档。新增对外资料用合成数据。
