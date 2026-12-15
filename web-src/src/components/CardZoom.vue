<script lang="ts">
import { computed, defineComponent } from "vue";
import { state } from "@/stores/core";
import { closeCardZoom, zoomGallery, zoomLabel } from "@/actions/cards";
import { useModal } from "@/lib/modal";

/** 卡片大图：和 ShotLightbox（手机截图）同一个套路 —— 复用 .lightbox 的
 *  遮罩/入场动效，只是内容换成卡片本身，标题换成一「哪张卡 + 在哪儿采到的」。
 *
 *  多语言卡点开是**多语陈列**：生活服务两张卡是中文 / English / العربية
 *  三张并排；重要日 8 张目前采到几种语言就陈列几张（中文齐全，英文边采边补），
 *  一眼能看出同一张卡在不同语言下长什么样；单图卡仍然只显示一张。 */
export default defineComponent({
  name: "CardZoom",
  setup() {
    const open = computed(() => Boolean(state.cardZoomId));
    const { shown, hidden } = useModal(open);
    const info = computed(() => zoomLabel());
    const gallery = computed(() => zoomGallery());
    /* 一张卡有多套 UI 时（异常天气：白天蓝天底 / 夜空深蓝底），
       按 group 分段陈列，每段一个标题；没有 group 就还是原来的一整片。 */
    const groups = computed(() => {
      const out: { name: string; items: typeof gallery.value }[] = [];
      for (const a of gallery.value) {
        const name = a.group ?? "";
        const last = out[out.length - 1];
        if (last && last.name === name) last.items.push(a);
        else out.push({ name, items: [a] });
      }
      return out;
    });
    const grouped = computed(() => groups.value.length > 1 || Boolean(groups.value[0]?.name));
    return { state, shown, hidden, info, gallery, groups, grouped, closeCardZoom };
  },
});
</script>

<template>
  <div id="card-view" class="lightbox" :class="{ show: shown }" :hidden="hidden" @click.self="closeCardZoom">
    <button class="lightbox-close" type="button" aria-label="关闭大图" @click="closeCardZoom">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
    </button>

    <div v-if="grouped" class="card-zoom-group card-zoom-sections">
      <section v-for="g in groups" :key="g.name" class="card-zoom-section">
        <h3 v-if="g.name" class="card-zoom-heading">{{ g.name }}<em>{{ g.items.length }} 张</em></h3>
        <div class="card-zoom-grid">
          <figure v-for="a in g.items" :key="a.src" class="card-zoom-item" :class="a.shot ? 'is-shot' : `lang-${a.lang}`">
            <img class="card-zoom-img" :src="a.src" :alt="a.alt" loading="eager" decoding="async" />
            <figcaption class="card-zoom-tag">{{ a.label }}<small v-if="a.note" class="card-zoom-note">{{ a.note }}</small></figcaption>
          </figure>
        </div>
      </section>
    </div>
    <div v-else-if="gallery.length > 1" class="card-zoom-group">
      <figure v-for="a in gallery" :key="a.src" class="card-zoom-item" :class="a.shot ? 'is-shot' : `lang-${a.lang}`">
        <img class="card-zoom-img" :src="a.src" :alt="a.alt" loading="eager" decoding="async" />
        <figcaption class="card-zoom-tag">{{ a.label }}<small v-if="a.note" class="card-zoom-note">{{ a.note }}</small></figcaption>
      </figure>
    </div>
    <img v-else class="card-zoom-img" :src="info.src || undefined" :alt="info.title" />

    <span class="lightbox-cap"><b>{{ info.title }}</b><em>{{ info.sub }}</em></span>
  </div>
</template>
