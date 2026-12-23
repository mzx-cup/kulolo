import type { DeviceStateItem, StateEvent, StateStatus } from "@/types/api";

/** 把一条 state 事件归约进设备状态列表（同 key 原地更新，换轮重放时 track 会重置状态）。 */
export function applyDeviceState(items: DeviceStateItem[], e: StateEvent): void {
  const next: DeviceStateItem = {
    key: e.key,
    title: e.title,
    policy: e.policy,
    status: e.status,
    detail: e.detail ?? "",
  };
  const at = items.findIndex((item) => item.key === e.key);
  if (at < 0) items.push(next);
  else items[at] = next;
}

/** 账本条目的人话状态。 */
export function stateStatusText(item: Pick<DeviceStateItem, "status">): string {
  const labels: Record<StateStatus, string> = {
    pending: "待恢复",
    kept: "保留",
    restored: "已恢复",
    failed: "恢复失败",
  };
  return labels[item.status];
}

/** 适合写进运行日志的一行摘要。 */
export function stateEventText(e: StateEvent): string {
  const verb = e.status === "kept" ? "保留" : e.status === "restored" ? "已恢复" : e.status === "failed" ? "恢复失败" : "待恢复";
  const detail = (e.detail ?? "").trim();
  return "设备状态 · " + verb + "「" + e.title + "」" + (detail ? " · " + detail : "");
}
