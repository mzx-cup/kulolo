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

  events: (after: number) => requestRetry<EventsResponse>(`/api/events?after=${after}`),

  run: (id: string, body: RunRequestBody) =>
    postJSON<{ error?: string }>(`/api/scenario/${encodeURIComponent(id)}`, body),

  confirm: (ok: boolean) => postJSON<{ error?: string }>("/api/scenario/confirm", { ok }),

  ask: (ok: boolean) => postJSON<{ error?: string }>("/api/scenario/ask", { ok }),

  pause: () => postJSON<{ error?: string }>("/api/scenario/pause"),

  resume: () => postJSON<{ error?: string }>("/api/scenario/resume"),

  stop: () => postJSON<{ error?: string }>("/api/scenario/stop"),

  pickDevice: (serial: string) => postJSON<{ error?: string }>("/api/device", { serial }),

  scrcpy: () => postJSON<{ error?: string }>("/api/scrcpy"),

  /** 截图返回的是二进制，这里单独给一个不解析 JSON 的入口；
   *  支持 AbortSignal，手动刷新超时就取消，避免按钮一直转圈。 */
  screenshot: (signal?: AbortSignal): Promise<Response> =>
    fetch("/api/screenshot", signal ? { signal } : undefined),

  /** 卡片库索引：scenario id → 实拍图记录。
   *  图本身是 /api/cards/<id>.png，见 lib/cardArt.ts 的 shotUrl()。 */
  cards: () => requestRetry<{ cards: Record<string, CardShot> }>("/api/cards"),
};
