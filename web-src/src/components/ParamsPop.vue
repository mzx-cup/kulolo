<script lang="ts">
import {
  computed,
  defineComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { state } from "@/stores/core";
import type { ScenarioParam } from "@/types/api";
import { MANUAL_FLIGHT_KEYS, isInlineParam, isVisibleParam, resetParams, setParam, usesTrainQuota } from "@/actions/params";
import { resetRunUi } from "@/actions/session";
import { toast } from "@/actions/toast";
import { replayClass } from "@/lib/dom";
import SelectMenu from "@/components/SelectMenu.vue";

/** 浮层与锚点按钮之间的间距（px） */
const GAP = 12;
/** 浮层与视口边缘至少留出的空白 */
const EDGE = 12;
/** 期望宽度：够放「标签 + 输入框」，又不至于糊住半张卡 */
const WIDTH = 396;
/** 最高多少，超出在内部滚。够放下 6~7 行字段，再高就压住半张卡了 */
const MAX_H = 630;

type Group = { id: string; title: string; keys: string[]; hint?: string; closed?: boolean };
const TRIP_GROUPS: Group[] = [
  { id: "trip", title: "行程", keys: ["flight_source", "flight_no", "train_no", "train_station",
    "changed_train_no", "travel_date"] },
  { id: "route", title: "按路线查询", keys: ["dep_city", "arr_city"],
    hint: "路线留空时先查上海出发，找不到合格班次再扩大到全国。" },
  { id: "card", title: "卡片选项", keys: ["trigger_app"], closed: true },
  { id: "manual", title: "手填行程", keys: MANUAL_FLIGHT_KEYS },
  { id: "advanced", title: "高级设置", keys: ["lead_hours", "mode", "delay_minutes",
    "wait_sec", "off_sec", "drop_other", "auto_retry", "reset_freq"], closed: true },
];
const TRIP_LABELS: Record<string, string> = {
  flight_source: "航班信息来源", flight_no: "航班号", travel_date: "出发日期",
  dep_city: "出发地", arr_city: "目的地", new_gate: "新检票口",
  baggage_no: "行李转盘", wait_sec: "找卡超时",
  from_city: "出发城市", to_city: "到达城市", from_code: "出发机场代码", to_code: "到达机场代码",
  from_terminal: "出发航站楼", to_terminal: "到达航站楼", depart_hour: "起飞 · 时",
  depart_minute: "起飞 · 分", arrive_hour: "到达 · 时", arrive_minute: "到达 · 分",
  checkin_table: "值机柜台",
};
const TRIP_PLACEHOLDERS: Record<string, string> = {
  travel_date: "留空使用手机当天", baggage_no: "填写转盘编号",
  train_no: "留空自动选车", changed_train_no: "留空随路线查询", train_station: "随车次自动选择",
  dep_city: "留空自动查询", arr_city: "留空不限目的地",
};

/**
 * 运行参数浮层。
 *
 * 交互形态是「贴着按钮的下拉菜单」：点中间卡右侧那几个滑块图标，
 * 面板从**按钮右方**展开、向右生长，顶端与按钮对齐；不像原来的抽屉
 * 那样占满整屏高、还带一层盖住整页的遮罩。
 *
 * 为什么必须 Teleport 到 body + position: fixed：
 * 卡片（.stage-card）与舞台视口都带 overflow，浮层挂在卡片里会先被裁掉
 * ——裁剪发生在层叠之前，调 z-index 没用（SelectMenu 里踩过同一个坑）。
 * 代价是要按按钮矩形自己算坐标，并在滚动 / 缩放 / 布局变化时重算。
 */
export default defineComponent({
  name: "ParamsPop",
  components: { SelectMenu },
  setup() {
    const sel = computed(() => state.selected);
    const autoTrainQuota = computed(() => usesTrainQuota(sel.value?.id, state.params.mode));
    const tripSettings = computed(() => {
      const id = sel.value?.id ?? "";
      return id.startsWith("train_") || ["flight_reminder", "transfer_ride",
        "airport_security", "baggage_carousel"].includes(id);
    });
    /* 触发语言 / 第几次触发已经搬到卡片上（收藏按钮上下），浮层里不再重复一遍。 */
    const params = computed<ScenarioParam[]>(() => {
      const visible = (sel.value?.params ?? []).filter((p) => !isInlineParam(p) && isVisibleParam(p.key));
      if (!tripSettings.value) return visible;
      return visible.map((p) => ({
        ...p,
        label: TRIP_LABELS[p.key] ?? p.label,
        placeholder: p.key === "flight_no"
          ? (state.params.flight_source === "manual" ? "填写航班号" : "留空自动查询")
          : TRIP_PLACEHOLDERS[p.key] ?? p.placeholder,
      }));
    });

    /* 分组：同一件事的参数挨在一起，组内保持后端给的顺序。
       ——为什么要在前端重排：参数是各场景自己声明的，main.py 还会在末尾
       「缺才补」火车/航班那几项（dep_city、arr_city 就常被挤到最后），
       于是「车次 / 出发站 / 始发城市 / 终点城市」被 travel_date、wait_sec 隔开。
       后端顺序是接口形状，不适合直接当界面顺序。 */
    const GROUPS: Group[] = [
      { id: "source", title: "数据来源", keys: ["flight_source"] },
      { id: "trip", title: "车次 / 航班", keys: ["train_no", "train_station", "changed_train_no", "new_gate", "flight_no"] },
      { id: "route", title: "城市（留空按车次/航班号查）", keys: ["dep_city", "arr_city"] },
      { id: "manual", title: "手填行程", keys: MANUAL_FLIGHT_KEYS },
      { id: "time", title: "日期与时间", keys: ["travel_date", "offset_days", "day_offset", "days",
        "depart_hour", "depart_minute", "arrive_hour", "arrive_minute", "lead_hours",
        "hour", "minute", "day", "month", "year"] },
      { id: "run", title: "运行方式", keys: ["mode", "method", "trigger_app", "drop_other", "sms_writer"] },
      { id: "wait", title: "等待与频控", keys: ["wait_sec", "off_sec", "accum_min", "gap_min", "gap",
        "lead_min", "settle_sec", "wait_min", "scan_sec", "warmup_min", "alarm_wait", "play_sec",
        "auto_retry", "reset_freq"] },
    ];
    /** 归组后的渲染顺序：known 组按 GROUPS 顺序、丢空组；剩下的进「其它」，保持后端顺序 */
    const groups = computed(() => {
      const rest = [...params.value];
      const out: (Omit<Group, "keys"> & { items: ScenarioParam[] })[] = [];
      for (const g of (tripSettings.value ? TRIP_GROUPS : GROUPS)) {
        const items: ScenarioParam[] = [];
        for (const key of g.keys) {
          const at = rest.findIndex((p) => p.key === key);
          if (at >= 0) items.push(rest.splice(at, 1)[0]);
        }
        if (items.length) {
          const openCard = g.id === "card" && sel.value?.id === "airport_security";
          out.push({ id: g.id, title: g.title, items, hint: g.hint, closed: openCard ? false : g.closed });
        }
      }
      if (rest.length) out.push({ id: "misc", title: "其它", items: rest });
      return out;
    });
    /** 太长的组默认收起（不然一屏放不下常用项）。
     *  「手填行程」例外：这一组只在选了手填时才出现，出现就是要填，收起来反而多一次点击。 */
    const LONG_GROUP = 7;
    const collapsed = ref<Record<string, boolean>>({});
    function isCollapsed(g: { id: string; items: ScenarioParam[]; closed?: boolean }): boolean {
      if (groups.value.length === 1) return false;
      return collapsed.value[g.id] ?? g.closed ?? (g.id !== "manual" && g.items.length > LONG_GROUP);
    }
    function toggle(g: { id: string; items: ScenarioParam[]; closed?: boolean }): void {
      collapsed.value[g.id] = !isCollapsed(g);
      /* 展开/收起会改变面板高度，重新夹一次视口 */
      void nextTick(place);
    }
    /** 这一项是否被改过（state.params 里每个键都有值，得跟默认值比） */
    function isChanged(p: ScenarioParam): boolean {
      if (p.type === "time") {
        const h = state.params[`${p.key}.h`] ?? String(p.h ?? 9);
        const m = state.params[`${p.key}.m`] ?? String(p.m ?? 30);
        return h !== String(p.h ?? 9) || m !== String(p.m ?? 30);
      }
      const fallback = String(p.value ?? (p.type === "select" ? p.options?.[0]?.v ?? "" : ""));
      return (state.params[p.key] ?? fallback) !== fallback;
    }
    /** 折叠组尾部显示已改动的项数，收起也知道里面有没有动过 */
    function changedCount(g: { items: ScenarioParam[] }): number {
      return g.items.filter(isChanged).length;
    }
    /** 这一行要不要竖排（标签一行、输入框独占一行）。
     *  只有文本项需要，而且按「组」统一：同一组里只要有一项标签长到横排放不下，
     *  整组的文本框都竖排 —— 否则一组里两行横排夹一行竖排，输入框左右参差不齐。 */
    function isWide(g: { items: ScenarioParam[] }, p: ScenarioParam): boolean {
      if (p.type !== "text") return false;
      return g.items.some((it) => it.type === "text" && (it.label ?? "").length > 9);
    }

    const panel = ref<HTMLElement | null>(null);
    const style = ref<Record<string, string>>({});
    /** 面板朝哪边展开：right=按钮右侧（默认），left=空间不够时翻到左侧 */
    const side = ref<"right" | "left">("right");

    /** 锚点按钮当前的视口矩形。
     *  state 里那份是点击瞬间的快照，页面滚动或布局变化后就过期了，
     *  所以每次都优先回 DOM 里量一次；量不到（按钮被销毁）才退回快照。 */
    function anchorRect(): { left: number; top: number; right: number; bottom: number; width: number; height: number } | null {
      const el = document.querySelector<HTMLElement>(".stage-card.is-center [data-params-anchor]");
      if (el) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
        }
      }
      return state.paramsAnchor;
    }

    /** 按锚点按钮的视口矩形算出面板位置；右边放不下就翻到左边 */
    function place(): void {
      const a = anchorRect();
      if (!a) return;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const width = Math.min(WIDTH, vw - EDGE * 2);

      let nextSide: "right" | "left" = "right";
      let left = a.right + GAP;
      if (left + width > vw - EDGE) {
        const flipped = a.left - GAP - width;
        if (flipped >= EDGE) {
          left = flipped;
          nextSide = "left";
        } else {
          /* 两侧都放不下：夹在视口里，优先靠右 */
          left = Math.max(EDGE, vw - width - EDGE);
        }
      }
      side.value = nextSide;

      /* 垂直方向：优先让上沿对齐按钮，放不下就整体往上顶。
       * 限高按「整屏可用高度」算，而不是只看按钮下方 —— 参数一多，
       * 只按下沿算会把面板压成一条缝，里面只能滚两行（原来就是这个问题）。 */
      const maxH = Math.min(MAX_H, vh - EDGE * 2);
      const h = Math.min(panel.value?.offsetHeight ?? maxH, maxH);
      let top = vw < 560 ? vh - EDGE - h : a.top;
      if (top + h > vh - EDGE) top = vh - EDGE - h;
      if (top < EDGE) top = EDGE;

      /* 连接处的琥珀色短线始终对准按钮中心 */
      const accentY = Math.max(10, a.top + a.height / 2 - top - 10);

      style.value = {
        left: `${Math.round(left)}px`,
        top: `${Math.round(top)}px`,
        width: `${Math.round(width)}px`,
        maxHeight: `${Math.round(maxH)}px`,
        "--arrow-y": `${Math.round(accentY)}px`,
      };
    }

    function close(): void {
      state.paramsOpen = false;
    }

    function onReset(): void {
      if (!sel.value) return;
      resetParams();
      resetRunUi();
      toast("已恢复默认参数");
    }

    function onInput(p: ScenarioParam, e: Event): void {
      const el = e.target as HTMLInputElement;
      setParam(p.key, el.value);
      replayClass(el, "pop", 220);
    }

    function onTimePart(p: ScenarioParam, part: "h" | "m", e: Event): void {
      const el = e.target as HTMLInputElement;
      setParam(`${p.key}.${part}`, el.value);
      replayClass(el, "pop", 220);
    }

    function onSelect(p: ScenarioParam, value: string): void {
      setParam(p.key, value);
    }

    function timeH(p: ScenarioParam): string {
      return state.params[`${p.key}.h`] ?? String(p.h ?? 9);
    }
    function timeM(p: ScenarioParam): string {
      return state.params[`${p.key}.m`] ?? String(p.m ?? 30);
    }

    /** 点外面关掉。锚点按钮、面板自身、面板里 SelectMenu 的浮层（也挂在 body 上）都要放行 */
    function onDocClick(e: MouseEvent): void {
      if (!state.paramsOpen) return;
      const t = e.target as HTMLElement | null;
      if (!t) return;
      if (panel.value?.contains(t)) return;
      if (t.closest("[data-params-anchor]")) return;
      if (t.closest(".sel-menu")) return;
      state.paramsOpen = false;
    }

    /** fixed 定位不会跟着页面滚，滚动 / 缩放时重算 */
    function onViewportChange(): void {
      if (state.paramsOpen) place();
    }

    /* 切卡就把面板收起来：面板里的字段属于上一张卡，留着会张冠李戴。
       内容变化导致面板高度变了，也要重新夹一次视口。 */
    watch(
      () => state.selected?.id,
      () => { state.paramsOpen = false; collapsed.value = {}; },
    );
    watch(
      () => state.paramsOpen,
      (open) => {
        if (!open) return;
        place();
        void nextTick(() => { place(); void nextTick(place); });
      },
    );
    watch(params, () => {
      if (state.paramsOpen) void nextTick(place);
    });

    onMounted(() => {
      document.addEventListener("click", onDocClick, true);
      window.addEventListener("scroll", onViewportChange, true);
      window.addEventListener("resize", onViewportChange);
    });
    onBeforeUnmount(() => {
      document.removeEventListener("click", onDocClick, true);
      window.removeEventListener("scroll", onViewportChange, true);
      window.removeEventListener("resize", onViewportChange);
    });

    return {
      state, sel, params, groups, panel, style, side, tripSettings, autoTrainQuota,
      isCollapsed, toggle, changedCount, isWide,
      onReset, onInput, onTimePart, onSelect, timeH, timeM, close,
    };
  },
});
</script>

<template>
  <Teleport to="body">
    <transition name="ppop">
      <div
        v-if="state.paramsOpen"
        ref="panel"
        class="params-pop"
        :class="[`side-${side}`, { 'trip-settings': tripSettings }]"
        role="dialog"
        aria-label="运行参数"
        :style="style"
      >
        <div class="ppop-head">
          <div class="ppop-title">
            <span class="ppop-kicker">参数设置 · {{ params.length }} 项</span>
            <h4>{{ sel ? sel.title : "参数配置" }}</h4>
          </div>
          <button class="icon-btn sm" type="button" aria-label="关闭参数浮层" @click="close">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
          </button>
        </div>

        <div class="ppop-body">
          <span v-if="!params.length" class="no-params">这个场景没有可调参数，直接点「一键运行」即可。</span>

          <section v-for="g in groups" :key="g.id" class="pgroup" :class="{ folded: isCollapsed(g) }">
            <button
              v-if="groups.length > 1"
              class="pgroup-head"
              type="button"
              :aria-expanded="!isCollapsed(g)"
              @click="toggle(g)"
            >
              <span class="pgroup-title">{{ g.title }}</span>
              <span v-if="changedCount(g)" class="pgroup-badge" :title="`已改 ${changedCount(g)} 项`">{{ changedCount(g) }}</span>
              <span v-if="!tripSettings" class="pgroup-count">{{ g.items.length }}</span>
              <span class="pgroup-rule" aria-hidden="true"></span>
              <svg class="pgroup-caret" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
            </button>

            <p v-if="g.hint && !isCollapsed(g)" class="pgroup-hint">{{ g.hint }}</p>
            <p v-if="g.id === 'trip' && autoTrainQuota && !isCollapsed(g)" class="pgroup-hint">
              <template v-if="sel?.id === 'train_gate_change'">车次和出发站留空，自动从全国铁路枢纽选车。</template>
              <template v-if="sel?.id === 'train_first_show'">火车出发提醒、检票口提醒和检票口变更共用额度，每台手机每天最多下发 2 次。按手机日期计数，满额后自动逐日重试，次数不限，可手动停止。</template>
              <template v-else>部分系统每天共享 2 次。额度用满后会自动查找下一天的合格班次。</template>
            </p>
            <div v-if="!isCollapsed(g)" class="params" :class="{ 'manual-grid': tripSettings && g.id === 'manual' }">
            <label v-for="(p, i) in g.items" :key="p.key" class="field" :class="{ grow: isWide(g, p) }" :style="{ '--i': String(i) }">
              <span class="lbl">{{ p.label }}</span>

              <template v-if="p.type === 'time'">
                <input :id="`pp-${p.key}-hour`" class="w2" type="number" inputmode="numeric" min="0" max="23" :value="timeH(p)" :aria-label="`${p.label} · 时`" @input="onTimePart(p, 'h', $event)" />
                <span class="sep">:</span>
                <input :id="`pp-${p.key}-min`" class="w2" type="number" inputmode="numeric" min="0" max="59" :value="timeM(p)" :aria-label="`${p.label} · 分`" @input="onTimePart(p, 'm', $event)" />
              </template>

              <template v-else-if="p.type === 'select'">
                <SelectMenu
                  :id="`pp-${p.key}`"
                  :label="p.label"
                  :options="(p.options ?? []).map((o) => ({ v: String(o.v), t: o.t }))"
                  :model-value="state.params[p.key] ?? String(p.value ?? '')"
                  @update:model-value="(v: string) => onSelect(p, v)"
                />
              </template>

              <template v-else>
                <input
                  :id="`pp-${p.key}`"
                  :type="p.type === 'number' ? 'number' : 'text'"
                  :inputmode="p.type === 'number' ? 'numeric' : undefined"
                  :min="p.type === 'number' ? p.min : undefined"
                  :max="p.type === 'number' ? p.max : undefined"
                  :placeholder="p.type === 'text' ? (p.placeholder ?? '') : undefined"
                  :autocomplete="p.type === 'text' ? 'off' : undefined"
                  :spellcheck="p.type === 'text' ? false : undefined"
                  :value="state.params[p.key] ?? ''"
                  @input="onInput(p, $event)"
                />
                <span v-if="p.unit" class="unit">{{ p.unit }}</span>
              </template>
            </label>
            </div>
          </section>
        </div>

        <div class="ppop-foot">
          <button class="link-btn" type="button" :hidden="params.length === 0" @click="onReset">重置默认</button>
          <button class="btn ghost" type="button" @click="close">完成</button>
        </div>
      </div>
    </transition>
  </Teleport>
</template>
