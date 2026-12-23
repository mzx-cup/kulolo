# 手机遥控台

在电脑网页上点一个按钮，通过 USB 自动操控安卓手机，一键触发各种「重要日卡片」场景。
左侧是场景目录（可搜索 / 筛选 / 折叠），中间调参数并运行，右侧看手机实时画面；
新增场景沿用同一套逻辑，加到 30+ 种也仍有条理。

## 代码结构（2026-12 重构后）

后端按层分包在 `app/` 下；根目录 `main.py` 只保留兼容入口（`python main.py ...` 的行为与旧版一致，实际转给 `app.server.cli()`）。`web/` 仍是构建产物，改前端只改 `web-src/`。

| 路径 | 职责 |
|---|---|
| `main.py` | 薄入口：兼容命令行参数，并把 `--card-art-worker` 转给 `app/cards/card_art_worker.py` |
| `app/server.py` | HTTP 服务（只绑 `127.0.0.1`）、路由、静态资源、启动/自动开浏览器 |
| `app/runtime/registry.py` | 场景注册表 `SCENARIOS`、参数定义与场景工厂 |
| `app/runtime/context.py` | 会话/事件状态、设备发现与型号缓存（原 state + devices） |
| `app/runtime/confirm.py` | 确认入库与抠图派发（`_confirm_impl` 等） |
| `app/runtime/runner.py` | 场景执行调度、取消/重试、事件留档（`_run_scenario` 等） |
| `app/devices/` | `phone_ctl`、`fast_clock`、`locale_switch`、`sms_mock`、`apk_share`、`brain_packages`、`brain_mmkv`、`transfer_apps` |
| `app/cards/` | `card_inject`、`card_probe`、`card_gallery`、`card_thumbs`、`card_art_worker`、`freq_control` |
| `app/domain/` | `train_routes`、`train_quota`、`flight_routes`、`flight_state`、`kplc_api`、`kplc_site`、`tce_county`、`trip_environment`、`fixtures`、`run_history`、`locale_kit` |
| `app/infra/` | `runtime_paths`、`app_log`、`app_version`、`ffmpeg_tool`、`updater`、`github_update` |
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
```

以上只是本地可读测试，不连接手机、不重启已运行实例、不修改 `web/`。GitHub Actions 的 `checks` 工作流（`.github/workflows/ci.yml`）在 Windows 上用同一入口做推送/PR 检查。

模块间依赖方向：`registry → context → confirm → runner → server`，`app/scenarios/*` 只依赖设备/卡片/领域/基础层，不反向导入运行时或入口。

**模块边界由测试守住**：`tests/test_architecture.py` 用 AST 检查 `app/` 的导入——叶子包不得导入 `app.runtime`/`app.server`，runtime 各层只能向下依赖，所有包的 `__init__.py` 不写 import。修改代码时若触发失败，优先调整归属而不是放宽检查。

**给 AI 代理改代码**：项目约定见 `AGENTS.md`；改完至少跑 `python tools/check.py` 对应一侧。与视图无关的规则（例如舞台滚轮策略）抽到 `web-src/src/lib/` 的纯函数里，并用 `web-src/tests/*.test.ts` 的 `node --test` 用例覆盖，便于定位回归。现有前端用例还锁住两类产品资产规则：`cardArt.test.ts` 检查静态卡片引用、各语言/版本顺序与回退，`cardGallery.test.ts` 用真实 `zoomGallery` 状态验证「实拍只追加在素材末尾、不替换设计稿」。


**卡片自动识别 + 自动归位**

场景跑完不再弹「卡片出来了吗」让人点确认，改由后端自动判定（`app/cards/card_probe.py`）：

1. 先看锁屏上的系统 UI 原子卡片（`com.android.systemui:id/atomic_title`）；
2. 回桌面首页，在「智慧建议」小部件里**竖滑轮播**一屏一屏翻（横滑会翻桌面分页，
   所以只能竖滑；实测一轮 4 张，翻满一圈自动收工），拿场景登记的
   `card_keywords` 去比控件树文案；
3. 命中就截图，裁成卡片本身（不是整屏），按场景 id 存进卡片库
   （`app/cards/card_gallery.py`，落在 `%APPDATA%\phone-remote\cards`）；
4. 前端左侧目录卡片显示缩略图、「卡片实拍」面板显示大图，`/api/cards` 提供索引，
   `/api/cards/<场景id>.png` 提供图片。实拍图优先于设计稿，都没有就退回 SVG 图标。

识别关键词写在 `app/runtime/registry.py` 的 `SCENARIOS[*]["card_keywords"]`。带随机名字的卡片
（如考试祝福「今天是Bday110871」）可以写成回调 `lambda r: (...)`，场景跑到一半把
名字塞进 `r.card_hint` 即可。没写关键词的场景跳过识别、按「已触发」放行。

**抠图工具**：`python tools/make_card_art.py`。把 `资源/图片资源/_incoming/` 里的
卡片截图（四周带桌面壁纸 / 黑边）抠成透明圆角 PNG，输出到
`web-src/public/cards/`。原理是用 top-hat 提取卡片自带的亮色描边 → 量外接框和
圆角半径 → 按几何重画 alpha，不靠颜色阈值猜（卡片浅绿渐变和灰壁纸的 RGB 距离
只有 ~32，任何容差都会同时漏进卡片和漏出背景）。

**不出卡也能抠图（离线模式）**：手上只有一张整屏截图时，量出卡片本体的紧框
直接对文件跑，全程不连手机、不跑场景：

```bash
python tools/make_card_art.py --src "C:\\path\\lock.png" --box 45,912,1162,1152 --out show_day_ar
```

`--box` 是 `left,top,right,bottom`（卡片本体的屏幕像素框，不含周围壁纸）。
产物写进 `web-src/public/cards/<out>.png`，和真机采集那一路（`cutout_png(png, box=hit.box)`）
完全同一套渲染代码。**整屏截图必须给 `--box`**：不给就只能靠 top-hat 认描边，
而整屏图里还有状态栏、时钟、别的卡片，认不出轮廓会退化成「整屏缩成一张方图」。

**抠完必须去黑边（defringe）**：真机截图常常贴在**黑底**上（深色主题 / 锁屏 / 截图边），
卡片最外那一圈像素的 RGB 会被黑底污染，而它们的 alpha 仍是 255 —— 按几何重画 alpha
只改透明度、不碰 RGB，于是卡片圆弧外缘留一圈黑描边。
`make_card_art.defringe_rgba(art, band=2)` 把 `alpha >= 250` 的区域按 8 邻域腐蚀
`band` 次得到「干净核心区」，核心区外的 RGB 用**由外向内最近邻逐圈填充**覆盖，
**alpha 一个像素都不动**（不改轮廓、不缩边、不糊字；band=2 保住卡片自带的 1~2px 亮描边）。
两个渲染入口 `cutout_rgb()` 里的 `render()` 末尾和 `_render_boxed()` 末尾都已接上，
真机采集和离线模式两条路都会自动过一遍。

注意它只管「边被污染」，管不到「框本身就大了一圈」：裁切框把壁纸裁进来时，那些壁纸像素
是不透明的，defringe 按 alpha 腐蚀根本碰不到。这种要先 color-key（卡片本体是暖色，
判据约 `R > B + 12 且 R > 80`）从四条边洪泛判出真实卡片形状 → crop 紧框 → 居中补正方
→ 过 `_render_boxed` + `defringe_rgba`。春节那张卡片库实拍就是这么救回来的
（原图左右各带进 ~18px、底部 ~50px 蓝色壁纸）。

这批「壁纸已经烤进不透明像素」的**已落盘**实拍图（卡片库里的老图）已经固化，救不回来就得整块重抠：
`python tools/repair_card_shot.py <卡片库文件名...|--all>` 会按色键（`B - R >= 22`，蓝灰壁纸）
+ 只保留与四边连通的连通域剔掉外圈壁纸，取最大剩余连通域量紧框，补顶部截断、最近邻填色、
重画圆角后覆盖写回 512×512。原图先备份成 `*.png.bak`，重复跑自动跳过（避免二次重采样更糊），
`--force` 才重来；`--dry` 只报告。省存储两卡就是这么修的（bbox 均为 `(17,0,494,463)`）。

**多语言卡片素材**：一键打车 / 一键点餐都备了中 / 英 / 阿三张
`512×512` 透明圆角图，命名 `<场景id>_<语言>.png`（`one_tap_taxi_zh|en|ar.png`、
`one_tap_food_zh|en|ar.png`）；火车出发提醒 `train_first_show` 目前是中 / 英两张
（`train_first_show_zh|en.png`），火车改签 `train_change` 只有中文。`cardArt.ts` 里用 `LANG_ART` 存成「一个场景一组图」：
- **场景中心缩略图固定用中文那张**（组内第一张），不走实拍图 —— 实拍图会随
  「上次跑场景时手机是什么语言」跳变，而产品要求缩略图恒定中文。
- **缩略图走服务端派生的小图**（`/api/cards/<id>.png?w=96`、静态素材是
  `/cards/<name>.png?w=96`）：卡片原图是 512×512 设计稿（200~400KB）或 1080×2364
  的整屏实拍（单张最大 2.2MB），而缩略图只有 30~62px。`card_thumbs.py` 按宽度
  现场缩成 WebP（96 档约 2KB、192 档约 4KB），结果落盘缓存到状态目录 `thumbs/`，
  缓存名带源文件 mtime+size 指纹，源图重跑覆盖后自动换名。响应带
  `immutable` 强缓存，滚动来回不再重复下载；灯箱要原图就别带 `?w=`。
- **点缩略图展开的沉浸页（CardZoom 灯箱）一次陈列三张**，按中 → 英 → 阿顺序，
  每张带语言角标；阿语那张的角标走 RTL。
- **真机实拍只追加、不替换**：跑完场景自动入库的那张实拍图（`shotOf()`）在灯箱里
  固定排在所有素材之后，多一格「真机实拍」（虚线描边、角标更暗）。单图卡（没有
  `LANG_ART` 的）也是「素材图 + 真机实拍」两张并列。**不要改成实拍优先**——以前
  `artFor()` 对单图卡走实拍优先，跑一遍英语缩略图和舞台卡就整张变成英语，用户看到
  的就是「沉浸页的 UI 图被替换了」。要按语言陈列就补 `LANG_ART` 的 `_en` / `_ar` 素材。
- **例外：省存储两卡（`storage_saving_img` / `storage_saving_video`）走 `SHOT_ONLY`**
  （`cards.ts`）：有实拍时灯箱**只陈列实拍那一格**，不垫示意素材图，副标题写
  「真机实拍 · 桌面/锁屏识别」。这两张卡的素材图是照着真机卡复刻的示意图，用户明确
  要求沉浸页只看到真机实拍。只有这两个 id 在集合里，别把别的卡加进去。
- `cardLangArts()` 返回的是 `LANG_ART` 里的**同一个数组**，要往里追加必须先 `[...arr]`
  拷一份，否则会污染模块级常量。
- 火车出发提醒 / 火车改签也从 `ART` 迁到了 `LANG_ART`：`train_first_show` 有中 / 英两张
  （英文版是真机跑英语那次自动入库的实拍，站名仍是中文——短信里本来就是中文站名）；
  `train_change` 目前只有中文一条（没跑过英文版就不硬编假图）。
- 入库记录现在带 `lang` 字段：`app/runtime/confirm.py` 的 `_confirm_impl` 用
  `locale_kit.locale_family(locale_switch.read_locale(dev))` 读当前系统语言传给
  `card_gallery.record(..., lang=...)`，`/api/cards` 里能看到 `lang: "zh" | "en" | "ar"`；
  老记录没有这个字段（空串不写）。
- 阿语文案的卡图必须真机切语言抓（`cmd locale set-device-locale ar-EG`），
  抓完记得把 `system_locales` 还回多语言列表；WinRT OCR 认不了阿语，
  校验以 `uiautomator dump` 的文本为准。

**批量采集重要日卡片**：`python tools/collect_important_days.py`（也可指定单个 id）。
串行触发「重要日卡片」分组的场景，每张真机卡片自动识别 + 裁切 + 抠图后按场景 id
存进卡片库，前端目录缩略图与「卡片实拍」面板会自动出现。`--status` 只看现状。

其中 **纪念日策划案卡片（anniversary）在 NOTE 系列机型上不支持**（实测轮播翻一圈
都不出卡），`app/runtime/registry.py` 里给它标了 `unsupported_note = "NOTE 系列手机不支持"`：
前端目录打标、运行按钮禁用，采集脚本也跳过它。

和它相对的是 `wip_note`（「未完成」）：一个功能本身还没做出来时用这个字段，
前端同样打标 + 禁用运行，但措辞是「未完成」、小标是中性灰虚线而不是报错色，
也不跟机型挂钩（不需要按 `/api/status` 的 `modelInfo` 实时置灰）。视频省存储卡
曾经用它占位，2026-12-02 实测能出卡后已经去掉，目前没有场景在用。

**纪念日类卡片等待时长**：`desktop_wait_sec > 0` 的二次触发流程（纪念日动效卡等）
原本「回桌面等 60s + 亮屏等 8s」不够，卡片还没渲染完就截了图。现改为
`DESKTOP_WAIT_SEC = 90` / `LOCK_RENDER_SEC = 30`（`scenario_birthday.py` 顶部常量），
`app/runtime/registry.py` 里两个纪念日场景的 `hidden.desktop_wait_sec` 也同步改成 90。
**不要调小** —— 这台 X6766 上等不够就是不出卡。

**输入法自动纠正兜底**：日历输入框常把 ASCII 名字纠成中文（实测
`Bday111760` → `B答应111760`），旧逻辑按 title 精确匹配找不到刚建的事件就整轮报错。
现在 `scenario_greeting._run_fast()` 在建事件前记下 `newest_event_id()`，
找不到就取 id 更大的最新那条事件（`_locate_after_seed()`），不再依赖标题文本。

**锁屏卡片取证**：重要日卡片是锁屏卡片，解锁后就没了。
`Runner.note_lockscreen(dev)` 在 `r.shot("锁屏卡片")` 那一刻把控件树文案和区域
存进 `r.lock_texts` / `r.lock_box`；`_confirm_fn` 先拿关键词比这份快照，命中就
从事件流里取当时那张锁屏截图（`_last_lockscreen_shot()`）裁切 + 抠图，
不会等回到桌面再补截（那时只剩桌面了）。

**构建前端**：`cd web-src && npm run build`（产物直接写进 `web/`）。
Vite 需要 esbuild 起子进程，若在某些受限环境里报 `spawn EPERM`，用
`npm run build` 并给该命令一次完整权限即可。

⚠️ 另有一种更隐蔽的失败：打包末尾报
`[vite:esbuild-transpile] remove <TEMP>\esbuild-xxxx: Access is denied.`。
这不是权限不够，而是 esbuild 收尾时删不掉自己在 `%TEMP%` 下的临时文件
（本机的 `C:\dsh_tmp`、`%LOCALAPPDATA%\Temp` 都复现过）。绕法是**把
TMP/TEMP 指到项目内的目录再构建**（该目录已进 .gitignore）：

```powershell
$env:TMP="D:\代码\phone-remote\web-src\.vitetmp"; $env:TEMP=$env:TMP
node node_modules\vite\bin\vite.js build
```

注意 `vite.config.ts` 里是 `emptyOutDir: true`，每次构建都会清空 `web/`；
`web/cards/*.png` 这类静态素材只在 `web-src/public/cards/` 里维护，构建时自动拷回。

**adb daemon 日志目录**：内置 adb 36.0.0 起 daemon 时必定写 `<TEMP>\adb.log`。
某些机器上这个路径对 detached daemon 不可写，会报
`cannot open adb.log: Permission denied` 然后所有 adb 命令都连不上、设备「凭空消失」。
`app/runtime/context.py` 的 `_adb_devs()` 会在 `start-server` 真的失败时换到应用目录旁的
`_adb_tmp/`（见 `runtime_paths.adb_temp_dir()`）再试一次。注意不能用「Python 能不能
写 adb.log」来判断，实测 Python 能写但 adb 仍失败，必须看 start-server 的返回码。

**生日祝福卡片**（greeting）

1. 首次运行在「今天 + 1」建一个 fixture 测试事件（走一次日历 UI）
2. 之后只更新 fixture 的姓名/日期，不打开日历
3. 直接设置系统时间到生日当天，息屏等待、亮屏、截图锁屏卡片

**生日策划案卡片**（birthday）

1. 首次运行在「今天 + N 天」建一个 fixture「重要日 · 生日」事件
2. 之后只更新 fixture 的姓名/日期，不打开日历
3. 直接设置系统时间到生日前 3 天，息屏、亮屏
4. 锁屏出现「xx·生日 · 3 天后」策划案卡片

**起床闹钟延迟卡片**（wake_alarm_delay · 时间管理）

1. 预热（参数「刷机预热」）**默认 0 = 跳过**：日常已用过的设备不需要再刷机预热，
   23:33 窗口内做一次息屏/亮屏/解锁转换就够（LK7k 实测 **3/3 = 100%**，每轮省 10 分钟）。
   只有刷机后首次才需要「系统时间调到周三 22:00、保持亮屏 10 分钟」生成使用/窗口数据
   —— 把参数改成 10~30 分钟即回到 QA 原配方（10/10）
2. 通过系统 `SET_ALARM` intent 直接创建并启用每天 04:01 的闹钟（不打开时钟 App）
3. 系统时间调到周三 23:33，先**做一次息屏/亮屏/解锁转换**（产生 screen_status
   感知记录），再**保持解锁亮屏活跃**（每 20 秒唤醒防息屏）到 23:40:30
   ——规则按 [23:30,23:40) 窗口桶的 screen/screenLock 感知记录判定
   （SleepLateMatchHelper `isCurrentWindowUnlockScreenActive` / StayUpUtils
   `isUnlockScreenActive`）；**窗口内必须发生过真实屏幕转换**：全程亮屏零转换时
   窗口桶没有 screen/screenLock 记录，恒 duration=0 endState=false 不出卡
   （旧配方「23:39 息屏等 60 秒」有记录但窗口末态 locked，同样不出卡）
4. 23:40:30 截图确认卡片（桌面智慧建议轮播；没有再展开通知栏确认一次）

> 闹钟会留在手机里，如不再需要请在时钟 App 里关闭；反复测试可能累积同一时间的
> 闹钟，请定期清理。

**预热 0 分钟（新默认值）实测（LK7k，2026-11-22）**：连跑 3 轮 **3/3 = 100%**，
> 每轮约 8.5 分钟（含 450s 活跃保持），三张卡都确认在桌面命中、无重试。与预热 10 分钟
> 的 10/10 等效 —— 预热只是「刷机后首次」建窗口数据用，日常设备可以省掉。

**真实链路触发成功率实测（X6766，2026-11）**：新日期 **10/10 = 100%**，达成
> 90% 目标。完整配方（mode c）批量验证：12 次真实触发 10 次出卡；2 次未出卡
> 均为「当日配额已被占用」——rule 20002 有每日一次频控（`BusinessDayCountAbility`
> key=YYYY-MM-DD-20002，maxCount=1，offsetHours=-5），当日已成功出过一次卡后
> 规则直接短路（`isRuleMatch AND not match:sb=2,49`），连 intentMatch 都不进，
> 属频控设计而非触发失败（其中 2026-12-16 的配额被此前的验证轮消耗，12-09 的
> 消耗者在更早的实验里、日志已失）。出卡证据：`isCurrentWindowUnlockScreenActive:
> duration=398650 endState=true` → `isUnlockScreenActive: windowActive=true` →
> 23:41:15 `RuleFrequencyControl … AITIPS_Wakeup_alarm_delay action=show`。

**Mock 触发（三张时间管理卡片通用）**

三个时间管理场景的参数列表第一项都是「触发方式」，可选：

| 选项 | 行为 |
| --- | --- |
| 真实触发（改时间 + 建闹钟） | 上面各节描述的完整流程，会真的改系统时间、建闹钟、息屏等待 |
| Mock 触发（TransAtomicBrain 一键出卡） | 装测试 App → 点对应的 mock 按钮 → 回桌面即出卡，**不改系统时间、不建闹钟、不息屏等待** |

Mock 触发对应关系：

| 场景 | Mock 按钮 | 卡片 |
| --- | --- | --- |
| 起床闹钟延迟 `wake_alarm_delay` | MOCK 睡得有点晚卡 | 睡得有点晚 / 要将 07:30 的闹钟延后吗？ |
| 提前打开提示 `alarm_early_prompt` | MOCK 工作日开闹卡 | 明天是工作日 / 要开启明天的闹钟吗？ |
| 提前关闭提示 `alarm_early_close` | MOCK 休息日关闹卡 | 明天休息日 / 要关闭明天的闹钟吗？ |

Mock 触发流程（`scenario_atomic_mock.py`）：

1. 由 brain_packages.py 检查当前包的规则、调试入口及按钮。三张闹钟 Mock 卡、
   停电省电、停电恢复、智能路况共用这个入口。已安装包满足要求时直接复用。
   否则在共享 apk 目录按清单包名筛选，从最近修改的文件开始检查。支持改名和同版本换包。
   安装采用 adb install -r -t -d，允许系统接受的测试包降级，保留数据，不自动卸载。
2. `am start -n com.transsion.atomicbrain/.debug.Test` 打开调试页
3. 按 resource-id 点击对应 mock 按钮（`btn_mock_early_wakeup_alarm_delay` /
   `btn_mock_early_alarm_open` / `btn_mock_early_alarm_dismissal`）
4. 唤醒 → 上滑解锁 → 回桌面，等待并截图确认卡片（最多 30 秒）

> 注意：点完 mock 后调试 App 仍在前台，且屏幕常常已经熄灭或上锁；直接按 HOME
> 只会落到通知栏黑图。脚本内部已按「唤醒 → 上滑解锁 → HOME」的顺序处理。
> 也可以命令行直接跑：`python scenario_atomic_mock.py delay|open|close`。

**提前打开提示卡片**（alarm_early_prompt · 时间管理）

1. 创建每天 **04:05** 闹钟，然后在时钟 App 列表里把每日闹钟**关闭**（保留闹钟行）
2. 系统时间调到周日 **19:09**
3. 先**息屏等待 60 秒**，再亮屏解锁并**保持亮屏等待 60 秒**
4. 之后桌面「智慧建议」出现
   「明天是工作日 / 要开启明天的闹钟吗？」
5. 截图 → 前端确认

> 智慧建议是轮播/按天触发的：第一次最容易看到这张卡，重复跑同一天可能轮播到
> 「17 XOS」「Folax」等其他建议；测试多次时建议清理时钟 App 里多余的 04:05 闹钟。

**提前关闭提示卡片**（alarm_early_close · 时间管理）

1. 创建每天 **04:05** 闹钟，并保持每日闹钟**开启**
2. 系统时间调到周五 **19:09**
3. 先**息屏等待 60 秒**，再亮屏解锁并**保持亮屏等待 60 秒**
4. 之后桌面「智慧建议」出现
   「明天是休息日 / 要关闭明天的闹钟吗？」
5. 截图 → 前端确认

**一键打车卡片**（one_tap_taxi · 生活服务卡片）

1. 触发前检查 **Yango**（`com.yandex.yango`）是否已安装
   - 已安装：直接继续
   - 未安装：从网络共享直接装
     `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\yango_full.apk`
     （329467629 字节，普通 APK）→ `adb install -r -t -d <路径>`
2. **先把 mock 国家码设成 `PK`**：TAXI 规则（10011）不靠 ability 29，但
   ability 9 `AppSuggestAbility` 的 extra.limit 给 `com.yandex.yango` 写死了
   `country=["PK"]` 且没有 `allow_all_country`；X6878 出厂 OOBE 国家是 `NG`，
   不设的话事件发出去也会被
   `AppSuggestAbility: isAbilityMatch:match=false ... country=NG` 直接拒掉，
   等多久都不会出卡（`logcat` 搜 `TAB.AppSuggestAbility` / `not match:sb=9, ruleId=10011`）。
   场景会自动用厂商调试页写 `et_mock_country=PK` 并重启 brain；**已经是 PK 就跳过**。
   点餐（TAKEOUT 10010）的 ability 9 里 foodpanda 没有 country 条目，不需要改。
   **同时确保规则总开关开着**：`settings get global atomic_switch_item_one_click_taxi`
   必须是 `1`。被关成 `0` 时 brain 的 `RuleSetting` 会直接
   `isRuleSkip:ruleId=10011 ... value=0` 把整条规则跳过（连能力判定都不做，
   日志里没有 `not match` 也查不到卡在哪）。场景每轮发事件前会读一次、
   不是 1 就 `settings put global ... 1` 并复核（`pm clear` 不会重置它）。
   点餐对应的是 `atomic_switch_item_one_click_order`（未写入时默认算开）。
3. 任何时间发送 `AppSuggestEvent`，`app_list=["com.yandex.yango"]`
4. **发完立刻回桌面**，在智慧建议小部件里**实时轮询**有没有出卡
   （参数「实时检查」，默认 10 秒）。窗口内一出现就收工，不干等满。
   卡片文案三语都认：
   - 中文 `出行时间` / `差不多该出发了`
   - 英文 `Ride Hailing` / `Time to get a ride`
   - 阿拉伯语 `طلب سيارة أجرة` / `حان وقت الحصول على رحلة`
5. **10 秒内没出卡**：清空 `launcher3` / `atomicbrain` / `atomiccore`
   三个包的数据（`pm clear`），等桌面重建后**按原步骤整轮重试一次**
   （回桌面亮屏 → 再发一次 `AppSuggestEvent` → 再实时检查 10 秒）。
   两轮都不出卡才判失败，提示检查 App 登录、系统时间与网络。
   第 2 轮清缓存不会动 mock 国家码（`com.example.tpk.client` 不在清理列表里）。
6. 桌面出现一键打车卡片 → 截图确认

**一键点餐卡片**（one_tap_food · 生活服务卡片）

1. 触发前检查 **foodpanda**（`com.global.foodpanda.android`）是否已安装
   - 已安装：直接继续
   - 未安装：从网络共享装
     `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\foodpanda.apk`
     （129913559 字节）。**这个文件是 XAPK**：内含 `manifest.json` +
     base `com.global.foodpanda.android.apk` + 19 个 `config.*.apk` 分包，
     **没有 AndroidManifest.xml**，所以 `adb install` 必然报
     `INSTALL_PARSE_FAILED_UNEXPECTED_EXCEPTION: ... AndroidManifest.xml`。
     脚本检测到 `manifest.json` 会自动解包到临时目录，按 base → ABI → 密度 →
     语言 的顺序，用 `adb install-multiple -r -t -d <20 个 apk>` 一次装完，装完删临时目录。
2. 午餐 **10:45~13:00**、晚餐 **17:00~19:00** 才会出现；场景会先把系统时间设到参数
   指定的窗口内时间
3. 发送 `AppSuggestEvent`，`app_list=["com.global.foodpanda.android"]`
4. **发完立刻回桌面**实时轮询（默认 10 秒），卡片文案三语都认：
   - 中文 `点餐时间` / `挑份喜欢的，准时开饭`
   - 英文 `Food Ordering` / `Time to grab a bite`
   - 阿拉伯语 `طلب الطعام` / `حان وقت تناول لقمة`
5. **10 秒内没出卡**：同样清缓存（`launcher3` / `atomicbrain` /
   `atomiccore`）后按原步骤整轮重试一次；两轮都不出才判失败。
6. 桌面出现一键点餐卡片 → 截图确认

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

### 生活卡片（导航 / 听歌 / 视频 / 音乐 / 听书）

这七张卡在分组 **`生活`** 下，共用 `scenario_life_card.py` 一套实现，差异全在
模块顶部的 `CARDS` 字面量里（包名、规则号、时长门槛、时间窗、是否需要耳机）。

| 场景 id | 卡片 | 规则 | 前置条件 |
| --- | --- | --- | --- |
| `navi_amap_widget` | 高德通勤卡（查路线 / 回家 / 去公司） | 10057 | 高德已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `navi_tencent_widget` | 腾讯通勤卡（回家 / 设置家 / 去公司 / 设置公司） | 10062 | 腾讯地图已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `navi_baidu_widget` | 百度通勤卡（现在打车 / 回家 / 去公司） | 10059 | 百度地图已装 + 工作日 + 07-10 或 17-19 + 前台满 30 分钟 |
| `qqmusic_played_widget` | 我喜欢（真机文案「喜欢」） | 10044 / 10023 | QQ 音乐已装、前台满 30 分钟且未在播放；带耳机时检查常用记录 |
| `video_recent_widget` | 为你推荐 / 精彩视频 | 10102 | 白名单视频 App 之一 + 没在放视频 + 10:00~22:00 + 当天 ≤ 2 次 + 距上次出卡 ≥ 2 小时 |
| `music_recent_widget` | 为你推荐 / 专属音乐 | 10043 / 10042 | 白名单音乐 App 之一、未在播放音频、10:00–22:00、当天 ≤ 2 次、距上次出卡 ≥ 2 小时 |
| `ximalaya_audiobook_widget` | 最近订阅 / 暂无已订阅的专辑 / 发现专辑 | 10056 | 喜马拉雅已装 + 前台满 30 分钟 |

通勤三卡（2026-12-03 更新）：高德 10057、腾讯 10062、百度 10059 的当前固件预置规则均为
能力 21 `2 HOUR`、能力 22 `2`（每日最多两次），另要求近 7 天前台累计超过 30 分钟。
X6765 三条真实规则日志均已输出 `value=2 count=0` 和 `value=2 type=HOUR`，之后卡在能力 26、usage=0；
按用户要求不额外等待 90 分钟积累时长，也不以强制出卡或修改计数验证频控。
自动化按 PD 独立限制周一至周五 `[07:00,10:00)`、`[17:00,19:00)`，投递前（含服务预热后的重试）再次复核设备时间。
冷却结束若落在窗口外，只向前寻找下一个有效窗口；满额后跳下个工作日，周五满额跳到周一。
修复旧代码把 11:xx 冷却结束时间拨回当天 07:30、以及冷却结束落到周末的问题。
三张通勤卡各自核验宿主包名，避免“回家 / 去公司”等共用文案导致认错地图；窗口外残留卡不判成功。
不清缓存、不重置计数、不用框架通用跳日；模块内部依据本轮能力 21/22 证据处理，避免重复顺延。
X6765 已完成 9 组仅调时间的补救路径回放：上午冷却结束移到当天 17:00、周五晚冷却移到周一 07:00、
周五满额移到周一 08:00。回放未投递推荐事件、未制造真实满额状态，测试后恢复测试开始时的设备时间。
这验证的是调度逻辑；真实“第三次展示被拒绝”未验证。ROM 自行在周末出卡仍是端侧缺陷，工具不修改固件规则。

喜马拉雅听书卡（2026-12-03 X6765 真机验证）：预置 `AITIPS_XIMALAYA_AUDIOBOOK.json`
规则 10056 的能力 21 为 **2 HOUR**，能力 22 为 **每天最多 2 次**；能力 26 为近 7 天前台累计超过 30 分钟。
先观察当前智慧建议，有卡直接入库，不再设到 12:00 或重投事件。没有卡时保持当前时间评规则，
只有明确的能力 21 拦截才顺延到上次出卡 + 2 小时并留 2 分钟余量；能力 22 且本轮计数满额才顺延一天。
补救后先重新观察卡片，避免时间变化已触发出卡却继续投递；不重启桌面、不清缓存、不重置计数。
取消框架层的日期选择与通用重试，避免模块已顺延后框架再次跳时；未识别时同样不自动校时回拨，
保留异步卡片的有效时间，可在设备面板手动恢复自动校时。
本次一键运行实际走完能力 21 → 能力 22 → 下一天出卡，`confirmed_ok=true`。
再次运行（含旧页面 `trigger_no=3` 残留）识别 `existing_card=true`，未调时间或投递事件。
沉浸页保留未登录/空订阅卡，并新增已登录订阅《都市狂枭》的真实封面卡 `ximalaya_audiobook_subscribed_zh.png`。

**视频卡和音乐卡的包名可以让用户自己选**（抽屉里的「用哪个 App」参数，键名 `pkg`）。
留空 = 自动，按 `CARDS[key]["prefer"]` 的顺序挑：优先用**已装的**第一个；都没装
就按同样顺序去盘上**找包装**（装上了就用它，见下一节）；盘上也找不到才退回写死的
`app`。音乐卡顺序是 网易云 → 酷狗 → 酷我 → YouTube Music，视频卡是抖音 → B站 →
快手 → 腾讯视频 → 爱奇艺 → 优酷。

⚠️ 兜底那一跳必须说话。`prefer` 里一个都没装、盘上也没有它们的包时，代码会退回
`info["app"]`（YouTube 系），这时一定要打一行：
`优先用的 com.netease… / com.kugou… / com.kuwo… 一个都没装，盘上也没有它们的安装包 —— 只能退回已装的 com.google.android.apps.youtube.music。`
否则用户看到卡片跳 YouTube，只会以为选包逻辑没生效，又回到「我明明装了网易云」这个报障上。
（测试机 `ASALE3741B000022` 就是这样：`pm list packages` 里没有 `com.netease.cloudmusic`，
共享盘 `apk/` 里也没有网易云的包 —— 13 个可识别包里只有 QQ 音乐、喜马拉雅等，所以它必然
退回 YouTube Music。这不是 bug，是环境缺包。）

⚠️ 「盘上有包就装」必须排在「退回兜底的 YouTube」**之前**。旧实现是"prefer 里一个
已装的都没有，就直接用兜底 App"，而 YouTube 系列在国内机器上恰好装着，结果用户
在表单里选了网易云、卡片点开还是跳 YouTube —— 这正是被报障的那个现象。

这一层是修一个真实事故：原来两张卡都写死 `app`（YouTube Music / YouTube）并且
"`_pkg_installed` 命中就直接 `return`"，`alt_apps` 只有在主包**没装**时才会被遍历。
国内机器上 YouTube 系列往往装着但打不开（没网 / 没登录），于是白名单里用户真正
在用的 App 一次都选不到，卡片推荐的是一个点不开的 App。现在 `_ensure_installed()`
先看用户显式选的 `pkg`，再走 `prefer`，最后才退回写死的 `app`。

⚠️ **`prefer` 和 `alt_apps` 的分工不能混，混了会装错包。**
- `prefer` = 「这张卡希望跳哪个 App」，**只有它**能触发「盘上有包就装」。
- `alt_apps` = 「主包没装时的退路」，**只在包已经装着时复用**，绝不触发下载安装。

曾经把两者拼成一个 `cands` 列表去扫描共享盘，副作用是：高德通勤卡（`navi`，
`prefer` 为空）`alt_apps` 写了百度/腾讯，于是点「高德通勤」会去装**百度地图**，
再用 `com.baidu.BaiduMap` 发 `AppSuggestEvent`。但 10057 的 ability 9 白名单
（`extra.app_rank=10`）**只有 `com.autonavi.minimap`**，百度/腾讯各有自己的规则
10059 / 10062 —— 装了也过不了，必然不出卡。所以 `navi` 的 `alt_apps` 现在是空元组，
高德没装时由 `_ensure_installed()` 按主包名去盘上装高德。

**选了没装的 App 会自动从共享盘装**（`apk_share.py`）。共享盘上的文件名是人手工起的
（`yango_full.apk` / `Ximalaya_android.apk` / `Didi_8.0.20_arm64.apk`），按文件名猜包名
必然猜错，所以 `apk_share.find(package)` 直接读每个安装包自己的 `AndroidManifest.xml`
（Android 二进制 AXML，用标准库 `struct` 解析，不依赖 androguard），拿真实 `package`
比对；XAPK 没有 `AndroidManifest.xml`，包名从里面的 `manifest.json` 读，安装时拆包走
`adb install-multiple`（base 包必须排第一，否则 `INSTALL_FAILED_INVALID_APK`）。
扫描范围是共享盘 `apk/` 加本地 `phone-remote/apks/`（后者默认不存在，手工放包用），
限 3 层、25 秒预算，一次全扫 1~2 秒能认出 13 个包。找不到就报错并把**盘上现有能认出
的包名列出来**，别让人对着「没装」四个字猜。

2026-12-03 媒体卡频控与安装包更新：

| 卡片 | 当前固件规则 | 日上限 | 最小间隔 | 有效时段 |
| --- | --- | --- | --- | --- |
| QQ 音乐 | 10044（习惯分支） | 2 | 无能力 21，不套用 2 小时 | 全天 |
| 通用音乐 | 10043 | 2 | 2 小时 | 10:00–22:00 |
| 通用视频 | 10102 | 2 | 2 小时 | 10:00–22:00 |

三张卡固定由模块读取本轮规则证据处理频控，取消框架层日期选择和通用跳日/刷新桌面。
当天满额：QQ 音乐顺延至次日 00:00，通用音乐/视频顺延至次日 10:00；冷却到期落在 22:00 之后时，
也顺延到次日 10:00，不能回拨到当天早上。保留原有缓存、计数与出卡时间，不自动重启 brain 来修改国家条件。
指定 App 始终按真实包名找包、下载到本机、校验后安装，再把同一包名投给 AppSuggestEvent，不回退到另一个 App。
XAPK 会统计内部所有分包的 ABI，再拆包安装；只有预装占位包的 Instagram 不算可用客户端。

#### 通用视频卡提示缺少视频模板（服务 `84845`）

规则 `10102` 已下发 `AITIPS_video_Recent`，且 TACS 返回 `filter by service not found` 时，
场景会在目标手机上自动按顺序执行下面两条命令。这会清除原子感知和原子卡片服务的本地数据，
包括原子感知已有的频控记录。

```bash
adb shell pm clear com.transsion.atomicbrain
adb shell pm clear com.transsion.atomiccore
```

两条命令都返回 `Success` 后，场景等待原子卡片服务重新加载预置模板，然后用原来选定的 App 重试一次。
清除失败或重试仍未出卡时，场景报告失败原因并结束。

更新后的完整客户端不能因为 dumpsys 的 Hidden system packages 仍保留旧 stub 而被误判未安装。

酷我已按用户要求从选项与自动候选中取消；旧页面提交两个历史包名均在操作手机前报错，要求重新选择。
保留的 **12 个应用**（含独立 QQ 音乐）均已在共享盘就绪，完整清单、SHA256、架构与来源见
`docs/media-apk-inventory.json`。本次验证 QQ 音乐、酷狗和用户提供的 Instagram XAPK 自动安装成功。
共享盘新补齐的安装包均先校验真实包名、native ABI 与 ZIP CRC，32 位错误版本未发布到目录。
频控验证未积累使用时长：QQ 音乐真机日志为 `value=2 count=0`，之后停在 usage=0；
另完成 7 组仅调设备时间的补救路径回放，未制造真实满额、未投递媒体卡，结束恢复回放前设备时间。

⚠️ `AndroidManifest.xml` 里根元素名是小写的 `manifest`（不是 `AndroidManifest`），
写错会让每个 APK 都静默返回 `None`；AXML 的字符串池起点要用 `unpack_from("<H", data, 2)[0]`
（偏移 4 处那个 4 字节是**整个文件长度**），取错会报 `unpack_from requires a buffer`。

⚠️ **卡片点开后跳到哪个 App，由触发时 `app_list` 里传的包名决定**，不是 TPK 里写的。
音乐卡 TPK（`assets/prebuild_tpk/com.transsion.atomicbrain.aitips.music.recommend.tpk`，
serviceId 35059）的 `actions.cardClick.packageName` 写死 `com.afmobi.boomplayer`，
但实测点卡片时 ActivityTaskManager 起的是 `cmp=<app_list 里那个包>`，
`logcat` 里一条 boomplayer 的 START 都没有 —— brain 侧按推断结果覆盖了 TPK 的字段
（brain dex 里有 `cannot resolve inference click target: ` 这条串，指向这条推断链）。
所以「点卡跳错 App」不需要改 TPK、不需要重打包 core，把用户选的那个 App 真的装上
就对了。全部 157 个 TPK 里只有这一个带硬编码 `packageName`。

⚠️ **媒体三卡（QQ 音乐 / 通用音乐 / 视频）跑完会真的点一次卡，核对落点**
（`scenario_life_card._verify_click_target`，常量 `CLICK_TARGET_CARDS = MEDIA_CARDS`）。
原因：CO7 实测「带耳机 + 酷狗」规则 10042 通过、卡片图也是酷狗，点开却起的是
YouTube Music —— 只看规则日志（`AppUsagePeriod` 的 `usage_app`）挡不住这种错。
做法：用 `card_probe.card_box` 量到的卡片框中心 `input tap`，12 秒内每 0.5 秒轮询
`dumpsys window` 的 `mCurrentFocus` 取包名（`com.transsion.launcher3` /
`com.android.systemui` / `com.android.permissioncontroller` / `android` 不算
「打开了应用」），轮不到就退回 `logcat -d -s ActivityTaskManager:I` 里 `START`
的 `cmp=` 包名。无论结果一律 `KEYCODE_HOME` 回桌面。落点包名与所选 App 不等就抛
`卡片跳转目标与所选 App 不一致：点开后实际打开的是 X，预期 Y（规则 Z）`，
整轮判失败。**校验放在 `r.confirm()` 入库之后**：入库要的是「卡片出现那一刻」的
桌面截图，先点卡会把手机带进 App、卡片也可能被消费掉；卡片图照样入库，因为卡片本身
没问题，有问题的是它点开的 App。量不到卡片框或点完没有任何前台变化时只记日志、
不判失败（避免误杀）。

⚠️ 下拉里每个包都必须**逐条核对过在对应规则的白名单里**，否则能力 9 直接不过：
10043（音乐）95 条、10102（视频）59 条。已知**不在**白名单的常见包：
`com.tencent.qqmusic`（QQ 音乐，音乐卡不能用，它走的是另一条 10044）。

⚠️ 导航三张卡的 ability 9 白名单是**一个包**，不通用，别互相顶替：
10057 只认 `com.autonavi.minimap`、10062 只认 `com.tencent.map`、
10059 只认 `com.baidu.BaiduMap`。它们的 `apk` 也都写死到共享盘的 arm64 包，
互不兜底。

**出卡成功后一律不自动恢复系统时间**（`app/runtime/runner.py` 的 `_keep_time_after_run`）。
这条规则对**所有卡**生效，不再是音乐卡 / 视频卡的特例：卡能看见的前提就是「设备时间
还停在触发时刻」。后端收尾的默认动作是把 `auto_time` 置回 1，联网 NITZ 几秒内就把
时钟拉回真实时间 —— 带存活期的卡（音乐卡 / 视频卡：置顶 15 分钟、存在 60 分钟）当场
过期从智慧建议里消失，重要日 / 节日这类按日期定的卡也会跟着错位，表现就是
「跑完了但看不到卡」。所以收尾判断改成看**这一轮到底出没出卡**，出卡就把时钟留在原地，
日志里提示「出卡成功，先不恢复系统时间」，看完卡点设备面板的「恢复自动校时」
（`POST /api/device/restore-time` → `fast_clock.restore_auto_time`）才回到真实时间。

不收的条件只有两个：`confirmed_ok is False`（自动识别判定没出卡）、或者场景直接抛异常 /
被结束（`_run_ok` 为假）。这两种情况照常恢复，免得把时钟白停在假日期上、害得后面按真实
日期算窗口的卡（航班/火车/节日）静默落空。不走自动识别的卡 `confirmed_ok` 是 `None`
（不知道出没出卡），按成功算 —— 与结算口径 `sess.prev_run.update(ok=...)` 一致。

QQ 音乐和通用音乐可在卡片上选择「带耳机」或「不带耳机」。不带耳机发送
`AppSuggestEvent`，对应规则 10044 / 10043。带耳机先检查手机的实时音频输出，
确认已连接后发送 `HEADSET_PLUG`，对应规则 10023 / 10042。有线耳机传
`state=1,type=1`，蓝牙耳机传 `state=2,type=2`。通用音乐在耳机事件前发送
`AppSuggestEvent`，向能力 19 提供推荐排名。QQ 音乐仍由固件检查常用记录和前台时长。

卡片文案是云端 TCS 下发的，跟 UI 稿对不上：真机出的是 QQ 音乐自己注册的
`com.tencent.qqmusiccom.MIUIWidgetProviderILike` 小部件，标题是「我喜欢」→「喜欢」，
而不是 UI 稿的「已播歌曲」。同族的 `MIUIWidgetProviderRecentPlay` 在日志里一次都没被选中，
provider 映射本地无可改配置（`assets/prebuild_widget_service/prebuild_widget_service.json`
里搜不到任何 MUSIC 条目），所以「最近播放」这个样式在测试机上换不出来。

**共同链路**：发 `AppSuggestEvent`（`app_list=[包名]`）→ atomicbrain 的规则引擎
把推荐列表塞进 `ExtraWrapper` → 各 ability 依次判定 → 全过就 `sendIntent` 给桌面
→ launcher3 的「智慧建议」小部件渲染卡片。规则细节是从 APK 的
`assets/rule/*.json` 反编译出来的，真机上用 `logcat -d | grep 'TAB\.'` 能看到
`TAB.RuleManager: isRuleMatch AND match/not match:sb=... ruleId=...`。

**真机上必须知道的坑**（改这个模块前先看，全是踩过的）：

1. **`sb=` 列表里最后一个编号才是失败的那个**，前面的都是已经通过的。
   所以 `not match:sb=9,13,22,26 ruleId=10057` 的意思是「9/13/22 都过了，
   卡在 26（前台时长）」，而不是「9 一开始就失败」。模块里的 `_fire_probe()`
   按这个语义取 `blocked`，`_handle_blocker()` 再按编号做对应补救
   （21 → 时钟推过「上次出卡 + 间隔」，22 → 日期推到下一天，
   26 → 保持前台攒时长，18 → 投 HEADSET_PLUG，29 → mock 国家码，57 → 暂停播放）。
   **注意别只取「最后一条」not match 行**：同一条规则在一段日志里可能出多条
   （成功后的二轮评估只打 `sb=9` 这种很短的列表），会把真正的失败能力覆盖掉。
   `_fire_probe()` 改成取「元素最多」的那条，原始候选都放在返回值的 `blocked_all` 里。
2. **brain 的 `AppUsageCollector` 只在 App 失焦时结算会话**。保持前台不切走
   时 usage 一直是上一次结算的旧值（实测卡在 19468 二十多分钟不动），
   跳系统时间也刷不出来（`cmd alarm set-time` 之后 usage 完全不变）。
   所以 `_accumulate()` 结尾必须发一次 `KEYCODE_HOME`，这一步不能省。
3. **国家码必须是 CN**。生活组这几张卡都带 ability 29 `CountryArea CONTAIN ["CN"]`，
   而真机出厂 OOBE 国家是 `NG`（`persist.tr_oobe.country`，**只读、setprop 会失败**）。
   厂商在 `com.example.tpk.client/.CloudActivity`「调试功能」页留了 Mock 国家码入口
   （`et_mock_country` + `btn_save_dev_options`），写进 SharedPreferences 由
   `DeviceInfoHelper.getCountry()` 优先读走 —— 但**有静态缓存，写完必须
   `am force-stop com.transsion.atomicbrain` 重启才生效**。
   `ensure_country_cn()` 把这一整套（含转竖屏）都做了；`ensure_mock_country(dev, r, "PK")`
   是可传目标国家的通用版（一键打车用它）。
   **能力 9 内部也有国家限制**：TAXI 10011 的 `extra.limit` 给 `com.yandex.yango`
   写了 `country=["PK"]`（没写 `allow_all_country`）——这种不走 ability 29，
   `sb=` 里看到的是 `not match:sb=9, ruleId=10011`，只能靠 mock 国家码 PK 救。
   遇到「包在白名单里但 match=false」优先看 `AppSuggestAbility: isAbilityMatch`
   那行的 `country=...` 与 `allowAllCountry=...`。
4. **能力 21（`MinTimeIntervalAbility`）记的是「上次成功出卡的时刻」，不是间隔数**。
   日志里 `isAbilityMatch:formatStr=2026-11-28 14_02_00` + `value=2 type=HOUR`
   表示「上次出卡时间 = 11-28 14:02，要求间隔 2 小时」，必须
   `now - formatStr >= 2h` 才放行。这个时刻存在 brain 自己的库里，**把系统时间
   调回真实日期不会让它变小** —— 之前跑测把时钟推到过未来并出过卡，之后按真实
   日期跑就永远卡在 21。所以补救只能是「把时钟往前拨过 formatStr + 间隔」，
   `_bump_clock_for_interval()` 就是这么做的（越过后还要落回规则的 10:00~22:00
   时间窗，否则接着卡能力 2）。`formatStr` 读到 `1970-01-01` 表示 brain 重启后
   记录归零，此时 21 无条件通过。
   音乐卡的能力组合是 **9 / 18 / 2 / 21 / 22 / 57**，全天候能撞上的典型序列是
   21（不到 2 小时）→ 22（当天 2 次已满）→ 次日 12:00 才通，所以一张音乐卡跑
   两分钟以上是正常的，别以为卡死了。
5. **规则总开关被关掉 = 规则静默跳过（`isRuleSkip`）**。`Settings.Global` 里
   每张卡有一个 `atomic_switch_item_*` 开关；值 `0` 时 `RuleSetting` 打一行
   `isRuleSkip:ruleId=<id> key=... value=0`，`RuleManager` 直接跳过该规则，
   事件照进 `BrainEventManager` 却**不做任何 ability 判定** —— 表现和「能力全过
   但没出卡」完全不同：日志里既没有 `not match` 也没有 `match`。
   一键打车是 `atomic_switch_item_one_click_taxi`（10011），点餐是
   `atomic_switch_item_one_click_order`（10010，没写时默认 1）。
   `scenario_app_suggest.ensure_rule_switch()` 每轮发事件前读并置 1。
   `pm clear com.transsion.atomicbrain` **不会**重置这个开关（它存在 global settings）。
6. **`am start-service` 偶发 `Not found; no service started.`**：DemoHost 进程
   还在、`query-services` 也查得到，但被 `Usf_Hiber` 冻结成 Frozen 时，
   `am start-service` 会先打 `Starting service: Intent ...` 再跟一句
   `Error: Not found; no service started.`（logcat 同期有
   `Usf_Hiber ... transition from Frozen to Running`）。`_fire_and_watch()`
   收到失败后先 `card_inject.warm_demo_host(dev, r, force=True)` 强制重启并拉到
   前台，再重发一次；两次都失败才按原样降级成警告。
7. **控件树里的文案是 XML 转义过的**，卡片里的换行写成 `&#10;`
   （实测音乐卡：`Music for &#10;You`、`为你推荐&#10;专属音乐`）。
   `phone_ctl.dump()` 现在在建 `Node` 时就把 `text` / `content-desc` 反转义
   （`xml_unescape()`，`&#10;` → 换行、`&amp;` → `&`），`card_probe.match_any()`
   再把两边空白折叠成单个空格 —— **两处缺一不可**：不反转义的话
   `Music for you` 中间夹着五个字符永远命中不了；只反转义不折叠的话，
   跨行关键词（`Music for you`）仍然拼不起来。中文卡之所以一直能认到，
   只是因为「专属音乐」恰好落在换行之后。
8. **规则没进评估集合 = 装错 brain 构建，不是能力判定问题**。brain 只加载
   自己 `assets/rule/` 里带的规则，被覆盖安装过精简构建时，那批规则**一行日志
   都不会打** —— 现象和「评估了但没有结论」一模一样，但处理方式完全不同。
   实测：覆盖版 `17.11.00.104` 的 assets 里只有 75 条规则、**没有**
   `AITIPS_VIDEO_RECENT.json`，于是 10102 从来不出现；回退到系统预装的
   `17.00.00.119`（82 条）后 `parseAbility:rules:` 里立刻重新出现 10102，
   卡片当场渲染出来。
   排查与修复：
   ```
   # 1) 看规则到底有没有被解析（有 10102 才说明进了评估集合）
   adb logcat -d -v time | Select-String "parseAbility:rules:"
   # 2) 看当前 brain 是系统预装还是被覆盖安装
   adb shell dumpsys package com.transsion.atomicbrain | Select-String "codePath|versionName"
   # 3) 回退到系统预装版，再重启 brain
   adb shell pm uninstall-system-updates com.transsion.atomicbrain
   adb shell am force-stop com.transsion.atomicbrain
   ```
   `_fire_probe()` 的返回值里带 `rule_seen`（日志里有没有 `ruleId=<id>`），
   `_brief_blocked()` 在 `blocked is None and not rule_seen` 时直接给这条提示。
   **千万别用 `pm clear com.transsion.atomicbrain` 去「治」不出卡**：它会把
   `10097~10104` 这批规则的注册/配置一起清掉，规则直接不再评估，比原来更难查。
9. **`isRuleMatch AND match:` 那一行不带 `ruleId`**，`not match` 才有。真机原样：
   ```
   I/TAB.RuleManager: isRuleMatch AND match:sb=9,18,2,21,22,57,        <- 没有 ruleId
   I/TAB.RuleManager: isRuleMatch AND not match:sb=9, ruleId=10102    <- 才有
   ```
   原来的正则要求 match 行必须带 `ruleId=(\d+)`，于是**整条规则全通过也被判成没通过**，
   对外报的却是「规则没有给出判定结果」/「卡在能力 21：未知能力」—— 这就是最初那条
   `!! UiError: 通用音乐卡片 没出卡` 的另一半根因。现在 `_RE_MATCH` 的 ruleId 是可选组
   （`(?:ruleId=(\d+))?`），归属交给 `_segments_for_rule()` 切出来的段判定：段里出现的
   `match:` 就算这条规则的（段 = 本规则的 `isRuleSkip:ruleId=` 界桩到下一条界桩）。
   改这里之前先确认两件事：match 行确实不带 ruleId、能力 21 取「本规则判定行之前」的时刻。

**QQ 音乐这张卡要用 arm64 的包**：官方下载站那两个（`QQMusic_20.9.9.8_official.apk`
197930211 字节、APKPure `QQMusic_20.6.0.8`）的 native 库**只有 `armeabi-v7a`**
（159 个 `.so`），而 X6765 只有 `arm64-v8a`，装必失败
`INSTALL_FAILED_NO_MATCHING_ABIS: Failed to extract native libraries, res=-113`。
Pad 版（`dldir1v6.qq.com/.../10162781.apk`）能装但是包名 `com.tencent.qqmusicpad`，
不在任何规则白名单里。y.qq.com 下载页只有这三个 APK 入口，应用宝 / 豌豆荚 /
apkpure 也都抓不到 `com.tencent.qqmusic` 的直链。

所以共享目录里放的是**从测试机现装实例里 pull 出来的 base.apk**：
`QQMusic_20.9.5.8_arm64.apk`（202419558 字节，versionCode 7508，161 个 `.so`
全是 `arm64-v8a`）。它是 `pm path com.tencent.qqmusic` 那个
`/data/app/~~kWfUigT9jg2sGcHHzvgFlQ==/.../base.apk` 原样拉下来的，
包名与签名都没动，`adb install -r -t -d` 能直接装回去。

模块会先数 APK 里的 `lib/<abi>/` 条目，ABI 对不上就直接报清楚原因，不会白等一轮。

**共享盘上现在这四个 App 的安装包都在**（2026-11-23 补齐，都是 arm64-v8a 单 APK，
`adb install -r -t -d` 能直接装，X6765 实测全部 `Success`）：

| 文件 | 字节 | 包名 | 版本 |
|---|---|---|---|
| `QQMusic_20.9.5.8_arm64.apk` | 202419558 | `com.tencent.qqmusic` | 20.9.5.8 (7508) |
| `Didi_8.0.20_arm64.apk` | 76449476 | `com.sdu.didi.psnger` | 8.0.20 (1208002005) |
| `Railway12306_5.9.6.8_arm64.apk` | 179817557 | `com.MobileTicket` | 5.9.6.8 (280) |
| `Umetrip_8.6.8_arm64.apk` | 188517889 | `com.umetrip.android.msky.app` | 8.6.8 (700) |

> 滴滴/12306/航旅纵横是从应用宝（`a.app.qq.com/o/simple.jsp?pkgname=<包名>`）的
> 详情页里抽的 CDN 直链下的。同一个版本号在应用宝上有两份包，先下的那份 `lib/` 里
> 只有 `armeabi-v7a`（`com.sdu.didi.psnger_8.0.20.apk`，72881811 字节），X6765 装必报
> `INSTALL_FAILED_NO_MATCHING_ABIS`，所以留的是 arm64 那份。apkpure / apkmirror 在
> 本机网络下全 403，小米商店的下载按钮已改成「维护中」，只有应用宝这条路通。

> 安装全程只用网络共享上的安装包，不需要任何 Google 账号密码；后端装完用 `pm path`
> 校验，两个 App 都已在 X6765 上实测装好并成功触发卡片。
> 共享上的旧 `yango.apk`（195772416 字节）是上传中途截断的坏包，已被 `yango_full.apk` 取代。

### 火车卡片（首次展示 / 改签 / 待出行接驳）

三个场景在 **`生活`** 分组下，共用 `scenario_train_card.py`，差异在 `--kind`
（`first` / `change` / `transfer`）。

| 场景 id | kind | 卡片 | 本机状态 |
| --- | --- | --- | --- |
| `train_first_show` | `first` | G3357 / 重庆北 → 成都东 / 06:40 PM | ✅ 出卡 |
| `train_change` | `change` | 同上（日期换成改签后的那天） | ✅ 出卡 |
| `train_transfer_ride` | `transfer` | 火车出发提醒 + 接驳 | ✅ 出卡（root 机自动开 `persist.sys.fans.support`、两个接驳 App 都没装时自动装滴滴，见下文「接驳卡的开关现在会自动打开」） |

**火车卡不走 `AppSuggestEvent` 规则**，规则目录（`assets/rule/*.json`，81 个文件）
里根本没有火车规则。它是一条独立的短信管线：写 12306 短信 → `SmsDataPercept`
观察者扫到 → `SmsRegexExtractManager` 用 `struct_train_cn_trip_generic` 正则解析
→ `SmsExtractEvent` → `EventManager.saveTrainBooking` → `TrainUtils.saveTrainData`
入库 → 之后靠 `TimeTickEvent` 每分钟驱动 `checkTrain()` 到点发 intent。

**时间轴**（以发车 18:40 为例，两个时刻都算好了才出卡）：

    12:25  写短信（必须落在发车前 6 小时内，否则 saveTrainData 不入库）
    15:40  派发 TimeTickEvent → checkTrain 命中 depart-3h → 出卡

**四个必须知道的坑**（全是真机试出来的，改这个模块前先看）：

1. **发件人要跟着 `persist.sys.fans.support` 走，两边相反。**
   `TrainUtils.saveTrainData` 里有一条
   「`!IS_FANS_ROM && FANS_SENDER_SET.contains(senderId)` → 打日志后 **return**」，
   而 `TrainUtils.init()` 硬编码 `FANS_SENDER_SET.add("12306")`：
   - **FANS ROM（`persist.sys.fans.support=1`）**：发件人必须 `12306`，否则走 China 管线的
     那条会把它当「不是中国管线的短信」丢掉（`saveTrainData:skip sender not owned by
     china pipeline.`），国际线也被 `contains` 判死。
   - **非 FANS ROM**：发件人填 `12306` 反而不入库，填 `10690300` 之类的普通号码才会入库。

   模块用 `_fans_rom(dev)` 读这个属性自动选 `SENDER_FANS` / `SENDER_NON_FANS`，
   两台机器都能直接跑。日志分别是 `saveTrainData:not fans rom,but 12306 train.`
   （丢弃）和 `saveTrainData: departTime=... size=1`（入库）。
2. **去重只看车次号、不看日期 —— 撞上了会自动自愈。** `saveTrainData` 遍历 `TRAIN_SET`，
   拿到缓存里的 `train_no` 跟当前的比，相同就 `saveTrainData:has cache trainNo=<x>`
   直接 return（反编译 `classes16.dex` 字节 218-286 确认过）。所以换一天写短信照样被拦。
   唯一可靠的清法是借 `checkTrain` 自己的过期清理：「当前时间 − 发车时间 > 1 小时」的行程
   会被移出 `TRAIN_SET`。

   第二轮重试前模块自己会做三件事（顺序不能反）：

   ```
   _wipe_train_sms(dev, r)       # ① content delete 掉收件箱里所有含 G3357 的短信
   _purge_train_set(dev, r, depart)  # ② 时间推到 新发车 + 400 天 → 派 TIME_TICK → 等 TRAIN_SET size=0
   重发新短信                      # ③ 时间拨回 write_at，insert_sms 一条新行程
   ```

   - **① 必须删短信**：感知器按 `date` 增量扫，TRAIN_SET 清空后那条旧短信会被**重新解析**、
     死局立刻复发。`content delete --uri content://sms --where "body LIKE '%G3357%'"`
     在 shell 上直接生效（无需 root）。
   - **② 推 400 天而不是「旧行程发车 1 天后」**：旧行程的发车时间可能比新行程更远，
     按旧行程 +1 天推得不够就清不掉；+400 天保证任何残留行程都已发车超 1 小时。
     清成功会打 `checkTrain: TRAIN_SET size=0（残留行程已清空）`。
   - **② 派 tick 必须确认送达**（`_tick`）：刚改过系统时间的那一次
     `am start-service` 会被系统拒，回显末尾多一行 `Error: app is in background uid null`，
     服务根本没起来、`checkTrain` 不会跑、logcat 一片空白。而 `checkTrain` 在 `TRAIN_SET`
     为空时**一行日志都不打**（入口 `Set.isEmpty` 直接 return，反编译 `classes16.dex` 确认），
     于是「没日志」既可能是「已清空」也可能是「tick 没送达」。
     `_tick()` 以 `BrainEventManager: TimeTickEvent` / `onBusEvent: ... TimeTickEvent`
     作为回执，8 秒没回执就重派（最多 3 次），确认送达后「没日志」才能安全地读作「集合已空」。
   - 只在 `attempt > 1` 时触发，正常情况一次就过，不多花这几秒。

   `CLEAR_TRAIN_CHECK` 那条 mock 通道：FANS ROM 上清的是当前使用的那份
   （`clearTrainCheckDataForDebug: TRAIN_SET cleared`）**直接有效**；非 FANS ROM 上
   清的是 `TrainChinaUtils` 的 `TRAIN_CHECK_DATA_CHINA`，而真正在用的是 `TrainUtils`
   的 `TRAIN_CHECK_DATA`，**清不到** —— 所以仍保留它当尽力而为，真正的兜底是上面三步。

   > 已知边界：如果新行程的 `date` 与旧行程完全相同（同一天同一时刻），删掉后重发**不会**
   > 被再次解析（感知器按 date 去重）。正常流程里 `_pick_day` 会每天 +1 天，碰不到；
   > 万一撞上，`_MAX_DAY_TRIES` 的下一轮会换日期，仍然能自愈。
3. **出卡时刻是发车前 3 小时，不是 6 小时。** `checkTrain` 里
   `v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)`：`v13` 为真才判
   `depart-6h`（主卡）和 `depart-4h`（检票口），`!v13` 判的是 `depart-3h`
   （走 `sendIndiaTrainIntent`，但渲染出来的还是 `AITIPS_Train_Reminder`，
   文案与主卡一致）。所以「3 小时」这个数字恰好跟 FANS 无关，是本任务能跑通的关键。
4. **必须手动派发 `TimeTickEvent`，且只能走 DemoHost 的 `RuleMockService`。**
   `am start-service -n com.example.tpk.client/.RuleMockService
   -a core.intent.action.DISPATCH_EVENT --es data_type TIME_TICK
   --es action_type listener --es json_data '{}'`。
   **改完系统时间后的第一次派发常常被拒**（回显末尾 `Error: app is in background uid null`），
   所以模块统一走 `_tick(dev, r)`：派一次、等 `TimeTickEvent` 回执、没回执重派。
   出卡前那次 `TIME_TICK` 也用它 —— 只 log 回显异常就继续，会漏掉「卡片根本没被驱动」的情况。
   改用 `com.transsion.atomicbrain/.debug.DebugService` 会报
   `Error: Not found; no service started`（新型号 release 包已把那个服务裁掉，
   本机 `query-services -a brain.intent.action.DISPATCH_EVENT` 直接 `No services found`）。

**接驳卡的开关现在会自动打开**：`AITIPS_Transfer_Ride` 只由
`TrainChinaCardPublisher.sendTransferRide` 发出，它的唯一上游是
`TrainChinaUtils.syncFansTripCards` ← `checkTrainOnWorker` ← `TrainChinaUtils.checkTrain`，
而 `EventManager.onBusEvent(TimeTickEvent)` 用 `shouldRunChinaTrainPipeline()`
（这个方法体就是 `return FeedbackUtils.IS_FANS_ROM`，smali 只有两条指令）
在国内线 / 国际线之间分流。开关为假时永远走 `TrainUtils.checkTrain`，
China 那条线一步都不执行，接驳卡/退票/停运都出不来。

2026-11-30 在 X6765（root）上实测推翻了以前的一条结论：

```
adb shell setprop persist.sys.fans.support 1     # 退出码 0
adb shell getprop persist.sys.fans.support      # → 1
adb shell cat /data/property/persistent_properties   # 落盘，重启仍在
```

也就是说 `persist.sys.fans.support` **不是只读的，root 机可以直接写**
（以前看到的 `Failed to set property ... See dmesg` 是非 root 的 shell 用户
被 SELinux 挡住时的报错，不是属性本身只读）。而且 `FeedbackUtils.IS_FANS_ROM`
是每次判定现读属性、不是构造期缓存 —— 同一台机器上 atomicbrain 进程 PID 没变，
setprop 之后当场就走 China 管线（logcat 里能看到 `TAB.TrainChinaCardPublisher:
sendTrainIntent`），**不需要 force-stop / 重启原子服务**。

所以四条真实链路（火车首次/改签/接驳、检票口变更、航班短信、行李转盘）的入口
统一改成调用 `trip_environment.ensure_fans_pipeline(dev, r)`：已经是 `1` 直接过；
为空但设备 root 就自动 `setprop` 并读回校验；既不为 1 又不是 root 才抛
`UiError`，文案说明需要 root 而不是「需要 FANS ROM」这种用户改不了的事。
`app/runtime/registry.py` 里原来的 `unsupported_note` 分支保留（当前无调用点），文案同步改口径。

发件人也跟着这个属性走：`ensure_fans_pipeline` 把属性打开之后，
`scenario_train_sms._sender()` 读到 `1` 就会用 `12306`（而不是
`10690300`）—— 否则自动开完属性反而踩上面第 1 条「发件人反着填」的坑。

**接驳卡还有第二道门，和 fans 无关**：短信解析成功、TRAIN_SET 里也有行程，
但 `TrainChinaUtils.maybeSendTransferRide` 一进门先查
`PMUtils.isAppInstalled("com.sdu.didi.psnger")` / 支付宝，两个都没装就
`logcat` 打一行 `transferRide:skip no didi/alipay` 后直接 `return`，
`TransferRideIntent.resolvePageId()` 根本不会被调用，卡永远不出现。
直投那条路一直有 `transfer_apps.resolve` 管装/卸，但真实链路
（`scenario_train_sms.run`）原来完全没碰这一步 —— 2026-11-30 补上的
`transfer_apps.ensure_real()` 就是干这个：`trigger_app` 为空且两个都没装时
自动装滴滴（共享盘 `Didi_8.0.20_arm64.apk`，76MB 单 APK；支付宝是 388MB
的 XAPK，装起来慢一个量级所以不做默认），装完按 `index_taxi_only.json` 出卡。
`trigger_app` / `drop_other` 从 `app/runtime/registry.py` 的 `train_transfer_ride` 参数
经 `scenario_train_transfer` → `scenario_train_card` → `scenario_train_sms`
一路透传。同车次旧短信撞 `saveTrainData:has cache` 时，
`scenario_train_sms.write_and_parse()` 会自动删旧短信 + 把时间推到发车 400 天后
触发 TRAIN_SET 过期清理再重发（最多 3 次），不需要手工清库。

真实链路实测（X6765，2026-11-30）：两个 App 都没装的状态下跑
`train_transfer_ride`，54.0 秒出卡，`card_text` = `火车将发车 / 可选择适合你的
抵达方式 / 打车`，`page_used` = `index_taxi_only.json`。

**车次是怎么定的**：用户给的 `G3357 重庆北 18:40 开往成都东` 已用 12306 官方接口
核实过 —— `search.12306.cn/search/v1/train/search?keyword=G3357` 在多个日期都返回
`from_station=日照, to_station=成都东, train_no=47000G335701`（每天都有）；
`kyfw.12306.cn/otn/czxx/queryByTrainNo` 的 23 个站里，站序 16 = 重庆北
（arrive 18:32 / depart **18:40**），站序 23 = 成都东（21:38）。

**短信模板的正则依据**：三条模板都能被 brain 的 Kotlin 正则命中，其中购票那条是
`struct_train_cn_trip_generic`，实测抽出
`{'departdate':'10月25日','trainno':'G3357','seat':'06车11C','departure':'重庆北站','departtime':'18:40','arrival':'成都东'}`。
改签走 `struct_train_cn_change`（`scene=train_change`）。正文里的半角冒号由
`scenario_courier.insert_sms()` 负责转义成 `\:` —— 和快递卡是同一套注入手法。

**卫星通话卡片**（satellite_call · 玩机技巧卡片）

1. 前置检查：`getprop ro.tr_telephony.satellite.support` 必须输出 **1**，
   否则场景直接中止并提示「不支持卫星通话」
2. 确认 `settings get global satellite_mode_enabled` 为 **1**；不是 1 时自动置 1
3. 确认 `settings get global os_island_play_card_switch` 为 **1**（玩机技巧卡片开关）
4. `pm clear com.transsion.atomicbrain` 清理原子化模拟器
5. 先把系统时间设到 **09:58**，再断开 Wi-Fi / 数据 6 秒并重新连接
6. 把日期推到 **+3 天**、时间设为 **09:59:30**（不是 09:59:00，见下方「卡在
   ability 15 / 17」），保证从网络重连到 10:00 是 **>72h**
7. 回桌面保持亮屏，等待 **10:00** 正常触发
8. 桌面/锁屏出现卫星通话智慧建议卡片 → 截图确认

> 只有 X6766 能做这张卡：`ro.tr_telephony.satellite.support` 只有它是 `1`，
> LK7k（1647125633004405）与 X6765 都是空串。

### 真实规则链路出不了卡：卡在 ability 15 / 17

规则来自 `com.transsion.atomicbrain` 的 `assets/rule/SKILL_SATELLITE_CALL.json`
（`ruleId=10003`，`intent_id=transsion.intent.aitips.AITIPS_SKILL`，
`intent_sub_type=SATELLITE_CALL`）：

```json
{"active_abilities":[2],"abilities":[2,15,17,21,29,43],"logic_type":"AND","conflict_policy":"DROP",
 "rule_constraints":[
  {"ability":2,"description":"time ability","values":["10_00"]},
  {"ability":15,"description":"max count ability","values":["3"]},
  {"ability":17,"description":"net connect time ability","logic":"BIGGER","values":["3"]},
  {"ability":21,"description":"7 day min interval after last show","logic":"SMALLER","values":["7"],"extra":{"type":"DAY"}},
  {"ability":29,"description":"contry area ability","logic":"NOT_CONTAIN","values":["PK","TH","BD","ID","EG"]},
  {"ability":43,"description":"thirty day max count ability","values":["2"]}]}
```

六个 ability 是 **AND**，其中 ability 2 要求时间**正好落在 10:00 那一格**。
场景原来把时间精确设到 `09:59:00`，`cmd alarm set-time` 的跳变会把 10:00 这一次
`TimeTick` 吃掉，规则根本不会被评估。**要喂到 TimeTick 必须设到整分后 20~40 秒**
（如 `09:59:30`）再等它自然走到 10:00。

按这个手法复测（X6766，2027-03-29 09:58 重连 → 09:59:30 → 2027-04-01 10:00），
规则**确实被评估了**（`scenario_satellite.run()` 改完直接真机跑通这一段）：

```
2027-04-01 10:00:00.524 I/TAB.TimeTickDataProvider: dispatch event data, event type: TimeTickEvent
2027-04-01 10:00:00.527 I/TAB.BrainEventManager: TimeTickEvent: currentTime=10_00
2027-04-01 10:00:00.533 I/TAB.RuleSetting: isRuleSkip:ruleId=10003 key=atomic_switch_item_play_skill value=1
2027-04-01 10:00:00.534 I/TAB.MaxCountAbility: isAbilityMatch:value=3 count=0
2027-04-01 10:00:00.535 I/TAB.NetConnectedTimeAbility: isAbilityMatch:values=[3]
2027-04-01 10:00:00.536 I/TAB.RuleManager: isRuleMatch AND not match:sb=15,17, ruleId=10003
```

ability 2（time `10_00`）、21、29、43 都过，**只卡在 15 与 17**：

- **ability 15 `MaxCountAbility`**：`value=3 count=0` —— 要求「这张卡已经展示过
  **正好 3 次**」，本机是 0 次。这是个自指的计数器，没有前 3 次就永远到不了 3。
- **ability 17 `NetConnectedTimeAbility`**：要求联网时长 `BIGGER 3` 天，脚本
  只能伪造系统时间、伪造不了系统的联网时长账本。

两条都是硬性环境条件，脚本造不出来 —— 所以真实链路**从来没有下发过这张卡**。
卡面因此只能靠直投 render data 采集（下一节）。

### 直投 render data 出卡（卡面就是这么拿的）

X6766 的 atomicbrain 带调试服务，可以绕开规则引擎直接灌渲染数据：

```bash
am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
  -a brain.intent.action.DISPATCH_EVENT \
  --es action_type mock_json --es data_type MOCK_INTENT \
  --es request_id sat<ts> --es json_data <base64> --ez json_b64 true
```

载荷（`json_data` 解 base64 后）：

```json
{"intentId":"transsion.intent.aitips.AITIPS_SKILL","intentTimestamp":<ms>,"code":0,
 "serviceInstanceId":"transsion.intent.aitips.AITIPS_SKILL",
 "businessData":{"data":{"intentID":"transsion.intent.aitips.AITIPS_SKILL",
   "suggestion_title":"@tpk/strings/title_sat",
   "suggestion_subTitle":"@tpk/strings/sub_title_sat",
   "image_suggestion_icon":"@tpk_res/images.icon_sat",
   "image_suggestion_bg":"@tpk_res/images.bg_base",
   "suggestion_bgColor":"#FFFFFF"}},
 "dataVersion":1,"intentParams":{}}
```

关键点：**`suggestion_title` 填 TPK 占位符而不是写死文案**，TACS 会按当前
locale 去 `com.transsion.atomicbrain.aitips.skill.tpk` 的 `i18n/*.json` 里解析，
所以一条命令就能拿到三语卡面（切 `cmd locale set-device-locale` 再投即可）。

命中日志：

```
TACS-ServiceDispatchManager: handleTpkIntent: return isVerify=0,
  availableIntentInfo={AITIPS_SKILL, 00003, 0, ...}
TACS-DynamicManager: withoutBuddy: {AITIPS_SKILL, S:00003, 0, suggestions_launcher, 2*2,
  transsion.intent.aitips.AITIPS_SKILL, P:150000.0, 0}
```

回桌面后小部件区文本就是 `['无信号区域使用电话和短信。', '卫星通信', '操作按钮']`，
按 `card_box (639,241,1125,727)` 抠成 512 就是前端那张卡面。

> **LK7k 上这条路走不通**：`cmd package query-services --brief -a brain.intent.action.DISPATCH_EVENT`
> 返回 `No services found`，没有 `.debug.DebugService`。

### 卡面

三张已在 `web-src/public/cards`，米白渐变圆角卡 + 右下角小卫星插画：

| 语言 | 文件 | 字节 | 副标题 → 标题 |
| --- | --- | --- | --- |
| 中文 | `satellite_call_zh.png` | 176722 | 无信号区域使用电话和短信。 → **卫星通信** |
| English | `satellite_call_en.png` | 217869 | Make calls and text messages in no-signal areas. → **Satellite Communication** |
| العربية | `satellite_call_ar.png` | 207633 | إجراء مكالمات وإرسال رسائل نصية في مناطق لا توجد بها إشارة. → **الاتصال عبر الأقمار الصناعية** |

**体验报告卡片**（monthly_summary / yearly_summary · 体验报告卡片）

1. 月度总结：目标时间 = **下个月的第二个周一 08:59**（例：11-04 → 12-14 08:59）
2. 年度总结：目标时间 = **当年 12 月 25 日 08:59**
3. 极速直设系统时间 → **息屏 60 秒** → 上滑解锁 → 等待 **90 秒**让卡片渲染 → 截图确认

**跨国 / 跨城卡片**（位置感知卡片 · 一张卡一个场景）

> 这些卡以前挤在**一个** `cross_region` 里用 `method` 下拉切。但前端卡片库按
> **场景 id** 查卡面（`web-src/src/actions/cards.ts` 的 `artFor` → `cardLangArts`），
> 一个场景只能挂一张卡的图 —— 多张卡共用一个 id，其余的就永远显示不出卡面。
> 所以按 `festival_*` 的做法拆成多个场景（共用 `scenario_cross_region` 模块，
> 用 `hidden` 把 `method` 焊死），剩下 `cross_region` 只留真实定位链路。

**跨国卡是「一次触发、三张轮播」**：下发一次 `country_code=IN`、`city_code` 留空的
LocationEvent 后，桌面智慧建议槽会同时下发三张卡，纵向 swipe 逐屏翻就能依次看到。
三张卡各有一个场景 id、各挂自己那张卡面：

| 场景 id | 做法 | 出的卡 | 语言 |
|---|---|---|---|
| `cross_country_apps` | 发 LocationEvent，`country_code=IN`、`city_code` 留空 | 跨国 · 应用中心（**第 1 张**，`AITIPS_COUNTRY_APPS`，P=750100；卡上大字是 `Local Apps` / `App Center`，两张变体会交替出现） | 中 |
| `cross_country` | 同上 | 跨国 · 漫游流量（**第 2 张**，`CROSS_BORDER_DATA_TRAFFIC`，P=750050） | 中 · 阿 |
| `cross_country_translate` | 同上 | 跨国 · 面对面翻译（**第 3 张**，`AITIPS_COUNTRY_TRANSLATE`，P=750000） | 中 |
| `cross_city_delhi` | 同上，`city_code="1148"` | 跨城 · 德里 | 中 · 英 · 阿 |
| `cross_city_newdelhi` | 同上，`city_code="1057"` | 跨城 · 新德里 | 中 · 英 · 阿 |
| `cross_region` | 真实改定位：上海 (31.230416,121.473701) 亮屏 `wait_min` 分钟 → 新德里 (28.6139,77.209) 亮屏 `wait_min` 分钟 → 上滑回桌面 | 上面几张任意一张 | 跟随系统 |

> 三张卡的优先级：`CITY_INTRO` 750400 > `CITY_ATTRACTIONS` 750300 >
> `CITY_FOOD_INTRO` 750200 > `COUNTRY_APPS` 750100 > `CROSS_BORDER` 750050 >
> `COUNTRY_TRANSLATE` 750000。所以投 `city_code=1148/1057` 时，城际卡会盖在跨国卡前面
> —— 想看跨国三张就别带 city_code。
>
> 翻轮播只能用**纵向** swipe（`input swipe 790 600 790 300 400`，落在小部件
> 571-1005 × 220-654 内）；横向 swipe 会直接翻 launcher 页面。

`cross_country`（漫游流量）**没有英文版**：`en-US` 下 `CROSS_BORDER_DATA_TRAFFIC` 这条
intent 被 TACS 的 intentDefinition 白名单过滤（213 条白名单里没有它），改日期、改时段、
换区域（US / GB / AE / SG）、重启都试过，出不来。应用中心 / 面对面翻译这两张卡面目前
也**只有中文**素材（阿语、英语版同一次触发同样会轮播到，但没单独取证抠图）。

> **2026-12-18 补：TACS 意图定义缺行也会让这三张卡全部触发不出来。**
> 实测 X6765 4426913000852154（X6765-17.0.0.053SP01）的 TACS
> `intent_definition_info`（207 行，listVersion=20261202001100）里
> `CROSS_BORDER_DATA_TRAFFIC` 与 `CROSS_BORDER_DATA_TRAFFIC_V2` 两行都没有，
> 该机 brain 云规则 10114 发 V2 → logcat `handleCreateOrUpdateIntent:
> filter by intentDefinition` 直接丢弃、卡片永远不出来；它的 atomiccore APK
> `assets/prebuild_intent_definition/prebuild_intent_definition.json` 同样没有
> CROSS_BORDER（`pm clear com.transsion.atomiccore` 从 assets 重建也补不回来）。
> 对照机 0826B28000001233（17.0.0.056）两机都有 `CROSS_BORDER_DATA_TRAFFIC`（V2 无），
> 且 `prebuild_tpk_package_list.json` 有 serviceId 71368 / host `com.transtech.gotii` 那条；
> 它内置规则 10020 发 V1 → TACS 放行 → `com.transtech.gotii/com.transtech.gotii.AppWidget`
> 渲染出「漫游流量」白卡（serviceId 750050，不需要装 71368 的 TPK 包，hostPackageName
> 已是 gotii）。所以 `scenario_cross_region.` 现在会：投递遇 "Error: app is in background"
> 时先 `card_inject.warm_demo_host(dev, r, force=True)` 再重发一次（照 app_suggest 先例）；
> 投递后用 `_ensure_intent_defined` 按 method 查 `content://com.transsion.tcs.channel.provider/
> atomicCheckIntentId/<intentId>`（任一候选 result=1 通过，全 result=0 直接 `UiError`
> 说明是 TACS 定义表缺行/filter by intentDefinition，而不是干等超时只剩「桌面没有看到卡片」；
> 查询无结果按未知跳过）。单测 `tests/test_cross_region.py`。

也可以直接命令行跑（绕过后端）：`python scenario_cross_region.py --method mock_city_1148`，
`--method` 仍认原来的四个值。

- 发事件用 `am start-service -n <组件> -a core.intent.action.DISPATCH_EVENT`，
  组件由 `cmd package query-services --brief` 查出（XOS 17 的分块输出也认）。
  代码里直接用 `card_inject.resolve_channel(dev)` 拿 `(组件, action)`，省掉这段探测
- `location` 路径用 test provider 打点：`appops set 2000 android:mock_location allow` →
  `add-test-provider gps` → `set-test-provider-location` → `set-test-provider-enabled gps true`
- 收尾必须**先 `remove-test-provider gps` 再重开一次定位开关**（`settings put secure location_mode`
  先 0 再恢复原值）。顺序反了会让 gps provider 变成「不是 test provider」，之后 add/remove
  全部失效，mock 坐标就永久留在 `dumpsys location` 里（X6765 实测）

**停电预警卡片**（power_outage_warning · 停电建议）

> **默认走直投，不需要 root、不需要联网、不需要 KPLC 公告。** 把
> `AITIPS_Power_outage` 的 intent 连同 TPK 渲染字段丢给 atomicbrain 的
> 调试服务（`action_type=mock_json` + `data_type=MOCK_INTENT`），TACS 按
> `serviceId=64379` 从 APK 预置目录加载 TPK 渲染成卡 —— 改个时间、几秒出卡，
> 三语言实测都是第 1~2 屏命中（见下面的「直投主路」）。
>
> 下面这一整套 root 流程（常住区注入 + KPLC 公告匹配）仍然保留，作为
> 「只走真实链路」模式；它才是真正复现用户使用路径的做法，但要 **root 版
> 设备**（`adb shell id` 要是 `uid=0(root)`）。要向
> `com.transsion.tranradionet/.tce.TceService` 发 action，该服务受 `signature|privileged`
> 的 `START_TCE_SERVICE` 保护，普通 `shell` 用户会被拒。

#### 直投主路（`mode=mock`，默认）

`scenario_power_outage.py` 的 `run(..., mode="mock")` 只做四件事：

1. `pm clear com.transsion.launcher3` + `pm clear com.transsion.atomicbrain`
   —— 清掉轮播里别的高优先级卡（应用文件夹 / Ximalaya / 早报）和曝光计时，
   不清的话这张卡常排在第 2、3 位，第一屏根本看不见
2. 系统时间调到目标日 11:49（极速直设，`settings put global auto_time 0` + `cmd alarm set-time`）
3. `am start-service -n com.transsion.atomicbrain/.debug.DebugService -a brain.intent.action.DISPATCH_EVENT
   --es action_type mock_json --es data_type MOCK_INTENT --es request_id <rid>
   --es json_data <base64> --ez json_b64 true`
4. 回桌面，在智慧建议小部件里竖滑找卡（`card_inject.find_card_by_swipe`）

载荷里 `businessData.data` 必须同时放 `intentID` 和渲染字段，键名照抄 TPK
`pages/index.json` 的 `@data/*`：

| 语言 | tvTitle | tvDate | tvTimeRange | tvSubtitle |
|---|---|---|---|---|
| 中文 | 停电预警 | 明天 | 09:00-17:00 | 请提前做好电力储备 |
| 英文 | Power Outage Alert | Tomorrow | 09:00-17:00 | Prepare backup power in advance |
| 阿拉伯语 | تحذير انقطاع التيار | غداً | ٠٩:٠٠-١٧:٠٠ | يرجى تجهيز مصدر طاقة احتياطي مسبقاً |

阿语下时间会被 TPK 渲染成阿拉伯数字并带 RTL 方向标记（`⁦٠٩:٠٠⁩-⁦١٧:٠٠⁩`）。

**四个必踩的坑**（都实测过，写在 `card_inject.py` 的模块 docstring 里）：

1. **只能 `am start-service`**。`start-foreground-service` 会因为 DebugService
   没调 `startForeground()`，5 秒后抛 `ForegroundServiceDidNotStartInTimeException`
   并弹「Application Error」抢焦点。
2. **载荷必须 base64**。明文 JSON 的引号会被 PowerShell → adb → 设备 sh 三层解析吃掉，
   报 `org.json.JSONException: Unterminated object`。
3. **`json_b64` 是布尔，要用 `--ez`**。字节码是 `Bundle.getBoolean("json_b64")`，
   用 `--es` 传字符串永远进不了解码分支（表现是 `eventData=null`）。
4. **渲染字段放 `businessData.data`**。放顶层 `cardData` 会被原样透传但不参与渲染，
   卡片退回 TPK 默认占位。

真机实测（X6878 / Android 17 / 1208x2644）：中文第 1 屏、英文第 2 屏、阿语第 2 屏命中，
单轮耗时约 10~30 秒（含两次 `pm clear`）。

#### 真实链路（`mode=real`，需 root）

流程（全程联网）：

1. 检查 root（不是 `uid=0(root)` 直接报错，别浪费后面几分钟）
2. 确认联网（ping `8.8.8.8`）
3. 时区改内罗毕、国家改 KE：`setprop persist.sys.timezone Africa/Nairobi` +
   `setprop persist.tr_oobe.country KE`
4. 先解锁回桌面 —— **`pm clear` 会清掉「今天首次解锁」标记，所以第一次解锁必须留给真正的触发**
5. **系统时间先调到目标日 11:49**（极速直设）——顺序很关键，见下面的「两个隐蔽前提」
6. 把 GPS mock 到内罗毕（`-1.286389, 36.817223`）—— 见下面的「两个隐蔽前提」
7. 注入内罗毕常住区证据（等价于 `设置常住区-0727.bat`，纯 adb 实现）：
   `pm grant` 定位权限 → `location_mode 3` → `SET_COUNTRY_OVERRIDE ke` →
   `RESET_COUNTY all` → 连灌 5 个已完成夜晚（前 1~5 天 23:00 EAT）的
   `INJECT_COUNTY_LOC --ef lat -1.286389 --ef lng 36.817223` → **补一个
   `time_ms=now` 的当前点位** → 等 10 秒 → `DUMP_COUNTY` 读
   `evidence dates=5` / `current points=N` → `QUERY_COUNTY --es business_id power_outage_alert`
8. `pm clear com.transsion.atomiccore` + `pm clear com.transsion.atomicbrain`
9. 息屏 60 秒 → 亮屏 → 上滑解锁 → 等卡片
10. `finally` 里还原 mock 定位（先 `remove-test-provider gps` 再 toggle `location_mode`，
    顺序反了 provider 会卡死）

**两个隐蔽前提（踩过坑，务必按这个顺序）**：

1. **证据日期是相对「设备当前日期」算的**。同样注入 `10-10~10-14` 这 5 夜，设备日期还在
   `11-05` 时 `DUMP` 也报 `evidence dates=5`，但 `TceCountyResidentMgr` 会说
   `resident=null/NONE`（夜里被 `cleanupExpiredGeoCache removed=2` 清掉了）。把设备时间拨到
   `10-15` 之后，**同样是这 5 夜**立刻变成 `resident=KE-30/HIGH`。所以必须先设时间再注入证据，
   反了就白跑。
2. **`dumpsys location` 的 last location 必须在内罗毕**。设备默认停在重庆
   （`last location=Location[network 29.677337,106.673920 ...]`），`resolveCounty` 会打
   `country mismatch profile=KE geocodeCountry=CN admin=Chong Qing Shi` →
   `status=COUNTY_RESOLVE_FAILED`，而且会写 **negative cache**
   （之后几次 `resolveCounty: negative cache hit` 都返回同一条），把注进去的 resident 证据整个丢掉。
   先 mock 到内罗毕（或至少补一个当前点位让 `current points>0`）才能让 GEO 反查落到 KE。

**真正的卡点不是清包、也不是时间，而是常住区（County Resident）**：

- 规则 `64379`（`AITIPS_Power_outage_warning`）的 5 条 ability 里 `29 = CONTAIN "KE"`
  要求常住区在肯尼亚。设备默认解析成 `recommendType=CURRENT, recommend=CN-CQ/重庆`，
  于是 `BlackoutIntent` 拿 `keywords=[重庆, CN-CQ]` 去查 KPLC，必然 `no matched outage`。
- **GPS mock 单独用不够，但它是必要的**：test provider 只改 `dumpsys location` 的
  `last location`，`TceCountyResidentMgr` 用的是自己 ingest 的「夜间证据」；可要是
  `last location` 停在重庆，`resolveCounty` 会因 `country mismatch` 写负缓存并把证据全丢。
  两个一起上才行：先 mock 到内罗毕，再灌 5 个夜晚。
- 注入完 5 个夜晚 + 当前点位后才变成 `recommendType=RESIDENT, recommend=KE-30/Nairobi`，
  `BlackoutIntent` 改成 `keywords=[Nairobi, KE-30]`，才查得到公告。

规则 64379（从 APK 的 `assets/rule/AITIPS_Power_outage.json` 解出）：

| ability | 条件 | 含义 |
|---|---|---|
| 1 | `EQUAL true` | 解锁触发 |
| 2 | `RANGE 08_00_00~23_59_59`（`time_type=DAY`） | 只在白天 8:00~23:59 |
| 36 | `EQUAL 1`（`after_hour=08`） | 当天 8 点后**第一次**解锁 |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 22 | `EQUAL 1` | 每天最多 1 次 |

同族另外两张卡（同一 APK 目录、`conflict_group: kplc_power_outage_active`，都已实现，
见下面的「停电省电提醒卡片 / 停电恢复卡片」）：
`AITIPS_Power_outage_saving.json`（64380，abilities 33/29/51/31：时段 + KE + 未充电 + 电量 ≤49%）、
`AITIPS_Power_outage_restoration.json`（64381，abilities 33/29/21：时段 + KE + 60 分钟间隔）。

**目标日期为什么是 2026-12-01**：规则 64379 查的是「目标日 D 的 D+1」公告，而 KPLC 只发布
未来约 5 天的公告（`kplc_api.fetch()` 实测 2026-12-07 起全 0）。`2026-12-01` 的次日有一条
`region="NAIROBI REGION"` / `area="SYOKIMAU"` / `county="PARTS OF MACHAKOS COUNTY"` /
`06:00~14:00 UTC`（= 09:00~17:00 EAT）的公告，按 `region` 匹配到 `Nairobi` 拿 WEAK 就够了
（64379 用 `d.d()`，只要 `!=NONE`）。**换日前先跑 `kplc_api.fetch()` 确认次日有公告**：
`2026-12-02`（D+1=12-03 有 10 条）也仍然可用。

**判定卡片出没出**：优先看桌面控件树里有没有「停电预警」；**如果第一屏被别的卡片
（实测英语环境下是 Premier League）占了**，就退一步查 logcat —— 按下面顺序找第一个命中的行，
**取最靠前的那个证据**（`handleGetTpkPackage, serviceId: 64379` 最干净；`remoteList:` 那种整行
会同时含早安卡，看着像别人出卡）：

1. `handleGetTpkPackage, serviceId: 64379` —— 原子化按这个 serviceId 去取 TPK
2. `generateCardView loadView call: 0-...AITIPS_Power_outage` —— 已经在建视图
3. `onShow ServiceInfo(...AITIPS_Power_outage)` —— 展示过
4. `displayMap: [0-...AITIPS_Power_outage` / 兜底 `AITIPS_Power_outage`

实测：中文在第 25 秒从控件树直接看到「停电预警」；英语第 4 秒就在桌面命中 `Outage Alert`；
阿拉伯语第 12 秒走 logcat 兜底判定为「已派发到智慧建议轮播」。

三语言卡片实拍素材（512×512 透明圆角，裁自真机出卡那一屏的 `(639,238)-(1125,724)`）：
`web-src/public/cards/power_outage_{zh,en,ar}.png`，在前端按「灯箱三语并列」陈列。

**停电省电提醒卡片**（power_outage_saving · 停电建议）

> **只走真实链路（`mode=real`，默认）；`mode=mock` 只剩直投渲染调试，不参与一键运行。**
> 当前 X6765（atomicbrain 17.00.00.124）上这张卡的真实链路被 ROM 结构性挡住，见本节末尾的
> 「为什么这台机器出不来」。

省电卡不是独立 TPK —— 它就是**停电预警那张 TPK 64379 换到另一个 page**。TPK 包里一共
三个 page：

| page | 卡片 |
|---|---|
| `pages/index.json` | 停电预警（`tvDate` / `tvTimeRange` / `tvSubtitle`） |
| `pages/index_v2.json` | **省电建议**（`tvDescription` / `tvPowerSave`） |
| `pages/index_v3.json` | **电力恢复时间**（`tvTimeRange` / `tvSubtitle` / `tvSource`） |

换页靠载荷**顶层**的 `cardData.pageId`，`card_inject.build_payload()` 的第四个参数就是它：

```python
ci.inject(dev, r, ci.INTENT_OUTAGE,
          {"tvTitle": "省电建议",
           "tvDescription": "当前所在区域处于停电，建议您及时开启省电模式以保障日常使用。",
           "tvPowerSave": "开启省电模式"},
          page_id="index_v2.json")
```

这条路绕开「root + 联网查 KPLC 公告 + 改时区 + 注入电量」四重依赖，几秒出卡，
**只用来单独看这三种 page 的样式**。一键运行默认 `mode=real`；旧版 `mode=auto` 的
「先直投、失败再退真实」已删除 —— 失败会直接报错，不会静默降级成直投。

#### 真实链路（mode=real，默认）

> 需要 **root 版设备**（要 `setprop persist.*`、`pm clear`、写 `/data/user_de/0` 下的 MMKV）。

规则 64380（`AITIPS_Power_outage_saving`，与预警卡共用 intent，靠
`businessData.tvData.tvTitle` 区分）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发（到点就触发） |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 51 | `EQUAL false` | **不在充电** |
| 31 | `EQUAL 49` | **电量 ≤ 49%** |

流程（`scenario_power_saving.py` 的 `run()`，三步都必要）：

1. 装 `TransAtomicBrain`、时区改内罗毕、国家改 KE、解锁回桌面
2. 系统时间先调到目标日 **12:29** → `pm clear atomiccore` + `pm clear atomicbrain`
3. **断网**（`svc wifi disable` + `svc data disable`）。不断网时 atomicbrain 启动后
   50~60 秒就会真去拉 KPLC 接口，把刚写进去的缓存覆盖掉；而真实公告的 `county` 里
   永远没有 `KE-xx`，覆盖回去 64380 要求的 STRONG 就再也凑不出来。
4. `brain_mmkv.write_kplc_cache()` 写 `brain_SP` 的 5 个键：`kplc_outages_json`
   （一条 `county="KE-30"`、`outageDate=目标日`、时间窗覆盖 12:30 的公告）、
   `kplc_outages_fetch_time`（设备当前毫秒，规则要求 7 天内）、`kplc_outages_cache_date`
   （必须严格等于目标日）、`kplc_resident_area`、`kplc_location_semantic_json`
5. `inject_battery()` 走 DebugService 的 **query 通道**注入 `BATTERY_LEVEL=30` 与
   `BATTERY_CHARGER=false`（`dumpsys battery` 对 atomicbrain 无效，它读的是 provider）
6. 时间拨到 **12:30** → 息屏 10 秒 → 亮屏上滑解锁 → 出卡
7. `finally`：恢复网络 → `am force-stop atomicbrain`（query 注入只活在进程里）→
   `dumpsys battery reset` → 还原时区/国家

默认目标日 **2026-12-02**（`app/runtime/registry.py` 注册表）；KPLC 只发布未来约 5 天的公告，
换日前先 `kplc_api.fetch()` 确认当天有公告。**注意**：写进去的公告只是「让规则引擎有
本地缓存可读」，规则的 ability 评估、`d.c()` 的 STRONG 判定、TPK 渲染仍然全是真的。

**为什么这台机器出不来（X6765 / atomicbrain 17.00.00.124）**：三条都是结构性死门，
不是脚本没写对 ——

1. 真实 KPLC 公告的 `county` 只有 `""` 或 `PARTS OF XXX COUNTY`、`noticeId` 是纯数字，
   永远匹配不上 `KE-\d+`，所以 64380/64381 要求的 STRONG 在真实数据下不可能成立
   （这也是要写缓存的原因）；
2. `aitips/b;->f(ruleId)` 的 sparse-switch 表里**没有 64380/64381**，取不到 `atomic_switch_item_*`
   键名 → key 为空 → `return true`（skip），意图阶段 `business/k;->h()` 根本不会执行。
   真机 logcat 就是 `isRuleSkip:ruleId=64380 key= value=1`；
3. 设备上**没有 64380/64381 自己的 TPK**（`tpk_package/` 158 项里 grep 不到），
   两张卡只能借 64379 的 `index_v2.json` / `index_v3.json` 渲染 —— 那正是直投在做的事。

所以 `mode=real` 在这台机器上会失败，并在错误里逐条列出上面三点（`diagnose_rule_support()`
会把 `isRuleSkip` 证据打到日志）。**不会静默降级成直投。**

**停电恢复卡片**（power_outage_restore · 停电建议）

> **只走真实链路（`mode=real`，默认）；`mode=mock` 只剩直投渲染调试。**
> 与省电卡同源，同样被 ROM 的 `isRuleSkip` + 无独立 TPK 挡住，见上节末尾。

```python
ci.inject(dev, r, ci.INTENT_OUTAGE,
          {"tvTitle": "电力恢复时间", "tvTimeRange": "17:00",
           "tvSubtitle": "请耐心等候", "tvSource": "基于KPLC官方渠道"},
          page_id="index_v3.json")
```

**英文标题必须用 `Power restoration`**，不能用 `Power restored` —— 后者在真机上会被
TPK 标题行截断成 `Power restore…`，`RESTORE_HINTS_EN` 里的词就匹配不上了（实测英文
第一次失败就是这个原因）。中文与阿语照抄 TPK page 的 data 块即可。

#### 真实链路（mode=real / auto 的后半段）

规则 64381（`AITIPS_Power_outage_restoration`）：

| ability | 条件 | 含义 |
|---|---|---|
| 33 | `EQUAL 0` | 时段触发 |
| 29 | `CONTAIN "KE"` | 常住区必须在肯尼亚 |
| 21 | `SMALLER 60 MIN` | 两张恢复卡之间至少 60 分钟 |

流程与省电卡相同，区别只有三点：

1. **不注入电量**（规则 64381 根本不看电量/充电状态）；
2. 时间拨到 **16:30**（公告开始 2 小时后、结束前），而不是 12:30。`d.f(..., hours=2)`
   要求 `now >= start + 2h` 且 `now < end`，缓存里那条公告的时间窗必须同时满足；
3. **进流程第一件事就 `dumpsys battery reset`**。三张停电卡同属
   `conflict_group: kplc_power_outage_active`，先到的会把后来的 DROP 掉。
   上一轮省电卡留下的电池 mock 是**持久的**（`dumpsys battery set` 会一直覆盖真实电量），
   不清就会让省电卡一直先出，日志里能看到
   `TAB.BlackoutIntent: sendIntent: blocked by conflict_group, scenario=RESTORATION`。

**两条真机上踩出来的通用前提**：

1. **写 MMKV 必须排在 `pm clear` 之后**：`pm clear com.transsion.atomicbrain` 会把
   `files/mmkv/brain_SP` 一起删掉，先写等于白写。写之前要 `am force-stop` + `kill -9`
   让进程放开 mmap，写完再拉起（`brain_mmkv.write_entries` 已经做好这条链）。
2. **`dumpsys battery set` 是持久的**，只有 `dumpsys battery reset` 能还原。跑完必须 reset。

#### 判定出卡（两路通用）

真实路径下先看 `TAB.RuleSetting: isRuleSkip:ruleId=64380 key= value=` 与
`TAB.RuleManager: isRuleMatch AND match:sb=...`，再看 `TAB.BlackoutIntent` 有没有
`matchPowerSaving:cache hit` / `sendIntent`；直投路径下**优先看桌面控件树里的卡片标题**：中 `省电建议` / `电力恢复时间`、
英 `Power saving` / `Power restoration`、阿 `توفير الطاقة` / `استعادة الكهرباء`。
第一屏被别的卡占位时退一步查 `logcat -d -s TpkServiceCardProvider:D` 里带 `tvTitle`
且含对应语言关键词的行。**注意日志会截断长标题**（阿拉伯语 `توفير الطاقة` 打成
`توفير ال***`），所以 logcat 侧要用短词（`توفير` / `استعادة`）而不是完整标题。

`ACSDK-W-Cs2*264379: checkDestroyJob:SUGGESTION_LAUNCHER=hide, checkCount=1` **不代表失败**，
只是卡片被轮播隐藏，继续滑小部件仍能翻到。

三种语言实测（X6766 非 root 版，`mode=mock` 各一轮）：

| 语言 | 省电卡 | 恢复卡 | 命中屏 | 耗时 |
|---|---|---|---|---|
| 中文 | `省电建议` | `电力恢复时间` | 省电第 1 屏 / 恢复第 1~2 屏 | ~30 秒 |
| 英文 | `Power saving` | `Power restoration` | 第 1 屏 | ~30 秒 |
| 阿语 | `توفير الطاقة` | `استعادة الكهرباء` | 第 1 屏 | ~30 秒 |

素材 `web-src/public/cards/power_outage_saving_{zh,en,ar}.png` 与
`power_outage_restore_{zh,en,ar}.png` 是**这一版 TPK 的实拍**（旧素材上英文还是
`Save Power` / `Battery Saver`，已经对不上，本轮重采过）。


**快递服务卡片**（courier_parcel · 出行&快递服务）

两条路，一主一备：

- **主路（mock 直投，实测三种语言各出卡一次，几秒完成）**：把一条 `MockIntentEvent`
  直接投给 `com.transsion.atomicbrain/.debug.DebugService`，它转手交给
  `TACS-ServiceDispatchManager`，TACS 按 `serviceId=03074` 找到 **APK 里预置的**
  TPK `com.transsion.atomicbrain.aitips.pickup`（日志 `loadTPK: dir=.../files/tpk/03074`）
  渲染成卡。这条路**不碰短信、不碰 SmsDataPercept、不碰规则引擎**，文案由我们填。
  ```
  am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
    -a brain.intent.action.DISPATCH_EVENT \
    --es action_type mock_json --es data_type MOCK_INTENT \
    --es request_id <任意> --es json_data <BASE64> --ez json_b64 true
  ```
  四个必踩的坑：
  1. **只能 `am start-service`**，不能 `start-foreground-service` —— DebugService 不调
     `startForeground()`，用 foreground 会在 5 秒后抛
     `ForegroundServiceDidNotStartInTimeException` 并弹「Application Error」抢焦点。
  2. **JSON 必须 base64，且开关是 `--ez json_b64 true`（布尔）**。`--es json_data
     '{"k":"v"}'` 经 PowerShell→adb→设备 sh 三层解析会把双引号吃掉，报
     `JSONException: Unterminated object`；写成 `--es json_b64` 则
     `Bundle.getBoolean("json_b64")` 拿到 false，base64 不解码。
  3. **渲染字段必须放进 `businessData.data`**。放顶层 `cardData` 无效，卡片会退回 TPK
     默认占位 `A1-2345 / Delivery Notice / Pickup code / View Details`。
  4. 四个字段：`suggestion_title`（**大字**，取件码本身）/ `suggestion_subTitle`（上标题）
     / `suggestion_secondary_subTitle`（小字说明）/ `image_suggestion_icon`（按钮文案）。

- **备路（插短信，还原用户口径的四步流程，但当前固件下几乎不出卡）**：往短信库插一条
  短信，让 `taps_p_SmsDataPercept` 读到并派发。断点见下方引用块。

`mode=auto`（默认）先走备路四步，解锁后盯 10 秒；没出卡就自动走主路兜底，再盯 12 秒。
`mode=mock` 跳过发短信与息屏，改完时间直接投卡（调试用，5 步出卡）。

四步流程（备路，用户口径 m00524 / m00781）：

1. **改时间 → 17:16**
   `settings put global auto_time 0` + `cmd alarm set-time <epoch>`（极速路径）。
2. **发短信**（插 `content://sms/inbox`，正文用英文验证码模板）
   ```
   appops set com.android.shell WRITE_SMS allow
   content insert --uri content://sms/inbox \
     --bind 'address:s:+8619923975071' \
     --bind 'body:s:(Kilimall) Your verification code is 3375 (valid for 15 minutes). Do not share this code.' \
     --bind 'restricted:i:0' --bind 'date:l:<17:16 的 epoch_ms>' --bind 'read:i:0'
   ```
   插完立刻看 `logcat -d | grep SmsDataPercept`，必须出现
   `syncNewSms: done trigger=observer candidates=1 dispatched=1` —— 没有这句后面必然出不了卡。
3. **改时间 → 17:58**（发完等 42 分钟，参数「发完等」可调）。
4. **息屏 2 分钟 → 上滑解锁 → 回桌面**
   `input keyevent 223`（KEYCODE_SLEEP），确认 `mWakefulness=Asleep` 后等 120 秒；
   `input keyevent 224`（KEYCODE_WAKEUP）→ `input swipe 604 2100 604 700 300` 上滑解锁
   → 回桌面轮询「快递提醒」。息屏那一跳是**必需的**，插完短信直接回桌面看不到卡。

判定出卡：桌面智慧建议小部件里出现 `快递提醒` / `取件码`（英 `Express Delivery` /
`Pickup code`，阿 `إشعار التسليم` / `رمز الاستلام`）。**卡片本体真实像素边界是
(571,215)-(1005,649)**（1080x2364），`uiautomator` 给的 (613,259)-(964,608) 只框住文字，
裁图会把左上角图标和右边距切掉。

> **为什么插短信这条路几乎不出卡**（2026-11-26 逐层抓 logcat 定位，主路已完全绕开）
>
> 短信侧链路每次都正常，断点在卡片渲染这一环，有两条各自独立的断点：
>
> 1. **`onBusEvent` 的 pickup 分支被前置守卫挡掉**。插库后感知器、正则抽取全部正常：
>    ```
>    SMS percept extract complete id=N scene=express ruleId=remote_pickup_code_en_1
>    SmsExtractEvent sent id=N eventType=pickup_code ...
>    TAB.BrainEventManager: onBusEvent:{"eventName":"SmsExtractEvent",...}
>    ```
>    到此为止。反汇编 `EventManager.onBusEvent(SmsExtractEvent)`（classes11.dex
>    @ `code_off=97592`）可看到 `pickup_code` 的 hash 分支确实指向
>    `[215] getPickupCode` / `[219] getBody` / `[223] savePickupCodeData`，但
>    `[202] if-3d -> 8504` 是一条**运行时状态守卫**，不满足就 `goto 227` 跳过整个
>    switch 主体，MMKV 的 `pickup_code_data` 永远不被写入。
>    用 `data_type=SMS_REGULAR` mock 注入同样被这条守卫挡掉。
> 2. **云端没下发快递卡的 TPK 渲染服务**。
>    `TACS-DownloadManager: updateWidgetServiceFromCloud ... newList.size=53` 下发 53 条，
>    但 `loadWidgetServiceInfo: widgetServiceInfoMapDb=` 里只有 8 个 intentId，全是
>    天气/应用类，**没有 `transsion.intent.aitips.AITIPS_Express_Pickup`**：
>    `AITIPS_TODAY_WEATHER` / `AITIPS_UNUSUAL_WEATHER` / `AITIPS_TOMORROW_WEATHER` /
>    `AITIPS_COUNTRY_APPS` / `AITIPS_TRANSSION` / `AITIPS_DIANPING` /
>    `com.transsion.atomic.demo.news.SUGGESTION` / `com.transsion.atomic.demo.test.INTENT`。
>    运行时注册表的 8 个 serviceId 在 APK 预置的 155 条里**一个都找不到** —— 完全来自云端。
>
> **主路正是从这两处同时绕开**：直接给 TACS 投一条带完整 `businessData` 的 intent，
> `serviceId=03074` 的 TPK 在 `assets/prebuild_tpk/` 里（`operationStatus=1`），
> TACS 自己会从 APK 复制到 `/data/user/0/com.transsion.launcher3/files/tpk/03074` 并渲染。
> 规则引擎和 MMKV 都不参与。
>
> 历史上 11-14 / 11-15×2 / 11-18 共 4 次插短信真的出过卡，那几次没抓到
> `sendAtomicCard` 那一层，无法判断是走了别的通道还是当时云端配置里还带着 Express 服务
> （当前 `newVersion=20261112174451`）。

> **另一条坑：感知器有 600 秒新鲜度窗口**
> `syncNewSms: freshness filter skipped=1 windowMs=600000` —— 短信 `date` 距设备时间
> 超过 10 分钟就判 stale、`dispatched=0`，而且仍会更新 `lastSmsId`/`lastSmsDate`
> 把后续同日期短信一起堵死。场景的顺序刻意是「先把时间调到 17:16，紧接着就插」，
> `date` 与设备时间一致就不会触发；**但别在 18:00 才去补一条 17:16 的短信**。

> **三个真机上踩出来的硬条件**（少一个就静默失败，日志都不报错）：
> 1. **`appops WRITE_SMS` 必须是 allow**。默认是 reject，这时 `content insert` 照样返回
>    退出码 0、也不打印任何错误，但行根本不落库。场景每轮都会先设一遍再回读校验。
> 2. **必须显式 `--bind 'restricted:i:0'`**。不绑的话 provider 把行标成 `restricted=1`
>    （只有默认短信 App 能读），`SmsDataPercept` 的 `hits` 恒为 0，卡片永远不出。
>    绑 `creator` 没用，provider 会强制改写成 `com.android.shell`。
> 3. **每次触发都要换到下一天**。感知器按 `query=date>lastSmsDate` 增量扫，
>    同一天再插一条 `hits=0`（只在 `maxId==lastSmsId` 时补扫同 id 复用）。
>    场景会自动比对当天已有的短信，发现当天已经插过就自动 +1 天，并在日志里说明原因。
>
> 正文还有一个坑：`--bind` 是「列名:类型:值」三段式，**值里不能出现半角冒号**，
> 否则整条命令报 `Binding not well formed` 并退化成打印 usage。中文模板
> 「请于今日 21:00 前领取」里的 `21:00` 就会踩到，场景里用 `_shq()` 统一转义 `\:`。
>
> **中文正文不出卡**（实测）：`【菜鸟驿站】您的包裹已到站，取件码 8842，请及时领取。`
> 这类正文能让感知器 `dispatched=1`，但桌面只出「探索更多 17 XOS」卡。这张卡不是按
> 「取件码」三个字抽的，而是识别 `code is 3375` 这类英文验证码模式后把数字渲染成
> 「取件码」。目前只有英文 Kilimall 模板验证通过，所以 `DEFAULT_BODY` 固定用它。

**航班出行卡片**（flight_reminder · 出行&快递服务）

> **真实短信链路要先过 `persist.sys.fans.support == "1"` 这道门。** 非 FANS 出厂机
> 以前必然不出卡；现在 root 机由 `trip_environment.ensure_fans_pipeline()` 自动
> setprop 补齐，补不上（没 root）才会失败。详见下方「为什么必须 FANS ROM」里的
> 2026-11-30 更正段。没有 root 的机器仍建议用 mock 直投，三语言都能出卡。

#### 直投主路（`mode=mock`，默认，不需要 FANS ROM）

`scenario_flight.py` 的 `run(..., mode="mock")` 三步：

1. `pm clear com.transsion.launcher3` + `pm clear com.transsion.atomicbrain`
   —— 这张卡的 `mPriority=590000`，默认排在轮播第 2、3 位，不清就滑不到第一屏
2. 把带完整渲染字段的 `MockIntentEvent` 投给
   `com.transsion.atomicbrain/.debug.DebugService`，TACS 按 `serviceId=65376`
   从 APK 预置目录（`assets/prebuild_tpk/com.transsion.atomicbrain.aitips.flightreminder.tpk`）
   加载 TPK 渲染成卡，日志 `loadTPK: dir=.../files/tpk/65376`
3. 回桌面竖向滑轮播找卡，命中即截图

TPK 65376 的 11 个渲染字段（**必须放在 `businessData.data` 里**，放 `cardData` 无效）：

| 字段 | 含义 | 中文示例 |
|---|---|---|
| `tvFlightNo` | 航班号 | `MU9191` |
| `tvFromCityName` / `tvFromTerminal` | 出发城市 / 航站楼 | `上海虹桥` / `T2` |
| `tvToCityName` / `tvToTerminal` | 到达城市 / 航站楼 | `北京首都` / `T2` |
| `tvDepartsTime` / `tvArrivesTime` | 起飞 / 到达时间 | `15:00` / `17:25` |
| `tvCheckIn` | 值机提示（右上角） | `办理值机` |
| `tvSeparator` | 箭头 | `→` |
| `checkInVisibility` / `separatorVisibility` | 上面两项是否显示 | `visible` / `visible` |

命令模板与快递卡完全相同，只换 intent 与字段：

```
am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
  -a brain.intent.action.DISPATCH_EVENT \
  --es action_type mock_json --es data_type MOCK_INTENT \
  --es request_id <任意> --es json_data <BASE64> --ez json_b64 true
```

四个必踩的坑（与快递卡同一套）：
1. **只能 `am start-service`**，不能 `start-foreground-service` —— DebugService 不调
   `startForeground()`，5 秒后抛 `ForegroundServiceDidNotStartInTimeException` 并弹
   「Application Error」抢焦点。
2. **JSON 必须 base64，开关是 `--ez json_b64 true`（布尔）**。明文 JSON 经
   PowerShell→adb→设备 sh 三层解析会被吃掉引号，报 `JSONException: Unterminated object`；
   写成 `--es json_b64` 则 `Bundle.getBoolean("json_b64")` 取到 false，不解码。
3. **`pm clear` 完立刻投会失败**：`Error: app is in background uid UidRecord{... bg:+453ms ...}`。
   `card_inject.inject()` 内置了 4 次重试（等 2 秒 + `monkey` 唤醒包）。
4. **`pm clear launcher3` 后焦点常被通知栏抢走**（`mCurrentFocus=Window{... NotificationShade}`），
   这时怎么滑都滑不到卡。`card_inject.wait_card()` 每轮先确认焦点在 launcher，
   不在就用 `KEYCODE_WAKEUP` → 上滑 → `KEYCODE_MENU` → `cmd statusbar collapse` → `KEYCODE_HOME` 拉回来。

三语言实测（X6766 full 包，每轮 4~5 步 `ok: true`）：
中文 `MU9191 → 办理值机` / `上海虹桥 T2` / `15:00` / `北京首都 T2` / `17:25`；
英语 `MU9191 → Check in` / `Shanghai Hongqiao T2` / `Beijing Capital T2`；
阿拉伯语 `MU9191 ← تسجيل الوصول`（**RTL 下箭头反向**）/ `شنغهاي هونغتشياو T2` / `بكين العاصمة T2`。
分别在第 3、2、4 屏命中。

判定出卡：桌面智慧建议出现 `办理值机`（英 `Check in`，阿 `تسجيل الوصول`）或航班号。
**卡片本体真实像素边界 `(639,238)-(1125,724)`**（1208x2644，即 486x486），
`uiautomator` 给的范围只框住文字，裁图会切掉图标和背景。

#### 真实链路（`mode=sms` / `mode=auto` 的前半段）

用户的原始口径：**起飞时间往前推 24 小时（或 6 小时），把设备时间调到那一刻的前一分钟，
息屏 1 分钟跨过整点，再亮屏上滑解锁**，然后用 sms-mock 技能写一条航班短信进收件箱。

`scenario_flight.py` 的 `_run_real()` 完整实现这条流程：

1. 清空收件箱（**出行卡要求收件箱里只有一条短信**；改签 / 退款 / 延误卡不受此限）
2. `set_system_datetime(起飞前 N 小时前 1 分钟)`
3. `appops set com.android.shell WRITE_SMS allow`
4. 调技能脚本发短信：
   ```
   powershell.exe -NoProfile -ExecutionPolicy Bypass `
     -File D:\Users\admin\.dsh\skills\sms-mock\scripts\send-sms.ps1 `
     -Body "<航班短信>" -Sender 95530 -Serial <设备SN> -SkipRoot
   ```
   （技能脚本自己会 `adb root` 并 throw，非 root 设备必须 `-SkipRoot`；正文里不能有单引号）
5. 息屏 `off_sec`（默认 70 秒）跨过那个整点
6. `KEYCODE_WAKEUP` → 上滑解锁 → 回桌面 → 盯 12 秒找卡

> **为什么必须 FANS ROM**（2026-11-21 字节码级定位）
>
> `rule/engine/flight/FlightManager.isEnabled()`（`classes6.dex` @ `code_off=106648`）：
> ```
> [0] field FeedbackUtils.IS_FANS_ROM      # 静态字段
> [2] if-eqz -> 18                          # false 直接返回 0
> [8] const-string "transsion.intent.aitips.AITIPS_Flight_Reminder"
> [10] RuleManager.shouldSkipByIntentList
> [14] if-nez -> 18
> [16] const/4 v0, #1                       # return true
> [18] const/4 v0, #0
> ```
> 即 `isEnabled() = IS_FANS_ROM && !shouldSkipByIntentList(...)`。
> 而 `IS_FANS_ROM` 在 `FeedbackUtils.<clinit>`（`classes12.dex` @ `code_off=161396`）里定义为
> ```
> "1".equals(SystemProperties.get("persist.sys.fans.support", "0"))
> ```
> `onSmsExtract` / `onChange` / `onRefund` 三者的字节码形状完全一样：
> ```
> [5]  invoke FlightManager.isEnabled
> [9]  if-eqz -> 14      # 不满足直接 return-void
> [11] invoke data/flight/FlightManager.onXxx
> ```
> **非 fans 版 ROM 时它一声不响地 return，连一行日志都不打** —— 这就是「短信提取全绿、
> 然后什么也没发生」的确切原因。`logcat` 里只能看到
> `SmsRegexExtractManager: ... scene=flight extractOk=true` 之后就没有下文。
>
> 装 full 包（`adb install -r -d TransAtomicBrain_full_signed(5).apk`）只解决
> `debug.DebugService` 直投能力，**解决不了这道属性门槛**：门槛读的是 ROM 属性
> `persist.sys.fans.support`，非 root 下 `setprop` 会被 property_contexts 拒绝
> （`Failed to set property 'persist.sys.fans.support' to '1'`）。
>
> **2026-11-30 更正：root 机上这道门槛可以直接补。** `setprop persist.sys.fans.support 1`
> 能成功并落盘 `/data/property/persistent_properties`，`IS_FANS_ROM` 每次现读属性，
> 不重启 atomicbrain 就生效。所以 `scenario_flight` 的真实链路入口现在先调
> `trip_environment.ensure_fans_pipeline(dev, r)` 自动补齐，补不上（没 root）才报错。
> `app/runtime/context.py` 的 `_device_fans()`（10 秒缓存）读到的仍是跑之前的原始状态，只用于前端展示。

`mode=auto`（默认）先走真实链路，没出卡再自动降级直投；
`mode=sms` 只走真实链路（先自动补 fans 属性；没 root 补不上就报错，不会静默降级）。

> **别把「日志说已派发」当成出卡**。`card_inject.wait_card()` 在桌面没滑到卡、
> 但 logcat 里有 `handleTpkIntent` 时会返回一句
> `已派发到智慧建议轮播（未在轮播第一屏）` 且 **`box=None`**。场景里必须用
> `found is not None and box is not None` 才算真的出卡 —— 之前漏了这个判断，
> 让一次没出卡的运行误报成了 `path='sms'` 成功。
> 另外 `tacs_tail()` 必须 `grep -v adbd`：adbd 会把执行过的 shell 命令行写进日志，
> 那条命令行本身就带着 `handleTpkIntent|loadTPK`，不过滤就会命中自己造成误报。

## 航空三张附属卡（易安检 / 行李转盘 / 接驳建议）

航班卡片周围其实还有三张同族卡，都挂在「出行&快递服务」分组下、都是 2×2 的 TPK 卡：

| 场景 id | 卡片 | intentId | serviceId | 预置规则 |
|---|---|---|---|---|
| `airport_security` | 易安检预约 | `transsion.intent.aitips.AITIPS_Airport_Security` | `01468` | 10099（需装支付宝） |
| `baggage_carousel` | 行李转盘 | `transsion.intent.aitips.AITIPS_Baggage_Carousel` | `22568` | **无** |
| `transfer_ride` | 接驳建议 | `transsion.intent.aitips.AITIPS_Transfer_Ride` | `40503` | 10100（航班抵达后发） |

三个模块共用 `scenario_aviation_common.py` 的骨架（`run_card` / `run_generic` /
`reset_tpk_registry`），只有 intent id、serviceId、三语文案、识别关键词四样不同。

### 第一次直投报 `filter by service not found` 怎么办

这是**最常见**的拦路石，而且和卡片本身没关系。日志长这样：

```
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: intentId=...AITIPS_Airport_Security, tpkConfig=null
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: intentId=...AITIPS_Airport_Security, widgetService=null
TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by service not found, intentId=...AITIPS_Airport_Security
```

原因：TACS 宿主 `com.transsion.atomiccore` 的本地 Room 库里只登记了 **133** 条 TPK，
而 APK 的 `assets/prebuild_tpk` 有 **156** 条 —— 缺的那 23 条正好包含这三张卡
（还有 `75932` FLIGHT_VARIFLIGHT、`32792` TRAIN_VARIFLIGHT、`49171` Train_Reminder_China
等）。**TPK 文件本身都在 APK 里，只是运行时没登记。**

解法（`scenario_aviation_common.reset_tpk_registry` 已封装）：

```bash
adb -t <tid> shell "pm clear com.transsion.atomiccore"
# 之后 atomiccore 会自动跑 AssetsTpkDownloader.prebuildTpkToDownloadInfo 重新导入：
#   updateIntentDefinitionFromAssets done. newVersion=20261111001100, newList.size=200
# 清单一恢复 156 条，7 张卡全部可投。
```

注意 `card_inject.clear_atomic()` 只清 `com.transsion.launcher3` 与
`com.transsion.atomicbrain`，**不清 atomiccore**，所以这一步要单独做。
`run_card()` 里已经写了兜底：第一次没出卡就自动重建一次注册表再投。

### 为什么易安检要「装了支付宝才出」

`assets/rule/AITIPS_Airport_Security.json` 的原文：

```json
{
  "rule_id": "10099", "active_abilities": [61], "abilities": [13, 61],
  "logic_type": "AND", "conflict_policy": "DROP",
  "rule_constraints": [
    {"ability": 61, "description": "airport security empty ability",
     "logic": "EQUAL", "value_type": "Int",    "values": ["0"]},
    {"ability": 13, "description": "app installed check ability",
     "logic": "EQUAL", "value_type": "String", "values": ["com.eg.android.AlipayGphone"]}
  ]
}
```

ability 13 是 `AppInstallCheckAbility`。没装支付宝时真机打的是

```
TAB.AppInstallCheckAbility: isAbilityMatch:values=[com.eg.android.AlipayGphone] not match.
TAB.RuleManager: isRuleMatch AND not match:sb=13, ruleId=10099
```

**直投路径不经过规则引擎**，所以本机没装支付宝也能出卡 —— 三语素材就是这么采的。

反编译 `classes8.dex` 的 `AppInstallCheckAbility.isAbilityMatch()` 只有四步：
`getValues()` → 逐个字符串调 `PMUtils.isAppInstalled` → （有 `minVersionCode` 时再比
`PMUtils.getPkgVersionCode`）→ 打 `isAbilityMatch:value=… matched.` /
`isAbilityMatch:values=… not match.`。**全程只有包管理查询，没有任何下载、安装、
应用商店跳转的调用。** 同族的 `AirportSecurityAbility.isAbilityMatch()`（ability 61）
和 `TransferRideAbility`（ability 62）都只有两条指令、恒返回 true —— 所以「装没装」这件事
完全由 ability 13 决定，卡出不出来就看那个 App 在不在本机。

这不是易安检/接驳的特例：`assets/rule/*.json` 里带 ability 13 的规则有 32 条
（`AITIPS_COUNTRY_APPS`→`com.transsnet.store`、`AITIPS_COMMUTE_WIDGET_AMAP`→
`com.autonavi.minimap`、`SPOTIFY_RECENT_HABIT`→`com.spotify.music`、
`DIANPING`→`com.dianping.v1` ……），**「装了某个 App 才出这张卡」是整个引擎的通用设计**，
不是某个 TPK 写死的。

#### 点「立即预约」为什么也不跳

TPK 里 `onClickCard` 与 `onClickReserve` 是**同一个 action**：

```json
{"type": "activity", "action": "android.intent.action.VIEW",
 "uri": "alipays://platformapi/startapp?appId=2021001175631285&page=%2FsubPages%2FeSecurity%2FqueryForm&..."}
```

纯 `alipays://` deeplink。没装支付宝时既没有能接这个 scheme 的 Activity、也没有兜底
网页，所以**点整张卡和点「立即预约」都毫无反应**，不会弹应用商店。
（接驳卡的 `onClickTransit` 是同一机制，`alipays://platformapi/startapp?appId=200011235`；
`onClickTaxi` 则是显式 `componentName` 拉起滴滴的
`com.didi.sdk.app.launch.splash.SplashActivity`，没装同样点不动。）

#### 航班/火车按「始发城市 → 终点城市」自动搜真实班次

易安检、行李转盘、接驳卡、火车卡都不再钉死一趟航班/车次：

- 航班系（`flight_reminder` / `transfer_ride` / `baggage_carousel` / `airport_security`）
  都有 `dep_city` + `arr_city` 两个参数。填了城市对就由
  `scenario_flight_api.prepare` 从离线班次表 `flight_routes.json` 取候选，逐班查
  `/api/flight/detail`，**遇到已取消的班次自动顺延到下一班**；出卡成功的那班会记进
  `state_dir()/flight-last.json`，下次一键运行先试它、它被取消再换，不会永远卡在
  上海→北京那几个写死的候选上。城市对没有航班（如重庆→成都）直接报错并提示改坐火车，
  不会偷偷回退沪京。
- 这四个场景也都支持 `flight_source=manual`（前端「航班信息」下拉切到
  「手动填写测试行程」）：手填航班号 + 航线/起降时刻/航站楼/值机柜台，**接口里查不到
  那趟航班也能造出计划态行程**（`prepare` 的 manual 分支会拿真实接口里的同号航班做底，
  查不到就新建一行，再把用户填的字段覆盖上去）。手填模式不走城市对候选、不会被
  取消状态顺延，也不会写进 `flight-last.json`（手填的航班号未必是这条城市对的真实班次，
  记住会污染下次自动查询的首选）。
- 行李转盘在自动查询模式下会跳过「接口没公布转盘号」的班次，继续试下一班；
  切到手填模式时要求用户自己填「转盘号」，否则明确报错而不是静默换班。
- 火车系（`train_first_show` / `train_change` / `train_transfer_ride` /
  `train_gate_change` / `train_gate`）都有 `dep_city` + `arr_city`。填了就由
  `train_routes.search` 实时查 12306 按站对取车次，再用 `/api/train/status` 逐条验证；
  检票口变更卡还会额外跳过「接口没公布原检票口」的车次。留空则维持原来只认
  `train_no` + `train_station` 的老行为。

#### 抽屉里的「支付宝」参数

`scenario_airport_security.run(trigger_app=..., drop_other=...)` 由
`transfer_apps.resolve_alipay` 执行，三档：

| 取值 | 行为 |
|---|---|
| `""`（默认） | 不动设备，只在日志里说明「直投照样出卡，但真实链路会因 ability 13 不成立而不出卡」 |
| `alipay` | 共享盘 `Alipay_12.12.36.7600_APKPure.xapk` 自动安装（XAPK 走 `install-multiple`），装好后点「立即预约」真能跳 |
| `none` | 卸掉支付宝（`drop_other=1` 时才卸），复现「真实链路不出卡 + 点了没反应」 |

`run_generic` 为此新增了 `prepare(dev, r) -> str | None` 钩子：在 `clear_atomic` 和直投
**之前**调用，返回值不为空就当作本次要投的 pageId。装/卸 App 会弹窗、可能改语言，
所以钩子跑完会重取一次 `device_lang` 与文案。

### 三张卡都不受 fans 门槛限制

用 `dex2.py` 逐方法体 grep `IS_FANS_ROM`：`AirportSecurityIntent`（classes4.dex）与
`TransferRideIntent`（classes4.dex）的 8 个方法里**都没有**这个引用，只有
`rule/engine/flight/FlightManager.isEnabled()` 有。也就是说：

- **只有航班出行卡的真实短信链路**被 `persist.sys.fans.support` 门控（root 机可自动打开）；
- 易安检 / 行李转盘 / 接驳建议的直投完全不受影响；
- 但接驳建议的**规则**是 `FlightManager` 在航班抵达后发出的，所以它的真实链路
  也跟着一起被挡住（规则本身恒满足，问题在上游没人调它）。

### 三语言文案与出卡位置

三张卡的渲染字段（都在 `businessData.data` 里）：

| 卡片 | 字段 |
|---|---|
| 易安检 | `tvTitle` / `tvTerminal` / `tvSubtitle` / `btnReserve` |
| 行李转盘 | `tvFlightNo` / `tvBaggageNo` / `tvBaggageLabel` / `tvFromCode` / `tvToCode` / `tvDepartsTime` / `tvArrivesTime` |
| 接驳建议 | `tvTitle` / `tvSubtitle` / `tvTaxiLabel` / `tvTransitLabel` |

实测出卡屏数（轮播位置每次不同，靠竖滑找）：

| 卡片 | 中文 | English | العربية |
|---|---|---|---|
| 易安检 | 第 6 屏 | 第 3 / 7 屏 | 第 7 屏 |
| 行李转盘 | 第 1 屏 | 第 7 屏 | 第 7 屏 |
| 接驳建议 | 第 7 屏 | 第 7 屏 | 第 6 屏 |

> **英文标题要短。** TPK 的标题只容得下 10 个字符左右：`Easy Security Check` 会被
> 截成 `Easy Securit…`，`Security Check` 变成 `Security Che…`。素材最终用的是
> `Easy Check` / `Subtitle: Book fast screening for your flight`。同理
> `Baggage Carousel` 太长，只留 `Baggage`；`Ride-Hailing` 换成 `Taxi`。
> 阿语副标题也一样 —— 太长会被省略号吃掉，素材用的是短版。

### 认卡的坑：盯卡判据必须用这张卡自己的文案

易安检 / 行李转盘 / 接驳建议这类**附属卡**都复用「真实航班短信 → 出卡」那一段，
但**盯卡判据不能复用**。`scenario_flight._run_real` 默认按「航班号 + 值机」认卡，
对易安检卡（卡面只有「易安检预约 / 查询到待出行航班…/ 立即预约」，既无航班号也无「值机」）
会一路刷 `当前屏不是目标卡：易安检预约 / …`，硬等满整观察窗口才判失败 —— 现场表现就是
「明明已经出卡了，还是说识别不了」。

现在 `_run_real` 支持 `probe_keywords` / `probe_words` / `probe_tag` / `probe_step` 四个可选参数
（不传 = 老的航班值机/延误行为），附属卡请务必传自己的 `CARD_KEYWORDS` 并把 `probe_words=()`。

另外两条同样会导致「出了卡却报没出」：
- **场景跑完必须给 `r.pre_hit` 并 `r.confirm()`。** `app/runtime/confirm.py:_confirm_impl` 只认这两样；
  少了它就跑满 90 秒重扫（重扫会把轮播划走）。`scenario_aviation_common.run_card` 已统一补上。
- **`card_inject.wait_card` 返回的 box 必须是卡片本体框**（`card_probe.card_box()`），
  用 `find_widget()` 的整体框抠图会把「智慧建议」标题一起裁进素材。

### 接驳建议卡的三套 page

TPK 40503 里有三份页面配置，**真实链路按「滴滴 / 支付宝装没装」自己挑**：

| 文件 | 行为 | 真实链路什么时候用 |
|---|---|---|
| `pages/index.json` | 打车 + 公交地铁**都显示** | 两个 App 都装了（直投默认也是这套） |
| `pages/index_taxi_only.json` | `tvTransitLabel` 的 `visibility` = `gone` | 只装了滴滴 |
| `pages/index_transit_only.json` | `tvTaxiLabel` 的 `visibility` = `gone` | 只装了支付宝 |
| —— | **根本不出卡** | 两个都没装 |

挑页的逻辑在 `classes4.dex` 的 `TransferRideIntent.resolvePageId()`，逐条指令是：

```
PMUtils.isAppInstalled("com.sdu.didi.psnger")      → hasDidi
PMUtils.isAppInstalled("com.eg.android.AlipayGphone") → hasAlipay
  hasDidi && hasAlipay → "index.json"
  hasDidi             → "index_taxi_only.json"
  hasAlipay            → "index_transit_only.json"
  都没有               → null   → getCardData 直接 return，不出卡
```

`getCardData()` 里对应的日志串是 `getCardData: no didi/alipay, pageId null` ——
**「两个都没装就不出卡」是写死在业务代码里的判断，不是配置。** 同一段里也没有任何
下载/安装调用（`PMUtils.isAppInstalled` 就是 `getPackageManager().getPackageInfo()` 套了
try/catch），所以「装上滴滴才出打车那半个按钮」这件事，引擎从来不打算替你装。

#### 抽屉里的「用哪个 App 承接」参数

`scenario_transfer_ride.run(trigger_app=..., drop_other=...)` 与
`scenario_train_transfer.run(...)` 由 `transfer_apps.resolve` 执行：

| 取值 | 行为 | 落到哪一页 |
|---|---|---|
| `""`（默认） | 只看现状、不装不卸（＝真实链路行为），日志里报当前两个 App 的状态 | 按现状算 |
| `didi` | 确保有滴滴、`drop_other=1` 时卸掉支付宝 | `index_taxi_only.json` |
| `alipay` | 确保有支付宝、`drop_other=1` 时卸掉滴滴 | `index_transit_only.json` |
| `both` | 两个都确保装着 | `index.json` |
| `none` | `drop_other=1` 时两个都卸 | `index.json`（但真实链路此时不出卡） |

> 共享盘 `\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk` 里两个包都有：
> 支付宝是 XAPK（`Alipay_12.12.36.7600_APKPure.xapk`，`install-multiple` 两个分包），
> 滴滴是单 APK（`Didi_8.0.20_arm64.apk`，76449476 字节）。`ensure_didi()` / `ensure_alipay()`
> 都能自动装；装不上才抛 `UiError` 并报共享路径与 `_zip_broken` 根因。
> 不想动设备也能看「只有打车」这一页 —— 走下面两个 UI 变体场景，它们只把 `cardData.pageId` 换掉。
>
> **实测（X6765 / 中文）**：只装支付宝、`trigger_app=""` 时 `resolve()` 现算出
> `index_transit_only.json`，出卡文案「接驳建议」，与真实链路一致；只装滴滴时同理走
> `index_taxi_only.json`。两个都没装时直投仍按 `index.json` 画出来（真实链路此时不出卡）。

| 场景 id | pageId | 版式 |
|---|---|---|
| `transfer_ride` | 按 `trigger_app` / 现状 | 主场景，默认 `index.json` |
| `transfer_ride_taxi_only` | `index_taxi_only.json` | 底部只剩「打车」，公交地铁 `gone` |
| `transfer_ride_transit_only` | `index_transit_only.json` | 底部只剩「公交地铁」，打车 `gone` |

前两个变体挂 `scenario_transfer_variant.py`（`hidden={"variant": ...}`），**只换 page、不动设备**；
`transfer_ride` 本体挂 `scenario_transfer_ride.py`，会按 `trigger_app` 真去装/卸 App。

真机 dump 验证过两张变体页的控件树：`taxi_only` 里只有 `接驳建议` + `打车`、`transit_only` 里
只有 `接驳建议` + `公交地铁` —— 缺失的那侧确实是 `gone`，不是被裁掉。`index.json` 那次 dump 时
轮播已经翻走（`wait_card` 命中后控件树被回收，`dump` 里一个文案都没有），所以「两个按钮都在」
这一条以真机截图为准，不拿那次 dump 当证据。

#### 航班抵达卡的真实链路（2026-12-01 重写）

`mode=real` 不再是「硬编码 FM9101 + 写条短信就赌它出卡」，而是和行李转盘同一套骨架：

1. `flight_api.prepared_data(phase="checkin")` 准备计划态 PUSH（自动查询或手填行程）；
2. 调到起飞前 6h1min 写航班短信，等手机自己 `queryOnce` 把行程记下来（见下面「等 PUSH 的窗口」）；
3. 把同一份 payload 置 `FlightState="到达"` 再写一次并回读；
4. 同日调到「到达 + 6 分钟」，回桌面等 `FlightManager` 自己发卡，`card_probe` 轮播找卡入
   库，跑完 finally 恢复服务端原数据。

**识别关键词必须是 `flight_arrived`「航班已抵达」，不是 `card_title`「接驳建议」。** 原生卡的标题
来自 TPK i18n 的 `flight_arrived`；`接驳建议` 只有直投（我们自己往 `tvTitle` 里填）时才出现。
第一版只按「接驳建议」找，真机跑满 120 秒认不到卡，而日志里卡其实 `action=hide` 出现过。
现在 `PROBE_KEYWORDS` 首项是「航班已抵达」，按钮词（打车/公交地铁）**故意不放进**识别条件 ——
它们在别的出行卡里也常见，拿来当判据会截错卡。

**等 PUSH 的窗口是 75 秒（`PUSH_WATCH_SEC`），不是 40 秒。** 短信写入后固件会先自己
`queryOnce` 一轮，偶尔先拿到一版 `dataUpdateSource=QUERY` 的数据并判 `Stale(source=QUERY)`
拒收，隔十几秒重查才认我们写的 PUSH。等待期间看到 Stale 会把计划态覆盖再写一次刷 TTL；
超时报错会带上 `scenario_flight._sms_failure_hint` 的解释，不再只甩一段 logcat。

## 火车待出行接驳卡片（train_transfer_ride）

**这不是一张新卡 —— 它是接驳建议 TPK `40503` 的火车变体。**

「火车将发车」这句文案本来就写在接驳建议 TPK 自己的 `i18n/zh-CN.json` 里：

```json
{"strings": {
  "card_title": "接驳建议",
  "flight_arrived": "航班已抵达",
  "choose_transfer": "可选择适合你的接驳方式",
  "train_arrived": "火车将发车",
  "choose_transfer_train": "可选择适合你的抵达方式",
  "taxi": "打车",
  "transit": "公交地铁"}}
```

`i18n/en-US.json` 对应 `train_arrived:"The train will depart"`、
`choose_transfer_train:"Choose the arrival method that suits you"`。
TPK 文件在 `D:\代码\.dsh-tmp\apkprobe\tpks\com.transsion.atomicbrain.aitips.flightshuttle.tpk`。

所以火车版 = **同一个 TPK 40503 / 同一个 intentId，只是把 `tvTitle` 填成
「火车将发车」、`tvSubtitle` 填成「可选择适合你的抵达方式」**。不需要新 TPK，
也不需要新的 intentId。

| 项 | 值 |
|---|---|
| 场景 id | `train_transfer_ride`（默认真实链路；两个接驳 App 都没装时自动装滴滴。下文「为什么不做真实链路」是 2026-11 之前的旧口径） |
| intentId | `transsion.intent.aitips.AITIPS_Transfer_Ride` |
| serviceId | `40503` |
| 渲染字段 | `tvTitle` / `tvSubtitle` / `tvTaxiLabel` / `tvTransitLabel` |
| 模块 | `scenario_train_transfer.py`（复用 `scenario_aviation_common.run_generic`） |
| 分组 / 图标 | 出行&快递服务 / `train` |

### 三语文案

| 字段 | 中文 | English | العربية |
|---|---|---|---|
| `tvTitle` | 火车将发车 | The train will depart | سيغادر القطار |
| `tvSubtitle` | 可选择适合你的抵达方式 | Choose how you arrive | اختر وسيلة الوصول |
| `tvTaxiLabel` | 打车 | Taxi | سيارة أجرة |
| `tvTransitLabel` | 公交地铁 | Transit | النقل العام |

> **英文必须缩短，别照抄 i18n。** TPK 的副标题只有两行、按钮宽度也固定，
> 直接抄 `Choose the arrival method that suits you` 会渲染成
> `Choose the arrival method that suits…`，`Ride-Hailing` 会变成
> `Ride-Haili…`。最终用的是 `Choose how you arrive` / `Taxi`。
> 中文和阿拉伯语照抄原文即可，宽度够。

### 为什么当年不做真实链路（2026-11-30 已过时）

> 下面这段是这台机器还没 root 时的结论，现在默认值已经改成 `mode=real`：
> `ensure_fans_pipeline()` 会自动 setprop，`transfer_apps.ensure_real()` 会在
> 滴滴/支付宝都没装时自动装滴滴，真实链路实测 54 秒出卡。保留这段是因为它解释了
> 那四条 `skip` 日志的出处，排查时还用得上。

火车那条真实链路（`AITIPS_Train_Reminder` / `36092`）在 `TrainManager` 里同样被
`persist.sys.fans.support` 挡死，反编译出来的日志串有四条：

```
updateTrainInfo:skip not fans rom.
refreshTrainStatus:skip not fans rom.
saveTrainData:not fans rom,but 12306 train.
transferRide:skip later fans trip trainNo=
```

当时这台测试机该属性为空、又没有 root，所以真实短信链路必然不出卡。
（2026-11-30 更新：X6765 上 root 可直接 setprop 打开，已有 `ensure_fans_pipeline` 自动补齐，
这条结论对 root 机不再成立。）
**直投不受影响** —— `TransferRideIntent` 本身不含 `IS_FANS_ROM` 引用
（只有 `FlightManager` 与 `TrainManager` 有）。

### 实测

设备 Infinix X6766（`ro.build.version.sdk=37`，已装 full 包）：

| 项 | 结果 |
|---|---|
| 出卡位置 | 第 3 屏（中文 / English / العربية 一致） |
| 卡片本体 | `(611,213)-(1153,801)`，与接驳建议卡完全相同 |
| 单轮耗时 | 约 31 秒 |
| 成功率 | **8/8 = 100%**（中文连跑 8 次） |

```bash
python scenario_train_transfer.py --wait-sec 40 --serial <SN>
```

### 采图必须用命中帧

这次踩过一个坑值得记下来：`wait_card` 返回后再单独 `screencap`，中间隔的
几百毫秒足够让智慧建议小部件轮播翻走 —— 第一版英文素材截到的其实是
**轮播切过来的航班卡（TV6402 办理值机）**。

正确做法是把截屏挂在 `Runner.shot` 钩子上：`find_card_by_swipe` 的顺序是
「dump → 命中 → `r.shot(tag)` → return」，`shot` 被调用那一刻画面还是那一帧。

```python
class R:
    def shot(self, tag):
        adb("shell", f"screencap -p -d {MAIN_DISPLAY} /sdcard/_hit.png")
        adb("pull", "/sdcard/_hit.png", path)
```

> `MAIN_DISPLAY` 从 `dumpsys SurfaceFlinger --display-id` 拿。X6766 有两个
> display（主屏 `4630946578623132546`、SPIDEV 副屏 `4630946705400921729`），
> `screencap` 必须带 `-d`，否则报 `Display Id '0' is not valid` 或拿到空白图。

## 卡片变体：同一个 TPK 换 page（检票口变更 / 航班延误）

「火车检票口变更」和「航班延误」**都不是新卡**，它们是既有 TPK 的另一个
page —— 卡片底部那个橙黄小方块（「变更」/「延误」）本来就是 TPK 里画好的，
只要让 TPK 渲染对应的 page 就会出现。

### 机制：载荷顶层发 `cardData.pageId`

```python
payload = {
    "intentId": intent_id,
    "intentTimestamp": stamp,
    "code": 0,
    "serviceInstanceId": intent_id,
    "businessData": {"data": {"intentID": intent_id, **data}},
    "cardData": {"pageId": page_id, "updateTime": stamp},   # ← 切页就在这里
    "dataVersion": 1,
    "intentParams": {},
}
```

`cardData` 与 `businessData` **平级**，都在顶层 —— 放进 `businessData.data`
里不会生效（那边只认渲染字段）。这一条在 `card_inject.build_payload()` 里的
写法是：

```python
if page_id:
    payload["cardData"] = {"pageId": page_id, "updateTime": stamp}
```

`inject(dev, r, intent_id, data, *, page_id=None, ...)` 把它透传下去。

这不是猜的 —— `TrainChinaCardPublisher.sendGateTrainIntent(JSONObject, Z)`
的字节码就是按那个 `Z` 布尔挑页名：

```
[147] if-0x38 -> 152
[149] const-string "index_ticket_gate_change.json"
[151] goto -> 177
[152] const-string "index_ticket_gate.json"
[154] invoke TrainChinaCardPublisher.getCardData
```

接着 `getCardData(Ljava/lang/String;)Lorg/json/JSONObject;` 里第一件事就是
`JSONObject.put("pageId", <pageId>)`，然后 `put("updateTime", ...)`、
`JsonDataParser.INSTANCE.addCallingPackage("com.transsion.atomicbrain")`、
`put("options", ...)`。我们直投时手工复现的就是这四步。

### 检票口变更的正式环境流程（2026-12-17 改）

前端 `train_gate_change` 默认 `mode=real`，由 `scenario_train_gate_api.py`
直接请求**正式**服务，不再使用测试环境，也不再调用 `/internal/test-data/train`
测试覆盖接口（正式环境没有该接口）。可填车次、出发站、出发日期；
新检票口参数已删除——正式环境只认车站实际发布的检票口。日期留空使用手机当前测试日，
不自动顺延、更换测试日。

流程：`ensure_prod_cloud` 切到并确认正式云环境 → `require_device_network` 检查默认网络与
正式域名解析 → `_ensure_tacs_train_intent` 确认 TACS 意图定义表有
`AITIPS_Train_Reminder_China` 行（缺行时 `pm clear com.transsion.atomiccore` 重建） →
`POST /api/train/status` 取得计划发车时间及原检票口 → 发车前183分钟写 12306 短信（SmsMock）
→ 等手机日志确认原检票口 → 到发车前180分钟确认常态卡记录了原检票口 → 调时到 90/90/75 分钟
系统广播刷新窗口 → 观察到正式环境公布的新检票口（`parseTrainStatus` 的 `gate`）→ 轮播里
识别带车次、新检票口与「变更」标记的卡。

**TACS 意图定义会被云端清单整表替换删行**（2026-12-17 X6765 实测）：缺
`AITIPS_Train_Reminder_China` 行时派发日志直接
`handleCreateOrUpdateIntent: filter by intentDefinition` 丢弃，卡片永不出——
即使 `parseTrainStatus` 已读到新检票口且 `gateChangeCard=true`。
`pm clear com.transsion.atomiccore` 会清掉 assets 版本标记，TACS 下次启动从 APK assets
重建两张表（实测 `result=0 → result=1`）；清的是渲染层 atomiccore，不是 atomicbrain，
行程与频控不受影响。但 `intent_limit_info` 在 atomiccore 的数据库里，所以重建必须在
`train_quota.prepare_run` 读额度之前做。

2026-12-01 修正的两处坑（都会表现成“链路全跑完但没出卡”）：

- **覆盖接口有两个缓存键，必须都写。** 带 `status=dep` 落
  `train:variflight:station:<站>:<日期>:<车次>:dep`，不带 `status` 落同一前缀的 `:ALL`。
  写哪个只覆盖哪个，手机端用哪个不确定；现在两个键各写一次再分别回查。
  回滚同理：**用查询响应做“恢复体”会把覆盖值恢复回去**，必须显式写回真实检票口。
- **失败必须分四类报，不能统一报“未识别到新检票口”。** 轮询里除了 `card_probe`，
  还解析 logcat 作为独立证据：`gate_read()` 取 `parseTrainStatus: data=` 里的
  `gate`/`shown_gate`，`trip_dropped()` 认 `outside window`/`removeTripByKey`/
  `checkTrain:invalid`。于是四种文案分别是：日志已 `gateChangeCard=true`（卡发了但没识别到）→
  手机仍拿旧口（另一个缓存键或没连测试环境）→ 行程被原生窗口清掉（不会再发请求）→
  根本没 `parseTrainStatus`（短信行程没入库或测试日不匹配）。
  最典型的误判是“行程被清理”：服务端覆盖一直有效，但手机 `TRAIN_SET` 里没有这趟车，
  它压根不发请求，旧代码却报“未识别到新检票口”，看起来像卡片识别问题。
- `getCloudEnv` 在无 `com.transsion.permission.atomiccore.safe` 的机器上抛 SecurityException
  （如 TECNO_LK7k），这种情况单独报“adb shell 无权读取环境”，不要误报成“手机在用生产环境”。
2026-12-03 补的两条真机结论（X6765 实测，改这条链路前务必先看）：

- **TACS 日限 2 次是「下发次数」不是「运行次数」，一张变更卡要吃掉 2 次。**
  原生先发常态卡、再把 `gateChangeCard=true` 的变更卡发一次，两次都算同一个
  `AITIPS_Train_Reminder_China`。次数不够时的日志是
  `I/TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: filter by limit,
  intentId=transsion.intent.aitips.AITIPS_Train_Reminder_China 2 in day`——
  第二次被丢弃，轮播里永远没有变更卡。所以 `train_quota.needed_slots()` 让
  `train_gate_change` 要求 `used + 2 <= 2`（即当天必须还剩 2 次），
  只剩 1 次就顺延，顺延查不到车时明确报「本次运行需要 2 次下发」，不要当成选车失败。
- **测试环境只有「当天」公布检票口，因此「额度满 → 顺延次日」永远选不出车。**
  2026-12-03 当天各车都有 `ticketChecker`；12-04 一律 `status=SUCCESS` 但
  `ticketChecker`/`estDeptime` 全空；12-05 起直接 `FAILED`「火车正晚点查询失败」。
  遇到满额不要反复重试次日，先清掉手机上的 `intent_limit_info` 记录再跑当天。
- **残留行程会让同一趟车永远出不了变更卡。** 上一轮把 `shown_gate` 改成目标检票口后，
  原生 `republishIfChanged:skip ... shown=13A13B current=13A13B` 直接判定没变化，
  `wait_for_main_card` 也永远等不到「展示记录 == 原检票口」。`run()` 现在会在写新短信前
  调 `_clear_stale_trip()`：先 `_wipe_train_sms` 删同车次短信，再
  `_purge_train_set`（推 +400 天 + TIME_TICK）把 TRAIN_SET 清到 0，然后重写行程。

仅限国内火车管线 `persist.sys.fans.support=1`。没有原检票口时明确报错，不自动换日期/车次。
如服务端需要鉴权，可在启动后端前配置 `TRAIN_TEST_API_TOKEN`，不把令牌放入表单。
`mode=mock` 仍保留原来的页面直投调试方式。

火车首次展示、改签、接驳、常态检票口的 `real/sms` 入口由 `scenario_train_sms.py`
统一处理。`sms_mock.py` 复现 SmsMock.exe 内嵌 `send-sms.ps1`：UTF-8 无 BOM 临时
shell 脚本推到手机，按设备时间写入 `sms/inbox`，包含 `date_sent/read/seen/type/restricted=0`。
只删除本轮临时脚本，不清空用户短信收件箱。
如果本机安装 sms-mock skill，统一入口优先用该 skill 的 `-BodyFile` 写入（UTF-8 无 BOM），
不传 `-Cleanup`，先确认 root 再传 `-SkipRoot`；脚本失败直接报错，防止回退重复写入。
航班值机提醒默认 sms，旧 auto 参数也按 sms 执行，不再回退直投。默认6小时前窗口；
24小时前窗口需明确填写次日起飞日期，使触发点仍在手机当前测试日。
实机 17.00.00.122 排查：`Stale(source=QUERY)` 表示 `/api/flight/detail` 返回的
`data.dataUpdateSource` 不是 PUSH，与每日频控耗尽无关；`dataSource=VARIFLIGHT`
不能替代 PUSH。测试环境也需要订阅回调数据，仅写短信无法保证服务器返回 PUSH。
本机固件还要求首次行程入库不晚于起飞前6小时；晚入库不会补发该窗口的值机提醒。
默认短信改为“航班号，完整日期 时间，航线。”，避免旧格式让到达地正则吞掉年月，
将2026年11月26日错误解析成2027年1月26日。测试业务接口可以模拟 PUSH/计划状态，
它仍由原规则出卡，但不代表收到供应商真实推送。航班值机提醒的一键运行已接入该流程：
自动查询真实航班（航班号留空按候选池逐个查）或手动填写航线/时间/值机柜台；先保存原响应，
调用测试接口准备 PUSH/计划态并回读，再经 SmsMock 写短信、同日调时跨节点、确认桌面。
成功、失败、用户停止均在 finally 中恢复服务端原业务字段并回读；恢复文件保存在
`%APPDATA%/phone-remote/flight-api-recovery/`，异常退出或恢复失败时保留原响应供恢复。
手动行程是测试数据；自动查询也会临时模拟未起飞状态。已有行程/点击/频控状态不改写，
达到设备频控或原行程不满足窗口时仍会失败，不换日、清缓存或回退直投。
航班取消只认 `FlightState` 文案（含“取消”/“Cancel”）：实测 `FlightCancelTime` 与
`FlightStateNum` 当天都是 None，按这两个字段判会漏掉“提前取消”。自动查询时已取消的候选
记入 skipped 并继续查下一班（`scenario_flight_api.DEFAULT_CANDIDATES` 八班，也可显式填航班号
插到最前）；因此填了具体航班号但它当天取消时，出的是下一班的卡，不是报错。候选全被取消
才报错，并在文案里指路“航班信息改成手动填写测试行程”。
`/api/flight/detail` 只支持按航班号查询，不带 `flightNo`（或按城市/时间）一律 400，
没有“搜当天某城市所有航班”的入参，候选池是唯一可行的自动搜寻方式。
所有火车/航班短信运行均保留频控：不发 CLEAR_TRAIN_CHECK、不初始化或重启 brain、
不在失败后刷新桌面/清缓存/自动换日。移除了触发次数与自动重试/日期顺延选项。
短信测试还会检查手机的默认网络和测试域名解析：电脑查询成功不代表手机联网，
Wi-Fi 开关打开但未连接时，TrainChinaUtils 会立即返回 fetchTrainStatus:onError。
检票口变更遇到 saveTrainData:has cache 时不会删行程；正常进入 -180 分钟节点，
等待原生 checkTrain 刷新 gate/shown_gate，确认原检票口后才修改服务端的新检票口。
行李转盘已改为短信感知：查询真实航班/转盘号，测试 PUSH 计划态入库，再模拟 ARRIVED，
同日调到到达后6分钟，跨过原生轮询节点；需要非空 BaggageID，结束后恢复服务端原响应。
它由当前固件 FlightService 的原生领域分支发布，不依赖独立的规则 JSON，也不直投卡片。
航班延误也已接入短信：测试 PUSH 设为延误，保留计划时间并增加预计起降时间，
按预计起飞前6小时跨节点，要求桌面同时命中航班号与“延误”标记，结束恢复服务端。
值机/延误写入前只读 MMKV 有效区的最后 flight_trips，不会扫描过期尾部当作当前状态；
明确填写晚入库的航班会直接报出首次入库及节点时间，自动选择仅跳过业务时间不合格候选，
遇到点击、关闭或规则频控仍停止，不换航班绕过。新短信不会重建旧行程的 createdAt。
若 SmsDataPercept 明确报告本条短信 bulk-import skipped dispatch，则补写同一短信一次；
仅处理尚未投递感知的写入，不针对规则/频控失败重写，不清理短信或服务状态。

卡片数据页增加平均耗时、失败次数排名、24小时活跃度；运行记录支持搜索、结果筛选、
分批查看更多与导出筛选结果。趋势时间轴放大手柄，提供日期输入和快捷范围，
拖动期间延后后台数据重绘，切换趋势模式保留已选日期范围。
成功、失败收尾均保留本轮设备时间，避免自动校时跨日；恢复校时仍可由用户手动执行。
改签必须保留第一趟，再写入不同车次的“改签成功”短信；G12 10:00/G14 11:00
真机验证：07:00展示G12，写G14后10:01展示G14。10:01距11:00是59分钟，
因此按“第一班发车后、第二班临近发车”窗口处理，并非严格的第二班发车前3小时。
火车、航班与其附属卡在前端检测到 `root.is_root=false` 时统一置灰，后端同时检查
`adb shell id` 的 uid=0，防止绕过前端门禁。首次展示/改签中文素材已用本次真机卡面重新裁切。

### 两张卡的参数对照

| | 火车检票口变更 | 航班延误 |
|---|---|---|
| TPK | `trainreminder_China` **49171** | `flightreminder` **65376** |
| intentId | `transsion.intent.aitips.AITIPS_Train_Reminder_China` | `transsion.intent.aitips.AITIPS_Flight_Reminder` |
| 变体页 | `index_ticket_gate_change.json` | `index_depart_delay.json` |
| 常态页 | `index_ticket_gate.json` | `index.json` |
| 黄方块控件 | `tvGateChangeChip`（id 属性写成 `"tvStatus"`） | `tvStatus` |
| 方块定位 | `layout_constraintStart_toEndOf=@id/tvGateNo` | `layout_constraintStart_toEndOf=@id/tvDepartsTime` |
| 背景色 | `#33FF5F0F`（20% 透明橙） | `#33FF5F0F` |
| 文字色 | `#FF5F0F` | `#FF5F0F` |
| 图标 | `@tpk/assets/images/change.png`（236 B） | `@tpk/assets/images/delay_22.png` |
| 圆角 / 字号 | `cornerRadius=3dp` / `textSize=9dp` | `cornerRadius=3dp` / `textSize=8dp` |

> **火车卡要认准 49171。** `assets/prebuild_tpk` 里有三个火车 TPK：
> `36092` = `AITIPS_Train_Reminder`、`49171` = `AITIPS_Train_Reminder_China`、
> `32792` = `TRAIN_VARIFLIGHT`。「检票口 + 变更方块」这套页只存在于 **49171**。

### 变体页与常态页的差异

两张卡都只差 data 块里的几个字段，页结构完全一样：

```
变体: delayVisibility=visible   delay_bg_color=#33FF5F0F
      delay_text_color=#FF5F0F  delay_22_image=<图片>
常态: delayVisibility=gone      delay_bg_color=#00000000
      delay_text_color=#00000000 delay_22_image=""
```

航班延误页还额外把 `checkInVisibility` 与 `separatorVisibility` 设成 `gone`
—— 延误了就不再给「办理值机」入口，也不画那条分隔线。

### 检票口常态：同一张卡的另一半（场景 `train_gate`）

火车检票口这张卡实际上是**两种形态**，版式逐像素一致，只差 B15 右边那个橙黄
「变更」小方块画不画：

| | 场景 | 页 | data 块 |
|---|---|---|---|
| 变更（有黄块） | `train_gate_change` | `index_ticket_gate_change.json` | `delayVisibility=visible` + 橙底橙字 + `change.png` |
| **常态（无黄块）** | **`train_gate`** | **`index_ticket_gate.json`** | **`delayVisibility=gone` + 全透明 + 空图串** |

真实链路里 `TrainChinaCardPublisher.sendGateTrainIntent(JSONObject, Z)` 的 `Z`
就是这个开关：12306 短信解析出车次与检票口之后，**第一次出卡走常态**
（`Z=false`），只有检票口真的变了才补一张「变更」（`Z=true`）。所以常态不是
「另一张卡」，而是同一张卡先出现的那一版。

跑法（`app/runtime/registry.py` 里把 `change: False` 放进场景的 `hidden`，由
`_allowed_params` 自动带成默认值，前端不用多一个开关）：

```bash
python scenario_train_gate.py --normal --serial <SN> --wait-sec 40
```

```python
# 后端 / 前端走场景 id 即可
POST /api/scenario/train_gate  {"serial": "...", "wait_sec": 40}
#   → params 回显里能看到 "change": False
```

认卡关键词要换：常态卡上没有「变更」两个字了，只能靠 `("D7923", "检票口")`
（英文 `"Ticket gate"`、阿语 `"بوابة التذكرة"`）。**不要用「检票口」单独判**——
两种形态都有这三个字，会截错。

### 渲染字段

火车检票口变更（`businessData.data`）：

```python
{"tvTrainNo": "D7923", "tvDepartsTime": "09:30", "tvFromCode": "重庆西",
 "tvGateNo": "B15", "tvGateLabel": "检票口", "tvChangeLabel": "变更",
 "delayVisibility": "visible", "delay_bg_color": "#33FF5F0F",
 "delay_text_color": "#FF5F0F",
 "delay_22_image": "@tpk/assets/images/change.png"}
```

航班延误：

```python
{"tvFlightNo": "MU9191", "tvFromCityName": "上海虹桥", "tvFromTerminal": "T2",
 "tvToCityName": "北京首都", "tvToTerminal": "T2", "tvDepartsTime": "15:00",
 "tvArrivesTime": "17:20", "flightDelayedLabel": "延误",
 "delayVisibility": "visible", "delay_bg_color": "#33FF5F0F",
 "delay_text_color": "#FF5F0F",
 "delay_22_image": "@tpk/assets/images/delay_22.png",
 "checkInVisibility": "gone", "separatorVisibility": "gone"}
```

> 两个 TPK 都**只有 `zh-CN.json` 与 `en-US.json`，没有阿语 i18n**。
> 中文/英文能照抄 TPK 里的键值，阿语得自己填 —— `DELAY_LABEL` 与
> `scenario_train_gate.CARD_TEXTS["ar"]` 里就是这么来的。

### 只能直投：真实链路全被 fans 挡着

用户问过「是不是需要再写入短信才行」。答案是**不需要，而且写了也没用**：

火车卡四条真实入口全部带 fans 判定 ——

```
updateTrainInfo:skip not fans rom.
refreshTrainStatus:skip not fans rom.
saveTrainData:not fans rom,but 12306 train.
transferRide:skip later fans trip trainNo=
```

航班延误分支同理，走的是 `FlightManager.isEnabled()`，第一道门槛就是
`persist.sys.fans.support == 1`。所以在既非 FANS 版、又没有 root 的机器上，
**直投是唯一路径**；root 机由 `ensure_fans_pipeline` 自动补属性，真实链路可走。

顺带说一句：`D:\Users\admin\.dsh\skills\sms-mock\SKILL.md` 里完全没有提到
「检票口变更」或「延误」这两种场景 —— 它只讲通用的短信感知链路，
`samples/` 目录实际也是空的。

### 实测（设备 Infinix X6766 `ro.build.version.sdk=37`）

| | 火车检票口变更 | 火车检票口常态 | 航班延误 |
|---|---|---|---|
| 出卡位置 | 第 2 屏 | 第 2 屏 | 第 3 屏 |
| 单轮耗时 | 约 26 秒 | 约 27 秒 | 约 31 秒 |
| 成功率 | **5/5 = 100%** | **后端一键运行 1/1 命中** | **5/5 = 100%** |
| 卡片本体 | `(611,213)-(1153,801)` | 同左 | 同左 |
| 卡面裁切 | `(639,238,1125,724)` | `(639,241,1125,727)` | 同左 |

```bash
python scenario_train_gate.py --wait-sec 40 --serial <SN>     # 火车检票口变更
python scenario_train_gate.py --normal --wait-sec 40 --serial <SN>   # 火车检票口常态
python scenario_flight.py --mode mock --variant delay \
       --wait-sec 40 --serial <SN>                            # 航班延误
```

### 采图的两个坑

1. **裁切框必须用卡片本体 `(639,238,1125,724)`**，不能用 `wait_card` 返回的
   `box=(611,213,1153,801)` —— 后者是「智慧建议」控件的整体框，底部还带着
   「智慧建议」那行标签，裁出来会多一条字。第一版 `train_gate_change_zh.png`
   就是这么报废的（107943 B → 修正后 91866 B）。
2. **关键词必须用这张卡独有的文案**。第一次跑航班延误时用了「重庆」，结果
   命中了上一轮残留的火车卡（那卡上也有「重庆西」），截到的是火车卡。
   换成 `("MU9191", "延误")` 才对。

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

## 最近音乐卡片（BoomPlay）

`boomplay_recent_music`，分组 `BoomPlay`。按需求的做法拆成 7 步：

1. 频率控制校验（每天最多 2 次 / 触发后 2 小时冷却）
2. 需要时把系统时间往后拨（`2h` = 2 小时后，`next_day` = 隔天，`skip` = 不拨）
3. 进 Boomplay，随机播放一首歌约 10 秒
4. 回桌面，发 `AppSuggestEvent`（最近播放音乐卡片）
5. 打开系统蓝牙开关 + 发 `HEADSET_PLUG`（模拟连上蓝牙耳机，没有耳机也照发）
6. 等卡片出现，回桌面首页确认
7. 记账（`boomplay_music_state.json`，不入库、不进 git）

mock 投递是**双通道**的：

```bash
# 通道 1：DemoHost 的 .RuleMockService（要装 com.example.tpk.client）
adb shell am start-service --user 0 \
  -n com.example.tpk.client/.RuleMockService \
  -a "core.intent.action.DISPATCH_EVENT" \
  --es "data_type" "AppSuggestEvent" --es "action_type" "listener" \
  --es "json_data" '{"app_list":["com.afmobi.boomplayer"]}'

# 通道 2：老固件的 TransAtomicBrain（.debug.DebugService 还在时才可用）
adb shell am start-service --user 0 \
  -n com.transsion.atomicbrain/.debug.DebugService \
  -a "brain.intent.action.DISPATCH_EVENT" \
  --es "data_type" "HEADSET_PLUG" --es "action_type" "listener" \
  --es "json_data" '{"state":1,"type":1}'
```

> **两条通道都统一用 `am start-service`，不要用 `am start-foreground-service`。**
> 后者对 atomicbrain 会在 5 秒后抛 `ForegroundServiceDidNotStartInTimeException:
> Context.startForegroundService() did not then call Service.startForeground()`，
> 然后弹「Application Error: com.transsion.atomicbrain」把桌面焦点抢走（X6765 实测已复现）；
> 对 RuleMockService 虽然能跑通，但没有必要冒前台服务超时的风险。
>
> **LK7k / X6765 上通道 2 不存在**：`cmd package query-services --brief -a
> brain.intent.action.DISPATCH_EVENT` 返回 `No services found`，所以事件类 mock
> （AppSuggestEvent / HEADSET_PLUG）在这些机器上只能走通道 1；而渲染数据类直投要走
> 下面「直投 render data」那条 `MOCK_INTENT` 通道。
>
> 代码里不用手写这套判断：`card_inject.resolve_channel()` 会按上表顺序探测，
> 挑到能用的那条返回 `(组件, action)`；DemoHost 缺失时先自动从共享盘装。

投递有没有送达，看 logcat 的 `TAB.DebugService: onAction:ACTION_DISPATCH_EVENT`
（通道 1 则是 `TAB.RuleMockProvider: call method=dispatchEvent`）。

### 出卡规则（已从规则引擎读出）

发一条 mock 事件后 `logcat` 会打印每条 rule 的每个 ability 判定，是唯一的真值来源。
这张卡对应 **`rule_id=10022`，开关 `atomic_switch_item_boomplayer_recent`**：

| ability | 类型 | 条件 |
|---|---|---|
| 9 | `AppSuggestAbility` | `values=[com.afmobi.boomplayer]`，`app_rank=2` → `app_list` 前 2 位里要有 boomplayer |
| 13 | `AppInstallCheckAbility` | 该包已安装 |
| 21 | `MinTimeIntervalAbility` | `type=HOUR, value=2` → 2 小时冷却 |
| 22 | `DayCountAbility` | `value=2` → 每天最多 2 次 |
| 25 | `PermissionCheckAbility` | `com.transsion.atomicbrain.action.BLUETOOTH` |

第 21、22 条正好就是需求里的频率控制（2 小时冷却 / 每天 2 次），代码里那套
`_freq_guard` / `_freq_record` 是跟它对齐的，改时间再触发的流程（2 小时后 / 隔天）
也是为了绕过这两条。

`app_rank=N` 的语义是「白名单 app 必须落在 `app_list` 的**前 N 位**」，
实测三种组合验证过：`["com.shazam.android"]`（size 1）match、
`["com.afmobi.boomplayer","com.shazam.android"]`（shazam 在 index 1）match、
`["boomplayer","boomplayer","com.shazam.android"]`（shazam 在 index 2）not match。

### 真实规则链路出不了卡：卡在 BoomPlay 自己的播放记录

两台机器上 `logcat` 都显示规则走完了 ability，但 `RuleManager` 仍判
`isRuleMatch AND not match:sb=9,13,21,22,25, ruleId=10022`。
LK7k 上装好 BoomPlay 后更明确：`BOOMPLAY_RECENT`（rule 10015）的 13/18/19/21/22/25
全部 match，直到 `TAB.BoomPlayIntent: sendIntent:intentId=com.afmobi.boomplayer.recommend.Recent`
之后断在系统服务策略上：

```
tads.HostChannelProvider: call method=sendIntentData
tranpm/ServicePolicy: limitBindServiceInstance: com.afmobi.boomplayer/.service.PlayerService
    from com.transsion.atomicbrain to com.afmobi.boomplayer (SysCaller + Blocklist)
BoomPlayCommandCallback: onEvent ... code=514, desc=bind Boomplay service failed
W BoomPlayManager: getRecentPlaylist failed code:514
```

即 **原子大脑被系统 Blocklist 拦住，绑不上 BoomPlay 的 `PlayerService`，拿不到歌单**，
卡也就不会产生。已试过把 BoomPlay 加进 `deviceidle` 白名单、`set-standby-bucket active`、
把 BoomPlay 拉到前台，都不解除 Blocklist。

### 直投 render data 出卡（当前唯一可用路径）

绕开「规则引擎 → BoomPlayManager 取歌单」这一段，直接把渲染数据投给 atomicbrain 的
mock 入口，卡立刻就出来（serviceId 40690、priority 200000、`isIntentSettingValid: 78`）：

```bash
adb shell am start-foreground-service --user 0 \
  -n com.example.tpk.client/.RuleMockService \
  -a "core.intent.action.DISPATCH_EVENT" \
  --es data_type MOCK_INTENT --es action_type mock_json \
  --es request_id boomplay1 \
  --es json_data <base64(紧凑JSON)> --ez json_b64 true
```

`json_data` 解码后是 TCS 的 intent 结构，渲染字段放 `businessData.data`：

```json
{
  "intentId": "com.afmobi.boomplayer.recommend.Recent",
  "intentTimestamp": 1795332567572,
  "code": 0,
  "serviceInstanceId": "com.afmobi.boomplayer.recommend.Recent",
  "businessData": { "data": {
      "intentID": "com.afmobi.boomplayer.recommend.Recent",
      "suggestion_title": "最近播放",
      "suggestion_subTitle": "Lose Yourself - Eminem"
  }},
  "dataVersion": 1,
  "intentParams": {}
}
```

三语标题：zh「最近播放」/ en「Recently Played」/ ar「تم تشغيله مؤخرًا」。

> `am start-service` 和 `am start-foreground-service` **都能用**，代码里统一用
> `am start-service`（早先这里写过「必须 start-foreground-service、否则报
> `Error: Not found; no service started`」，实测在 X6765 / Android 17 上不成立：
> `RuleMockService` 用 start-service 同样能收到事件并打到 `TAB.RuleMockService:
> onStartCommand`）。真报 `Not found` 只有两种原因：组件写错，或那台机器上根本没装
> DemoHost。
>
> LK7k / X6765 出厂**没有** `com.transsion.atomicbrain/.debug.DebugService`
> （`query-services -a brain.intent.action.DISPATCH_EVENT` → `No services found`），
> 所以上面的通道 2 在多数机器上不可用；实际入口一律是 `com.example.tpk.client/.RuleMockService`
> （APK 从 X6766 pull 出来，38959021 B，`adb install -r -g` 即可）。
> `card_inject.resolve_channel()` 会在运行时探测两条通道并自动选，DemoHost 缺失时
> 自动从共享盘装，调用方不用关心本机是哪一种。

### 卡面

三语素材已入库：`boomplay_recent_zh.png` / `_en.png` / `_ar.png`（各 512×512 RGBA，
见 `web-src/public/cards`）。卡面是**墨绿磨砂渐变底 + 右上圆角 B logo + 左下两行文案**，
没有封面插图 —— 因为封面图由 brand 侧（BoomPlayManager 读歌单）传入，直投拿不到，
纯色底就是真机在本机环境下的真实形态。

## 智能路况卡片（只走真实链路）

`smart_traffic`，分组 `路况天气`。触发方式**只有真实链路一种**（天气记忆 + 闹钟）。
直投卡片（`direct`）与调试页 MOCK（`mock`）两种触发方式已删除（用户要求只保留真实链路；
老安装包触发的卡片没有动效），前端也没有「触发方式」下拉了。

出卡规则 **`rule_id=10058`**（`assets/rule/SMART_TRAFFIC.json`，
`intent_id=transsion.intent.aitips.AITIPS_Road_conditions`）：

| ability | 类型 | 条件 |
|---|---|---|
| 2 | 时间窗 | `RANGE 00_00_00 ~ 11_59_59`，`extra={"time_type":"DAY","time_source":"dismiss_latch"}` —— **看末次闹钟 dismiss 的时刻，不看当前时间** |
| 22 | 日频控 | `EQUAL Int "1"`，key = `YYYY-MM-DD-10058`，每天 1 次 |
| 44 | 路况 latch | `EQUAL Boolean "true"`（active ability，智能路况触发闩） |
| 45 | 异常天气记忆 | `EQUAL Boolean "true"`（记忆里的今天要有白名单内的异常天气） |

异常天气白名单是 **`[7, 10, 12, 15]`**，用户给的中文名是
**7 = 暴雨 / 10 = 大雨 / 12 = 中雨 / 15 = 雷雨**，`abnormal_type` 下拉就用这套名字。
这个白名单**硬编码在 App 里，改不了**，所以只能往里挑值，不能让 App 接受别的值。

### real 路径（唯一触发方式，不碰 test brain）

按需求给的步骤走，**正常链路全程不打开调试页**：

1. 先检查已装包的 SMART_TRAFFIC 规则和天气输入能力。服务或可写天气记忆任一可用就复用，否则再去共享目录找兼容包。
2. 打开天气 App 并下拉刷新一次（首次会依次弹 GDPR「同意」页和系统定位授权页，自动点掉）
3. 系统时间调到当天 12 点前（默认 11:28）
4. `logcat` 查 `WeatherMemorySimulator|isAbnormalFromMemory|ingest normalized.*weather|SmartTrafficWeatherJudge`
5. 按所选通道构造目标日天气并核对写入结果。
6. 设「当前时间 + 1 分钟」闹钟 → 息屏等响 → 关闹钟 → 解锁回桌面

> 闹钟时间必须**现读设备时钟**再 +1 分钟。用流程开始时算好的时刻会落在过去
> （开天气 App + 刷新的耗时会让它过期），时钟会把它排到第二天。

X6765 实测 17.10.00.009 虽然有 DebugService，但返回 unknown action_type。
遇到这个明确回执时排除该文件并重选。18.00.00.000 支持该命令。
若提示 empty weather json，应先刷新天气 App，不应换包。

#### 天气名称和异常类型

支持天气模拟的包（如 18.00.00.000）优先走服务，改变异常类型，卡面名称和温度可能沿用预报。
仅支持天气记忆的包（如 17.10.00.009）检查对应字段和实际读写权限，追加目标日天气记录，
同时设置 weatherName 和 currentAbnormalWeather.abnormalWeatherType，优先保留当天预报气温。
写入前校验数据，写入后读回核对。不清空日计数、闹钟或天气缓存数据库。

#### 闹钟这一环：必须「上滑关闭」+ 必须重复闹钟

响铃页 `com.transsion.deskclock/...AlarmActivity` **没有任何停止按钮**：
整屏只有时间、日期、robot 图标、橙色「10 分钟后提醒」（snooze）和底部「**上滑关闭**」。
`uiautomator dump` 在这个页面永远拿不到控件树（持续刷新）。

- **只有上滑关闭才算 dismiss**：`swipe(w/2, 0.93h → w/2, 0.35h, 300)`。
  按返回键只会得到 `onAlarmListData: dismissed alarm not in list`，
  **`MorningDismissLatch` 永远不 arm**，ability 44 恒不满足。
- **必须是重复闹钟**（`--eia ...DAYS 1,2,3,4,5,6,7`）。一次性闹钟响过就从列表消失，
  dismiss 时同样打 `dismissed alarm not in list`；重复闹钟响完顺延到明天、仍在列表里，
  才能得到 `isLastMorningAlarmDismissed=true` → `MorningDismissLatch: arm`。
- 保留已有闹钟。若另有更晚的上午闹钟，测试闹钟可能不符合末闹条件。

`MorningDismissLatch` 是**进程内**的闩，不落任何文件（全盘搜 `last_morning_alarm_dismiss`
只在 dex 里作为常量存在），所以 dismiss 之后必须立刻让规则评一次 —— 这也意味着
**`am force-stop com.transsion.atomicbrain` 就够了**：系统 1 秒内自动拉起，
`SmartTrafficDismissCoordinator` 重新订阅 `alarm_list`，完全不需要打开调试页界面。

#### 智能路况的真实日限额

规则 10058 每天 1 次。默认从设备当天开始，只读核对当日计数。
若无法读取，以本轮闹钟后的规则拒绝日志为准。确认满额后逐日检查，直到找到可用日期或手动停止。
不会清空频控，普通未出卡不会改日重试。
旧收藏中的 trigger_no、auto_retry、retry_on_miss、quota_policy 参数会被忽略。

#### 实测结果：三语言全部通过（历史；mock/direct 两条路径已删除）

| 语言 | real |
|---|---|
| 中文 `zh-Hans-CN` | 17 步，第 5 秒已触发 |
| 英语 `en-US` | 17 步，**第 0 秒桌面直接命中「Smart Traffic」** |
| 阿拉伯语 `ar-EG` | 17 步，第 12 秒已触发 |

`abnormal_type` 也逐值验过：7 暴雨、10 大雨、12 中雨都真机出过卡，
写进记忆的值与前端选的一致（`"abnormalWeatherType":10` / `weatherName":"大雨"`）。

卡片经常**不在第一屏**（被优先级更高的早安卡挤到轮播索引 3），
所以判定方式是「先看桌面控件树，5 秒后不行就查 logcat」——
命中 `TpkServiceCard onCardTrigger ... AITIPS_Road_conditions` /
`onCardExposed` / `LauncherPreAnalytics ... Aitips_AITIPS_Road_conditions` 任一即算已触发。

### 调试页的坑

- **`uiautomator dump /dev/tty` 在这台 X6766 / Android 17 上写出 XML 但不退出**，
  `adb shell` 会永久挂住。`Device.dump()` 现在首次探测 4 秒，超时就自动切「落盘式
  dump」（写到 `/data/local/tmp/_dsh_dump.xml` 再 `cat` 回来），之后整轮都走落盘。
- **调试页输入框一碰键盘就糟**：键盘弹起会让整块区域滚出屏幕（`mServedView=null`），
  之后按记的坐标点第二个框必定点错。改输入框后必须 `input keyevent 111` 收键盘再重新 dump。
- **设备的灭屏超时很短**：滚十几轮 swipe 走完可能自己黑屏，黑屏后 dump 直接报
  「控件树为空」。所以每轮滚屏、每次点按钮前都会先 `_ensure_awake()`（唤醒 + 解锁）。
- **装包会弹 Google Play 保护机制**（`PlayProtectDialogsActivity`），三个按钮是
  「发现未知应用时一律发送 / 本次发送 / **不发送**」，要点「不发送」，否则焦点被抢走。

## 异常天气卡片（18 种 × 白天/夜空两套 UI，走本机反代）

`abnormal_weather`，分组 `路况天气`，规则 **`rule_id=10008`**。App 的 `nextHourAbnormal`
拿 `/v2/realtime` 的 `timeZ` 当「当前小时」、`hours[0]` 当「下一小时」，两者都跟 `currentWcode` 比，
不同就出「未来 1 小时内预计有 X。」。所以只要能改接口报文，18 种天气都能稳定出卡。

预装包的 host 是编译期常量（`https://weather.transsion-os.com/`），没有运行时开关；
测试包 `.035` 的 `Lbk2;-><init>` 里 `const-string "https://m1.apifoxmock.com/"` 可以原地改成
`https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/`——**长度必须等长（40 字节）、URL 必须以 `/` 结尾**
（Retrofit 的 `baseUrl must end in /`；dex 里缩短 string_data 会让 ART 校验整个 dex 失败）。

```powershell
python tools/make_mock_cert.py                 # 自签 127.0.0.1 证书（10 年）
python tools/patch_weather_apk.py              # 改 dex + 重算 sha1/adler32 → tools/_tmp_weather_patched7.apk
# 再用 uber-apk-signer 重签并 adb install -r
adb reverse tcp:8899 tcp:8899
python tools/local_weather_mock.py --port 8899 --tls    # 常驻：App 每次刷新都会请求
python tools/collect_apifox_weather.py --code 36 --serial 7b34f7b8 --variant night
python tools/collect_apifox_weather.py --code 36 --serial 7b34f7b8 --variant day
```

反代的改写规则：`/weather/hours` 前两条 `wcode/wdesc` 换成 `tools/_mock_state.json` 里的代码、
时间从 `now+600` 起每 30 分钟排一条；`/v2/realtime` **只刷 `timeZ`、不改天气**（改成目标天气就会
`skip reason=same_as_current`，卡片永不出）。前端「异常天气卡片」场景会自动写这个 state 文件，
选任意代码即可直接跑。

**两套卡片 UI 靠「设备时钟」切换**（不是系统深色模式，也不是主题）：天气 App 的日夜皮肤只读手机本地时间，
`adb shell cmd alarm set-time <epoch_ms>` 是唯一可用的改时钟方式；拨到白天再 `pm clear com.rlk.weathers`
重走隐私同意 + 定位授权，就能采到蓝天底 / 太阳图标的白天版；拨回夜间同理得到深蓝星空底 / 月亮版。
改时钟后反代必须跟着平移，`tools/_mock_state.json` 的 `offset`（秒，= `device_epoch - host_epoch`）
由 `scenario_abnormal_weather.py` 每次运行前 `sync_clock_offset()` 自动重测写回。

36 张卡片（两套变体，各 18 个代码，512×512 裁切）：

| 变体 | 前端素材 | 证据帧 |
|---|---|---|
| 夜空（深蓝星空底 / 月亮） | `web-src/public/cards/abnormal_weather_<code>_night_zh.png` | `screenshots/abnormal_weather_apifox_20261127/<code>_verified.png` |
| 白天（蓝天渐变底 / 太阳） | `web-src/public/cards/abnormal_weather_<code>_day_zh.png` | `screenshots/abnormal_weather_day_20261128/<code>_verified.png` |

白天采集会额外写一份 `abnormal_weather_<code>_zh.png` 供旧缩略图入口使用。
拼版预览 `docs/abnormal-weather-contact-sheet-day.png` / `docs/abnormal-weather-contact-sheet-night.png`。
代码：17 小雨 / 18 中雨 / 19 大雨 / 21 雷阵雨 / 22 暴雨 / 23 大暴雨 / 24 特大暴雨 / 25 暴风雨 /
30 冻雨 / 41 雨夹雪 / 33 小雪 / 34 中雪 / 35 大雪 / 36 暴雪 / 40 暴风雪 / 31 冰雹 / 43 沙尘 / 126 龙卷风。

**一键运行成功率**（前端「异常天气卡片」直接点运行）：`scenario_abnormal_weather.py` 每次运行会自动
①`sync_clock_offset()` 同步反代时间轴、②`ensure_location_permission()` 兜底定位权限（`pm clear` 会清运行时权限，
权限丢了城市就空、永不出卡）、③最多 8 轮点掉协议页/权限弹窗直到天气主页就绪、④小部件连续 5 轮空则重启一次
launcher 并补投 `WeatherTipsEvent`。实测 5/5 连续成功，单张约 25 秒。

完整审计（含 Dev Tools 失败记录、dex 补丁细节、复现坑）见
`docs/abnormal-weather-adb-audit.md`。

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

任一成立即算出卡。因此 `app/runtime/registry.py` 里这个场景**故意不声明 `card_keywords`**，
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

## 图片/视频省存储卡片（PhoneMaster 低存储）

拆成两条场景，同在分组 `存储清理` 下：

| 场景 | id | 状态 |
|---|---|---|
| 图片省存储卡片 | `storage_saving_img` | 真实可跑，三档实测都出卡 |
| 视频省存储卡片 | `storage_saving_video` | 真实可跑，LK7k 实测出「视频压缩」卡 |

两条走的是同一条 PhoneMaster 低存储链路，只差最后发卡时的 `type`（«23» 图片 / «24» 视频），
以及喂给扫描器的素材类型。下面先讲图片这条，视频那条在「视频卡」一节。

图片卡的 id 是 `storage_saving_img`，模块仍是 `scenario_storage_saving.py`。卡不是 TACS 规则评出来的，而是 **PhoneMaster 自己发**的：
`serviceId=00211`、`intentId=transsion.intent.aitips.AITIPS_STORAGE`、卡名 `Aitips_Storage`
（TPK `com.transsion.phonemaster.tpk`，2*2，entry `suggestions_launcher`）。
PhoneMaster 侧的入口是 `u;->l(String jumpType, long size, String type)` → `q6;->i(Lyn/a;)V` →
`AtomicCoreUtils.sendAtomicCoreData`；**外部 provider（`Network/suggest_clean`）和 FileManagerX
banner 都只是另一条岔路，实测不需要它们**。

### 三条链路事实

1. **扫描只在灭屏任务里跑**。`ClientTaskService` 收到 `run task=ur.i`（SCREEN_OFF）后，
   六个 worker 各自 `work.`，其中低存储那条会先跑 `IMAGE_COMPRESS` / `VIDEO_COMPRESS`
   （`GlobalScanManager`），把结果写 sp：`image_compress_size` / `video_compress_size`
   （`lowstorage/m;->g(J I)V`，日志 `LowStorageScan: startFinish2 <idx>`）。
2. **发卡在解锁那一刻**，不在扫描结束那一刻：扫描结果先落 sp，解锁回桌面后 launcher 从 TACS
   拉到卡片。实测解锁后 9 秒 ~ 2 分钟上屏，和「锁屏 2 分钟」没有必然关系。
3. **频控 sp 会挡住重复发卡**（`last_card_show_time` / `card_show_type` /
   `card_no_click_count`，同档 3 天、换档 7 天）。`pm clear com.transsion.phonemaster`
   是最可靠的复位手段，场景 `reset_freq=1` 时默认执行。

### 三档闸门（`lowstorage/j;->l()`）

分母是 `n6.g()`：`/data` 总量向上取整到 2 的幂 GB —— 本机 99.4G 报成 **128G**；
分子是 `n6.b()`（可用字节），也就是判据用**可用占比**，不是已用占比。

| 档 | 可用/总 | 额外闸门 | X6766 实测 |
|---|---|---|---|
| A | >50% | 7 天 + 图片总量<总量 10% | 图片压缩 3.15 GB※ |
| B | 20%~50% | 7 天 + 容量档位（128G 档要可压缩 ≥3G）+ 10% | 图片压缩 3.15 GB※ |
| C | <20% | 7 天 + 10% | 图片压缩 3.15 GB※ |

※ 这三行是 2026-12-01 写死 `TARGET_COMPRESS_BYTES=3.15G` 时代的实测值；改成按档位自适应后，
128G 机的目标量是 `3G × 1.2 = 3.6G`（尚未在 128G 机上重跑，LK7k 256G 机已按 6G 复测通过）。

- **容量档位的阈值是发不发卡的另一半**（2026-12-02 用 `LowRemindManager` 日志实测确认）：
  设 T = 档位阈值（`<64G→1G / <128G→2G / <256G→3G / ≥256G→5G`，入参是 `n6.g()` 标称容量），
  则 `图片可压缩量 ≥ T 且 视频可压缩量 < T` → 发图片卡；反过来 → 发视频卡；
  **两张都 ≥ T 或都 < T → `showType release`，两张都不发**。所以「扫出 3.15G 却没卡」
  在 256G 机上不是没扫到，是没过 5G 档。
- 场景因此按机型算目标量：`target = _tier_threshold(nominal) × TARGET_MARGIN(1.2)`，
  128G 机约 3.6G、256G 机 6G（LK7k 实测 6.00G 一次过）。
- **10% 闸门是硬上限**：`image_all_size/total >= 0.1` 直接不发卡。以 128G 为分母约 12.8G，
  按策略压缩比 0.67 算，图片可压缩量上限约 4.2G —— 规格里 B 档「视频/图片 >5GB」
  在这台 128G 机器上物理不可达，先被 10% 闸门拦掉（256G 机上限约 8.4G，5G 档够得着）。
- 视频卡走的是同一段代码，只差 `type` 和素材类型，见下一节。

### 视频卡：type=«24» 是能发出来的（早期"写死不发"是误读）

2026-12-01 一度把 `lowstorage/j;->l()` 尾段的指令表读成「`type="24"` 命中就
`return-object v17`（null），视频卡永远发不出」。**这条结论是错的**，2026-12-02 在 LK7k 上
真实触发成功（卡面「视频压缩 / 5.46 GB / 93.99 GB/256 GB」）。BB86–BB90 的实际语义是：

```
type == ""   -> return null
type == "23" -> size = image_compress_size
否则("24")   -> size = video_compress_size   -> new Bundle -> u;->l(type,size,jumpType) 发卡
```

`scenario_storage_saving_video.py` 复用图片场景的素材 / 水位 / 灭屏 / 找卡骨架，差别有三处：

1. **素材是真实视频**：`ns/b0`（VideoCompressScanStrategy）要求扩展名
   {3gp,mp4,avi,mkv,mov,mts}，且能被 `MediaMetadataRetriever` 取到首帧、分辨率低于
   `min(1440, 系统能力)`。fallocate 造的 1G 空 mp4（`VIDEO_COMPRESS` 2 毫秒 FINISHED）和
   screenrecord 的 20 秒 0.85MB 小视频都过不了。场景用 `imageio_ffmpeg` 自带的 ffmpeg
   现造 `testsrc2 1280x720@40M CBR`、210 秒的 mp4（单条约 1.05GB，编码约 6 秒），
   推到 `/sdcard/Movies/StorageSaving/` 再 `scan_volume` 入库。
2. **闸门是"视频总量 < 总容量 10%"**（`video_all_size`），和图片那条互不影响；
   实测可省 ≈ 0.87 × 原始大小（1280x720 40Mbps → 720p 4.4Mbps）。
3. **档位阈值比的是 `n6.g()`（标称容量，2 的幂 GB，和卡面分母一致）**：LK7k 223G 报 256G
   → ≥256G 档（5G），X6766 99.4G / X6895 报 128G → <256G 档（3G）。
   `_tier_threshold()` 复刻的就是这段，入参是 `_nominal_total()`。

关键日志（LK7k，B 档，可用 39%）：

```
V/LowStorageScan: remindSize  94002
V/LowStorageScan: TEN 0 0 / twenty 0 0 / dialog 0 0 / fifty 0 0   # 四档垃圾卡都不命中
V/LowStorageScan: startScanImp    0   23     # m.i[0] = 图片压缩
V/LowStorageScan: conformSize   23   0      # 图片可压缩量 0
V/LowStorageScan: startFinish3    0
V/LowStorageScan: startScanImp    1   24     # m.i[1] = 视频压缩
V/LowStorageScan: scanFinish  1   5461373233
V/LowStorageScan: conformSize   24   5461373233
E/phonemaster_log: LowStorageScan: startFinish2    1   # ← 下标是 m.i 下标，不是类型码
I/TAB.IntentDispatcher: dataToBrain:intentId=...AITIPS_STORAGE ... businessDataLen=914
I/SuggestionServiceCard: [...AITIPS_STORAGE...] onShow ... index:0
```

**`startFinish2` 后面的数字是 `m.i` 列表下标，不是 type**：图片卡实测出现过 0 / 4 / 23，
视频卡是 1 —— 别拿这个数字判类型，只认卡面文字 / `businessDataLen`。

排查时先 `setprop log.tag.LowStorageScan VERBOSE`（场景的 `_set_log_tags()` 会自动设）。
`i2.k()` 的输出 tag 是**各模块自己的 tag**，不是 `pm.debug`——这也是之前一直"看不到 conformSize"的原因。

### 素材与水位怎么造（`scenario_storage_saving.py`）

- **图片**：PC 端 PIL 现造 **N 张互不相同**的 2000x3000 随机噪声 JPEG（各 19MB，
  `quality=98, subsampling=0`），推到 `/data/local/tmp/ss_src/imgNNNN.jpg`，再在设备上
  逐张 `cp` 到 `/sdcard/DCIM/Camera/StorageSaving/`（只动这个自建目录），
  `content call --uri content://media --method scan_volume --arg external_primary` 入库。
  **每张必须不一样**：拿同一张母本 `cp` 出 N 份，字节完全一致，会被重复文件扫描器聚成
  「重复文件清理 9.50 GB」卡，抢在图片压缩分支之前命中（实测 `businessDataLen=739`、
  卡面「重复文件清理 9.50 GB」）。随机噪声本身就不可再压缩，正好喂给 IMAGE_COMPRESS。
  **push 后一定要走 `scan_volume`**：只发 `MEDIA_SCANNER_SCAN_FILE` 广播会留下
  `is_pending=1` + `_size=NULL` 的行，扫描器读不到；`content update ... is_pending` 会被
  MediaProvider 以 "not part of well-defined collection" 拒绝。
- **上一轮留下的素材直接复用（别再删了重推）**：`/sdcard/DCIM/Camera/StorageSaving/` 里的
  成品图就是上一轮造的素材（约 500 张 / 9GB）。`_top_up_images()` 现在**先量再决定**：
  残留已够目标就直接用（补素材这一步从 8~10 分钟降到 2 秒；历史记录里 617s → 128s
  就是这个差别），不够才按**差额**补（成品编号从已有张数往后排、母本重造成另一套，
  避免新旧图字节相同被重复文件扫描器抢位）；只有残留自己撑破「图片总量 < 总容量 10%」
  这道闸门才 `rm -rf` 重来，且删完必须补一次 `scan_volume`——否则 MediaStore 里已删
  条目的 `_size` 还在，`_image_bytes()` 会虚高（实测删完仍报 0.09GB，补扫后才是 0.01GB）。
- **认到卡不等于入库**：`_wait_card()` 命中后必须再调一次 `r.confirm()`。`app/runtime/confirm.py` 的
  `_confirm_impl` 才是「截图 → `make_card_art.cutout_png` → `card_gallery.record`」的执行者，
  它靠场景塞的 `r.pre_hit` 短路入库、不再重扫；只设 `pre_hit` 不调 `confirm()`，卡片库里
  永远没有实拍图（`/api/cards` 查不到这条），前端只能退回 `cardArt.ts` 的设计稿。
- **水位**：填充块用 `fallocate -l 1G /data/local/tmp/ss_fNNN.bin`。**必须放
  `/data/local/tmp`**——同分区、但不在任何扫描器视野里；放 `/sdcard` 会被 LARGE_FILE /
  重复文件扫描器抓成「大文件清理」「重复文件清理」卡，抢在压缩分支之前命中。
- 单张图片要 **<50MB**：`ns/c;->H()J` 的大文件阈值在 64~128G 档是 50,000,000 字节，
  超过就会被 LARGE_FILE 抢先。19MB 正好安全。

### 实测（X6766，Android 17）

| 档 | 可用 | 图片总量 | 可压缩量 | 扫描行 | 卡面 |
|---|---|---|---|---|---|
| A | 55.5%（71.0G） | 9.56G | 2.94G | `startFinish2  0` | 图片压缩 3.15 GB / 18.59 GB/128 GB |
| B | 34.2% | 9.51G | 3.14G | `startFinish2  4` | 图片压缩 3.15 GB |
| C | 14.5%（18.6G） | 9.59G | 3.16G | `startFinish2  23` | 图片压缩 3.15 GB / 18.59 GB/128 GB |

### 实测（TECNO LK7k，标称 256G → 5G 档）

同一份代码在 256G 机上跑，`TARGET_MARGIN` 自适应把图片堆到 18.19G（可压缩 6.00G）：

| 档 | 可用 | 图片总量 | 可压缩量 | 扫描行 | 卡面 |
|---|---|---|---|---|---|
| A | 56.2% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB / 90.27 GB/256 GB |
| B | 35.3% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB / 90.27 GB/256 GB |
| C | 14.7% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB |

对照：同一台机只堆到 3.15G（旧版写死 3.15G 的行为）时，`LowRemindManager` 打
`compressTips ... imgCompressSize=3151501770 videoCompressSize=0` 紧跟 `showType  release`，
一张卡都不发。

`startFinish2` 后面的数字是 `m.i` 列表里命中的下标，**不同档位完全不同，不能拿来推 type**；
判「到底出了哪张卡」只看 launcher 侧 `TpkServiceCard onCardExposed call Aitips_Storage` +
`Aitips_widget_exposure`，以及截图。
`i2.k` 那套日志（`conformSize` / `compressTips` / `startScanImp`）一开始在 X6766 上怎么都看不到，
2026-12-02 才定位到原因：**它的 tag 是各模块自己的 tag（`V/LowStorageScan`），不是 `pm.debug`**，
所以 `setprop log.tag.pm.debug VERBOSE` 无效。改成
`setprop log.tag.LowStorageScan VERBOSE`（场景的 `_set_log_tags()` 会自动设）之后，
LK7k 上这批行全部可见，也因此直接读出了发卡判定规则。

### 找卡：智慧建议是竖向轮播

卡位里可能堆着天气卡（`mPriority:690000`）、课程表卡、存储卡（`180000`）等多张，默认只显示
优先级最高的那张 —— 只 dump 当前屏会一直判「没出卡」。场景用
`card_probe.find_card_fast(..., flips=3)`，在卡位里竖滑（`input swipe 789 900 789 620 300`）
翻 2~3 张，实测第 3 屏才翻到「图片压缩」。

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

在 `app/runtime/registry.py` 的 `SCENARIOS` 里加一项即可，前端会自动出现在目录里，通常不用改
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

## Windows 桌面宿主（C# / .NET + WebView2）

从 v1.7.4 起，装好的程序不再拉浏览器，而是开一个自己的窗口。分成了三层：

```
desktop/（C# 宿主，管窗口和进程）  →  Python 后端（管手机）  →  Vue 前端（管界面）
```

**C# 宿主只做三件事**，一行手机逻辑都不碰：

1. 双击开窗 → 拉起 Python 后端 → 轮询 `/api/health` 等它就绪 → 加载页面；
2. 重复双击不再弹「已打开」，而是靠命名互斥量 `Local\PhoneRemoteDesktop`
   认出已开着的进程（开发预览用 `…Preview` 后缀，两者可同时开），
   再 Set 命名事件 `<同一个名字>Activate`，把窗口抬到最前；
3. 关窗时收尾自己拉起来的 Python 和 adb 子进程（只杀自己启动的，不动用户另开的）。

后端除了 index 页面之外还有 `/api/health` 和 `/api/update/*` 两组宿主专用路由。
安装版和源码版走同一套本地 API，区别只有两处：安装版在窗口内打开、源码版可选浏览器；
安装版的更新走 GitHub。

### 源码版：一键开发预览

改前端时不用手敲命令，直接双击仓库根目录的 `dev-preview.cmd`：

```
dev-preview.cmd          # 优先用 pwsh，没有就回退 powershell
```

它等价于 `powershell -NoProfile -File desktop\run.ps1 -Dev`，会做三件可重复执行的事：
`npm ci`（首次）、`npx vite --host 127.0.0.1 --strictPort`（起热更新）、`dotnet run`（开窗口）。
窗口里的页面指向 Vite 的 5273，`/api` 由 Vite 代理到 8765，改前端存盘即刷新。

只想要原生后端 + 不用 Vue 热更新时：

```
desktop\run.ps1                      # 生产路径：起后端，窗口指 http://127.0.0.1:8765
desktop\run.ps1 -Dev                 # 开发路径：先起 Vite，窗口指 5273
```

### 打独立 exe 的分工

| 命令 | 产物 | 说明 |
|---|---|---|
| `desktop\build.ps1` | `desktop\bin\Release\net10.0-windows\手机遥控台.exe` | 只编译 C# 宿主，约 330 KB |
| `python tools/build/build_exe.py` | `dist\手机遥控台\`（目录式，~264 MB） | 含 Python 后端与 ffmpeg/adb/scrcpy |
| `python tools/build/release.py` | `dist\release\phone-remote-setup-v<版本>.exe` | 把上面两者拼成安装包 |

`tools/build/build_exe.py` 会把 C# 宿主连同 `app.ico` 复制到 onedir 根目录，Python 后端进
`_internal/`，装完双击根目录那个 333 KB 的 exe 就是桌面窗口。

宿主读图标按「exe 同目录 `app.ico` → 内嵌资源 → 系统默认」三级回退，
所以任务栏、窗口标题和快捷方式用的都是同一张库洛米图。

### 启动失败怎么查

宿主在启动链路上任何一步失败，都会把原因写进 exe 同目录的
`last-startup-error.log`，同时窗口里显示可读的中文说明而不是只给一个 HRESULT：

- `0x8000FFFF (E_UNEXPECTED)` 是 WebView2 的兜底错误码，真正原因常常是
  **用户数据目录不可写**。宿主按四级候选逐个试——
  `%LOCALAPPDATA%\PhoneRemoteDesktop\WebView2` →
  同上 `-fallback` 后缀 → `%TEMP%\PhoneRemoteDesktop\WebView2` →
  程序目录 `.webview2\`——每级都先自己写一个探针文件确认可写，全失败时
  把**每个候选的异常类型和消息**一起报出来，不再只剩一个 HRESULT；
- `.webview2/` 是第四个候选的落点（已被 `.gitignore` 排除）。它一出现，
  说明前三级全不可用，本身就是一条诊断信息——正常用户机器上不该生成。

### 只改 C# 宿主时的验证闭环

```
dotnet build desktop\PhoneRemote.Desktop.csproj -c Release
powershell -NoProfile -ExecutionPolicy Bypass -File desktop\build.ps1   # 会顺带拷 app.ico
```

改完用 `dev-preview.cmd` 开一次窗口确认能加载页面，再跑 `python tools/build/release.py --skip-build`
只重打安装包。**不要手改 `dist/` 里的产物**，它们下次构建就被覆盖了。

## 打包 / 发版 / 升级

### 构建产物

```
python tools/build/build_exe.py            # 目录式：dist/手机遥控台/（推荐）
python tools/build/build_exe.py --onefile  # 单文件：dist/手机遥控台.exe（旧方式，~200 MB）
```

目录式的 `手机遥控台.exe` 只有 ~8 MB，其余都在 `_internal/`。**这是增量升级的前提**：
改代码时只有 exe（和 `_internal/web`）变字节，ffmpeg / adb / scrcpy 那些大文件
一个字节都不动，升级时不用重下。

### 打包产物的最小冒烟

构建后先对**打包产物本身**验收，不能只看源码测试：

1. `dist\手机遥控台\手机遥控台.exe --version` 应输出当前版本且退出码为 0；
2. 把 `PHONE_REMOTE_STATE` 指到一个空的临时目录，以 `--no-open --port <不冲突端口>` 启动，不要使用或重启 8765 的在用实例；
3. 请求 `/api/health`、`/api/version`、`/api/scenarios`、`/api/status` 均返回 200，`/api/version` 的 `frozen` 为 `true`、版本号一致；首页引用新 bundle，静态 `/cards/*.png` 与 `?w=96` 的 WebP 缩略图都能从 frozen 资源返回；
4. 对比 `_internal/web` 与源 `web/`：文件数一致且逐文件 SHA-256 相同（UI 素材不能缺）；`_manifest.json` 的版本、文件数、大小和根 exe 的 SHA-256 应对得上；
5. 结束时只终止本次启动的进程并清掉隔离状态目录，保留 8765、桌面宿主和 Vite 等在用进程。

图标取自 `assets/app.ico`（库洛米，9 个尺寸 16~256）；想换图标就把新图存成
`assets/icon-source.jpg` 后跑 `python tools/make_icon.py` 重新生成。

### 发版（一条命令）

```
python tools/build/release.py
```

按顺序做四件事：

1. 校验 `app_version.VERSION` 在 `CHANGELOG.md` 里有对应的 `### v<版本>` 小节
   （没有就拒绝发版，防止忘了写更新日志）；
2. 如果 `web-src/` 的源码比 `web/` 的产物新，自动跑一次 `npm run build`
   （改完前端忘了构建，否则会带着旧界面发出去）；
3. `python tools/build/build_exe.py` 重新构建 onedir，并写出 `_manifest.json`（每个文件的 sha256）；
4. 用 Inno Setup 编译 `installer/phone-remote.iss` → `dist/release/setup_v<版本>.exe`；
5. 推到共享盘渠道 `phone-remote-release/`：
   ```
   update.json            最新清单（版本 / 更新日志 / 相对路径 → sha256）
   blobs/<sha256>         按内容寻址的文件块，只上传本地还没有的
   setup_v<版本>.exe      这一版的完整安装包
   setup.exe              最新安装包的稳定链接（首次安装用）
   history/update-<版本>.json
   ```

因为 blobs 按 sha256 存，**相邻版本里没变的文件一个字节都不上传**：第一次推
265 MB，之后每次通常只有 7~10 MB（exe + 前端产物）。

常用开关：

```
python tools/build/release.py --skip-build        # 已构建过，只重打安装包/重推清单（也不检查前端）
python tools/build/release.py --no-setup          # 只更新增量渠道，不重打安装包
python tools/build/release.py --dry-run           # 只打印这次会上传哪些 blob，不写文件
python tools/build/release.py --prune             # 清掉没有清单引用的旧 blob（保留最近 5 版）
python tools/build/release.py --to D:\tmp\rel     # 推到别的目录（本地测更新用）
```

渠道默认是共享盘，可用环境变量 `PHONE_REMOTE_UPDATE_URL` 覆盖（http/https
开头按 HTTP 渠道读，否则当本地/UNC 目录）。

### 首次安装 vs 日常更新

- **第一次装**：双击渠道目录里的 `setup.exe`，按用户目录装到
  `%LOCALAPPDATA%\Programs\手机遥控台`，不弹 UAC。也可以直接用
  `setup_v<版本>.exe`（某一版的固定安装包）。
- **安装路径可选**：向导第一页就是「选择目标位置」，可直接编辑路径或点「浏览」。
  - 装到和旧版不同的目录时，会问一次**要不要把旧目录删掉**（默认不删）；
    静默安装不会弹出这个问询，也**不会**自动删旧目录（要删得自己清）。
  - 命令行可以用 `/DIR="D:\xxx"` 指定，`/VERYSILENT` 下同样生效。
  - 目录不可写（比如 `C:\Program Files`）会先弹确认框拦一下：
    程序内更新是原地覆盖 exe/dll，装到没写权限的位置以后每次升级只能重下安装包。
- **以后升级**：打开程序 → 右上角「更新」→「检查更新」。只下载 sha256 变了的
  文件（通常几 MB），校验后原地替换并自动重启。**不需要重下 100 MB 安装包。**
  - 正在被进程占用的 dll/pyd 无法原地替换时，会写一个 `.update-plan.json`，
    交给一个后台 PowerShell 等主进程退出后完成替换再拉起新版本；
  - 下次启动时会清理 `.old-*` / `.new-*` 残留。

设备记录、截图、卡片库都在 `%APPDATA%\phone-remote`，升级和卸载都不动它们。

### 已知坑：从 `D:\代码\...` 里直接跑安装包会失败

这台机器上 `D:\代码` 有一条企业安全策略写的显式 ACL
（`Everyone:(CI)(DENY)(DC)` + 一个未映射 SID 的写权限），安装包从该目录启动时，
Inno 的 setup loader 自解压阶段报
`Setup was unable to create the directory "...\Temp\is-XXXX.tmp" / Error 5: 拒绝访问`。
**安装包本身没问题** —— 从共享盘（UNC）或普通目录（`D:\xxx`）启动都正常。
要测安装就先把 setup.exe 拷到共享盘或 `D:\` 下的随便一个目录再双击。

## 依赖

- Python 3.12（仅此一项需要已安装）
- adbutils、Pillow（`pip install adbutils pillow`，本机已装）
- **adb 本体**（`adb` 可执行文件，不在 pip 里）：
  macOS `brew install --cask android-platform-tools`，装完在 `/opt/homebrew/bin/adb`。
  Homebrew Python 受 PEP 668 保护，pip 要加 `--user --break-system-packages`
  （或直接用 conda 的解释器）。
- 手机：开发者选项 → USB 调试开启，插线后在弹窗点「允许」

零 pip 新装；uiautomator2 因 Android 17 兼容问题未使用，
控件定位走平台自带 `uiautomator dump`。

### adb daemon 必须由宿主机起（不要让它落在沙箱里）

`adb` 客户端连不上 5037 时会**自己拉一个 daemon**。如果这个客户端跑在
Codex / 其它 seatbelt 沙箱里，拉起的那份 daemon 有两个后果：

1. 它拿不到 USB（IOKit 被 seatbelt 挡：`usb_osx.cpp:168 Unable to create an
   interface plug-in`），`adb devices` 是空列表；
2. 它却占住了 `127.0.0.1:5037`，于是**宿主机上的 adb 也变成空列表**。

也就是说「USB 访问不了」往往不是 USB 的问题，而是有人把 daemon 起在了错误的上下文里。
本机用 LaunchAgent 把 daemon 钉在宿主侧（`~/Library/LaunchAgents/com.kulolo.adb-daemon.plist`，
`adb -L tcp:5037 nodaemon server`，KeepAlive 崩溃自愈）：

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.kulolo.adb-daemon.plist  # 装载
launchctl bootout   gui/$(id -u)/com.kulolo.adb-daemon                              # 卸载
launchctl list | grep kulolo                                                        # 看状态
```

daemon 已经在跑时，沙箱里的 `adb start-server` 是空操作，不会再抢走 5037。
`runtime_paths.find_adb()` 另外补了 `/opt/homebrew/bin/adb`、`/usr/local/bin/adb`
的硬编码回退——GUI 从 Finder 启动、或沙箱把 PATH 精简成 `/usr/bin:/bin` 时，
`shutil.which("adb")` 是 `None`，不补这一步会表现为「检测不到设备」。

**只想用不改前端的话，不需要 Node**：`web/` 里已经是构建好的产物，
`python main.py` 直接打开就能用。只有改前端界面时才需要 Node 20+：

```bash
cd web-src
npm install       # 首次
npm run build     # 类型检查（vue-tsc）+ 打包，产物直接写进 ../web/
npm run dev       # 可选：热更新调试，5273 端口，/api 自动代理到 8765
```

前端技术栈：Vue 3 + TypeScript + SCSS + Vite。样式由原来的单个
`style.css`（2600+ 行）拆成 `web-src/src/styles/` 下的 17 个 partial，
视觉与原版逐像素一致；逻辑按职责拆到 `src/actions/`（目录、运行、设备、
截图、主题、会话）与 `src/stores/core.ts`（唯一一份响应式状态）。

## 文件

| 文件 | 职责 |
|---|---|
| `phone_ctl.py` | 设备控制层：dump 解析、控件查找、点击/滑动/滚轮闭环、桌面首页判定与回首页、清原子化服务 |
| `fast_clock.py` | 极速系统时间：`cmd alarm set-time`，带权限探测、校验和旧界面回退 |
| `fixtures.py` | fixture 事件登记 / 更新；`fixtures.json` 按设备串号保存 |
| `scenario_birthday.py` | 策划案场景 + fixture 快路径 + 可复用动作库（唤屏/选日期/建生日/改系统时间/息屏解锁） |
| `scenario_greeting.py` | 祝福卡片场景：fixture 快路径 + 旧流程兼容，`PHONE_REMOTE_LEGACY=1` 可切回旧查找/复用逻辑 |
| `scenario_alarm.py` | 起床闹钟延迟：先断网 + 预热默认 0（可调 10~30）+ SET_ALARM 每日闹钟 + 周三 23:33 起做一次息屏/亮屏/解锁转换再保持解锁亮屏活跃到 23:40:30 等卡片（规则按 [23:30,23:40) 窗口的 screen/screenLock 感知记录判定，窗口内必须发生过真实屏幕转换）；支持 Mock 触发 |
| `scenario_alarm_prompt.py` | 提前打开提示：先断网 + 关闭每天 04:05 闹钟 + 周日 19:09 桌面等待；支持 Mock 触发 |
| `scenario_alarm_close.py` | 提前关闭提示：先断网 + 保持每天 04:05 闹钟开启 + 周五 19:09 桌面等待；支持 Mock 触发 |
| `scenario_atomic_mock.py` | Mock 触发：装 TransAtomicBrain → 点 mock 按钮 → 回桌面出卡（不改时间、不建闹钟） |
| `scenario_app_suggest.py` | 生活服务：一键打车（Yango）/ 一键点餐（foodpanda）；共享路径装包，XAPK 自动拆包 install-multiple |
| `scenario_satellite.py` | 玩机技巧：卫星通话卡片，支持检查 + 清原子化模拟器 + 断网重连 + 3 天 09:59:30 等 10:00（真实链路卡 ability 15/17，卡面靠直投采集） |
| `scenario_summary_report.py` | 体验报告：月度总结（下月第二个周一 08:59）/ 年度总结（当年 12-25 08:59） |
| `scenario_cross_region.py` | 位置感知：跨国 / 跨城卡片（LocationEvent 直发，或上海→新德里定位切换） |
| `scenario_power_outage.py` | 停电建议：停电预警卡片。**主路 `mode=mock`（默认）** 用 `card_inject` 直投 `AITIPS_Power_outage`（TPK 64379），不需要 root / 联网 / KPLC 公告；`mode=real` 才是原来的 root 链路（注入内罗毕常住区 → 清原子化 → 目标日 11:49 → 息屏 60s → 解锁出卡），`mode=auto` 先真链路失败后兜底直投 |
| `scenario_power_saving.py` | 停电建议：停电省电提醒卡片。**主路 `mode=mock`（默认）** 用 `card_inject` 直投 TPK 64379 的 `pages/index_v2.json`（`cardData.pageId` 换页），不需要 root / KPLC 公告 / 改时区 / mock 电量；`mode=real` 才是原来的 root 链路（mock 电量 30% + KPLC 查公告 → 时间 12:30 → 息屏 10s → 解锁出卡） |
| `scenario_power_restore.py` | 停电建议：停电恢复卡片。**主路 `mode=mock`（默认）** 直投 TPK 64379 的 `pages/index_v3.json`，不需要 root；`mode=real` 才是原链路（先清电池 mock 避免 conflict_group 抢卡 → KPLC 查公告 → 时间 16:30 → 息屏 10s → 解锁出卡）。**英文标题必须 `Power restoration`**，`Power restored` 会被 TPK 截断成 `Power restore…` 导致识别不上 |
| `scenario_smart_traffic.py` | 路况天气：智能路况卡片。**只走真实链路**：自动选包 + 天气 App + 12 点前 + 模拟天气 + 1 分钟后重复闹钟上滑关闭，不打开调试页（直投 `direct` 与调试页 `mock` 触发方式已删除） |
| `scenario_abnormal_weather.py` | 路况天气：异常天气卡片 18 种（规则 10008）。**走本机反代**：天气 App `.035` 补丁包把 Retrofit Base URL 指向 `https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/`，`tools/local_weather_mock.py --tls` 改写 `/weather/hours` 前两条与 `/v2/realtime` 的 `timeZ`，再刷新天气 → 发 `WeatherTipsEvent` → 识别桌面「未来 1 小时内预计有 X。」卡片。采集脚本 `tools/collect_apifox_weather.py --variant {day,night}`；产物 `web-src/public/cards/abnormal_weather_<code>_{day,night}_zh.png`（白天/夜空两套，靠设备时钟切换皮肤；每次运行自动同步时钟偏移与定位权限）。详见 `docs/abnormal-weather-adb-audit.md` |
| `scenario_personal_knowledge.py` | 隐私合规：个人知识库授权卡片（蓝色底图，规则 10061）。DemoHost 云端配置 → 清原子服务重置 6 次额度 → 关闭个人知识库服务 → 拨到关闭后第 1/4/6/36/72/108 天 12:35 → 息屏亮屏解锁出卡；判定用多帧蓝色占比 + logcat 派发，不按控件树文字 |
| `scenario_privacy_common.py` | 隐私合规三卡的共享执行骨架（`stage_offsets` + `run_stages`）。真实通道（默认 `mode=real`）：拨到目标节点傍晚 → 执行动作 → 读 logcat 判定真实派发，没派发就换下一天再试（默认连续 3 天），额度耗尽（ability 15 / 本机 3 次用完）直接报「额度已用完，请重置手机」，**真实通道不直投**；`mode=mock` 只把同 intentId 的 TPK 直投进 TACS，不拨时间、不吃额度 |
| `scenario_app_lock.py` | 隐私合规：开启应用锁提醒（规则 28773，`AITIPS_Application_Lock`）。启动白名单金融应用 `com.wave.personal` 产生 `AppForegroundEvent … APP_LOCK_STATE` 触发规则；默认只走真实链路，直投仅作显式选项 |
| `scenario_dual_system.py` | 隐私合规：开启双系统提醒（规则 10222，`AITIPS_DUAL_SYSTEM`）。打开 xhide / vault（`com.xui.xhide/.SecBoxActivity`）产生 `XHIDE_STATE` 触发规则；首次使用要求设密码时需先在手机上初始化，场景不代设；默认只走真实链路 |
| `scenario_anti_peek_notice.py` | 隐私合规：建议开启防窥通知（规则 28774，`AITIPS_Anti_Peeping_notice`）。按「第 1 / 2 / 3 次」节点触发，后续优先按首次后 7 天 / 30 天；缺前序记录时先验证前序并点掉上一张卡，遇周末顺延工作日；进度按 Android ID 落盘区分设备 |
| `card_inject.py` | 智慧建议卡片的公共直投通道：`am start-service` 把 `MockIntentEvent` 灌给 MOCK 入口（`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId` 取 APK 预置 TPK 渲染成卡 —— 绕开规则引擎与感知器。入口组件**运行时探测**：`resolve_channel()` 先看 atomicbrain 的 `.debug.DebugService`（老固件），没有就改走 DemoHost `com.example.tpk.client/.RuleMockService`，缺包时 `ensure_demo_host()` 自动从共享盘安装文件名含 `demohost`（忽略大小写）、扩展名为 `.apk` 且修改时间最新的安装包，安装前校验文件完整性和包名，两个入口都没有才报错。含 `device_lang` / `inject` / `dispatch_ok` / `dispatch_error` / `clear_atomic` / `find_card_by_swipe`（小部件里竖滑翻轮播）/ `wait_card`；所有走直投的场景共用这套通道 |
| `scenario_courier.py` | 出行&快递服务：快递服务卡片。**主路**把 `MockIntentEvent` 直投 MOCK 入口（组件由 `card_inject.resolve_channel` 挑，`action_type=mock_json` + `data_type=MOCK_INTENT` + base64），TACS 按 `serviceId=03074` 加载 APK 预置 TPK 渲染成卡，绕开短信与规则引擎；**备路**保留用户口径的「插短信 → 17:58 息屏 2 分钟 → 解锁」，当前固件下几乎不出卡（`onBusEvent` 守卫 + 云端未下发 TPK），只作尽力尝试。`mode=auto` 先备路后主路兜底 |
| `scenario_flight.py` | 出行&快递服务：航班出行卡片（`serviceId=65376`）。**主路** mock 直投，三语言各实测出卡；**备路**保留用户口径的「发航班短信 → 起飞前 24h/6h 前 1 分钟 → 息屏 1 分钟 → 解锁」，真实链路在 `rule/engine/flight/FlightManager.isEnabled()` 里被 `IS_FANS_ROM`（属性 `persist.sys.fans.support=1`）门控，现在由 `trip_environment.ensure_fans_pipeline()` 在 root 机上自动 setprop 打开（不要求出厂 FANS 版），补不上才报错。`mode=auto` 先真实后直投 |
| `scenario_aviation_common.py` | 航空三张附属卡（易安检 / 行李转盘 / 接驳建议）的公共直投骨架：`run_card`（投卡 + 滑轮播找卡）、`run_generic`（统一 `run()`）、`reset_tpk_registry`（`pm clear com.transsion.atomiccore` 重建 TPK 注册表）。某张卡直投后报 `filter by service not found` 时，用 `reset_tpk_registry` 即可 —— 设备 Room 库只登记 133 条 TPK，APK `assets/prebuild_tpk` 有 156 条，clear 之后 `prebuildTpkToDownloadInfo` 会重新导入 |
| `scenario_airport_security.py` | 出行&快递服务：易安检预约卡片（`serviceId=01468`）。mock 直投 `AITIPS_Airport_Security`。真实规则 `rule_id=10099` 里带 `app installed check ability`（`values=["com.eg.android.AlipayGphone"]`），所以真实链路**必须装了支付宝**才出卡 —— 这就是「下了支付宝才出易安检」的代码级出处；直投不经过规则引擎，没装支付宝也能出。卡片 `onClickCard` / `onClickReserve` 都是 `alipays://` deeplink，没装支付宝点了没反应。`trigger_app` 参数（`resolve_alipay`）可自动装/卸支付宝 |
| `scenario_transfer_variant.py` | 出行&快递服务：接驳建议卡的 UI 变体（`transfer_ride_taxi_only` / `transfer_ride_transit_only`，也含 `index` 那一页）。**只换 `cardData.pageId`、不动设备**，用来复现「只装滴滴 → 底部只剩打车」「只装支付宝 → 底部只剩公交地铁」。共用 `scenario_transfer_ride` 的 intentId / 文案 / 关键词，只是 `variant_keywords()` 按页收窄 |
| `transfer_apps.py` | 接驳 / 易安检两条链路的 App 前置：`resolve()`（接驳，装/卸滴滴+支付宝并返回 pageId）、`resolve_alipay()`（易安检，只管支付宝）、`ensure_alipay()`（共享盘 XAPK 自动装）、`ensure_didi()`（共享盘 `Didi_8.0.20_arm64.apk` 自动装）、`_uninstall()`。全部只用 `pm path` 查、`adb install/uninstall` 动手，**不碰下载** |
| `scenario_baggage_carousel.py` | 行李转盘（`serviceId=22568`）：SmsMock 短信 → 原生 FlightService → 到达状态/转盘卡。测试接口提供 PUSH、已到达及真实 BaggageID；同日调到到达后，完成后恢复服务端数据，保留设备频控，无直投兜底 |
| `scenario_transfer_ride.py` | 出行&快递服务：接驳建议卡片（`serviceId=40503`）。**真实链路**：`flight_api.prepared_data` 准备计划态 PUSH → 写航班短信 → 置 `FlightState=到达` → 同日调到到达后 6 分钟等原生 `FlightManager` 发卡，跑完恢复服务端；支持「自动查询真实航班（跳过已取消班次）」和「手动填写测试行程」两种航班来源。mock 直投仍保留，渲染字段 `tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel`。规则 `rule_id=10100` 只有一条恒满足的空条件，但它只在航班抵达后由 `FlightManager` 发出 |
| `scenario_train_transfer.py` | 出行&快递服务：火车待出行接驳卡片。**就是 `scenario_transfer_ride.py` 那张卡的火车变体**（同一个 TPK 40503、同一个 intentId），只是把 `tvTitle` 换成 TPK i18n 里现成的 `train_arrived`「火车将发车」。复用 `scenario_aviation_common.run_generic`，实测三语各 3 轮全中 |
| `scenario_train_gate.py` | 出行&快递服务：火车检票口变更卡片（`serviceId=49171`，`AITIPS_Train_Reminder_China`）。**不是新卡**，是 TPK `trainreminder_China` 换 page 到 `index_ticket_gate_change.json`；切页靠载荷顶层 `cardData.pageId`。黄方块控件 `tvGateChangeChip` 贴在 `tvGateNo` 右边。`change=False` 出无黄方块的常态页。火车四条真实入口全被 fans 挡，只有直投。实测 5/5 = 100%，约 26 秒 |
| `scenario_flight.py` 的 `variant="delay"` | 出行&快递服务 / `flight_delay` 场景：航班延误卡片。同样是 TPK `65376` 换 page 到 `index_depart_delay.json`，黄方块控件 `tvStatus` 贴在 `tvDepartsTime` 右边，同时 `checkInVisibility`/`separatorVisibility` 变 `gone`。延误分支被 `IS_FANS_ROM` 挡，`run()` 里强制 `mode="mock"`。实测 5/5 = 100%，约 31 秒 |
| `scenario_life_card.py` | 生活：导航（高德 / 腾讯 / 百度）/ 听歌 / 视频 / 音乐 / 听书七张卡。一套 `CARDS` 配置驱动：装包（含 ABI 预检）→ mock 国家码 CN 并重启 brain → 设系统时间 → 发 `AppSuggestEvent` → 读 `TAB.*` 日志定位失败的那个 ability → 按编号补救（21 时钟推过「上次出卡+间隔」/ 22 推日期 / 26 攒前台时长 + HOME 结算 / 18 投 HEADSET_PLUG / 57 暂停 / 29 mock 国家码）→ 回桌面盯小部件。QQ 音乐因只有 v7a 库，64 位机上会直接给出 ABI 不匹配的说明 |
| `locale_kit.py` | 三语词表与解析：月份/星期/阿拉伯-印度数字归一化、日期格候选、UI 标签表、RTL 方向判定 |
| `locale_switch.py` | 触发语言切换：`cmd locale set-device-locale` 即时生效（不重启），并还原语言列表；老系统退回重启路径 |
| `tools/seed_important_days.py` | 一次性预置生日/纪念日/考试/观演日/重要日五类 fixture |
| `main.py` | 兼容入口（薄）：转发到 `app/server.py`；旧的 `python main.py ...` 命令照常可用 |
| `app/server.py` / `app/runtime/*` | HTTP 服务（**只绑 127.0.0.1**）+ 场景注册表/设备上下文/确认入库/执行调度 |
| `app/devices/` `app/cards/` `app/domain/` `app/infra/` | 设备控制、卡片链路、领域数据、基础设施（详见文首「代码结构」） |
| `app/scenarios/` | 52 个场景模块（沿用 `scenario_*.py` 命名） |
| `web/` | 前端**构建产物**（`index.html` + `assets/`）：场景目录 + 工作台 + 实时画面，深浅双主题 |
| `web-src/` | 前端源码：Vue 3 + TypeScript + SCSS + Vite；改前端只改这里，再 `npm run build` |
| `assets/app.ico` | 应用图标（9 个尺寸，16~256），`tools/build/build_exe.py` 打包时自动带走 |
| `assets/icon-source.jpg` | 图标源图：库洛米插画 |
| `tools/make_icon.py` | 由源图重新生成 `app.ico` / `app.png`（`python tools/make_icon.py`） |
| `tools/gms_guard.py` | **LK7k 防自动重置守护**：GMS 被重新启用就再次 `pm disable-user`，同时盯前台窗口，命中 ZTP `FactoryResetActivity` 就按 BACK。`--once` 单次排查，默认常驻；日志 `_gms_guard/guard.log` |
| `tools/install_gms_guard.ps1` | 把 `gms_guard.py` 挂到当前用户「启动」文件夹并立刻拉起；`-Status` 看状态，`-Uninstall` 移除。不需要管理员 |
| `tools/check_train_deadlock.py` | **火车卡 has cache 死局自愈的回归**：打桩 `_fans_rom=False` + 让 `CLEAR_TRAIN_CHECK` 空操作，造出「残留行程发车在未来」的死局，跑 `scenario_train_card.run()`，断言走了自愈（删短信 → `TRAIN_SET size=0` → 重发）且卡片出得来。`python tools/check_train_deadlock.py --wait 40`，跑完自动恢复设备时间与收件箱 |
| `scenario_storage_saving.py` | 存储清理：PhoneMaster 低存储「图片压缩」卡片（`AITIPS_STORAGE` / `00211`，场景 id `storage_saving_img`）。按可用空间分 A/B/C 三档（>50% / 20%~50% / <20%），自造可压缩图片素材 + `/data/local/tmp` 填充块调水位，再「改时间 → 进 Phone Master → 灭屏等扫描 → 解锁」出卡 |
| `scenario_storage_saving_video.py` | 存储清理：PhoneMaster 低存储「视频压缩」卡片（同 `AITIPS_STORAGE` / `00211`，场景 id `storage_saving_video`）。与图片那条同骨架，素材换成 `imageio_ffmpeg` 现造的 1280x720@40M 真 mp4（`/sdcard/Movies/StorageSaving/`），闸门是「视频总量 < 总容量 10%」 |
| `fixtures.json` | 设备 fixture 登记（首次 seed 后自动生成；可删除重置） |

## 性能

极速路径实测（Windows + adb over USB，Infinix X6765 / Android 17）：

| 阶段 | 耗时 |
|---|---|
| fixture 查询 + 标题/日期更新 | ~3~5s |
| 直设系统时间 | ~0.1s |
| 息屏等待 | **默认 60s（卡片生成必需，不要调小）** |
| 唤醒 + 截图 + 确认 + 解锁 | ~5~8s |
| **单轮总计** | **约 70~85s** |
| 首次 seed（走一次日历 UI + 60s 等待） | 约 2 分钟，仅一次 |

旧路径需要设置页滚轮 + 日历 UI 建事件，通常 2 分钟以上，且新弹窗会让整轮失败；
极速路径不再依赖日历/设置 UI，弹窗基本不再出现在关键路径上。60 秒卡片等待
本身保留，省掉的是前面几十秒的 UI 准备和设置页操作。

历史 dump 成本（Windows + adb over USB，Infinix X6878）：

| 操作 | 耗时 |
|---|---|
| `uiautomator dump`（拿控件树） | **~2400ms** ← 唯一的大头 |
| `input tap` / `keyevent` | ~140ms |
| `dumpsys window \| grep mCurrentFocus` | ~170ms |
| `screenshot` | ~500ms |

dump 慢是因为每次都要在设备侧起一个 JVM，换 `--compressed` 或写文件再读都无效。
所以提速思路是**少 dump**，而不是把单次 dump 变快：

1. 切 Activity 时先用 ~170ms 的**焦点轮询**（`wait_focus`）等窗口出现，再 dump 一次；
2. `wait_nodes` 在"命中那一次 dump"里把整棵树带回来给后续 `find` 复用，
   `settle` 让常见情况只需一次 dump（旧写法是"dump 失败→再 dump"，每次白等 2.4s）；
3. 关弹窗、读 `img_right`、读 `text_title` 等全部复用已有控件树；
4. 滚轮闭环每轮滑 10 格（旧版 5 格 + 每轮 sleep 0.6s），日/分钟滚轮从 6 轮降到 1-3 轮；
5. 三个日期滚轮 + 两个时间滚轮改成**一次 dump 读全部、批量收敛**（`set_wheels`），
   并复用 `wait_nodes` 已抓好的树做首轮读取，滚轮段落 dump 次数近乎砍半；
6. 解锁轮询把锁屏与焦点查询合并成一次 `dumpsys`（`window_info`），每次省 ~0.17s；
7. 砍掉几十处固定 `sleep`（2.5s/2s/1.5s），改成"短沉降 + 命中即走"；
8. `wm size`、设备型号缓存一次，避免整条流程反复往返。

### dump 熔断 + logcat 优先（LK7k / Android 17 实测）

上面那套"少 dump"的思路建立在「dump 虽然慢但拿得到」这个前提上。LK7k
（`1647125633004405`）不满足这个前提：单次 dump **4~6s**、而且常常只写出半个
XML（文件 1916 字节、没有 `</hierarchy>`），`--compressed` 直接报
`null root node`；连续 dump 3~4 次还会把设备侧 adbd 打崩（`device not found`，
只能 `adb kill-server; adb start-server` 救回来，手机侧 USB 接口一度整个消失）。

所以 `phone_ctl.Device` 加了**熔断**，场景层改成**其它信号优先**：

| 层 | 机制 |
|---|---|
| `Device._dump_via_file` | 默认只跑 **1 轮**、轮询窗口 2.5s（原来 2 轮 × 5s）；失败不刷日志 |
| `Device.dump` | 连续 2 次读不到 → `_dump_fail_until = now + 25s`，期间**直接抛 `UiError`**（`[info] 控件树连续 N 次读不到，暂停 dump 25s`）；`/dev/tty` 分支再加 6s 总预算，到点就放弃 |
| `scenario_worship_mode._dump_retry` | 默认次数 **8 → 2**，去掉每轮 0.8s 的 sleep。**任何调用方都必须把 `[]` 当"读不到"、立刻走 logcat / 固定坐标兜底** |
| `at_launcher_home` | dump 抛 `UiError` 时 `return True`（刚按过 HOME、焦点在桌面就当它是首页）——否则回首页会反复重试 |

礼拜模式场景因此换掉了三处"靠 dump 判断"：

1. **读礼拜时刻**：`_read_clock_home` 不再 `sleep 4.0` + dump，改成
   `_wait_clock_logcat()` 轮询 `logcat -d -b all`（0.64s/次），等
   `MuslimAlarmFragment: alarmTime: HH:MM` 满 6 条立刻走人。只有不足 5 个时刻时
   才补一次 `_dump_retry(tries=2)` 兜底。
2. **判断穆斯林时钟开关**：`checkMuslimClock:state=1` 出现在 logcat 里就说明总开关
   是开的，直接跳过「更多 → 穆斯林时钟设置页」那两次 dump。
3. **判断卡片是否派发**：`_trigger_once` 里原来的 `sleep(wait_sec)`（10s）死等，
   改成 `_wait_card_logcat()` 轮询 `sendTrackingBundle:intentId=... action=show` /
   `onCardExposed CardConfig[...]`，一出现就往下走（卡片多在解锁后 2~4s 派发）；
   超时才继续认卡。认卡本身先走 `find_card_fast`（不翻页、~2.5s），只有 logcat
   确认派发时才多翻 2 屏。

另外两处廉价判定也顺手加上了：

- `_worship_mode_on` 先读 `settings get global zen_mode`（0.07s）：`0` ⇒ 礼拜模式
  必关（只用它证否；`1` 也可能是别的勿扰，不作正证）。命中就完全跳过
  `am start` + 两次 dump 的设置页往返。
- `_ensure_tacs_ready` 在意图定义与 TPK 服务 `18808` 都在时**跳过重建**
  （`pm clear` + 3s 静置 + 查询轮询是这里最大的固定开销，而重建是幂等的）。

场景里的固定 `sleep` 也压了一轮：断网/恢复 `settle` 5s → 2s、`_ensure_tacs_ready`
的查询间隔 2.0s → 1.2s 且改成"先查再睡"。

## 注意

- **卡片确认前先回桌面首页**：所有场景在截图确认卡片之前都会把界面拉回
  桌面首页（有「智慧建议」卡片区的那一页），判定依据是首页专属控件
  `tc_time` / `tc_date` / `tv_temperature` / 文本「智慧建议」，详见上文
- **未出卡重试会清 launcher3**：点「未出卡，重试」时除清理 atomicbrain /
  atomiccore，还会 `pm clear com.transsion.launcher3`，桌面会短暂重启
- **时间管理三个场景先断网**：`wake_alarm_delay` / `alarm_early_prompt` /
  `alarm_early_close` 第一步会关掉 Wi-Fi 和数据，跑完（含异常）自动恢复
- **设备自动重连**：后端每次查询都实时枚举 adb（不缓存），拔插/换机后前端
  3~5 秒内自动识别到新设备，无需重启服务；顶栏设备状态一栏是按钮，可点击立即重测。
  检测不到时若 adb 卡死会自动 `start-server` / 必要时 `kill-server` 恢复，前端会在
  断开/恢复切换时提示一次
- **fixture 是可修改的测试事件**：每种卡片类型只有一个 fixture，每次运行会改它的
  姓名和日期；不要把它改成你自己的真实日历事件。`fixtures.json` 按设备串号隔离，
  删掉即可重新 seed
- **日历 extendedproperties 写保护**：重要日类型不能通过普通 content insert 新建，
  所以本工具采用「一次 UI seed + 后续更新 fixture」；如果某系统连 provider 更新
  也不刷新卡片，请把该类型用旧 UI 路径跑一次，或反馈场景日志
- **Ella 被禁用会让重要日桌面卡静默消失**：规则里的 ability13 只校验
  「ella app installed」，`pm disable-user --user 0 com.transsion.aivoiceassistant`
  之后 installed 仍为 true、规则照样放行，但运行时 `EllaSceneDetectHelper` 查
  `SceneDetectProvider` 会拿到 `Unknown authority`，`ImportantDayIntent` 的
  `intentMatch` 恒为 false —— 表现是**锁屏卡正常、桌面智慧建议槽位一直空**。
  四个重要日场景（birthday / greeting / festival / satellite）的 `run()` 入口已经
  调 `scenario_birthday.ensure_ella_enabled()` 自动 `pm enable`（幂等；非 root 机型
  会吞掉 `SecurityException` 只记警告）。手动排查：
  `adb shell dumpsys package com.transsion.aivoiceassistant | grep -m1 -o 'enabled=[0-9]'`
  （1=enabled、2=disabled-user⋯）
- **进日历先关「新功能提醒」弹窗，别用 `wait_nodes` 干等**：`pm clear com.transsion.calendar`
  （只重置引导开关、不删事件）之后首次进日历会弹一层整页盖住的引导弹窗，控件树里没有
  `dateTitle`。旧写法先用 `wait_nodes(timeout=8)` 等标题、超时才 dump 关弹窗，6 轮下来
  **实测 84.75 秒**才轮到点「确定」。现在是 `ensure_calendar_ready()` 里 dump 一次 →
  `_dismiss_popup_fast()` 在**已有树**上找 `btn_negative`/`btn_positive`/文案兜底点掉 →
  等 1.0s 再 dump 确认，四个重要日场景共用，实测降到 10~12 秒。要点：
  点完必须等 `1.0s`（0.5s 时弹窗还在树里，白 dump）。
- **事件名由程序自动生成**（`gen_name()`），前端不再提供姓名输入框；
  生成的都是 ASCII，因为 `input text` 不支持中文（中文需装 ADBKeyboard）
- 日期以**手机时钟**为基准计算（场景本身会改手机时间，两个时钟会错位）
- **日历视图会自动收敛**：停在「我的课表」子页会自动按返回键回到主界面；
  停在年视图（`dateTitle` 是 `2026` 这种年份）会自动点「{年}年{月}月」格子下钻到月视图。
  两者都不成立时才报错并提示手动切换。
- 运行期间脚本会临时开 `svc power stayon usb` 防止息屏；结束后保持亮屏方便查看
  卡片现场，可在手机设置或重新拔插后手动关闭常亮
- 想要 60fps 实时画面：用 scrcpy。程序会自动在 PATH、已知路径
  （如 `D:\APPS\scrcpy-win64-*\scrcpy.exe`、`D:\tools\scrcpy\`）以及常见目录下查找；
  也可用 `python main.py --scrcpy <路径>` 或环境变量 `SCRCPY_PATH` 指定
- 结束后手机时间停留在过去，需要手动把「自动设置时间」开关打开恢复
- **LK7k 会「自己恢复出厂」**：不是系统 bug，是 Google Zero Touch（GMS 企业零触碰）
  周期性拉起 `com.google.android.gms/.enterprise.zerotouch.ui.FactoryResetActivity`。
  Shell 无权单独禁该组件（`SecurityException: Shell cannot change component state`），
  只能整包禁用：`adb shell pm disable-user --user 0 com.google.android.gms`。
  该状态写在 `/data`，重装/OTA 后可能被重置，所以用 `tools/install_gms_guard.ps1`
  装一个开机自启的守护兜底（详细分析见 `docs/festival_card_repro.md` §7）
