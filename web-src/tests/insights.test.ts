import assert from "node:assert/strict";
import { test } from "node:test";
import { calendarDays, localDay, summarize } from "../src/lib/insights.ts";

const days = calendarDays(7, new Date(2026, 0, 2));
const catalog = [{ id:"a", _group:"组一" }, { id:"b", _group:"组一" }];
const row = {
  key:"test", scenarioId:"a", title:"卡片", group:"组一", method:"测试", ok:true,
  ts:new Date(2026, 0, 2, 23, 59, 59).getTime(), durationSec:60, serial:"dev1",
};

test("按当地日期跨年统计，过滤周期以外的记录", () => {
  assert.equal(localDay(days[0]), "2025-12-27");
  assert.equal(localDay(days[6]), "2026-01-02");
  const stats = summarize([row, { ...row, ts: days[0].getTime() - 1 }, { ...row, ts: days[0].getTime() }], days, catalog);
  assert.equal(stats.count, 2);
  assert.equal(stats.activeDays, 2);
  assert.equal(stats.hours[23].count, 1);
  assert.deepEqual(stats.heat[4*8+7], [7,4,1]);
});

test("重复执行和旧卡片计入运行次数，覆盖率只计算当前目录", () => {
  const stats = summarize([row, { ...row, serial:"dev2", ok:false }, { ...row, scenarioId:"retired", serial:"" }], days, catalog);
  assert.equal(stats.visited, 1);
  assert.equal(stats.deviceCount, 2);
  assert.equal(stats.count, 3);
  assert.equal(stats.rate, 67);
  assert.equal(stats.cards[0].count, 2);
  assert.deepEqual(stats.groups, [{name:"组一",visited:1,total:2}]);
});

test("分桶不丢失边界值，P90 使用最近秩，偶数样本中位数取均值", () => {
  const runs = [0,15,30,59,60,90,119,120,299,300].map(durationSec => ({...row,durationSec}));
  const stats = summarize(runs,days,catalog);
  assert.deepEqual(stats.durations.map(b=>b.count),[1,1,2,3,2,1]);
  assert.equal(stats.p90,299);
  assert.equal(stats.median,75);
  assert.equal(stats.avg,109);
});

test("空历史保留目录且不虚构成功率或耗时", () => {
  const stats = summarize([],days,catalog);
  assert.equal(stats.catalogCount,2);
  assert.equal(stats.rate,null);
  assert.equal(stats.avg,null);
  assert.equal(stats.p90,null);
});
