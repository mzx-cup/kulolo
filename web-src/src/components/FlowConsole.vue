<script lang="ts">
import { computed, defineComponent, ref, watch } from "vue";
import { state } from "@/stores/core";
import { autoConsole, consoleState, loadConsole, setConsoleMode, type ConsoleMode } from "@/lib/consoleState";
import { batch, cancelPending, cancelSequence, steps, viewingBatch } from "@/actions/sequence";
import { useConsoleStatus } from "@/lib/consoleStatus";
import { ui } from "@/lib/interface";
import LiquidProgress from "./LiquidProgress.vue";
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
  components: { StepsPanel, LogPanel, LiquidProgress },
  setup() {
    loadConsole();

    const mode = computed<ConsoleMode>(() => consoleState.mode);
    const { busy, statusText, tone, progressPct, toggle } = useConsoleStatus();

    /* 运行开始/结束自动升降档。watch 只在翻转的那一刻触发一次。 */
    watch(busy, (on) => autoConsole(on), { immediate: true });

    const thumbIndex = computed(() => Math.max(0, MODE_ORDER.indexOf(mode.value)));
    const expanded = computed(() => mode.value === "half" || mode.value === "full");
    /* ── 顶边把手：按住上下拖，松手吸附到最近的档位 ──────────── */
    const bodyEl = ref<HTMLElement | null>(null);
    const dragH = ref<number | null>(null);
    let dragging = false;
    let dragStartY = 0;
    let dragStartH = 0;

    const small = () => window.matchMedia("(max-width: 900px)").matches;
    const halfPx = () => small() ? Math.min(286, innerHeight * .36) : Math.max(173, Math.min(270, innerHeight - 685));
    const fullPx = () => small() ? Math.min(innerHeight * .62, innerHeight - 250) : innerHeight * .46;
    const panel = ref("steps");

    function onGripDown(e: PointerEvent): void {
      if (mode.value === "inline" || e.button !== 0) return;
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
      state, ui, panel,
      mode,
      batch, cancelPending, cancelSequence, steps, viewingBatch,
      statusText,
      tone,
      busy,
      pick: setConsoleMode,
      toggle,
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
          <span class="console-card" :title="state.selected?.title">{{ state.selected?.title || "未选择卡片" }}</span>
        </span>
        <span class="console-status" :class="tone">{{ statusText }}<template v-if="busy"> · 约 {{ progressPct }}%</template></span>
        <span v-if="state.countdown" class="console-count" :class="{ live: state.countdownLive }">{{ state.countdown }}</span>
        <span class="console-spacer" />
        <span class="console-acts" role="group" aria-label="控制台显示方式">
          <i class="console-thumb" :style="{ transform: `translateX(${thumbIndex * 100}%)` }" aria-hidden="true" />
          <button type="button" class="console-btn" :class="{ on: mode === 'folded' }" @click="pick('folded')">折叠</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'half' }" @click="pick('half')">半开</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'full' }" @click="pick('full')">全开</button>
          <button type="button" class="console-btn" :class="{ on: mode === 'inline' }" title="把步骤和日志放回页面里，可在界面设置中重新启用自动展开" @click="pick('inline')">停靠页面</button>
        </span>
        <LiquidProgress v-if="busy || progressPct" class="console-meter" label="当前手机的运行进度"
          :value="state.progress" :tone="tone" :active="busy && !state.paused" :estimated="busy" />
      </header>
      <div v-if="viewingBatch" class="console-sequence">
        <button type="button" @click="ui.dialog = 'tasks'">任务队列 ↗</button>
        <span>{{ batch.message }}</span>
        <button v-if="batch.index + 1 < steps.length" type="button" :disabled="cancelPending" @click="cancelSequence">取消后续</button>
      </div>
      <div class="console-sections" role="group" aria-label="控制台内容">
        <button type="button" :aria-pressed="panel === 'steps'" @click="panel = 'steps'">执行步骤</button>
        <button type="button" :aria-pressed="panel === 'logs'" @click="panel = 'logs'">日志 {{ state.logs.length }}</button>
      </div>
      <div ref="bodyEl" class="flow-body" :class="{ shut: bodyShut, 'show-logs': panel === 'logs' }" :style="bodyStyle" :inert="bodyInert">
        <StepsPanel />
        <LogPanel />
      </div>
    </section>
  </Teleport>
</template>
