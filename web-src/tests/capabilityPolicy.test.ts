import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";
import {
  capabilityActual,
  firstBlockedRequirement,
  formatRequirementReason,
  isRequirementActive,
  isRequirementBlocked,
} from "../src/lib/capabilityPolicy.ts";
import type { CapabilityRequirement, DeviceCaps } from "../src/types/api.ts";

// actions/oobe.ts 通过 Vite 的 @/ 别名导入 store 与纯求值器。
const sourceRoot = new URL("../src/", import.meta.url);
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("@/")) {
      return nextResolve(new URL(`${specifier.slice(2)}.ts`, sourceRoot).href, context);
    }
    return nextResolve(specifier, context);
  },
});

const { state } = await import("../src/stores/core.ts");
const { oobeBlockLabel, oobeBlockReason, countryBlocksFestivals } = await import("../src/actions/oobe.ts");

function caps(overrides: Partial<DeviceCaps> = {}): DeviceCaps {
  return {
    country: { country: "CN", is_cn: true, is_bd: false, source: "oobe" },
    root: { is_root: true, uid: "uid=0(root)" },
    fans: { is_fans: true, prop: "1" },
    modelInfo: {
      tranos_version: "hios17.1.0", is_17_1: true, has_sim: true, model: "X", device: "X6766-OP",
      note_match: "", is_note: false,
    },
    ...overrides,
  };
}

function req(capability: string, require: CapabilityRequirement["require"], extra: Partial<CapabilityRequirement> = {}): CapabilityRequirement {
  return { capability, require, label: "短文案", reason: "原因 {tranos_version}", ...extra };
}

function scenario(id: string, requirements: CapabilityRequirement[], params?: { key: string; type: "select"; value: string }[]) {
  return { id, requirements, params };
}

test("能力键逐一映射到实时 caps；读不到或未知键不伪造能力", () => {
  const all = caps();
  assert.equal(capabilityActual("tranos_17_1", all), true);
  assert.equal(capabilityActual("sim_present", all), true);
  assert.equal(capabilityActual("root", all), true);
  assert.equal(capabilityActual("oobe_country_cn", all), true);
  assert.equal(capabilityActual("oobe_country_bd", all), false);
  assert.equal(capabilityActual("is_note_series", all), false);
  assert.equal(capabilityActual("fans_rom", all), true);
  assert.equal(capabilityActual("future_capability", all), undefined);
  assert.equal(capabilityActual("root", null), undefined);
  assert.equal(capabilityActual("root", { root: { is_root: null, uid: "" } }), null);
  assert.equal(capabilityActual("oobe_country_bd", { country: { country: "", is_cn: null, source: "" } }), undefined);
});

test("三种判定语义：必须为真、不得为真、不得为假；未知值按语义放行", () => {
  assert.equal(isRequirementBlocked(req("tranos_17_1", "must_be_true"), caps()), false);
  assert.equal(isRequirementBlocked(req("tranos_17_1", "must_be_true"), { modelInfo: { is_17_1: false } }), true);
  assert.equal(isRequirementBlocked(req("tranos_17_1", "must_be_true"), {}), true);
  assert.equal(isRequirementBlocked(req("root", "must_not_be_false"), { root: { is_root: null, uid: "" } }), false);
  assert.equal(isRequirementBlocked(req("root", "must_not_be_false"), { root: { is_root: false, uid: "shell" } }), true);
  assert.equal(isRequirementBlocked(req("is_note_series", "must_not_be_true"), { modelInfo: { is_note: null } }), false);
  assert.equal(isRequirementBlocked(req("is_note_series", "must_not_be_true"), { modelInfo: { is_note: true } }), true);
  assert.equal(isRequirementBlocked(req("future_capability", "must_not_be_false"), caps()), false);
  assert.equal(isRequirementBlocked(req("future_capability", "must_be_true"), caps()), true);
  assert.equal(isRequirementBlocked(req("root", "bogus" as CapabilityRequirement["require"]), caps()), true);
});

test("参数条件 when 只在当前参数等于声明值时生效，缺省值用字符串比较", () => {
  const r = req("root", "must_not_be_false", { when: { param: "mode", equals: "real" } });
  assert.equal(isRequirementActive(r, () => "real"), true);
  assert.equal(isRequirementActive(r, () => "mock"), false);
  assert.equal(isRequirementActive(r, () => undefined), false);
  assert.equal(isRequirementActive(r, () => ""), false);
  const n = { ...r, when: { param: "flag", equals: "1" } };
  assert.equal(isRequirementActive(n, () => 1), true);
  assert.equal(isRequirementActive(req("root", "must_not_be_false"), () => undefined), true);
});

test("按声明顺序返回首个不满足项，跳过条件未激活项", () => {
  const nonRoot = { root: { is_root: false, uid: "shell" } };
  const realRoot = req("root", "must_not_be_false", { label: "真实 root", when: { param: "mode", equals: "real" } });
  const sim = req("sim_present", "must_be_true", { label: "插卡" });
  const list = [realRoot, sim];
  assert.equal(firstBlockedRequirement(list, nonRoot, () => "mock")?.label, "插卡");
  assert.equal(firstBlockedRequirement(list, nonRoot, () => "real")?.label, "真实 root");
  assert.equal(firstBlockedRequirement([sim], caps()), null);
  assert.equal(firstBlockedRequirement(undefined, caps()), null);
});

test("原因模板按设备信息填充，版本未知与空后缀沿用旧文案", () => {
  const version = req("tranos_17_1", "must_be_true", { reason: "此卡仅支持 17.1；当前系统版本 {tranos_version}。" });
  assert.equal(formatRequirementReason(version, caps()), "此卡仅支持 17.1；当前系统版本 hios17.1.0。");
  assert.equal(formatRequirementReason(version, {}), "此卡仅支持 17.1；当前系统版本 未知。");
  const country = req("oobe_country_cn", "must_not_be_false", { reason: "原因{country_suffix}。" });
  assert.equal(formatRequirementReason(country, { country: { country: "IN", is_cn: false, source: "oobe" } }), "原因（当前 IN）。");
  assert.equal(formatRequirementReason(country, { country: { country: "", is_cn: false, source: "" } }), "原因。");
  const note = req("is_note_series", "must_not_be_true", { reason: "原因{note_suffix}。" });
  assert.equal(formatRequirementReason(note, { modelInfo: { note_match: "X6766", is_note: true, model: "X", device: "D" } }), "原因（X6766）。");
  assert.equal(formatRequirementReason(note, { modelInfo: { note_match: "", is_note: true, model: "X", device: "D" } }), "原因。");
  const fans = req("fans_rom", "must_not_be_false", { reason: "原因{prop_suffix}。" });
  assert.equal(formatRequirementReason(fans, { fans: { is_fans: false, prop: "0" } }), "原因（persist.sys.fans.support=0）。");
  assert.equal(formatRequirementReason(fans, { fans: { is_fans: false, prop: "" } }), "原因。");
});

test("oobe 门禁完全由下发的 requirements 驱动：任意新场景无需改前端集合", () => {
  const custom = scenario("brand_new_card", [
    req("tranos_17_1", "must_be_true", { label: "仅支持 17.1", reason: "需 17.1" }),
    req("sim_present", "must_be_true", { label: "请插入 SIM 卡", reason: "要插卡" }),
  ]);
  const oldModel = caps({ modelInfo: { tranos_version: "hios17.0", is_17_1: false, has_sim: false, model: "X", device: "D", note_match: "", is_note: false } });
  assert.equal(oobeBlockReason(custom, oldModel), "需 17.1");
  assert.equal(oobeBlockLabel(custom, oldModel), "仅支持 17.1");
  const noSim = caps({ modelInfo: { tranos_version: "hios17.1", is_17_1: true, has_sim: false, model: "X", device: "D", note_match: "", is_note: false } });
  assert.equal(oobeBlockReason(custom, noSim), "要插卡");
  assert.equal(oobeBlockLabel(custom, noSim), "请插入 SIM 卡");
  assert.equal(oobeBlockReason(custom, caps()), null);
  assert.equal(oobeBlockLabel(custom, caps()), "");

  // 旧 id 若没有收到后端声明就不再被前端硬编码拦截（防止双真相源）。
  const undeclared = scenario("festival_xinnian", []);
  assert.equal(oobeBlockReason(undeclared, { country: { country: "IN", is_cn: false, source: "oobe" } }), null);
  assert.equal(oobeBlockReason(null, caps()), null);
  assert.equal(oobeBlockLabel(undefined, caps()), "");
});

test("oobe 参数优先级：显式参数 > 当前选中场景编辑值 > 场景声明默认值", () => {
  const realRoot = req("root", "must_not_be_false", { label: "真实触发需要 root", reason: "未 root", when: { param: "mode", equals: "real" } });
  const card = scenario("power_outage_warning", [realRoot], [{ key: "mode", type: "select", value: "real" }]);
  const nonRoot = caps({ root: { is_root: false, uid: "shell" } });

  // 未选中该场景时用注册默认值 real => 拦；显式传 mock => 放行。
  assert.equal(oobeBlockLabel(card, nonRoot), "真实触发需要 root");
  assert.equal(oobeBlockReason(card, nonRoot, { mode: "mock" }), null);
  assert.equal(oobeBlockReason(card, nonRoot, { mode: "real" }), "未 root");

  const snaps = { selected: state.selected, params: state.params };
  try {
    state.selected = card as never;
    state.params = { mode: "mock" };
    assert.equal(oobeBlockReason(card, nonRoot), null);
    assert.equal(oobeBlockReason(card, nonRoot, { mode: "real" }), "未 root");
    state.params = { mode: "real" };
    assert.equal(oobeBlockLabel(card, nonRoot), "真实触发需要 root");
    // 别的场景正在被选中时，不借用当前编辑值。
    state.selected = scenario("other_card", []) as never;
    state.params = { mode: "mock" };
    assert.equal(oobeBlockLabel(card, nonRoot), "真实触发需要 root");
  } finally {
    state.selected = snaps.selected;
    state.params = snaps.params;
  }
});

test("oobe 缺省 caps 读取当前设备快照，显式 caps 不被单例覆盖", () => {
  const snaps = { country: state.country, modelInfo: state.modelInfo, root: state.root, fans: state.fans };
  try {
    state.country = { country: "IN", is_cn: false, is_bd: false, source: "oobe" };
    state.modelInfo = { tranos_version: "hios17.1", is_17_1: true, has_sim: true, model: "X", device: "D", note_match: "", is_note: false };
    state.root = { is_root: false, uid: "shell" };
    state.fans = { is_fans: false, prop: "0" };
    const cn = scenario("festival_xinnian", [req("oobe_country_cn", "must_not_be_false", { label: "OOBE 未选择中国", reason: "需中国{country_suffix}" })]);
    assert.equal(oobeBlockReason(cn), "需中国（当前 IN）");
    assert.equal(oobeBlockReason(cn, caps()), null);
    assert.equal(countryBlocksFestivals(), true);
  } finally {
    state.country = snaps.country;
    state.modelInfo = snaps.modelInfo;
    state.root = snaps.root;
    state.fans = snaps.fans;
  }
});
