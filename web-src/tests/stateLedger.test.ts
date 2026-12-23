import test from "node:test";
import assert from "node:assert/strict";
import { applyDeviceState, stateEventText, stateStatusText } from "../src/lib/stateLedger.ts";
import type { DeviceStateItem, StateEvent } from "../src/types/api.ts";

function ev(patch: Partial<StateEvent>): StateEvent {
  return { t: "state", no: 1, action: "track", key: "battery", title: "模拟电量读数", policy: "restore", status: "pending", ...patch } as StateEvent;
}

test("track 追加条目、keep 原地更新并展示保留理由", () => {
  const items: DeviceStateItem[] = [];
  applyDeviceState(items, ev({}));
  applyDeviceState(items, ev({ action: "track", key: "low_power", title: "保持非省电模式", policy: "keep", status: "kept", detail: "跑完保持关闭省电模式" }));
  assert.deepEqual(items, [
    { key: "battery", title: "模拟电量读数", policy: "restore", status: "pending", detail: "" },
    { key: "low_power", title: "保持非省电模式", policy: "keep", status: "kept", detail: "跑完保持关闭省电模式" },
  ]);
  applyDeviceState(items, ev({ action: "keep", policy: "keep", status: "kept", detail: "本场景要求" }));
  assert.equal(items.length, 2);
  assert.equal(items[0].status, "kept");
  assert.equal(items[0].detail, "本场景要求");
});

test("restore 成功/失败更新同一 key，其他条目顺序不变", () => {
  const items: DeviceStateItem[] = [
    { key: "stayon", title: "保持亮屏", policy: "restore", status: "pending", detail: "" },
    { key: "battery", title: "模拟电量读数", policy: "restore", status: "pending", detail: "" },
  ];
  applyDeviceState(items, ev({ action: "restore", status: "failed", detail: "RuntimeError: adb denied" }));
  assert.equal(items[0].key, "stayon");
  assert.equal(items[1].status, "failed");
  assert.match(items[1].detail, /adb denied/);
  applyDeviceState(items, ev({ action: "restore", status: "restored", detail: "" }));
  assert.equal(items[1].status, "restored");
  assert.equal(items[1].detail, "");
});

test("新尝试的 track 重置失败/已保留状态", () => {
  const items: DeviceStateItem[] = [{ key: "battery", title: "旧标题", policy: "keep", status: "failed", detail: "旧错误" }];
  applyDeviceState(items, ev({}));
  assert.deepEqual(items, [{ key: "battery", title: "模拟电量读数", policy: "restore", status: "pending", detail: "" }]);
});

test("状态标签与日志摘要覆盖全部状态", () => {
  assert.equal(stateStatusText({ status: "pending" }), "待恢复");
  assert.equal(stateStatusText({ status: "kept" }), "保留");
  assert.equal(stateStatusText({ status: "restored" }), "已恢复");
  assert.equal(stateStatusText({ status: "failed" }), "恢复失败");
  assert.equal(stateEventText(ev({})), "设备状态 · 待恢复「模拟电量读数」");
  assert.equal(stateEventText(ev({ status: "kept", detail: "按要求保持" })), "设备状态 · 保留「模拟电量读数」 · 按要求保持");
  assert.equal(stateEventText(ev({ action: "restore", status: "restored" })), "设备状态 · 已恢复「模拟电量读数」");
  assert.equal(stateEventText(ev({ action: "restore", status: "failed", detail: "RuntimeError: x" })), "设备状态 · 恢复失败「模拟电量读数」 · RuntimeError: x");
});
