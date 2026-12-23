export type DockPoint = { x: number; y: number };
export const dockHome = { x: .5, y: 1 };
// Dock 的浮动边界。Windows 桌面壳底部有一条原生 resize 命中带（实测 100% DPI 约 15px），
// 它会盖住固定 10px 边距时 Dock 的圆角底边；底部多留 8px，让整个 Dock 停在原生带之上。
export const dockEdgeMargin = 10;
export const dockBottomClearance = 18;

export function dockRoom(viewportWidth: number, viewportHeight: number, dockWidth: number, dockHeight: number) {
  return {
    x: Math.max(0, viewportWidth - dockWidth - dockEdgeMargin * 2),
    y: Math.max(0, viewportHeight - dockHeight - dockEdgeMargin - dockBottomClearance),
  };
}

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
