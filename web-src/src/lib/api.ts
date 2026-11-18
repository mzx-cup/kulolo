import type {
  CardShot,
  EventsResponse,
  RunRequestBody,
  ScenariosResponse,
  StatusResponse,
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) throw new ApiError(`${path} 返回 ${res.status}`, res.status);
  return (await res.json()) as T;
}

/** GET 请求专用：自动重试 + 指数退避。POST 不重试（避免重复触发场景）。 */
async function requestRetry<T>(path: string, maxRetries = 2, baseDelayMs = 800): Promise<T> {
  let lastErr: unknown;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return await request<T>(path);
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

function postJSON<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const api = {
  scenarios: () => requestRetry<ScenariosResponse>("/api/scenarios"),

  status: () => requestRetry<StatusResponse>("/api/status"),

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

  scrcpy: () => postJSON<{ error?: string }>("/api/scrcpy"),

  /** 截图返回的是二进制，这里单独给一个不解析 JSON 的入口；
   *  支持 AbortSignal，手动刷新超时就取消，避免按钮一直转圈。 */
  screenshot: (signal?: AbortSignal, serial?: string): Promise<Response> =>
    fetch(
      serial ? `/api/screenshot?serial=${encodeURIComponent(serial)}` : "/api/screenshot",
      signal ? { signal } : undefined,
    ),

  /** 卡片库索引：scenario id → 实拍图记录。
   *  图本身是 /api/cards/<id>.png，见 lib/cardArt.ts 的 shotUrl()。 */
  cards: () =>
    requestRetry<{
      cards: Record<string, CardShot>;
      /* 按设备分组的卡片：serial → (scenario id → 记录)，多机浮层里的缩略图用它 */
      bySerial?: Record<string, Record<string, CardShot>>;
    }>("/api/cards"),
};
