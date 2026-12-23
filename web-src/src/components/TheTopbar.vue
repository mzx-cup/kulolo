<script lang="ts">
import { defineComponent, computed } from "vue";
import GlassDialog from "./GlassDialog.vue";
import { ui, reduceMotion } from "@/lib/interface";
import { consoleState, setAutoConsole } from "@/lib/consoleState";
import { toast } from "@/actions/toast";
import { state } from "@/stores/core";
import { recheckDevice, launchScrcpy, deviceLabel } from "@/actions/device";
import { toggleTheme, THEMES } from "@/actions/theme";
import { batch } from "@/actions/sequence";
import { isMultiSelected, viewDevice } from "@/actions/multi";
import { openTour } from "@/actions/tour";
import { openUpdate, updateInfo } from "@/actions/update";

export default defineComponent({
  name: "TheTopbar",
  components: { GlassDialog },
  setup() {
    const themeMenuOpen = computed(() => ui.dialog === "settings");
    const themeMeta = computed(() => {
      const t = THEMES.find((x) => x.id === state.theme);
      return t ?? THEMES[0];
    });
    const themeLabel = computed(() => themeMeta.value.label);

    function inCombo(serial: string) {
      return batch.active ? batch.devices.includes(serial) : isMultiSelected(serial);
    }
    function chipTitle(d: { serial: string }): string {
      const view = d.serial === state.selectedSerial ? "正在查看" : "点击查看这台设备";
      const roster = inCombo(d.serial) ? "已选为组合设备" : "未选为组合设备";
      return [d.serial, view, roster + " · 在任务中心选择执行设备"].join("\n");
    }

    /** 悬浮小窗：宿主懒创建第二个置顶小窗，再点一次隐藏。
     *  浏览器里直接开页面时没有宿主，这里静默忽略。 */
    function toggleMini(): void {
      try {
        (window as unknown as { chrome?: { webview?: { postMessage: (m: string) => void } } })
          .chrome?.webview?.postMessage("phone-remote:toggle-mini");
      } catch {
        /* 没有 WebView2 宿主 */
      }
    }

    return {
      state,
      toggleMini,
      recheckDevice,
      launchScrcpy,
      toggleTheme,
      openTour,
      openUpdate,
      updateInfo,
      chipTitle, viewDevice,
      inCombo,
      deviceLabel,
      THEMES,
      themeLabel,
      themeMeta,
      themeMenuOpen, ui, reduceMotion, consoleState, setAutoConsole, toast,
    };
  },
});
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">
        <!-- 缎带蝴蝶结：两片外扩的尖角环 + 中间小方结，粉→紫渐变跟主题色联动。
             用尖角而不是椭圆，是因为 22px 下椭圆会糊成三个圆点。 -->
        <svg viewBox="0 0 32 32" fill="none">
          <defs>
            <linearGradient id="brandBow" x1="2" y1="6" x2="30" y2="26" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="var(--amber-bright, #ffd6ea)" />
              <stop offset="46%" stop-color="var(--amber, #ffb3d9)" />
              <stop offset="100%" stop-color="var(--tone-violet, #c3a6ff)" />
            </linearGradient>
          </defs>
          <!-- 左环：中间收窄、外缘饱满，是一段真的缎带环而不是三角形 -->
          <path d="M13.9 16
                   C11.4 13.5 6.4 9.4 4.2 9.0
                   C2.4 8.7 2.0 12.6 2.0 16
                   C2.0 19.4 2.4 23.3 4.2 23.0
                   C6.4 22.6 11.4 18.5 13.9 16 Z" fill="url(#brandBow)" />
          <!-- 右环 -->
          <path d="M18.1 16
                   C20.6 13.5 25.6 9.4 27.8 9.0
                   C29.6 8.7 30.0 12.6 30.0 16
                   C30.0 19.4 29.6 23.3 27.8 23.0
                   C25.6 22.6 20.6 18.5 18.1 16 Z" fill="url(#brandBow)" />
          <!-- 环面高光：沿着上缘的一道缎带反光 -->
          <path d="M11.6 13.6C9.2 11.9 6.2 10.2 4.6 10.0M20.4 13.6C22.8 11.9 25.8 10.2 27.4 10.0"
                stroke="rgba(255, 255, 255, .55)" stroke-width="1.15" stroke-linecap="round" />
          <!-- 中间结 -->
          <rect x="12.9" y="11.5" width="6.2" height="9" rx="2.9" fill="url(#brandBow)" />
          <rect x="12.9" y="11.5" width="6.2" height="9" rx="2.9"
                stroke="rgba(255, 255, 255, .72)" stroke-width="1.05" />
          <!-- 结上的竖向褶光 -->
          <path d="M15.6 13.1v5.8" stroke="rgba(255, 255, 255, .5)"
                stroke-width="1" stroke-linecap="round" />
        </svg>
      </span>
      <span class="brand-txt">
        <h1>手机遥控台</h1>
        <span class="tag">scenario&nbsp;atelier</span>
      </span>
    </div>

    <div class="topbar-mid">
      <button
        id="devstatus"
        class="devstatus"
        :class="state.devTone"
        type="button"
        :title="state.devTitle"
        :aria-label="state.devAria"
        @click="recheckDevice"
      >
        <span class="led" aria-hidden="true" /><span class="txt">{{ state.devLabel }}</span>
      </button>
      <span id="devpick" class="devpick" :hidden="state.devices.length < 2">
        <span class="devpick-list">
          <button type="button" @click="viewDevice(d.serial)" :aria-pressed="d.serial === state.selectedSerial"
            v-for="d in state.devices"
            :key="d.serial"
            class="chip"
            :class="{ sel: d.serial === state.selectedSerial }"
            :title="chipTitle(d)"
          >
            <span class="chip-dot" :class="{ on: inCombo(d.serial) }" aria-hidden="true" />{{ deviceLabel(d) }}
          </button>
        </span>
      </span>
    </div>

    <div class="hdr-actions">
      <button
        id="btn-catalog"
        class="btn ghost catalog-toggle"
        type="button"
        aria-label="场景目录"
        @click="state.catalogOpen = !state.catalogOpen"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true">
          <path d="M4 7h16M4 12h16M4 17h10" />
        </svg>
        <span class="txt">场景目录</span>
      </button>
      <button
        id="btn-tour"
        class="btn ghost tour-btn-top"
        type="button"
        title="新手引导：从头讲一遍这个平台怎么用"
        aria-label="新手引导"
        @click="openTour(0)"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9.2" />
          <path d="M9.6 9.3a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .9-1 1.7v.3" />
          <path d="M12 17.2h.01" />
        </svg>
        <span class="txt">新手引导</span>
      </button>
      <button
        id="btn-mini"
        class="btn ghost"
        type="button"
        title="悬浮小窗：随时选卡、暂停、取消，主窗口最小化也看得见"
        aria-label="悬浮小窗"
        @click="toggleMini"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="3" y="4.5" width="18" height="15" rx="2.6" />
          <rect x="11.5" y="11" width="7" height="6" rx="1.4" />
        </svg>
        <span class="txt">小窗</span>
      </button>
      <button
        id="btn-update"
        class="btn ghost update-btn"
        type="button"
        :class="{ 'has-new': updateInfo.check?.newer }"
        :title="updateInfo.check?.newer
          ? `发现新版本 v${updateInfo.check.latest}（只需下载 ${((updateInfo.check.bytes || 0) / 1048576).toFixed(1)} MB）`
          : updateInfo.current ? `当前 v${updateInfo.current}，检查更新` : '检查更新'"
        aria-label="检查更新"
        @click="openUpdate"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M12 3.5v9.5" />
          <path d="M8.4 9.6 12 13.2l3.6-3.6" />
          <path d="M5 15.5v2.2a2.3 2.3 0 0 0 2.3 2.3h9.4a2.3 2.3 0 0 0 2.3-2.3v-2.2" />
        </svg>
        <span class="txt">更新</span>
        <i v-if="updateInfo.check?.newer" class="update-dot" aria-hidden="true" />
      </button>
      <button
        id="btn-scrcpy"
        class="btn ghost"
        type="button"
        :disabled="state.scrcpyDisabled"
        :title="state.scrcpyPath || '未找到 scrcpy.exe（可用 python main.py --scrcpy <路径> 指定）'"
        @click="launchScrcpy"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="6" y="2.8" width="12" height="18.4" rx="2.6" />
          <path d="M10 9.2 14.6 12 10 14.8z" />
        </svg>
        <span class="txt">scrcpy</span>
      </button>
      <button
        id="theme-toggle"
        class="theme-orb-btn"
        type="button"
        :class="{ open: themeMenuOpen }"
        :style="{ '--sw-a1': themeMeta.a1, '--sw-a2': themeMeta.a2 }"
        :title="`界面设置 · ${themeLabel}`"
        aria-label="界面设置与主题"
        aria-haspopup="dialog"
        :aria-expanded="themeMenuOpen"
        @click="ui.dialog = 'settings'"
      >
        <!-- 白天/夜晚图标：深色主题显示弯月 + 小星星，浅色主题显示小太阳，
             一眼就能看出这里是「换白天/夜晚」的入口。
             颜色全部取当前主题主色（--sw-a1 / --sw-a2），换主题时跟着渐变。 -->
        <span class="theme-icon" aria-hidden="true">
          <span class="ti-glow" />
          <!-- 太阳：圆芯 + 八道圆头短线，角度用 45° 旋转做悬停小动画 -->
          <svg class="ti-sun" viewBox="0 0 24 24" fill="none">
            <defs>
              <radialGradient id="tiSunFill" cx="34%" cy="28%" r="80%">
                <stop offset="0%" stop-color="#fffbe6" />
                <stop offset="55%" stop-color="var(--sw-a1, #ffd6ea)" />
                <stop offset="100%" stop-color="var(--sw-a2, #c3a6ff)" />
              </radialGradient>
            </defs>
            <g stroke="var(--sw-a1, #ffd6ea)" stroke-width="1.9" stroke-linecap="round">
              <path d="M12 3v2.1M12 18.9V21M3 12h2.1M18.9 12H21" />
              <path d="M7.12 7.12 5.64 5.64M16.88 16.88l1.48 1.48M16.88 7.12l1.48-1.48M7.12 16.88l-1.48 1.48" />
            </g>
            <circle cx="12" cy="12" r="5.2" fill="url(#tiSunFill)" />
            <circle cx="10.1" cy="10.1" r="1.5" fill="rgba(255,255,255,.55)" />
          </svg>
          <!-- 弯月：一轮胖胖的月牙 + 两颗闪烁小星，夜间主题用 -->
          <svg class="ti-moon" viewBox="0 0 24 24" fill="none">
            <defs>
              <linearGradient id="tiMoonFill" x1="6" y1="4" x2="20" y2="20" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="var(--sw-a1, #ffd6ea)" />
                <stop offset="100%" stop-color="var(--sw-a2, #c3a6ff)" />
              </linearGradient>
            </defs>
            <!-- 弯月用遮罩挖出来：外圆 R9 - 右上偏移的圆，得到一个胖胖的月牙，
                 比细月牙在 21px 下更容易认。缺口里放两颗小星星。 -->
            <mask id="tiMoonCut">
              <circle cx="12" cy="12" r="9" fill="#fff" />
              <circle cx="16.8" cy="8.8" r="8.2" fill="#000" />
            </mask>
            <circle cx="12" cy="12" r="9" fill="url(#tiMoonFill)" mask="url(#tiMoonCut)" />
            <path class="ti-star" d="M17.2 2.3c.3 1.5 1 2.2 2.5 2.5-1.5.3-2.2 1-2.5 2.5-.3-1.5-1-2.2-2.5-2.5 1.5-.3 2.2-1 2.5-2.5Z"
                  fill="var(--sw-a2, #c3a6ff)" />
            <circle class="ti-star ti-star-b" cx="21" cy="7.6" r=".9"
                    fill="var(--sw-a1, #ffd6ea)" />
          </svg>
        </span>
        <span class="settings-label">设置</span>
        <span class="orb-caret" aria-hidden="true">
          <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 4.6l3 2.9 3-2.9" />
          </svg>
        </span>
      </button>

    </div>
    <GlassDialog name="settings" title="界面设置" subtitle="外观和交互偏好会保存在此浏览器中。">
      <template #icon>
        <svg viewBox="0 0 24 24"><path d="M4 7h4m4 0h8M4 17h9m4 0h3"/><circle cx="10" cy="7" r="2.5"/><circle cx="15" cy="17" r="2.5"/></svg>
      </template>
      <h3>主题外观</h3>
        <div class="theme-menu-grid">
          <button
            v-for="(t, i) in THEMES"
            :key="t.id"
            type="button"
            class="theme-option"
            :class="{ on: state.theme === t.id, 'is-light': t.id === 'light' }"
            :style="{ '--i': i, '--t-bg': t.bg, '--t-a1': t.a1, '--t-a2': t.a2 }"
            :title="t.desc"
            :aria-pressed="state.theme === t.id"
            @click="toggleTheme(t.id)"
          >
            <!-- 迷你窗口预览：底色 + 两团主色光斑 + 一条顶栏 + 两块卡 -->
            <span class="theme-prev" aria-hidden="true">
              <span class="tp-orb tp-orb-a" />
              <span class="tp-orb tp-orb-b" />
              <span class="tp-bar" />
              <span class="tp-card tp-card-a" />
              <span class="tp-card tp-card-b" />
            </span>
            <span class="theme-option-meta">
              <span class="theme-option-name">{{ t.label }}</span>
              <span class="theme-option-desc">{{ t.desc }}</span>
            </span>
            <span class="theme-option-check" aria-hidden="true">
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
                <path d="M3.4 8.6l3 3 6.2-7" />
              </svg>
            </span>
          </button>
        </div>
      <h3>交互与动效</h3>
      <div class="settings-list">
        <label><span>鼠标跟随光效<small>在面板和卡面上显示高光与视差</small></span>
          <input type="checkbox" role="switch" v-model="ui.tracking" :disabled="reduceMotion" />
        </label>
        <label><span>减少动态效果<small>{{ ui.systemReduced ? '已跟随系统减少动效' : '关闭光效、弹性切换和图表动画' }}</small></span>
          <input type="checkbox" role="switch" :checked="reduceMotion" :disabled="ui.systemReduced" @change="ui.reduced = !ui.reduced" />
        </label>
        <label><span>自动展开控制台<small>{{ consoleState.mode === 'inline' ? '停靠模式下控制台始终可见' : '运行时展开，结束后收起自动打开的面板' }}</small></span>
          <input type="checkbox" role="switch" :checked="consoleState.auto" :disabled="consoleState.mode === 'inline'" @change="setAutoConsole(!consoleState.auto)" />
        </label>
      </div>
      <template #footer>
        <button type="button" class="sheet-btn" @click="ui.resetDock++; toast('Dock 已回到底部居中位置')">重置 Dock 位置</button>
        <button type="button" class="sheet-btn primary" @click="ui.dialog = null">完成</button>
      </template>
    </GlassDialog>
  </header>
</template>
