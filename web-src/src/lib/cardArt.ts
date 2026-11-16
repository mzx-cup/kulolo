/** 卡片素材：每个场景「这张卡长什么样」的示意图 + 实拍图。
 *
 *  两类图来源不同，用途也不同：
 *
 *  * **素材图**（`public/cards/*.png`）—— 手工准备的设计稿或真机截图，
 *    抠掉背景后当场景卡片的缩略图用（考试祝福卡片来自
 *    `资源/图片资源/_incoming/`，节日卡 / 个人知识库卡来自真机截图，
 *    都由 `tools/make_card_art.py` 裁成紧框 + 透明圆角）。
 *  * **实拍图**（`/api/cards/<id>.png`）—— 自动识别卡片时截下来的真机截图，
 *    跑一次场景就有一张，优先展示它（比设计稿可信）。
 *
 *  两者都没有时，卡片退回原来的 SVG 图标（`lib/icons.ts`）。
 */

export interface CardArt {
  /** public/ 下的相对路径，Vite 会原样搬到 web/ 根目录 */
  src: string;
  /** 无障碍描述；也说给读屏用户听这是哪张卡 */
  alt: string;
}

/** 真机语言。生活服务卡片会随系统语言变文案，一张卡要存三份图。 */
export type CardLang = "zh" | "en" | "ar";

/** 多语言卡片的一个语言版本：图 + 该语言下这一版的名字。 */
export interface CardLangArt extends CardArt {
  lang: CardLang;
  /** 灯箱里标在图下面的语言名（中文 / English / العربية） */
  label: string;
}

/** 场景 id → 素材图。没列出 = 这张卡没有素材图（退回 SVG 图标）。 */
const ART: Record<string, CardArt> = {
  exam_greeting: { src: "./cards/exam-blessing.png", alt: "考试祝福卡片：四叶草「今天是Bday110792」" },

  /* 节日祝福卡片：素材来自真机跑场景时的自动识别截图（桌面智慧建议小部件），
     由后端 `make_card_art.cutout_png` 裁成卡片紧框 + 透明圆角后存进卡片库，
     再原样拷到 public/cards/。工程上比只依赖 /api/cards 稳：卡片库在
     %APPDATA%，清缓存 / 换机器就没了；这些是随仓库走的静态兜底图。

     新年 / 端午 / 中秋这三张暂时**不登记**：它们没采到可用素材（每张卡基本
     只出一次，机会用掉了），登记了反而会指向不存在的 png、在页面上显示成
     裂图。缺省就是退回 SVG 图标 —— 等以后重新采到图再往这里加一行。 */
  festival_chunjie: { src: "./cards/festival_chunjie.png", alt: "春节祝福卡片：红灯笼「春节 · 团圆、喜悦与祝福，共迎新年」" },
  festival_guoqing: { src: "./cards/festival_guoqing.png", alt: "国庆节祝福卡片：城楼「国庆节快乐 · 经典盛典，岁岁荣光」" },
  festival_dongzhi: { src: "./cards/festival_dongzhi.png", alt: "冬至祝福卡片：汤圆水饺「冬至日 · 岁寒向暖，顺遂无忧」" },
  festival_shengdanye: { src: "./cards/festival_shengdanye.png", alt: "圣诞夜祝福卡片：圣诞树礼物「平安夜 · 光芒、希望与温暖，照亮整个夜晚」" },
  festival_shengdan: { src: "./cards/festival_shengdan.png", alt: "圣诞节祝福卡片：圣诞树「圣诞节快乐」" },

  /* 个人知识库授权卡片：蓝色底图的 TPK 自绘卡（serviceId=66071 / 规则
     10061）。控件树里没有文字，按文本识别会认成旁边的「玩机技巧卡」，所以
     素材图直接从真机节点日截图里按蓝色像素紧框裁出来（见 _t_pk40_d1.png）。
     圆角透明底，和节日卡片同一套 cutout_png 流程。 */
  personal_knowledge: { src: "./cards/personal_knowledge.png", alt: "个人知识库授权卡片：蓝色底图" },

  /* 智能路况卡片（桌面智慧建议小部件里的「智能路况 / 大雨可能影响车费，
      请保持充足余额。/ 暴雨」）。素材来自真机 display 0 截图，按卡片紧框
      (639,241)-(1125,727) 裁出后走同一套 cutout_png 生成 512×512 透明
      圆角图，作为随仓库走的静态兜底素材。 */
  smart_traffic: { src: "./cards/smart_traffic.png", alt: "智能路况卡片：暴雨「大雨可能影响车费，请保持充足余额。」" },

  /* 快递服务卡片（出行&快递服务组）。桌面智慧建议里的「快递提醒 / 3375 /
     取件码 / 查看详情」。文案跟着系统语言变，阿拉伯语版还没采到（见下方
     courier_parcel 的 LANG_ART 条目）。素材来自真机跑 courier_parcel 场景时
     出卡那一屏的截图，按卡片真实像素边界 (571,215)-(1005,649) 裁切 ——
     **不能用 uiautomator 给的 (613,259)-(964,608)**，那圈 bounds 只框住文字，
     会把左上角图标和右边距切掉。 */
  courier_parcel: { src: "./cards/courier_parcel_zh.png", alt: "快递服务卡片：快递提醒「3375 / 取件码 / 查看详情」" },

  /* 生活组五张卡：导航 / 听歌 / 通用视频 / 通用音乐 / 听书。都只有中文版
     （这次只要求中文出卡），所以单图登记，不走下面的 LANG_ART。
     素材都是真机跑出卡那一屏的截图，按卡片真实像素边界 (571,215)-(1005,649)
     裁切（小部件 box 是 (546,189)-(1032,717)，卡片本体在中间那一块；
     uiautomator 给的 bounds 只框文字，不能用），再用 tools/_tmp_crop.py
     画 ratio 0.13 的圆角 alpha 出 512×512 透明底图。

     听歌卡片（qqmusic_played_widget）走的是 QQ 音乐自己注册的
     com.tencent.qqmusiccom.MIUIWidgetProviderILike 小部件，真机文案是
     「我喜欢」→「喜欢」（不是 UI 稿上的「已播歌曲」，那个标题由云端 TCS
     下发，本地改不了）。机型分辨率变成 1208x2644 之后卡片位置也变了，
     这张图是按新分辨率重新采的。 */
  navi_amap_widget: { src: "./cards/one_tap_navigation_zh.png", alt: "导航卡片：高德地图「附近充电桩 / 回家 / 去公司」" },
  qqmusic_played_widget: { src: "./cards/qqmusic_played_zh.png", alt: "听歌卡片：QQ 音乐「我喜欢 / 喜欢」" },
  video_recent_widget: { src: "./cards/video_recent_zh.png", alt: "通用视频卡片：「为你推荐 / 精彩视频」" },
  music_recent_widget: { src: "./cards/music_recent_zh.png", alt: "通用音乐卡片：黑胶唱片「为你推荐 / 专属音乐」" },
  ximalaya_audiobook_widget: { src: "./cards/ximalaya_audiobook_zh.png", alt: "听书卡片：喜马拉雅「最近订阅 / 暂无已订阅的专辑 / 发现专辑」" },

  /* 火车卡片（同属生活组）。素材是真机跑出卡那一屏的截图，卡片库自动按
     卡片真实像素边界裁好并画了圆角，512×512 透明底。
     文案固定为「车次号 / 出发站 / 火车图标 / 到达站 / 发车时间」，
     车次与时刻由短信里的 12306 内容决定。
     接驳卡（train_transfer_ride）没有素材：它只由 TrainChinaCardPublisher 发出，
     上游被 FANS ROM 判定拦掉，非 FANS ROM 上出不来，登记了就会裂图。 */
  train_first_show: { src: "./cards/train_first_show_zh.png", alt: "火车卡片：G3357 / 重庆北 → 成都东 / 06:40 PM, 02 Nov" },
  train_change: { src: "./cards/train_change_zh.png", alt: "火车卡片（改签）：G3357 / 重庆北 → 成都东 / 06:40 PM, 02 Nov" },

  /* 年度总结卡片（体验报告组）。文案 `Hi, your Annual Summary is ready. / 2026`
     是**云端下发**的英文内容，切系统语言也不变（实测中文机也出英文），
     所以不按语言分版本，单图登记即可。素材来自真机跑 yearly_summary 场景时
     自动识别截下的卡片紧框，同一套 cutout_png 512×512 透明圆角。 */
  yearly_summary: { src: "./cards/summary_yearly.png", alt: "年度总结卡片：Hi, your Annual Summary is ready. 2026" },

  /* 月度总结卡片（体验报告组）。同一族的云端卡片，文案
     `Hi, your Monthly Report is ready. / Oct, 2026`，同样不随系统语言变。
     素材来自真机跑 monthly_summary 场景（时间设到下个月第二个周一 08:59）。 */
  monthly_summary: { src: "./cards/summary_monthly.png", alt: "月度总结卡片：Hi, your Monthly Report is ready. Oct, 2026" },
};

/** 多语言卡片：一个场景 → 真机各语言下的同一张卡。
 *
 *  为什么单独一张表而不是塞进 ART：ART 是「这张卡长什么样」的单图兜底，
 *  缩略图 / 最近栏 / 舞台卡都只要一张；而这批生活服务卡在真机上会**跟着
 *  系统语言换文案**（中文「出行时间 / 差不多该出发了」、英文「Ride Hailing /
 *  Time to get a ride」、阿拉伯语「طلب سيارة أجرة / حان وقت الحصول على رحلة」），
 *  是「同一张卡的三张照片」，得整组陈列。
 *
 *  数组顺序 = 场景中心缩略图优先级（中文在前）与灯箱展示顺序（中 → 英 → 阿）。
 *  三张图都是同一套 cutout_png 产出的 512×512 透明圆角图。 */
const LANG_ART: Record<string, CardLangArt[]> = {
  one_tap_taxi: [
    { lang: "zh", label: "中文", src: "./cards/one_tap_taxi_zh.png", alt: "一键打车出行卡片（中文）：出行时间「差不多该出发了」" },
    { lang: "en", label: "English", src: "./cards/one_tap_taxi_en.png", alt: "一键打车出行卡片（英文）：Ride Hailing「Time to get a ride」" },
    { lang: "ar", label: "العربية", src: "./cards/one_tap_taxi_ar.png", alt: "一键打车出行卡片（阿拉伯语）：طلب سيارة أجرة「حان وقت الحصول على رحلة」" },
  ],
  one_tap_food: [
    { lang: "zh", label: "中文", src: "./cards/one_tap_food_zh.png", alt: "一键点餐卡片（中文）：点餐时间「挑份喜欢的，准时开饭」" },
    { lang: "en", label: "English", src: "./cards/one_tap_food_en.png", alt: "一键点餐卡片（英文）：Food Ordering「Time to grab a bite」" },
    { lang: "ar", label: "العربية", src: "./cards/one_tap_food_ar.png", alt: "一键点餐卡片（阿拉伯语）：طلب الطعام「حان وقت تناول لقمة」" },
  ],

  /* 重要日分组 8 张卡：文案同样跟着系统语言变，三语文案实测如下 ——
   *
   *  生日（birthday）：  嗨，距离BdayNNNNNN还有 / Hi, Your BdayNNNNNN is in
   *  生日祝福（greeting）：嗨，BdayNNNNNN快乐！/ Happy BdayNNNNNN！
   *  考试（exam）：      距离BdayNNNNNN还有 3 天 / In 3 days
   *  考试祝福（exam_greeting）：今天是BdayNNNNNN / It's BdayNNNNNN today
   *  观演日（show_day）： 今天是BdayNNNNNN / It's BdayNNNNNN today
   *  重要日（important_day）：今天是BdayNNNNNN / It's BdayNNNNNN today
   *  纪念日（anniversary）：嗨，距离BdayNNNNNN还有 / Hi, Your BdayNNNNNN is in
   *  纪念日祝福（anniversary_greeting）：嗨，今天是BdayNNNNNN / It's BdayNNNNNN today
   *
   *  图都是真机跑场景时自动识别截下来的卡片紧框（512×512 透明圆角），
   *  由 `collect_id.py` 从卡片库按语言拷出后放进 public/cards/。 */
  birthday: [
    { lang: "zh", label: "中文", src: "./cards/important_birthday_zh.png", alt: "生日策划案卡片（中文）：嗨，距离BdayNNNNNN还有" },
  ],
  greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_greeting_zh.png", alt: "生日祝福卡片（中文）：嗨，BdayNNNNNN快乐！" },
    { lang: "en", label: "English", src: "./cards/important_greeting_en.png", alt: "生日祝福卡片（英文）：Happy BdayNNNNNN！/ Generate Video" },
  ],
  exam: [
    { lang: "zh", label: "中文", src: "./cards/important_exam_zh.png", alt: "考试策划案卡片（中文）：距离考试还有 3 天，愿幸运四叶草保佑你" },
  ],
  exam_greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_exam_greeting_zh.png", alt: "考试祝福卡片（中文）：今天是BdayNNNNNN，抽取你的幸运四叶草" },
  ],
  show_day: [
    { lang: "zh", label: "中文", src: "./cards/important_show_day_zh.png", alt: "观演日提醒卡片（中文）：今天是BdayNNNNNN" },
  ],
  important_day: [
    { lang: "zh", label: "中文", src: "./cards/important_important_day_zh.png", alt: "重要日提醒卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_important_day_en.png", alt: "重要日提醒卡片（英文）：It's BdayNNNNNN today" },
  ],
  anniversary: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_zh.png", alt: "纪念日策划案卡片（中文）：嗨，距离BdayNNNNNN还有 3 天" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_en.png", alt: "纪念日策划案卡片（英文）：Hi, Your BdayNNNNNN is in / Generate Plan" },
  ],
  anniversary_greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_greeting_zh.png", alt: "纪念日祝福卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_greeting_en.png", alt: "纪念日祝福卡片（英文）：It's BdayNNNNNN today" },
  ],
};

/** 这张卡的全部语言版本；单图卡片返回空数组（灯箱退回单图模式）。 */
export function cardLangArts(scenarioId: string | undefined): CardLangArt[] {
  if (!scenarioId) return [];
  return LANG_ART[scenarioId] ?? [];
}

/** 取素材图；没有就返回 null，调用方退回 SVG 图标。
 *  多语言卡返回第一张 = 中文版（场景中心 / 最近栏 / 舞台卡都用它）。 */
export function cardArt(scenarioId: string | undefined): CardArt | null {
  if (!scenarioId) return null;
  const gallery = LANG_ART[scenarioId];
  if (gallery?.length) return gallery[0];
  return ART[scenarioId] ?? null;
}

/** 指定语言的那一版；没有就退回第一张（中文）。 */
export function cardArtOfLang(scenarioId: string | undefined, lang: CardLang): CardLangArt | null {
  const all = cardLangArts(scenarioId);
  if (!all.length) return null;
  return all.find((a) => a.lang === lang) ?? all[0];
}

/** 实拍图的 URL。`ts` 用来破缓存 —— 同一场景重跑会覆盖同一张图，
 *  不加时间戳的话浏览器会一直显示旧的。
 *  返回空串表示这张卡还没采集过。 */
export function shotUrl(scenarioId: string, ts?: number): string {
  if (!scenarioId) return "";
  const stamp = ts ? `?ts=${Math.round(ts)}` : "";
  return `/api/cards/${encodeURIComponent(scenarioId)}.png${stamp}`;
}

/** 有素材图 / 实拍图，就应该用图片代替 SVG 图标。 */
export function hasArt(scenarioId: string | undefined): boolean {
  return cardArt(scenarioId) !== null;
}
