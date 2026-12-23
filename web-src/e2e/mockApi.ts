import type { Page, Route } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

/** Synthetic devices/events only. The serial is deliberately not a real phone. */
export const SERIAL = "E2E-FAKE-SERIAL";
export const DIAGNOSTIC_ID = "0123456789abcdef";
const SHOT = readFileSync(fileURLToPath(new URL("../public/cards/anti_peek_notice.png", import.meta.url)));

export interface HistoryFixture {
  key: string; scenarioId: string; title: string; group: string; method: string;
  ok: boolean; ts: number; durationSec: number; serial: string; diagnosticId?: string;
}

const scenarios = [
  {
    id: "greeting", title: "早安问候", tag: "问候", group: "重要日", desc: "E2E 合成场景：触发并收尾。",
    params: [{ key: "wait_sec", type: "number", label: "等待时长", value: 60, min: 5, max: 120, unit: "秒" }],
    specs: [{ k: "预计", v: "1 分钟" }], requirements: [],
  },
  {
    id: "anniversary", title: "纪念日提醒", tag: "纪念日", group: "重要日", desc: "E2E 第二张卡。",
    params: [], specs: [], requirements: [],
  },
  {
    id: "exam", title: "考试提醒", tag: "考试", group: "重要日", desc: "E2E 第三张卡。",
    params: [], specs: [], requirements: [],
  },
];

export interface MockApi {
  calls: string[]; unexpected: string[]; started: boolean; eventsPolls: number;
  lastRunBody: Record<string, unknown> | null; diagnosticRequests: string[]; history: HistoryFixture[];
}

export async function mockApi(page: Page, options: { history?: HistoryFixture[] } = {}): Promise<MockApi> {
  const api: MockApi = {
    calls: [], unexpected: [], started: false, eventsPolls: 0, lastRunBody: null,
    diagnosticRequests: [], history: options.history ?? [],
  };
  const snapshot = () => {
    if (!api.started) {
      return { running: false, paused: false, result: null, error: null, scenario: null, serial: SERIAL, started_at: null, finished_at: null };
    }
    const finished = api.eventsPolls >= 2;
    return {
      running: !finished, paused: false,
      result: finished ? { confirmed_ok: true, ok: true, summary: "E2E 模拟完成", steps: 1 } : null,
      error: null, scenario: "greeting", serial: SERIAL,
      started_at: 1000, finished_at: finished ? 1030 : null,
    };
  };
  const status = () => {
    const run = snapshot();
    const caps = {
      country: { country: "CN", is_cn: true, is_bd: false, source: "oobe" },
      root: { is_root: true, uid: "uid=0(root)" },
      fans: { is_fans: true, prop: "1" },
      modelInfo: { tranos_version: "hios17.1.0", is_17_1: true, has_sim: true, model: "E2E Phone", device: "E2E-001", note_match: "", is_note: false, props: {} },
    };
    return {
      connected: true, serial: SERIAL, selected: SERIAL, model: "E2E Phone", label: "E2E Phone",
      width: 1080, height: 2400, keyguard: false, battery: 88, battery_status: "discharging", android: "Android 17",
      scrcpy: "", devices: [{ serial: SERIAL, state: "device", model: "E2E Phone", label: "E2E Phone" }],
      targets: { [SERIAL]: "device" }, cards: {}, cardsBySerial: {},
      run, runs: { [SERIAL]: run }, running: run.running ? [SERIAL] : [], caps: { [SERIAL]: caps }, ...caps,
    };
  };
  const events = () => {
    if (!api.started) return [];
    const base = [
      { id: 1, t: "step", no: 1, state: "start", title: "准备设备", serial: SERIAL, ts: 1001 },
      { id: 2, t: "state", action: "track", key: "screen_timeout", title: "屏幕常亮", policy: "restore", status: "pending", detail: "", serial: SERIAL, ts: 1002 },
      { id: 3, t: "step", no: 1, state: "ok", title: "准备设备", detail: "已就绪", ms: 12, serial: SERIAL, ts: 1003 },
    ];
    if (api.eventsPolls < 2) return base;
    return [...base,
      { id: 4, t: "state", action: "restore", key: "screen_timeout", title: "屏幕常亮", policy: "restore", status: "restored", detail: "", ok: true, serial: SERIAL, ts: 1020 },
      { id: 5, t: "done", serial: SERIAL, ts: 1030 },
    ];
  };
  const json = (route: Route, body: unknown, statusCode = 200) =>
    route.fulfill({ status: statusCode, contentType: "application/json; charset=utf-8", body: JSON.stringify(body) });

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const key = `${request.method()} ${path}`;
    api.calls.push(key);
    if (path === "/api/status") return json(route, status());
    if (path === "/api/scenarios") return json(route, { scenarios });
    if (path === "/api/version") return json(route, { version: "1.7.12", runtime_version: "1.7.12", frozen: false, install_root: "E2E mock" });
    if (path === "/api/update/status") return json(route, { state: "idle", detail: "", done: 0, total: 0, bytes_done: 0, bytes_total: 0, target: "" });
    if (path === "/api/update/check") return json(route, { ok: true, configured: false, current: "1.7.12", message: "E2E mock" });
    if (path === "/api/run-history") return json(route, { records: api.history });
    if (path === "/api/cards") return json(route, { cards: {}, bySerial: {} });
    if (path === "/api/screenshot" || path.startsWith("/api/cards/")) {
      return route.fulfill({ status: 200, contentType: "image/png", body: SHOT });
    }
    if (path === "/api/events") {
      if (api.started) api.eventsPolls += 1;
      const run = snapshot();
      return json(route, { events: events(), run, runs: { [SERIAL]: run } });
    }
    if (path === "/api/scenario/greeting" && request.method() === "POST") {
      api.lastRunBody = request.postDataJSON() as Record<string, unknown>;
      api.started = true;
      return json(route, { started: true, scenario: "greeting", params: {}, serial: SERIAL });
    }
    if (path.startsWith("/api/diagnostics/") && request.method() === "GET") {
      api.diagnosticRequests.push(path);
      return route.fulfill({ status: 200, contentType: "application/zip", body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
    }
    api.unexpected.push(key);
    return json(route, { error: `unmocked ${key}` }, 404);
  });
  return api;
}
