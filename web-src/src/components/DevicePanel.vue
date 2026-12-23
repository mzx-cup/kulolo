<script lang="ts">
import { computed, defineComponent, ref, watch } from "vue";
import { state } from "@/stores/core";
import SelectMenu from "./SelectMenu.vue";
import { primarySerial } from "@/actions/multi";
import { deviceToolBlock, restoreDeviceLocale, restoreDeviceTime } from "@/actions/device";
import { manualShot, openLightbox, setShotGap } from "@/actions/shot";
import { refs } from "@/lib/refs";

export default defineComponent({
  name: "DevicePanel",
  components: { SelectMenu },
  setup() {
    // 所有场景使用后端统一的可选语言列表。此处仅借用选项，不改动场景的触发参数。
    const languages = computed(() => {
      const options = state.scenarios[0]?.params?.find(p => p.key === "locale")?.options;
      return options?.length ? options.map(o => ({ v: String(o.v), t: o.t || String(o.v) }))
        : [{ v: "zh-Hans-CN", t: "中文" }];
    });
    const target = ref("zh-Hans-CN");
    const language = computed(() => languages.value.find(o => o.v === target.value) ?? languages.value[0]);
    const block = computed(deviceToolBlock);
    watch([primarySerial, () => state.connected], () => {
      target.value = "zh-Hans-CN";
      state.restoreTimeText = state.restoreLocaleText = "";
    });
    function chooseLanguage(value: string) {
      target.value = value;
      state.restoreLocaleText = "";
    }
    function applyLanguage() {
      const choice = language.value;
      if (choice) void restoreDeviceLocale(choice.v, choice.t);
    }

    /** 改间隔：夹到 1~60，并立刻重排下一次刷新 */
    function onGap(e: Event): void {
      const el = e.target as HTMLInputElement;
      const v = Math.min(60, Math.max(1, Math.round(Number(el.value) || 0)));
      setShotGap(v);
      el.value = String(v);
    }

    function onScreenClick(): void {
      if (state.hasShot) openLightbox();
    }

    /** 电量是否已知（后端给 -1 表示读不到，此时整块隐藏） */
    const hasBattery = computed(() => state.battery >= 0);
    /** 低于 20% 变红，其余绿色 */
    const batteryLow = computed(() => state.battery >= 0 && state.battery < 20);
    const batteryTone = computed(() => (batteryLow.value ? "low" : "ok"));
    /** 充电中时电量徽标带一点动效，表明正在补电 */
    const charging = computed(
      () => state.batteryStatus === "charging" || state.batteryStatus === "full",
    );

    /** 系统版本：没读到就不显示 */
    const hasAndroid = computed(() => Boolean(state.androidVer));

    return {
      state,
      onGap,
      onScreenClick,
      manualShot,
      openLightbox,
      restoreDeviceTime,
      block, languages, language, chooseLanguage, applyLanguage,
      hasBattery,
      batteryLow,
      batteryTone,
      charging,
      hasAndroid,
    };
  },
  mounted() {
    this.syncRefs();
  },
  /* KeepAlive 下两个页面各有一个 DevicePanel 实例，DOM 里先后存在过两个，
   * refs 只应指向当前显示的那个，否则 --shot-bg 会写到隐藏页上。切回时重新登记。 */
  activated() {
    this.syncRefs();
  },
  methods: {
    syncRefs(): void {
      refs.deviceScreenEl = this.$refs.screen as HTMLElement;
      refs.shotImgEl = this.$refs.img as HTMLImageElement;
      /* KeepAlive 存档里的 DOM 不在 document 上，新画面的模糊底图写不到它；
       *  切回来时按当前画面补一次，避免底图停留在旧帧 */
      const screen = this.$refs.screen as HTMLElement | null;
      if (screen && state.shotSrc) screen.style.setProperty("--shot-bg", `url("${state.shotSrc}")`);
    },
  },
});
</script>

<template>
  <aside class="panel device-panel reveal" style="--i: 3">
    <div class="panel-head">
      <div class="panel-title">
        <svg class="section-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><rect x="5.5" y="2.5" width="13" height="19" rx="3"/><path d="M10 18.5h4"/></svg>
        <h3>实时画面</h3>
      </div>
      <!-- 手动刷新一张截图（之前这里误绑成了「查看大图」） -->
      <button
        id="btn-shot-dock"
        class="icon-btn sm"
        :class="{ 'is-busy': state.shotBusy }"
        type="button"
        title="立即刷新一次截图"
        aria-label="立即刷新截图"
        :aria-busy="state.shotBusy"
        :disabled="state.shotBusy"
        @click.stop="manualShot"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M20.5 11a8.5 8.5 0 1 0-2.4 6" /><path d="M20.5 4.5V11h-6.5" />
        </svg>
      </button>
    </div>

    <p v-if="state.snWarning" class="sn-warning" role="alert">{{ state.snWarning }}</p>
    <div class="device-body">
      <div class="device">
        <div id="device-screen" ref="screen" class="device-screen" :class="{ 'has-shot': state.hasShot, swap: state.shotSwap }" @click="onScreenClick">
          <img id="shot" ref="img" alt="截图" class="shot" :class="{ empty: !state.hasShot }" :src="state.shotSrc || undefined" />
          <span class="glare" aria-hidden="true" />
          <span class="scan" aria-hidden="true" />
          <span class="live-badge"><i />LIVE</span>
          <span class="screen-hint">
            <span class="screen-emblem" aria-hidden="true">
              <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <g v-if="state.connected">
                  <rect x="9" y="4" width="18" height="28" rx="4"/>
                  <path d="M16 28h4M14 16h8m-4-4v8"/>
                </g>
                <g v-else>
                  <path d="M11 14h14v6a6 6 0 0 1-6 6h-2a6 6 0 0 1-6-6zM13 14V5h10v9M16 8v2m4-2v2M18 26v6"/>
                </g>
              </svg>
            </span>
            <b>{{ state.connected ? "等待截图" : "等待设备连接" }}</b>
            <span>{{ state.connected ? "可点击右上角刷新" : "请用 USB 数据线连接手机" }}</span>
          </span>
          <button id="btn-expand" class="expand-btn" type="button" title="放大查看" aria-label="查看大图" :hidden="!state.hasShot" @click.stop="openLightbox">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M9 4H4v5M15 4h5v5M20 15v5h-5M4 15v5h5" />
            </svg>
          </button>
        </div>
      </div>

      <p v-if="state.hasShot" id="shottag" class="shottag">{{ state.shotTag }}</p>
      <p v-if="state.connected || state.devMeta !== '等待设备接入…'" id="dev-meta" class="dev-meta">{{ state.devMeta }}</p>

      <!-- 设备指标：电量 + 系统版本（读不到就整条隐藏） -->
      <div v-if="hasBattery || hasAndroid" class="dev-stats">
        <span
          v-if="hasBattery"
          class="dev-stat dev-battery"
          :class="[batteryTone, { charging }]"
          :title="`电量 ${state.battery}%${state.batteryStatus ? ' · ' + state.batteryStatus : ''}`"
        >
          <!-- 电池外形：外壳 + 正极小凸点 + 内部按百分比填充 -->
          <span class="batt-glyph" aria-hidden="true">
            <span class="batt-fill" :style="{ width: Math.max(4, state.battery) + '%' }" />
          </span>
          <span class="batt-num">{{ state.battery }}%</span>
        </span>

        <span v-if="hasAndroid" class="dev-stat dev-android" :title="`系统版本 ${state.androidVer}`">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="6" y="2.6" width="12" height="18.8" rx="2.6" />
            <path d="M10.5 5.2h3" />
          </svg>
          <span>{{ state.androidVer }}</span>
        </span>
      </div>

      <div class="shot-ctrl">
        <span class="k">自动刷新</span>
        <label class="interval">
          <input id="shot-gap" type="number" min="1" max="60" step="1" :value="state.shotGap" aria-label="截图自动刷新间隔（秒）" @change="onGap" />
          <span>s</span>
        </label>
        <span id="shot-state" class="state" :class="{ on: state.shotStateOn }" aria-live="polite">{{ state.shotStateText }}</span>
      </div>

      <div class="device-tools" role="group" aria-label="当前手机的系统设置">
        <div class="device-tool">
          <span class="tool-name">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.3"/><path d="M12 7v5l3.5 2"/></svg>
            设备时间
          </span>
          <button id="btn-restore-time" class="tool-btn" type="button"
            :title="block || '恢复联网自动校时和时区。校时后，依赖触发时间的卡片可能会消失。'"
            :aria-busy="state.restoreTimeBusy" :disabled="!!block" @click.stop="restoreDeviceTime">
            {{ state.restoreTimeBusy ? "校时中…" : "恢复自动校时" }}
          </button>
        </div>
        <div class="device-tool">
          <span class="tool-name">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.3"/><ellipse cx="12" cy="12" rx="3.6" ry="8.3"/><path d="M4 12h16"/></svg>
            系统语言
          </span>
          <div class="device-language">
            <SelectMenu :label="'目标系统语言，' + language.t" :options="languages" :model-value="language.v"
              :disabled="state.restoreLocaleBusy" @update:model-value="chooseLanguage" />
            <button id="btn-restore-locale" class="tool-btn apply" type="button"
              :title="block || '将当前手机的系统语言设置为' + language.t"
              :aria-label="'将当前手机的系统语言设置为' + language.t"
              :aria-busy="state.restoreLocaleBusy" :disabled="!!block" @click.stop="applyLanguage">
              {{ state.restoreLocaleBusy ? "设置中" : "应用" }}
            </button>
          </div>
        </div>
      </div>
      <p class="device-tip" :class="{ result: state.restoreLocaleText || state.restoreTimeText }" role="status">{{
        state.restoreLocaleText || state.restoreTimeText || (state.hasShot ? "点击画面可放大查看" : "")
      }}</p>
    </div>
  </aside>
</template>

<style scoped>
.sn-warning {
  margin: 4px 12px 8px;
  padding: 10px 12px;
  border: 1px solid currentColor;
  border-radius: 12px;
  background: rgba(244, 133, 84, .12);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
</style>
