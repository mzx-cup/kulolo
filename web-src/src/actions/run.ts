import { api } from "@/lib/api";
import { refs } from "@/lib/refs";
import { RETRYABLE, estimateRunSeconds, pad2 } from "@/lib/format";
import { state } from "@/stores/core";
import type { RunEvent, RunSnapshot } from "@/types/api";
import { collectParams, setParam, usesTrainQuota } from "./params";
import { toast } from "./toast";
import { isBusy, selectScenario } from "./catalog";
import { recallScenario, rememberScenario } from "@/lib/viewMemory";
import { refreshCards } from "./device";
import { setShot, shotStateRefresh } from "./shot";
import { capsOf, labelOf, multiRun, primarySerial, noteCard, syncRuns } from "./multi";
import { oobeBlockReason } from "./oobe";
import { syncRunHistory } from "./analytics";
import {
  appendLine,
  bumpRunToken,
  clearLog,
  finishClock,
  finishStep,
  pushStep,
  resetRunUi,
  setRunOwner,
  runOwnerIs,
  currentRunOwner,
  rememberRun,
  startClock,
  stopClock,
  runToken,
} from "./session";

/** 运行编排：发起、事件渲染、结算动效、确认询问。
 *  这是 app.js 里最长的一段（poll + renderEvent + runScenario + 各种 settle），
 *  拆开之后每个函数只做一件事。 */

let lastId = 0;
let wasRunning = false;
let suppressStaleResult = false;
let fxTimers: number[] = [];
/* 主界面（步骤条/日志/截图/弹窗）只属于「正在看的那台」—— 多机并发时
   别的设备的事件必须静默跳过，否则两台机器的日志会串在一起。
   切台时 switchView 会把「这一台」自己的运行日志整台重放回来：
   replayedUpTo = 已重放到的事件 id（轮询里 <= 它的直接跳过，防双写）；
   replaying = 重放还在进行中（轮询整个批次丢弃、不推游标 —— 重放拉的是
   全量，覆盖到它发出请求那一刻，之后到的事件 id 比它大，下次轮询自然补上）。 */
let replayedUpTo = 0;
let replaying = false;
let switchTok = 0;
/* 上一轮轮询时主视图停在哪个串号，用来发现「用户切了设备」 */
let lastView: string | null = null;

// 切换设备立即清掉上一台的运行态，不等下一个轮询周期。
export function syncView(): void {
  const view = primarySerial();
  if (view === lastView) return;
  rememberScenario(lastView, state.selected?.id);
  lastView = view;
  void switchView(view);
}

export const isRunning = (): boolean => wasRunning;

/** 主视图切到另一台设备后，重新对齐「这一台」的运行边沿。
 *
 *  不调用的话，切过去的那一瞬间 poll 会把「上一台在跑 → 这一台没在跑」
 *  当成一次结束边沿，白放一遍结算动效、把进度条按旧场景算成完成。 */
export function adoptView(): void {
  const serial = primarySerial();
  const run = serial ? state.multiRuns[serial] : null;
  wasRunning = Boolean(run && run.running);
  /* 新设备可能是「刚跑完还挂着上一轮 result」，别把它当成本轮结论 */
  suppressStaleResult = true;
}

/** 切机型：主界面整体换成「这一台」的运行现场。
 *
 *  1) 清掉上一台的步骤条 / 日志（不清就串台了）；
 *  2) 把这一台自己的运行日志整台重放回来（?serial= 单台拉全量，
 *     按这一轮 started_at 截窗口；从没跑过就只回放最后 60 条）；
 *  3) 时钟按它这轮的 started_at 接着走，不是从 00:00 重新数。 */
async function switchView(serial: string | null): Promise<void> {
  const tok = ++switchTok;
  adoptView();
  replaying = false;
  resetRunUi();
  Object.assign(state, { starting: false, running: false, paused: false, runDisabled: false, runBusy: false, runLabel: "一键运行" });
  const run = serial ? (state.multiRuns[serial] ?? null) : null;

  /* 自动对到「这一台自己的卡片」：
   *   1) 这一台正在跑 → 直接跳到它正在触发的那张卡（看的就是它的现场，
   *      停在上一台的卡上只会让人以为跑的是别的场景）；
   *   2) 没在跑 → 回到上次离开这一台时停留的那张卡（按串号记，
   *      见 lib/viewMemory.ts）。从没看过这台就保持现状，不乱跳。
   *  必须是 force：主界面可能正挂着上一台的运行态，isBusy() 会把普通
   *  selectScenario 挡掉；auto 则保证这种切换不污染「最近使用」。 */
  if (serial) {
    /* running 时优先认快照里的 scenario；它为空（页面刷新后后端那轮还没写上
       场景名）才退回停留记录。 */
    const want = (run?.running && run.scenario) || recallScenario(serial);
    if (want && want !== state.selected?.id && state.scenarios.some((s) => s.id === want)) {
      if (selectScenario(want, { force: true, silent: true, auto: true })) {
        appendLine(
          "detail",
          run?.running
            ? `已自动切到这台正在触发的卡片：${state.selected?.title || want}`
            : `已回到上次停留的卡片：${state.selected?.title || want}`,
        );
      }
    }
  }

  if (serial) setRunOwner(run?.scenario || state.selected?.id || null);
  if (run?.running) {
    /* 本台正在跑：wasRunning 已置 true，poll 的开始边沿不会再触发，
       所以这里自己把现场摆出来、把表接上（带 started_at 偏移）。 */
    state.running = true;
    state.paused = Boolean(run.paused);
    state.runDisabled = true;
    state.runBusy = true;
    state.runLabel = "运行中";
    state.runTone = "doing";
    state.runStateText = run.paused ? "已暂停…点「继续」恢复" : "运行中…请勿拔线、勿手动操作手机。";
    startClock(estimateRunSeconds(state.selected, state.params), run.started_at);
    shotStateRefresh();
    suppressStaleResult = false;
  } else if (run && (run.result || run.error)) {
    /* 复盘：这一台上一轮的结论直接摆出来，别只给个「就绪」 */
    const text = run.error ? "失败：" + run.error : run.result?.summary || "完成。";
    state.progress = 1;
    state.runTone = run.error || run.result?.confirmed_ok === false ? "fail" : "ok";
    state.runStateText = text;
  }
  if (!serial) return;
  replaying = true;
  try {
    const d = await api.events(0, serial);
    if (tok !== switchTok || serial !== primarySerial()) return; /* 中途又切走了，这批重放作废 */
    const evs = Array.isArray(d?.events) ? d.events : [];
    /* 只重放这一轮：started_at 前 5 秒起（开跑时的准备日志也算上）。
       没有运行记录的设备回放最后 60 条就好，别把几千条历史全倒出来。 */
    const from = run?.started_at ? run.started_at - 5 : 0;
    const win = run?.started_at ? evs.filter((e) => (e.ts || 0) >= from) : evs.slice(-60);
    for (const e of win) {
      if (e.serial && e.serial !== serial) continue;
      renderEvent(e, run);
      replayedUpTo = Math.max(replayedUpTo, e.id);
    }
  } catch {
    /* 日志重放失败不影响主流程，轮询照常继续 */
  } finally {
    if (tok === switchTok) replaying = false;
  }
}

/* ── 启动一轮 ─────────────────────────────────────────────────────── */

export async function runScenario(extra: Record<string, string | number> = {}, only?: string[]): Promise<string[] | undefined> {
  if (!state.selected || isBusy()) return;

  const view = primarySerial();
  if (!view || !state.devices.some(d => d.serial === view)) {
    toast("请先选择在线设备", true);
    return;
  }
  const sid = state.selected.id;
  const params = collectParams();
  const checkTrainQuota = usesTrainQuota(sid, extra.mode ?? params.mode);
  state.starting = true;
  resetRunUi();
  /* 这一轮的 result 只属于当前选中的场景，切走后不允许再渲染它 */
  setRunOwner(sid);
  state.runDisabled = true;
  state.runBusy = true;
  state.runLabel = "启动中…";
  state.runTone = "doing";
  state.runStateText = checkTrainQuota ? "正在启动共享额度检测…" : "正在启动场景…";
  /* 选场景 / 新开跑时，先别把上一轮遗留的 result 当成这一轮的结论 */
  suppressStaleResult = true;

  // 只有组合任务可以传入多台设备，普通触发及重试永远只操作当前设备。
  const all = only ?? [view];

  /* 逐台过设备前置条件：节日卡要 OOBE=中国、停电卡要 root、出行卡要 FANS……
     多机时这些条件各台不同，所以按每台自己的能力快照判，不满足的跳过并说明，
     而不是像单机那样「一台不满足就整批不动」。 */
  const targets = all.filter(s => !oobeBlockReason(state.selected, capsOf(s) ?? (s === view ? undefined : {})));
  if (!targets.length) {
    settleStartFail(sid, oobeBlockReason(state.selected, capsOf(view)) || "没有可运行的设备");
    return;
  }
  const skipped = all.filter((s) => !targets.includes(s));
  if (skipped.length) {
    const names = skipped.map((s) => labelOf(s)).join("、");
    appendLine("detail", "· 跳过 " + names + "：设备前置条件不满足");
  }

  try {
    const body = { ...params, ...extra };
    const { started, failed } = await multiRun(sid, body, targets);
    if (view !== primarySerial()) return started;
    if (!started.length) {
      const why = failed[0]?.error ?? "本地服务无响应";
      settleStartFail(sid, why);
      return;
    }
    if (failed.length) {
      /* 部分设备没起来：明确告诉用户是哪几台，别让浮层里凭空少一行 */
      const names = failed.map((f) => labelOf(f.serial)).join("、");
      toast(`${names} 启动失败：${failed[0].error}`, true);
      appendLine("err", `!! ${names} 启动失败：${failed[0].error}`);
    }
    const more = started.length > 1 ? `（${started.length} 台设备）` : "";
    toast(`已开始${more}，全程自动执行`);
    /* 主界面的按钮态/时钟只跟「正在看的这台」走；其它设备由右下角浮层显示。
       正在看的这台没被派活时（用户只勾了别的机器），主界面保持待机。 */
    if (started.includes(view)) {
      state.runTone = "doing";
      state.runStateText = checkTrainQuota ? "已启动，正在核对手机上的共享额度…" : "已启动，正在接管手机…";
      startClock(estimateRunSeconds(state.selected, params as Record<string, string>));
    } else {
      state.starting = false;
      state.runDisabled = false;
      state.runBusy = false;
      state.runLabel = "一键运行";
      state.runTone = "idle";
      state.runStateText = `已派给 ${started.map((s) => labelOf(s)).join("、")}`;
    }
    return started;
  } catch {
    if (view === primarySerial()) settleStartFail(sid, "启动失败：本地服务无响应");
  }
}

/** 启动失败统一复位：按钮回「一键运行」，原因记到这张卡自己名下。 */
function settleStartFail(sid: string, why: string): void {
  state.starting = false;
  state.runDisabled = false;
  state.runBusy = false;
  state.runLabel = "一键运行";
  state.runTone = "fail";
  state.runStateText = why;
  rememberRun(sid, { tone: "fail", text: why, progress: 1 });
  appendLine("err", "!! " + why);
  toast(why, true);
}

/* ── 事件渲染 ─────────────────────────────────────────────────────── */

export function renderEvent(e: RunEvent, run: RunSnapshot | null): void {
  switch (e.t) {
    case "step": {
      if (e.state === "start") {
        pushStep(e.no, e.title ?? "");
        appendLine("evt", `[${pad2(e.no)}] ${e.title ?? ""}`);
        scrollStepIntoView(e.no);
      } else {
        const ok = e.state === "ok";
        finishStep(e.no, ok, e.ms ?? 0, e.detail ?? "");
        appendLine(ok ? "ok" : "err", (e.detail ?? "").trim());
        scrollStepIntoView(e.no);
      }
      break;
    }
    case "log":
      appendLine("detail", "· " + (e.msg ?? ""));
      if (e.train_rollover_date && e.requested_travel_date && run?.scenario === state.selected?.id
          && state.params.travel_date === e.requested_travel_date) {
        setParam("travel_date", e.train_rollover_date);
      }
      break;
    case "flight_search": {
      if (run?.scenario !== "flight_delay" || !e.number) break;
      let row = state.flightSearch.find((item) => item.number === e.number);
      if (!row) {
        row = { number: e.number, route: e.route ?? "", status: "checking", detail: "查询中", index: e.index ?? 0 };
        state.flightSearch.push(row);
      }
      if (e.route) row.route = e.route;
      if (e.index) row.index = e.index;
      row.status = e.status;
      row.detail = e.detail ?? (e.status === "checking" ? "查询中" : "");
      state.flightSearchTotal = Math.max(state.flightSearchTotal, e.index ?? 0, state.flightSearch.length);
      break;
    }
    case "shot":
      setShot("data:image/png;base64," + e.png_b64, `#${pad2(e.no)} ${e.tag ?? ""}`);
      break;
    case "tick":
      state.countdown = `息屏 ${e.remain}s`;
      state.countdownLive = true;
      break;
    case "error":
      appendLine("err", "!! " + (e.msg ?? ""));
      toast("执行失败：" + (e.msg ?? "未知错误"), true);
      break;
    case "card":
      /* 服务端自动识别卡片的结果（不再弹人工确认框）。
         成功时把实拍图挂到对应场景名下，前端卡片缩略图随之更新。 */
      if (e.ok) {
        const where = e.where === "lock" ? "锁屏" : "桌面";
        state.cardProbeOk = true;
        state.cardProbeText = `${where}识别到「${e.text ?? ""}」`;
        appendLine("ok", `自动识别：${state.cardProbeText}`);
        if (e.scenario) {
          void refreshCards();
        }
      } else {
        /* 失败一定要带上原因：用户看到的不能再是「没找到卡片」这种天书。
           服务端已经从 logcat 的 sb= 能力号 / 锁屏文案 / 桌面占位卡反推出
           是人话原因（见 freq_control.classify_failure），这里原样转述；
           没有原因字段时（老后端）退回原来的兜底文案。 */
        const why = (e.reason_text ?? "").trim();
        state.cardProbeOk = false;
        state.cardProbeText = why
          ? `没出卡：${why}`
          : "翻完轮播没找到卡片";
        appendLine("err", `自动识别：${state.cardProbeText}`);
        if (e.reason) state.cardFailReason = e.reason;
        if (why) state.cardFailText = why;
      }
      break;
    case "done":
      state.countdownLive = false;
      break;
    case "confirm":
      /* 页面重载时服务端可能还留着历史事件；只在任务确实仍在等待时弹确认 */
      if (!run || !run.running) break;
      state.pendingConfirm = true;
      appendLine("detail", "等待确认：卡片是否已成功触发？");
      window.setTimeout(() => {
        if (state.pendingConfirm) state.verifyOpen = true;
      }, 280);
      break;
    case "widget_setup_required":
      appendLine("err", e.prompt);
      if (!replaying) {
        state.widgetSetupSerial = state.selectedSerial;
        state.widgetSetupPrompt = e.prompt;
        state.widgetSetupDetail = e.detail ?? "";
        state.widgetSetupOpen = true;
      }
      break;
    case "ask":
      /* OOBE 国家询问已经下线：后端不再发 ask（改成开跑前自动检测 + 置灰）。
         万一收到历史事件，只记一行日志，不再弹窗拦住流程。 */
      appendLine("detail", "（旧版）前置询问：" + (e.prompt ?? ""));
      break;
    case "pause":
      appendLine("detail", "▮▮ 已暂停（可点「继续」恢复）");
      state.paused = true;
      break;
    case "resume":
      appendLine("detail", "▶ 已继续执行");
      state.paused = false;
      break;
    case "stop":
      appendLine("detail", "■ 用户请求结束场景");
      break;
    default:
      break;
  }
}

function scrollStepIntoView(no: number): void {
  const box = refs.stepsEl;
  if (!box) return;
  requestAnimationFrame(() => {
    const li = box.querySelector<HTMLElement>(`#step-${no}`);
    if (!li) return;
    const lr = li.getBoundingClientRect();
    const br = box.getBoundingClientRect();
    if (lr.top < br.top + 6 || lr.bottom > br.bottom - 6) {
      box.scrollTo({ top: box.scrollTop + (lr.top - br.top) - 12, behavior: "smooth" });
    }
  });
}

/* ── 轮询 ─────────────────────────────────────────────────────────── */

/** 连续 poll 失败计数，>2 时前端显示「服务断开」提示 */
let pollFailCount = 0;

export async function poll(): Promise<void> {
  let d;
  try {
    d = await api.events(lastId);
    if (pollFailCount > 0) {
      pollFailCount = 0;
      state.apiError = "";
    }
  } catch {
    pollFailCount++;
    if (pollFailCount >= 2) {
      state.apiError = "本地服务连接失败，自动重试中…";
    }
    return;
  }
  if (!d || !d.run) return;
  // 统计独立于当前设备视图，切台/事件重放时也必须保存完成记录。
  syncRunHistory(d.runs);
  const view = primarySerial();
  syncRuns(d.runs);
  if (view !== lastView) {
    syncView();
    return;
  }
  /* 重放还在进行中：同上丢弃。重放发出请求之后到的事件 id 都比它带回的
     大（事件 id 全局递增），下次轮询会原样补上，一条不丢。 */
  if (replaying) return;
  /* 不带 serial 拉的是「所有设备合并后的事件流」，每条都带自己的 serial。
     主界面只认正在看的那台；别的设备的事件全部静默跳过（但它们已经把
     runs 快照刷新了，右下角浮层照常动）。 */
  // 未指定 serial 的 /events 在主设备空闲时会回退到任意运行中的设备。
  // 只采用串号匹配的记录，保留全局游标用于多机进度和出卡统计。
  const fallback = view && d.run.serial === view ? d.run : null;
  const run = view ? d.runs?.[view] ?? fallback : null;
  const mine = (e: RunEvent) => !!view && (e.serial ? e.serial === view : !!fallback && state.devices.length === 1);
  {
    for (const e of Array.isArray(d.events) ? d.events : []) {
      lastId = Math.max(lastId, e.id);
      /* 出卡状态是跨设备记账：右下角每行都要知道「这台出没出卡」，
         所以在滤掉别的设备之前先记账（只认这一轮的 card 事件） */
      if (e.t === "card" && e.serial) {
        const ra = d.runs?.[e.serial]?.started_at ?? 0;
        if (!ra || (e.ts || 0) >= ra - 2) noteCard(e.serial, Boolean(e.ok), ra);
      }
      /* switchView 的整台重放已经渲染过这批了，防双写 */
      if (e.id <= replayedUpTo) continue;
      if (!mine(e)) continue;
      renderEvent(e, run);
    }
  }
  if (!run) return;

  if (run.running) {
    state.starting = false;
    suppressStaleResult = false;
    if (!wasRunning) {
      wasRunning = true;
      /* 页面刷新时后端正在跑，我们没有归属信息，就把它记到当前选中的场景名下 */
      if (!runOwnerIs(state.selected?.id)) setRunOwner(state.selected?.id);
      startClock(estimateRunSeconds(state.selected, state.params), run.started_at);
      shotStateRefresh();
    }
    state.running = true;
    state.paused = run.paused;
    state.runDisabled = true;
    state.runBusy = true;
    state.runLabel = "运行中";
    state.runTone = "doing";
    state.runStateText = run.paused ? "已暂停…点「继续」恢复" : "运行中…请勿拔线、勿手动操作手机。";
  } else {
    if (state.starting && (run.result || run.error)) {
      state.starting = false;
      /* 我们自己刚发起的这一轮已经结算，结果就是新的 */
      suppressStaleResult = false;
    }
    state.running = false;

    if (wasRunning) {
      wasRunning = false;
      suppressStaleResult = false;
      /* 切走了就别把这一轮的结算动效/进度套到别的卡片上（按钮状态照常复位） */
      if (runOwnerIs(state.selected?.id)) {
        stopClock();
        state.countdown = "";
        state.countdownLive = false;
        finishClock(Boolean(run.result && run.result.confirmed_ok !== false));
        shotStateRefresh();

        const token = runToken();
        const sid = state.selected?.id;
        if (run.result && !run.error && !state.pendingConfirm) {
          if (run.result.confirmed_ok === true) {
            window.setTimeout(() => {
              if (token !== runToken() || wasRunning) return;
              settleOk();
            }, 900);
          } else if (run.result.confirmed_ok === false) {
            /* 后端已经自动换时间+清缓存重试过了（run.result.retry_rounds 记录
               试了几轮）。这时候再弹「要不要下个月再试」就是让用户干一份已经
               干过的活 —— 直接报结果：失败 + 原因 + 下一步建议。
               只有「后端明确没重试过」的旧路径才保留那个弹窗。 */
            const autoTried = typeof run.result.retry_rounds === "number" && run.result.retry_rounds > 0;
            const sel = state.selected;
            const canRetry = Boolean(sel) && (typeof sel?.retryable === "boolean" ? sel.retryable : RETRYABLE.has(sel!.id));
            window.setTimeout(() => {
              if (token !== runToken() || wasRunning) return;
              if (state.selected?.id !== sid) return;
              if (!autoTried && canRetry) showRetry();
              else settleFail();
            }, 900);
          }
        }
      }
    }

    if (!state.starting) {
      state.runDisabled = false;
      state.runBusy = false;
      state.runLabel = "一键运行";
      /* 结果先记到它自己那张卡片名下，再决定要不要渲染到当前界面——
         否则服务端抱着上一轮的 result，每张卡片都会显示上一张的完成结果。 */
      const owned = runOwnerIs(state.selected?.id);
      if (!suppressStaleResult && run.error) {
        const text = "失败：" + run.error;
        rememberRun(currentRunOwner(), { tone: "fail", text, progress: 1 });
        if (owned) {
          state.progress = 1;
          state.runTone = "fail";
          state.runStateText = text;
        }
      } else if (!suppressStaleResult && run.result) {
        /* 失败也是一种「结果」：以前这里一律按 ok 上色，确认没出卡时状态胶囊
           还是绿的，用户以为成功了。按 confirmed_ok 决定色调，文案优先用失败
           原因（后端在 result.reason_text 里给的是人话）。 */
        const failed = run.result.confirmed_ok === false;
        /* ScenarioResult 的索引签名是 unknown（后端会往里塞各种附加字段），
           这里统一 String() 收口，免得 unknown 直接进模板。 */
        const why = String(run.result.reason_text ?? "").trim();
        const summ = String(run.result.summary ?? "").trim();
        /* 后端自动重试时会把设备日期顺延若干次（result.shifted / shift_unit），
           这个事实以前前端完全没显示，用户看到「试了 3 次都没出卡」会以为
           是原地重试 3 次，其实日期已经被推走了。补一句进去。 */
        const isVisha = currentRunOwner() === "visha_music_suggest";
        const shiftedNote = isVisha ? "" : shiftNote(run.result);
        /* 出卡成功后后端故意不恢复系统时间（所有卡都是这个口径），设备时钟就停在
           触发时刻。不说明的话用户会以为时钟坏了、或者下次按真实日期算窗口的卡
           全都落空还不知道原因。 */
        const keptNote = failed ? "" : keepClockNote(run.result);
        const text = failed
          ? ((isVisha ? summ || why : why || summ) || "卡片没出来。") + shiftedNote
          : (summ || "完成。") + keptNote + shiftedNote;
        rememberRun(currentRunOwner(), { tone: failed ? "fail" : "ok", text, progress: 1 });
        if (owned) {
          state.progress = 1;
          state.runTone = failed ? "fail" : "ok";
          state.runStateText = text;
        }
      }
    }
  }
}

/** 把 result.shifted / shift_unit 拼成一句人话（没有就返回空串）。
 *
 *  为什么需要在界面上说这件事：自动重试的每一轮都会把设备日期往后推一个
 *  频控周期，推完不推回来。用户如果不知道日期被推走了，下一张卡的窗口判断
 *  就全是错的，而且完全看不出原因。 */
function shiftNote(result: { shifted?: number; shift_unit?: string }): string {
  const n = Number(result.shifted ?? 0);
  if (!Number.isFinite(n) || n <= 0) return "";
  const unit = result.shift_unit === "month" ? "个月" : result.shift_unit === "hour" ? "小时" : "天";
  return `（自动换时间时把设备日期顺延了 ${n} ${unit}，可用设备面板的「恢复自动校时」校正时钟）`;
}

/** 出卡成功后设备时钟被留在触发时刻时拼一句提示（没保留就返回空串）。
 *
 *  后端 `_keep_time_after_run` 的规则：只要这一轮真出卡了就不恢复自动校时 ——
 *  一旦联网把时钟拉回真实时间，带存活期的卡立刻过期、按日期定的卡跟着错位。
 *  所以这里必须告诉用户「时钟是故意停住的」，以及怎么回到真实时间。 */
function keepClockNote(result: { kept_clock?: string }): string {
  const clock = String(result.kept_clock ?? "").trim();
  if (!clock) return "";
  return `（设备时间故意停在 ${clock}，看完卡点设备面板的「恢复自动校时」回到真实时间）`;
}

/* ── 确认 / 询问 / 暂停 / 结束 ────────────────────────────────────── */

export async function confirmAnswer(ok: boolean): Promise<void> {
  state.verifyOpen = false;
  state.pendingConfirm = false;
  try {
    /* 带上串号：多机同时跑到「卡片是否已触发」时，后端靠它区分答给谁 */
    const r = await api.confirm(ok, state.selectedSerial ?? undefined);
    if (r.error) {
      state.pendingConfirm = true;
      state.verifyOpen = true;
      toast(r.error, true);
      return;
    }
    appendLine(ok ? "ok" : "err", ok ? "已确认：卡片成功触发，继续执行" : "已确认：卡片未触发，继续执行");
  } catch {
    state.pendingConfirm = true;
    state.verifyOpen = true;
    toast("确认失败：本地服务无响应", true);
  }
}

export async function pauseOrResume(): Promise<void> {
  const pausing = !state.paused;
  const serial = state.selectedSerial ?? undefined;
  try {
    const r = pausing ? await api.pause(serial) : await api.resume(serial);
    if (r.error) toast(r.error, true);
  } catch {
    toast("操作失败：本地服务无响应", true);
  }
}

export async function stopRun(): Promise<void> {
  state.stopOpen = false;
  try {
    const r = await api.stop(state.selectedSerial ?? undefined);
    if (r.error) toast(r.error, true);
    else toast("已请求结束当前场景");
  } catch {
    toast("操作失败：本地服务无响应", true);
  }
}

/* ── 结算动效 ─────────────────────────────────────────────────────── */

function clearFxTimers(): void {
  for (const t of fxTimers) clearTimeout(t);
  fxTimers = [];
}

/** 展示一张结算卡：hold 毫秒后淡出，再 650 毫秒摘掉 */
function showFx(kind: "ok" | "fail", hold: number): void {
  clearFxTimers();
  state.fxKind = kind;
  state.fxOut = false;
  state.fxOpen = true;
  fxTimers = [
    window.setTimeout(() => {
      state.fxOut = true;
    }, hold),
    window.setTimeout(() => {
      state.fxOpen = false;
      state.fxOut = false;
    }, hold + 650),
  ];
}

export function settleOk(): void {
  state.verifyOpen = false;
  state.pendingConfirm = false;
  showFx("ok", 3000);
}

export function settleFail(): void {
  state.verifyOpen = false;
  state.retryOpen = false;
  state.pendingConfirm = false;
  showFx("fail", 2600);
}

/* ── 重试 ─────────────────────────────────────────────────────────── */

export function showRetry(): void {
  state.verifyOpen = false;
  state.retryOpen = true;
  appendLine("detail", "卡片没出来，询问是否把目标日期平移一个月重试");
}

export function retryRun(): void {
  state.retryOpen = false;
  appendLine("detail", "用户选择重新触发：目标日期平移 +1 个月");
  void runScenario({ offset_months: 1, retry: 1 });
}

export function declineRetry(): void {
  state.retryOpen = false;
  settleFail();
}

/* ── 换场景时清场 ─────────────────────────────────────────────────── */

/** 只清「事件游标」之外的东西；真正重置界面在 session.resetRunUi。 */
export function resetForScenario(id: string): void {
  bumpRunToken();
  clearFxTimers();
  state.fxOpen = false;
  clearLog();
  selectScenario(id, { force: true });
}
