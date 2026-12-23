import assert from "node:assert/strict";
import { test } from "node:test";
import { dockBottomClearance, dockEdgeMargin, dockHome, dockPosition, dockRoom, offsetDock } from "../src/lib/dockPosition.ts";

test("Dock 初始位置在底部居中，损坏的记录安全回退", () => {
  assert.deepEqual(dockPosition(null),dockHome);
  assert.deepEqual(dockPosition({x:NaN,y:Infinity}),dockHome);
});

test("相对坐标限制在窗口内，窄屏没有横向空间时保留原锚点", () => {
  assert.deepEqual(offsetDock(dockHome,{x:-10,y:-80},{x:100,y:160}),{x:.4,y:.5});
  assert.deepEqual(offsetDock(dockHome,{x:500,y:-800},{x:100,y:100}),{x:1,y:0});
  assert.deepEqual(offsetDock(dockHome,{x:-700,y:800},{x:0,y:0}),dockHome);
});

test("Dock 拖到底部时仍停在原生 resize 命中带之上", () => {
  const viewport = { width: 1424, height: 861 }, dock = { width: 470, height: 50 };
  const room = dockRoom(viewport.width, viewport.height, dock.width, dock.height);
  assert.deepEqual(room, { x: viewport.width - dock.width - dockEdgeMargin * 2, y: viewport.height - dock.height - dockEdgeMargin - dockBottomClearance });
  // y=1 是 dockHome（贴底）；Dock 的真实底边必须留下完整安全区。
  const top = Math.round(dockEdgeMargin + dockHome.y * room.y);
  assert.equal(viewport.height - (top + dock.height), dockBottomClearance);
  assert.ok(dockBottomClearance >= 18, "WPF 实测底边原生带约 15px，安全区不能回退到 10px");
});

test("视口太小放不下 Dock 和底部保留区时不产生负空间", () => {
  assert.deepEqual(dockRoom(400, 60, 470, 50), { x: 0, y: 0 });
  // 只有高度放不下才钳 y；宽度不够不影响纵向空间。
  assert.deepEqual(dockRoom(400, 100, 470, 50), { x: 0, y: 22 });
});
