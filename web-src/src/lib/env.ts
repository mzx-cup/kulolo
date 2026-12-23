/** 场景卡片运行所在的云环境：后端下发 `env` 字段。
 *
 *  - prod   → 正式环境：走真实链路 / mock 直投，不切云环境（出行场景会先切并确认正式云）
 *  - test   → 测试环境：场景自己会切到测试云再跑
 *
 * 只做「小字标注」，不带任何开关或行为。 */
export type ScenarioEnv = "prod" | "test";

export function cardLabel(card: { id: string; env?: string; freq?: unknown }): string {
  const limit = card.id === "theme_recommend_171" ? "每天 1 次" : card.freq ? "有频控" : "";
  return [envLabel(card.env), limit].filter(Boolean).join(" · ");
}

export const ENV_LABEL: Record<ScenarioEnv, string> = {
  prod: "正式环境",
  test: "测试环境",
};

/** 传入后端下发的 env 值，返回给人看的小字；未知/缺失返回空串。 */
export function envLabel(env?: string | null): string {
  if (!env) return "";
  return (ENV_LABEL as Record<string, string>)[env] ?? "";
}
