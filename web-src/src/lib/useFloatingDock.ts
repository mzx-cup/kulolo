import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { STORAGE_KEYS, readJSON, writeJSON } from "./storage";
import { dockHome, dockPosition, offsetDock, type DockPoint } from "./dockPosition";
import { ui, reduceMotion } from "./interface";

export function useFloatingDock() {
  const shell = ref<HTMLElement>();
  const moving = ref(false);
  let at = dockPosition(readJSON<DockPoint | null>(STORAGE_KEYS.dockPosition, null));
  let drag: { id: number; from: DockPoint; start: DockPoint; last: DockPoint } | null = null;
  let blockClick = false;
  let ro: ResizeObserver | undefined;
  let room = { x: 0, y: 0 };
  const margin = 10;
  function position() {
    const el = shell.value;
    if (!el) return;
    el.style.setProperty("--dock-left", Math.round(margin + at.x * room.x) + "px");
    el.style.setProperty("--dock-top", Math.round(margin + at.y * room.y) + "px");
  }
  function measure() {
    const el = shell.value;
    if (!el) return;
    room = {
      x: Math.max(0, document.documentElement.clientWidth - el.offsetWidth - margin * 2),
      y: Math.max(0, window.innerHeight - el.offsetHeight - margin * 2),
    };
    position();
  }
  function save() {
    position();
    writeJSON(STORAGE_KEYS.dockPosition, at);
  }
  function reset() { at = dockHome; save(); }
  function down(e: PointerEvent) {
    if (!e.isPrimary || e.button !== 0 || drag || !(e.target instanceof Element)) return;
    blockClick = false;
    const start = { x: e.clientX, y: e.clientY };
    drag = { id: e.pointerId, start, from: at, last: start };
    // 保留正常点击的目标按钮，同时允许手指移出 Dock。
    (e.target.closest("button") ?? shell.value)?.setPointerCapture(e.pointerId);
  }
  function move(e: PointerEvent) {
    if (drag?.id !== e.pointerId) return;
    const delta = { x: e.clientX - drag.start.x, y: e.clientY - drag.start.y };
    if (!moving.value && Math.hypot(delta.x, delta.y) < 5) return;
    moving.value = blockClick = true;
    at = offsetDock(drag.from, delta, room);
    position();
    if (!reduceMotion.value && shell.value) {
      const limit = (n: number) => Math.max(-1, Math.min(1, n / 18));
      shell.value.style.setProperty("--flow-x", String(limit(e.clientX - drag.last.x)));
      shell.value.style.setProperty("--flow-y", String(limit(e.clientY - drag.last.y)));
    }
    drag.last = { x: e.clientX, y: e.clientY };
  }
  function end(e?: PointerEvent) {
    if (!drag || (e && drag.id !== e.pointerId)) return;
    if (moving.value) {
      if (e?.type === "pointercancel") at = drag.from;
      moving.value = false;
      save();
      shell.value?.style.removeProperty("--flow-x");
      shell.value?.style.removeProperty("--flow-y");
    }
    drag = null;
  }
  function click(e: MouseEvent) {
    if (blockClick && e.detail) { e.stopPropagation(); e.preventDefault(); }
    blockClick = false;
  }
  function keys(e: KeyboardEvent) {
    if (e.key === "Home") reset();
    else {
      const distance = e.shiftKey ? 40 : 12;
      const x = Number(e.key === "ArrowRight") - Number(e.key === "ArrowLeft");
      const y = Number(e.key === "ArrowDown") - Number(e.key === "ArrowUp");
      if (!x && !y) return;
      at = offsetDock(at, { x: x * distance, y: y * distance }, room);
      save();
    }
    e.stopPropagation();
    e.preventDefault();
  }
  function blur() { end(); }
  watch(() => ui.resetDock, reset);
  onMounted(() => {
    measure();
    ro = new ResizeObserver(measure);
    if (shell.value) ro.observe(shell.value);
    ro.observe(document.documentElement);
    window.addEventListener("resize", measure);
    window.addEventListener("blur", blur);
  });
  onBeforeUnmount(() => {
    ro?.disconnect();
    window.removeEventListener("resize", measure);
    window.removeEventListener("blur", blur);
  });
  return { shell, moving, down, move, end, click, keys, reset };
}
