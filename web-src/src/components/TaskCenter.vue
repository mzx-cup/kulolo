<script setup lang="ts">
import { computed, ref, watch } from "vue";
import LiquidProgress from "./LiquidProgress.vue";
import GlassDialog from "./GlassDialog.vue";
import SelectMenu from "./SelectMenu.vue";
import { state } from "@/stores/core";
import { ui } from "@/lib/interface";
import { iconBody } from "@/lib/icons";
import { cardLabel } from "@/lib/env";
import { previewUrl } from "@/actions/cards";
import { shortSerial } from "@/lib/format";
import { addStep, batch, cancelPending, cancelSequence, moveStep, startBlock, startSequence, steps, targets } from "@/actions/sequence";
import { followCurrent, labelOf, multiPause, multiRows, multiStop, primarySerial, selectAllDevices, toggleMultiSelect, viewDevice } from "@/actions/multi";
import { refreshStatus } from "@/actions/device";

const cards = computed(() => new Map(state.scenarios.map(card => [card.id, card])));
const options = computed(() => state.scenarios.map(card => ({
  v: card.id, t: card.title, disabled: !!(card.wip_note || card.unsupported_note),
  hint: card.wip_note || card.unsupported_note || cardLabel(card) || undefined,
})));
const selected = computed(() => batch.active ? batch.devices : targets.value);
const rows = computed(() => {
  const runs = new Map(multiRows().map(row => [row.serial, row]));
  const online = new Set(state.devices.map(d => d.serial));
  const serials = new Set([...online, ...selected.value, ...runs.keys()]);
  return [...serials].map(serial => {
    const run = runs.get(serial);
    const current = serial === primarySerial();
    // 正在查看的设备和控制台使用相同的计时器及参数估算。
    if (run?.running && current && state.running) run.progress = state.progress;
    return { serial, run, current, checked: selected.value.includes(serial), online: online.has(serial) };
  });
});
const queueProgress = computed(() => {
  if (!batch.active || !steps.value.length) return 0;
  // 以本步最慢的设备为准。准备中时忽略上一轮快照。
  const ratios = rows.value.filter(r => r.checked).map(r => {
    const status = batch.status[r.serial];
    if (status === "已完成") return 1;
    return r.run?.running ? r.run.progress : 0;
  });
  return (batch.index + Math.min(1, ...ratios)) / steps.value.length;
});
const issue = computed(() => !steps.value.length ? "添加卡片后即可运行" : startBlock.value);
const status = computed(() => {
  if (batch.active || batch.message) return batch.message || "正在检查设备…";
  if (issue.value) return issue.value;
  const count = steps.value.length * selected.value.length;
  return steps.value.length + " 步 × " + selected.value.length + " 台设备，共 " + count + " 次";
});
const queue = ref<HTMLElement>();
const stopping = ref<{ serial: string; started?: number | null } | null>(null);
const pending = ref(new Set<string>());
const progress = (fraction: number) => Math.round(fraction * 100);
const keys = new WeakMap<object, number>();
let nextKey = 0;
// 同一张卡可多次出现，按步骤对象跟踪重排动画，不改动已保存的参数。
function stepKey(step: object) {
  if (!keys.has(step)) keys.set(step, ++nextKey);
  return keys.get(step)!;
}
watch(() => ui.dialog, () => { stopping.value = null; });
watch(() => steps.value.length, (next, previous) => {
  if (next > previous && queue.value) queue.value.scrollTop = queue.value.scrollHeight;
}, { flush: "post" });
watch([() => batch.index, () => ui.dialog], ([index]) => {
  if (index >= 0) queue.value?.children[index]?.scrollIntoView({ block: "nearest" });
}, { flush: "post" });
async function control(serial: string, stop = false) {
  const run = state.multiRuns[serial];
  if (!run?.running || pending.value.has(serial)) return;
  if (stop && (stopping.value?.serial !== serial || stopping.value.started !== run.started_at)) {
    stopping.value = { serial, started: run.started_at };
    return;
  }
  stopping.value = null;
  pending.value.add(serial);
  try {
    if (stop) await multiStop(serial);
    else await multiPause(serial);
  } finally {
    pending.value.delete(serial);
  }
}
</script>

<template>
  <GlassDialog name="tasks" title="任务中心" subtitle="每一步在所选手机上同时执行，全部成功后进入下一步。">
    <template #icon>
      <svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/><path d="M10 6h6q2 0 2 2v6M14 18H8q-2 0-2-2v-6"/></svg>
    </template>
    <div class="planner">
      <section class="plan-column">
        <header><h3>卡片顺序 <small>{{ steps.length }} 步</small></h3>
          <button class="plan-action" :disabled="batch.active || !state.selected || !!(state.selected.wip_note || state.selected.unsupported_note)"
            :title="'使用当前参数 · ' + state.selected?.title" @click="state.selected && addStep(state.selected.id)">＋ 加入当前</button>
        </header>
        <SelectMenu class="shelf-add" label="添加卡片" placeholder="搜索并添加卡片"
          search-placeholder="搜索卡片名称" :disabled="batch.active" :options="options" @update:model-value="addStep">
          <template #icon="{ option }">
            <img v-if="previewUrl(option.v, 96)" :src="previewUrl(option.v, 96)" alt="" loading="lazy" />
            <svg v-else viewBox="0 0 24 24" aria-hidden="true" v-html="iconBody(cards.get(option.v) || {})" />
          </template>
        </SelectMenu>
        <div v-if="!steps.length" class="plan-empty">
          <svg viewBox="0 0 48 48"><rect x="5" y="8" width="27" height="32" rx="6" transform="rotate(-10 19 24)"/><rect x="15" y="9" width="28" height="32" rx="6" fill="var(--panel-solid)"/><path d="M23 25h12m-6-6v12"/></svg>
          <b>还没有安排卡片</b><span>添加一张就能在多台手机上运行</span>
        </div>
        <div v-else ref="queue" class="plan-list">
          <TransitionGroup name="steps">
            <article v-for="(step, i) in steps" :key="stepKey(step)" class="plan-step"
              :class="{ current: batch.index === i, done: batch.active && i < batch.index }">
              <em>{{ batch.active && i < batch.index ? "✓" : i + 1 }}</em>
              <img v-if="previewUrl(step.id, 96)" :src="previewUrl(step.id, 96)" alt="" />
              <div><b>{{ cards.get(step.id)?.title || step.id }}</b>
                <small>{{ !cards.has(step.id) ? '卡片已不可用' : step.params ? '加入时的参数' : '默认参数' }}</small>
              </div>
              <template v-if="!batch.active">
                <button :disabled="i === 0" title="上移" @click="moveStep(i,-1)">↑</button>
                <button :disabled="i + 1 === steps.length" title="下移" @click="moveStep(i,1)">↓</button>
                <button title="移除" @click="moveStep(i,0)">×</button>
              </template>
              <small v-else>{{ i === batch.index ? "正在执行" : i > batch.index ? "等待中" : "已完成" }}</small>
            </article>
          </TransitionGroup>
        </div>
        <p>队列自动保存。“加入当前”会保留卡片的参数。</p>
      </section>
      <section class="plan-column">
        <header><h3>执行设备 <small>已选 {{ selected.length }} 台</small></h3>
          <button class="plan-action" :disabled="batch.active || !state.devices.length" @click="selectAllDevices">全选在线</button>
        </header>
        <div class="plan-follow">
          <span>{{ batch.active ? "执行名单已锁定" : state.manualTargets ? "手动选择设备" : "跟随顶栏当前设备" }}</span>
          <button v-if="state.manualTargets && !batch.active" @click="followCurrent">跟随顶栏</button>
          <button v-else :disabled="batch.active" @click="refreshStatus()">刷新设备</button>
        </div>
        <div v-if="!rows.length" class="plan-empty">
          <svg viewBox="0 0 48 48"><rect x="11" y="3" width="26" height="42" rx="6"/><path d="M20 39h8M19 20v4a5 5 0 0 0 10 0v-4zM21 15v5m6-5v5m-3 9v4"/></svg>
          <b>等待手机连接</b><span>用 USB 连接手机并允许调试</span>
        </div>
        <div v-else class="plan-list">
          <article v-for="r in rows" :key="r.serial" class="plan-device" :class="[r.run?.tone, { selected: r.checked, offline: !r.online }]">
            <label>
              <input type="checkbox" :checked="r.checked" :disabled="batch.active || (!r.online && !r.checked)" @change="toggleMultiSelect(r.serial)" />
              <span :title="r.serial"><b>{{ labelOf(r.serial) }}</b><small>{{ shortSerial(r.serial) }}{{ r.current ? ' · 当前画面' : '' }}</small></span>
              <strong :title="r.run?.detail">{{ !r.online ? "已离线" : r.run?.text || "待机" }}</strong>
            </label>
            <div v-if="r.run?.scenario || r.run?.running" class="device-run">
              <span>{{ r.run.title }}</span><b v-if="r.run.running">约 {{ progress(r.run.progress) }}%</b>
              <LiquidProgress v-if="r.run.running" :value="r.run.progress" :active="!r.run.paused" :label="labelOf(r.serial) + ' 进度'" estimated />
            </div>
            <div v-if="(!r.current && r.online) || r.run?.running" class="device-controls">
              <button v-if="!r.current && r.online" @click="viewDevice(r.serial)">切到此设备</button>
              <template v-if="r.run?.running">
                <button v-if="stopping?.serial === r.serial" @click="stopping = null">取消</button>
                <button v-else :disabled="pending.has(r.serial)" @click="control(r.serial)">{{ r.run.paused ? '继续' : '暂停' }}</button>
                <button class="danger" :disabled="pending.has(r.serial)" @click="control(r.serial, true)">{{ stopping?.serial === r.serial ? '确认结束' : '结束' }}</button>
              </template>
            </div>
          </article>
        </div>
        <p>勾选仅作用于任务队列。首页“一键运行”只操作顶栏当前设备。</p>
      </section>
    </div>
    <template #footer>
      <div class="plan-status" :class="{ error: batch.failed }" role="status">
        {{ status }}
        <small v-if="batch.message && issue && !batch.active && steps.length">{{ issue }}</small>
        <LiquidProgress v-if="batch.active" :value="queueProgress" active label="任务队列进度" estimated />
      </div>
      <button v-if="batch.active" type="button" class="sheet-btn" :disabled="cancelPending || batch.index + 1 >= steps.length" @click="cancelSequence">取消后续</button>
      <button v-else type="button" class="sheet-btn primary" :disabled="!!issue" :title="issue || selected.map(labelOf).join('、')" @click="startSequence">
        运行队列{{ selected.length ? ' · ' + selected.length + ' 台' : '' }}
      </button>
    </template>
  </GlassDialog>
</template>
