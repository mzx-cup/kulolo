/** 零碎格式化：以前散在 app.js 顶部的 pad2 / nowText / shortSerial，
 *  以及底部那段「按参数猜总时长」的估算逻辑。 */

export const pad2 = (n: number): string => String(n).padStart(2, "0");

export function nowText(): string {
  const d = new Date();
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

/** 设备序列号太长，只留后 8 位 */
export const shortSerial = (s: string): string => (s.length > 12 ? "…" + s.slice(-8) : s);


/** 设备显示名的统一算法（顶栏胶囊、设备胶囊、多机浮层共用）。
 *
 *  label 是后端算好的唯一名：它已排除 ro.product.model 这类占位名（传音机上
 *  是 XYZ），同机型多台时自带串号尾段。老后端不给 label 时按同一套规则在本地
 *  兜一层 —— 否则同一个型号插两台，两个胶囊/两行浮层长得一模一样，看着像
 *  「设备识别不到」。 */
export function deviceDisplayName(
  label: string | undefined,
  model: string | undefined,
  serial: string | undefined,
  siblings?: { serial: string; model?: string }[],
): string {
  const explicit = (label || "").trim();
  if (explicit) return explicit;
  const name = (model || "").trim();
  if (!name) return serial ? shortSerial(serial) : "Android";
  if (!serial) return name;
  const dup = (siblings || []).some((x) => x.serial !== serial && (x.model || "").trim() === name);
  return dup ? name + " · " + serial.slice(-4) : name;
}

export const escapeRegExp = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** 进度条按「已用时间 / 预估总时长」平滑推进；长等待（warmup / wait_sec）
 *  会计入预估，所以 10 分钟预热不会几秒就冲到 100%。 */
export function estimateRunSeconds(
  scenario: { id?: string; freq?: { unit: string; step: number; max: number; label: string } } | null,
  params: Record<string, string | number>,
): number {
  let sec = 30;
  const wait = Number(params.wait_sec);
  if (Number.isFinite(wait)) sec += Math.max(0, wait);
  const warm = Number(params.warmup_min);
  if (Number.isFinite(warm)) sec += Math.max(0, warm) * 60;
  // 跨国/跨城定位法要在两个城市各亮屏 N 分钟
  const each = Number(params.wait_min);
  if (Number.isFinite(each) && each > 0) sec += each * 60 * 2;
  const id = scenario?.id ?? "";
  if (/anniversary/.test(id)) sec += 60;
  if (/^festival_/.test(id)) sec += 15;
  if (/^(greeting|birthday|anniversary|important_day|show_day)/.test(id)) {
    sec += 45; // 首次 seed 可能走一次日历 UI；fast 路径会提前结束，影响不大
  }
  // 后端会自动重试：没出卡时最多再跑 freq.max - 1 轮（每轮都是完整一次
  // 触发 + 顺延 + 清桌面）。不把这段算进去，进度条会在第 1 轮失败时就冲到
  // 100% 然后卡着不动，用户以为程序死了。
  const freq = scenario?.freq;
  const autoRetry = String(params.auto_retry ?? "1") !== "0";
  if (freq && autoRetry && Number(freq.max) > 1) {
    sec *= Math.max(1, Number(freq.max));
  }
  return Math.max(25, sec);
}

/** 这些场景没触发时值得「把日期挪一个月再试」，其余直接判失败 */
export const RETRYABLE = new Set([
  "greeting",
  "birthday",
  "anniversary",
  "anniversary_greeting",
  "exam",
  "exam_greeting",
  "show_day",
  "important_day",
]);
