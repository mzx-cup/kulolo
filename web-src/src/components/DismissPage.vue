<script lang="ts">
import { computed, defineComponent, nextTick, onActivated, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import { DataZoomComponent, GraphicComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { state } from "@/stores/core";
import type { RunHistoryItem } from "@/stores/core";
import { setDockPage } from "@/actions/dock";
import { exportRunHistory, loadRunHistory } from "@/actions/analytics";
import { previewUrl } from "@/actions/cards";
import { iconBody } from "@/lib/icons";
import { shortSerial } from "@/lib/format";
import SelectMenu from "@/components/SelectMenu.vue";

/** 分类 / 结果筛选的下拉选项。原生 <select> 的选项浮层由系统绘制、
 *  样式表够不到（白底 + 系统字体，跟深色界面脱节），统一改用
 *  SelectMenu 自绘，选项列表走 _select.scss 的 .sel-menu / .sel-opt。 */
const RESULT_OPTIONS = [{ v: "全部结果" }, { v: "仅成功" }, { v: "仅失败" }];

echarts.use([BarChart, LineChart, PieChart, DataZoomComponent, GraphicComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);
type RangeDays = 7 | 30;

export default defineComponent({
  name: "CardInsightsPage",
  components: { SelectMenu },
  setup() {
    const range = ref<RangeDays>(7);
    const group = ref("全部卡片");
    const method = ref("");
    const trendMode = ref("次数");
    const resultFilter = ref("全部结果");
    const search = ref("");
    const recentLimit = ref(18);
    const zoomStart = ref(0), zoomEnd = ref(6);
    const trendStart = ref(""), trendEnd = ref("");
    const durationEl = ref<HTMLElement | null>(null), failureEl = ref<HTMLElement | null>(null), hourEl = ref<HTMLElement | null>(null);
    let durationChart: echarts.ECharts | null = null, failureChart: echarts.ECharts | null = null, hourChart: echarts.ECharts | null = null;
    const successEl = ref<HTMLElement | null>(null);
    const usageEl = ref<HTMLElement | null>(null);
    const methodEl = ref<HTMLElement | null>(null);
    let successChart: echarts.ECharts | null = null;
    let usageChart: echarts.ECharts | null = null;
    let methodChart: echarts.ECharts | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let dragging = false, pendingRender = false;
    const beginDrag = () => { dragging = true; };
    function endDrag(): void { dragging = false; if (pendingRender) { pendingRender = false; renderCharts(); } }

    const groups = computed(() => ["全部卡片", ...new Set(state.runHistory.map((x) => x.group))]);
    const filtered = computed(() => {
      const start = new Date(); start.setHours(0, 0, 0, 0); start.setDate(start.getDate() - range.value + 1);
      const since = start.getTime();
      return state.runHistory.filter((x) => x.ts >= since && (group.value === "全部卡片" || x.group === group.value));
    });
    const total = computed(() => filtered.value.length);
    const successes = computed(() => filtered.value.filter((x) => x.ok).length);
    const successRate = computed(() => total.value ? Math.round(successes.value / total.value * 100) : 0);
    const activeDays = computed(() => new Set(filtered.value.map((x) => dayKey(x.ts))).size);
    const favorite = computed(() => {
      const counts = new Map<string, number>();
      filtered.value.forEach((x) => counts.set(x.title, (counts.get(x.title) || 0) + 1));
      return [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] || "暂无";
    });
    const matchingRecent = computed(() => [...filtered.value].filter(x => (!method.value || x.method === method.value)
      && (resultFilter.value === "全部结果" || x.ok === (resultFilter.value === "仅成功"))
      && `${x.title} ${x.group} ${x.serial}`.toLowerCase().includes(search.value.trim().toLowerCase())).sort((a, b) => b.ts - a.ts));
    const recent = computed(() => matchingRecent.value.slice(0, recentLimit.value));
    const averageDuration = computed(() => total.value ? Math.round(filtered.value.reduce((n, x) => n + x.durationSec, 0) / total.value) : 0);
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
    /** SelectMenu 要 { v, t } 形状：分类直接拿分组名当值与显示文本。 */
    const groupOptions = computed(() => groups.value.map((g) => ({ v: g, t: g })));
    /** 按天分组：给空荡的列表补一层「日期 → 记录」的节奏感，
     *  同时顺手报出每天跑了几次、成功几次。 */
    const recentDays = computed(() => {
      const out: { key: string; label: string; all: number; ok: number; items: RunHistoryItem[] }[] = [];
      const index = new Map<string, (typeof out)[number]>();
      for (const it of recent.value) {
        const key = dayKey(it.ts);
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
    const allCharts = () => [successChart, usageChart, methodChart, durationChart, failureChart, hourChart];
    const trendDays = computed(() => Array.from({ length: range.value }, (_, i) => {
      const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - range.value + 1 + i); return d;
    }));
    function syncDateInputs(): void {
      trendStart.value = dateInput(trendDays.value[zoomStart.value]);
      trendEnd.value = dateInput(trendDays.value[zoomEnd.value]);
    }
    function applyZoom(start: number, end: number): void {
      zoomStart.value = Math.max(0, Math.min(start, range.value - 2));
      zoomEnd.value = Math.max(zoomStart.value + 1, Math.min(end, range.value - 1));
      syncDateInputs();
      usageChart?.dispatchAction({ type: "dataZoom", startValue: zoomStart.value, endValue: zoomEnd.value });
    }
    function applyDates(): void {
      const days = trendDays.value.map(dateInput);
      const start = days.indexOf(trendStart.value), end = days.indexOf(trendEnd.value);
      if (start < 0 || end < start) { syncDateInputs(); return; }
      applyZoom(start, end);
    }
    const zoomRecent = (days: number) => applyZoom(Math.max(0, range.value - days), range.value - 1);
    function exportSelection(): void { exportRunHistory(matchingRecent.value); }
    const css = (name: string, fallback: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
    const baseText = () => ({ color: css("--ink-3", "#bca9b7"), fontFamily: "Microsoft YaHei UI, sans-serif" });

    function renderCharts(): void {
      if (dragging) { pendingRender = true; return; }
      if (!successChart || !usageChart || !methodChart) return;
      successChart.resize(); usageChart.resize(); methodChart.resize();
      const accent = css("--amber", "#ffb3d9"), jade = css("--jade", "#7fdcc0"), blue = css("--blue", "#9bc4ff");
      const violet = css("--tone-violet", "#c3a6ff"), line = css("--line", "rgba(255,255,255,.12)"), ink = css("--ink", "#fff");
      const tooltip = { backgroundColor: css("--modal-bg", "#1a1220"), borderColor: css("--glass-edge", line), textStyle: { color: ink, fontSize: 12 }, extraCssText: "border-radius:14px;backdrop-filter:blur(16px);box-shadow:0 16px 40px rgba(0,0,0,.28)" };
      const animation = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const cardMap = new Map<string, { ok: number; total: number }>();
      filtered.value.forEach((x) => { const row = cardMap.get(x.title) || { ok: 0, total: 0 }; row.total++; if (x.ok) row.ok++; cardMap.set(x.title, row); });
      const cardRows = [...cardMap].map(([name, x]) => ({ name, total: x.total, rate: Math.round(x.ok / x.total * 100) })).sort((a, b) => b.total - a.total || b.rate - a.rate).slice(0, 8).reverse();
      successChart.setOption({
        animation, animationDuration: 700, animationDurationUpdate: 500, animationEasing: "cubicOut", textStyle: baseText(), tooltip: { ...tooltip, trigger: "axis", axisPointer: { type: "shadow" }, renderMode: "richText", formatter: (p: any) => { const row = cardRows[p[0].dataIndex]; return `${row.name}\n成功率 ${row.rate}% · 共 ${row.total} 次`; } },
        grid: { left: 8, right: 34, top: 8, bottom: 4, containLabel: true },
        xAxis: { type: "value", min: 0, max: 100, splitLine: { lineStyle: { color: line } }, axisLabel: { formatter: "{value}%" } },
        yAxis: { type: "category", data: cardRows.map((x) => short(x.name, 9)), axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: css("--ink-2", ink), width: 100, overflow: "truncate" } },
        series: [{ type: "bar", data: cardRows.map((x) => x.rate), barWidth: 12, showBackground: true, backgroundStyle: { color: css("--panel-2", line), borderRadius: 8 }, itemStyle: { color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: violet }, { offset: 1, color: accent }]), borderRadius: 8 }, label: { show: true, position: "right", color: ink, formatter: "{c}%" } }]
      }, true);
      const days = trendDays.value;
      const daily = new Map<string, { all: number; ok: number }>();
      filtered.value.forEach((x) => { const k = dayKey(x.ts), v = daily.get(k) || { all: 0, ok: 0 }; v.all++; if (x.ok) v.ok++; daily.set(k, v); });
      usageChart.setOption({
        animation, animationDuration: 850, animationDurationUpdate: 500, animationEasing: "cubicOut", textStyle: baseText(), tooltip: { ...tooltip, trigger: "axis", axisPointer: { type: "cross", label: { backgroundColor: accent, color: css("--on-accent", "#222") } } },
        legend: { top: 6, right: 10, icon: "circle", itemWidth: 8, textStyle: baseText(), data: trendMode.value === "成功率" ? ["成功率"] : ["触发次数", "成功次数"] },
        dataZoom: [{ type: "inside", filterMode: "none", zoomOnMouseWheel: false, moveOnMouseWheel: false, startValue: zoomStart.value, endValue: zoomEnd.value },
          { type: "slider", bottom: 12, left: 36, right: 36, height: 32, minValueSpan: 1,
            startValue: zoomStart.value, endValue: zoomEnd.value, realtime: true, throttle: 32, brushSelect: false,
            borderColor: line, borderRadius: 10, fillerColor: `${accent}33`, backgroundColor: css("--panel-2", line),
            handleIcon: "roundRect", handleSize: 30, moveHandleSize: 18, handleStyle: { color: accent, borderColor: ink, borderWidth: 2 },
            moveHandleStyle: { color: accent }, textStyle: baseText(), showDetail: true }],
        grid: { left: 12, right: 22, top: 52, bottom: 76, containLabel: true },
        xAxis: { type: "category", boundaryGap: false, data: days.map((d) => `${d.getMonth() + 1}/${d.getDate()}`), axisLine: { lineStyle: { color: line } }, axisTick: { show: false }, axisLabel: { interval: range.value === 30 ? 4 : 0 } },
        yAxis: { type: "value", minInterval: 1, max: trendMode.value === "成功率" ? 100 : undefined, axisLabel: { formatter: trendMode.value === "成功率" ? "{value}%" : "{value}" }, splitLine: { lineStyle: { color: line, type: "dashed" } }, axisLine: { show: false } },
        series: [
          { name: "触发次数", type: "line", smooth: .42, symbol: "circle", symbolSize: 7, data: days.map((d) => daily.get(dayKey(d.getTime()))?.all || 0), lineStyle: { width: 3, color: accent }, itemStyle: { color: accent }, areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: `${accent}55` }, { offset: 1, color: `${accent}00` }]) } },
          { name: "成功次数", type: "line", smooth: .42, symbol: "diamond", symbolSize: 9, data: days.map((d) => daily.get(dayKey(d.getTime()))?.ok || 0), lineStyle: { width: 2, color: jade, type: "dashed" }, itemStyle: { color: jade, borderColor: css("--panel", "#1a1220"), borderWidth: 1 }, areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: `${jade}33` }, { offset: 1, color: `${jade}00` }]) } }
        ]
      }, true);
      const ranking = (chart: echarts.ECharts | null, rows: { name: string; value: number }[], color: string, suffix: string) => {
        chart?.setOption({ animation, textStyle: baseText(), tooltip: { ...tooltip, trigger: "axis", renderMode: "richText", formatter: (p: any) => `${rows[p[0].dataIndex]?.name}\n${p[0].value}${suffix}` },
          grid: { left: 4, right: 45, top: 18, bottom: 8, containLabel: true },
          xAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: line, type: "dashed" } } },
          yAxis: { type: "category", data: rows.map(x => short(x.name, 9)), axisLine: { show: false }, axisTick: { show: false } },
          series: [{ type: "bar", barMaxWidth: 16, data: rows.map(x => x.value), itemStyle: { color, borderRadius: 6 }, label: { show: true, position: "right", color: ink, formatter: `{c}${suffix}` } }],
          graphic: rows.length ? [] : [{ type: "text", left: "center", top: "middle", style: { text: "当前范围暂无记录", fill: css("--ink-3", ink) } }]
        }, true);
      };
      const durations = new Map<string, { sum: number; n: number }>();
      const failures = new Map<string, number>();
      const hours = Array.from({ length: 24 }, () => ({ ok: 0, fail: 0 }));
      filtered.value.forEach(x => {
        const v = durations.get(x.title) || { sum: 0, n: 0 }; v.sum += x.durationSec; v.n++; durations.set(x.title, v);
        if (!x.ok) failures.set(x.title, (failures.get(x.title) || 0) + 1);
        hours[new Date(x.ts).getHours()][x.ok ? "ok" : "fail"]++;
      });
      ranking(durationChart, [...durations].map(([name, v]) => ({ name, value: Math.round(v.sum / v.n) })).sort((a, b) => b.value - a.value).slice(0, 6).reverse(), blue, "s");
      ranking(failureChart, [...failures].map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value).slice(0, 6).reverse(), css("--rust", "#ff849a"), "次");
      hourChart?.setOption({ animation, textStyle: baseText(), tooltip: { ...tooltip, trigger: "axis" }, legend: { top: 0, textStyle: baseText() },
        grid: { left: 16, right: 16, top: 38, bottom: 22, containLabel: true },
        xAxis: { type: "category", data: hours.map((_, i) => `${i}时`), axisLabel: { interval: 3 }, axisTick: { show: false } },
        yAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: line } } },
        series: [{ name: "成功", type: "bar", stack: "hour", data: hours.map(x => x.ok), itemStyle: { color: jade, borderRadius: [4, 4, 0, 0] } },
                 { name: "失败", type: "bar", stack: "hour", data: hours.map(x => x.fail), itemStyle: { color: css("--rust", "#ff849a"), borderRadius: [4, 4, 0, 0] } }]
      }, true);
      if (trendMode.value === "成功率") usageChart.setOption({ series: [{ name: "成功率", data: days.map(d => { const v = daily.get(dayKey(d.getTime())); return v ? Math.round(v.ok / v.all * 100) : null; }) }, { data: [] }] });
      const methods = new Map<string, number>(); filtered.value.forEach((x) => methods.set(x.method, (methods.get(x.method) || 0) + 1));
      methodChart.setOption({
        animation, animationDuration: 800, animationEasing: "cubicOut", textStyle: baseText(), tooltip: { ...tooltip, trigger: "item", formatter: "{b}<br/>{c} 次 · {d}%" }, legend: { bottom: 0, icon: "circle", itemWidth: 8, itemHeight: 8, textStyle: baseText() },
        graphic: [{ type: "text", left: "center", top: "33%", style: { text: String(total.value), fill: ink, font: "700 32px sans-serif" } }, { type: "text", left: "center", top: "49%", style: { text: "累计触发", fill: css("--ink-3", ink), font: "11px sans-serif" } }],
        color: [accent, jade, blue, violet, css("--tone-orange", "#ffb48a"), css("--tone-cyan", "#8fe3f0")], series: [{ type: "pie", radius: ["50%", "72%"], center: ["50%", "43%"], padAngle: 3, itemStyle: { borderRadius: 8 }, label: { show: false }, emphasis: { scale: true, scaleSize: 8 }, data: [...methods].map(([name, value]) => ({ name, value })) }]
      }, true);
    }

    onMounted(async () => {
      await nextTick();
      if (successEl.value) successChart = echarts.init(successEl.value); if (usageEl.value) usageChart = echarts.init(usageEl.value); if (methodEl.value) methodChart = echarts.init(methodEl.value);
      if (durationEl.value) durationChart = echarts.init(durationEl.value); if (failureEl.value) failureChart = echarts.init(failureEl.value); if (hourEl.value) hourChart = echarts.init(hourEl.value);
      syncDateInputs();
      usageEl.value?.addEventListener("pointerdown", beginDrag);
      window.addEventListener("pointerup", endDrag); window.addEventListener("pointercancel", endDrag);
      usageChart?.on("datazoom", () => {
        const option = usageChart?.getOption() as { dataZoom?: { start?: number; end?: number }[] };
        const z = option.dataZoom?.[0];
        zoomStart.value = Math.round((z?.start ?? 0) / 100 * (range.value - 1));
        zoomEnd.value = Math.round((z?.end ?? 100) / 100 * (range.value - 1)); syncDateInputs();
      });
      methodChart?.on("click", (params) => { method.value = method.value === params.name ? "" : params.name; });
      resizeObserver = new ResizeObserver(() => allCharts().forEach((x) => x?.resize()));
      [successEl.value, usageEl.value, methodEl.value, durationEl.value, failureEl.value, hourEl.value].forEach((x) => x && resizeObserver?.observe(x)); renderCharts();
    });
    onActivated(() => { void loadRunHistory(); void nextTick(renderCharts); });
    watch([filtered, trendMode, () => state.theme], () => nextTick(renderCharts), { deep: true });
    watch(range, () => { zoomStart.value = 0; zoomEnd.value = range.value - 1; syncDateInputs(); });
    onBeforeUnmount(() => { usageEl.value?.removeEventListener("pointerdown", beginDrag); window.removeEventListener("pointerup", endDrag); window.removeEventListener("pointercancel", endDrag); resizeObserver?.disconnect(); allCharts().forEach(x => x?.dispose()); });
    return { range, group, groups, total, successes, successRate, activeDays, favorite, recent, successEl, usageEl, methodEl, formatTime, setDockPage,
      exportSelection, method, trendMode, durationEl, failureEl, hourEl, averageDuration, search, resultFilter, matchingRecent, recentLimit,
      trendStart, trendEnd, trendDays, dateInput, applyDates, zoomRecent,
      recentOk, recentFail, recentAvg, recentThumbs, recentDays, iconFor, groupTone, clockTime, relTime, shortSerial,
      groupOptions, RESULT_OPTIONS };
  },
});
function dayKey(ts: number): string { const d = new Date(ts); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; }
function dateInput(d: Date): string { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function short(s: string, n: number): string { return s.length > n ? `${s.slice(0, n)}…` : s; }
function formatTime(ts: number): string { return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(ts); }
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
    <header class="cards-head"><div><span class="cards-kicker">CARD INSIGHTS</span><h2>卡片触发数据</h2><p>按时间和分类查看运行次数、成功率与耗时。</p></div><div class="cards-filters"><div class="range-switch" aria-label="统计周期"><button v-for="d in ([7, 30] as const)" :key="d" type="button" :class="{ on: range === d }" @click="range = d">{{ d }} 天</button></div><label class="group-filter"><span>分类</span><SelectMenu v-model="group" :options="groupOptions" label="按分类筛选" /></label></div></header>
    <div class="insights-toolbar"><span class="save-indicator"><i />运行记录保存在本机</span></div>
    <section class="metric-grid" aria-label="关键指标">
      <article class="metric-card is-primary"><span>触发成功率</span><strong>{{ successRate }}<small>%</small></strong><em>{{ successes }} / {{ total }} 次成功</em><i :style="{ '--metric': successRate + '%' }" /></article>
      <article class="metric-card"><span>总触发次数 <small>↗</small></span><strong>{{ total }}<small>次</small></strong><em>最近 {{ range }} 天累计</em></article>
      <article class="metric-card"><span>活跃天数 <small>◷</small></span><strong>{{ activeDays }}<small>天</small></strong><em>所选时段内运行过卡片的天数</em></article>
      <article class="metric-card"><span>最常使用 <small>♡</small></span><strong class="is-text" :title="favorite">{{ favorite }}</strong><em>所选时段内触发次数最多</em></article>
    </section>
    <div v-if="!total" class="analytics-empty panel"><div class="empty-orb" aria-hidden="true"><span /></div><h3>当前范围内暂无运行记录</h3><p>可以调整统计周期和分类，或到「触发」页运行一张卡片。</p><button class="vbtn" type="button" @click="setDockPage('trigger')">前往触发页</button></div>
    <div v-show="total" class="analytics-content">
      <section class="chart-grid">
        <article class="chart-card panel chart-wide"><header><div><span>01 / ACTIVITY</span><h3>使用趋势</h3><p>按天查看触发次数和成功率</p></div><div class="range-switch"><button v-for="mode in ['次数', '成功率']" :key="mode" type="button" :aria-pressed="trendMode === mode" :class="{ on: trendMode === mode }" @click="trendMode = mode">{{ mode }}</button></div></header><div ref="usageEl" class="chart-canvas" role="img" aria-label="每日卡片使用频率折线图" />
          <div class="trend-controls"><div class="trend-dates"><label>开始<input v-model="trendStart" type="date" :min="dateInput(trendDays[0])" :max="trendEnd" @change="applyDates" /></label><span>—</span><label>结束<input v-model="trendEnd" type="date" :min="trendStart" :max="dateInput(trendDays[range - 1])" @change="applyDates" /></label></div><div class="trend-presets"><button type="button" @click="zoomRecent(3)">最近 3 天</button><button type="button" @click="zoomRecent(7)">最近 7 天</button><button type="button" @click="zoomRecent(range)">全部日期 ↗</button></div></div><footer>拖动两端手柄缩放，或拖动选区平移；也可直接选择日期</footer></article>
        <article class="chart-card panel chart-ranking"><header><div><span>03 / PERFORMANCE</span><h3>卡片表现</h3><p>按触发次数排序 · 悬停查看样本量</p></div><b>TOP 8</b></header><div ref="successEl" class="chart-canvas" role="img" aria-label="各卡片触发成功率条形图" /></article>
        <article class="chart-card panel chart-method"><header><div><span>02 / COMPOSITION</span><h3>触发方式</h3><p>按触发方式统计运行次数</p></div></header><div ref="methodEl" class="chart-canvas" role="img" aria-label="卡片触发方式分布环形图" /><footer>点击扇区，筛选下方运行记录</footer></article>
        <article class="chart-card panel chart-detail"><header><div><span>04 / DURATION</span><h3>运行耗时</h3><p>各卡片平均耗时 · 含成功与失败运行</p></div><b>均值 {{ averageDuration }}s</b></header><div ref="durationEl" class="chart-canvas" role="img" aria-label="各卡片平均运行耗时条形图" /></article>
        <article class="chart-card panel chart-detail"><header><div><span>05 / ATTENTION</span><h3>待关注卡片</h3><p>失败次数最多的卡片，优先定位问题</p></div><b>{{ total - successes }} 次失败</b></header><div ref="failureEl" class="chart-canvas" role="img" aria-label="各卡片失败次数条形图" /></article>
        <article class="chart-card panel chart-hours"><header><div><span>06 / RHYTHM</span><h3>时段活跃度</h3><p>按电脑记录的运行完成时间统计 · 成功与失败对比</p></div></header><div ref="hourEl" class="chart-canvas" role="img" aria-label="24小时运行成功与失败次数柱状图" /></article>
      </section>
      <section class="history-card panel"><header><div><span>RECENT RUNS</span><h3>最近触发记录</h3><p>最新 {{ recentLimit }} 条运行明细 · 按天归档</p></div><div class="history-tools"><span class="history-total">{{ matchingRecent.length }}<small>条</small></span><button class="history-export" type="button" title="导出当前筛选范围内的全部运行记录" @click="exportSelection">导出筛选结果 ↗</button></div></header>
        <div class="history-summary" aria-label="筛选结果小结"><span class="hs-chip is-ok"><i />{{ recentOk }} 成功</span><span class="hs-chip is-fail"><i />{{ recentFail }} 失败</span><span class="hs-chip"><b>{{ recentAvg }}</b>s<em>平均耗时</em></span></div>
        <div class="history-filters"><input v-model="search" type="search" placeholder="搜索卡片、分类或设备" aria-label="搜索运行记录" /><SelectMenu v-model="resultFilter" :options="RESULT_OPTIONS" label="筛选运行结果" /><button v-if="method" class="vbtn" type="button" @click="method = ''">{{ method }} ×</button></div>
        <div class="history-list"><section v-for="day in recentDays" :key="day.key" class="history-day"><header class="history-day-head"><span class="history-day-label">{{ day.label }}</span><span class="history-day-stat">{{ day.ok }} / {{ day.all }} 成功</span><i class="history-day-line" /></header><div class="history-day-grid"><article v-for="item in day.items" :key="item.key" class="history-row" :class="{ fail: !item.ok }" :style="{ '--g-tone': groupTone(item.group) }"><span class="history-thumb"><img v-if="recentThumbs[item.scenarioId]" :src="recentThumbs[item.scenarioId]" alt="" width="44" height="44" loading="lazy" decoding="async" /><svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="iconFor(item)" /></span><div class="history-main"><b :title="item.title">{{ item.title }}</b><span :title="`${item.group} · ${item.method}`">{{ item.group }} · {{ item.method }}</span></div><div class="history-metric"><span class="history-duration">{{ item.durationSec }}<small>s</small></span><span class="history-when">{{ clockTime(item.ts) }} · {{ relTime(item.ts) }}</span><span v-if="item.serial" class="history-serial" :title="item.serial">{{ shortSerial(item.serial) }}</span></div><strong :class="{ ok: item.ok }">{{ item.ok ? '成功' : '失败' }}</strong></article></div></section></div><p v-if="!recent.length" class="history-no-match">没有符合条件的记录，试试调整搜索或结果筛选。</p><button v-if="matchingRecent.length > recent.length" class="history-more" type="button" @click="recentLimit += 18">再显示 18 条 ↓</button></section>
    </div>
  </div>
</template>
