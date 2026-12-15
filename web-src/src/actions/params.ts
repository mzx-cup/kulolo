import { state } from "@/stores/core";
import type { ScenarioParam } from "@/types/api";

/** 参数表单的状态与提交体构造。
 *
 *  约定：state.params 里 time 型存两个字段 `<key>.h` / `<key>.m`，
 *  其余类型存字符串。提交给后端时再按后端认的形状拼：
 *  time 型要拆成 hour / minute（后端 _allowed_params 就是这么拆的）。 */

/** 从参数浮层（.params-pop）里拿掉、改在卡片上直接呈现的几个 key。
 *
 *  为什么要有这份名单：触发语言（locale）和「第几次触发」（trigger_no）是
 *  **每次运行都要看一眼**的两项，藏在浮层里意味着「点开面板 → 改一次 → 关掉」
 *  的三步操作。现在它们贴在收藏按钮上下（上：第几次触发，下：将以「中文」的
 *  方式触发），浮层只留真正需要键盘输入的那些。
 *  提交体不受影响：collectParams 遍历的是完整 params，这两个 key 照样进 body。 */
export const INLINE_PARAM_KEYS = ["trigger_no", "locale"] as const;

export function usesTrainQuota(id: string | undefined, mode?: string | number): boolean {
  const defaultMode = id === "train_first_show" ? "real" : "mock";
  return ["train_first_show", "train_gate", "train_gate_change"].includes(id ?? "")
    && ["real", "sms"].includes(String(mode || defaultMode).trim().toLowerCase());
}

/** 这个参数是否已经被搬到卡片上、不该再出现在浮层里。
 *
 *  两个来源：① 上面那份固定名单（触发语言 / 第几次触发）；
 *  ② 参数自己带了 `inline: true` —— 后端按卡片逐个声明，比如省存储卡的
 *  「存储档位」（那张卡没有有意义的触发次数，档位才是要先选的一项）。
 *  传参数对象才能看到 ②，传字符串只按名单判。 */
export function isInlineParam(p: { key: string; inline?: boolean } | string): boolean {
  const key = typeof p === "string" ? p : p.key;
  if (typeof p !== "string" && p.inline === true) return true;
  return (INLINE_PARAM_KEYS as readonly string[]).includes(key);
}

/** 手填航班专属字段：自动查询用不到，手填模式才露出来。
 *  导出给参数浮层，把它收进「手填行程」分组（默认收起，不然一屏全是三字码）。 */
export const MANUAL_FLIGHT_KEYS = ["depart_hour", "depart_minute", "arrive_hour", "arrive_minute",
  "from_city", "from_code", "from_terminal", "to_city", "to_code", "to_terminal",
  "checkin_table", "baggage_no"];
const FLIGHT_TRIPS = ["flight_reminder", "flight_delay", "transfer_ride", "airport_security", "baggage_carousel"];
const TRIP_LOOKUP_KEYS = ["dep_city", "arr_city", "travel_date", "flight_source", "flight_no",
  "train_no", "train_station", "changed_train_no", ...MANUAL_FLIGHT_KEYS];

export function isVisibleParam(key: string): boolean {
  const id = state.selected?.id ?? "";
  const flight = FLIGHT_TRIPS.includes(id);
  if (!flight && !id.startsWith("train_")) return true;
  if (["new_gate", "sms_writer"].includes(key)) return false;
  if (state.params.mode === "mock" && TRIP_LOOKUP_KEYS.includes(key)) return false;
  if (!flight) return true;
  const manual = state.params.flight_source === "manual";
  if (manual && ["dep_city", "arr_city"].includes(key)) return false;
  return manual || !MANUAL_FLIGHT_KEYS.includes(key);
}

/** 场景切换时把参数重置成默认值 */
export function defaultParams(params: ScenarioParam[]): Record<string, string> {
  const next: Record<string, string> = {};
  for (const p of params) {
    if (p.type === "time") {
      next[`${p.key}.h`] = String(p.h ?? 9);
      next[`${p.key}.m`] = String(p.m ?? 30);
    } else if (p.type === "number") {
      next[p.key] = String(p.value ?? "");
    } else if (p.type === "select") {
      next[p.key] = String(p.value ?? p.options?.[0]?.v ?? "");
    } else {
      next[p.key] = String(p.value ?? "");
    }
  }
  return next;
}

export function resetParams(): void {
  state.params = defaultParams(state.selected?.params ?? []);
}

/** 单个字段变化 */
export function setParam(key: string, value: string): void {
  state.params[key] = value;
}

/** 拼提交体。空值不提交（后端会用自己的默认值），number 型转成数字。 */
export function collectParams(params: ScenarioParam[] = state.selected?.params ?? [], values = state.params): Record<string, string | number> {
  const body: Record<string, string | number> = {};
  for (const p of params) {
    if (p.type === "time") {
      const h = values[`${p.key}.h`];
      const m = values[`${p.key}.m`];
      if (h !== undefined) body.hour = Number(h);
      if (m !== undefined) body.minute = Number(m);
    } else {
      const raw = (values[p.key] ?? "").trim();
      if (raw !== "") body[p.key] = p.type === "number" ? Number(raw) : raw;
    }
  }
  return body;
}

/** 规格行取值：带 `from` 的实时读参数值，否则用静态 `v`。
 *
 *  为什么需要 `sc` 参数：舞台会同时渲染中央卡和左右侧卡，**非选中卡**的
 *  参数不在 `state.params` 里（那是选中卡的编辑态）。所以要按「这张卡自己的
 *  参数定义 + 它自己的默认值」来算，而不是一律读 state.selected。
 *
 *  以前舞台直接写 `sp.v ?? "—"`，导致所有 `from` 型规格行（等待时间、目标
 *  日期这种跟着参数变的）都显示成一个下划线 —— 就是这个原因。
 */
export function specValue(
  sp: { k: string; v?: string | number; from?: string; prefix?: string; suffix?: string },
  sc?: { id?: string; params?: ScenarioParam[] },
): string {
  if (sp.from) {
    const key = sp.from;
    const param = sc?.params?.find((p) => p.key === key);
    /* 只有「这张卡就是当前选中卡」时，才用编辑中的 state.params；
       其它卡一律用它自己的默认值，避免把选中卡的参数张冠李戴。 */
    const isSelected = !sc?.id || sc.id === state.selected?.id;
    let raw: string | undefined;
    if (param?.type === "time") {
      const h = (isSelected ? state.params[`${key}.h`] : undefined)
        ?? String(param.h ?? 9);
      const m = (isSelected ? state.params[`${key}.m`] : undefined)
        ?? String(param.m ?? 30);
      raw = `${h.padStart(2, "0")}:${m.padStart(2, "0")}`;
    } else if (isSelected) {
      raw = state.params[key];
    }
    if (raw === undefined && param) raw = String(param.value ?? "");
    /* select 型：raw 是选项的提交值（"1" / "auto" / "0"），直接显示就成了
       裸枚举 —— 卡片规格行会写「第几次：1」而不是「第几次：第 1 次（当天）」。
       这里映射回选项文案；映射不到（选项被后端改了名字）就退回原值。 */
    if (raw !== undefined && param?.type === "select") {
      const hit = param.options?.find((o) => String(o.v) === raw);
      if (hit?.t) raw = hit.t;
    }
    if (!raw && sp.v !== undefined) raw = String(sp.v);
    return `${sp.prefix ?? ""}${raw ?? ""}${sp.suffix ?? ""}`;
  }
  return sp.v === undefined || sp.v === null ? "" : String(sp.v);
}
