<script setup lang="ts">
import { onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart, HeatmapChart } from "echarts/charts";
import { DataZoomComponent, GraphicComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { ChartKind, InsightSummary } from "@/lib/insights";
import { reduceMotion } from "@/lib/interface";
import { shortSerial } from "@/lib/format";
import { state } from "@/stores/core";

echarts.use([BarChart, LineChart, PieChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent,
  DataZoomComponent, GraphicComponent, VisualMapComponent, CanvasRenderer]);

const props = defineProps<{
  kind: ChartKind;
  stats: InsightSummary;
  mode?: string;
  start?: number;
  end?: number;
  label: string;
}>();
const emit = defineEmits<{ select: [name: string]; zoom: [start: number, end: number] }>();
const host = ref<HTMLElement>();
let chart: echarts.ECharts | undefined;
let ro: ResizeObserver | undefined;
let active = true;
let narrow = false;

function option(): echarts.EChartsCoreOption {
  const styles = getComputedStyle(document.documentElement);
  const color = (name: string) => styles.getPropertyValue("--" + name).trim();
  const [pink, mint, violet, blue, red, line, ink, sub, surface] =
    ["amber","jade","tone-violet","blue","rust","line","ink","ink-3","panel-solid"].map(color);
  const palette = [pink,mint,violet,blue,color("tone-orange"),color("tone-cyan"),red,"#7abdb4","#e1b271","#8e92fa"];
  const s = props.stats, kind = props.kind;
  const gradient = (a: string,b: string,horizontal = false) => new echarts.graphic.LinearGradient(0,0,+horizontal,+!horizontal,[{offset:0,color:a},{offset:1,color:b}]);
  const tooltip = { trigger: "axis", renderMode: "richText", confine: true, backgroundColor: surface, borderColor: line,
    textStyle: { color: ink, fontSize: 12 }, padding: 11, axisPointer: { type: "shadow" } };
  const base = {
    animation: !reduceMotion.value, animationDuration: 650, animationDurationUpdate: 420,
    animationEasing: "cubicOut" as const, textStyle: { color: sub, fontFamily: "Microsoft YaHei UI, sans-serif", fontSize: 11 },
    tooltip, color: palette,
  };
  const legend = { top: 3, right: 5, textStyle: { color: sub, fontSize: 11 }, itemGap: 16, icon: "circle", itemWidth: 8, itemHeight: 8 };
  const grid = { left: 5, right: 18, top: 42, bottom: 12, containLabel: true };
  const value = { type: "value", minInterval: 1, axisLabel: { color: sub, fontSize:11 }, splitLine: { lineStyle: { color: line, type: "dashed" } } };
  const category = (data: string[]) => ({ type: "category", data, axisTick: { show: false }, axisLine: { show: false },
    axisLabel: { fontSize: narrow ? 10 : 11, color: sub, hideOverlap: true } });
  if (kind === "trend") {
    const rate = props.mode === "成功率", duration = props.mode === "耗时";
    const suffix = rate ? "%" : duration ? " 秒" : "";
    const lineSeries = (name: string, data: (number | null)[], color: string, dotted = false) => ({
      name, data, type: "line", smooth: .28, symbol: "circle", showAllSymbol: s.daily.length === 7,
      symbolSize: 7, itemStyle: { color, borderWidth: 2, borderColor: surface },
      lineStyle: { color, width: dotted ? 2 : 3, type: dotted ? "dashed" : "solid" },
      areaStyle: { color: gradient(echarts.color.modifyAlpha(color,.32)!,echarts.color.modifyAlpha(color,0)!) },
    });
    const series = rate ? [lineSeries("成功率", s.daily.map(d => d.count ? Math.round(d.ok / d.count * 100) : null), mint)]
      : duration ? [lineSeries("平均耗时", s.daily.map(d => d.count ? Math.round(d.seconds / d.count) : null), blue)]
      : [lineSeries("触发次数",s.daily.map(d => d.count),pink),lineSeries("成功次数",s.daily.map(d => d.ok),mint,true)];
    const zoom = { startValue: props.start, endValue: props.end, minValueSpan: 1, filterMode: "none" };
    return { ...base, legend, series, grid: { ...grid, right: 22, bottom: 53 },
      xAxis: { ...category(s.daily.map(d => d.name.slice(5).replace("-", "/"))), boundaryGap: false },
      yAxis: { ...value, max: rate ? 100 : undefined, axisLabel: { color: sub, fontSize: 11, formatter: "{value}" + suffix } },
      tooltip: { ...tooltip, axisPointer: { type: "line" }, valueFormatter: (v: unknown) => v == null ? "无记录" : v + suffix },
      dataZoom: [
        { ...zoom, type: "inside", zoomOnMouseWheel: false, moveOnMouseWheel: false },
        { ...zoom, type: "slider", left: 44, right: 24, height: 24, bottom: 9, borderColor: line, brushSelect: false,
          throttle: 32, fillerColor: echarts.color.modifyAlpha(pink,.18), backgroundColor: color("panel-2"),
          handleIcon: "roundRect", handleSize: 26, handleStyle: { color: pink, borderColor: ink }, textStyle: { color: sub } },
      ] };
  }
  if (kind === "method" || kind === "catalog") {
    const catalog = kind === "catalog";
    const data = catalog ? s.groups.map(g => ({ name:g.name, value:g.total })) : s.methods.map(m => ({ name:m.name, value:m.count }));
    return { ...base, tooltip: { ...tooltip, trigger: "item", formatter: "{b}\n{c} " + (catalog ? "张" : "次") + " · {d}%" },
      legend: { ...legend, type: "scroll", top: "auto", bottom: 4, left: "center", right: "auto", pageTextStyle: { color: sub } },
      graphic: [
        { type: "text", left: "center", top: "33%", silent: true, style: { text: String(catalog ? s.catalogCount : s.count), fill: ink, font: "700 30px sans-serif" } },
        { type: "text", left: "center", top: "49%", silent: true, style: { text: catalog ? "目录卡片" : "累计触发", fill: sub, font: "12px sans-serif" } },
      ],
      series: [{ type: "pie", center: ["50%","43%"], radius: ["52%","77%"], padAngle: data.length > 1 ? 3 : 0,
        itemStyle: { borderRadius: 8 }, label: { show: false }, emphasis: { scaleSize: 5 }, data }] };
  }
  if (kind === "heat") {
    const max = Math.max(1,...s.heat.map(row => row[2]));
    const weekdays = ["周一","周二","周三","周四","周五","周六","周日"];
    return { ...base, grid: { ...grid, right: 6, top: 6, bottom: 15 }, xAxis: category(Array.from({length:8},(_,i)=>i*3+"时")),
      yAxis: { ...category(weekdays), inverse:true }, visualMap: { show:false,min:0,max, inRange:{ color:[color("panel-2"),violet,pink] } },
      tooltip: { ...tooltip, trigger:"item", formatter: ({data:[h,d,n]}: {data: number[]}) => weekdays[d] + "  " + h*3 + "–" + (h*3+3) + " 时\n" + n + " 次触发" },
      series: [{ type:"heatmap", data:s.heat, itemStyle:{borderRadius:6,borderColor:surface,borderWidth:3},
        emphasis:{ itemStyle:{borderColor:ink,borderWidth:2} } }] };
  }
  if (kind === "coverage" || kind === "device" || kind === "hour" || kind === "distribution") {
    const horizontal = kind === "coverage" || kind === "device";
    const rows = kind === "device" ? s.devices.slice(0,10) : kind === "hour" ? s.hours : s.durations;
    const data = kind === "coverage"
      ? s.groups.map(g => ({ name: g.name, a: g.visited, b: g.total - g.visited }))
      : rows.map(r => ({ name: kind === "device" ? shortSerial(r.name) : r.name, a: r.ok, b: r.count - r.ok }));
    const labels = category(data.map(d=>d.name));
    if (horizontal) Object.assign(labels,{ inverse:true, axisLabel:{ ...labels.axisLabel, interval:0, width:narrow?76:112, overflow:"truncate" } });
    if (kind === "hour") Object.assign(labels.axisLabel,{interval:narrow?5:2});
    if (kind === "distribution") Object.assign(labels.axisLabel,{ interval:0, rotate:narrow?28:0 });
    const bars = (name: string, part: "a" | "b", shade: string) => ({
      type:"bar", stack:"count", name, barMaxWidth: horizontal ? 14 : 36, itemStyle: { color: shade, borderRadius: 4 },
      data: data.map(d=>d[part]), animationDelay: (i:number) => i*12,
    });
    return { ...base, grid, legend, xAxis: horizontal ? value : labels, yAxis: horizontal ? labels : value,
      series: kind === "coverage" ? [bars("已运行","a",violet),bars("未运行","b",blue)] : [bars("成功","a",mint),bars("失败","b",red)] };
  }
  const success = kind === "success", fail = kind === "fail";
  const sorted = s.cards.map(row=>({ name:row.name, count:row.count,
    value: success ? Math.round(100*row.ok/row.count) : fail ? row.count-row.ok : Math.round(row.seconds/row.count) }))
    .filter(row=>!fail || row.value > 0);
  if (!success) sorted.sort((a,b)=>b.value-a.value);
  const top = sorted.slice(0,8);
  const unit = success ? "%" : fail ? " 次" : " 秒";
  if (!top.length) return { ...base, graphic:[{type:"text",left:"center",top:"middle",style:{text:"所选范围没有失败记录",fill:mint}}] };
  return { ...base, grid: { ...grid,top:8,right:56 },
    tooltip:{ ...tooltip, formatter: (items:{dataIndex:number}[]) => {
      const item = top[items[0]?.dataIndex];
      return item ? item.name + "\n" + item.value + unit + " · 共 " + item.count + " 次" : "";
    } },
    xAxis: { ...value, max:success?100:undefined }, yAxis:{ ...category(top.map(d=>d.name)), inverse:true,
      axisLabel:{ interval:0, width:narrow?78:134, color:sub, overflow:"truncate",fontSize:11 } },
    series: [{ type:"bar", data:top.map(d=>d.value), barMaxWidth:14, showBackground:true,
      backgroundStyle:{color:color("panel-2"),borderRadius:8},
      itemStyle:{borderRadius:8,color:gradient(success?violet:fail?pink:blue, success?pink:fail?red:mint,true)},
      label:{show:true,position:"right",color:ink,formatter:"{c}"+unit,fontSize:11} }] };
}

function render() {
  if (!active || !host.value?.clientWidth || !host.value.clientHeight) return;
  if (!chart) {
    chart = echarts.init(host.value);
    chart.on("click", p => emit("select", p.name));
    if (props.kind === "trend") chart.on("datazoom", () => {
      const opts = chart!.getOption() as { dataZoom: { start:number; end:number }[] };
      const zoom = opts.dataZoom[0], last = props.stats.daily.length - 1;
      emit("zoom", Math.round(zoom.start / 100 * last), Math.round(zoom.end / 100 * last));
    });
  }
  narrow = host.value.clientWidth < 400;
  chart.setOption(option(), { notMerge: true });
}
function resize() {
  if (!active || !host.value?.clientWidth) return;
  if (!chart) return render();
  if (chart.getWidth() === host.value.clientWidth && chart.getHeight() === host.value.clientHeight) return;
  chart.resize();
  if (narrow !== (host.value.clientWidth < 400)) render();
}
watch([() => props.stats, () => props.mode, () => state.theme, reduceMotion], render, { flush:"post" });
watch([() => props.start, () => props.end], ([start,end]) => {
  if (props.kind !== "trend" || !chart || !active) return;
  const opts = chart.getOption() as { dataZoom:{startValue:number;endValue:number}[] };
  const zoom = opts.dataZoom[0];
  if (zoom.startValue !== start || zoom.endValue !== end) chart.dispatchAction({type:"dataZoom",startValue:start,endValue:end},{silent:true});
}, { flush:"post" });
onMounted(() => {
  ro = new ResizeObserver(resize);
  if (host.value) ro.observe(host.value);
  render();
});
onActivated(() => {
  if (active) return;
  active = true;
  resize();
  render();
});
onDeactivated(() => { active = false; });
onBeforeUnmount(() => { ro?.disconnect(); chart?.dispose(); });
</script>
<template>
  <div ref="host" class="chart-canvas" :data-chart="kind"
    :style="kind === 'coverage' ? {minHeight: (stats.groups.length * 21 + 80) + 'px'} : undefined" role="img" :aria-label="label" />
</template>
