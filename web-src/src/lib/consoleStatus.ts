import { computed } from "vue";
import { state } from "@/stores/core";
import { consoleState, setConsoleMode } from "./consoleState";

// 抽屉和底栏共用运行状态，自动升降档仍由 FlowConsole 负责。
export function useConsoleStatus() {
  const mode = computed(() => consoleState.mode);
  const busy = computed(() => state.starting || state.running);
  const statusText = computed(() => {
    if (state.starting) return "启动中";
    if (state.running) return state.paused ? "已暂停" : "运行中";
    if (state.runTone === "fail") return "失败";
    if (state.runTone === "ok") return "已完成";
    return "空闲";
  });
  const tone = computed(() => (busy.value ? "doing" : state.runTone));

  const progressPct = computed(() => {
    const p = Number.isFinite(state.progress) ? state.progress : 0;
    return Math.max(0, Math.min(100, Math.round(p * 100)));
  });

  function toggle(): void {
    setConsoleMode(mode.value !== "folded" ? "folded" : "half");
  }
  return { busy, statusText, tone, progressPct, toggle };
}
