<script lang="ts">
import { computed, defineComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { state } from "@/stores/core";
import type { ScenarioView } from "@/types/api";
import { trySelect, isFavorite, toggleFavorite, isBusy } from "@/actions/catalog";
import { iconBody } from "@/lib/icons";
import { previewUrl } from "@/actions/cards";
import { cardLabel } from "@/lib/env";

/**
 * 底部最近使用 / 快捷访问横向条。
 * 复用 state.recent（最近执行过的场景 id），横向排列，点击切换到中央主卡片。
 */
export default defineComponent({
  name: "RecentBar",
  setup() {
    const items = computed<ScenarioView[]>(() =>
      state.recent
        .map((id) => state.scenarios.find((s) => s.id === id))
        .filter((s): s is ScenarioView => Boolean(s)),
    );

    function onSelect(id: string): void {
      trySelect(id);
    }

    function onFav(e: Event, id: string): void {
      e.stopPropagation();
      toggleFavorite(id);
    }

    /* 缩略图地址一次算好（38px 的方块，2 倍屏 76px，取 96 档）。
       以前模板里 artFor 被调两遍，每次都要查多语言表 + 实拍记录。 */
    const glyphs = computed<Record<string, string>>(() => {
      const out: Record<string, string> = {};
      for (const s of items.value) out[s.id] = previewUrl(s.id, 96);
      return out;
    });

    /* 运行中整条压成一行：卡片正跑着的时候「最近使用」没有点击价值，
       却能吃掉一百多像素高度，把舞台挤出首屏。 */
    const busy = computed(() => isBusy());

    /* 横向滚出视口时的渐隐提示：只给"确实还有内容被裁掉"的那一侧加遮罩，
       滚到头那一侧就恢复完整（不然明明最后一张卡，右边还缺一角）。 */
    const track = ref<HTMLElement | null>(null);
    const edges = ref({ left: false, right: false });
    function updateEdges(): void {
      const el = track.value;
      if (!el) return;
      const max = el.scrollWidth - el.clientWidth;
      const left = el.scrollLeft > 2;
      const right = max > 2 && el.scrollLeft < max - 2;
      if (left !== edges.value.left || right !== edges.value.right) edges.value = { left, right };
    }
    function page(direction: number): void {
      const el = track.value;
      if (!el) return;
      el.scrollBy({
        left: direction * el.clientWidth * .85,
        behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      });
    }
    let ro: ResizeObserver | null = null;
    onMounted(() => {
      void nextTick(updateEdges);
      if (typeof ResizeObserver !== "undefined") {
        ro = new ResizeObserver(updateEdges);
        if (track.value) ro.observe(track.value);
      }
      window.addEventListener("resize", updateEdges, { passive: true });
    });
    onBeforeUnmount(() => {
      ro?.disconnect();
      ro = null;
      window.removeEventListener("resize", updateEdges);
    });
    watch(track, (el, prev) => {
      if (prev) ro?.unobserve(prev);
      if (el) ro?.observe(el);
    });
    watch(items, () => void nextTick(updateEdges));
    watch(busy, () => void nextTick(updateEdges));

    return { state, items, glyphs, busy, isFavorite, onSelect, onFav, iconBody, cardLabel, track, edges, updateEdges, page };
  },
});
</script>

<template>
  <section v-if="items.length" class="recentbar reveal" :class="{ folded: busy }" style="--i: 3" aria-label="最近使用">
    <div class="recentbar-head">
      <div class="panel-title">
        <svg class="section-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M3 5v5h5M3.5 10A9 9 0 1 1 5 18M12 7.5V12l3 2"/></svg>
        <h3>最近使用</h3>
        <span class="recent-total">{{ items.length }}</span>
      </div>
      <div v-if="edges.left || edges.right" class="recent-nav">
        <button v-for="dir in [-1, 1]" :key="dir" type="button"
          :disabled="dir < 0 ? !edges.left : !edges.right"
          :aria-label="dir < 0 ? '上一组最近使用' : '下一组最近使用'" @click="page(dir)">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6">
            <path :d="dir < 0 ? 'M10 3 5 8l5 5' : 'M6 3l5 5-5 5'" />
          </svg>
        </button>
      </div>
    </div>

    <div
      ref="track"
      class="recentbar-track"
      :class="{ 'fade-left': edges.left, 'fade-right': edges.right }"
      @scroll.passive="updateEdges"
    >
      <button
        v-for="s in items"
        :key="s.id"
        type="button"
        class="recentbar-card glow-target"
        :class="{ on: state.selected?.id === s.id }"
        :style="{ '--g-tone': state.groups.find((g) => g.name === s._group)?.tone ?? 'var(--tone-amber)' }"
        :title="`${s.title} · ${s.tag}`"
        @click="onSelect(s.id)"
      >
        <span class="recentbar-glyph" aria-hidden="true">
          <img v-if="glyphs[s.id]" :src="glyphs[s.id]" alt="" width="38" height="38" loading="lazy" decoding="async" />
          <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" v-html="iconBody(s)" />
        </span>
        <span class="recentbar-main">
          <span class="recentbar-title">{{ s.title }}</span>
          <span class="recentbar-sub" :title="s._group">
            <span v-if="!cardLabel(s)" class="recentbar-group">{{ s._group }}</span>
            <!-- 「未完成」：功能本身没做出来（视频省存储卡），和「此机型不支持」分开；
                 最近使用条也能点到它，所以这里也要标，否则用户以为能跑。 -->
            <span v-if="s.wip_note" class="recentbar-wip">未完成</span>
            <span v-if="cardLabel(s)" class="recentbar-env" :class="'env-' + s.env">{{ cardLabel(s) }}</span>
          </span>
        </span>
        <button
          class="recentbar-fav"
          type="button"
          :class="{ on: isFavorite(s.id) }"
          :aria-pressed="isFavorite(s.id)"
          :aria-label="isFavorite(s.id) ? '取消收藏' : '收藏'"
          @click="onFav($event, s.id)"
        >
          <svg viewBox="0 0 24 24" :fill="isFavorite(s.id) ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 20.4S4.6 16 4.6 10.9A4.1 4.1 0 0 1 12 8.2a4.1 4.1 0 0 1 7.4 2.7c0 5.1-7.4 9.5-7.4 9.5z" />
          </svg>
        </button>
      </button>
    </div>
  </section>
</template>
