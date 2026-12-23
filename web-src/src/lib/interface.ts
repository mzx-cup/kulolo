import { computed, reactive, watch } from "vue";
import { STORAGE_KEYS, readText, writeText } from "./storage";

const systemMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
export const ui = reactive({
  dialog: null as "tasks" | "settings" | null,
  systemReduced: systemMotion.matches,
  reduced: readText(STORAGE_KEYS.quietMotion) === "1",
  tracking: readText(STORAGE_KEYS.pointerLight) !== "0",
  resetDock: 0,
});

export const reduceMotion = computed(() => ui.reduced || ui.systemReduced);
systemMotion.addEventListener("change", e => { ui.systemReduced = e.matches; });
watch(reduceMotion, reduced => {
  document.documentElement.classList.toggle("reduce-motion", reduced);
}, { immediate: true });
watch(() => ui.tracking, on => writeText(STORAGE_KEYS.pointerLight, on ? "1" : "0"));
watch([reduceMotion, () => ui.tracking], ([reduced, tracking]) => {
  document.documentElement.classList.toggle("no-tracking", reduced || !tracking);
}, { immediate: true });
watch(() => ui.reduced, on => writeText(STORAGE_KEYS.quietMotion, on ? "1" : "0"));
