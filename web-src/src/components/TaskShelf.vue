<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { ui } from "@/lib/interface";
import { state } from "@/stores/core";
import { consoleState } from "@/lib/consoleState";
import { isBusy, toggleFavorite, trySelect } from "@/actions/catalog";
import { previewUrl } from "@/actions/cards";
import { iconBody } from "@/lib/icons";
import { cardLabel } from "@/lib/env";
import { addStep, batch, moveStep, shelfTab, steps, targets } from "@/actions/sequence";
const docked = computed(() => consoleState.mode === "inline");
const cards = computed(() => new Map(state.scenarios.map(s => [s.id, s])));
const favorites = computed(() => state.favorites.flatMap(id => cards.value.get(id) ?? []));
const rows = ref<HTMLElement>();
const shown = computed(() => state.dockPage === "trigger" && (!docked.value || !!shelfTab.value));
const selected = computed(() => batch.active ? batch.devices : targets.value);
const summary = computed(() => batch.message || (selected.value.length ? "已选 " + selected.value.length + " 台设备" : "尚未选择设备"));
function choose(id: string) {
  if (isBusy()) return;
  trySelect(id);
  shelfTab.value = null;
  document.querySelector(".stage")?.scrollIntoView({ block: "nearest" });
}
function close(e: KeyboardEvent) {
  if (e.key === "Escape" && shelfTab.value && !ui.dialog) {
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
      <section v-if="shown" class="task-shelf" :class="{ floating: docked }" aria-label="收藏和任务队列">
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
                <small v-if="cardLabel(card)" class="shelf-env" :class="'env-' + card.env">{{ cardLabel(card) }}</small>
              </button>
              <button class="shelf-heart" :title="'取消收藏 ' + card.title" @click="toggleFavorite(card.id)">♥</button>
              <button :disabled="batch.active" :title="'加入任务队列 · ' + card.title" @click="addStep(card.id)">＋</button>
            </div>
          </div>
          <div v-else class="shelf-empty">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h12v17l-6-4-6 4Z M9 10h6 M12 7v6"/></svg>
            <b>把常用卡片放在这里</b>
            <span>点卡片上的心形收藏，点 ＋ 加入队列</span>
          </div>
        </article>
        <article v-if="!docked" id="shelf-tasks" class="shelf-pane">
          <header>
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/><path d="M10 6h6q2 0 2 2v6M14 18H8q-2 0-2-2v-6"/></svg>
            <h3>任务队列</h3><small>{{ steps.length }}</small>
            <button :disabled="batch.active || !state.selected" :title="'保留当前参数 · ' + state.selected?.title" @click="state.selected && addStep(state.selected.id)">＋ 加入当前</button>
          </header>
          <div v-if="steps.length" ref="rows" class="shelf-list">
            <div v-for="(step,i) in steps" :key="i" class="shelf-row" :class="{ current: batch.index === i }">
              <small>{{ i + 1 }}</small>
              <button class="shelf-choice" @click="ui.dialog = 'tasks'">
                <img v-if="previewUrl(step.id, 96)" :src="previewUrl(step.id, 96)" alt="" />
                <span>{{ cards.get(step.id)?.title || step.id }}</span>
              </button>
              <button v-if="!batch.active" :title="'移除第 ' + (i + 1) + ' 步'" @click="moveStep(i, 0)">×</button>
            </div>
          </div>
          <div v-else class="shelf-empty">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h11M9 12h11M9 18h7M4 6h.3M4 12h.3M4 18h.3"/></svg>
            <b>卡片按顺序运行</b><span>选择多台手机，同一步可同时执行</span>
          </div>
          <footer>
            <span :class="{ failed: batch.failed }" role="status" :title="summary">{{ summary }}</span>
            <button type="button" class="shelf-run" aria-haspopup="dialog" @click="ui.dialog = 'tasks'">
              {{ batch.active ? '查看进度' : '打开任务中心' }} ↗
            </button>
          </footer>
        </article>
      </section>
    </Transition>
  </Teleport>
</template>
