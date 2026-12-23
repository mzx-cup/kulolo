<script lang="ts">
import {
  computed,
  defineComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
  useId,
  type CSSProperties,
} from "vue";

export interface SelectOption {
  v: string;
  t?: string;
  disabled?: boolean;
  hint?: string;
}

const GAP = 6;
const MAX_H = 248;

/** 自绘下拉菜单。
 *
 *  原生 <select> 的选项浮层是浏览器/系统画的，CSS 根本够不着，
 *  白底、系统字体、没圆角，跟整套深色界面完全脱节。这里换成
 *  按钮 + 自绘列表，从触发器到浮层全部走同一套设计变量。
 *
 *  **浮层用 Teleport 挂到 body 上、position: fixed 定位。**
 *  之前它挂在 .sel 内部做绝对定位，被 .hero 的 overflow: hidden
 *  整块裁掉（裁剪发生在层叠之前，调 z-index 根本没用）。挂到
 *  body 后任何祖先的 overflow / transform / 层叠上下文都碰不到它，
 *  代价是要自己按按钮的 rect 算位置，并且滚动、缩放时实时跟随。
 *
 *  语义上仍然扮演 listbox：aria-haspopup / aria-expanded / role=option /
 *  aria-selected 都给全，键盘 Esc 关闭、Tab 照常移出。 */
export default defineComponent({
  name: "SelectMenu",
  props: {
    options: { type: Array as () => SelectOption[], default: () => [] },
    modelValue: { type: String, default: "" },
    disabled: Boolean,
    placeholder: { type: String, default: "" },
    searchPlaceholder: { type: String, default: "" },
    label: { type: String, default: "" },
  },
  emits: ["update:modelValue"],
  setup(props, { emit }) {
    const open = ref(false);
    const root = ref<HTMLElement | null>(null);
    const btn = ref<HTMLElement | null>(null);
    const menu = ref<HTMLElement | null>(null);
    const style = ref<CSSProperties>({});

    const listId = useId();
    const search = ref<HTMLInputElement | null>(null);
    const query = ref("");
    const active = ref(-1);
    const filtered = computed(() => {
      const q = query.value.trim().toLowerCase();
      return q ? props.options.filter(o => (o.t ?? o.v).toLowerCase().includes(q)) : props.options;
    });
    watch(() => props.disabled, disabled => { if (disabled) open.value = false; });
    watch(query, () => {
      active.value = -1;
      if (menu.value) menu.value.scrollTop = 0;
    });

    const current = computed(
      () =>
        props.options.find((o) => String(o.v) === props.modelValue)?.t ??
        props.modelValue,
    );

    /** 最长选项的像素宽度（按浮层里 .sel-opt 的实际字体量）。
     *  行内下拉的触发器只有 90 来像素宽（「C · 剩余 <20%」），
     *  直接拿它当浮层宽度会把「B · 剩余 20%~50%」折成两行。 */
    function longestOptionWidth(): number {
      const probe = menu.value?.querySelector(".sel-opt") as HTMLElement | null;
      const font = probe ? getComputedStyle(probe).font : "12px sans-serif";
      const ctx = document.createElement("canvas").getContext("2d");
      if (!ctx) return 0;
      ctx.font = font;
      let widest = 0;
      for (const o of props.options) {
        widest = Math.max(widest, ctx.measureText(o.t ?? o.v).width);
      }
      if (widest <= 0) return 0;
      // 选项左右 padding 9+9、勾 11 + gap 8、浮层 padding 5+5、边框 2
      return Math.ceil(widest) + 36;
    }

    /** 按触发按钮的视口矩形算出浮层位置；空间不够就向上翻 */
    function place(): void {
      const el = btn.value;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const dock = props.searchPlaceholder ? document.querySelector(".dockbar-shell") : null;
      const limit = dock?.getBoundingClientRect().top ?? window.innerHeight;
      const roomBelow = limit - r.bottom - GAP - (dock ? 6 : 0);
      const roomAbove = r.top - GAP;
      const wanted = props.searchPlaceholder ? MAX_H : Math.min(MAX_H, Math.max(props.options.length * 34 + 12, 60));
      const openUp = roomBelow < wanted && roomAbove > roomBelow;

      // 页码触发器很窄，下拉列表仍需容纳搜索框和完整场景名。
      const width = Math.min(window.innerWidth - 16, props.searchPlaceholder
        ? Math.max(260, r.width)
        : Math.min(Math.max(r.width, 120, longestOptionWidth()), 320));
      const next: CSSProperties = {
        minWidth: `${Math.round(r.width)}px`,
        width: `${Math.round(width)}px`,
      };
      // 右边界别越出视口
      const left = Math.min(Math.max(r.left, 8), window.innerWidth - width - 8);
      next.left = `${Math.round(left)}px`;

      if (openUp) {
        next.bottom = `${Math.round(window.innerHeight - r.top + GAP)}px`;
        next.maxHeight = `${Math.round(Math.min(MAX_H, roomAbove))}px`;
      } else {
        next.top = `${Math.round(r.bottom + GAP)}px`;
        next.maxHeight = `${Math.round(Math.min(MAX_H, Math.max(roomBelow, 120)))}px`;
      }
      style.value = next;
    }

    function toggle(): void {
      if (props.disabled) return;
      open.value = !open.value;
      query.value = "";
      active.value = -1;
      if (open.value) {
        place();
        void nextTick(() => {
          place();
          search.value?.focus({ preventScroll: true });
        });
      }
    }

    function pick(option: SelectOption): void {
      if (option.disabled || props.disabled) return;
      emit("update:modelValue", String(option.v));
      if (props.searchPlaceholder) btn.value?.focus({ preventScroll: true });
      open.value = false;
    }

    function searchKey(e: KeyboardEvent): void {
      if (e.isComposing) return;
      const items = filtered.value;
      if (e.key === "Escape" || e.key === "Tab") {
        open.value = false;
        btn.value?.focus({ preventScroll: true });
        return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        const option = active.value < 0 ? items.find(o => !o.disabled) : items[active.value];
        if (option) pick(option);
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      let i = active.value < 0 && step < 0 ? items.length : active.value;
      do { i += step; } while (items[i]?.disabled);
      if (!items[i]) return;
      active.value = i;
      document.getElementById(listId + "-" + i)?.scrollIntoView({ block: "nearest" });
    }

    /** 点外面关掉。触发器在 root 里、浮层挂在 body 上，两处都要放行 */
    function onDocClick(e: MouseEvent): void {
      if (!open.value) return;
      const t = e.target as Node | null;
      if (root.value?.contains(t) || menu.value?.contains(t)) return;
      open.value = false;
    }

    function onKey(e: KeyboardEvent): void {
      if (e.key === "Escape" && open.value) {
        open.value = false;
      }
    }

    /** 浮层是 fixed 定位，页面一滚就脱位，得跟着走 */
    function onViewportChange(): void {
      if (open.value) place();
    }

    onMounted(() => {
      document.addEventListener("click", onDocClick, true);
      document.addEventListener("keydown", onKey);
      window.addEventListener("scroll", onViewportChange, true);
      window.addEventListener("resize", onViewportChange);
    });
    onBeforeUnmount(() => {
      document.removeEventListener("click", onDocClick, true);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onViewportChange, true);
      window.removeEventListener("resize", onViewportChange);
    });

    return { open, root, btn, menu, style, current, pick, toggle, search, searchKey, listId, query, active, filtered };
  },
});
</script>

<template>
  <span ref="root" class="sel" :class="{ open: open }">
    <button
      ref="btn"
      class="sel-btn"
      :disabled="disabled"
      type="button"
      aria-haspopup="listbox"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-label="label"
      @click="toggle"
    >
      <span class="sel-val"><slot name="value">{{ current || placeholder }}</slot></span>
      <svg class="sel-caret" viewBox="0 0 12 12" aria-hidden="true">
        <path
          d="M2.6 4.4 6 7.8l3.4-3.4"
          fill="none"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
    </button>

    <Teleport to="body">
      <transition name="sel-pop">
        <div
          v-if="open"
          ref="menu"
          class="sel-menu"
          :class="{ searchable: searchPlaceholder }"
          :style="style"
        >
          <input v-if="searchPlaceholder" ref="search" v-model="query" class="sel-search"
            type="text" role="combobox" aria-expanded="true" :aria-controls="listId"
            :aria-activedescendant="active >= 0 ? listId + '-' + active : undefined"
            :placeholder="searchPlaceholder" :aria-label="searchPlaceholder" @keydown.stop="searchKey" />
          <ul :id="listId" role="listbox" :aria-label="label">
            <li
              v-for="(o,i) in filtered"
              :id="listId + '-' + i"
              :key="String(o.v)"
              class="sel-opt"
              :class="{ on: String(o.v) === modelValue, active: active === i }"
              :aria-disabled="o.disabled || undefined"
              :title="o.hint"
              role="option"
              :aria-selected="String(o.v) === modelValue ? 'true' : 'false'"
              @click="pick(o)"
            >
              <slot name="icon" :option="o" />
              <span class="sel-opt-txt">{{ o.t ?? o.v }}</span>
              <small v-if="o.disabled">不可用</small>
              <svg
                v-if="String(o.v) === modelValue"
                class="sel-tick"
                viewBox="0 0 12 12"
                aria-hidden="true"
              >
                <path
                  d="M2.2 6.3 4.7 8.8 9.8 3.4"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.7"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
            </li>
          </ul>
          <div v-if="searchPlaceholder && !filtered.length" class="sel-empty">没有匹配的卡片</div>
        </div>
      </transition>
    </Teleport>
  </span>
</template>
