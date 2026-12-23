# 个人知识库授权卡片

## 个人知识库授权卡片（蓝色底图 / 隐私合规）

`personal_knowledge`，分组 `隐私合规`。这是规则 **`rule_id=10061`**
（`assets/rule/AITIPS_KNOWLEDGE_AUTHORIZATION.json`，
`intent_id=transsion.intent.aitips.AITIPS_Knowledge_Authorization`，
TPK `serviceId=66071`）派发的一张**蓝色底图自绘卡片**。

| ability | 类型 | 条件 |
|---|---|---|
| 1 | 解锁 | `EQUAL Boolean "true"`（active ability） |
| 2 | 时间窗 | `RANGE 12_30_00 ~ 23_59_00`，`time_type=DAY` |
| 15 | 总额度 | `EQUAL Int "6"`，**总共最多 6 次** |
| 22 | 日频控 | `EQUAL Int "1"`，每天 1 次 |

### 触发流程（`scenario_personal_knowledge.py`）

1. **DemoHost 云端配置**（不做这步，规则 10061 根本不评估）：缺包时自动从共享目录安装
   DemoHost（包名 `com.example.tpk.client`），再从主页进「调试功能」→ 勾「测试环境」+「感知服务Flag」
   → 点「更新TCSCONFIG」+「触发TCS更新云端数据」。全部按 `resource-id` 点，跨语言通用。
2. **清空原子服务缓存**：ability 15 的 6 次额度是**持久计数**，上一次把 6 个节点日全跑过
   之后就满了，再触发会被频控直接挡掉（logcat 里 10061 完全不评估）。所以每次开跑前
   `dev.clear_atomic_services()`（launcher3 + atomicbrain + atomiccore 一起清）重置额度
   和关闭基准时间；顺序必须在云端配置之前，因为 cloud config 也落在被清的包里。
3. **关闭个人知识库服务**：`设置 / 系统 / 增强服务 / 个人知识库服务`，或直达
   `PersonalKnowledgeActivity`。主开关里的 Switch 节点**不出现在控件树、也不可点**，
   要点整行容器 `toggle_switch` 的中心（RTL 下开关翻到左边，硬编码坐标会点空）。
   开→关会弹确认框，**必须点 `btn_negative`**（不是中文「关闭」文本）才会把
   `atomic_personal_knowledge_state` 从 1 写成 0 并落盘；只点开关不点确认则状态从不落盘。
4. 关闭当天记为 **T0**，把系统时间依次拨到 T0 + N 天的 **12:35**
   （N 只能是 `1 / 4 / 6 / 36 / 72 / 108`，`days` 参数逗号分隔；其它值会被拒绝）。
   实测非节点日 D+2 `blue=0.033` 不出卡，节点日 `blue=0.728` 出卡，门控严格。
5. 每个节点日：息屏 → 亮屏 → 上滑解锁 → 回桌面，智慧建议轮播里出现蓝色底图卡片。

### 判定为什么不能用控件树文字

这张卡是 TPK 自绘 View，**uiautomator 里没有文字**。桌面上同时会有另一张白底
「玩机技巧卡片」（文案「开启个人知识库，让服务更懂你。/ 立即开启」），按文本匹配会认错卡
（用户明确纠正过：白底那张不是要的卡，要的是**蓝色底图**那张）。所以场景用两条独立证据：

- **视觉**：连采最多 8 帧截图，取「智慧建议卡片区 `(611,213,1153,801)` 里蓝色像素占比」
  的最大值，> 0.5 即命中（判据 `b>r+45 & b>g+25 & b>120`）。
  蓝卡常落在轮播非首位（被早安卡挤到 index 3），单帧可能采到白底卡，多帧采样覆盖它。
- **系统日志**：`logcat` 里 `Aitips_AITIPS_Knowledge_Authorization`（athena ≥ 2）且
  `TpkServiceCard onCardTrigger` 含 `Knowledge`（≥ 1）—— 轮播没转到蓝卡那帧时靠它兜底，
  与智能路况卡「判定走 logcat」同源。

任一成立即算出卡。因此 `app/runtime/catalog/` 里这个场景**故意不声明 `card_keywords`**，
自动识别会直接跳过（按已触发处理），由模块自己判定并 `emit` 一条 card 事件。
静态 UI 图取自真机节点日截图的蓝卡本体（按蓝色像素紧框裁切），抠成 512×512
透明圆角 `web-src/public/cards/personal_knowledge.png`，登记在 `cardArt.ts`。

### 实测结果：三语言 × 6 个节点日

| 语言 | 1 | 4 | 6 | 36 | 72 | 108 |
|---|---|---|---|---|---|---|
| 中文 `zh-Hans-CN` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 英语 `en-US` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 阿拉伯语 `ar-EG` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

阿拉伯语（RTL）下 `toggle_switch` 容器中心 `(604,478)` 三语不变，
`btn_negative` 文本变成 `إيقاف التشغيل` 但 rid 不变，所以按 rid + 控件树 bounds 点即可，
不需要为中文/阿语各写一套坐标。
