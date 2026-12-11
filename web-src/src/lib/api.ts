import type {
  CardShot,
  EventsResponse,
  RunRequestBody,
  ScenariosResponse,
  StatusResponse,
  UpdateCheckResponse,
  UpdateStatusResponse,
  VersionResponse,
} from "@/types/api";

/** 所有请求都走这里：统一错误语义，调用方只需要判断返回值。 */

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit, showServerError = false): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    const body = showServerError ? await res.json().catch(() => null) : null;
    const message = typeof body?.error === "string" ? body.error : `${path} 返回 ${res.status}`;
    throw new ApiError(message, res.status);
  }
  return (await res.json()) as T;
}

/** 带超时的请求：到点就 abort，当成一次失败交给上层重试/降级。
 *
 *  为什么状态轮询需要它：后端每台设备要做若干次 adb shell，设备半死时
 *  （拔线瞬间、授权弹窗挂着）一条命令能卡很久。fetch 自己不设超时，于是
 *  页面会一直停在「正在重新检测设备…」，既不成功也不报错。 */
async function requestTimeout<T>(path: string, timeoutMs: number): Promise<T> {
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(path, { signal: ctl.signal });
    if (!res.ok) throw new ApiError(path + " 返回 " + res.status, res.status);
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
  }
}

/** GET 请求专用：自动重试 + 指数退避。POST 不重试（避免重复触发场景）。
 *
 *  timeoutMs > 0 时每次尝试都带上限（见 requestTimeout）。 */
async function requestRetry<T>(
  path: string,
  maxRetries = 2,
  baseDelayMs = 800,
  timeoutMs = 0,
): Promise<T> {
  let lastErr: unknown;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return timeoutMs > 0 ? await requestTimeout<T>(path, timeoutMs) : await request<T>(path);
    } catch (err) {
      lastErr = err;
      /* 4xx 是请求本身有问题，重试也没用 */
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) throw err;
      if (attempt < maxRetries) {
        await new Promise((r) => setTimeout(r, baseDelayMs * Math.pow(2, attempt)));
      }
    }
  }
  throw lastErr;
}

/** 只有带了串号才发 body，避免后端把空串当成「点名一台叫 "" 的设备」 */
function serialBody(serial?: string): { serial: string } | undefined {
  return serial ? { serial } : undefined;
}

function postJSON<T>(path: string, body?: unknown, showServerError = false): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }, showServerError);
}

export const api = {
  runHistory: () => request<{ records: import("@/stores/core").RunHistoryItem[] }>("/api/run-history", { cache: "no-store" }),
  migrateRunHistory: (records: import("@/stores/core").RunHistoryItem[]) => postJSON<{ records: import("@/stores/core").RunHistoryItem[] }>("/api/run-history", { records }),
  scenarios: () => requestRetry<ScenariosResponse>("/api/scenarios"),

  /* 状态轮询给 8 秒上限（后端单条 getprop 也是 8 秒兜底）：设备半死时宁可
     让这一轮算失败、下一轮再试，也别让页面干等下去。 */
  status: () => requestRetry<StatusResponse>("/api/status", 1, 800, 8000),

  /* 下面这些带 serial 参数的方法：不传就是「当前视图设备」（后端自己回落），
   *  传了就是点名那台——多机并发时浮层里每条操作都点名，避免串台。 */

  events: (after: number, serial?: string) =>
    requestRetry<EventsResponse>(
      `/api/events?after=${after}` + (serial ? `&serial=${encodeURIComponent(serial)}` : ""),
    ),

  run: (id: string, body: RunRequestBody) =>
    postJSON<{ error?: string; serial?: string }>(
      `/api/scenario/${encodeURIComponent(id)}`,
      body,
      true,
    ),

  confirm: (ok: boolean, serial?: string) =>
    postJSON<{ error?: string }>("/api/scenario/confirm", serial ? { ok, serial } : { ok }),

  ask: (ok: boolean, serial?: string) =>
    postJSON<{ error?: string }>("/api/scenario/ask", serial ? { ok, serial } : { ok }),

  pause: (serial?: string) => postJSON<{ error?: string }>("/api/scenario/pause", serialBody(serial)),

  resume: (serial?: string) =>
    postJSON<{ error?: string }>("/api/scenario/resume", serialBody(serial)),

  stop: (serial?: string) => postJSON<{ error?: string }>("/api/scenario/stop", serialBody(serial)),

  pickDevice: (serial: string) => postJSON<{ error?: string }>("/api/device", { serial }),

  /** 把设备「自动设置日期和时间 / 自动设置时区」开关恢复成开。
   *
   *  后端所有走 fast_clock 的卡都会先把 auto_time 置 0、把设备时间跳到某个
   *  假日期，之后不恢复；停电卡还会把 auto_time_zone 也关掉。跑完重要日卡再跑
   *  航班/火车/节日这种按真实日期算窗口的卡就会全部落在错日期上（不报错，只是
   *  不出卡），所以要给一个手动恢复入口。 */
  restoreTime: (serial?: string) =>
    postJSON<{
      error?: string;
      ok?: boolean;
      before?: string;
      after?: string;
      clock?: string;
      time_zone_before?: string;
      time_zone_after?: string;
    }>("/api/device/restore-time", serialBody(serial)),

  /** 把设备系统语言恢复成中文（后端会真的调 cmd locale set-device-locale）。
   *
   *  前端「触发语言」选英语/阿拉伯语时，后端会把整台手机的语言切过去；跑完
   *  后端会在 finally 里自动还原一次，但被看门狗掐掉 / 手工 adb 切过之后就
   *  需要这个手动入口。语言不还原，所有按中文认卡的场景都会认不出卡
   *  （card_probe 是纯子串匹配），而界面上完全看不出原因。 */
  restoreLocale: (serial?: string, target?: string) =>
    postJSON<{
      error?: string;
      ok?: boolean;
      before?: string;
      target?: string;
      after?: string;
    }>("/api/device/restore-locale", { ...serialBody(serial), ...(target ? { target } : {}) }),

  scrcpy: () => postJSON<{ error?: string }>("/api/scrcpy"),

  /** 截图返回的是二进制，这里单独给一个不解析 JSON 的入口；
   *  支持 AbortSignal，手动刷新超时就取消，避免按钮一直转圈。 */
  screenshot: (signal?: AbortSignal, serial?: string): Promise<Response> =>
    fetch(
      serial ? `/api/screenshot?serial=${encodeURIComponent(serial)}` : "/api/screenshot",
      signal ? { signal } : undefined,
    ),

  /** ── 版本 / 更新（安装版） ──────────────────────────────────
   *  check 会去读共享盘或 HTTP 清单，网络慢时几秒才回，所以不重试、不轮询，
   *  只在用户点「检查更新」时调一次。status 是自己进程里的内存快照，很快。 */

  version: () => request<VersionResponse>("/api/version", { cache: "no-store" }),

  updateCheck: (source: "github" | "share" = "github") =>
    request<UpdateCheckResponse>(`/api/update/check?source=${source}`, { cache: "no-store" }),

  updateStatus: () => request<UpdateStatusResponse>("/api/update/status", { cache: "no-store" }),

  updateDownload: (source: "github" | "share" = "github") =>
    postJSON<{ ok?: boolean; started?: boolean; error?: string }>("/api/update/download", { source }),
  updatePrepare: () => postJSON<{ ok?: boolean; started?: boolean; error?: string }>("/api/update/prepare", {}),
  updateRestart: () => postJSON<{ ok?: boolean; started?: boolean; error?: string }>("/api/update/restart", {}),

  /** 开始更新：后端立刻返回 started，进度靠 updateStatus 轮询。
   *  restart 默认 true —— 更新完自动重启到新版本。 */
  updateApply: (restart = true) =>
    postJSON<{ ok?: boolean; started?: boolean; error?: string }>("/api/update/apply", { restart }),

  /** 卡片库索引：scenario id → 实拍图记录。
   *  图本身是 /api/cards/<id>.png，见 lib/cardArt.ts 的 shotUrl()。 */
  cards: () =>
    requestRetry<{
      cards: Record<string, CardShot>;
      /* 按设备分组的卡片：serial → (scenario id → 记录)，多机浮层里的缩略图用它 */
      bySerial?: Record<string, Record<string, CardShot>>;
    }>("/api/cards"),
};
