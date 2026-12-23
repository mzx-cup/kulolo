import assert from "node:assert/strict";
import test from "node:test";
import { isUpdateCheckDue, UPDATE_CHECK_INTERVAL_MS, updateCheckDelay } from "../src/lib/updateCadence.ts";

const HOUR = 60 * 60 * 1000;

test("自动检查间隔固定为一小时", () => {
  assert.equal(UPDATE_CHECK_INTERVAL_MS, HOUR);
});

test("启动检查后一小时才再次到期", () => {
  const last = 1_000_000;
  assert.equal(isUpdateCheckDue(last, last + HOUR - 1), false);
  assert.equal(isUpdateCheckDue(last, last + HOUR), true);
  assert.equal(updateCheckDelay(last, last + 30 * 60 * 1000), 30 * 60 * 1000);
  assert.equal(updateCheckDelay(last, last + HOUR), 0);
});

test("首次运行、无效时间戳和时钟回拨都不应被长期节流", () => {
  for (const last of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.equal(isUpdateCheckDue(last, 1_000_000), true);
    assert.equal(updateCheckDelay(last, 1_000_000), 0);
  }
  assert.equal(isUpdateCheckDue(2_000_000, 1_000_000), true);
  assert.equal(updateCheckDelay(2_000_000, 1_000_000), 0);
});

test("恰好一小时前的尝试到期，不因浮点或边界少等一毫秒", () => {
  const now = 5_000_000;
  assert.equal(isUpdateCheckDue(now - HOUR, now), true);
  assert.equal(updateCheckDelay(now - HOUR, now), 0);
  assert.equal(updateCheckDelay(now - HOUR + 1, now), 1);
});
