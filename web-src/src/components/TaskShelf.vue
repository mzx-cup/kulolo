<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from "vue";
import SelectMenu from "./SelectMenu.vue";
import { state } from "@/stores/core";
import { consoleState } from "@/lib/consoleState";
import { isBusy, toggleFavorite, trySelect } from "@/actions/catalog";
import { previewUrl } from "@/actions/cards";
import { iconBody } from "@/lib/icons";
import { envLabel } from "@/lib/env";
import { labelOf, selectAllDevices, followCurrent, toggleMultiSelect } from "@/actions/multi";
import { addStep, batch, cancelPending, cancelSequence, moveStep, shelfTab, startSequence, steps, targets, startBlock } from "@/actions/sequence";

const docked = computed(() => consoleState.mode === "inline");
const cards = computed(() => new Map(state.scenarios.map(s => [s.id, s])));
const options = computed(() => state.scenarios.map(card => ({
  v: card.id, t: card.title, disabled: !!(card.wip_note || card.unsupported_note),
  hint: card.wip_note || card.unsupported_note || envLabel(card.env) || undefined,
})));
const favorites = computed(() => state.favorites.flatMap(id => cards.value.get(id) ?? []));
const rows = ref<HTMLElement>();
const shown = computed(() => state.dockPage === "trigger" && (!docked.value || !!shelfTab.value));
const selected = computed(() => batch.active ? batch.devices : targets.value);
const deviceIds = computed(() => batch.active ? batch.devices : [...new Set([...state.devices.map(d => d.serial), ...selected.value])]);
const offline = (serial: string) => !state.devices.some(d => d.serial === serial);
function taskStatus(serial: string): string {
  if (offline(serial)) return "离线";
  if (!batch.active || !selected.value.includes(serial)) return state.multiRuns[serial]?.running ? "忙碌" : "";
  return batch.status[serial];
}
const summary = computed(() => {
  if (batch.active) return batch.message;
  if (startBlock.value || batch.message) return startBlock.value || batch.message;
  return steps.value.length ? steps.value.length + " 步 · " + selected.value.map(labelOf).join("、") : "组合自动保存";
});
watch(targets, (next, prev) => {
  if (!batch.active && next.join() !== prev.join()) {
    batch.message = "";
    batch.failed = false;
  }
});
function choose(id: string) {
  if (isBusy()) return;
  trySelect(id);
  shelfTab.value = null;
  document.querySelector(".stage")?.scrollIntoView({ block: "nearest" });
}
function close(e: KeyboardEvent) {
  if (e.key === "Escape" && shelfTab.value) {
    document.getElementById("dock-" + shelfTab.value)?.focus();
    shelfTab.value = null;
  }
}
onMounted(() => document.addEventListener("keydown", close));
onBeforeUnmount(() => document.removeEventListener("keydown", close));
watch(() => batch.index, async i => {
  if (i < 0) return;
  await nextTick();
  const list = rows.value;
  const row = list?.children[i] as HTMLElement | undefined;
  if (list && row) list.scrollTop = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
});
watch(() => steps.value.length, async (n, prev) => {
  if (n > prev) {
    await nextTick();
    if (rows.value) rows.value.scrollTop = rows.value.scrollHeight;
  }
});
</script>

<template>
  <Teleport to="body" :disabled="!docked">
    <Transition name="shelf-dim">
      <div v-if="shown && docked" class="shelf-shade" aria-hidden="true" @click="shelfTab = null" />
    </Transition>
    <Transition name="shelf-rise">
      <section v-if="shown" class="task-shelf" :class="{ floating: docked }" aria-label="收藏和组合任务">
        <button v-if="docked" class="shelf-close" type="button" aria-label="收起面板" @click="shelfTab = null">×</button>
        <article v-if="!docked || shelfTab === 'favorites'" id="shelf-favorites" class="shelf-pane">
          <header>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20 4 12C-2 5 7 0 12 7 17 0 26 5 20 12Z"/></svg>
            <h3>我的收藏</h3><small>{{ favorites.length }}</small>
            <button v-if="state.selected && !state.favorites.includes(state.selected.id)" @click="toggleFavorite(state.selected.id)">＋ 收藏当前</button>
          </header>
          <div v-if="favorites.length" class="shelf-list">
            <div v-for="card in favorites" :key="card.id" class="shelf-row" :class="{ current: state.selected?.id === card.id }">
              <button class="shelf-choice" :disabled="isBusy()" @click="choose(card.id)" :title="card.title">
                <img v-if="previewUrl(card.id, 96)" :src="previewUrl(card.id, 96)" alt="" loading="lazy" />
                <svg v-else viewBox="0 0 24 24" v-html="iconBody(card)" />
                <span>{{ card.title }}</span>
                <small v-if="envLabel(card.env)" class="shelf-env" :class="'env-' + card.env">{{ envLabel(card.env) }}</small>
              </button>
              <button class="shelf-heart" :title="'取消收藏 ' + card.title" @click="toggleFavorite(card.id)">♥</button>
              <button :disabled="batch.active" :title="'加入组合任务 · ' + card.title" @click="addStep(card.id)">＋</button>
            </div>
          </div>
          <div v-else class="shelf-empty">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h12v17l-6-4-6 4Z M9 10h6 M12 7v6"/></svg>
            <b>把常用卡片放在这里</b>
            <span>点卡片上的心形收藏，点 ＋ 加入组合</span>
          </div>
        </article>
        <article v-if="!docked || shelfTab === 'tasks'" id="shelf-tasks" class="shelf-pane">
          <header>
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/><path d="M10 6h6q2 0 2 2v6M14 18H8q-2 0-2-2v-6"/></svg>
            <h3>组合任务</h3><small>{{ steps.length }}</small>
            <button :disabled="batch.active || !state.selected" :title="'保留当前参数 · ' + state.selected?.title" @click="state.selected && addStep(state.selected.id)">＋ 加入当前</button>
          </header>
          <div class="shelf-devices" aria-label="组合执行设备，不影响一键运行">
            <span>{{ batch.active ? '组合执行中' : state.manualTargets ? '组合设备' : '跟随顶栏' }}</span>
            <button v-if="!batch.active && state.manualTargets" @click="followCurrent">跟随顶栏</button>
            <button v-if="!batch.active && state.devices.length > 1 && state.devices.some(d => !selected.includes(d.serial))" @click="selectAllDevices">全选</button>
            <button v-for="serial in deviceIds" :key="serial" :disabled="batch.active"
              :aria-pressed="selected.includes(serial)" :class="{ offline: offline(serial) }"
              :title="serial + ' · 仅用于组合任务'" @click="toggleMultiSelect(serial)">
              {{ selected.includes(serial) ? '✓ ' : '' }}{{ labelOf(serial) }}
              <span>{{ taskStatus(serial) }}</span>
            </button>
            <span v-if="!deviceIds.length">暂无在线设备</span>
          </div>
          <SelectMenu class="shelf-add" label="添加其他卡片" placeholder="＋ 选择其他卡片"
            search-placeholder="搜索卡片名称" :disabled="batch.active" :options="options" @update:model-value="addStep">
            <template #icon="{ option }">
              <img v-if="previewUrl(option.v, 96)" :src="previewUrl(option.v, 96)" alt="" loading="lazy" />
              <svg v-else viewBox="0 0 24 24" aria-hidden="true" v-html="iconBody(cards.get(option.v) || {})" />
            </template>
          </SelectMenu>
          <div v-if="steps.length" ref="rows" class="shelf-list">
            <div v-for="(step,i) in steps" :key="i" class="shelf-row" :class="{ current: batch.index === i }">
              <small>{{ i + 1 }}</small>
              <span :title="step.params ? '加入时的参数' : '默认参数'">{{ cards.get(step.id)?.title || step.id }}</span>
              <button v-if="i" title="上移" :disabled="batch.active" @click="moveStep(i,-1)">↑</button>
              <button v-if="i+1 < steps.length" title="下移" :disabled="batch.active" @click="moveStep(i,1)">↓</button>
              <button title="移除" :disabled="batch.active" @click="moveStep(i,0)">×</button>
            </div>
          </div>
          <div v-else class="shelf-empty"><b>按顺序添加卡片</b><span>多台设备同时执行，全部成功后进入下一步</span></div>
          <footer>
            <span :class="{ failed: batch.failed || (!batch.active && startBlock) }" role="status" :title="summary">{{ summary }}</span>
            <button v-if="batch.active" :disabled="cancelPending" @click="cancelSequence">取消后续</button>
            <button v-else class="shelf-run" :disabled="!steps.length || !!startBlock" :title="startBlock || selected.map(labelOf).join('、')" @click="startSequence">运行组合</button>
          </footer>
        </article>
      </section>
    </Transition>
  </Teleport>
</template>
