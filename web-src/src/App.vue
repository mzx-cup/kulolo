<script lang="ts">
import { defineComponent, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import TheTopbar from "@/components/TheTopbar.vue";
import GlassOptics from "@/components/GlassOptics.vue";
import TriggerPage from "@/components/TriggerPage.vue";
import DismissPage from "@/components/DismissPage.vue";

import DockBar from "@/components/DockBar.vue";
import ParamsPop from "@/components/ParamsPop.vue";
import ModalVerify from "@/components/ModalVerify.vue";
import ModalRetry from "@/components/ModalRetry.vue";
import ModalStop from "@/components/ModalStop.vue";
import ModalWidgetSetup from "@/components/ModalWidgetSetup.vue";
import ModalUpdate from "@/components/ModalUpdate.vue";
import UpdateDock from "@/components/UpdateDock.vue";
import ShotLightbox from "@/components/ShotLightbox.vue";
import CardZoom from "@/components/CardZoom.vue";
import ResultFx from "@/components/ResultFx.vue";
import { ui, reduceMotion } from "@/lib/interface";
import TaskCenter from "@/components/TaskCenter.vue";
import ToastBar from "@/components/ToastBar.vue";
import OnboardingTour from "@/components/OnboardingTour.vue";
import { state } from "@/stores/core";
import { initTheme, loadScenarios } from "@/actions/boot";
import { applyTheme } from "@/actions/theme";
import { refreshStatus, statusSchedule } from "@/actions/device";
import { poll, runScenario, syncView } from "@/actions/run";
import { shotSchedule, shotStateRefresh, setVisible, fetchShot, closeLightbox } from "@/actions/shot";
import { cycleScenario } from "@/actions/catalog";
import { oobeBlockReason } from "@/actions/oobe";
import { capsOf, primarySerial } from "@/actions/multi";
import { toast } from "@/actions/toast";
import { openTour, tourSeen } from "@/actions/tour";
import { startAutoCheckSchedule, stopAutoCheckSchedule, updateInfo } from "@/actions/update";

export default defineComponent({
  name: "App",
  components: {
    TheTopbar,
    GlassOptics,
    TriggerPage,
    DismissPage,
    DockBar,
    ParamsPop,
    ModalVerify,
    ModalRetry,
    ModalStop,
    ModalWidgetSetup,
    ModalUpdate,
    UpdateDock,
    ShotLightbox,
    CardZoom,
    ResultFx,
    TaskCenter,
    ToastBar,
    OnboardingTour,
  },
  setup() {
    watch(primarySerial, syncView);
    /** 轮播组件实例引用，用来把 ← / → 键盘事件转发进去 */
    const stageRef = ref<{ onKey: (dir: number) => void } | null>(null);

    /** 全局快捷键。原来这一大坨在 bind() 里，现在单独一个函数，
     *  顺序保持原样：先处理面板类（Ctrl+K / Ctrl+Enter / Esc / 斜杠），
     *  再处理方向键 —— 否则在输入框里按方向键会误切场景。 */
    function onKeydown(e: KeyboardEvent): void {
      /* 引导开着的时候把全局快捷键让出去：← → 要用来翻引导页，
         Ctrl+Enter 也别一按就在后台把场景跑起来。 */
      if (state.tourOpen || e.defaultPrevented) return;
      if (ui.dialog) {
        if (e.key === "Escape" && !document.querySelector(".sel-menu")) {
          e.preventDefault();
          ui.dialog = null;
        }
        return;
      }
      if (e.target instanceof Element && e.target.closest(".dockbar") && e.key.startsWith("Arrow")) return;
      const t = e.target as HTMLElement | null;
      const typing =
        !!t &&
        (t.tagName === "INPUT" ||
          t.tagName === "TEXTAREA" ||
          t.tagName === "SELECT" ||
          t.isContentEditable);
      const meta = e.ctrlKey || e.metaKey;

      if (state.widgetSetupOpen && state.widgetSetupSerial === state.selectedSerial) {
        if (e.key === "Escape") state.widgetSetupOpen = false;
        if (e.key === "Escape" || (meta && e.key === "Enter")) e.preventDefault();
        return;
      }

      if (meta && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        openSearch();
        return;
      }
      if (meta && e.key === "Enter") {
        e.preventDefault();
        if (state.dockPage === "dismiss") {
          toast("先切回「触发」页再运行场景", true);
          return;
        }
        if (state.selected?.wip_note) {
          toast(state.selected.wip_note, true);
          return;
        }
        if (state.selected?.unsupported_note) {
          toast(state.selected.unsupported_note, true);
          return;
        }
        // OOBE 国家门禁：节日卡片要求设备国家=中国，不对时快捷键也不放行。
        const blocked = oobeBlockReason(state.selected, capsOf(state.selectedSerial));
        if (blocked) {
          toast(blocked, true);
          return;
        }
        void runScenario();
        return;
      }
      if (e.key === "Escape") {
        if (state.lightboxOpen) {
          closeLightbox();
          return;
        }
        if (state.paramsOpen) {
          /* 浮层里可能嵌着 SelectMenu 的选项列表（也挂 body 上）。
             那一层开着时 Esc 先归它：一次按键把菜单和浮层一起关掉，
             用户只是想收起选项，却连整块参数面板都丢了。
             SelectMenu 是通用组件、选项列表又是 Teleport 出去的，
             没有共享状态可查，只能看 DOM 里还有没有 .sel-menu。 */
          if (document.querySelector(".sel-menu")) return;
          state.paramsOpen = false;
          return;
        }
        if (state.updateOpen) {
          if (!["applying", "restarting"].includes(updateInfo.status?.state || "")) state.updateOpen = false;
          return;
        }
        if (state.stopOpen) {
          state.stopOpen = false;
          return;
        }
        if (state.query) {
          state.query = "";
          return;
        }
        return;
      }
      if (e.key === "/" && !typing && !meta) {
        e.preventDefault();
        openSearch();
        return;
      }
      if (typing) return;
      /* 卡片数据页没有轮播/场景列表，方向键不该在背后偷偷切卡 */
      if (state.dockPage === "dismiss") return;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        stageRef.value?.onKey(e.key === "ArrowRight" ? 1 : -1);
        return;
      }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        cycleScenario(e.key === "ArrowDown" ? 1 : -1);
      }
    }

    function openSearch(): void {
      window.setTimeout(() => {
        const el = document.querySelector<HTMLInputElement>("#cat-search");
        el?.focus();
        el?.select();
      }, 90);
    }

    function onVisibility(): void {
      const v = !document.hidden;
      setVisible(v);
      shotSchedule();
      shotStateRefresh();
      if (v) {
        void poll();
        void refreshStatus();
      }
    }

    /* 液态玻璃光晕：全局 pointermove 把光标坐标写进 hover 中卡片/控件的
     *  --mx / --my（百分比），CSS 用它定位跟随指针的径向光斑；中央大卡
     *  再叠加轻微 3D 倾斜。只写 CSS 变量，不做 DOM 增删。
     *
     *  GLOW_SEL 是「哪些元素有光晕」的唯一事实来源：
     *  .glow-target 是显式标注（模板里挂的），后面那串是自动覆盖
     *  （面板 / 按钮 / 芯片 / 卡片等玻璃面），与 _liquid.scss 里的
     *  强度分级一一对应。命中即写变量，没命中就什么都不做。 */
    const GLOW_SEL = [
      ".glow-target", ".shelf-pane", ".dockbar-shell", ".glass-sheet", ".plan-device", ".plan-step", ".params-pop", ".modal-card", ".sheet-btn",
      ".metric-card",
      ".range-switch button",
      ".sel-btn",
      ".panel",
      ".device-panel",
      ".catnav",
      ".catalog",
      ".stage-card",
      ".recentbar-card",
      ".dock-btn",
      ".dismiss-obs-btn",
      ".dismiss-step",
      ".btn",
      ".icon-btn",
      ".vbtn",
      ".commit",
      ".stage-icbtn",
      ".filter",
      ".chip",
      ".recent-chip",
      ".catnav-subitem",
      ".catnav-item-inner",
      ".catnav-fold",
      ".card",
      ".theme-option",
      ".sel-opt",
    ].join(",");

    const light = ref<HTMLElement>();
    watch([reduceMotion, () => ui.tracking], clearPointer);
    let pointerFrame: number | null = null;
    let latestPointer: PointerEvent | null = null;
    let tiltedCard: HTMLElement | null = null;

    function resetTilt(): void {
      tiltedCard?.style.removeProperty("--tilt-y");
      tiltedCard?.style.removeProperty("--tilt-x");
      tiltedCard?.style.removeProperty("--orbit-offset");
      tiltedCard = null;
    }

    function clearPointer(): void {
      if (pointerFrame !== null) cancelAnimationFrame(pointerFrame);
      pointerFrame = null;
      latestPointer = null;
      light.value?.classList.remove("lit");
      resetTilt();
    }

    function onPointerMove(e: PointerEvent): void {
      if (!ui.tracking || reduceMotion.value || e.pointerType === "touch") return;
      latestPointer = e;
      if (pointerFrame !== null) return;
      pointerFrame = window.requestAnimationFrame(() => {
        pointerFrame = null;
        if (latestPointer) paintPointer(latestPointer);
        latestPointer = null;
      });
    }

    function paintPointer(e: PointerEvent): void {
      if (light.value) {
        light.value.style.transform = "translate3d(" + e.clientX + "px," + e.clientY + "px,0)";
        light.value.classList.add("lit");
      }
      const glow = (e.target as HTMLElement | null)?.closest<HTMLElement>(GLOW_SEL) ?? null;
      if (glow) {
        const r = glow.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          glow.style.setProperty("--mx", (((e.clientX - r.left) / r.width) * 100).toFixed(2) + "%");
          glow.style.setProperty("--my", (((e.clientY - r.top) / r.height) * 100).toFixed(2) + "%");
        }
      }
      /* 中央大卡的 3D 倾斜：拖拽时由 ScenarioStage 自己接管 --dx，
       *  这里只做悬停时的轻倾斜（拖拽中禁用，避免双重 transform 打架） */
      const center = (e.target as HTMLElement | null)?.closest<HTMLElement>(".stage-card.is-center");
      if (tiltedCard !== center) resetTilt();
      if (!center) return;
      if (center.closest(".stage-viewport")?.matches(".dragging, .settling")) {
        resetTilt();
        return;
      }
      if (center.contains(e.target as Node)) {
        tiltedCard = center;
        const r = center.getBoundingClientRect();
        const px = (e.clientX - r.left) / r.width - 0.5;
        const py = (e.clientY - r.top) / r.height - 0.5;
        center.style.setProperty("--tilt-y", (px * 16).toFixed(2) + "deg");
        center.style.setProperty("--tilt-x", (-py * 13).toFixed(2) + "deg");
        center.style.setProperty("--orbit-offset", (-px * 20).toFixed(1) + "px");
      } else {
        resetTilt();
      }
    }

    /* 涟漪：挂在全局 pointerdown 上，只对指定控件生效 */
    function onPointerDown(e: PointerEvent): void {
      if (e.button !== 0 || reduceMotion.value) return;
      const el = (e.target as HTMLElement | null)?.closest<HTMLElement>(
        ".commit,.vbtn,.btn,.filter,.icon-btn,.dock-btn,.stage-icbtn,.range-switch button,.sel-btn",
      );
      if (!el || (el as HTMLButtonElement).disabled) return;
      const r = document.createElement("span");
      r.className = "ripple";
      /* 行内锁死 absolute：涟漪绝不能变成 .icon-btn(grid) 的布局内格子，
       * 否则会把 svg 挤偏（点击瞬间图标右上跳）——样式表里 .ripple 的
       * absolute 曾被 _liquid.scss 的 `.icon-btn > * { position: relative }`
       * 同特异度覆盖，行内样式不受层叠影响，作为最终保险。 */
      r.style.position = "absolute";
      const rect = el.getBoundingClientRect();
      const d = Math.max(rect.width, rect.height) * 2;
      r.style.width = r.style.height = d + "px";
      r.style.left = e.clientX - rect.left - d / 2 + "px";
      r.style.top = e.clientY - rect.top - d / 2 + "px";
      el.appendChild(r);
      r.addEventListener("animationend", () => r.remove());
      window.setTimeout(() => r.remove(), 900);
    }

    let loopTimer: number | null = null;
    /** 左侧场景中心与右侧「实时画面」等高的高度同步器 */
    let sideResizeObserver: ResizeObserver | null = null;

    /** 把右侧设备面板（实时画面）的实际高度写成 --side-h，
     *  让左侧 .catnav 与之等高（顶部 sticky 已对齐，长度也一致）。
     *  用 ResizeObserver 而非硬编码：设备信息（电量/系统版本）显隐时
     *  面板高度会变，跟着变才不会错位。 */
    function syncSideHeight(): void {
      const device = document.querySelector<HTMLElement>(".device-panel");
      if (!device) return;
      const apply = () => {
        const h = device.getBoundingClientRect().height;
        if (h > 0) document.documentElement.style.setProperty("--side-h", `${Math.round(h)}px`);
      };
      apply();
      sideResizeObserver?.disconnect();
      sideResizeObserver = new ResizeObserver(apply);
      sideResizeObserver.observe(device);
    }

    /* 在新页进入时量设备栏。切换时两个页面会短暂同时存在。 */
    function onPageEnter(): void {
      // 两页内容高度不同，沿用前一页的滚动位置会让新页标题落到顶栏下面。
      window.scrollTo({ top: 0, behavior: "instant" });
      if (state.dockPage === "trigger") {
        void nextTick(() => syncSideHeight());
      } else {
        /* 卡片数据页没有 .device-panel，断掉观测器 */
        sideResizeObserver?.disconnect();
        sideResizeObserver = null;
      }
    }

    onMounted(async () => {
      initTheme();
      applyTheme(state.theme, false);

      await refreshStatus();
      shotStateRefresh();
      shotSchedule();
      statusSchedule();

      /* 页面一打开就尝试抓一帧（状态接口有时要等几秒，别让画面空着） */
      window.setTimeout(() => {
        if (state.connected === true && !state.running && !state.starting && !state.hasShot) {
          void fetchShot("初始画面 " + new Date().toLocaleTimeString());
        }
      }, 1200);

      try {
        await loadScenarios();
      } catch (err) {
        console.error(err);
        toast("界面初始化失败，请刷新页面", true);
      }
      void poll();
      loopTimer = window.setInterval(() => {
        if (!document.hidden) void poll();
      }, 600);

      /* 启动时静默查一次，之后应用常驻期间每小时再查（两次尝试至少间隔 1 小时）；
         安装版有新版本时顶栏「更新」按钮点红点，不弹窗、不打断。排在这里而不是
         首屏之前，是因为网络慢的时候不能拖住场景列表。 */
      startAutoCheckSchedule();

      /* 第一次进站自动放一遍引导。等一拍再弹：卡片目录、设备状态这些
         要等首屏数据回来才量得准，太早弹会指到空位。 */
      if (!tourSeen()) {
        window.setTimeout(() => {
          if (!state.tourOpen) openTour(0);
        }, 1400);
      }

      document.addEventListener("keydown", onKeydown);
      document.addEventListener("visibilitychange", onVisibility);
      document.addEventListener("pointerdown", onPointerDown);
      document.addEventListener("pointermove", onPointerMove, { passive: true });
      document.documentElement.addEventListener("pointerleave", clearPointer);
      window.addEventListener("blur", clearPointer);

      /* 首屏渲染完成后给 shell 加 page-loaded 类，触发整页淡入 */
      window.requestAnimationFrame(() => {
        document.documentElement.classList.add("page-loaded");
        /* 布局稳定后同步左右侧栏等高 */
        syncSideHeight();
      });
    });

    onUnmounted(() => {
      stopAutoCheckSchedule();
      if (loopTimer !== null) clearInterval(loopTimer);
      sideResizeObserver?.disconnect();
      sideResizeObserver = null;
      document.removeEventListener("keydown", onKeydown);
      document.removeEventListener("visibilitychange", onVisibility);
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("pointermove", onPointerMove);
      document.documentElement.removeEventListener("pointerleave", clearPointer);
      window.removeEventListener("blur", clearPointer);
      clearPointer();
    });

    return { state, stageRef, onPageEnter, light };
  },
});
</script>

<template>
  <GlassOptics />
  <!-- 背景层：柔光晕 + 简笔画散落底纹（太阳/云/树/房子/动物…随机排布） -->
  <div class="ambient" aria-hidden="true">
    <span class="doodles"></span>
    <span class="aurora" />
  </div>
  <div ref="light" class="pointer-light" aria-hidden="true" />
  <a class="skip-link" href="#sc-title">跳到场景内容</a>

  <TheTopbar />

  <!-- 连接状态提示：poll 连续失败时显示，恢复后自动消失 -->
  <div v-if="state.apiError" class="api-error-bar" role="alert">
    <span class="api-error-icon">⚠</span> {{ state.apiError }}
  </div>

  <main class="shell">
    <div class="scrim" :class="{ show: state.catalogOpen }" :hidden="!state.catalogOpen" @click="state.catalogOpen = false" />

    <!-- 两页交叠过渡，保留各自状态，图表在卡片页内按需加载。 -->
    <div class="page-slot">
      <Transition name="dockpage" @enter="onPageEnter">
        <KeepAlive>
          <TriggerPage v-if="state.dockPage === 'trigger'" ref="stageRef" key="trigger" />
          <DismissPage v-else key="dismiss" />
        </KeepAlive>
      </Transition>
    </div>
  </main>

  <DockBar />

  <ParamsPop />

  <ModalVerify />
  <ModalRetry />
  <ModalStop />
  <ModalWidgetSetup />
  <ModalUpdate />
  <UpdateDock />
  <ShotLightbox />
  <CardZoom />
  <ResultFx />
  <!-- 两个页面共用同一份任务队列和设备监控。 -->
  <TaskCenter />
  <OnboardingTour />
  <ToastBar />
</template>
