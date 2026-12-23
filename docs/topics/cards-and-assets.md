# 卡片识别、素材与前端构建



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

识别关键词写在 `app/runtime/catalog/` 各分组场景的 `card_keywords`。带随机名字的卡片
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
都不出卡），`app/runtime/catalog/` 的场景定义里给它标了 `unsupported_note = "NOTE 系列手机不支持"`：
前端目录打标、运行按钮禁用，采集脚本也跳过它。

和它相对的是 `wip_note`（「未完成」）：一个功能本身还没做出来时用这个字段，
前端同样打标 + 禁用运行，但措辞是「未完成」、小标是中性灰虚线而不是报错色，
也不跟机型挂钩（不需要按 `/api/status` 的 `modelInfo` 实时置灰）。视频省存储卡
曾经用它占位，2026-12-02 实测能出卡后已经去掉，目前没有场景在用。

**纪念日类卡片等待时长**：`desktop_wait_sec > 0` 的二次触发流程（纪念日动效卡等）
原本「回桌面等 60s + 亮屏等 8s」不够，卡片还没渲染完就截了图。现改为
`DESKTOP_WAIT_SEC = 90` / `LOCK_RENDER_SEC = 30`（`scenario_birthday.py` 顶部常量），
`app/runtime/catalog/` 里两个纪念日场景的 `hidden.desktop_wait_sec` 也同步改成 90。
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
