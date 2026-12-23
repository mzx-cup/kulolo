<script lang="ts">
import { computed, defineComponent, nextTick, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from "vue";
import { state } from "@/stores/core";
import type { ScenarioParam, ScenarioView } from "@/types/api";
import { currentVisible, trySelect, isFavorite, toggleFavorite, isBusy } from "@/actions/catalog";
import { iconBody } from "@/lib/icons";
import { pad2 } from "@/lib/format";
import { openCardZoom, previewUrl } from "@/actions/cards";
import { isInlineParam, setParam, specValue as specVal } from "@/actions/params";
import { oobeBlockReason, oobeBlockLabel } from "@/actions/oobe";
import { cardLabel } from "@/lib/env";
import { capsOf, labelOf, primarySerial } from "@/actions/multi";
import { runScenario, pauseOrResume } from "@/actions/run";
import { toast } from "@/actions/toast";
import { reduceMotion } from "@/lib/interface";
import LiquidProgress from "./LiquidProgress.vue";
import SelectMenu from "@/components/SelectMenu.vue";
import { decideStageWheel, type StageWheelDecision } from "@/lib/wheelPolicy";

/** 舞台内一次展示一个场景。拖动、滚轮、方向键与页码选择器使用同一份筛选结果。 */
// 手势移动 UNIT 像素，卡面滑动一整页。
const UNIT = 300;
const FLICK_VEL = 0.45;  // 甩动速度阈值（px/ms）
const DRAG_SOFT = 320;   // 超过后开始「橡皮筋」阻尼
const DRAG_MAX = 560;    // 单次拖拽的硬上限
const SETTLE_MS = 380;

interface DeckItem {
  key: string;
  card: ScenarioView;
  /** 该卡在环形列表里的绝对下标（可为负 / 越界，cardAt 会回绕） */
  slot: number;
  shift: string;
  art: string;
}

export default defineComponent({
  name: "ScenarioStage",
  components: { SelectMenu, LiquidProgress },
  setup() {
    const list = computed<ScenarioView[]>(() => currentVisible());
    const failedArt = reactive(new Set<string>());

    /** 已「提交」的中心卡下标（相对 list）。拖拽时不改，松手落位后才更新。 */
    const index = ref(0);
    /** 拖拽横向位移（px）。和 index 一起决定视觉中心。 */
    const dragX = ref(0);
    const dragging = ref(false);
    /** 切换动画中，下一次手势可接续当前偏移。 */
    const settling = ref(false);
    const stageEl = ref<HTMLElement | null>(null);

    let dragStartX = 0;
    let dragStartY = 0;
    /** 本次拖拽的位移基准（px）：正常情况下是 0；若在落位动画途中按下，
     *  则是卡片当时的真实位移，拖拽从这个位置继续累加，不会瞬移。 */
    let dragBaseX = 0;
    let dragActive = false;
    let pointerId: number | null = null;
    let horizLocked = false;
    const velSamples: { x: number; t: number }[] = [];
    let releaseVel = 0;
    let settleTimer: number | null = null;
    const count = computed(() => list.value.length);
    const pos = computed(() => (count.value ? `${pad2(index.value + 1)} / ${pad2(count.value)}` : "0 / 0"));
    const jumpOptions = computed(() => list.value.map((card, i) => ({
      v: card.id, t: `${pad2(i + 1)}  ${card.title}`,
    })));
    const center = computed<ScenarioView | null>(() => list.value[index.value] ?? null);

    /** 环形取第 slot 张卡（slot 可为负 / 越界）。 */
    function cardAt(slot: number): ScenarioView | null {
      const n = count.value;
      if (n === 0) return null;
      return list.value[((slot % n) + n) % n] ?? null;
    }

    /** 视觉中心（连续值，卡位单位）。拖拽往左 → 值增大 → 后一张卡进中央。 */
    const visualC = computed(() => index.value - dragX.value / UNIT);

    // 邻页留在视口外预载，手势越过半页时替换最远端的卡片。
    const deck = computed<DeckItem[]>(() => {
      const n = count.value;
      if (n === 0) return [];
      if (n === 1) {
        const card = list.value[0];
        return [{ key: card.id, card, slot: 0, shift: "0%", art: previewUrl(card.id, 384) }];
      }
      const base = Math.round(visualC.value);
      const items: DeckItem[] = [];
      for (let k = -1; k <= 1; k++) {
        const slot = base + k;
        const card = cardAt(slot);
        if (!card) continue;
        const d = slot - visualC.value;
        // 只命中两项时左右邻居是同一张卡，用槽位区分两个实例。
        items.push({
          key: n === 2 ? String(slot) : card.id, card, slot,
          shift: `${(d * 100).toFixed(3)}%`, art: previewUrl(card.id, 384),
        });
      }
      return items;
    });

    /** 分组强调色 */
    const tone = computed(() => {
      if (!center.value) return "var(--tone-amber)";
      const g = state.groups.find((x) => x.name === center.value?._group);
      return g?.tone ?? "var(--tone-amber)";
    });

    /* 角标只数「还在浮层里」的参数：触发语言与第几次触发已经搬到卡片上了，
       再算进来会让人以为浮层里还有两项没看到。 */
    const paramCount = computed(
      () => (center.value?.params ?? []).filter((p) => !isInlineParam(p)).length,
    );
    const favorited = computed(() => (center.value ? isFavorite(center.value.id) : false));
    const runningThis = computed(() => state.running && state.selected?.id === center.value?.id);
    const runLabel = computed(() => (runningThis.value ? "运行中" : state.runLabel));

    function isCenterSlot(it: DeckItem): boolean {
      return it.slot === index.value;
    }

    /** 取某张卡里的一个参数定义（没有就 null） */
    function paramOf(card: ScenarioView | null, key: string): ScenarioParam | null {
      return card?.params?.find((p) => p.key === key) ?? null;
    }

    /** 收藏按钮上方那一行要显示哪个参数：
     *  后端显式标了 `inline: true` 的 select 参数优先（省存储卡就是「存储档位」），
     *  否则退回「第几次触发」（只有带频控的卡才有）。都没有就整行不渲染。 */
    function inlineTopOf(it: DeckItem): ScenarioParam | null {
      const params = it.card?.params ?? [];
      const custom = params.find((p) => p.inline === true && p.type === "select");
      if (custom) return custom;
      return paramOf(it.card, "trigger_no");
    }

    /** 「触发语言」：后端给每张卡都补了这一项（恒为 params 的最后一项） */
    function localeOf(it: DeckItem): ScenarioParam | null {
      return paramOf(it.card, "locale");
    }

    /** 下拉选项转成 SelectMenu 认的形状（v 一律字符串化） */
    function optsOf(p: ScenarioParam | null): { v: string; t?: string }[] {
      return (p?.options ?? []).map((o) => ({ v: String(o.v), t: o.t }));
    }

    /** 这张卡某个行内参数的当前值：选中卡读编辑态，其它卡用自己的默认值。
     *  （侧卡也在渲染同一套控件，不能让它们显示成选中卡的值） */
    function inlineValue(it: DeckItem, p: ScenarioParam | null): string {
      if (!p) return "";
      const isSel = it.card.id === state.selected?.id;
      const live = isSel ? state.params[p.key] : undefined;
      return live ?? String(p.value ?? p.options?.[0]?.v ?? "");
    }

    /** 仅对当前选中卡写入行内参数。 */
    function onInlineSelect(it: DeckItem, key: string, value: string): void {
      if (!isCenterSlot(it)) return;
      if (it.card.id !== state.selected?.id) return;
      setParam(key, value);
    }

    /** 同步 state.selected 到轮播索引（外部点分类/最近/搜索都走这里）。
     *  拖拽 / 落位动画期间不碰 dragX，否则会把「松手回弹」动画打断。 */
    function syncIndex(): void {
      const cur = state.selected?.id;
      const i = cur ? list.value.findIndex((s) => s.id === cur) : -1;
      if (i !== -1) {
        index.value = i;
      } else if (list.value.length) {
        index.value = 0;
        const first = list.value[0];
        if (first && first.id !== state.selected?.id && !state.running && !state.starting) {
          trySelect(first.id);
        }
      }
      if (!dragging.value && !settling.value) dragX.value = 0;
    }

    watch(
      () => [state.activeFilter, state.query, state.selected?.id] as const,
      () => syncIndex(),
    );
    watch(list, () => syncIndex());

    function resist(v: number): number {
      const sign = v < 0 ? -1 : 1;
      const abs = Math.abs(v);
      if (abs <= DRAG_SOFT) return v;
      const extra = (abs - DRAG_SOFT) * 0.35;
      return sign * Math.min(DRAG_MAX, DRAG_SOFT + extra);
    }

    function onPointerDown(e: PointerEvent): void {
      if (count.value < 2) return;
      /* 落位动画进行中也允许按下开始拖：手落下去的瞬间卡片正滑到一半，
         这里把它「接住」—— 记下当前肉眼位置作为拖拽起点（dragBaseX），
         后面所有位移都从这个位置累加，卡片不会瞬移回原位。
         不再直接 return 锁死：那会让「点了切换想马上拖」感觉被卡住。 */
      const wasSettling = settling.value;
      /* 运行中禁止拖动切卡：左侧目录的 trySelect 已经拦住了，但拖拽这里
         如果不拦，卡片照样会滑走、index 也会变，只是最后选择被拒 ——
         表现就是「左侧点不动、中间却还能切」。这里和目录保持同一道门禁。 */
      if (isBusy()) return;
      if (e.button !== 0) return;
      const t = e.target as HTMLElement | null;
      // 交互控件自行处理点击，不把 pointerup 捕获到轮播上。
      if (t?.closest("a, button, input, select, textarea, .stage-actions, .stage-paramline")) return;

      /* 接住未完成的落位动画：解除锁定、停掉计时器，并记住卡片当前的真实位移。 */
      dragBaseX = wasSettling ? currentOffsetPx() : 0;
      if (wasSettling) {
        if (settleTimer !== null) {
          clearTimeout(settleTimer);
          settleTimer = null;
        }
        settling.value = false;
      }

      dragActive = true;
      horizLocked = false;
      dragging.value = true;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
      dragX.value = dragBaseX;
      releaseVel = 0;
      velSamples.length = 0;
      velSamples.push({ x: e.clientX, t: performance.now() });
      pointerId = e.pointerId;
      const el = e.currentTarget as HTMLElement;
      /* setPointerCapture 在指针已失效时会抛 NotFoundError（例如合成事件、
         或按下的同一帧指针被系统取消）。它抛在 dragging=true 之后，一旦冒出去
         整个轮播就永远停在「拖拽中」—— 再也切不了卡。这里吞掉异常即可：
         拿不到指针捕获只影响「手指移出视口后是否继续跟手」，不影响拖拽本身。 */
      try {
        el.setPointerCapture?.(e.pointerId);
      } catch {
        /* 忽略：无捕获也能正常拖拽，松手由 window pointerup 兜底 */
      }
      el.classList.add("dragging");
    }

    function onPointerMove(e: PointerEvent): void {
      if (!dragActive) return;
      if (pointerId !== null && e.pointerId !== pointerId) return;
      const dx = e.clientX - dragStartX;
      const dy = e.clientY - dragStartY;
      if (!horizLocked) {
        if (Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
        if (Math.abs(dy) > Math.abs(dx) * 1.2) {
          dragActive = false;
          dragging.value = false;
          dragX.value = dragBaseX;
          (e.currentTarget as HTMLElement).classList.remove("dragging");
          return;
        }
        horizLocked = true;
      }
      /* 位移 = 拖拽基准 + 本次手指位移（带阻尼）。
         基准通常为 0；若是在落位动画途中按下接管的，基准就是卡片当时
         的真实位置 —— 于是卡片从「现在的位置」继续跟手，不会瞬移。 */
      dragX.value = dragBaseX + resist(dx);
      const now = performance.now();
      velSamples.push({ x: e.clientX, t: now });
      if (velSamples.length > 5) velSamples.shift();
    }

    function finishDrag(): void {
      if (!dragActive) return;
      dragActive = false;
      horizLocked = false;
      dragging.value = false;
      const dx = dragX.value;
      const pid = pointerId;
      pointerId = null;
      const el = stageEl.value;
      el?.classList.remove("dragging");
      if (pid !== null) el?.releasePointerCapture?.(pid);

      if (velSamples.length >= 2) {
        const first = velSamples[0];
        const last = velSamples[velSamples.length - 1];
        const dt = last.t - first.t;
        releaseVel = dt > 0 ? (last.x - first.x) / dt : 0;
      }

      const absVel = Math.abs(releaseVel);

      /* 真正的拖拽：视觉中心 = index - dx/UNIT，与按下位置无关。
         （往右拖 dx>0 → 视觉中心减小 → 前一张进中央。） */
      const target = Math.round(index.value - dx / UNIT);
      let steps = target - index.value;

      const flick = absVel >= FLICK_VEL ? (releaseVel < 0 ? 1 : -1) : 0;
      if (steps === 0 && flick !== 0) steps = flick;

      animateTo(steps, dx);
    }

    function onPointerUp(e: PointerEvent): void {
      if (!dragActive) return;
      if (pointerId !== null && e.pointerId !== pointerId) return;
      finishDrag();
    }

    function onGlobalPointerUp(): void {
      if (!dragActive) return;
      finishDrag();
    }

    /** 读当前**实际**渲染出来的横向位移（px），用于动画途中被打断时的接续。
     *
     *  dragX 只是个目标值：落位动画一开始它就立刻被设成 0，真正的位置由 CSS
     *  在 .42s 内插值出来。此时若直接按 dragX(=0) 接续下一次切换，卡片会从
     *  「屏幕上现在的位置」瞬移到「理论上的原位」再开始滑 —— 就是连点时那种
     *  「咯噔一下」。所以这里读 computed translate，拿到肉眼看到的真实偏移。 */
    function currentOffsetPx(): number {
      if (!stageEl.value) return 0;
      const el = stageEl.value.querySelector<HTMLElement>(
        `.stage-card[data-slot="${index.value}"]`,
      );
      if (!el) return 0;
      const t = getComputedStyle(el).translate;
      const x = parseFloat(t);
      if (!Number.isFinite(x)) return 0;
      return x * UNIT / (t.includes("%") ? 100 : el.offsetWidth || 1);
    }

    // 拖拽过半时参与布局的卡就变了，松手提交的选中项有时要晚一帧。
    // 更新前读屏幕上的高度，等说明折叠按钮等渲染完再测自然高度。只在切卡时
    // 临时插值，动画结束后仍由内容撑开，展开说明、运行进度和窗口缩放不受限。
    let heightTween: Animation | undefined;
    let heightGoal = 0;
    function stopHeightTween() {
      heightTween?.cancel();
      heightTween = undefined;
      stageEl.value?.parentElement?.style.removeProperty("height");
    }
    watch([
      () => cardAt(Math.round(visualC.value))?.id,
      () => center.value?.id,
    ], (_, __, cleanup) => {
      const frame = stageEl.value?.parentElement;
      if (!frame?.isConnected || reduceMotion.value) return;
      const from = frame.offsetHeight;
      // 在 Vue 换掉参与布局的卡片前固定外框，防止浏览器在动画首帧前先展示终点。
      frame.style.height = from + "px";
      let stale = false;
      cleanup(() => { stale = true; });
      void nextTick(() => {
        if (stale || !frame.isConnected || reduceMotion.value) return;
        // 松手只改变选中项、目标高度不变时，保留拖拽中已开始的动画。
        const viewport = stageEl.value;
        if (!viewport) return;
        // viewport 从标题栏下方开始，外框为 border-box，上下边框计入目标高度。
        const to = viewport.offsetTop + viewport.offsetHeight + frame.clientTop * 2;
        if (heightTween?.playState === "running" && heightGoal === to) return;
        if (!from || !to || Math.abs(to - from) < 2) return stopHeightTween();
        heightTween?.cancel();
        heightGoal = to;
        const tween = frame.animate(
          [{ height: from + "px" }, { height: to + "px" }],
          { duration: SETTLE_MS, easing: "cubic-bezier(.36,.22,.26,1)", fill: "both" },
        );
        heightTween = tween;
        tween.onfinish = () => {
          if (heightTween === tween) stopHeightTween();
        };
      });
    });
    watch(reduceMotion, stopHeightTween);
    onDeactivated(stopHeightTween);
    onBeforeUnmount(stopHeightTween);

    // 搜索、点列表和跨页跳转也有入场效果。拖动和方向键继续使用连续位移。
    watch(() => center.value?.id, (id, last, cleanup) => {
      if (!id || !last || !stageEl.value || reduceMotion.value) return;
      const card = stageEl.value.querySelector<HTMLElement>(".stage-card.is-center");
      if (!card) return;
      const direction = index.value < list.value.findIndex(s => s.id === last) ? -1 : 1;
      const sliding = settling.value;
      const animations: Animation[] = [];
      const enter = (selector: string, from: string, duration: number, delay = 0) => {
        const el = card.querySelector(selector);
        if (!el) return;
        animations.push(el.animate([
          { opacity: .22, transform: from },
          { opacity: 1, transform: "none" },
        ], { duration, delay, easing: "cubic-bezier(.17,.82,.23,1)", fill: "backwards" }));
      };
      enter(".stage-card-glyph img", "perspective(650px) rotateY(" + (direction * 21) + "deg) scale(.84)", 490, 22);
      enter(".stage-orbit", "scale(.76) rotate(" + (direction * 14) + "deg)", 540);
      if (!sliding) {
        enter(".stage-card-body", "translateX(" + direction * 22 + "px)", 330);
        enter(".stage-options", "translateY(9px)", 300, 44);
        enter(".stage-actions", "translateY(8px)", 320, 68);
      }
      cleanup(() => animations.forEach(a => a.cancel()));
    }, { flush: "post" });

    function endSettle(): void {
      settling.value = false;
      measureDescs();
      flushWheel();
    }

    /** 动画切换 |steps| 张（steps 为 0 表示回弹原位），并让 deck 平滑滑到新中心。
     *
     *  视觉中心 visualC = index - dragX / UNIT。落位时先把 index 跳到目标、
     *  同时把 dragX 设成「steps*UNIT + 当前残余位移 fromDx」，这样 visualC 在
     *  提交的瞬间**保持不变**（无跳变）；随后把 dragX 过渡回 0，deck 就从
     *  当前位置连续滑到新中心，不再有「先弹回去、再加载」的突兀感。
     *
     *  @param steps   目标中心相对当前 index 的偏移（卡位单位）
     *  @param fromDx  松手时的残余拖拽位移（px）；程序化切换传 0 */
    function animateTo(steps: number, fromDx = 0): void {
      const n = count.value;
      if (n === 0) return;
      /* 上一次落位动画还没结束就被再次触发（连点 / 快速滚轮）：
         此时卡片正处在「滑到一半」的位置，必须从它**肉眼所在的位置**接着滑，
         否则会先瞬移回原位再启动 —— 就是连点时的「咯噔一下」。
         读真实 translate 作为残余位移，视觉中心就能保持连续。 */
      const wasSettling = settling.value;
      if (settleTimer !== null) {
        clearTimeout(settleTimer);
        settleTimer = null;
      }
      if (wasSettling && steps !== 0 && fromDx === 0) fromDx = currentOffsetPx();
      const target = (index.value + steps + n * 100000) % n;
      if (reduceMotion.value) {
        dragging.value = false;
        dragX.value = 0;
        index.value = target;
        const card = list.value[target];
        if (card && card.id !== state.selected?.id) trySelect(card.id);
        endSettle();
        return;
      }
      settling.value = true;

      if (steps === 0) {
        /* 松手回弹：index 不变，只需把 dragX 过渡回 0。
           过渡已武装（finishDrag 里关掉了 dragging）。 */
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            dragX.value = 0;
            if (settleTimer !== null) clearTimeout(settleTimer);
            settleTimer = window.setTimeout(endSettle, SETTLE_MS);
          });
        });
        return;
      }

      /* 有位移：提交瞬间保持 visualC 连续。 */
      dragging.value = true;
      dragX.value = steps * UNIT + fromDx;
      index.value = target;
      const s = list.value[target];
      if (s && s.id !== state.selected?.id) trySelect(s.id);

      requestAnimationFrame(() => {
        dragging.value = false;
        requestAnimationFrame(() => {
          dragX.value = 0;
          if (settleTimer !== null) clearTimeout(settleTimer);
          settleTimer = window.setTimeout(endSettle, SETTLE_MS);
        });
      });
    }

    function stepTo(dir: number): void {
      if (count.value < 2) return;
      /* 只挡住「正在拖拽」（手指还按着，此时不该被程序改位置）。
         落位动画进行中**允许**再次切换：animateTo 会从卡片当前肉眼位置
         接着滑，连点/快速滚轮的手感是连续的，而不是被锁 580ms 干等。 */
      if (dragging.value) return;
      /* 运行中不许切卡（和拖拽、左侧目录同一道门禁） */
      if (isBusy()) return;
      animateTo(dir);
    }

    function onKey(dir: number): void {
      stepTo(dir);
    }

    function jumpTo(id: string): void {
      if (dragging.value || isBusy() || id === center.value?.id) return;
      trySelect(id);
    }

    /* 滚轮节流 + 排队：避免「快速滚动时第二次被 settling 锁挡掉」。
       wheel 事件是连续触发的（尤其触控板惯性滚动），一次滚动会来十几个
       deltaY。如果每次都在 settling 窗口里被丢弃，就会「滑不动」。
       这里把滚轮输入节流到 260ms 一次，落位动画期间记住最后方向，
       动画一结束立刻补上一次切换，手感连贯。 */
    let wheelThrottle = 0;
    let wheelPendingDir = 0;

    /* 滚轮切换的核心逻辑（被局部 @wheel 和全局 wheel 监听共用） */
    function handleWheelDir(dir: number): void {
      if (count.value < 2) return;
      /* 手指还按着时不动（拖拽优先），其余情况都允许立刻切换 ——
         落位动画进行中会从卡片当前位置接续，不再排队干等。 */
      if (dragging.value) {
        wheelPendingDir = dir;
        return;
      }
      const now = performance.now();
      if (now - wheelThrottle < 260) return;
      wheelThrottle = now;
      wheelPendingDir = 0;
      stepTo(dir);
    }

    /* 滚轮归属**只**由中央舞台（.stage-viewport 的 @wheel）裁决。
     *
     *  不做全局监听：鼠标在左侧分类、右侧日志、页面空白处仍按浏览器默认
     *  滚页面。鼠标一旦进了舞台，页面就不得跟着动：卡片本体/按钮/参数行
     *  → 切卡；折叠说明、展开按钮 → 只吞掉；展开的长说明和状态日志确实
     *  还能沿滚轮方向滚 → 让它们内部滚动，到边界再把滚轮截住，不能链到
     *  整页。运行中不切卡，但也必须拦截，否则滚轮又会把舞台卷走。
     *  判定拆在 lib/wheelPolicy.ts，方便离线单测和后续复用。 */
    function onWheel(e: WheelEvent): void {
      if (e.ctrlKey) return;   // 触控板捏合缩放仍交给浏览器
      const t = e.target instanceof Element ? e.target : null;
      const runState = t?.closest<HTMLElement>(".stage-runstate") ?? null;
      const desc = t?.closest<HTMLElement>(".stage-card-desc") ?? null;
      const descScrollable = Boolean(
        desc && desc.classList.contains("expanded") && desc.classList.contains("scrolls"),
      );
      const scrollBox = runState ?? (descScrollable ? desc : null);

      let decision: StageWheelDecision;
      if (scrollBox) {
        decision = decideStageWheel({
          deltaX: e.deltaX,
          deltaY: e.deltaY,
          nested: "scrollable",
          canScrollUp: scrollBox.scrollTop > 1,
          canScrollDown: scrollBox.scrollTop + scrollBox.clientHeight < scrollBox.scrollHeight - 1,
          locked: isBusy(),
        });
      } else if (desc || t?.closest(".stage-desc-more")) {
        decision = decideStageWheel({ deltaX: e.deltaX, deltaY: e.deltaY, nested: "static", locked: isBusy() });
      } else {
        decision = decideStageWheel({ deltaX: e.deltaX, deltaY: e.deltaY, nested: "none", locked: isBusy() });
      }

      if (decision.preventDefault) e.preventDefault();
      if (decision.direction !== 0) handleWheelDir(decision.direction);
    }

    /* 落位动画结束后，如果期间有滚轮输入排队，补一次切换 */
    function flushWheel(): void {
      if (wheelPendingDir !== 0 && !settling.value && !dragging.value) {
        const dir = wheelPendingDir;
        wheelPendingDir = 0;
        stepTo(dir);
      }
    }

    function onFav(): void {
      if (!center.value) return;
      toggleFavorite(center.value.id);
    }

    /* 打开参数浮层：顺手把这个按钮的视口矩形记进 state，浮层 Teleport 到
     * body 之后要按它算位置（挂卡片里会被 .stage-card 的 overflow 裁掉）。
     * 同一个按钮再点一次就收起，行为跟下拉菜单一致。 */
    function openParams(e?: MouseEvent): void {
      if (!center.value) return;
      if (state.paramsOpen && state.paramsAnchorId === center.value.id) {
        state.paramsOpen = false;
        return;
      }
      const el = (e?.currentTarget as HTMLElement | null) ?? null;
      const r = el?.getBoundingClientRect();
      state.paramsAnchor = r
        ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height }
        : null;
      state.paramsAnchorId = center.value.id;
      state.paramsOpen = true;
    }

    /* ── 描述展开 / 收起 ───────────────────────────────────────────
     * 卡片描述常常很长（触发方式那一大段），默认 4 行截断会以「…」结尾。
     *
     * 这里**只记「当前展开的是哪张卡」一个 id**，而不是一张 key→bool 的表。
     * 为什么换成这样：之前用 reactive<Record<id,bool>>，切卡后旧值仍留着，
     * 于是点「展开」时状态可能已经是 true —— 表现为「点了没反应 / 展开和收起
     * 高度一样」。单一 id 语义天然互斥：要么这张卡展开，要么没展开。
     * 切卡时由 watch 自动清空，保证每张卡都从收起态开始。 */
    const expandedDescId = ref<string>("");

    function isDescExpanded(id: string): boolean {
      return expandedDescId.value === id;
    }

    function toggleDesc(id: string): void {
      expandedDescId.value = expandedDescId.value === id ? "" : id;
    }

    /* 切换选中卡 → 收起上一张的展开态，避免状态串到新卡上 */
    watch(
      () => state.selected?.id,
      () => { expandedDescId.value = ""; },
    );

    /** 这段描述是否**真的**被截断了（需要「展开」按钮）。
     *
     *  不能按字符数猜：实测 90 字左右的中文在 410px 宽的卡里正好 4 行，按字数
     *  给按钮会出现「点了没变化」（内容本来就没超）。这里改成量 DOM：
     *  渲染后比较 scrollHeight 与 clientHeight，超出才显示按钮。
     *  用 ResizeObserver 跟随窗口尺寸变化重算。 */
    const descClamp: Record<string, boolean> = reactive({});
    let descObserver: ResizeObserver | null = null;

    // 正文随内容撑开舞台。只测量说明是否需折叠，避免以固定卡高裁掉结果和参数。
    function measureDescs(): void {
      if (!stageEl.value) return;
      for (const el of stageEl.value.querySelectorAll<HTMLElement>(".stage-card-desc")) {
        const id = el.dataset.descId;
        if (!id) continue;
        const full = el.scrollHeight;
        const collapsed = parseFloat(getComputedStyle(el).getPropertyValue("--desc-limit"));
        const cut = full > collapsed + 1;
        descClamp[id] = cut || isDescExpanded(id);
        el.style.setProperty("--desc-full", `${Math.min(300, full)}px`);
        el.classList.toggle("scrolls", full > 300);
        el.classList.toggle("clipped", cut && !isDescExpanded(id));
      }
    }

    function descIsLong(id: string): boolean {
      return Boolean(descClamp[id]);
    }

    onMounted(() => {
      descObserver = new ResizeObserver(measureDescs);
      if (stageEl.value) descObserver.observe(stageEl.value);
    });
    onBeforeUnmount(() => descObserver?.disconnect());
    watch([center, expandedDescId, list], measureDescs, { flush: "post" });

    /** 设备前置条件门禁：节日卡要 OOBE=中国、停电卡要 root。
     *  判断逻辑集中在 actions/oobe.ts，这里只取当前居中场景的原因/短文案。 */
    const runTarget = computed(() => {
      const serial = primarySerial();
      return state.devices.length > 1 && serial ? labelOf(serial) : undefined;
    });
    const viewCaps = computed(() => capsOf(state.selectedSerial));
    const oobeBlock = computed(() => oobeBlockReason(center.value, viewCaps.value));
    const oobeBlockTxt = computed(() => oobeBlockLabel(center.value, viewCaps.value));

    function onRun(): void {
      if (!center.value) return;
      if (state.runDisabled) return;
      if (center.value.wip_note) {
        toast(center.value.wip_note, true);
        return;
      }
      if (center.value.unsupported_note) {
        toast(center.value.unsupported_note, true);
        return;
      }
      if (oobeBlock.value) {
        toast(oobeBlock.value, true);
        return;
      }
      void runScenario();
    }

    /** 运行中才露出「暂停 / 取消」：只有正在跑的这场才有可暂停/可结束的东西。
     *  暂停态取 state.paused（poll 每轮同步，pause/resume 事件也会即时改）。 */
    const runningNow = computed(() => state.running || state.starting);

    function onPause(): void {
      if (!runningNow.value) return;
      void pauseOrResume();
    }

    function onStop(): void {
      if (!runningNow.value) return;
      state.stopOpen = true;   // ModalStop 挂在 App.vue，确认后走 stopRun()
    }

    onMounted(() => {
      syncIndex();
      window.addEventListener("pointerup", onGlobalPointerUp);
      window.addEventListener("blur", onGlobalPointerUp);
    });
    onBeforeUnmount(() => {
      dragActive = false;
      dragging.value = false;
      if (settleTimer !== null) clearTimeout(settleTimer);
      window.removeEventListener("pointerup", onGlobalPointerUp);
      window.removeEventListener("blur", onGlobalPointerUp);
    });

    return {
      state,
      list,
      index,
      count,
      pos,
      center,
      tone,
      paramCount,
      favorited,
      runningThis,
      runLabel, runTarget,
      dragging,
      settling,
      stageEl,
      deck,
      visualC,
      isCenterSlot,
      openCardZoom,
      failedArt,
      inlineTopOf,
      localeOf,
      optsOf,
      inlineValue,
      onInlineSelect,
      onPointerDown,
      onPointerMove,
      onPointerUp,
      onWheel,
      onKey,
      jumpOptions,
      jumpTo,
      onFav,
      openParams,
      onRun,
      runningNow,
      onPause,
      onStop,
      oobeBlock,
      oobeBlockTxt,
      isDescExpanded,
      toggleDesc,
      descIsLong,
      iconBody,
      cardLabel,
      specVal,
    };
  },
});
</script>

<template>
  <section
    class="stage reveal"
    :style="{ '--g-tone': tone }"
    aria-label="场景卡片轮播"
  >
    <div v-if="center" class="stage-head">
      <div class="stage-card-crumbs">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">
          <path d="M2.5 7.5 12 3l9.5 4.5L12 12zM2.5 12l9.5 4.5 9.5-4.5m-19 4.5L12 21l9.5-4.5"/>
        </svg>
        <span class="crumb-group">{{ center._group }}</span>
        <span v-if="cardLabel(center)" class="crumb-env" :class="'env-' + center.env">{{ cardLabel(center) }}</span>
      </div>
      <div class="stage-pos" aria-label="切换场景">
        <SelectMenu label="跳转到场景" search-placeholder="搜索当前列表" :options="jumpOptions"
          :model-value="center.id" :disabled="count < 2 || runningNow" @update:model-value="jumpTo">
          <template #value><span aria-live="polite">{{ pos }}</span></template>
        </SelectMenu>
        <button v-for="dir in [-1, 1]" :key="dir" type="button" class="icon-btn sm"
          :aria-label="dir < 0 ? '上一个场景' : '下一个场景'" :title="dir < 0 ? '上一个场景 (←)' : '下一个场景 (→)'"
          :disabled="count < 2 || runningNow" @click="onKey(dir)">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path :d="dir < 0 ? 'm12 5-5 5 5 5' : 'm8 5 5 5-5 5'"/>
          </svg>
        </button>
      </div>
    </div>

    <!-- 轮播舞台 -->
    <div
      ref="stageEl"
      class="stage-viewport"
      :class="{ dragging, settling }"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @wheel="onWheel"
    >
      <!-- 空状态 -->
      <div v-if="count === 0" class="stage-empty">
        <span class="stage-empty-glyph" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round">
            <circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.2 4.2M8.5 11h5" />
          </svg>
        </span>
        <p>{{ state.loading ? "正在载入场景…" : state.loadError || "没有匹配的场景" }}</p>
        <span v-if="!state.loading && !state.loadError">换个关键词，或看看别的分类</span>
      </div>

      <template v-else>
        <article
          v-for="it in deck"
          :key="it.key"
          class="stage-card is-deck"
          :class="{
            'is-center': isCenterSlot(it),
            'is-side': !isCenterSlot(it),
            'in-flow': it.slot === Math.round(visualC),
            'is-blocked': isCenterSlot(it) && Boolean(oobeBlock),
          }"
          :data-slot="it.slot"
          :data-card-id="it.card.id"
          :inert="!isCenterSlot(it)"
          :style="{ '--shift': it.shift }"
        >
          <div class="stage-art">
            <svg class="stage-orbit" viewBox="0 0 360 320" aria-hidden="true">
              <g stroke="currentColor" fill="none">
                <ellipse cx="180" cy="160" rx="177" ry="96" transform="rotate(-32 180 160)" opacity=".35"/>
                <ellipse cx="180" cy="160" rx="164" ry="112" transform="rotate(33 180 160)" opacity=".22" stroke-dasharray="3 6"/>
                <circle cx="180" cy="160" r="143" opacity=".14"/>
              </g>
              <g fill="currentColor">
                <path d="M56 54Q57 67 68 68Q57 69 56 82Q55 69 44 68Q55 67 56 54M303 200Q305 217 319 218Q305 219 303 236Q301 219 287 218Q301 217 303 200M277 30Q278 39 285 40Q278 41 277 50Q276 41 269 40Q276 39 277 30"/>
                <circle cx="320" cy="80" r="4"/><circle cx="43" cy="243" r="3"/>
                <circle cx="311" cy="154" r="2"/><circle cx="99" cy="34" r="2"/>
                <circle cx="16" cy="155" r="1.6"/><circle cx="338" cy="202" r="1.6"/>
                <circle cx="90" cy="277" r="1.5"/><circle cx="247" cy="295" r="2"/>
              </g>
            </svg>
            <button v-if="it.art && !failedArt.has(it.art)" class="stage-card-glyph" type="button" :aria-label="'预览卡面 · ' + it.card.title"
              title="点击放大预览" @click="openCardZoom(it.card.id)">
              <img :src="it.art" alt="" draggable="false" decoding="async" @error="failedArt.add(it.art)" />
              <span class="art-lustre" aria-hidden="true" />
              <span class="art-zoom" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6"/>
                </svg>
              </span>
            </button>
            <span v-else class="stage-card-glyph" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" v-html="iconBody(it.card)" />
            </span>
          </div>
          <div class="stage-card-body">
            <h2 :id="isCenterSlot(it) ? 'sc-title' : undefined" tabindex="-1" class="stage-card-title">{{ it.card.title }}</h2>
            <p
              class="stage-card-desc"
              :class="{ expanded: isDescExpanded(it.card.id) }"
              :data-desc-id="it.card.id"
            >{{ it.card.desc || "—" }}</p>
            <button
              v-if="descIsLong(it.card.id)"
              class="stage-desc-more"
              type="button"
              :disabled="!isCenterSlot(it)"
              :aria-expanded="isDescExpanded(it.card.id)"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click.stop="isCenterSlot(it) && toggleDesc(it.card.id)"
            >
              <span>{{ isDescExpanded(it.card.id) ? "收起" : "展开完整说明" }}</span>
              <svg
                class="caret"
                :class="{ up: isDescExpanded(it.card.id) }"
                viewBox="0 0 24 24" fill="none" stroke="currentColor"
                stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="m6 9 6 6 6-6" />
              </svg>
            </button>

            <div v-if="it.card.specs && it.card.specs.length" class="stage-card-specs">
              <span
                v-for="sp in it.card.specs"
                :key="sp.k"
                class="stage-spec"
                :class="{ live: Boolean(sp.from) }"
              >
                <i>{{ sp.k }}</i>
                <b>{{ specVal(sp, it.card) }}</b>
              </span>
            </div>

            <!-- 「未完成」：功能本身还没做出来（目前没有这样的场景，视频卡已实现），
                 跟「此机型不支持」的机型判断无关，所以文案和配色都分开。 -->
            <div v-if="it.card.wip_note" class="stage-wip">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="12" cy="12" r="8.2" /><path d="M12 7.6V12l3 1.8" />
              </svg>
              {{ it.card.wip_note }}
            </div>

            <div v-if="it.card.unsupported_note" class="stage-unsupported">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 8.5v5M12 17.2v.1" /><path d="M10.3 4.4 3.5 16.2A1.9 1.9 0 0 0 5.2 19h13.6a1.9 1.9 0 0 0 1.7-2.8L13.7 4.4a1.9 1.9 0 0 0-3.4 0z" />
              </svg>
              {{ it.card.unsupported_note }}
            </div>
          </div>

          <div v-if="inlineTopOf(it) || localeOf(it)" class="stage-options">
            <div
              v-if="inlineTopOf(it)"
              class="stage-paramline is-trigger"
            >
              <span class="paramline-k">{{ inlineTopOf(it)?.label || '第几次触发' }}</span>
              <SelectMenu
                class="sel-inline"
                :label="inlineTopOf(it)?.label || '第几次触发'"
                :options="optsOf(inlineTopOf(it))"
                :model-value="inlineValue(it, inlineTopOf(it))"
                @update:model-value="(v: string) => onInlineSelect(it, inlineTopOf(it)?.key ?? '', v)"
              />
            </div>
            <div
              v-if="localeOf(it)"
              class="stage-paramline is-locale"
              :title="'开跑前会先把手机系统语言切过去，2~3 秒生效、不用重启；与本机当前语言相同时会跳过。只有机器没有 cmd locale（Android 12 及更早）时才会退回「写语言列表 + 重启一次」'"
            >
              <span class="paramline-k">触发语言</span>
              <SelectMenu
                class="sel-inline"
                :label="'触发语言'"
                :options="optsOf(localeOf(it))"
                :model-value="inlineValue(it, localeOf(it))"
                @update:model-value="(v: string) => onInlineSelect(it, 'locale', v)"
              />
            </div>
          </div>

          <div class="stage-actions">
            <button
              class="commit stage-run"
              :class="{ busy: state.runBusy }"
              type="button"
              :disabled="!isCenterSlot(it) || state.runDisabled || Boolean(it.card.wip_note) || Boolean(it.card.unsupported_note) || Boolean(isCenterSlot(it) && oobeBlock)"
              :title="it.card.wip_note || (isCenterSlot(it) ? oobeBlockTxt || (runTarget ? '仅在 ' + runTarget + ' 运行' : undefined) : undefined)"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click="isCenterSlot(it) && onRun()"
            >
              <svg class="play" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M8.5 5.8c0-.8.9-1.3 1.6-.9l8.2 5.9c.6.4.6 1.3 0 1.7l-8.2 5.9c-.7.4-1.6-.1-1.6-.9z" />
              </svg>
              <span v-if="isCenterSlot(it) && runTarget && !it.card.wip_note && !it.card.unsupported_note && !oobeBlock" class="lbl stage-target">
                {{ runLabel }}<small>{{ runTarget }}</small>
              </span>
              <span v-else class="lbl">{{ it.card.wip_note ? "未完成" : (it.card.unsupported_note ? "此机型不支持" : (isCenterSlot(it) && oobeBlock ? oobeBlockTxt : (runningThis ? "运行中" : state.runLabel))) }}</span>
              <span class="spin" aria-hidden="true" />
            </button>

            <!-- 运行中才出现：暂停/继续 + 取消执行。只在中央卡露出，取消走 ModalStop 二次确认。 -->
            <button
              v-if="runningNow && isCenterSlot(it)"
              class="stage-icbtn"
              :class="{ on: state.paused }"
              type="button"
              :title="state.paused ? '继续执行' : '暂停执行'"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click="isCenterSlot(it) && onPause()"
            >
              <svg v-if="state.paused" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M8.5 5.8c0-.8.9-1.3 1.6-.9l8.2 5.9c.6.4.6 1.3 0 1.7l-8.2 5.9c-.7.4-1.6-.1-1.6-.9z" />
              </svg>
              <svg v-else viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <rect x="7" y="5" width="3.6" height="14" rx="1.2" />
                <rect x="13.4" y="5" width="3.6" height="14" rx="1.2" />
              </svg>
            </button>

            <button
              v-if="runningNow && isCenterSlot(it)"
              class="stage-icbtn danger"
              type="button"
              title="取消执行"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click="isCenterSlot(it) && onStop()"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true">
                <path d="M6.4 6.4l11.2 11.2M17.6 6.4L6.4 17.6" />
              </svg>
            </button>

            <button
              class="stage-icbtn"
              :class="{ on: favorited }"
              type="button"
              :aria-pressed="favorited"
              :title="favorited ? '取消收藏' : '收藏'"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click="isCenterSlot(it) && onFav()"
            >
              <svg v-if="favorited" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M12 20.4S4.6 16 4.6 10.9A4.1 4.1 0 0 1 12 8.2a4.1 4.1 0 0 1 7.4 2.7c0 5.1-7.4 9.5-7.4 9.5z" />
              </svg>
              <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 20.4S4.6 16 4.6 10.9A4.1 4.1 0 0 1 12 8.2a4.1 4.1 0 0 1 7.4 2.7c0 5.1-7.4 9.5-7.4 9.5z" />
              </svg>
            </button>

            <button
              class="stage-icbtn params-btn"
              :class="{ on: state.paramsOpen && state.paramsAnchorId === it.card.id }"
              type="button"
              data-params-anchor
              :aria-haspopup="'dialog'"
              :aria-expanded="state.paramsOpen && state.paramsAnchorId === it.card.id ? 'true' : 'false'"
              :title="paramCount ? `调整参数（${paramCount} 项）` : '无参数'"
              :tabindex="isCenterSlot(it) ? undefined : -1"
              @click="isCenterSlot(it) && openParams($event)"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M4 6h10M18 6h2M4 12h2M10 12h10M4 18h7M15 18h5" />
                <circle cx="16" cy="6" r="2" /><circle cx="8" cy="12" r="2" /><circle cx="13" cy="18" r="2" />
              </svg>
              <span class="params-label">参数</span>
              <span v-if="paramCount" class="stage-icbadge">{{ paramCount }}</span>
            </button>
          </div>

          <div class="stage-progress" v-if="isCenterSlot(it) && (runningThis || state.starting || state.progress > 0)">
            <LiquidProgress :value="state.progress" label="本次运行进度" :estimated="runningThis" :tone="state.runTone"
              :active="(runningThis && !state.paused) || state.starting" />
            <span class="elapsed">{{ runningThis ? '约 ' : '' }}{{ Math.round(state.progress * 100) }}%<template v-if="state.elapsedText"> · {{ state.elapsedText }}</template></span>
          </div>

          <div class="stage-runstate" :class="state.runTone" role="status" aria-live="polite">
            {{ state.runStateText }}
          </div>
        </article>
      </template>
    </div>
  </section>
</template>
