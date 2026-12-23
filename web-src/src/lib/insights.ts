import type { RunHistoryItem } from "../stores/core";

export function localDay(d: Date) {
  return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-");
}

export function calendarDays(length: number, now = new Date()) {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Array.from({ length }, (_, i) => {
    const d = new Date(start);
    d.setDate(start.getDate() + 1 - length + i);
    return d;
  });
}

export const durationLabels = ["<15", "15–29", "30–59", "60–119", "120–299", "≥300"];
function bucket(name: string) {
  return { name, count: 0, ok: 0, seconds: 0 };
}
type Bucket = ReturnType<typeof bucket>;
function update(row: Bucket, run: RunHistoryItem) {
  row.count++;
  row.ok += Number(run.ok);
  row.seconds += run.durationSec;
}
function grouped(map: Map<string, Bucket>, key: string, name: string, run: RunHistoryItem) {
  const row = map.get(key) ?? bucket(name);
  update(row, run);
  map.set(key, row);
}

export function summarize(runs: RunHistoryItem[], days: Date[], catalog: { id: string; _group: string }[]) {
  const cards = new Map<string, Bucket>();
  const devices = new Map<string, Bucket>();
  const methods = new Map<string, Bucket>();
  const daily = days.map(d => bucket(localDay(d)));
  const dayMap = new Map(daily.map(row => [row.name, row]));
  const hours = Array.from({length: 24}, (_, i) => bucket(i + "时"));
  const heat = Array.from({length: 7 * 8}, (_, i) => [i % 8, Math.floor(i / 8), 0]);
  const durations = durationLabels.map(bucket);
  const seconds: number[] = [];
  const all = bucket("全部");
  for (const run of runs) {
    const date = new Date(run.ts);
    const day = dayMap.get(localDay(date));
    if (!day) continue;
    update(day, run);
    update(all, run);
    update(hours[date.getHours()], run);
    heat[((date.getDay() + 6) % 7) * 8 + Math.floor(date.getHours() / 3)][2]++;
    const bin = [15, 30, 60, 120, 300, Infinity].findIndex(n => run.durationSec < n);
    update(durations[bin], run);
    grouped(cards, run.scenarioId, run.title, run);
    grouped(devices, run.serial, run.serial || "未知设备", run);
    grouped(methods, run.method, run.method || "未知方式", run);
    seconds.push(run.durationSec);
  }
  seconds.sort((a, b) => a - b);
  const mid = Math.floor(seconds.length / 2);
  const coverage = new Map<string, { name: string; visited: number; total: number }>();
  let visited = 0;
  for (const card of catalog) {
    const row = coverage.get(card._group) ?? { name: card._group, visited: 0, total: 0 };
    row.total++;
    if (cards.has(card.id)) { row.visited++; visited++; }
    coverage.set(row.name, row);
  }
  const ranked = (map: Map<string, Bucket>) => [...map.values()].sort((a,b) => b.count - a.count || b.ok - a.ok);
  return {
    ...all, daily, hours, heat, durations, cards: ranked(cards), devices: ranked(devices), methods: ranked(methods),
    deviceCount: devices.size - Number(devices.has("")),
    activeDays: daily.filter(row => row.count).length,
    rate: all.count ? Math.round(100 * all.ok / all.count) : null,
    avg: all.count ? Math.round(all.seconds / all.count) : null,
    p90: all.count ? seconds[Math.ceil(all.count * .9) - 1] : null,
    median: !all.count ? null : all.count % 2 ? seconds[mid] : (seconds[mid - 1] + seconds[mid]) / 2,
    catalogCount: catalog.length, visited,
    groups: [...coverage.values()].sort((a,b) => b.total - a.total),
  };
}

export type InsightSummary = ReturnType<typeof summarize>;
export type ChartKind = "trend" | "method" | "success" | "coverage" | "duration" | "fail" | "distribution" | "device" | "hour" | "heat" | "catalog";
