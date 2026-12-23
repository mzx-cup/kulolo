import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { STORAGE_KEYS, readJSON, writeJSON } from "./storage";
import { dockEdgeMargin, dockHome, dockPosition, dockRoom, offsetDock, type DockPoint } from "./dockPosition";
import { ui, reduceMotion } from "./interface";

export function useFloatingDock() {
  const shell = ref<HTMLElement>();
  const moving = ref(false);
  // pointer capture 只保证事件继续送到按钮；浏览器仍按指针下方的页面元素选光标。
  // Dock 触底后会停在指针上方，因此拖动期间必须在根元素上锁住整个视口的光标。
  const dragCursorClass = "dock-dragging";
  let at = dockPosition(readJSON<DockPoint | null>(STORAGE_KEYS.dockPosition, null));
  let drag: { id: number; from: DockPoint; start: DockPoint; last: DockPoint } | null = null;
  let blockClick = false;
  let ro: ResizeObserver | undefined;
  let room = { x: 0, y: 0 };
  function position() {
    const el = shell.value;
    if (!el) return;
    el.style.setProperty("--dock-left", Math.round(dockEdgeMargin + at.x * room.x) + "px");
    el.style.setProperty("--dock-top", Math.round(dockEdgeMargin + at.y * room.y) + "px");
  }
  function measure() {
    const el = shell.value;
    if (!el) return;
    room = dockRoom(document.documentElement.clientWidth, window.innerHeight, el.offsetWidth, el.offsetHeight);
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
  watch(moving, on => document.documentElement.classList.toggle(dragCursorClass, on), { flush: "sync" });
  onMounted(() => {
    measure();
    ro = new ResizeObserver(measure);
    if (shell.value) ro.observe(shell.value);
    ro.observe(document.documentElement);
    window.addEventListener("resize", measure);
    window.addEventListener("blur", blur);
  });
  onBeforeUnmount(() => {
    document.documentElement.classList.remove(dragCursorClass);
    ro?.disconnect();
    window.removeEventListener("resize", measure);
    window.removeEventListener("blur", blur);
  });
  return { shell, moving, down, move, end, click, keys, reset };
}
