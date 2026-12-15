<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api } from "@/lib/api";
import { STORAGE_KEYS, readJSON, readText, writeJSON } from "@/lib/storage";
import { recallScenario, rememberScenario } from "@/lib/viewMemory";
import { deviceDisplayName, estimateRunSeconds, pad2 } from "@/lib/format";
import { oobeBlockLabel, oobeBlockReason } from "@/actions/oobe";
import { cardArt } from "@/lib/cardArt";
import { iconBody } from "@/lib/icons";
import type { DeviceCaps, DeviceEntry, RunEvent, RunSnapshot, Scenario } from "@/types/api";

/* 小窗自己持有全部状态：不 import 主窗口的 state 单例，
   也不调 selectScenario / collectParams（那两个会改主窗口状态和 document.title）。
   选卡只改自己的 selectedId，运行只发 { serial }，其余参数走后端默认值。 */

interface MiniLog {
  id: number;
  ts: string;
  kind: "evt" | "ok" | "err" | "detail";
  text: string;
}
type Tone = "idle" | "doing" | "paused" | "ok" | "fail";
interface HostWindow {
  chrome?: { webview?: EventTarget & { postMessage: (msg: string) => void } };
}

const scenarios = ref<Scenario[]>([]);
const devices = ref<DeviceEntry[]>([]);
const caps = ref<Record<string, DeviceCaps>>({});
const runs = ref<Record<string, RunSnapshot>>({});
const serial = ref<string | null>(null);
const selectedId = ref<string | null>(null);
const query = ref("");
const logs = ref<MiniLog[]>([]);
const recentIds = ref<string[]>([]);
const favIds = ref<string[]>([]);
const starting = ref(false);
const stopArmed = ref(false);
const folded = ref(false);
const tip = ref<{ text: string; bad: boolean } | null>(null);
const stepTitle = ref("");
const countdown = ref("");
const apiError = ref("");
const loadError = ref("");
const nowTick = ref(Date.now());
const host = (window as unknown as HostWindow).chrome?.webview;
const ready = ref(!host);
async function onHostState(event: Event): Promise<void> {
  const state = (event as MessageEvent).data;
  if (state !== "ball" && state !== "panel") return;
  folded.value = state === "ball";
  ready.value = true;
  if (!folded.value) return;
  await nextTick();
  const shell = document.querySelector(".mini-root");
  await Promise.allSettled(shell?.getAnimations().map(a => a.finished) ?? []);
  if (folded.value && !shell?.getAnimations().length) send("phone-remote:mini-settled");
}
let ballDownX = 0;
let ballDownY = 0;
let ballMoved = false;

/* 每台一份事件游标；换台或后端重启（started_at 变了）就整台重放一次尾部。 */
const cursors = new Map<string, number>();
const lastStarted = new Map<string, number | null>();
const pollCount = new Map<string, number>();
let logSeq = 0;
let loopTimer = 0;
let tipTimer = 0;
let armTimer = 0;
let tickTimer = 0;
let pausedSince: number | null = null;
let pausedTotal = 0;
let alive = true;

/* ── 宿主通信 ─────────────────────────────────────────────────── */
function send(msg: string): void {
  try {
    if (!host && msg === "phone-remote:mini-fold") folded.value = !folded.value;
    host?.postMessage(msg);
  } catch {
    /* 浏览器里直接开 mini.html 调试时没有宿主，忽略即可 */
  }
}
function onHeadDown(e: PointerEvent): void {
  if (e.button !== 0) return;
  const t = e.target as HTMLElement | null;
  if (t && t.closest("button, select, input, option")) return;
  send("phone-remote:mini-drag");
}
/* 折叠球：本身既可拖动也可点击展开。宿主跟随光标移动窗口时，clientX/Y 不变、screenX/Y 在变，
   所以用按下前后的屏幕坐标位移判断「这是拖拽不是点击」。 */
function onBallDown(e: PointerEvent): void {
  if (e.button !== 0) return;
  ballDownX = e.screenX;
  ballDownY = e.screenY;
  ballMoved = false;
  send("phone-remote:mini-drag");
}
function onBallMove(e: PointerEvent): void {
  if ((e.buttons & 1) === 0) return;
  if (Math.abs(e.screenX - ballDownX) + Math.abs(e.screenY - ballDownY) > 3) ballMoved = true;
}
function onBallClick(e: Event): void {
  if (ballMoved) {
    e.preventDefault();
    ballMoved = false;
    return;
  }
  send("phone-remote:mini-fold");
}
/* ── 小工具 ───────────────────────────────────────────────────── */
function showTip(text: string, bad = false): void {
  tip.value = { text, bad };
  window.clearTimeout(tipTimer);
  tipTimer = window.setTimeout(() => {
    tip.value = null;
  }, 3200);
}
/** 卡面素材图（没有素材就返回空串，模板里退回 SVG 图标）。 */
function artSrc(id: string | undefined): string {
  return cardArt(id)?.src ?? "";
}
function tsText(e: RunEvent): string {
  if (!e.ts) return "--:--:--";
  const d = new Date(e.ts * 1000);
  return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
}
function push(e: RunEvent, kind: MiniLog["kind"], text: string): void {
  logs.value.push({ id: ++logSeq, ts: tsText(e), kind, text });
  if (logs.value.length > 60) logs.value.splice(0, logs.value.length - 60);
}
function devName(d: DeviceEntry): string {
  return deviceDisplayName(d.label, d.model, d.serial, devices.value);
}
function capsOf(sn: string | null): DeviceCaps | null {
  return sn ? caps.value[sn] ?? null : null;
}

/* ── 事件 → 日志 / 状态 ───────────────────────────────────────── */
function applyEvent(e: RunEvent, sn: string): void {
  switch (e.t) {
    case "step":
      if (e.state === "start") {
        stepTitle.value = e.title ?? "";
        push(e, "evt", "步骤 " + e.no + "：" + (e.title ?? ""));
      } else if (e.state === "ok") {
        push(e, "ok", "步骤 " + e.no + " 完成" + (e.ms ? "（" + (e.ms / 1000).toFixed(1) + "s）" : ""));
      } else {
        push(e, "err", "步骤 " + e.no + " 失败" + (e.detail ? "：" + e.detail : ""));
      }
      break;
    case "log":
      if (e.msg) push(e, "detail", e.msg);
      break;
    case "tick":
      countdown.value = "息屏 " + e.remain + "s";
      break;
    case "error":
      push(e, "err", e.msg ?? "运行出错");
      break;
    case "card":
      if (e.ok) push(e, "ok", (e.where === "lock" ? "锁屏" : "桌面") + "识别到「" + (e.text ?? e.keyword ?? "") + "」");
      else push(e, "err", e.reason_text ?? "翻完轮播没找到卡片");
      break;
    case "pause":
      push(e, "detail", "已暂停");
      break;
    case "resume":
      push(e, "detail", "已继续");
      break;
    case "stop":
      push(e, "detail", "已请求结束");
      break;
    case "done":
      push(e, "detail", "场景结束");
      break;
    case "ask":
      /* 主窗口对 ask 只是记一行（旧版遗留），后端 120 秒无回应按「是」继续；
         小窗直接替它答「是」，免得每台白等两分钟。 */
      push(e, "detail", "前置询问：" + (e.prompt ?? "") + "（小窗自动确认）");
      void api.ask(true, sn).catch(() => undefined);
      break;
    default:
      break;
  }
}

/* ── 切台：跟主窗口 switchView 一个口径 ───────────────────────── */
function setSerial(next: string | null): void {
  if (next === serial.value) return;
  serial.value = next;
  starting.value = false;
  stopArmed.value = false;
  logs.value = [];
  stepTitle.value = "";
  countdown.value = "";
  pausedSince = null;
  pausedTotal = 0;
  if (!next) return;
  cursors.delete(next);
  lastStarted.delete(next);
  pollCount.delete(next);
  const run = runs.value[next];
  const want = (run?.running && run.scenario) || recallScenario(next) || readText(STORAGE_KEYS.last);
  if (want && scenarios.value.some((s) => s.id === want)) selectedId.value = want;
  else if (!selectedId.value) selectedId.value = scenarios.value[0]?.id ?? null;
}

async function pullEvents(sn: string): Promise<void> {
  const started = runs.value[sn]?.started_at ?? null;
  const prev = cursors.get(sn);
  const n = (pollCount.get(sn) ?? 0) + 1;
  pollCount.set(sn, n);
  const resync = prev === undefined || n % 25 === 0 || (started !== null && lastStarted.get(sn) !== started);
  const from = resync ? 0 : prev ?? 0;
  const resp = await api.events(from, sn);
  let maxId = from;
  for (const e of resp.events) if (e.id > maxId) maxId = e.id;
  cursors.set(sn, maxId);
  lastStarted.set(sn, started);
  if (resync) {
    logs.value = [];
    stepTitle.value = "";
    countdown.value = "";
  }
  const list = resync ? resp.events.slice(-60) : resp.events;
  for (const e of list) applyEvent(e, sn);
}

async function refresh(): Promise<void> {
  const s = await api.status();
  const online = (s.devices ?? []).filter((d) => d.state === "device");
  devices.value = online;
  caps.value = s.caps ?? {};
  runs.value = s.runs ?? {};
  const cur = serial.value;
  if (!cur || !online.some((d) => d.serial === cur)) {
    const pref = s.selected && online.some((d) => d.serial === s.selected) ? s.selected : online[0]?.serial ?? null;
    if (pref !== cur) setSerial(pref);
  }
  const sn = serial.value;
  if (!sn) return;
  const r = runs.value[sn];
  /* 这台正在跑别的卡：直接跟过去，和主窗口「切到正在触发的卡片」一致。 */
  if (r?.running && r.scenario && r.scenario !== selectedId.value) selectedId.value = r.scenario;
  await pullEvents(sn);
}

async function loop(): Promise<void> {
  try {
    await refresh();
    apiError.value = "";
  } catch {
    apiError.value = "本地服务连接失败，自动重试中…";
  }
  if (!alive) return;
  const slow = folded.value || document.visibilityState === "hidden";
  loopTimer = window.setTimeout(() => {
    void loop();
  }, slow ? 5000 : 1200);
}

async function loadScenarios(): Promise<void> {
  try {
    const d = await api.scenarios();
    scenarios.value = d.scenarios ?? [];
    loadError.value = "";
  } catch {
    loadError.value = "读不到场景清单，请确认本地服务在运行。";
  }
}

/* ── 派生状态 ─────────────────────────────────────────────────── */
const run = computed<RunSnapshot | null>(() => (serial.value ? runs.value[serial.value] ?? null : null));
const sel = computed<Scenario | null>(() => scenarios.value.find((s) => s.id === selectedId.value) ?? null);
const runningSc = computed<Scenario | null>(
  () => scenarios.value.find((s) => s.id === run.value?.scenario) ?? sel.value,
);
const busy = computed(() => starting.value || Boolean(run.value?.running));

const tone = computed<Tone>(() => {
  if (starting.value) return "doing";
  const r = run.value;
  if (!r) return "idle";
  if (r.running) return r.paused ? "paused" : "doing";
  if (r.error) return "fail";
  if (r.result) return r.result.confirmed_ok === false ? "fail" : "ok";
  return "idle";
});
const stateText = computed(() => {
  if (starting.value) return "启动中";
  const r = run.value;
  if (!r) return "空闲";
  if (r.running) return r.paused ? "已暂停" : "运行中";
  if (r.error) return "失败";
  if (r.result) return r.result.confirmed_ok === false ? "未出卡" : "已完成";
  return "空闲";
});

const elapsed = computed(() => {
  const r = run.value;
  if (!r || !r.started_at) return 0;
  const now = nowTick.value / 1000;
  const end = r.running ? (r.paused && pausedSince !== null ? pausedSince : now) : r.finished_at ?? now;
  return Math.max(0, end - r.started_at - pausedTotal);
});
const elapsedText = computed(() => {
  const r = run.value;
  if (!r || !r.started_at) return "";
  const sec = Math.floor(elapsed.value);
  return pad2(Math.floor(sec / 60)) + ":" + pad2(sec % 60);
});
const progress = computed(() => {
  const r = run.value;
  if (!r) return 0;
  if (!r.running) return r.result || r.error ? 1 : 0;
  if (!r.started_at) return 0.06;
  const est = Math.max(15, estimateRunSeconds(runningSc.value, {}));
  return Math.min(0.95, 0.95 * (1 - Math.exp((-1.7 * elapsed.value) / est)));
});

const words = computed(() => query.value.trim().toLowerCase().split(/\s+/).filter(Boolean));
function matches(s: Scenario): boolean {
  if (!words.value.length) return true;
  const hay = (s.title + " " + (s.tag ?? "") + " " + (s.desc ?? "") + " " + (s.group ?? "") + " " + s.id).toLowerCase();
  return words.value.every((w) => hay.includes(w));
}
const grouped = computed(() => {
  const map = new Map<string, Scenario[]>();
  for (const s of scenarios.value) {
    if (!matches(s)) continue;
    const g = s.group || "其他场景";
    const list = map.get(g);
    if (list) list.push(s);
    else map.set(g, [s]);
  }
  return [...map.entries()].map(([name, list]) => ({ name, list }));
});
function byIds(ids: string[]): Scenario[] {
  return ids
    .map((id) => scenarios.value.find((s) => s.id === id))
    .filter((s): s is Scenario => Boolean(s));
}
const recentList = computed(() => byIds(recentIds.value));
const favList = computed(() => byIds(favIds.value));

function blockOf(id: string): string {
  const s = scenarios.value.find((x) => x.id === id);
  if (!s) return "";
  if (s.wip_note) return s.wip_note;
  if (s.unsupported_note) return s.unsupported_note;
  return oobeBlockReason(s, capsOf(serial.value)) ?? "";
}
function blockShort(id: string): string {
  const s = scenarios.value.find((x) => x.id === id);
  if (!s) return "";
  if (s.wip_note) return "暂未开放";
  if (s.unsupported_note) return "不支持";
  const why = oobeBlockReason(s, capsOf(serial.value));
  return why ? oobeBlockLabel(s, capsOf(serial.value)) : "";
}
const blocked = computed(() => {
  if (!serial.value) return "没有在线设备";
  if (!sel.value) return "请先选一张卡片";
  return blockOf(sel.value.id);
});
const statusHint = computed(() => {
  if (!busy.value && blocked.value) return blocked.value;
  return stepTitle.value || (busy.value ? "等待步骤…" : "点「运行」开始");
});
const tailLogs = computed(() => logs.value.slice(-3));
const runningRows = computed(() =>
  devices.value
    .filter((d) => runs.value[d.serial]?.running)
    .map((d) => ({ serial: d.serial, name: devName(d), paused: Boolean(runs.value[d.serial]?.paused) })),
);

/* ── 动作 ─────────────────────────────────────────────────────── */
function itemClass(s: Scenario): Record<string, boolean> {
  return { on: s.id === selectedId.value, off: Boolean(blockOf(s.id)) };
}
function pick(id: string): void {
  selectedId.value = id;
  stopArmed.value = false;
  if (serial.value) rememberScenario(serial.value, id);
  const rec = readJSON<string[]>(STORAGE_KEYS.recent, []);
  recentIds.value = [id, ...rec.filter((x) => x !== id)].slice(0, 4);
  writeJSON(STORAGE_KEYS.recent, recentIds.value);
}
function onDevChange(e: Event): void {
  const v = (e.target as HTMLSelectElement).value;
  setSerial(v || null);
}

async function runNow(): Promise<void> {
  const s = sel.value;
  const sn = serial.value;
  if (!s || !sn || busy.value) return;
  const why = blocked.value;
  if (why) {
    showTip(why, true);
    return;
  }
  starting.value = true;
  stopArmed.value = false;
  try {
    await api.run(s.id, { serial: sn });
    showTip("已开始：" + s.title);
  } catch (e) {
    showTip(e instanceof Error ? e.message : "启动失败", true);
  } finally {
    starting.value = false;
  }
}
async function pauseOrResume(): Promise<void> {
  const sn = serial.value;
  if (!sn || !run.value?.running) return;
  try {
    if (run.value.paused) await api.resume(sn);
    else await api.pause(sn);
  } catch (e) {
    showTip(e instanceof Error ? e.message : "操作失败", true);
  }
}
function onStop(): void {
  const sn = serial.value;
  if (!sn || !run.value?.running) return;
  if (!stopArmed.value) {
    stopArmed.value = true;
    window.clearTimeout(armTimer);
    armTimer = window.setTimeout(() => {
      stopArmed.value = false;
    }, 3500);
    return;
  }
  stopArmed.value = false;
  void api
    .stop(sn)
    .then(() => showTip("已请求结束当前场景"))
    .catch((e: unknown) => showTip(e instanceof Error ? e.message : "结束失败", true));
}

/* 暂停时把进度冻住，别让进度条在暂停期间继续涨。 */
const pausedNow = computed(() => Boolean(run.value?.paused));
watch(pausedNow, (p) => {
  const now = Date.now() / 1000;
  if (p && pausedSince === null) pausedSince = now;
  else if (!p && pausedSince !== null) {
    pausedTotal += now - pausedSince;
    pausedSince = null;
  }
});
const paceKey = computed(() => (serial.value ?? "") + "|" + (run.value?.started_at ?? 0));
watch(paceKey, () => {
  pausedSince = null;
  pausedTotal = 0;
});

/* 秒级时钟：只在运行且未暂停时走，驱动进度环和用时读数。 */
watch(
  [() => Boolean(run.value?.running), () => Boolean(run.value?.paused)],
  ([running, paused]) => {
    window.clearInterval(tickTimer);
    tickTimer = 0;
    nowTick.value = Date.now();
    if (running && !paused) {
      tickTimer = window.setInterval(() => {
        nowTick.value = Date.now();
      }, 1000);
    }
  },
  { immediate: true },
);

onMounted(() => {
  document.title = "手机遥控台 · 小窗";
  const t = readText(STORAGE_KEYS.theme);
  if (t && /^(dark|light|rose|mint|violet|midnight)$/.test(t)) document.documentElement.dataset.theme = t;
  recentIds.value = readJSON<string[]>(STORAGE_KEYS.recent, []);
  favIds.value = readJSON<string[]>(STORAGE_KEYS.favorites, []);
  host?.addEventListener("message", onHostState);
  send("phone-remote:mini-ready");
  void (async () => {
    await loadScenarios();
    await loop();
  })();
});
onBeforeUnmount(() => {
  alive = false;
  window.clearTimeout(loopTimer);
  window.clearTimeout(tipTimer);
  window.clearTimeout(armTimer);
  window.clearInterval(tickTimer);
  host?.removeEventListener("message", onHostState);
});
</script>

<template>
  <div v-show="ready" class="mini-root" :class="{ 'is-folded': folded }">
    <div class="mini-ball-layer" :inert="!folded">
    <button
      class="mini-ball"
      :class="tone"
      type="button"
      :title="stateText + ' · ' + (sel?.title ?? '未选卡片') + '（点一下展开，按住可拖动）'"
      @pointerdown="onBallDown"
      @pointermove="onBallMove"
      @click="onBallClick"
    >
      <svg viewBox="0 0 76 76" aria-hidden="true">
        <circle class="mini-ball-track" cx="38" cy="38" r="33" />
        <circle
          class="mini-ball-bar"
          cx="38"
          cy="38"
          r="33"
          :style="{ strokeDasharray: '207.3', strokeDashoffset: String(207.3 * (1 - progress)) }"
        />
      </svg>
      <span class="mini-ball-core" aria-hidden="true">
        <svg v-if="tone === 'doing'" class="solid" viewBox="0 0 24 24"><path d="M8 5.4v13.2L19 12z" /></svg>
        <svg v-else-if="tone === 'paused'" viewBox="0 0 24 24"><path d="M9 6v12M15 6v12" /></svg>
        <svg v-else-if="tone === 'ok'" viewBox="0 0 24 24"><path d="m5.6 12.6 4.2 4.2 8.6-9.4" /></svg>
        <svg v-else-if="tone === 'fail'" viewBox="0 0 24 24"><path d="M12 6.2v8" /><path d="M12 18.2h.01" /></svg>
        <svg v-else viewBox="0 0 24 24" aria-hidden="true">
          <rect x="6" y="2" width="12" height="20" rx="3" />
          <path d="M11 18h2" />
        </svg>
      </span>
    </button>
    </div>

    <div class="mini-expanded" :inert="folded">
    <header class="mini-head" @pointerdown="onHeadDown">
      <span class="mini-drag" aria-hidden="true"><i /><i /><i /><i /></span>
      <span class="mini-title">遥控小窗</span>
      <select class="mini-dev" :value="serial ?? ''" aria-label="目标设备" @change="onDevChange">
        <option v-if="!devices.length" value="">无在线设备</option>
        <option v-for="d in devices" :key="d.serial" :value="d.serial">{{ devName(d) }}</option>
      </select>
      <button class="mini-ibtn" type="button" title="折叠成球" aria-label="折叠成球" @click="send('phone-remote:mini-fold')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12" /></svg>
      </button>
      <button class="mini-ibtn" type="button" title="隐藏小窗" aria-label="隐藏小窗" @click="send('phone-remote:mini-close')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17" /></svg>
      </button>
    </header>

    <p v-if="apiError || loadError" class="mini-err">{{ apiError || loadError }}</p>

    <section class="mini-status" :class="tone">
      <div class="mini-status-main">
        <span class="mini-thumb big" :class="{ art: !!artSrc(sel?.id) }" aria-hidden="true">
          <img v-if="artSrc(sel?.id)" :src="artSrc(sel?.id)" alt="" draggable="false" />
          <svg v-else viewBox="0 0 24 24" v-html="iconBody(sel || {})" />
        </span>
        <div class="mini-summary">
          <div class="mini-status-top">
            <b class="mini-card" :title="sel?.title">{{ sel?.title ?? "未选卡片" }}</b>
            <span :key="tone" class="mini-state" :class="tone">{{ stateText }}</span>
          </div>
          <div class="mini-status-sub">
            <span class="mini-step" :title="statusHint">{{ statusHint }}</span>
            <span class="mini-time">{{ countdown || elapsedText }}</span>
          </div>
        </div>
      </div>
      <div v-if="busy || progress > 0" class="mini-bar" :class="tone"><i :style="{ width: Math.round(progress * 100) + '%' }" /></div>
      <div class="mini-actions">
        <button
          class="mini-btn primary"
          type="button"
          :disabled="!serial || busy || Boolean(blocked)"
          @click="runNow"
        >
          <svg class="solid" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.6v12.8L19 12z" /></svg>
          <span>{{ starting ? "启动中…" : busy ? "运行中" : "运行" }}</span>
        </button>
        <button class="mini-btn" type="button" :disabled="!run?.running" @click="pauseOrResume">
          <svg v-if="run?.paused" class="solid" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.6v12.8L19 12z" /></svg>
          <svg v-else viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6v12M15 6v12" /></svg>
          <span>{{ run?.paused ? "继续" : "暂停" }}</span>
        </button>
        <button
          class="mini-btn"
          :class="{ danger: stopArmed }"
          type="button"
          :disabled="!run?.running"
          @click="onStop"
        >
          <svg class="solid" viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="6.5" width="11" height="11" rx="2.5" /></svg>
          <span>{{ stopArmed ? "确认取消" : "取消" }}</span>
        </button>
      </div>
    </section>
    <p v-if="tip" class="mini-tip" :class="{ bad: tip.bad }">{{ tip.text }}</p>

    <section v-if="runningRows.length > 1" class="mini-devs">
      <button
        v-for="r in runningRows"
        :key="r.serial"
        class="mini-devchip"
        :class="{ on: r.serial === serial }"
        type="button"
        @click="setSerial(r.serial)"
      >
        {{ r.name }}<i>{{ r.paused ? "已暂停" : "运行中" }}</i>
      </button>
    </section>

    <section class="mini-pick">
      <input v-model="query" class="mini-search" type="search" placeholder="搜索卡片…" aria-label="搜索卡片" />
      <div class="mini-list">
        <template v-if="!words.length">
          <div v-if="recentList.length" class="mini-group">
            <h4>最近使用</h4>
            <button
              v-for="s in recentList"
              :key="'r-' + s.id"
              class="mini-item"
              :class="itemClass(s)"
              type="button"
              :title="blockOf(s.id) || s.desc || s.title"
              @click="pick(s.id)"
            >
              <span class="mini-thumb" :class="{ art: !!artSrc(s.id) }" aria-hidden="true">
                <img v-if="artSrc(s.id)" :src="artSrc(s.id)" alt="" loading="lazy" draggable="false" />
                <svg v-else viewBox="0 0 24 24" v-html="iconBody(s)" />
              </span>
              <span class="mini-item-t">{{ s.title }}</span>
              <span v-if="s.id === run?.scenario && run?.running" class="mini-item-x run">运行中</span>
              <span v-else-if="blockShort(s.id)" class="mini-item-x">{{ blockShort(s.id) }}</span>
            </button>
          </div>
          <div v-if="favList.length" class="mini-group">
            <h4>收藏</h4>
            <button
              v-for="s in favList"
              :key="'f-' + s.id"
              class="mini-item"
              :class="itemClass(s)"
              type="button"
              :title="blockOf(s.id) || s.desc || s.title"
              @click="pick(s.id)"
            >
              <span class="mini-thumb" :class="{ art: !!artSrc(s.id) }" aria-hidden="true">
                <img v-if="artSrc(s.id)" :src="artSrc(s.id)" alt="" loading="lazy" draggable="false" />
                <svg v-else viewBox="0 0 24 24" v-html="iconBody(s)" />
              </span>
              <span class="mini-item-t">{{ s.title }}</span>
              <span v-if="s.id === run?.scenario && run?.running" class="mini-item-x run">运行中</span>
              <span v-else-if="blockShort(s.id)" class="mini-item-x">{{ blockShort(s.id) }}</span>
            </button>
          </div>
        </template>

        <div v-for="g in grouped" :key="g.name" class="mini-group">
          <h4>{{ g.name }}<span>{{ g.list.length }}</span></h4>
          <button
            v-for="s in g.list"
            :key="s.id"
            class="mini-item"
            :class="itemClass(s)"
            :style="{ '--i': Math.min(g.list.indexOf(s), 12) }"
            type="button"
            :title="blockOf(s.id) || s.desc || s.title"
            @click="pick(s.id)"
          >
            <span class="mini-thumb" :class="{ art: !!artSrc(s.id) }" aria-hidden="true">
              <img v-if="artSrc(s.id)" :src="artSrc(s.id)" alt="" loading="lazy" draggable="false" />
              <svg v-else viewBox="0 0 24 24" v-html="iconBody(s)" />
            </span>
            <span class="mini-item-t">{{ s.title }}</span>
            <span v-if="blockShort(s.id)" class="mini-item-x">{{ blockShort(s.id) }}</span>
            <span v-else-if="s.id === run?.scenario && run?.running" class="mini-item-x run">运行中</span>
          </button>
        </div>
        <p v-if="!grouped.length" class="mini-empty">没有匹配的卡片</p>
      </div>
    </section>

    <footer class="mini-log" :class="{ empty: !tailLogs.length }">
      <p v-for="l in tailLogs" :key="l.id" class="mini-line" :class="l.kind">
        <span class="ts">{{ l.ts }}</span>{{ l.text }}
      </p>
      <p v-if="!tailLogs.length" class="mini-line">暂无运行日志</p>
    </footer>
    </div>
  </div>
</template>