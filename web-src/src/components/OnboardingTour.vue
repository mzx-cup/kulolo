<script lang="ts">
import { computed, defineComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { state } from "@/stores/core";
import { TOUR_STEPS, closeTour, tourIsLast, tourNext, tourPrev } from "@/actions/tour";

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

const PAD = 8;
const BW = 384;

/** 新手引导浮层。
 *
 *  高亮用的是「一块透明矩形 + 超大 box-shadow」的经典做法：给目标尺寸的空 div
 *  铺一圈 9999px 的阴影，就等于把整页压暗、只在目标处开一个洞。比四块围挡省三块
 *  DOM，也不用算遮罩形状，缩放窗口时只要重新量一次。
 *
 *  定位一律以「锚点现在在哪」为准：目标找不到（单机时没有设备胶囊、或者当前在
 *  消失检测页）就退到 also 里的备选，全都找不到就退成居中的纯讲解卡，绝不因为
 *  少一个元素把整条引导卡死。
 *
 *  不锁滚动、不拦点击：想边看边点别的页签也行，浮层一直盖在上面。
 *  Escape 关闭，左右方向键翻页，Enter / 点「下一步」继续。 */
export default defineComponent({
  name: "OnboardingTour",
  setup() {
    const step = computed(() => TOUR_STEPS[state.tourStep] ?? TOUR_STEPS[0]);
    const total = TOUR_STEPS.length;
    const hole = ref<Rect | null>(null);
    const card = ref({ left: 0, top: 0 });
    const cardEl = ref<HTMLElement | null>(null);
    /** 按优先级找第一个「看得见」的锚点 */
    function findTarget(): HTMLElement | null {
      const s = step.value;
      const sels = [s.sel, ...(s.also ?? [])].filter((x): x is string => Boolean(x));
      for (const sel of sels) {
        const el = document.querySelector<HTMLElement>(sel);
        if (!el) continue;
        if (el.closest("[hidden]")) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) continue;
        return el;
      }
      return null;
    }

    /** 当前高亮的元素：卡片位置要反复按它「此刻」在哪重算，所以留个引用 */
    let target: HTMLElement | null = null;
    let rafId = 0;
    let ro: ResizeObserver | null = null;

    /** 顶栏 sticky 在顶部，滚进来时要给它留位置，别把目标藏到它下面 */
    const topbarH = (): number =>
      document.querySelector<HTMLElement>(".topbar")?.offsetHeight ?? 68;
    /** 卡片高度要渲染完才知道，首帧还没挂上时用估值，第二遍会校正 */
    const cardH = (): number => cardEl.value?.offsetHeight ?? 240;

    /** 卡片的候选落点，按「离目标多近」排序：下方 → 上方 → 右侧 → 左侧 →
     *  四角 → 居中。目标很大时（#hero、#steps 都是几百像素的整块）四向一定放不下，
     *  以前到这一步就直接居中，结果卡片正好压在高亮洞上，洞白开了。
     *  补上四角之后，大块的讲解也还能留出一个完整的洞。 */
    function candidates(box: Rect): Rect[] {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const h = cardH();
      const m = 12;
      const topEdge = topbarH() + m;
      const clampX = (x: number): number => Math.max(m, Math.min(x, vw - BW - m));
      const clampY = (y: number): number => Math.max(topEdge, Math.min(y, vh - h - m));
      const midX = box.x + box.w / 2 - BW / 2;
      const out: Rect[] = [
        { x: clampX(midX), y: box.y + box.h + 14, w: BW, h }, /* 下方 */
        { x: clampX(midX), y: box.y - h - 14, w: BW, h }, /* 上方 */
        { x: box.x + box.w + 14, y: clampY(box.y), w: BW, h }, /* 右侧 */
        { x: box.x - BW - 14, y: clampY(box.y), w: BW, h }, /* 左侧 */
        { x: m, y: topEdge, w: BW, h }, /* 左上 */
        { x: vw - BW - m, y: topEdge, w: BW, h }, /* 右上 */
        { x: m, y: vh - h - m, w: BW, h }, /* 左下 */
        { x: vw - BW - m, y: vh - h - m, w: BW, h }, /* 右下 */
      ];
      return out.filter((c) => c.x >= m - 0.5 && c.x + c.w <= vw - m + 0.5 && c.y >= topEdge - 0.5 && c.y + c.h <= vh - m + 0.5);
    }

    /** 选第一个既不压洞口、也不压顶栏的落点；实在没有就返回 null（退成居中讲解、不开洞） */
    function sidePos(box: Rect): Rect | null {
      for (const c of candidates(box)) {
        if (!overlap(c, box)) return c;
      }
      return null;
    }

    function centerPos(): { left: number; top: number } {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      return { left: Math.max(12, (vw - BW) / 2), top: Math.max(24, (vh - cardH()) / 2) };
    }

    function overlap(a: Rect, b: Rect): boolean {
      return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    }

    /** 按元素当前位置算洞口（夹在视口内），再决定卡片放哪。
     *  卡片万一还是压到洞口，就干脆去掉高亮 —— 留半个洞、另半个被卡片盖住更难看。 */
    function layout(el: HTMLElement): void {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const r = el.getBoundingClientRect();
      const x = Math.max(r.left - PAD, 4);
      const y = Math.max(r.top - PAD, 4);
      const box: Rect = {
        x,
        y,
        w: Math.min(r.width + PAD * 2, vw - x - 4),
        h: Math.min(r.height + PAD * 2, vh - y - 4),
      };
      const pos = sidePos(box);
      if (!pos) {
        hole.value = null;
        card.value = centerPos();
        return;
      }
      hole.value = box;
      card.value = { left: pos.x, top: pos.y };
    }

    /** 目标不在视口里就滚「最少的一格」把它带进来。
     *  以前用 el.scrollIntoView()，它会按「nearest」的策略整页滚 —— 页面是文档流滚动，
     *  一滚到底顶栏（sticky）就跟内容脱节，屏幕上看着像顶栏浮在半空。
     *  这里自己算位移，只滚刚好够用的量；已经看得见就一动不动。 */
    function ensureVisible(el: HTMLElement): boolean {
      const top = topbarH() + 14;
      const bottom = window.innerHeight - 14;
      const r = el.getBoundingClientRect();
      if (r.top >= top && r.bottom <= bottom) return false;
      /* 比视口还高的块：上边对齐顶栏，别让底部把它顶到屏幕外 */
      const dy = r.top < top ? r.top - top : Math.min(r.bottom - bottom, r.top - top);
      window.scrollTo({ top: Math.max(0, window.scrollY + dy), behavior: "auto" });
      return true;
    }

    /** 目标自己的尺寸会变：中央卡的插画加载完会变宽、说明展开会变高。\n     *  挂个 ResizeObserver 跟着重排 —— 否则洞口按旧尺寸算的落点会跟\n     *  长大后的洞口重叠一小条（实测 13px）。 */
    function watchSize(): void {
      ro?.disconnect();
      ro = null;
      if (!target || typeof ResizeObserver === "undefined") return;
      ro = new ResizeObserver(() => follow());
      ro.observe(target);
    }

    function measure(scroll: boolean): void {
      target = findTarget();
      watchSize();
      if (!target) {
        hole.value = null;
        card.value = centerPos();
        return;
      }
      if (scroll && ensureVisible(target)) {
        /* 滚动之后元素的屏幕坐标变了：等一帧再量 */
        window.cancelAnimationFrame(rafId);
        rafId = window.requestAnimationFrame(() => {
          if (state.tourOpen && target) layout(target);
        });
        return;
      }
      layout(target);
    }

    function remeasure(): void {
      void nextTick(() => {
        measure(true);
        /* 卡片高度要等渲染完才知道，再量一次位置 */
        void nextTick(() => {
          if (state.tourOpen && target) layout(target);
        });
      });
    }

    /** 滚动监听用：不主动滚，只让洞口跟着目标走（用户自己滚也能跟上） */
    function follow(): void {
      if (!state.tourOpen) return;
      window.cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(() => {
        if (!state.tourOpen) return;
        if (!target || !document.contains(target)) measure(false);
        else layout(target);
      });
    }

    function onResize(): void {
      if (state.tourOpen) remeasure();
    }

    function onKey(e: KeyboardEvent): void {
      if (!state.tourOpen) return;
      if (e.key === "Escape") {
        e.preventDefault();
        closeTour();
      } else if (e.key === "ArrowRight" || e.key === "Enter") {
        e.preventDefault();
        tourNext();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        tourPrev();
      }
    }

    watch(
      () => state.tourStep,
      () => {
        if (state.tourOpen) remeasure();
      },
    );
    watch(
      () => state.tourOpen,
      (open) => {
        if (!open) return;
        /* 关掉期间页面可能被切走了，重新开时把目标清空再量 */
        target = null;
        remeasure();
      },
    );

    onMounted(() => {
      window.addEventListener("resize", onResize);
      /* 滚动只让洞口跟随，不触发「把目标滚进视口」——否则用户自己一滚，
         引导又把页面拽回去，手感很怪。 */
      window.addEventListener("scroll", follow, true);
      window.addEventListener("keydown", onKey);
    });
    onBeforeUnmount(() => {
      ro?.disconnect();
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", follow, true);
      window.removeEventListener("keydown", onKey);
    });

    return {
      state,
      step,
      total,
      hole,
      card,
      cardEl,
      closeTour,
      tourNext,
      tourPrev,
      tourIsLast,
    };
  },
});
</script>

<template>
  <div v-if="state.tourOpen" class="tour" role="dialog" aria-label="新手引导">
    <!-- 高亮洞：透明矩形 + 9999px 阴影 = 整页压暗只留一个洞 -->
    <div
      v-if="hole"
      class="tour-hole"
      :style="{
        left: hole.x + 'px',
        top: hole.y + 'px',
        width: hole.w + 'px',
        height: hole.h + 'px',
      }"
    />
    <div v-else class="tour-dim" />

    <div
      ref="cardEl"
      class="tour-card"
      :class="{ centered: !hole, welcome: state.tourStep === 0 }"
      :style="{ left: card.left + 'px', top: card.top + 'px' }"
    >
      <div class="tour-head">
        <span class="tour-tag">{{ step.tag || '引导' }}</span>
        <span class="tour-idx">{{ state.tourStep + 1 }} / {{ total }}</span>
        <button class="tour-x" type="button" title="关闭（Esc）" @click="closeTour()">×</button>
      </div>
      <div v-if="state.tourStep === 0" class="tour-illustration" aria-hidden="true">
        <svg viewBox="0 0 24 24"><rect x="5.5" y="2.5" width="13" height="19" rx="3"/><path d="M10 18h4"/></svg>
        <i />
        <svg viewBox="0 0 24 24"><path d="M2 7.5 12 3l10 4.5L12 12zM2 12l10 4.5L22 12M2 16.5 12 21l10-4.5"/></svg>
        <i />
        <svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-6-8.5M8 11.5l4 4 9-10"/></svg>
      </div>
      <h3 class="tour-title">{{ step.title }}</h3>
      <p class="tour-body">{{ step.body }}</p>
      <p v-if="step.tip" class="tour-tip">{{ step.tip }}</p>

      <div class="tour-dots" aria-hidden="true">
        <span
          v-for="i in total"
          :key="i"
          class="tour-dot"
          :class="{ on: i - 1 === state.tourStep }"
        />
      </div>

      <div class="tour-foot">
        <button class="tour-skip" type="button" @click="closeTour()">跳过</button>
        <span class="tour-sp" />
        <button
          class="tour-btn"
          type="button"
          v-if="state.tourStep > 0"
          @click="tourPrev()"
        >
          上一步
        </button>
        <button class="tour-btn primary" type="button" @click="tourNext()">
          {{ tourIsLast() ? '开始使用' : state.tourStep === 0 ? '开始引导' : '下一步' }}
        </button>
      </div>
    </div>
  </div>
</template>
