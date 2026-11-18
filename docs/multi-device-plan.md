# 多设备并发改造方案

> 目标：**同一张卡或不同的卡，在多台设备上同时跑**；把已知的 7 个并发坑逐条堵死；
> 前端在右下角给出「哪些机型在跑哪张卡片」的实时进度浮层。

## 一、总体架构：Session（每台设备一个）

现状是「全局单例 + 取第一个设备」。改造后引入 **Session**，一个串号对应一个：

```
_SESSIONS: dict[serial, Session]        # 由 _sessions_lock 保护，按需创建
class Session:
    serial: str
    dev: Device | None                  # 该设备专属句柄（不跨设备复用）
    lock: threading.Lock                # 只保护本 session 的字段
    events: list[dict]; ev_seq: int     # 本设备的事件队列 + 独立自增 id
    run:      {running, paused, scenario, started_at, finished_at, result, error}
    prev_run: {id, ok}
    ctrl:     {paused, stop}
    confirm_evt / confirm_state / ask_evt / ask_state
```

**场景模块零改动**：`sce["module"].run(dev, emit=..., **kwargs)` 的四个回调在
`Session.run_scenario()` 里用**闭包**绑定到自己的 session：

```python
kwargs["control"]    = sess.ctrl                 # 每设备一份
kwargs["confirm_fn"] = lambda r: sess.confirm(r)
kwargs["ask_fn"]     = lambda r, p: sess.ask(r, p)
result = sce["module"].run(dev, emit=sess.emit, **kwargs)
```

25 个 `scenario_*.py` 一行都不用改（已核实：全仓库 0 处 `import main`）。

## 二、坑位逐条解决方案

### 坑 1 事件流串台 → 每设备独立队列（id 全局递增）
- `Session.emit()`：`with _lock: _ev_seq += 1; self.seq = _ev_seq; e["id"] = self.seq`，
  事件体额外带 `"serial"`。
  **实现时改成全局递增而不是每队列独立**：这样「不带 serial 拉全部事件」时几条流
  合并后仍是严格递增序列，前端一条游标就能跟住所有设备；单台事件也必然递增，
  按台游标照样能用。
- 队列超过 `EVENT_LIMIT = 4000` 从头部裁掉。
- `GET /api/events?serial=X&after=N`：只返回该设备队列；不传 serial → 合并所有队列
  （按 id 排序），并额外回 `runs` 让前端知道每台的运行态。

### 坑 2 共享状态文件互相覆盖
| 文件 | 现状 | 改造 |
|---|---|---|
| `cards.json` + `cards/<sid>.png` | 按 scenario_id 存，两台跑同一张卡互相覆盖 | 索引键改 `"{serial}::{sid}"`，文件名 `"{sid}@{safe_serial}.png"`；`list_all()` 仍按 sid 返回，附 `by_serial`，`file` 指向最近一次 |
| `boomplay_music_state.json` | 全局一份 `{date,count,last_epoch}` | 内容改 `{serial: {date,count,last_epoch}}`，读到旧扁平格式自动迁移给当前设备 |
| `fixtures.json` | 已按 serial 分桶，但 `_load/_save` 无锁 | 加模块级 `threading.Lock()`，把 register/clear 的读-改-写整体包住 |

### 坑 3 adb 自愈打架
`_adb_devs()` 里 `if _state["running"]: return devs`（运行中禁止自愈）改为
`if any(s.run["running"] for s in _SESSIONS.values()): return devs`。

### 坑 4 /api/status 语义 → 每台设备各自一份判据
- 保留原有单设备字段（针对 `serial`，默认=选中设备），老前端不炸
- 新增 `runs`: `{serial: {running,paused,scenario,scenarioTitle,startedAt,error,confirmed_ok}}`
- 新增 `caps`: `{serial: {country,root,fans,modelInfo}}` —— 每台设备各自的
  「能不能跑」判据，30 秒缓存，**运行中的设备跳过刷新**（避免和场景抢 adb）
- 新增 `targets`: 用户勾选的多选运行集合

### 坑 5 `_last_lockscreen_shot()` 从全局事件里筛图 → 改读本 session
`with self.lock: shots=[e for e in self.events if ...]`

### 坑 6 四个设备探测缓存无 serial 维度
`_country_cache / _root_cache / _fans_cache / _model_info_cache` 全改成
`dict[serial, (ts, dict)]`。

### 坑 7 前端单一游标 / 单场景归属
`run.ts` 的 `let lastId` → `Map<serial, number>`；`session.ts` 的单个
`runOwner` 保留（它管的是**主视图**展示哪个场景），多设备进度走新的 `multi.ts`。

## 三、后端改动清单（main.py）

| 位置 | 改动 |
|---|---|
| 1296-1315 全局块 | 拆成 `_sessions` / `_sessions_lock` / `_selected` / 4 个按 serial 的缓存 dict |
| `_emit` | → `Session.emit` |
| `get_device` | → `Session.device()`：只服务自己那个串号，掉线抛 UiError（不再回落别的设备） |
| `_device_country/_root/_fans/_model_info` | 加 serial 维度 |
| `_adb_devs` | 自愈判据改「任一 session 在跑」 |
| `_confirm_fn / _ask_fn / _current_scenario_id / _last_lockscreen_shot` | → Session 方法 |
| `_run_scenario` | → `Session.run_scenario`（看门狗、locale、重试分支全部按 session） |
| Handler | 所有路由先 `_resolve_serial()` 再取 session |

### 接口变化（全部向后兼容：不带 serial 就落到当前选中设备）
```
GET  /api/status?serial=S          + runs / caps / targets
GET  /api/events?serial=S&after=N
POST /api/scenario/<id>            body: {serial} 或 {serials:[...]}
POST /api/scenario/pause|resume|stop   body: {serial?}   缺省=对所有在跑的 session
POST /api/scenario/confirm|ask     body: {ok, serial}
POST /api/device                   body: {serial} 切主视图；{targets:[...]} 设多选集
GET  /api/cards/<sid>.png?serial=S
POST /api/scrcpy                   body: {serial?}
```

## 四、前端改动清单（web-src/src）

| 文件 | 改动 |
|---|---|
| `types/api.ts` | 事件加 `serial`；`StatusResponse` 加 `runs/caps/targets`；新增 `SessionRun` |
| `lib/api.ts` | `events(after, serial)`、`run(id, body, serial|serials)`、`pause/stop(serial?)`、`confirm(ok, serial)` |
| `stores/core.ts` | 新增 `runs: Record<serial, SessionRun>`、`targets: string[]`、`dockOpen` |
| `actions/multi.ts`（新） | 每设备游标 Map、轮询所有 session、进度估算、批量启动/暂停/停止 |
| `actions/run.ts` | `lastId` → Map；事件按 serial 分流：等于主视图设备才驱动主界面 |
| `actions/device.ts` | 同步 `runs/caps/targets` |
| `components/TheTopbar.vue` | 设备 chip 由单选改多选（勾选框样式 + 运行中呼吸点） |
| `components/MultiRunDock.vue`（新） | **右下角浮层**：每台设备一行 = 环形进度 + 机型 + 卡片名 + 行尾短状态 + 暂停/停止 |
| `App.vue` | 挂载 MultiRunDock，启动 multi 轮询 |
| `actions/oobe.ts` | `oobeBlockReason(sc, caps?)`，按目标设备判据 |
| `lib/cardArt.ts` | `shotUrl(sid, ts, serial?)` |

## 五、右下角进度浮层（用户明确要求）

实际落位 `position:fixed; right:18px; bottom:calc(var(--dockbar-h,62px) + 14px); z-index:70`
（夹在 dockbar 60 与 resultfx 90 之间，避开 toast 100）。每台设备一行：

```
┌──────────────────────────────────────────────┐
│ ◐ 68%  X6765  生日策划案          ⏸  ■     │
│ ◑ 32%  X6766  节日祝福·端午        ⏸  ■     │
└──────────────────────────────────────────────┘
```

- 环形（SVG `stroke-dasharray`）显示该设备进度，运行中缓慢呼吸，成功转绿、失败转红
- 行内可单独暂停/结束，也可一键「全部结束」
- 折叠成小球：显示 `2/3` 与整体环形进度

## 六、验证步骤（已完成）

1. `python -m py_compile main.py card_gallery.py scenario_boomplay_music.py fixtures.py`
   → 0；`python -c "import main, card_gallery, fixtures, scenario_boomplay_music"` → OK
2. 另起实例（`--port 8791` + 独立 `PHONE_REMOTE_STATE`）实测，8765 上的旧实例全程未动：
   - `/api/status` 返回 keys：connected / scrcpy / devices / selected / targets / runs /
     running / run / cards / caps / serial / model / width / height / focus / keyguard /
     battery / battery_status / android / country / root / fans / modelInfo
   - `/api/events` 每条事件带 `serial`；不带 serial 时是合并流（按 id 严格递增）
   - 幽灵会话（`runs[""]`）已修掉
3. 真机 ASALE3741B000022 跑 `boomplay_recent_music`：9 条事件正常，频率记录写进分桶；
   同台重复启动 → 409「已有任务在运行」；pause/resume/stop 带 serial 均 200；
   未知场景 404；无任务时 pause → 400
4. 双 Session 隔离实测：真机 + 假串号 FAKE01 并发，FAKE01 只拿到自己的 1 条
   `UiError: 设备 FAKE01 状态异常（offline）…`，真机 run 完全不受影响
5. 单元实测：`card_gallery`（同名场景两台互不覆盖、老数据兼容、`list_by_serial` 正确）、
   `scenario_boomplay_music`（老扁平格式迁移、两台分桶互不覆盖）
6. 前端 `npm.cmd run build`（= `vue-tsc --noEmit && vite build`）→ 0；
   浏览器 headless 截图确认顶栏双 chip 与右下角浮层正常渲染
7. per-device 门禁单测（esbuild 打包后跑 node）：同一张卡用两台设备的能力快照判，
   anniversary/festival_*/power_outage_*/worship_mode 各自只在条件不满足的那台上被拦

## 七、风险与兜底

- **单设备无法真机验证并发**：本次只插了 1 台（ASALE3741B000022）。双设备路径靠
  Session 隔离实测（真机 + 假串号）+ 单元自检 + 假设备注入代理的界面截图保证，
  接第二台时无需改代码。
- **adb 带宽**：两台设备同时 dump/screenshot，单条 adb 通道会排队，总时长约翻倍，
  但互不干扰（每设备独立 Device 句柄与 transport）。
- **向后兼容**：所有新参数缺省时行为与改造前一致，老页面缓存 JS 仍能用。
## 八、第二轮完善：bug 修复 + 新手引导（2026-11-18）

### 修掉的缺陷
1. **切换主视图被轮询冲回**：`viewDevice()` 原来只写本地 state 不发请求，下一次
   `/api/status` 一到就被后端 `selected` 覆盖（点浮层切机器，一两秒内弹回原机）。
   改成：本地先写 `viewWanted` 乐观值 → `POST /api/device` → 失败回滚 + toast；
   `refreshStatus` 里 `viewWanted` 压住覆盖、后端确认到位才清。
   （`actions/multi.ts` viewDevice/reconcileView、`actions/device.ts`、`stores/core.ts` viewWanted）
2. **浮层进度环暂停时还在爬**：`multiProgressOf` 不看 `run.paused`。改成 `Pace` 记账
   （pausedAt/pausedTotal），暂停冻在那一刻、恢复接着走不跳秒。（`actions/multi.ts`）
3. **截图不带设备**：`shotOnce` 改传 `state.selectedSerial`，多机时各截各的。（`actions/shot.ts`）
4. **卡片实拍不分设备**：后端 `/api/status` 增发 `cardsBySerial`（main.py `_status`，
   `card_gallery.list_by_serial()`）；前端 `shotOf()` 优先「当前视图设备自己拍的那张」，
   退回混合视图再退回静态素材。（`actions/cards.ts`、`types/api.ts`、`stores/core.ts`）
5. **顶栏 chip 台数多了被裁**：`.devpick` 去掉 `overflow:hidden`，chip 列表改横向滚动
   （带渐隐）；3 台以上加「全选/清空」chip。任意台数都能点到。

### 新手引导（9 步）
- 新增 `actions/tour.ts`（TOUR_STEPS + openTour/closeTour/tourNext…）、
  `components/OnboardingTour.vue`、`styles/_tour.scss`；STORAGE_KEYS 加 `onboarding`。
- 首次进站 1400ms 后自动放一遍（localStorage `ui.onboarding` 记已看）；
  顶栏「新手引导」按钮随时重放；←/→ 翻页、Enter 下一步、Esc 关闭、可跳过。
- 高亮手法：一块透明 div `box-shadow: 0 0 0 9999px` 开洞 + 压暗，比四块围挡省 DOM。
  卡片 8 个候选落点（下/上/右/左/四角）按接近度排序，全部与洞重叠就退回居中纯讲解卡。
  目标被视口裁住时 `ensureVisible()` 最小位移滚动 —— **不能用 `scrollIntoView`**：
  页面没有独立滚动容器，它会滚整页、sticky 顶栏上方露出黑边。
  `ResizeObserver` 跟踪目标尺寸变化（中央卡插画加载完会变宽，落点要跟着重算）。

### 重要发现：两个死组件
- `components/HeroPanel.vue`（`#hero` / `#btn-run` / `#sc-title`）和 `components/CatalogPanel.vue`
  （`#catalog` / `#recent`）在 `web-src/src` 全仓库零引用，页面上根本不渲染。
  真实运行界面是 `components/ScenarioStage.vue` 的 coverflow：中央卡 `.stage-card.is-center`、
  运行按钮 `.stage-run`（侧卡也有但禁用，选中央卡里的那个）。新手引导锚点已指向真实元素；
  两个死组件本次未删，留待决定。

### 验证
- 9 步 DOM 几何探针（headless chrome `--dump-dom` 读 `document.title`）：每步洞口/卡片
  落点正确、互不压叠（终值以 inline style 为准，`c0[0,0]` 是 transition 中间帧假象）。
- 冒烟：无 hash 的 fresh visit 自动弹第 0 步（tour-card=1 / tour-dim=1 / tour-hole=0）。
- `npm.cmd run build`（vue-tsc + vite）EXIT=0；测试实例 8791 已停，临时状态已删。

## 九、第三轮完善：多机并发的四个体验 bug（2026-11-18）

### 1. 木桶效应：出卡的机器进度卡在 95%「未出卡」
- 根因：`Session.snapshot()` 只回 running/paused/scenario/时间/error，**不带 result**。
  多机时前端「正在看的那台」用的正是这份快照（`d.runs[serial]`）→ `run.result` 恒空 →
  成功跑完拿不到 `confirmed_ok`/`summary`，进度永远停在 95%、结算动效不触发；
  失败的那台反而因为快照里有 `error` 能正常结算 —— 观感上「成功的卡死、失败的有结论」。
- 修法：snapshot() 补 `result` 键；`finishClock()` 一律把进度推满（进度环只说「这一轮
  跑了多少」，出没出卡由颜色和文字说）；multiProgressOf 跑完（含失败）一律满格；
  浮层行文字按台区分：已出卡 / 未出卡 / 已出卡正在收尾 / 翻完轮播没找到卡片继续重试中 / 失败。
  cardSeen 记账按台、按轮（started_at 对得上才算数）。

### 2. 切机型看不到对应运行日志
- 修法：切换主视图（switchView）整台重放 —— 清空步骤/日志后 `GET /api/events?after=0&serial=<串号>`
  按这一轮 `started_at` 开窗重放，正在跑的机器按 started_at 接着已跑时长走时钟（startClock 支持偏移）。
  replayedUpTo 防双渲染，replaying 标志防在飞的轮询混进半套状态；事件 id 全局递增保证不丢不重。

### 3. 右下角浮层和左上角机型选择不对应
- 语义拆分：**看哪台** = 浮层里点行（左上角胶囊纯显示高亮，点击不切换）；
  **哪些台一起跑** = 浮层每行的 ✓/+ 名单开关 + 头部「全选/清空」。
  顶栏胶囊高亮 = 正在查看的机型，小圆点 = 在不在「一起跑」名单（只读）。
- 顺手修掉 flapping：点选后在飞的 /api/status 带旧 selected 会把选择弹回去 ——
  viewWanted 不在 POST 成功时清，等后端 selected 确认到位才清（30 秒兜底放行）。

### 4. 点多机运行后实时画面定格
- 根因：自动截图调度里有「运行中暂停」（`!state.running` 才刷）—— 查看正在跑的机器时永远不刷。
- 修法：去掉该门（保留 !state.starting）；切台成功后立即 fetchShot 一张。

### 验证（第三轮）
- 单元：Session.snapshot() 键 = error/finished_at/paused/result/running/scenario/serial/started_at；
  `/api/events?after=0&serial=X` 只回 X 的事件；`/api/status` 的 runs 每台都带 result 键。
- DOM 探针（headless --dump-dom）：chip 全部是 `<span>`（无按钮）、`chip sel` 恰 1 个、
  浮层 2 行各带 roster 开关、无 chip-more 残留。`mdock-all`（全选/清空）v-if 两台以上才出，
  本次只有一台真机在 adb，按钮未实测显示（模板已过 vue-tsc 编译）。
- `npm.cmd run build` EXIT=0。


## 十、单设备误报「没有在线设备」（2026-11-18）

**现象**：插入单台手机，前端状态栏已认出机型，点「一键运行」却报「没有在线设备」。

**根因**：`multiTargets()` 取 `state.selectedSerial`，单机时没人显式挑过机器（chip 在 2 台以下隐藏、浮层 idle 单机不显示），它恒为 null → 目标列表空 → run.ts 报「没有在线设备」。后端 `/api/status` 的 `selected` 又只报裸 `_selected`（显式挑选，单机为 None），而「正在看的那台」实际是 `cur = _selected or good[0]`，两者语义脱节。

**修复**（前后端两层都兜住）：
- `web-src/src/actions/multi.ts` `multiTargets()`：`state.selectedSerial` 没值时退回第一台在线设备；有值就照发（哪怕它刚掉线）——让后端报「某台状态异常」，绝不偷偷换机器。
- `main.py` `_status()`：`info["selected"] = cur or None`，与 view_run 同源，老前端同步受益。

**验证**：esbuild+node 单测 7 例全过（单机未挑过→跑 A、双机未挑过→第一台、看了 B→跑 B、名单只勾 B、全勾、看了但掉线仍报它、没设备→空）；8791 实测 `/api/status` selected 从 null 变成设备串号。

## 十一、暂停/结束按钮假死：控制只在步骤边界生效（2026-11-18）

**现象**：右下角多机浮层的暂停/结束、中间卡片的暂停/结束都「不起作用」——点了暂停手机还在动，点了结束半天没反应。

**根因**：`ctrl[paused/stop]` 只在 `Runner.check()`（步骤边界）和识别循环里被检查。步骤内部的长设备操作（`wait_focus` 20 秒窗口等待、一串 tap + sleep、set_wheels 滚轮收敛）全程不看控制标志——实测 step4「进入 Boomplay」中途 POST stop，8 秒后运行还活着。API、路由、前端事件链全部正常（实测 pause 事件秒到、状态 flag 正确），纯粹是「标志没人看」。

**修复**（设备层加闸门，场景统一受益）：
- `phone_ctl.py` 新增 `Device.control`（运行期由 `_run_scenario` 挂上 `sess.ctrl`）与两个原语：
  `_ctl_gate()`（stop→抛 `UiError("用户结束场景")`；paused→堵住 0.3s 一查，返回堵住的秒数供调用方加回 deadline）和 `_ctl_sleep(sec)`（分段睡觉：暂停冻住不消耗秒数、结束立刻抛出）。
- 闸门挂在**等待循环每轮 + 每个动作入口**（key/tap/swipe/input_text/tap_node/clear_atomic_services，wait_focus/wait_nodes/wait_gone/_wait_transport/set_wheels/goto_launcher_home/_dump_via_file）。
  **故意不拦 `_call()`**：运行期间 `/api/status` 的电量/截图探测和场景共用同一个 Device 句柄，拦 `_call` 会把状态轮询一起堵死。
- 等待循环用 `deadline += gate/sleep 返回值` 补偿暂停时间——暂停一分钟不会把 20 秒的等待窗口「白白超时」。
- 场景侧只动了两个自带等待助手（各几行）：`scenario_boomplay_music._wait_focus_any`、`scenario_birthday._focus_or_close_shade` 的循环 sleep 换成 `dev._ctl_sleep`。
- `_run_scenario` 结束（含异常）`finally` 里摘掉闸门（`not s.run["running"]` 才摘，防旧线程 finally 清掉新一轮的闸门）。

**验证**：4 文件 `py_compile` EXIT=0；8791 真机实测——step4 中途 POST stop **2.4 秒内运行结束**（错误「用户结束场景」，修前 8 秒+不结束）；暂停 flag 秒级生效、运行保持挂起、恢复后再结束同样 2.4 秒；跑完后 `/api/status` 585ms 正常返回（闸门已摘）；无暂停/停止的正常全流程行为不变（boomplay 的「等待窗口超时」是环境问题，改动前后同样出现）。
