<script setup lang="ts">
import { ref, watch, nextTick } from "vue";
import { ui } from "@/lib/interface";

const props = defineProps<{ name: "settings" | "tasks"; title: string; subtitle: string }>();
const panel = ref<HTMLElement>();
const close = () => { ui.dialog = null; };

watch(() => ui.dialog === props.name, (open, _, cleanup) => {
  if (!open) return;
  const origin = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  void nextTick(() => panel.value?.focus({ preventScroll: true }));
  cleanup(() => {
    if (origin?.isConnected && !ui.dialog) origin.focus({ preventScroll: true });
  });
}, { immediate: true });

function trap(e: KeyboardEvent) {
  if (!panel.value || document.querySelector(".sel-menu")) return;
  const focusable = Array.from(panel.value.querySelectorAll<HTMLElement>(
    'button:enabled, input:enabled, a[href], [tabindex="0"]'
  )).filter(el => el.getClientRects().length);
  const first = focusable[0], last = focusable[focusable.length - 1];
  if (e.shiftKey && (e.target === first || e.target === panel.value)) {
    e.preventDefault();
    last?.focus();
  } else if (!e.shiftKey && e.target === last) {
    e.preventDefault();
    first?.focus();
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="sheet">
      <div v-if="ui.dialog === name" class="sheet-shade" @click.self="close">
        <section ref="panel" class="glass-sheet" :class="'sheet-' + name" :id="name + '-dialog'"
          role="dialog" aria-modal="true" :aria-labelledby="name + '-title'" tabindex="-1" @keydown.tab="trap">
          <header class="sheet-head">
            <span class="sheet-symbol" aria-hidden="true"><slot name="icon" /></span>
            <div><h2 :id="name + '-title'">{{ title }}</h2><p>{{ subtitle }}</p></div>
            <button type="button" class="icon-btn sheet-close" :aria-label="'关闭' + title" @click="close">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>
            </button>
          </header>
          <div class="sheet-body"><slot /></div>
          <footer class="sheet-footer"><slot name="footer" /></footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
