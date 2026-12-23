# 界面、触发语言与开发工作流

## 界面

界面按「场景目录 / 工作台 / 实时画面」三块重做，场景数涨到 30+ 也不会挤：

- **场景目录**：搜索（`/` 或 `Ctrl+K`）、分组筛选、分组折叠（默认全部展开，
  折叠状态记在 `localStorage` 的 `ui.collapsedGroups`）、最近使用；
  窄屏（≤1280px）自动收成抽屉，点顶栏「场景目录」打开。
- **工作台**：选中场景 → 调参数 → 一键运行；运行时显示进度、用时、
  步骤序列和日志，可暂停 / 结束；底部参数条支持一键恢复默认。
- **实时画面**：自动刷新间隔可调，点击画面可放大；运行中显示 LIVE 扫描线；
  设备刚连上时会主动抓一帧，不用干等。
- **主题**：右上角切换「夜航」深色 / 「纸感」浅色，选择会记住。
- **设备胶囊**：顶栏只显示机型（如 `Infinix X6765`），串号放在 tooltip 里；
  接了两台以上时右侧出现机型 chip，**同一个型号插两台会自动补串号后四位**
  （`Infinix X6765 · 0022` / `Infinix X6765 · 4405`），不然两个名字一模一样、
  看着像「识别不到」。传音机上 `ro.product.model` 是占位名 `XYZ`，机型名走
  `ro.product.odm.model` 这条降级链（见 `_MODEL_PROPS`）。chip 只做显示，
  切换主视图在右下角「多机运行」浮层里点。
  设备列表走一次 `host:devices`（`AdbClient.list()`，见 `_ADB_CLIENT`），
  **不逐台 `get_state()`**：以前那写法在插第二台同型号机、transport 重注册的
  半秒里会出现一个已消失的串号，一次 `AdbError` 就把整张表清空，前端只能显示
  「未检测到设备…正在自动重连」。现在不会因为单台异常而变空，offline /
  unauthorized 也能如实看到；状态接口对「刚才还有设备、60 秒内又看不见了」
  的情况回 `transient: true` 与「设备重连中…」软态（不标红、不用重插线）。
- **快捷键**：`/` 或 `Ctrl+K` 搜场景，`↑/↓` 切换场景，`Ctrl+Enter` 运行，
  `Esc` 关闭抽屉 / 大图或清空搜索。
- **动效**：入场错峰、卡片悬浮、步骤盖章；确认/重试在右下角，成功/失败结算也是右下角小提示条，不遮全屏。
- **下拉菜单**：参数里的「下拉选项」是自绘的 listbox（`SelectMenu.vue`），
  不再用浏览器原生 `<select>`——原生的**选项浮层**由浏览器/系统绘制，CSS 够不着，
  永远是白底系统字体。自绘后触发器、浮层、圆角、高亮、hover、Esc 关闭、
  点外面关闭全部跟着主题走（深色「夜航」/ 浅色「纸感」都核对过计算样式）。
- **鼠标指针与悬浮 Dock 安全区**：`styles/_cursor.scss` 是最后加载的光标权威层，
  在 `forced-colors: none` 下所有 Anya 映射都用 `url()` 兜底 + `image-set()` 高分屏，
  并带 `!important` 压住组件更高的选择器优先级（如 `.stage-card-glyph` 的预览必须是
  `zoom-in`，`.tool-btn` 等按钮必须是 Anya `pointer`）；系统高对比度下则整页 `revert`。
  Dock 整条（含按钮与中缝）统一用 `grab/grabbing` 的四向移动图标，拖动时
  根类 `html.dock-dragging` 把全页锁成同一个图标。虽然 `move.ani` 自带的源热点在图案中心，
  网页必须故意把 `grab/grabbing` 的热点写成 `0 0`：与待机 `arrow.png`、确认 `pointer.png`
  的左上角弹出锚点一致。若写 `16 16`，图案会以中心对齐鼠标，视觉上相对待机指针朝左上跳约半张图；
  校正只需改光标锚点，**不要移动 Dock、改尺寸或改点击命中区**。桌面窗口底部有原生 resize 命中带，
  `lib/dockPosition.ts` 的 `dockRoom()` 只在布局上多留 `dockBottomClearance = 18px`
  （默认距底 18px，拖拽/键盘也夹紧；存储的 `0..1` 位置格式不变），不改变拖拽事件与
  `pointer capture`。`dockPosition.test.ts` 锁住安全区和极小视口，`cursorAssets.test.ts`
  锁住资源字节、热点、URL 版本与弹出锚点；E2E 则遍历全部可见元素确认没有原生 `cursor` 漏网，并验证贴底拖动松手后
  仍保留安全距。替换光标图案时必须同步提升 `_cursor.scss` 中该资源的 `?v=N`：
  Chromium/WebView2 会复用同一 URL 已解码的旧光栅位图，只改 PNG 文件、开发预览即使热更新了样式仍会显示旧图案；
  2026-12-23 实测 `grab/grabbing` 换成 `move.ani` 后需升到 `?v=2` 才在开着的桌面预览里生效。
  真正压在 Windows 非客户区上的像素属于宿主边界，需用桌面壳实测，不以浏览器内 mock 代替。

## 触发语言（中文 / 英语 / 阿拉伯语）

每个场景的参数末尾都有一个「触发语言」下拉。**前端把它和「第几次触发」从参数浮层里
搬到了卡片上**（见本节下面的位置表），浮层里只剩真正需要键盘输入的那几项：

| 位置 | 内容 | 哪些卡有 |
| --- | --- | --- |
| 收藏按钮**上方** | 后端标了 `inline: true` 的那个 `select` 参数（如图片省存储卡的 `存储档位`）；没有就退回 `第几次触发 ［第 1 次（当天，默认）］` | 前者按场景声明；后者只有带频控的卡（后端注入 `trigger_no`） |
| 收藏按钮**下方** | `将以「［中文］」的方式触发` | 全部卡（后端恒补 `locale`） |

**上方那一行优先用「场景自己指定」的档位，而不是千篇一律的「第几次触发」。**
卡片参数里写 `"inline": True`（目前只对 `select` 生效），后端就原样下发，
前端 `ScenarioStage.vue` 的 `inlineTopOf(it)` 先找 `inline === true && type === "select"`
的参数，找不到才退回 `trigger_no`。图片省存储卡就是这么把「存储档位」顶上去的：
它的频控在 PhoneMaster 自己的 sp 里（同档 3 天 / 换档 7 天 / noClickCount≥3 时 2 天），
跟「测第几次 → 顺延设备日期」没关系，场景默认 `pm clear PhoneMaster` 已把频控复位，
所以 `app/runtime/registry.py` 在注入之后又把 `trigger_no` 从它的参数表里摘掉了
（`_allowed_params` 仍放行这个键；`auto_retry` 保留 —— 这张卡跑得慢、卡位又常被天气卡
挤掉，要不要自动重试值得让人自己勾）。

两行里的值都是**行内下拉**：语言名/档位名本身就是按钮，点开在 body 里 Teleport 出 listbox
（`中文 / 英语 / 阿拉伯语` 或 `A/B/C`），选中即写进 `state.params`，随运行按钮一起提交。
实现集中在 `web-src/src/actions/params.ts` 的 `INLINE_PARAM_KEYS` / `isInlineParam()`、
`ScenarioStage.vue` 的两个 `.stage-paramline`、以及 `_stage.scss` 里同名的那一段；
`ParamsPop.vue` 按同一份名单（键名 + `inline` 标记）把这两项从浮层里滤掉。

三个选项对应写进系统的语言 tag：

| 选项 | 首选 tag | 实测落到 |
| --- | --- | --- |
| 中文 | `zh-Hans-CN` | `zh-Hans-CN` |
| 英语 | `en-US` | `en-US` |
| 阿拉伯语 | `ar-SA` | `ar-EG`（这台机器没编译 ar-SA） |

选中的语言和手机当前语言不同时，**开跑前会先把系统语言切过去，不需要重启手机**
（只有机器没有 `cmd locale`、退回老路时才会重启一次，约 1~2 分钟）：

```bash
adb shell cmd locale set-device-locale ar-EG     # 2~3 秒后整机界面就换语言
adb shell settings put system system_locales "ar-EG,zh-Hans-CN,en-GB,en-US"
```

`cmd locale set-device-locale` 是 Android 13+ 的 shell 命令，走 LocaleManager 的
服务端接口，当场生效。它会把 `system_locales` 这个**语言列表**砸成单值，所以切完
再把原列表补回去（首选语言排第一）——这步不影响已经生效的界面语言，只是把用户
配的其它语言还原，下次开机也还是这个首选。

两个实机坑：

- **语言 tag 是枚举出来的**，不能凭空写。`cmd locale list-device-locales` 才能
  知道这台机器支持什么：X6766 有 `ar-EG`、**没有 `ar-SA`**（写 `ar-SA` 会直接
  `Error: Invalid locale tag`）。所以代码里有一张同语言候选表，按支持列表挑。
- 极少数机器（Android 12 及更早）没有 `cmd locale`，此时自动退回
  「写 `system_locales` + 整机重启」的老路，逻辑同样保留着。

已经一致就直接跳过，不会白切。切换失败（拔线、超时等）只记一条提示，仍按当前
语言把流程跑完，不会因为语言这一步把整轮废掉。

三套语言下 26 个场景都做过真机全量回归（Infinix X6766 / Android 17）：
阿拉伯语 26/26、英语 26/26 通过。**停电建议的三张卡是这台机器换成 root 版 X6765 之后
新增的第 27~29 个场景，中文 / 英语 / 阿拉伯语下也都逐张真机跑通过。
智能路况是第 30 个场景，mock 路径三语言都通过；real 路径的流程也三语言跑通，
但本版 App 出不了卡（原因见上一节）。**（后续已按需求删除 mock / direct 两条
触发路径，只保留 real 真实链路。）
**个人知识库授权卡片（蓝色底图）是第 31 个场景，中文 / 英语 / 阿拉伯语下
6 个节点日全部真机出卡（见上一节）。**

多语言下踩到并修掉的坑：

- **阿拉伯-印度数字**：`١٦` `٠٩:٤٦` 这类数字不是 ASCII，所有读文本再比数字的地方
  都要先过 `locale_kit.to_ascii_digits()`（日期格、`dumpsys alarm` 的
  `triggerTime`、设置页日期摘要都会变）。
- **RTL 翻转方向**：阿拉伯语下日历左滑是**上一个月**、右滑才是下一个月；
  控件也是镜像的（日历「添加」FAB 跑到左下角，闹钟开关跑到左侧）。
  换月统一走 `scenario_birthday._swipe_month()`，按 `system_locales` 判 RTL 再翻。
- **文案要三语齐全**：`locale_kit.UI_LABELS` 里存着「自动设置时间 / 日期 / 时间 /
  确定 / 弹窗按钮 / 重要日 / 各类型名」等中英阿三套写法；判断「是不是同一个标签」
  时用**包含匹配并取最短文本**——阿拉伯语的「时间」`الوقت` 是「自动设置时间」
  `تعيين الوقت تلقائيًا` 的子串，按控件顺序取第一个会错点自动时间那一行。
- **别靠截图找颜色**：闹钟开关改成按控件树的 `onoff` rid + 同行 `digital_clock`
  文本定位，不再扫橙色像素（RTL 下开关在左边，扫右边一个都找不到）。
- **`uiautomator dump` 会失败**：时钟 App 列表每秒刷倒计时，`dump` 报
  `could not get idle state`；现在 `Device.dump()` 会重试并改走 `--compressed`。

## 新增场景

在 `app/runtime/catalog/` 对应分组模块的 `SCENARIOS` 里加一项，并把该模块加入 `app/runtime/registry.py` 的汇总列表即可；前端会自动出现在目录里，通常不用改
HTML / CSS / JS。除 `id / title / tag / desc / params / specs` 外，可按需加：

| 字段 | 作用 |
|---|---|
| `group` | 左侧目录分组名；不写则按 id 前缀推断 |
| `retryable` | 未触发时是否提供「下月同日重跑」；不写则节日场景 false、其余 true |
| `icon` | 卡片图标键：`cake` / `heart` / `exam` / `ticket` / `pin` / `lantern` / `spark` / `calendar` / `gift` / `star` / `moon` / `wave` / `flame` / `clock` / `car` / `food` / `satellite` / `music` / `road` / `parcel` |

分组会自动分配强调色；搜索、筛选、折叠、键盘切换都对新场景生效。

## 极速模式

旧流程的两个大头是「设置页改时间」和「日历 UI 建重要日」，每次都要多次
`uiautomator dump`（一次约 2.5s），遇到新弹窗还会中断。现在默认走极速路径：

1. **直设系统时间**：设备 shell 有 `SET_TIME` 时执行
   `settings put global auto_time 0` + `cmd alarm set-time <epoch_ms>`，
   实测约 **70ms**；设备不支持时自动回退到原来的设置页滚轮。设置前会先跳到
   前一天再跳回目标日，强制刷新锁屏卡片，避免同日期重复运行时看到旧卡。
2. **fixture 事件复用**：重要日类型存在 CalendarProvider 的
   `extendedproperties`（`ts_cal_event_type`），但系统只允许 sync adapter 写这张表，
   普通 App/shell 写不进去。所以每种类型首次仍走一次原日历 UI 建事件，随后在
   `fixtures.json` 里登记该事件；之后每次只 `content update` 它的
   `title / dtstart`（保留 duration、类型、提醒），不再打开日历。
3. **不启动日历、不校验焦点**：时间直设后再启动日历反而会引入弹窗和等待；
   实测锁屏卡片会自己响应 provider 时间变化。
4. **锁屏先行确认**：唤醒后保持亮屏，先截图锁屏卡片，再让前端确认，
   确认完才解锁（`wm dismiss-keyguard`，几十毫秒），截图/确认时卡片不会被滑走。
5. **等待默认 60 秒**：这台设备必须等 60 秒卡片才会生成，**不要调小**；
   参数范围 5~300 秒，保持默认 60 即可。极速路径省掉的是设置页/日历 UI
   的准备时间，60 秒的卡片生成等待无法省。
6. **重要日提醒不需要选类型**：`important_day`（无类型）首次 seed 时直接填名字，
   跳过类型下拉；fixture 按名称登记，后续同样只更新标题和日期。

首次运行每种卡片类型会走一次原 UI 建 fixture，**这一次是慢的**；登记成功后
后续都走极速更新。`fixtures.json` 按设备串号保存，多设备互不影响。
日历首次 UI 新建入口会优先识别 dateTitle、月/周网格与添加按钮，避免新版月视图
同样存在 btn_more、却没有旧 qv_title 时被误判成详情页并退出桌面。只有确认是
日历子页才按返回；离开日历时重新启动一次，不在桌面连续返回或反复关闭不存在的弹窗。

想一次把全部重要日类型都预置好（每种类型首轮仍会打开一次日历），可运行：

```bash
python tools/seed_important_days.py
```

会依次处理生日、纪念日、考试日、观演日、重要日提醒；已有 fixture 的类型自动跳过。
之后这些类型的卡片设置名字/日期都不再打开日历。

想重置某台设备的 fixture，删掉 `fixtures.json` 对应条目即可；

```bash
python -c "from app.domain import fixtures; fixtures.clear()"
```

会清空所有设备的登记，下次运行重新走 UI 建 fixture。

如果新的极速路径在某个特殊机型/系统上不工作，可设置
`PHONE_REMOTE_LEGACY=1` 临时回到旧的祝福卡片查找/复用流程；策划案卡片则删掉
`fixtures.json` 重新 seed。

## 启动

```
cd phone-remote
python main.py
```

会自动打开浏览器到 <http://127.0.0.1:8765>，点「一键运行」即可。

`python main.py --port 9000` 换端口，`--no-open` 不自动开浏览器，
`--scrcpy <路径>` 手动指定 scrcpy.exe。
若端口已被占用（说明已有一个实例在跑），会提示并直接打开那个地址。
