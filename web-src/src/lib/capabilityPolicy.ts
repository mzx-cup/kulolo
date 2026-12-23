import type { CapabilityRequirement, DeviceCaps, Scenario } from "@/types/api";

/** 仅支持 scenarios 声明中可序列化的字段：测试可以直接传普通对象。 */
export type RequirementScenario = Pick<Scenario, "id" | "requirements" | "params">;
export type RequirementParamReader = (key: string) => string | number | undefined;

/** 把声明式 capability 键映射到 /api/status 的实时能力字段。
 *  读不到/未知一律返回 undefined，由 require 语义决定是否放行。 */
export function capabilityActual(capability: string, caps?: DeviceCaps | null): boolean | null | undefined {
  switch (capability) {
    case "tranos_17_1": return caps?.modelInfo?.is_17_1;
    case "sim_present": return caps?.modelInfo?.has_sim;
    case "root": return caps?.root?.is_root;
    case "oobe_country_cn": return caps?.country?.is_cn;
    case "oobe_country_bd": return caps?.country?.is_bd;
    case "is_note_series": return caps?.modelInfo?.is_note;
    case "fans_rom": return caps?.fans?.is_fans;
    default: return undefined;
  }
}

/** 判定语义，未知语义 fail-closed（宁可不放行也不误放行）。 */
export function isRequirementBlocked(req: CapabilityRequirement, caps?: DeviceCaps | null): boolean {
  const actual = capabilityActual(req.capability, caps);
  switch (req.require) {
    case "must_be_true": return actual !== true;
    case "must_not_be_true": return actual === true;
    case "must_not_be_false": return actual === false;
    default: return true;
  }
}

/** 参数条件：未声明 when 恒生效；否则实时读取参数（编辑值优先于声明值）。 */
export function isRequirementActive(req: CapabilityRequirement, readParam: RequirementParamReader): boolean {
  if (!req.when) return true;
  return String(readParam(req.when.param) ?? "") === req.when.equals;
}

export function firstBlockedRequirement(
  requirements: CapabilityRequirement[] | undefined,
  caps?: DeviceCaps | null,
  readParam: RequirementParamReader = () => undefined,
): CapabilityRequirement | null {
  for (const req of requirements ?? []) {
    if (isRequirementActive(req, readParam) && isRequirementBlocked(req, caps)) return req;
  }
  return null;
}

/** 填充原因模板里的设备信息占位符；未知信息用与旧文案一致的写法。 */
export function formatRequirementReason(req: CapabilityRequirement, caps?: DeviceCaps | null): string {
  const mi = caps?.modelInfo;
  const cn = caps?.country;
  const fa = caps?.fans;
  const values: Record<string, string> = {
    tranos_version: mi?.tranos_version || "未知",
    country_suffix: cn?.country ? `（当前 ${cn.country}）` : "",
    note_suffix: mi?.note_match ? `（${mi.note_match}）` : "",
    prop_suffix: fa?.prop ? `（persist.sys.fans.support=${fa.prop}）` : "",
  };
  return req.reason.replace(/\{(\w+)\}/g, (token, key: string) => values[key] ?? token);
}
