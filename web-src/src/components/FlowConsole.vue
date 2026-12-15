<script lang="ts">
import { computed, defineComponent, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { state } from "@/stores/core";
import { autoConsole, consoleState, loadConsole, setConsoleMode, type ConsoleMode } from "@/lib/consoleState";
import { batch, cancelPending, cancelSequence, viewingBatch } from "@/actions/sequence";
import { useConsoleStatus } from "@/lib/consoleStatus";
import StepsPanel from "./StepsPanel.vue";
import LogPanel from "./LogPanel.vue";

const MODE_ORDER: ConsoleMode[] = ["folded", "half", "full", "inline"];

/** 执行序列 + 运行日志。
 *
 *  DOM 结构和原来完全一样（同一个 .flow 里两块面板），变的只是「它在哪」：
 *  抽屉档位下用 <Teleport to="body" :disabled> 把同一个节点搬到 body 下做
 *  position:fixed —— 必须搬出去，因为 .shell 的入场动画（translate）和
 *  页面切换过渡（transform）都会给 position:fixed 造出新的包含块，
 *  留在原地的话抽屉会被卷走。:disabled 保证档位来回切时面板不重挂，
 *  refs.stepsEl / refs.logEl（自动滚到底、步骤滚进视野）始终指向同一个元素。
 *
 *  停靠页面（inline）时 :disabled=true，节点原地不动，grid-area: flow 照常生效。
 *
 *  折叠/半开/全开之间改为高度过渡（不再 display:none 硬切），
 *  顶边多了一个可上下拖动的把手（松手吸附到最近档位），
 *  右侧档位切换是一组带滑动指示块的胶囊按钮。 */
export default defineComponent({
  name: "FlowConsole",
  components: { StepsPanel, LogPanel },
  setup() {
    loadConsole();

    const mode = computed<ConsoleMode>(() => consoleState.mode);
    const { busy, statusText, tone, progressPct, toggle } = useConsoleStatus();

    /* 运行开始/结束自动升降档。watch 只在翻转的那一刻触发一次。 */
    watch(busy, (on) => autoConsole(on), { immediate: true });

    // 等高度动画结束后只测量一次。切档或卸载时作废上一次回调。
    let revealVersion = 0;
    function cancelReveal(): void { revealVersion++; }
    async function scheduleReveal(): Promise<void> {
      const version = ++revealVersion;
      if (mode.value !== "half" && mode.value !== "full") return;
      const transitions = bodyEl.value?.getAnimations() ?? [];
      await Promise.allSettled(transitions.map(animation => animation.finished));
      if (version === revealVersion && dragH.value === null) revealRecent();
    }
    function revealRecent(): void {
      if (mode.value !== "half" && mode.value !== "full") return;
      const flow = document.querySelector<HTMLElement>(".flow");
      const recent = document.querySelector<HTMLElement>(".recentbar");
      if (!flow || !recent) return;
      const f = flow.getBoundingClientRect();
      const r = recent.getBoundingClientRect();
      if (r.height <= 0 || f.height <= 0) return;
      const overlap = r.bottom - (f.top - 14);
      if (overlap <= 0) return;
      const max = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const next = Math.min(max, Math.ceil(window.scrollY + overlap));
      if (next <= window.scrollY + 1) return;
      window.scrollTo({ top: next, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
    }
    watch(mode, () => {
      void nextTick(scheduleReveal);
    });
    onBeforeUnmount(cancelReveal);

    /* ── 档位胶囊：滑动指示块跟着当前档位走 ───────────────────── */
    const thumbIndex = computed(() => Math.max(0, MODE_ORDER.indexOf(mode.value)));
    const expanded = computed(() => mode.value === "half" || mode.value === "full");
    /* ── 顶边把手：按住上下拖，松手吸附到最近的档位 ──────────── */
    const bodyEl = ref<HTMLElement | null>(null);
    const dragH = ref<number | null>(null);
    let dragging = false;
    let dragStartY = 0;
    let dragStartH = 0;

    const halfPx = (): number => 250;
    const fullPx = (): number => Math.round(window.innerHeight * 0.46);

    function onGripDown(e: PointerEvent): void {
      if (mode.value === "inline" || e.button !== 0) return;
      cancelReveal();
      dragging = true;
      dragStartY = e.clientY;
      dragStartH = bodyEl.value ? bodyEl.value.getBoundingClientRect().height : expanded.value ? halfPx() : 0;
      dragH.value = dragStartH;
      try {
        (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
      } catch {
        /* 个别环境不支持指针捕获，退化成普通拖动 */
      }
      e.preventDefault();
    }
    function onGripMove(e: PointerEvent): void {
      if (!dragging) return;
      const max = Math.max(halfPx(), fullPx());
      const next = dragStartH + (dragStartY - e.clientY);
      dragH.value = Math.max(0, Math.min(max, Math.round(next)));
    }
    function onGripUp(e: PointerEvent): void {
      if (!dragging) return;
      dragging = false;
      const h = dragH.value ?? 0;
      try {
        (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
      } catch {
        /* 指针已经丢了也没关系 */
      }
      dragH.value = null;
      const mid = (halfPx() + fullPx()) / 2;
      const next: ConsoleMode = h < 90 ? "folded" : h < mid ? "half" : "full";
      if (next !== mode.value) setConsoleMode(next);
    }
    function onGripCancel(): void {
      dragging = false;
      dragH.value = null;
    }

    const bodyStyle = computed(() => (dragH.value === null ? undefined : { height: dragH.value + "px" }));
    const bodyShut = computed(() => (dragH.value !== null ? dragH.value < 16 : mode.value === "folded"));
    const bodyInert = computed(() => mode.value === "folded" && dragH.value === null);

    return {
      state,
      mode,
      batch, cancelPending, cancelSequence, viewingBatch,
      statusText,
      tone,
      busy,
      pick: setConsoleMode,
      toggle,
      expanded,
      thumbIndex,
      progressPct,
      bodyEl,
      bodyStyle,
      bodyShut,
      bodyInert,
      dragH,
      onGripDown,
      onGripMove,
      onGripUp,
      onGripCancel,
    };
  },
});
</script>

<template>
  <Teleport to="body" :disabled="mode === 'inline'">
    <section v-show="state.dockPage === 'trigger'" id="execution-console" :inert="mode === 'folded'" class="flow" :class="[`console-${mode}`, { 'is-drag': dragH !== null }]" aria-label="执行序列与运行日志">
      <span
        v-if="mode !== 'inline'"
        class="console-grip"
        role="separator"
        aria-orientation="horizontal"
        aria-label="拖动调整控制台高度，双击展开或收起"
        title="上下拖动调整高度 · 双击展开/收起"
        @pointerdown="onGripDown"
        @pointermove="onGripMove"
        @pointerup="onGripUp"
        @pointercancel="onGripCancel"
        @dblclick="toggle"
      ><i /></span>
      <header class="console-bar">
        <span class="console-title">
          <i class="console-dot" :class="tone" aria-hidden="true" />
          <b>执行控制台</b>
          <span class="console-card">{{ state.selected?.title || "未选择卡片" }}</span>
        </span>
        <span class="console-status" :class="tone">{{ statusText }}</span>
        <span v-if="state.countdown" class="console-count" :class="{ live: state.countdownLive }">{{ state.countdown }}</span>
        <span class="console-spacer" />
        <button
          v-if="mode !== 'inline'"
          type="button"
          class="console-toggle"
          :class="{ open: expanded }"
          :title="expanded ? '收起控制台' : '展开控制台'"
          :aria-expanded="expanded"
          @click="toggle"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 14.5 12 8.5l6 6" /></svg>
        </button>
        <span class="console-acts" role="group" aria-label="控制台显示方式">
          <i class="console-thumb" :style="{ transform: `translateX(${thumbIndex * 100}%)` }" aria-hidden="true" />
          <button type="button" class="console-btn" :class="{ on: mode === 'folded' }" @click="pick('folded')">折叠</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'half' }" @click="pick('half')">半开</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'full' }" @click="pick('full')">全开</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'inline' }" title="把步骤和日志放回页面里（原来的样子），之后不再自动开关抽屉" @click="pick('inline')">停靠页面</button>
        </span>
        <i class="console-prog" :class="{ live: busy }" :style="{ width: busy ? progressPct + '%' : '0%' }" aria-hidden="true" />
      </header>
      <div v-if="viewingBatch" class="console-sequence">
        <span>组合任务 · {{ batch.message }}</span>
        <button type="button" :disabled="cancelPending" @click="cancelSequence">取消后续</button>
      </div>
      <div ref="bodyEl" class="flow-body" :class="{ shut: bodyShut }" :style="bodyStyle" :inert="bodyInert">
        <StepsPanel />
        <LogPanel />
      </div>
    </section>
  </Teleport>
</template>