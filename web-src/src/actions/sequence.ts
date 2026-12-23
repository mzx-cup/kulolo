import { computed, reactive, ref, watch } from "vue";
import { state } from "@/stores/core";
import { api } from "@/lib/api";
import { ui } from "@/lib/interface";
import { consoleState } from "@/lib/consoleState";
import { readJSON, STORAGE_KEYS, writeJSON } from "@/lib/storage";
import { isBusy, selectScenario } from "./catalog";
import { capsOf, labelOf, multiTargets, multiRun, multiProgressOf, primarySerial, serialRunning } from "./multi";
import { oobeBlockReason } from "./oobe";
import { collectParams, defaultParams } from "./params";
import { poll, runScenario } from "./run";
import { toast } from "./toast";

export type ShelfTab = "favorites";
export const shelfTab = ref<ShelfTab | null>(null);
export function toggleShelf(tab: ShelfTab): void {
  shelfTab.value = shelfTab.value === tab ? null : tab;
}
watch([() => consoleState.mode, () => state.dockPage], () => { shelfTab.value = null; });

interface Step { id: string; params?: Record<string, string> }
const saved = readJSON<Step[]>(STORAGE_KEYS.taskSequence, []);
export const steps = ref<Step[]>(Array.isArray(saved) ? saved.filter(s => typeof s?.id === "string") : []);
watch(steps, value => writeJSON(STORAGE_KEYS.taskSequence, value), { deep: true });
export const targets = computed(multiTargets);
export const batch = reactive({
  active: false, index: -1, message: "", failed: false, devices: [] as string[],
  status: {} as Record<string, string>,
});
export const viewingBatch = computed(() => batch.active && batch.devices.includes(primarySerial() ?? ""));
export const startBlock = computed(() => {
  if (!targets.value.length) return state.devices.length ? "请选择执行设备" : "请连接手机";
  for (const step of steps.value) {
    const card = state.scenarios.find(s => s.id === step.id);
    if (!card || card.wip_note || card.unsupported_note) return (card?.title || step.id) + " 暂不可用";
  }
  for (const serial of targets.value) {
    if (!state.devices.some(d => d.serial === serial)) return labelOf(serial) + " 已离线";
    if (serialRunning(serial) || (serial === primarySerial() && isBusy())) return labelOf(serial) + " 正在运行";
  }
  return "";
});
watch(targets, (next, prev) => {
  if (!batch.active && next.join() !== prev.join()) {
    batch.message = "";
    batch.failed = false;
  }
});

export function addStep(id: string): void {
  if (batch.active || !id) return;
  // 从舞台添加时保留参数，其他收藏使用该卡默认值。
  steps.value.push({ id, params: state.selected?.id === id ? { ...state.params } : undefined });
  batch.message = "";
  batch.failed = false;
  if (consoleState.mode === "inline") { shelfTab.value = null; ui.dialog = "tasks"; }
}
export function moveStep(i: number, delta: number): void {
  if (batch.active || i + delta < 0 || i + delta >= steps.value.length) return;
  const [step] = steps.value.splice(i, 1);
  if (step && delta) steps.value.splice(i + delta, 0, step);
  batch.message = "";
  batch.failed = false;
}

// 仅取运行快照。每轮锁定设备和启动时间，不能把上轮结果当成本轮成功。
async function snapshots() {
  const response = await api.events(Number.MAX_SAFE_INTEGER);
  if (!response.runs) throw new Error("未获取到设备运行状态");
  return response.runs;
}
export const cancelPending = ref(false);
export function cancelSequence(): void {
  cancelPending.value = true;
  batch.message = "已取消后续步骤，当前任务继续运行";
}
export async function startSequence(): Promise<void> {
  if (batch.active || !steps.value.length || startBlock.value) return;
  const devices = [...targets.value];
  const queue = [...steps.value];
  cancelPending.value = false;
  Object.assign(batch, { active: true, devices, failed: false, message: "", index: 0 });
  try {
    for (const [i, step] of queue.entries()) {
      if (cancelPending.value) break;
      batch.index = i;
      const card = state.scenarios.find(s => s.id === step.id);
      if (!card || card.wip_note || card.unsupported_note) {
        throw new Error(card?.wip_note || card?.unsupported_note || "卡片已不可用");
      }
      batch.message = (i + 1) + " / " + queue.length + " · " + card.title;
      batch.status = Object.fromEntries(devices.map(s => [s, "准备中"]));
      const before = await snapshots();
      if (cancelPending.value) break;
      const params = { ...defaultParams(card.params ?? []), ...step.params };
      for (const serial of devices) {
        const reason = !state.devices.some(d => d.serial === serial) ? "设备离线"
          : before[serial]?.running ? "已有任务运行"
          : oobeBlockReason(card, capsOf(serial) ?? (serial === primarySerial() ? undefined : {}), params);
        if (reason) throw new Error(labelOf(serial) + " · " + reason);
      }
      let started: string[] | undefined;
      if (viewingBatch.value) {
        if (isBusy() || state.pendingConfirm || state.pendingAsk || state.stopOpen || state.retryOpen ||
            !selectScenario(card.id, { force: true })) throw new Error("当前任务尚未结束");
        state.params = params;
        started = await runScenario({}, devices);
      } else {
        // 纯后台派发不能动当前设备的舞台、编辑参数、日志、时钟或确认弹窗。
        const result = await multiRun(card.id, collectParams(card.params ?? [], params), devices);
        started = result.started;
        if (!started.length) throw new Error(result.failed[0]?.error || "启动失败");
      }
      if (!started?.length) throw new Error("启动失败，请查看运行日志");
      const stamps = new Map<string, number>();
      const failed = devices.filter(s => !started.includes(s)).map(labelOf);
      while (true) {
        await new Promise(resolve => window.setTimeout(resolve, 1000));
        const runs = await snapshots();
        let pending = false;
        for (const serial of started) {
          const run = runs[serial];
          if (!run?.started_at || run.started_at === before[serial]?.started_at || run.scenario !== card.id ||
              (stamps.has(serial) && stamps.get(serial) !== run.started_at)) {
            throw new Error(labelOf(serial) + " 的运行记录已变化");
          }
          stamps.set(serial, run.started_at);
          if (run.running) {
            batch.status[serial] = run.paused ? "已暂停" : Math.round(multiProgressOf(serial, run) * 100) + "%";
            pending = true;
          } else if (run.error || !run.result || run.result.confirmed_ok === false || run.result.ok === false) {
            batch.status[serial] = "失败";
            failed.push(labelOf(serial));
          } else batch.status[serial] = "已完成";
        }
        if (failed.length) throw new Error(failed.join("、") + " 未完成");
        if (!pending) {
          // 快照可能比主窗口的 600ms 轮询先到达，先结算上一步再切换卡片。
          if (viewingBatch.value && (isBusy() || devices.some(serialRunning))) await poll();
          break;
        }
      }
    }
    batch.message = cancelPending.value ? "后续步骤已取消" : "已完成 " + queue.length + " 步 · " + devices.length + " 台设备";
    toast(batch.message);
  } catch (e) {
    batch.failed = true;
    batch.message = "第 " + (batch.index + 1) + " 步中止 · " + (e instanceof Error ? e.message : String(e));
    toast(batch.message, true);
  } finally {
    batch.active = false;
    batch.index = -1;
  }
}
