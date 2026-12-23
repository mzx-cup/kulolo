<script setup lang="ts">
import { computed, defineAsyncComponent, h, onActivated, ref, watch } from "vue";
import { state, type RunHistoryItem } from "@/stores/core";
import { setDockPage } from "@/actions/dock";
import { exportRunHistory, loadRunHistory } from "@/actions/analytics";
import { previewUrl } from "@/actions/cards";
import { iconBody } from "@/lib/icons";
import { shortSerial } from "@/lib/format";
import { calendarDays, localDay, summarize, type ChartKind } from "@/lib/insights";
import { reduceMotion } from "@/lib/interface";
import { diagnosticDownloadName, diagnosticDownloadUrl } from "@/lib/diagnostics";
import SelectMenu from "./SelectMenu.vue";

const chartMessage = (message: string) => ({
  inheritAttrs: false,
  render: () => h("div", { class: "chart-canvas chart-message", role: "status" }, message),
});
const InsightChart = defineAsyncComponent({
  loader: () => import("./InsightChart.vue"),
  delay: 0,
  loadingComponent: chartMessage("正在加载图表…"),
  errorComponent: chartMessage("图表加载失败，请刷新页面"),
});

const RESULT_OPTIONS = [{ v: "全部结果" }, { v: "仅成功" }, { v: "仅失败" }];
const range = ref(7);
const group = ref("全部卡片");
const device = ref("*");
const method = ref("");
const trendMode = ref("次数");
const resultFilter = ref("全部结果");
const search = ref("");
const recentLimit = ref(18);
const zoomStart = ref(0), zoomEnd = ref(6);
const section = ref("卡片表现");
const today = ref(localDay(new Date()));
const days = computed(() => calendarDays(range.value, new Date(today.value + "T12:00:00")));
const refreshing = ref(false);
async function refresh() {
  refreshing.value = true;
  today.value = localDay(new Date());
  await loadRunHistory();
  refreshing.value = false;
}
onActivated(refresh);
const groupOptions = computed(() => [...new Set(["全部卡片", ...state.groups.map(g => g.name),
  ...state.runHistory.map(r => r.group)])].map(v => ({ v })));
const deviceOptions = computed(() => [
  { v: "*", t: "全部设备" },
  ...[...new Set(state.runHistory.map(r => r.serial))].map(serial => ({ v: "s:" + serial, t: serial || "未知设备" })),
]);
const filtered = computed(() => {
  const start = days.value[0].getTime();
  const end = new Date(days.value[range.value-1]);
  end.setDate(end.getDate()+1);
  return state.runHistory.filter(x => x.ts >= start && x.ts < end.getTime()
    && (group.value === "全部卡片" || group.value === x.group)
    && (device.value === "*" || device.value === "s:" + x.serial));
});
const catalog = computed(() => state.scenarios.filter(s => group.value === "全部卡片" || s._group === group.value));
const stats = computed(() => summarize(filtered.value, days.value, catalog.value));
const metrics = computed(() => {
  const s = stats.value;
  return [
    { label: "触发次数", number: s.count, unit: "次", note: s.activeDays + " 个活跃日 · " + s.deviceCount + " 台设备", tone:"amber",
      path:"M4 17l5-6 4 3 7-9m-6 0h6v6" },
    { label: "触发成功率", number: s.rate, unit: "%", note: s.ok + " 次成功 · " + (s.count - s.ok) + " 次失败", tone:"jade",
      path:"M21 12a9 9 0 1 1-5-8M8 11l4 4 9-10" },
    { label: "卡片覆盖率", number: s.catalogCount ? Math.round(100*s.visited/s.catalogCount) : null, unit: "%",
      note: "已运行 " + s.visited + " / " + s.catalogCount + " 张卡片", tone:"blue",
      path:"m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5" },
    { label: "平均运行耗时", number: s.avg, unit: "秒", note: s.count ? "中位 " + s.median + " 秒 · P90 " + s.p90 + " 秒" : "暂无耗时记录", tone:"tone-violet",
      path:"M20 13a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM9 2h6m-3 0v3m0 8 3-4m3-2 2-2" },
  ];
});
interface Detail { kind: ChartKind; title: string; hint: string }
const views: Record<string, Detail[]> = {
  "卡片表现": [
    {kind:"success", title:"常用卡片成功率", hint:"按运行次数排序，最多显示 8 张"},
    {kind:"coverage", title:"分类覆盖情况", hint:"按卡片去重，含当前目录中尚未运行的卡片"},
  ],
  "耗时与失败": [
    {kind:"duration", title:"耗时较长的卡片", hint:"按平均耗时排序，含成功与失败记录"},
    {kind:"fail", title:"待关注卡片", hint:"按失败次数排序，最多显示 8 张"},
    {kind:"distribution", title:"运行耗时分布", hint:"按耗时区间统计运行次数，单位为秒"},
  ],
  "设备与时段": [
    {kind:"device", title:"设备运行对比", hint:"按运行次数排序，最多显示 10 台"},
    {kind:"hour", title:"24 小时活跃度", hint:"按本地完成时间统计成功与失败次数"},
    {kind:"heat", title:"每周活跃热力图", hint:"按星期和时段汇总，每格 3 小时，悬停查看次数"},
  ],
};
watch([range, group, device], () => {
  zoomStart.value = 0;
  zoomEnd.value = range.value - 1;
  method.value = "";
});
watch([search, resultFilter, method, range, group, device], () => { recentLimit.value = 18; });
function setZoom(start: number, end: number) {
  zoomStart.value = Math.min(range.value - 2, Math.max(0, start));
  zoomEnd.value = Math.max(zoomStart.value + 1, Math.min(range.value - 1, end));
}
function pickDate(e: Event, start: boolean) {
  const input = e.target as HTMLInputElement;
  const index = days.value.map(localDay).indexOf(input.value);
  if (index < 0 || (start ? index >= zoomEnd.value : index <= zoomStart.value)) {
    input.value = localDay(days.value[start ? zoomStart.value : zoomEnd.value]);
    return;
  }
  if (start) zoomStart.value = index;
  else zoomEnd.value = index;
}
const zoomRecent = (n: number) => setZoom(range.value - n, range.value - 1);
function filterMethod(name: string) {
  method.value = name === method.value ? "" : name;
  document.getElementById("run-history")?.scrollIntoView({behavior:reduceMotion.value ? "instant" : "smooth"});
}
function exportSelection() { exportRunHistory(matchingRecent.value); }
const matchingRecent = computed(() => [...filtered.value].filter(x => (!method.value || x.method === method.value)
  && (resultFilter.value === "全部结果" || x.ok === (resultFilter.value === "仅成功"))
  && `${x.title} ${x.group} ${x.serial}`.toLowerCase().includes(search.value.trim().toLowerCase())).sort((a, b) => b.ts - a.ts));
const recent = computed(() => matchingRecent.value.slice(0, recentLimit.value));
/** 当前筛选范围内的成功 / 失败 / 平均耗时（记录卡顶部的小结条用）。 */
const recentOk = computed(() => matchingRecent.value.filter((x) => x.ok).length);
const recentFail = computed(() => matchingRecent.value.length - recentOk.value);
const recentAvg = computed(() => {
  const n = matchingRecent.value.length;
  return n ? Math.round(matchingRecent.value.reduce((s, x) => s + x.durationSec, 0) / n) : 0;
});
/** 每个场景的缩略图只算一次：previewUrl 要查多语言表 + 实拍记录，
 *  以前模板里逐行调用会在滚动时反复重算。 */
const recentThumbs = computed<Record<string, string>>(() => {
  const out: Record<string, string> = {};
  for (const it of recent.value) {
    if (!(it.scenarioId in out)) out[it.scenarioId] = previewUrl(it.scenarioId, 88);
  }
  return out;
});
/** 行内图标：历史记录只有 scenarioId，补成 iconBody 认识的形状。 */
const iconFor = (it: RunHistoryItem): string => iconBody({ id: it.scenarioId, title: it.title, tag: it.group });
const groupTone = (name: string): string => state.groups.find((g) => g.name === name)?.tone ?? "var(--tone-amber)";
/** 按天分组：给空荡的列表补一层「日期 → 记录」的节奏感，
 *  同时顺手报出每天跑了几次、成功几次。 */
const recentDays = computed(() => {
  const out: { key: string; label: string; all: number; ok: number; items: RunHistoryItem[] }[] = [];
  const index = new Map<string, (typeof out)[number]>();
  for (const it of recent.value) {
    const key = localDay(new Date(it.ts));
    let bucket = index.get(key);
    if (!bucket) {
      bucket = { key, label: dayLabel(it.ts), all: 0, ok: 0, items: [] };
      index.set(key, bucket);
      out.push(bucket);
    }
    bucket.all++; if (it.ok) bucket.ok++;
    bucket.items.push(it);
  }
  return out;
});

function clockTime(ts: number): string { return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false }).format(ts); }
/** 行内相对时间：最近几分钟看「几分钟前」，当天看「几小时前」，更早给日期。 */
function relTime(ts: number): string {
  const diff = Date.now() - ts;
  if (diff < 60_000) return "刚刚";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
  if (diff < 172_800_000) return "昨天";
  if (diff < 604_800_000) return `${Math.floor(diff / 86_400_000)} 天前`;
  return new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric" }).format(ts);
}
/** 分组标题：今天 / 昨天 / 前天 / 「12月2日 周二」。 */
function dayLabel(ts: number): string {
  const startOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diff = Math.round((startOf(new Date()) - startOf(new Date(ts))) / 86_400_000);
  if (diff <= 0) return "今天";
  if (diff === 1) return "昨天";
  if (diff === 2) return "前天";
  return new Intl.DateTimeFormat("zh-CN", { month: "long", day: "numeric", weekday: "short" }).format(ts);
}
</script>

<template>
  <div class="cards-page" role="tabpanel" aria-label="卡片触发数据">
    <header class="cards-head">
      <div>
        <span class="cards-kicker">CARD INSIGHTS</span>
        <h2>卡片运行分析</h2>
        <p>近 {{ range }} 天 · 按本机记录的完成时间统计</p>
      </div>
      <div class="cards-filters">
        <div class="range-switch" aria-label="统计周期">
          <button v-for="n in [7,30,90]" :key="n" :aria-pressed="range === n" :class="{ on: range === n }" @click="range = n">{{ n }} 天</button>
        </div>
        <div class="group-filter"><SelectMenu v-model="group" :options="groupOptions" label="按分类筛选" /></div>
        <div class="group-filter"><SelectMenu v-model="device" :options="deviceOptions" label="按设备筛选" /></div>
        <button class="icon-btn refresh-data" :disabled="refreshing" aria-label="刷新数据" title="刷新运行记录" @click="refresh">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11a8 8 0 0 1 14-4l2 2m0-5v5h-5m5 4a8 8 0 0 1-14 4l-2-2m0 5v-5h5"/></svg>
        </button>
      </div>
    </header>
    <section class="metric-grid" aria-label="关键指标">
      <article class="metric-card" v-for="(m,i) in metrics" :key="m.label" :style="{ '--metric-color':'var(--' + m.tone + ')', '--n':i }">
        <span>{{ m.label }}</span>
        <svg class="metric-symbol" viewBox="0 0 24 24" aria-hidden="true"><path :d="m.path"/></svg>
        <strong :key="m.number ?? 'empty'">{{ m.number ?? '—' }}<small v-if="m.number !== null">{{ m.unit }}</small></strong>
        <em>{{ m.note }}</em>
      </article>
    </section>
    <div v-if="!stats.count" class="analytics-blank">
      <article v-if="stats.catalogCount" class="chart-card panel">
        <header><div><h3>目录卡片分布</h3><p>{{ stats.groups.length }} 个分类 · 当前卡片目录</p></div></header>
        <InsightChart kind="catalog" :stats="stats" label="按分类展示目录中的卡片数量" />
      </article>
      <section class="analytics-empty panel">
        <div class="empty-orb" aria-hidden="true"><span /></div>
        <h3>{{ refreshing ? '正在读取记录' : '当前范围暂无运行记录' }}</h3>
        <p>调整筛选条件，或完成一次卡片运行后查看趋势、耗时和设备表现。</p>
        <button class="vbtn" type="button" @click="setDockPage('trigger')">前往触发页</button>
      </section>
    </div>
    <div v-else class="analytics-content">
      <section class="overview-grid">
        <article class="chart-card panel chart-trend">
          <header>
            <div><h3>每日运行趋势</h3><p>拖动下方滑块调整图表日期</p></div>
            <div class="range-switch"><button v-for="mode in ['次数', '成功率', '耗时']" :key="mode" :aria-pressed="trendMode === mode" :class="{ on: trendMode === mode }" @click="trendMode = mode">{{ mode }}</button></div>
          </header>
          <InsightChart kind="trend" :stats="stats" :mode="trendMode" :start="zoomStart" :end="zoomEnd" @zoom="setZoom" label="按天查看运行次数、成功率和平均耗时" />
          <div class="trend-controls"><div class="trend-dates"><label>开始<input :value="localDay(days[zoomStart])" type="date" :min="localDay(days[0])" :max="localDay(days[zoomEnd - 1])" @change="pickDate($event, true)" /></label><span>—</span><label>结束<input :value="localDay(days[zoomEnd])" type="date" :min="localDay(days[zoomStart + 1])" :max="localDay(days[range - 1])" @change="pickDate($event, false)" /></label></div><div class="trend-presets"><button type="button" @click="zoomRecent(3)">最近 3 天</button><button type="button" @click="zoomRecent(7)">最近 7 天</button><button type="button" @click="zoomRecent(range)">重置</button></div></div>
        </article>
        <article class="chart-card panel chart-composition">
          <header><div><h3>触发方式</h3><p>点击扇区查看对应运行记录</p></div><b>{{ stats.methods.length }} 种</b></header>
          <InsightChart kind="method" :stats="stats" label="触发方式分布环形图" @select="filterMethod" />
          <footer>最常使用 <strong>{{ stats.cards[0]?.name }}</strong> · {{ stats.cards[0]?.count }} 次</footer>
        </article>
      </section>
      <div class="breakdown-head">
        <h3>详细分析</h3>
        <div class="range-switch" aria-label="分析维度">
          <button v-for="name in Object.keys(views)" :key="name" :class="{ on: section === name }" :aria-pressed="section === name" @click="section = name">{{ name }}</button>
        </div>
      </div>
      <section class="detail-grid" :key="section">
        <article class="chart-card panel" v-for="view in views[section]" :key="view.kind">
          <header><div><h3>{{ view.title }}</h3><p>{{ view.hint }}</p></div></header>
          <InsightChart :kind="view.kind" :stats="stats" :label="view.title" />
        </article>
      </section>
      <section id="run-history" class="history-card panel"><header><div><span>RECENT RUNS</span><h3>最近触发记录</h3><p>已显示 {{ recent.length }} 条 · 按天归档</p></div><div class="history-tools"><span class="history-total">{{ matchingRecent.length }}<small>条</small></span><button class="history-export" :disabled="!matchingRecent.length" type="button" title="导出当前筛选范围内的全部运行记录" @click="exportSelection">导出筛选结果 ↗</button></div></header>
        <div class="history-summary" aria-label="筛选结果小结"><span class="hs-chip is-ok"><i />{{ recentOk }} 成功</span><span class="hs-chip is-fail"><i />{{ recentFail }} 失败</span><span class="hs-chip"><b>{{ recentAvg }}</b>s<em>平均耗时</em></span></div>
        <div class="history-filters"><input v-model="search" type="search" placeholder="搜索卡片、分类或设备" aria-label="搜索运行记录" /><SelectMenu v-model="resultFilter" :options="RESULT_OPTIONS" label="筛选运行结果" /><button v-if="method" class="vbtn" type="button" @click="method = ''">{{ method }} ×</button></div>
        <div class="history-list"><section v-for="day in recentDays" :key="day.key" class="history-day"><header class="history-day-head"><span class="history-day-label">{{ day.label }}</span><span class="history-day-stat">{{ day.ok }} / {{ day.all }} 成功</span><i class="history-day-line" /></header><div class="history-day-grid"><article v-for="item in day.items" :key="item.key" class="history-row" :class="{ fail: !item.ok }" :style="{ '--g-tone': groupTone(item.group) }"><span class="history-thumb"><img v-if="recentThumbs[item.scenarioId]" :src="recentThumbs[item.scenarioId]" alt="" width="44" height="44" loading="lazy" decoding="async" /><svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="iconFor(item)" /></span><div class="history-main"><b :title="item.title">{{ item.title }}</b><span :title="`${item.group} · ${item.method}`">{{ item.group }} · {{ item.method }}</span></div><div class="history-metric"><span class="history-duration">{{ item.durationSec }}<small>s</small></span><span class="history-when">{{ clockTime(item.ts) }} · {{ relTime(item.ts) }}</span><span v-if="item.serial" class="history-serial" :title="item.serial">{{ shortSerial(item.serial) }}</span><a v-if="diagnosticDownloadUrl(item.diagnosticId)" class="history-diag" :href="diagnosticDownloadUrl(item.diagnosticId)" :download="diagnosticDownloadName(item.diagnosticId)" title="下载本次运行的脱敏诊断包（分享前请人工检查）" aria-label="下载本次运行的脱敏诊断包">诊断包 ↓</a></div><strong :class="{ ok: item.ok }">{{ item.ok ? '成功' : '失败' }}</strong></article></div></section></div><p v-if="!recent.length" class="history-no-match">没有符合条件的记录，试试调整搜索或结果筛选。</p><button v-if="matchingRecent.length > recent.length" class="history-more" type="button" @click="recentLimit += 18">再显示 18 条 ↓</button></section>
    </div>
  </div>
</template>
