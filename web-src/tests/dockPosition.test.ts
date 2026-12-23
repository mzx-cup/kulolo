import assert from "node:assert/strict";
import { test } from "node:test";
import { dockHome, dockPosition, offsetDock } from "../src/lib/dockPosition.ts";

test("Dock 初始位置在底部居中，损坏的记录安全回退", () => {
  assert.deepEqual(dockPosition(null),dockHome);
  assert.deepEqual(dockPosition({x:NaN,y:Infinity}),dockHome);
});

test("相对坐标限制在窗口内，窄屏没有横向空间时保留原锚点", () => {
  assert.deepEqual(offsetDock(dockHome,{x:-10,y:-80},{x:100,y:160}),{x:.4,y:.5});
  assert.deepEqual(offsetDock(dockHome,{x:500,y:-800},{x:100,y:100}),{x:1,y:0});
  assert.deepEqual(offsetDock(dockHome,{x:-700,y:800},{x:0,y:0}),dockHome);
});
