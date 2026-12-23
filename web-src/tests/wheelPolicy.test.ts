import assert from "node:assert/strict";
import { test } from "node:test";
import { decideStageWheel } from "../src/lib/wheelPolicy.ts";

test("普通舞台滚轮只切卡，不滚页面", () => {
  assert.deepEqual(
    decideStageWheel({ deltaX: 0, deltaY: 120, nested: "none" }),
    { preventDefault: true, direction: 1 },
  );
  assert.deepEqual(
    decideStageWheel({ deltaX: 0, deltaY: -120, nested: "none" }),
    { preventDefault: true, direction: -1 },
  );
});

test("横向触控板以主方向切卡", () => {
  assert.equal(decideStageWheel({ deltaX: -80, deltaY: 12, nested: "none" }).direction, -1);
  assert.equal(decideStageWheel({ deltaX: 80, deltaY: -12, nested: "none" }).direction, 1);
});

test("微小抖动也只吞掉，不切卡、不滚页面", () => {
  assert.deepEqual(
    decideStageWheel({ deltaX: 0, deltaY: 2.5, nested: "none" }),
    { preventDefault: true, direction: 0 },
  );
});

test("运行中不能切卡，但舞台照样拦截滚动", () => {
  assert.deepEqual(
    decideStageWheel({ deltaX: 0, deltaY: 180, nested: "none", locked: true }),
    { preventDefault: true, direction: 0 },
  );
});

test("折叠说明和展开按钮永远不切卡也不滚页面", () => {
  assert.deepEqual(
    decideStageWheel({ deltaX: 0, deltaY: 120, nested: "static" }),
    { preventDefault: true, direction: 0 },
  );
});

test("展开的长说明/状态日志还有空间时允许内部原生滚动", () => {
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: 120, nested: "scrollable",
      canScrollUp: true, canScrollDown: true,
    }),
    { preventDefault: false, direction: 0 },
  );
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: -120, nested: "scrollable",
      canScrollUp: true, canScrollDown: true,
    }),
    { preventDefault: false, direction: 0 },
  );
});

test("内部文本滚到边界后由舞台接管，不向页面链式滚动", () => {
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: 120, nested: "scrollable",
      canScrollUp: true, canScrollDown: false,
    }),
    { preventDefault: true, direction: 0 },
  );
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: -120, nested: "scrollable",
      canScrollUp: false, canScrollDown: true,
    }),
    { preventDefault: true, direction: 0 },
  );
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: 120, nested: "scrollable",
      canScrollUp: false, canScrollDown: false,
    }),
    { preventDefault: true, direction: 0 },
  );
});

test("内部区域不响应横向滚轮，也绝不切成卡片", () => {
  assert.deepEqual(
    decideStageWheel({
      deltaX: 120, deltaY: 4, nested: "scrollable",
      canScrollUp: true, canScrollDown: true,
    }),
    { preventDefault: true, direction: 0 },
  );
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: 0, nested: "scrollable",
      canScrollUp: true, canScrollDown: true,
    }),
    { preventDefault: true, direction: 0 },
  );
});

test("运行中仍可滚动状态日志，不被 locked 误吞", () => {
  assert.deepEqual(
    decideStageWheel({
      deltaX: 0, deltaY: 120, nested: "scrollable",
      canScrollUp: false, canScrollDown: true, locked: true,
    }),
    { preventDefault: false, direction: 0 },
  );
});
