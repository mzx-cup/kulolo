export type DockPoint = { x: number; y: number };
export const dockHome = { x: .5, y: 1 };

const ratio = (n: number | undefined, fallback: number) =>
  typeof n === "number" && Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : fallback;

// 保存可移动范围内的相对位置，切页或缩放时手柄始终留在窗口中。
export function dockPosition(raw: DockPoint | null): DockPoint {
  return { x: ratio(raw?.x, .5), y: ratio(raw?.y, 1) };
}

export function offsetDock(start: DockPoint, delta: DockPoint, room: DockPoint) {
  return dockPosition({
    x: room.x > 0 ? start.x + delta.x / room.x : start.x,
    y: room.y > 0 ? start.y + delta.y / room.y : start.y,
  });
}
