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

### 坑 1 事件流串台 → 每设备独立队列 + 独立 id
- `Session.emit()`：`with self.lock: e["id"]=self.ev_seq+1; self.ev_seq+=1`
  （旧代码用 `len(_events)+1`，分队列后必须改成独立计数器）
- `GET /api/events?serial=X&after=N`：只返回该设备队列；事件体额外带 `"serial"`
- 不传 serial → 退回「当前选中设备」，老前端继续可用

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
| `components/MultiRunDock.vue`（新） | **右下角浮层**：每台设备一行 = 机型 + 卡片名 + 环形进度 + 暂停/停止 |
| `App.vue` | 挂载 MultiRunDock，启动 multi 轮询 |
| `actions/oobe.ts` | `oobeBlockReason(sc, caps?)`，按目标设备判据 |
| `lib/cardArt.ts` | `shotUrl(sid, ts, serial?)` |

## 五、右下角进度浮层（用户明确要求）

固定 `position:fixed; right:18px; bottom:18px`，每台设备一行：

```
┌──────────────────────────────────────────────┐
│ ◐ 68%  X6765  生日策划案          ⏸  ■     │
│ ◑ 32%  X6766  节日祝福·端午        ⏸  ■     │
└──────────────────────────────────────────────┘
```

- 环形（SVG `stroke-dasharray`）显示该设备进度，运行中缓慢呼吸，成功转绿、失败转红
- 行内可单独暂停/结束，也可一键「全部结束」
- 折叠成小球：显示 `2/3` 与整体环形进度

## 六、验证步骤

1. `python -c "import main"` 语法与导入
2. 另起实例（`--port 8767` + 独立 `PHONE_REMOTE_STATE`）验证
   `/api/status` `/api/events` 形状向后兼容
3. 单设备跑一张卡，确认事件、卡片入库、confirmed_ok 正常
4. 双 Session 单元自检：两个假串号并发 emit，断言事件互不串台、id 各自从 1 起
5. `npm run build`（含 vue-tsc 类型检查）

## 七、风险与兜底

- **单设备无法真机验证并发**：本次只插了 1 台（ASALE3741B000022）。双设备路径靠
  Session 单元自检 + 代码审查保证，接第二台时无需改代码。
- **adb 带宽**：两台设备同时 dump/screenshot，单条 adb 通道会排队，总时长约翻倍，
  但互不干扰（每设备独立 Device 句柄与 transport）。
- **向后兼容**：所有新参数缺省时行为与改造前一致，老页面缓存 JS 仍能用。
