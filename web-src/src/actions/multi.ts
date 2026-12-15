import { api } from "@/lib/api";
import { deviceDisplayName, estimateRunSeconds, shortSerial } from "@/lib/format";
import { state } from "@/stores/core";
import type { DeviceCaps, DeviceEntry, RunSnapshot, StatusResponse } from "@/types/api";
import { toast } from "@/actions/toast";
import { fetchShot } from "@/actions/shot";

/** 多机并发：一次把同一张卡片派给好几台设备，并各自跟踪进度。
 *
 *  和 run.ts 的分工
 *  ----------------
 *  run.ts 管「我正在看的那一台」（state.selectedSerial）的主界面：步骤条、
 *  日志、截图、确认弹层都只属于它。本文件管「还有哪些机器也在跑」以及
 *  「一键运行时把命令派给谁」。两台以上时才显示右下角的状态浮层。
 *
 *  进度怎么来的
 *  ------------
 *  后端不会为每台设备推送百分比，只有事件流里的步骤。所以这里沿用
 *  session.ts:141 tickElapsed 的同一条曲线 `0.95 * (1 - exp(-1.7 t / T))`，
 *  按各设备的 started_at 各自推算 —— 起点相同、速度相同，观感才一致。
 *  跑完（finished_at 有值）直接满格或清零。
 */

/** 浮层每一行的数据。 */
export interface MultiRow {
  serial: string;
  label: string;
  scenario: string;
  title: string;
  running: boolean;
  paused: boolean;
  progress: number;
  tone: "idle" | "doing" | "ok" | "fail";
  text: string;
  /** 这台设备当前已经不在 adb 的在线列表里（拔线 / 掉授权 / 后端没查到）。
   *  正在跑的行会带着它显示「已断开」，没在跑的行过了宽限期直接消失。 */
  offline: boolean;
  /** 行尾短状态的完整说明（失败原因等），给 title 悬停用。 */
  detail: string;
}

/** 每台设备的估算时长缓存，以及它对应的 started_at（换了一轮就重算）。
 *
 *  pausedAt / pausedTotal 是给「暂停时环形别继续爬」用的：
 *  pausedAt 记这次进入暂停的时刻，pausedTotal 累计这台这轮已经暂停了多少秒。
 *  恢复时把暂停时长从已用时间里扣掉，环形就接着暂停那一刻继续走，不会跳。 */
interface Pace {
  at: number;
  sec: number;
  pausedAt: number;
  pausedTotal: number;
}
const estimates = new Map<string, Pace>();

/** 每台设备「这一轮出没出卡」：串号 → { ok, at=这一轮的 started_at }。
 *  运行中的机器 result 还没写回快照，只能靠事件流里的 card 事件 ——
 *  run.ts 轮询时跨设备扫描喂进来（noteCard）。started_at 对不上就是上一轮的旧记录，不作数。
 *  为什么需要它：出卡的机器往往还要跑收尾步骤，要是行上只写「运行中」，
 *  用户就会以为它没出卡（木桶效应的观感来源之一）。 */
const cardSeen = new Map<string, { ok: boolean; at: number }>();

/** run.ts 轮询到 card 事件时喂进来（所有设备都喂，不只正在看的那台）。 */
export function noteCard(serial: string, ok: boolean, startedAt: number): void {
  if (!serial) return;
  cardSeen.set(serial, { ok, at: startedAt || 0 });
}

/** 这台设备这一轮的出卡状态：true=已出卡 / false=翻完没找到 / undefined=还没出结果。
 *  跑完的直接看快照里的 result（后端 snapshot 带 result）。 */
export function cardStateOf(serial: string): boolean | undefined {
  const run = state.multiRuns[serial];
  const hit = cardSeen.get(serial);
  if (run && hit && hit.at === (run.started_at || 0)) return hit.ok;
  if (run && !run.running && run.result) return run.result.confirmed_ok;
  return undefined;
}
/** 掉线（拔线 / 掉授权 / 后端查不到）的设备在浮层里还能留多久（秒）。
 *
 *  以前这里是「跑完的留 600 秒，且 run.error 为真时永久留着」，结果手机拔了线
 *  浮层里那行还挂着旧串号，看起来像还连着 —— 这正是要修的问题。
 *  现在只要设备不在 adb 在线列表里、且没在跑场景，就只给这么点宽限期：
 *  够覆盖 USB 重新枚举 / adb transport 重注册那种几秒的空窗（否则插第二台
 *  同型号机时行会闪一下），又不至于让拔走的机器一直占位置。 */
const OFFLINE_GRACE_SEC = 12;

/** 每台设备「最近一次被确认在线」的时刻（秒，墙上时间）。
 *
 *  /api/status 是唯一带 adb 在线列表的接口（3~5 秒一次），所以掉线多久只能靠
 *  它记账；事件轮询（每秒）不带设备列表，只更新运行快照。 */
const lastSeenOnline = new Map<string, number>();

/** 记账：这些串号此刻确认在线。顺带清掉已经不认识的串号，免得 Map 无限长。 */
export function markOnline(serials: Iterable<string>): void {
  const now = Date.now() / 1000;
  for (const s of serials) lastSeenOnline.set(s, now);
  const known = new Set<string>([...state.multiSelected, ...Object.keys(state.multiRuns)]);
  for (const key of [...lastSeenOnline.keys()]) {
    if (!known.has(key)) lastSeenOnline.delete(key);
  }
}

/** 这台设备已经掉线多久了（秒）。一直没见过在线 → 视为早就掉线。 */
function offlineFor(serial: string, now: number): number {
  const seen = lastSeenOnline.get(serial);
  return seen === undefined ? Number.POSITIVE_INFINITY : now - seen;
}

/** 在线设备（state.devices 已经过滤掉 offline/unauthorized）。 */
export function onlineDevices(): DeviceEntry[] {
  return state.devices;
}

/** 设备显示名：优先机型，退化到串号尾段。 */
export function labelOf(serial: string): string {
  const d = state.devices.find((x) => x.serial === serial);
  if (!d) return shortSerial(serial);
  /* 与顶栏胶囊同一套算法：label（后端算的唯一名）→ 机型名 → 串号尾段。
     同机型多台时一定带串号尾段，两行浮层/两个胶囊不会长得一模一样。 */
  return deviceDisplayName(d.label, d.model, d.serial, state.devices);
}

/** 是不是「要一起跑」的那批之一。 */
export function isMultiSelected(serial: string): boolean {
  return state.multiSelected.includes(serial);
}

export function toggleMultiSelect(serial: string): void {
  const i = state.multiSelected.indexOf(serial);
  if (i >= 0) state.multiSelected.splice(i, 1);
  else state.multiSelected.push(serial);
}

/** 全选 / 全不选（只作用于当前在线设备）。 */
export function selectAllDevices(): void {
  state.multiSelected = state.devices.map((d) => d.serial);
}

export function clearMultiSelect(): void {
  state.multiSelected = [];
}

/** 真正要派活的设备集合。
 *
 *  一台都没勾时退回「当前正在看的那台」，这样单机用法与以前完全一致；
 *  勾了但设备掉线，就用剩下的那些，一个都不剩也退回当前设备，
 *  免得出按钮点了没反应。 */
export function multiTargets(): string[] {
  const online = new Set(state.devices.map((d) => d.serial));
  const picked = state.multiSelected.filter((s) => online.has(s));
  if (picked.length) return picked;
  const cur = state.selectedSerial;
  /* 单机、还没显式挑过机器时 selectedSerial 是 null —— 但状态栏明明认出了机型。
     以前这里直接回 []，「一键运行」就报「没有在线设备」。后端 /api/status 的
     「正在看的那台」本来就是 good[0]，这里保持一致：退回第一台在线的机器。
     注意：cur 只要设了就照发（哪怕它刚掉线），让后端给出「某台状态异常」这种
     明确报错，而不是偷偷换成别的机器去跑。 */
  if (cur) return [cur];
  const first = state.devices[0]?.serial;
  return first ? [first] : [];
}

/** 后端 /api/status 的 runs / caps / targets 落到 store。 */
export function syncMulti(s: StatusResponse): void {
  if (s.runs) state.multiRuns = s.runs;
  if (s.caps) state.multiCaps = s.caps;
  if (s.targets) state.multiTargets = s.targets;
  // 掉线的设备不该继续占着「一起跑」的名单
  const online = new Set((s.devices || []).filter((d) => d.state === "device").map((d) => d.serial));
  state.multiSelected = state.multiSelected.filter((x) => online.has(x));
  /* 记账：只有 /api/status 带 adb 在线列表，掉线多久只能靠它算。
     注意这里必须在上面过滤之后调，markOnline 内部要读 multiSelected 清垃圾键。 */
  markOnline(online);
}

/** 某台设备的能力快照（国家 / root / FANS / NOTE）。
 *
 *  主界面那几项（state.country 等）只描述「我正在看的那台」，
 *  「这张卡在这台机器上能不能跑」必须按设备分别取，否则多机时会拿 A 的
 *  国家去判 B。传空则退回当前查看这台。
 */
export function capsOf(serial?: string | null): DeviceCaps | undefined {
  const key = serial || state.selectedSerial || "";
  if (!key) return undefined;
  return state.multiCaps[key];
}

/** 事件流里带回来的 runs 快照（轮询比 /api/status 快，用它保鲜）。 */
export function syncRuns(runs: Record<string, RunSnapshot> | undefined): void {
  if (runs) state.multiRuns = runs;
}

/** 这台设备当前有没有在跑。 */
export function serialRunning(serial: string): boolean {
  return Boolean(state.multiRuns[serial]?.running);
}

/** 有没有任何一台在跑（含正在启动）。 */
export function anyRunning(): boolean {
  if (state.starting) return true;
  return Object.values(state.multiRuns).some((r) => r && r.running);
}

/** 某台设备的进度 0~1。 */
export function multiProgressOf(serial: string): number {
  const run = state.multiRuns[serial];
  if (!run) return 0;
  /* 跑完（含失败）一律满格：进度环表示「这一轮跑了多少」，跑完了就是 100%，
     出没出卡、成没成功由颜色和文字说 —— 失败也停在 0% 会像卡死。 */
  if (!run.running) return run.finished_at || run.error ? 1 : 0;
  const started = run.started_at || 0;
  if (!started) return 0.06;
  const now = Date.now() / 1000;
  let hit = estimates.get(serial);
  if (!hit || hit.at !== started) {
    const sc = state.scenarios.find((s) => s.id === run.scenario) ?? state.selected;
    hit = { at: started, sec: estimateRunSeconds(sc, {}), pausedAt: 0, pausedTotal: 0 };
    estimates.set(serial, hit);
  }
  /* 暂停时冻住：环形停在暂停那一刻，而不是继续按墙上时间爬 ——
     否则用户会看到一个「已暂停」却在动的进度条。 */
  if (run.paused) {
    if (!hit.pausedAt) hit.pausedAt = now;
  } else if (hit.pausedAt) {
    hit.pausedTotal += now - hit.pausedAt;
    hit.pausedAt = 0;
  }
  const end = hit.pausedAt || now;
  const sec = Math.max(0, end - started - hit.pausedTotal);
  const p = 0.95 * (1 - Math.exp((-1.7 * sec) / Math.max(15, hit.sec)));
  return Math.min(0.95, p);
}

/** 浮层要显示的每一行。
 *
 *  只显示「值得说一句」的设备：正在跑的、勾了要跑的、刚跑完还留着结果的。
 *  一台都占不到就不显示浮层。 */
export function multiRows(): MultiRow[] {
  const online = new Set(state.devices.map((d) => d.serial));
  const now = Date.now() / 1000;
  const serials = new Set<string>();
  /* 勾了要跑的设备，只有还连着（或刚掉线没过宽限期）才占一行。
     不能像以前那样无条件吃 multiSelected：/api/status 请求失败时
     device.ts 只把 state.devices 清空，multiSelected 没人清，拔了线的机器
     就会一直挂在浮层里 —— 用户看到的就是「手机早拔了，浮层还显示旧串号」。 */
  for (const serial of state.multiSelected) {
    if (online.has(serial) || offlineFor(serial, now) < OFFLINE_GRACE_SEC) serials.add(serial);
  }
  for (const [serial, run] of Object.entries(state.multiRuns)) {
    if (!run) continue;
    /* 正在跑的一律留着 —— 哪怕它已经掉线：后端那一轮可能还在跑（或正等着报错），
       行必须还在，只是状态要写「已断开」，用户才知道该去看那台机器。 */
    if (run.running) {
      serials.add(serial);
      continue;
    }
    /* 跑完的设备留在浮层里好复盘，但「留多久」只看它还连不连着：
       在线就常驻，掉线只给 OFFLINE_GRACE_SEC 那点宽限（覆盖 USB 重新枚举的
       秒级空窗）。旧写法是「跑完留 600 秒、run.error 为真时永久留着」，
       断联的机器因此永远占一行。 */
    if (online.has(serial) || offlineFor(serial, now) < OFFLINE_GRACE_SEC) serials.add(serial);
  }
  const rows: MultiRow[] = [];
  for (const serial of serials) {
    const run = state.multiRuns[serial] ?? null;
    const running = Boolean(run?.running);
    const sid = run?.scenario || "";
    const sc = sid ? state.scenarios.find((s) => s.id === sid) : undefined;
    const card = cardStateOf(serial);
    const offline = !online.has(serial);
    const tone: MultiRow["tone"] = running
      ? "doing"
      : run?.error || run?.result?.confirmed_ok === false
        ? "fail"
        : run?.finished_at
          ? "ok"
          : "idle";
    rows.push({
      serial,
      label: labelOf(serial),
      scenario: sid,
      title: sc?.title || sid || "未选择卡片",
      running,
      paused: Boolean(run?.paused),
      progress: multiProgressOf(serial),
      tone,
      offline,
      /* 行尾只放短状态：完整失败原因太长，塞进这一列会被截成
         「设备 FAKE01 …」这种看不懂的碎片，改成悬停看全文。 */
      detail: offline
        ? "这台设备已经不在 adb 在线列表里（拔线 / 掉授权 / 后端查不到）" +
          (running ? "，这一轮多半跑不完" : "")
        : run?.error ||
          (running
            ? run?.paused
              ? "已暂停"
              : card === true
                ? "已出卡，正在收尾"
                : card === false
                  ? "翻完轮播没找到卡片，继续重试中"
                  : "运行中"
            : run?.finished_at
              ? card === true
                ? "已出卡，这一轮完成"
                : card === false
                  ? "这一轮翻完轮播没找到卡片"
                  : "这一轮已完成"
              : "待机"),
      text: offline
        ? "已断开"
        : running
          ? run?.paused
            ? "已暂停"
            : card === true
              ? "已出卡"
              : card === false
                ? "未出卡"
                : "运行中"
          : run?.error
            ? "失败"
            : run?.finished_at
              ? card === true
                ? "已出卡"
                : card === false
                  ? "未出卡"
                  : "已结束"
              : "待机",
    });
  }
  // 正在跑的排前面，其余按机型名排，避免每次轮询顺序跳来跳去。
  // 同机型两台时 label 可能相同（老后端）或前缀相同，用 serial 兜底定序，
  // 否则两次轮询之间两行会互换位置，看着像在跳。
  rows.sort((a, b) => {
    if (a.running !== b.running) return a.running ? -1 : 1;
    const byLabel = a.label.localeCompare(b.label, "zh");
    return byLabel !== 0 ? byLabel : a.serial.localeCompare(b.serial);
  });
  return rows;
}

/** 同一张卡派给多台设备。
 *
 *  返回真正启动成功的设备数 —— run.ts 用它决定是否起时钟、弹什么 toast。 */
export async function multiRun(
  scenarioId: string,
  body: Record<string, string | number>,
  only?: string[],
): Promise<{ started: string[]; failed: { serial: string; error: string }[] }> {
  const targets = only && only.length ? only : multiTargets();
  const started: string[] = [];
  const failed: { serial: string; error: string }[] = [];
  await Promise.all(
    targets.map(async (serial) => {
      try {
        const r = await api.run(scenarioId, { ...body, serial });
        if (r.error) failed.push({ serial, error: r.error });
        else started.push(serial);
      } catch (e) {
        failed.push({ serial, error: e instanceof Error ? e.message : String(e) });
      }
    }),
  );
  return { started, failed };
}

/** 单台暂停 / 继续。 */
export async function multiPause(serial: string): Promise<void> {
  const run = state.multiRuns[serial];
  try {
    if (run?.paused) await api.resume(serial);
    else await api.pause(serial);
  } catch (err) {
    toast(`${labelOf(serial)}：${err instanceof Error ? err.message : String(err)}`, true);
  }
}

/** 单台结束。 */
export async function multiStop(serial: string): Promise<void> {
  try {
    await api.stop(serial);
  } catch (err) {
    toast(`${labelOf(serial)}：${err instanceof Error ? err.message : String(err)}`, true);
  }
}

/** 把某台设备切到主视图（看它的步骤条 / 日志 / 截图）。
 *
 *  **必须告诉后端**：主界面「正在看的那台」在后端是 `_selected`，
 *  /api/screenshot 的默认设备、/api/events 不带 serial 时的落点、运行卡片
 *  不带 serial 时的落点，全都跟着它走。只改前端 store 的话，下一次
 *  /api/status 轮询（3~5 秒）会把视图弹回后端记着的那台 —— 点了浮层里的 B，
 *  眼睛还没扫到日志就跳回 A。所以这里发 POST /api/device；失败回滚并说清楚。 */
let wantedAt = 0;

export async function viewDevice(serial: string): Promise<void> {
  const prev = state.selectedSerial;
  if (serial === prev && !state.viewWanted) return;
  state.viewWanted = serial;
  wantedAt = Date.now();
  state.selectedSerial = serial;
  /* 立刻刷一张这台的画面，别干等下一次自动刷新 ——
     切过去先看到上一台的旧图会以为画面卡住了。 */
  void fetchShot("切换到 " + labelOf(serial));
  try {
    const r = await api.pickDevice(serial);
    if (r.error) {
      state.viewWanted = null;
      state.selectedSerial = prev;
      toast(`切换主视图失败：${r.error}`, true);
      return;
    }
    /* 这里【不能】清 viewWanted：请求返回那一刻，点选前就发出去的 /api/status
       可能还在飞，它带的 selected 还是旧机器。等 refreshStatus 看到
       后端 selected === 想看的那台，才确认落地并清掉（见 device.ts）。
       这里一清，高光就会被那次旧轮询弹回去，左上角和右下角看着就"对不上"。 */
  } catch (err) {
    state.viewWanted = null;
    state.selectedSerial = prev;
    toast(`切换主视图失败：${err instanceof Error ? err.message : String(err)}`, true);
  }
}

/** 让「本地想看的设备」和在线列表对齐：想看的掉线了就放过它，别死守。
 *  轮询里调用；不做任何请求。 */
export function reconcileView(): void {
  const want = state.viewWanted;
  if (!want) return;
  if (!state.devices.some((d) => d.serial === want)) {
    state.viewWanted = null;
    return;
  }
  /* 后端一直不确认（比如它的 selected 被别的东西改了）就别死守：
     30 秒后放行，让 /api/status 的 selected 说了算。 */
  if (Date.now() - wantedAt > 30000) state.viewWanted = null;
}
