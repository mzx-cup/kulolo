import { state } from "@/stores/core";
import type { CardShot } from "@/types/api";
import { cardArt, cardLangArts, cardVariantLabel, immersiveGallery, shotUrl, type CardLangArt } from "@/lib/cardArt";

/** 卡片实拍：放大查看 + 取图地址。
 *
 *  单独一个文件是因为「组件里点一下」和「别处要算同一个 URL」是两件事：
 *  CardPanel 渲染缩略图，CardZoom 渲染大图，两边必须用**同一套规则**决定
 *  「这张卡该显示哪张图」（实拍优先、退回设计稿），否则点开大图会发现
 *  缩略图和大图不是同一张。 */

/** 这张卡当前该显示的图地址；既没采集过也没设计稿则返回空串。
 *
 *  多语言卡（一键打车 / 一键点餐 / 重要日 8 张）**固定用第一张素材图**
 *  （约定排在最前的是中文版），不跟实拍图走：实拍图是「上一次跑场景时
 *  真机什么语言就截到什么语言」，中文机上截到中文、阿语机上截到阿语，
 *  缩略图会随上次运行的语言跳来跳去。用户要求场景中心一律显示中文版，
 *  所以这里对这批卡跳过实拍、直接用静态素材。
 *
 *  实拍优先用「我正在看的那台」拍的：多机并行时 A 拍的图不该出现在 B 的
 *  卡片上，否则切设备看不出差别。取不到再看跨设备的最新一张（老数据没有
 *  serial，或者那台还没跑过这张卡）。 */
export function artFor(scenarioId: string): string {
  const langs = cardLangArts(scenarioId);
  if (langs.length) return langs[0].src;
  const shot = shotOf(scenarioId);
  if (shot) return shotUrl(scenarioId, shot.ts, shot.serial || undefined);
  return cardArt(scenarioId)?.src ?? "";
}

/** 场景中心 / 最近栏 / 舞台卡用的**小图**地址（不是灯箱那张）。

 *  为什么还要专门派生一档：卡片原图是 512×512 的设计稿（200~400KB）或者
 *  1080×2364 的整屏实拍（单张能到 2MB），而这三个地方只显示 30~62px。
 *  直接吃原图等于「为了一个 30px 的方块下一张 2MB 的图」——滚动时几十张
 *  一起排队下载、再一起解码，就出现了划快之后先白一片、等一秒才出来的延迟，
 *  以及展开分组那一下的掉帧。
 *
 *  现在统一走 /api/cards/…?w=<宽度>：服务端把卡片缩成那一档 WebP（3~5KB，
 *  比原图小 50~100 倍），同一个 URL 同一个宽度永远是同一张图，可以强缓存，
 *  滚动来回不会再打网络。
 *
 *  静态素材也走这条路：它们和实拍图在服务端是同一个路由（`./cards/x.png`
 *  → `/api/cards/x.png?w=96`），所以「有没有派生图」不用前端判断——
 *  服务端缩不出来会退回原图，最多慢一点，不会裂。
 *
 *  @param width 期望的 CSS 显示宽度 ×（2 倍屏）。不传就用 96，够 30px 用。
 */
export function previewUrl(scenarioId: string, width = 96): string {
  const src = artFor(scenarioId);
  if (!src) return "";
  // 静态素材（./cards/x.png）：服务端看到 ?w= 会现场缩一版 WebP；
  // 缩不出来（比如 dev server 直接吐原图）就还是那张 PNG，最多慢一点。
  if (src.startsWith("./cards/")) return `${src}?w=${width}`;
  // 实拍图（/api/cards/<id>.png?ts=&serial=）：沿用 artFor 选中的那台，
  // 否则切设备时缩略图会跟灯箱对不上（同一场景在不同机器上各有一张）。
  if (src.startsWith("/api/cards/")) {
    const plain = src.slice("/api/cards/".length).split("?")[0];
    const sid = plain.endsWith(".png") ? plain.slice(0, -4) : plain;
    const shot = shotOf(scenarioId);
    // 实拍图重跑会被覆盖成新图，服务端给的强缓存只认 URL —— 所以 `?ts=`
    // 必须留在缩略图地址里，否则下一次跑完这张卡，缩略图还是上一轮的旧图。
    const ts = shot?.ts ? `&ts=${Math.round(shot.ts)}` : "";
    const serial = shot?.serial ? `&serial=${encodeURIComponent(shot.serial)}` : "";
    return `/api/cards/${encodeURIComponent(sid)}.png?w=${width}${ts}${serial}`;
  }
  return src; // 别的地方塞进来的绝对地址，原样返回
}

/** 取某张卡的实拍记录：先看主视图那台，退回跨设备最新一张。 */
export function shotOf(scenarioId: string): CardShot | undefined {
  const own = state.selectedSerial;
  const per = own ? state.cardsBySerial[own] : undefined;
  return per?.[scenarioId] ?? state.cards[scenarioId];
}

export function openCardZoom(scenarioId: string): void {
  if (!artFor(scenarioId)) return;
  state.cardZoomId = scenarioId;
  document.body.classList.add("lightbox-open");
}

export function closeCardZoom(): void {
  if (!state.cardZoomId) return;
  state.cardZoomId = "";
  document.body.classList.remove("lightbox-open");
}

export function cardZoomOf(scenarioId: string): boolean {
  return state.cardZoomId === scenarioId;
}

/** 灯箱要显示的标题/副标题。 */
export function zoomLabel(): { title: string; sub: string; src: string } {
  const id = state.cardZoomId;
  if (!id) return { title: "", sub: "", src: "" };
  const sc = state.scenarios.find((s) => s.id === id);
  const shot = shotOf(id);
  const langs = cardLangArts(id);
  const gallery = immersiveGallery(id);
  const variant = cardVariantLabel(id);
  return {
    title: sc?.title ?? id,
    // 沉浸图库优先：跨国/跨城那批「同一次触发可能出哪几张」，一组摆开。
    // 火车卡六个 UI 变体不走沉浸图库了（同一张卡的六个 page 摆一起分不清，
    // 现在各显示各的），改由 variant 报出「这一页叫什么」。
    sub: SHOT_ONLY.has(id) && shot
      ? `真机实拍 · ${shot.where === "lock" ? "锁屏" : "桌面"}识别`
      : id === "abnormal_weather"
      ? `${gallery.length / 2} 种异常天气 × 白天/夜空两套卡面 · 真机实拍 · 按天气代码归档`
      : gallery.length > 1
      ? `同一次触发可能出的 ${gallery.length} 张卡 · ${gallery.map((a) => a.label).join(" / ")}`
      : variant
        ? `同一张卡的 UI 变体 · ${variant}`
        : langs.length
          ? `真机${langs.length > 1 ? "多语" : ""}卡片 · ${langs.map((a) => a.label).join(" / ")}${
              shot ? " + 真机实拍" : ""
            }`
          : cardArt(id) && shot
            ? `素材图 + 真机实拍 · ${shot.where === "lock" ? "锁屏" : "桌面"}识别`
            : shot
              ? `${shot.where === "lock" ? "锁屏" : "桌面"}识别 · ${shot.text || ""}`
              : "示意素材",
    src: artFor(id),
  };
}

/** 沉浸页只放真机实拍的场景（不垫示意素材图）。 */
const SHOT_ONLY = new Set(["storage_saving_img", "storage_saving_video"]);

/** 灯箱要陈列的整组图。
 *
 *  优先取「沉浸页图库」：cross_region（跨国/跨城 · 定位切换）陈列跨国 3 张 +
 *  跨城 6 张共 9 张卡；cross_city_delhi / cross_city_newdelhi 各陈列自己那
 *  「欢迎 + 美食 + 地标」3 张。
 *  没有沉浸图库的多语言卡，退回中文 / 英文 / 阿拉伯语三张（顺序同 LANG_ART）；
 *  其它卡返回空数组，CardZoom 退回原来的单图布局。 */
export function zoomGallery(): CardLangArt[] {
  // immersiveGallery() 始终返回数组；没有专属沉浸分组时会返回空数组，
  // 不能用 `||` 回退，否则普通卡片的中/英/阿图片永远不会进入沉浸页。
  const gallery = immersiveGallery(state.cardZoomId);
  if (gallery.length) return gallery;
  // 注意先拷一份：cardLangArts() 直接返回 LANG_ART 里的那个数组，
  // 就地 push 会污染模块级常量，切几次灯箱后副本越堆越多。
  const langs = [...cardLangArts(state.cardZoomId)];
  /* 「跑一次英语，沉浸页的图就变成英语了」曾经像被替换 —— 因为实拍图
     走的是另一条路（artFor 里单图卡实拍优先），灯箱里根本没有素材的位置。
     现在实拍只作为**额外一格追加在素材之后**：中/英/阿三张永远在，跑哪种
     语言就多一张那种语言的真机照片，不顶掉任何一张。单图卡同理：有素材图
     又有实拍时两张都摆出来（素材在前、实拍在后），不再用实拍顶掉素材。 */
  const shot = shotOf(state.cardZoomId);
  // 省存储这两张卡只有一版卡面，素材库那张是设计稿示意；用户要求沉浸页
  // 一律看真机实拍 —— 有实拍就只摆实拍，不再把示意素材图垫在前面。
  if (shot && SHOT_ONLY.has(state.cardZoomId)) return [shotSlot(state.cardZoomId, shot)];
  if (langs.length) {
    if (shot) langs.push(shotSlot(state.cardZoomId, shot));
    return langs;
  }
  const art = cardArt(state.cardZoomId);
  if (shot) {
    return [
      ...(art ? [{ lang: "zh" as const, label: "素材图", src: art.src, alt: art.alt }] : []),
      shotSlot(state.cardZoomId, shot),
    ];
  }
  return art ? [{ lang: "zh" as const, label: "素材图", src: art.src, alt: art.alt }] : [];
}

/** 灯箱里「真机实拍」那一格的统一构造：跑哪种语言就多一张那种语言的照片。 */
function shotSlot(scenarioId: string, shot: CardShot): CardLangArt {
  return {
    lang: "zh",
    label: "真机实拍",
    src: shotUrl(scenarioId, shot.ts, shot.serial || undefined),
    alt: `${shot.where === "lock" ? "锁屏" : "桌面"}识别到的真机卡片：${shot.text || ""}`,
    shot: true,
  };
}
