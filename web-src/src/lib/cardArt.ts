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
  /** 可选分组标题。同一场景有「几套 UI」时用来分段陈列
   *  （目前只有异常天气：白天蓝底 / 夜空深蓝底两套）。 */
  group?: string;
  /** 这一格是「跑场景时真机截下来的实拍」，不是随仓库走的素材图。
   *  灯箱里排在素材图之后**追加**展示，永远不顶掉中/英/阿素材。 */
  shot?: boolean;
  /** 角标下面的一行小字：这张图**是怎么来的**。
   *
   *  阿语卡面尤其要标 —— 火车/航班系列的 TPK（trainreminder_China 49171 /
   *  flightshuttle 40503 / easysecurity / flightbaggage / flightreminder）
   *  自带 i18n 只有 en-US 与 zh-CN，**没有 ar**。所以：
   *    · 图上那些阿语文案是 **mock 直投**时我们自己填进载荷 CARD_TEXTS["ar"] 的，
   *      真实链路（短信 → 规则引擎）根本渲染不出阿语，会回退英文；
   *    · 真机跑真实链路采到的阿语系统卡面，站名仍是中文、标签是英文。
   *  不标的话，看到「阿语卡」的人会以为真机触发也是这个效果。 */
  note?: string;
}

/** 场景 id → 素材图。没列出 = 这张卡没有素材图（退回 SVG 图标）。 */
const ART: Record<string, CardArt> = {
  anti_peek_notice: { src: "./cards/anti_peek_notice.png", alt: "开启通知防窥，防止消息被偷看" },
  /* 隐私合规两张新卡（应用锁 / 双系统）：素材来自产品 UI 稿（非真机截图），
     走同一套 make_card_art 的 _render_boxed 画 512x512 透明圆角。UI 稿本身就是
     卡片本体（四周是桌面/边框），所以紧框按亮度逐行逐列量出来直接裁，不能让
     _trim_to_card 再自动收敛 —— 双系统那张标题横跨 10.7%~90.2%，自动收敛会
     把左右文字削掉。 */
  enable_app_lock: { src: "./cards/enable_app_lock.png", alt: "开启应用锁，保护隐私" },
  enable_dual_system: { src: "./cards/enable_dual_system.png", alt: "开启双系统，保护私密数据" },
  abnormal_weather: { src: "./cards/abnormal_weather_17_zh.png", alt: "异常天气真机卡片：未来 1 小时内预计有小雨" },
  exam_greeting: { src: "./cards/exam-blessing.png", alt: "考试祝福卡片：四叶草「今天是Bday110792」" },

  /* 节日祝福卡片：素材来自真机跑场景时的自动识别截图（桌面智慧建议小部件），
     由后端 `make_card_art.cutout_png` 裁成卡片紧框 + 透明圆角后存进卡片库，
     再原样拷到 public/cards/。工程上比只依赖 /api/cards 稳：卡片库在
     %APPDATA%，清缓存 / 换机器就没了；这些是随仓库走的静态兜底图。

     新年 / 端午 / 中秋三张来自 2026-11-19 那次 `tools/festival_card_repeat.py`
     的实拍（r21 xinnian / r30 duanwu / r31 zhongqiu），按小部件里卡片本体的
     固定像素框 (572,221)-(1006,655) 裁切 —— 三张卡在 1080x2364 屏上几何完全
     相同，所以硬编码这一个框即可；不要改用亮度自动探测，中秋卡上半张是深蓝
     夜空，亮度阈值会把卡顶切掉（实测切掉了 47px）。 */
  festival_xinnian: { src: "./cards/festival_xinnian.png", alt: "新年祝福卡片：金色渐变底 + 青绿礼盒「新年快乐 · 喜悦、安宁与成功，引领未来一整年」" },
  festival_duanwu: { src: "./cards/festival_duanwu.png", alt: "端午节祝福卡片：竹林龙舟「端午佳节 · 共庆和谐传统」" },
  festival_zhongqiu: { src: "./cards/festival_zhongqiu.png", alt: "中秋节祝福卡片：满月桂花夜空「团圆佳节 · 月圆人团圆，岁岁安康」" },
  festival_chunjie: { src: "./cards/festival_chunjie.png", alt: "春节祝福卡片：红灯笼「春节 · 团圆、喜悦与祝福，共迎新年」" },
  festival_guoqing: { src: "./cards/festival_guoqing.png", alt: "国庆节祝福卡片：城楼「国庆节快乐 · 经典盛典，岁岁荣光」" },
  festival_dongzhi: { src: "./cards/festival_dongzhi.png", alt: "冬至祝福卡片：汤圆水饺「冬至日 · 岁寒向暖，顺遂无忧」" },
  festival_shengdanye: { src: "./cards/festival_shengdanye.png", alt: "圣诞夜祝福卡片：圣诞树礼物「平安夜 · 光芒、希望与温暖，照亮整个夜晚」" },
  festival_shengdan: { src: "./cards/festival_shengdan.png", alt: "圣诞节祝福卡片：圣诞树「圣诞节快乐」" },

  /* 闹钟两张「提前提示」卡：桌面智慧建议里的「Take a break. / Turn on|off
      tomorrow's alarm? / Turn On|Off」英文卡（本机系统语言是英文）。素材来自
     2027 年 3 月那次真机跑场景的自动识别截图，走同一套 cutout_png 生成
     512×512 透明圆角图，随仓库走。 */
  /* 时间管理两张卡（提前打开 / 提前关闭提示）已改为多语言组，
     见下面 LANG_ART 里的 alarm_early_prompt / alarm_early_close —— 
     单图 ART 条目不再登记，避免和语言组重复。 */

  /* 个人知识库授权卡片：蓝色底图的 TPK 自绘卡（serviceId=66071 / 规则
     10061）。控件树里没有文字，按文本识别会认成旁边的「玩机技巧卡」，所以
     素材图直接从真机节点日截图里按蓝色像素紧框裁出来（见 _t_pk40_d1.png）。
     圆角透明底，和节日卡片同一套 cutout_png 流程。 */
  personal_knowledge: { src: "./cards/personal_knowledge.png", alt: "个人知识库授权卡片：蓝色底图" },

  /* 智能路况卡片：已改多语言（见下方 LANG_ART 的 smart_traffic 三项：
     中文「智能路况 / 暴雨可能影响路况」、英文「Smart Traffic / Heavy rain may
     affect the fare」、阿语「حركة المرور الذكية / قد تؤثر الأمطار الغزيرة」）。
     单图条目不再登记，避免与语言组重复。 */

  /* 快递服务卡片（出行&快递服务组）走多语言（见下方 LANG_ART），这里不登记。 */

  /* 停电预警卡片（停电建议组）走多语言（见下方 LANG_ART），这里不登记。 */

  /* 生活组卡片：导航（高德 / 腾讯 / 百度）/ 听歌 / 通用视频 / 通用音乐 / 听书。都只有中文版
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
  navi_amap_widget: { src: "./cards/one_tap_navigation_zh.png", alt: "导航卡片：高德地图「查路线 / 回家 / 去公司」" },
  /* 腾讯 / 百度通勤卡：同一条地图通勤规则族（10062 / 10059），只是把
     宿主 App 从高德换成腾讯地图、百度地图。两张素材都是真机跑对应场景
     自动识别后由 cutout_png 裁成 512×512 透明圆角，随仓库走，和实拍优先生效
     的逻辑不冲突（有实拍就用实拍，没实拍退回这三张静态兜底）。 */
  navi_tencent_widget: { src: "./cards/one_tap_navigation_tencent_zh.png", alt: "导航卡片：腾讯地图「回家 / 设置家 / 去公司 / 设置公司」" },
  navi_baidu_widget: { src: "./cards/one_tap_navigation_baidu_zh.png", alt: "导航卡片：百度地图「现在打车 / 回家 / 去公司」" },
  qqmusic_played_widget: { src: "./cards/qqmusic_played_zh.png", alt: "听歌卡片：QQ 音乐「我喜欢 / 喜欢」" },
  video_recent_widget: { src: "./cards/video_recent_zh.png", alt: "通用视频卡片：「为你推荐 / 精彩视频」" },
  music_recent_widget: { src: "./cards/music_recent_zh.png", alt: "通用音乐卡片：黑胶唱片「为你推荐 / 专属音乐」" },
  ximalaya_audiobook_widget: { src: "./cards/ximalaya_audiobook_zh.png", alt: "听书卡片：喜马拉雅「最近订阅 / 暂无已订阅的专辑 / 发现专辑」" },

  /* 火车卡（train_first_show / train_change）**不在 ART 里登记**：
     它们会随系统语言换文案（中文「上海虹桥 出发 / 1A1B 检票口」、
     英文「Departure 上海虹桥 / Ticket gate」），属于「同一张卡的多张照片」，
     放到下面的 LANG_ART 里按语言整组陈列（见 train_first_show / train_change）。
     接驳卡（train_transfer_ride）同理，走 LANG_ART 三语版本。 */

  /* 通用版火车 TPK（serviceId 36092 · AITIPS_Train_Reminder）的六种 UI 形态。
     它们**不是六张卡**，是同一张卡的六个 page：宿主按载荷顶层的
     cardData.pageId 去 TPK 里取 pages/<pageId>，和国内版 49171 切
     「检票口变更」是同一套机制。素材全部来自真机直投后截的那一屏，
     按卡片本体 486x486 紧框 (639,241)-(1125,727) 裁成 512x512 透明圆角。

     为什么六个都登记：index 与 2info 版式逐节点相同（只差发车时间那行
     灰字/黑字），3word / depart_time / seat / gate 的排版则肉眼一眼不同。
     排查线上问题时要能对上「日志里说的是哪个 pageId」，所以每个都单独留图。 */

  /* 年度总结卡片（体验报告组）。文案 `Hi, your Annual Summary is ready. / 2026`
     是**云端下发**的英文内容，切系统语言也不变（实测中文机也出英文），
     所以不按语言分版本，单图登记即可。素材来自真机跑 yearly_summary 场景时
     自动识别截下的卡片紧框，同一套 cutout_png 512×512 透明圆角。 */
  yearly_summary: { src: "./cards/summary_yearly.png", alt: "年度总结卡片：Hi, your Annual Summary is ready. 2026" },

  /* 月度总结卡片（体验报告组）。同一族的云端卡片，文案
     `Hi, your Monthly Report is ready. / Oct, 2026`，同样不随系统语言变。
     素材来自真机跑 monthly_summary 场景（时间设到下个月第二个周一 08:59）。 */
  monthly_summary: { src: "./cards/summary_monthly.png", alt: "月度总结卡片：Hi, your Monthly Report is ready. Oct, 2026" },

  /* 跨国/跨城 · 定位切换卡（cross_region）：真实改定位（上海 → 新德里）触发，
     可能出下面任意一张跨国/跨城卡，所以缩略图用一张自绘的「定位切换」UI 图，
     点开的沉浸页陈列跨国+跨城共 9 张卡（见下方 immersiveGallery）。
     仓库无现成定位切换素材，这张按 cross_* 卡风格自绘（蓝色渐变 + 网格地图
     面板 + 定位水滴 + 跨国/跨城切换 chips + 「切换定位」按钮）。 */
  cross_region: { src: "./cards/cross_region_zh.png", alt: "跨国/跨城定位切换卡片：蓝色渐变 + 网格地图面板 + 定位水滴标记「当前定位 · 印度 / 德里」+ 跨国/跨城切换 + 「切换定位」按钮" },

  /* 图片/视频省存储卡片：静态预览使用与沉浸页同款的真机卡片实拍，
     512×512 透明圆角图。设备已有实拍时仍优先展示对应设备的最新截图。 */
  storage_saving_img: { src: "./cards/storage_saving_img.png", alt: "图片压缩真机卡片：淡蓝底与扫帚插画" },
  storage_saving_video: { src: "./cards/storage_saving_video.png", alt: "视频压缩真机卡片：淡蓝底与扫帚插画" },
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
  visha_music_suggest: [
    { lang: "zh", label: "中文", src: "./cards/visha_music_actual_zh.png", alt: "Visha 真机卡片：音乐与视频" },
    { lang: "en", label: "English", src: "./cards/visha_music_actual_en.png", alt: "Visha card: Music & Videos · Enjoy wonderful moments" },
    { lang: "ar", label: "العربية", src: "./cards/visha_music_actual_ar.png", alt: "بطاقة Visha: الموسيقى ومقاطع الفيديو" },
  ],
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
    { lang: "en", label: "English", src: "./cards/important_birthday_en.png", alt: "Birthday plan card (English): Hi, Your BdayNNNNNN is in / Generate Plan" },
    { lang: "ar", label: "العربية", src: "./cards/important_birthday_ar.png", alt: "بطاقة خطة عيد الميلاد (العربية)" },
  ],
  greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_greeting_zh.png", alt: "生日祝福卡片（中文）：嗨，BdayNNNNNN快乐！" },
    { lang: "en", label: "English", src: "./cards/important_greeting_en.png", alt: "生日祝福卡片（英文）：Happy BdayNNNNNN！/ Generate Video" },
    { lang: "ar", label: "العربية", src: "./cards/important_greeting_ar.png", alt: "生日祝福卡片（阿拉伯语）：مرحبًا، / BdayNNNNNN سعيد! / إنشاء فيديو" },
  ],
  exam: [
    { lang: "zh", label: "中文", src: "./cards/important_exam_zh.png", alt: "考试策划案卡片（中文）：距离考试还有 3 天，愿幸运四叶草保佑你" },
    { lang: "en", label: "English", src: "./cards/important_exam_en.png", alt: "Exam plan card (English): In 3 days, lucky clover blesses you" },
    { lang: "ar", label: "العربية", src: "./cards/important_exam_ar.png", alt: "بطاقة خطة الامتحان (العربية)" },
  ],
  exam_greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_exam_greeting_zh.png", alt: "考试祝福卡片（中文）：今天是BdayNNNNNN，抽取你的幸运四叶草" },
    { lang: "en", label: "English", src: "./cards/important_exam_greeting_en.png", alt: "Exam greeting card (English): It's BdayNNNNNN today, draw your lucky clover" },
    { lang: "ar", label: "العربية", src: "./cards/important_exam_greeting_ar.png", alt: "بطاقة تهنئة الامتحان (العربية)" },
  ],
  show_day: [
    { lang: "zh", label: "中文", src: "./cards/important_show_day_zh.png", alt: "观演日提醒卡片（中文）：今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_show_day_en.png", alt: "Show day card (English): It's BdayNNNNNN today / Nov NN, NNNN" },
    { lang: "ar", label: "العربية", src: "./cards/important_show_day_ar.png", alt: "观演日提醒卡片（阿拉伯语）：إنه BdayNNNNNN اليوم / نوفمبر NN, NNNN" },
  ],
  important_day: [
    { lang: "zh", label: "中文", src: "./cards/important_important_day_zh.png", alt: "重要日提醒卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_important_day_en.png", alt: "重要日提醒卡片（英文）：It's BdayNNNNNN today" },
    { lang: "ar", label: "العربية", src: "./cards/important_important_day_ar.png", alt: "بطاقة اليوم المهم (العربية)" },
  ],
  anniversary: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_zh.png", alt: "纪念日策划案卡片（中文）：嗨，距离BdayNNNNNN还有 3 天" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_en.png", alt: "纪念日策划案卡片（英文）：Hi, Your BdayNNNNNN is in / Generate Plan" },
    { lang: "ar", label: "العربية", src: "./cards/important_anniversary_ar.png", alt: "纪念日策划案卡片（阿拉伯语）：مرحبًا، BdayNNNNNN الخاص بك في / ٣ أيام / إنشاء خطة" },
  ],
  anniversary_greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_greeting_zh.png", alt: "纪念日祝福卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_greeting_en.png", alt: "纪念日祝福卡片（英文）：It's BdayNNNNNN today" },
    { lang: "ar", label: "العربية", src: "./cards/important_anniversary_greeting_ar.png", alt: "纪念日祝福卡片（阿拉伯语）：مرحبًا، / إنه BdayNNNNNN اليوم" },
  ],

  /* 快递服务卡片（出行&快递服务组）：桌面智慧建议里的「快递到站/快递提醒 ·
      3375 · 取件码 · 查看详情」。三张图都是实拍 —— 用 `am start-service`
      把 intent 直投给 atomicbrain 的 DebugService（action_type=mock_json,
      data_type=MOCK_INTENT），TPK 03074 从 APK 预置目录加载并渲染成卡，
      然后按卡片真实像素边界 (571,215)-(1005,649) 裁切、cutout_png 画圆角。
      **不能用 uiautomator 的 (613,259)-(964,608)**：那圈只框住文字，
      会切掉左上角的方包图标和右边距。 */
  courier_parcel: [
    { lang: "zh", label: "中文", src: "./cards/courier_parcel_zh.png", alt: "快递服务卡片（中文）：快递到站「3375 / 取件码 / 查看详情」" },
    { lang: "en", label: "English", src: "./cards/courier_parcel_en.png", alt: "快递服务卡片（英文）：Express Delivery「3375 / Pickup code / View Details」" },
    { lang: "ar", label: "العربية", src: "./cards/courier_parcel_ar.png", alt: "快递服务卡片（阿拉伯语）：إشعار التسليم「3375 / رمز الاستلام / عرض التفاصيل」", note: "mock 直投采图 · 文案由脚本填入，真实链路（插短信）几乎不出卡" },
  ],

  /* 停电预警卡片（停电建议组 / TPK 64379 / AITIPS_Power_outage）。
   *
   *  渲染字段是 TPK pages/index.json 里的 tvTitle / tvDate / tvTimeRange /
   *  tvSubtitle / tvSource，同样走 mock 直投（action_type=mock_json，
   *  data_type=MOCK_INTENT），不依赖常住区、KPLC 公告、root。
   *  阿语下时间会渲染成阿拉伯数字并带 RTL 方向标记（٠٩:٠٠-١٧:٠٠）。
   *  裁切框 (639,238)-(1125,724)，小部件在 1208x2644 屏上的 486x486 卡片本体。 */
  power_outage_warning: [
    { lang: "zh", label: "中文", src: "./cards/power_outage_zh.png", alt: "停电预警卡片（中文）：停电预警「明天 / 09:00-17:00 / 请提前做好电力储备」" },
    { lang: "en", label: "English", src: "./cards/power_outage_en.png", alt: "停电预警卡片（英文）：Power Outage Alert「Tomorrow / 09:00-17:00 / Prepare backup power in advance」" },
    { lang: "ar", label: "العربية", src: "./cards/power_outage_ar.png", alt: "停电预警卡片（阿拉伯语）：تحذير انقطاع التيار「غداً / ٠٩:٠٠-١٧:٠٠ / يرجى تجهيز مصدر طاقة احتياطي مسبقاً」", note: "mock 直投采图 · TPK 没有 i18n，阿语文案由脚本填入" },
  ],
  power_outage_warning_171: [
    { lang: "zh", label: "72 小时实拍", src: "./cards/power_outage_171_72.png", alt: "17.1 停电预警 72 小时样式：具体日期与水龙头底图" },
    { lang: "en", label: "English", src: "./cards/power_outage_171_72_en.png", alt: "72-hour power outage warning" },
  ],
  power_outage_warning_171_24: [
    { lang: "zh", label: "24 小时实拍", src: "./cards/power_outage_171_24.png", alt: "17.1 停电预警 24 小时样式：明天与无水龙头底图" },
    { lang: "en", label: "English", src: "./cards/power_outage_171_24_en.png", alt: "24-hour power outage warning" },
  ],

  /* 17.1 公告卡片（v1.7.5 新增的五张里除停电预警外的四张 + 停电恢复）。
   *
   *  这五张都只在 17.1 设备上开放，走的是「切测试环境 → 设 Mock 地区 → 拉真实公告
   *  → 把系统时间调到展示窗口中间 → 亮屏认智慧建议实卡」的公告链路，没有 mock 直投，
   *  所以图只能真机跑出来再抠（LK7K / TECNO_LK7k，hios17.1.0，2026-12-12 那轮实跑）。
   *
   *  图都由后端 `card_gallery` 落盘时顺手调 `make_card_art.cutout_png` 抠成 512x512
   *  透明圆角，再原样拷进 public/cards/ 当静态兜底（卡片库在 %APPDATA%，换机器就没了）。
   *  卡片标题和提示随系统语言切换；公告地区名称保留来源原文。 */
  traffic_warning_171: [
    { lang: "zh", label: "实拍", src: "./cards/traffic_warning_171.png", alt: "17.1 交通管制预警卡片（中文）：交通管制" },
    { lang: "en", label: "English", src: "./cards/traffic_warning_171_en.png", alt: "Traffic control warning" },
  ],
  traffic_restore_171: [
    { lang: "zh", label: "实拍", src: "./cards/traffic_restore_171.png", alt: "17.1 交通恢复卡片（中文）：交通恢复" },
    { lang: "en", label: "English", src: "./cards/traffic_restore_171_en.png", alt: "Traffic restored" },
  ],
  power_outage_restore_171: [
    { lang: "zh", label: "实拍", src: "./cards/power_outage_restore_171.png", alt: "17.1 停电恢复卡片（中文）：电力供应已恢复正常" },
    { lang: "en", label: "English", src: "./cards/power_outage_restore_171_en.png", alt: "Power restored" },
  ],
  water_outage_warning_171: [
    { lang: "zh", label: "实拍", src: "./cards/water_outage_warning_171.png", alt: "17.1 停水预警卡片（中文）：停水预警" },
    { lang: "en", label: "English", src: "./cards/water_outage_warning_171_en.png", alt: "Water outage alert" },
  ],
  water_outage_restore_171: [
    { lang: "zh", label: "实拍", src: "./cards/water_outage_restore_171.png", alt: "17.1 停水恢复卡片（中文）：供水已恢复正常" },
    { lang: "en", label: "English", src: "./cards/water_outage_restore_171_en.png", alt: "Water supply restored" },
  ],

  /* 停电省电建议卡片（停电建议组 / TPK 64379 的 pages/index_v2.json）。
   *
   *  不是独立 TPK：省电卡就是停电预警 TPK 64379 换到 index_v2 页，
   *  直投时在载荷顶层传 cardData.pageId="index_v2.json" 即可，
   *  绕开「root + KPLC 公告 + 改时区 + mock 电量」四重依赖。
   *  渲染字段：tvTitle / tvDescription / tvPowerSave。
   *  文案照 TPK page 的 data 块定，英文标题必须短 —— TPK 标题行只容得下
   *  约 10 个字符，写长了会被省略号吃掉。 */
  power_outage_saving: [
    { lang: "zh", label: "中文", src: "./cards/power_outage_saving_zh.png", alt: "停电省电建议卡片（中文）：省电建议「当前所在区域处于停电，建议您及时开启省电模式以保障日常使用。」+ 按钮「开启省电模式」" },
    { lang: "en", label: "English", src: "./cards/power_outage_saving_en.png", alt: "停电省电建议卡片（英文）：Power saving「Outage nearby. Turn on power saving.」+ 按钮「Turn on」" },
    { lang: "ar", label: "العربية", src: "./cards/power_outage_saving_ar.png", alt: "停电省电建议卡片（阿拉伯语）：توفير الطاقة「انقطاع قريب. فعّل توفير الطاقة.」+ 按钮「تشغيل」", note: "mock 直投采图 · TPK 没有 i18n，阿语文案由脚本填入" },
  ],

  /* 停电恢复卡片（停电建议组 / TPK 64379 的 pages/index_v3.json）。
   *  同样是换页：cardData.pageId="index_v3.json"。
   *  渲染字段：tvTitle / tvTimeRange / tvSubtitle / tvSource。
   *  英文标题用 Power restoration 而不是 Power restored —— 后者在真机上
   *  会被截断成 "Power restore…"，识别时对不上。 */
  power_outage_restore: [
    { lang: "zh", label: "中文", src: "./cards/power_outage_restore_zh.png", alt: "停电恢复卡片（中文）：电力恢复时间「17:00 / 请耐心等候 / 基于KPLC官方渠道」" },
    { lang: "en", label: "English", src: "./cards/power_outage_restore_en.png", alt: "停电恢复卡片（英文）：Power restoration「17:00 / Please wait / Based on KPLC」" },
    { lang: "ar", label: "العربية", src: "./cards/power_outage_restore_ar.png", alt: "停电恢复卡片（阿拉伯语）：استعادة الكهرباء「١٧:٠٠ / يرجى الانتظار / بناءً على KPLC」", note: "mock 直投采图 · TPK 没有 i18n，阿语文案由脚本填入" },
  ],

  /* 智能路况卡片（路况天气组 / TPK 90819 / AITIPS_Road_conditions）。
   *
   *  渲染字段是 TPK pages/index.json 里的 tvTitle / tvTemp / tvWeather /
   *  tvMessage。这张卡自带下雨的 lottie 动态背景，所以三张截图底色都比较暗，
   *  裁切与圆角流程同上。（截图当年是 mock 直投截的；直投/调试页 MOCK 触发
   *  方式已删除，现在只走真实链路。） */
  smart_traffic: [
    { lang: "zh", label: "中文", src: "./cards/smart_traffic_zh.png", alt: "智能路况卡片（中文）：智能路况「暴雨可能影响路况，请谨慎出行 / 暴雨 24°」" },
    { lang: "en", label: "English", src: "./cards/smart_traffic_en.png", alt: "智能路况卡片（英文）：Smart Traffic「Heavy rain may affect the fare, keep enough balance. / Heavy rain 24°」" },
    { lang: "ar", label: "العربية", src: "./cards/smart_traffic_ar.png", alt: "智能路况卡片（阿拉伯语）：حركة المرور الذكية「قد تؤثر الأمطار الغزيرة على الأجرة / أمطار غزيرة ٢٤°」", note: "这张图是当年 mock 直投截的；现在场景只走真实链路" },
  ],

  /* 航班出行卡片（flight_reminder · 出行&快递服务组）：TPK 65376
   *  （com.transsion.atomicbrain.aitips.flightreminder），渲染字段是
   *  tvFlightNo / tvFromCityName / tvFromTerminal / tvToCityName /
   *  tvToTerminal / tvDepartsTime / tvArrivesTime / tvCheckIn / tvSeparator。
   *
   *  三张图是真机实拍，裁切框 (639,238)-(1125,724)（1208x2644 屏上卡片本体
   *  486x486）。注意阿语是 RTL：箭头渲染成反向「←」，文字整体靠右。 */
  flight_reminder: [
    { lang: "zh", label: "中文", src: "./cards/flight_reminder_zh.png", alt: "航班出行卡片（中文）：MU9191 → 办理值机「上海虹桥 T2 / 15:00 / 北京首都 T2 / 17:25」" },
    { lang: "en", label: "English", src: "./cards/flight_reminder_en.png", alt: "航班出行卡片（英文）：MU9191 → Check in「Shanghai Hongqiao T2 / 15:00 / Beijing Capital T2 / 17:25」" },
    { lang: "ar", label: "العربية", src: "./cards/flight_reminder_ar.png", alt: "航班出行卡片（阿拉伯语）：MU9191 ← تسجيل الوصول「شنغهاي هونغتشياو T2 / 15:00 / بكين العاصمة T2 / 17:25」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 易安检预约卡片（airport_security · 出行&快递服务组）：TPK 01468
   *  （com.transsion.atomicbrain.aitips.easysecurity），渲染字段是
   *  tvTitle / tvTerminal / tvSubtitle / btnReserve。
   *
   *  真实规则 rule_id=10099 带 `app installed check ability`
   *  （values=["com.eg.android.AlipayGphone"]）—— 这就是「装了支付宝才出易安检」
   *  的代码级出处；直投路径不经过它，所以本机没装支付宝也能出卡。
   *  三张图是真机实拍，裁切框 (639,238)-(1125,724)（1208x2644 屏上 486x486）。
   *  阿语是 RTL，标题靠右、按钮居中偏右。 */
  airport_security: [
    { lang: "zh", label: "中文", src: "./cards/airport_security_zh.png", alt: "易安检预约卡片（中文）：易安检预约「查询到待出行航班，预约易安检，过检更快速 / 立即预约」" },
    { lang: "en", label: "English", src: "./cards/airport_security_en.png", alt: "易安检预约卡片（英文）：Easy Check「Book fast screening for your flight / Book Now」" },
    { lang: "ar", label: "العربية", src: "./cards/airport_security_ar.png", alt: "بطاقة فحص الأمن السهل (العربية)：فحص الأمن「احجز فحص الأمن السهل / احجز الآن」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 行李转盘卡片（baggage_carousel · 出行&快递服务组）：TPK 22568
   *  （com.transsion.atomicbrain.aitips.flightbaggage），渲染字段是
   *  tvFlightNo / tvBaggageNo / tvBaggageLabel / tvFromCode / tvToCode /
   *  tvDepartsTime / tvArrivesTime。转盘号是卡上最大的字（20dp）。
   *  这张卡在 `assets/rule/` 81 个 json 里**没有对应规则**，真实链路只能靠
   *  远程 regular 配置，所以只能用直投采图。 */
  baggage_carousel: [
    { lang: "zh", label: "中文", src: "./cards/baggage_carousel_zh.png", alt: "行李转盘卡片（中文）：MU9191「12 / 行李转盘 / 15:00 → 17:25 / SHA → PEK」" },
    { lang: "en", label: "English", src: "./cards/baggage_carousel_en.png", alt: "行李转盘卡片（英文）：MU9191「12 / Baggage / 15:00 → 17:25 / SHA → PEK」" },
    { lang: "ar", label: "العربية", src: "./cards/baggage_carousel_ar.png", alt: "بطاقة حزام الأمتعة (العربية)：MU9191「12 / حزام الأمتعة / 15:00 → 17:25 / SHA → PEK」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 接驳建议卡片（transfer_ride · 出行&快递服务组）：TPK 40503
   *  （com.transsion.atomicbrain.aitips.flightshuttle），渲染字段是
   *  tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel，卡片底部是「打车」
   *  与「公交地铁」两个并排方块按钮（各带车/地铁图标）。
   *  TPK 里有三套 page：index（两种都显示）/ index_taxi_only / index_transit_only，
   *  真实链路会按可用情况把另一侧 label 的 visibility 设成 gone。
   *  规则 rule_id=10100 只有一条 `transfer ride empty ability`（恒满足），
   *  但**只在航班抵达后才由 FlightManager 发出**，所以非 fans ROM 上也出不来。 */
  transfer_ride: [
    { lang: "zh", label: "中文", src: "./cards/transfer_ride_zh.png", alt: "接驳建议卡片（中文）：接驳建议「航班已抵达，可选择适合你的接驳方式 / 打车 · 公交地铁」" },
    { lang: "en", label: "English", src: "./cards/transfer_ride_en.png", alt: "接驳建议卡片（英文）：Shuttle「Flight arrived. Pick a transfer. / Taxi · Transit」" },
    { lang: "ar", label: "العربية", src: "./cards/transfer_ride_ar.png", alt: "بطاقة توصية النقل (العربية)：توصية النقل「اختر وسيلة النقل / سيارة أجرة · النقل العام」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 火车出发提醒卡片（train_first_show · 出行&快递服务组）。
   *  12306 短信解析出车次后，发车前 3 小时出的那张「G12 / 10:00 / 上海虹桥 出发 /
   *  1A1B 检票口」。卡面文案**跟着系统语言走**（英文版是 Departure / Ticket gate，
   *  站名仍是中文，因为短信里就是中文站名），所以按语言整组陈列。
   *  中文版与 train_first_show@ASALE3741B000022 那张真机实拍同源；
   *  英文版来自 2026-12-01 在 X6765 上跑英语那次的自动入库图；
   *  阿语版来自 2026-12-14 在 X6765（ar-EG）上跑真实短信链路那次的自动入库图。
   *  ⚠ 阿语版卡面**不是阿语**：TPK trainreminder_China 的 i18n 只有 en-US / zh-CN
   *  两个文件（无 ar），阿语系统下固定标签回退英文，站名又来自中文 12306 短信正文，
   *  所以 ar 版与 en 版卡面文字一致（站名中文 + 标签 Ticket gate）。图是真的，alt 照实写。
   *  三张都过 tools/make_card_art.py 的 cutout_png + defringe_rgba（去黑边）。 */
  train_first_show: [
    { lang: "zh", label: "中文", src: "./cards/train_first_show_zh.png", alt: "火车出发提醒卡片（中文）：G12 / 10:00 / 上海虹桥 出发 / 1A1B 检票口" },
    { lang: "en", label: "English", src: "./cards/train_first_show_en.png", alt: "火车出发提醒卡片（英文）：G12 / 10:00 / Departure 上海虹桥 / 1A1B Ticket gate" },
    { lang: "ar", label: "العربية", src: "./cards/train_first_show_ar.png", alt: "火车出发提醒卡片（阿拉伯语系统实拍）：G245 / 08:00 / 上海虹桥出发 / 4A4B / Ticket gate —— TPK 没有阿语文案，标签回退英文、站名仍是中文", note: "真实链路实拍 · TPK 没有阿语文案，标签回退英文、站名仍是中文" },
  ],

  /* 火车改签提醒卡片（train_change · 出行&快递服务组）。
   *  改签短信触发的新增行程。中文素材是 G14 / 11:00 那张；
   *  英文版与阿语版来自 2026-12-14 在 X6765 上跑的两次真实短信链路
   *  （en-US 与 ar-EG，G245 → 改签 G7549），都是自动入库的真机实拍。
   *  ⚠ 两次跑出来的卡面文字**完全一样**：G7549 / 08:12 / 上海虹桥出发 / 5B / Ticket gate。
   *  原因同上 —— TPK trainreminder_China 的 i18n 只有 en-US / zh-CN，阿语系统回退英文，
   *  站名又来自中文 12306 短信正文。所以 ar 版不是「阿语卡」，alt 照实写。
   *  三张都过 tools/make_card_art.py 的 cutout_png + defringe_rgba（去黑边）。 */
  train_change: [
    { lang: "zh", label: "中文", src: "./cards/train_change_zh.png", alt: "火车改签后的新增行程（中文）：G14 / 11:00 / 上海虹桥 出发 / 检票口" },
    { lang: "en", label: "English", src: "./cards/train_change_en.png", alt: "火车改签后的新增行程（英文系统实拍）：G7549 / 08:12 / 上海虹桥出发 / 5B / Ticket gate" },
    { lang: "ar", label: "العربية", src: "./cards/train_change_ar.png", alt: "火车改签后的新增行程（阿拉伯语系统实拍）：G7549 / 08:12 / 上海虹桥出发 / 5B / Ticket gate —— TPK 没有阿语文案，卡面与英文版一致", note: "真实链路实拍 · TPK 没有阿语文案，标签回退英文、站名仍是中文" },
  ],

  /* 火车待出行接驳卡片（train_transfer_ride · 出行&快递服务组）。
   * **它跟上面的接驳建议卡是同一个 TPK 40503** —— 「火车将发车」这句文案
   *  本来就写在 TPK 自己的 i18n 里（`train_arrived`），火车版只是把
   *  tvTitle 换成它、tvSubtitle 换成 `choose_transfer_train`。
   *  中「火车将发车 / 可选择适合你的抵达方式」、
   *  英「The train will depart / Choose the arrival method that suits you」。
   *  火车那条真实链路（AITIPS_Train_Reminder / 36092）被 fans 门槛挡死，
   *  反编译里有 updateTrainInfo / refreshTrainStatus / saveTrainData 三处
   *  `skip not fans rom.`，但直投 TransferRideIntent 不受影响。 */
  train_transfer_ride: [
    { lang: "zh", label: "中文", src: "./cards/train_transfer_ride_zh.png", alt: "火车待出行接驳卡片（中文）：火车将发车「可选择适合你的抵达方式 / 打车 · 公交地铁」" },
    { lang: "en", label: "English", src: "./cards/train_transfer_ride_en.png", alt: "火车待出行接驳卡片（英文）：The train will depart「Choose the arrival method that suits you / Ride-Hailing · Transit」" },
    { lang: "ar", label: "العربية", src: "./cards/train_transfer_ride_ar.png", alt: "بطاقة القطار قبل المغادرة (العربية)：سيغادر القطار「اختر وسيلة الوصول / سيارة أجرة · النقل العام」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 火车检票口变更卡片（train_gate_change · 出行&快递服务组）。
   *  不是新卡：TPK 49171（trainreminder_China）的另一个 page
   *  `index_ticket_gate_change.json`。跟正常形态 `index_ticket_gate.json`
   *  只差 data 块里的四个字段 ——
   *    change: delayVisibility=visible / delay_bg_color=#33FF5F0F /
   *            delay_text_color=#FF5F0F / delay_22_image=change.png
   *    normal: delayVisibility=gone / 颜色全 #00000000 / 图片空串
   *  黄方块控件 id 是 tvGateChangeChip（id 属性故意写成 "tvStatus"），
   *  layout_constraintStart_toEndOf=@id/tvGateNo → 正好落在检票口号右边。
   *  切页方式：直投载荷**顶层**发 cardData.pageId，这是
   *  TrainChinaCardPublisher.sendGateTrainIntent(Z) 里 bool 为 true 的那条分支。 */
  train_gate_change: [
    { lang: "zh", label: "中文", src: "./cards/train_gate_change_zh.png", alt: "火车检票口变更卡片（中文）：D7923「09:30 重庆西 / B15 变更 / 检票口」" },
    { lang: "en", label: "English", src: "./cards/train_gate_change_en.png", alt: "火车检票口变更卡片（英文）：D7923「09:30 Chongqing West / B15 Change / Ticket gate」" },
    { lang: "ar", label: "العربية", src: "./cards/train_gate_change_ar.png", alt: "بطاقة تغيير بوابة التذكرة (العربية)：D7923「09:30 تشونغتشينغ الغربية / B15 تغيير / بوابة التذكرة」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 火车卡片 · 检票口常态（train_gate · 出行&快递服务组）。
   *  同一个 TPK 49171 的常态页 `index_ticket_gate.json`，是「检票口变更」那张的
   *  前一张：12306 短信解析出车次与检票口后，第一次出卡就是这一版
   *  （TrainChinaCardPublisher.sendGateTrainIntent(false)），只有检票口真的变了
   *  才会再补一张带「变更」黄块的。
   *  两张卡的版式逐像素一致，差别只有 data 块里四个 delay_* 字段：
   *    normal: delayVisibility=gone / delay_bg_color=#00000000 /
   *            delay_text_color=#00000000 / delay_22_image=""（黄块压根不渲染）
   *    change: 见上一条。
   *  也就是说卡面本身**少了 B15 右边那个橙色「变更」小方块**，其余
   *  （火车图标 + 蓝色 D7923 / 大号 09:30 / 重庆西 / 半透明检票口面板）全同。
   *  直投时同样要把载荷顶层 cardData.pageId 设成 index_ticket_gate.json 才能切页；
   *  真实链路被 IS_FANS_ROM 挡死，只有直投一条路。
   *  裁切框 (639,241,1125,727)，即 X6766 上 486x486 的卡体本身。 */
  train_gate: [
    { lang: "zh", label: "中文", src: "./cards/train_gate_zh.png", alt: "火车卡片·检票口常态（中文）：D7923「09:30 重庆西 / B15 检票口」，无「变更」黄块" },
    { lang: "en", label: "English", src: "./cards/train_gate_en.png", alt: "火车卡片·检票口常态（英文）：D7923「09:30 Chongqing West / B15 Ticket gate」，无「变更」黄块" },
    { lang: "ar", label: "العربية", src: "./cards/train_gate_ar.png", alt: "بطاقة بوابة التذكرة (العربية)：D7923「09:30 تشونغتشينغ الغربية / B15 بوابة التذكرة」（无「变更」黄块）", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 航班延误卡片（flight_delay · 出行&快递服务组）。
   *  同样不是新卡：TPK 65376（flightreminder）的另一个 page
   *  `index_depart_delay.json`。与 `index.json` 的差别是
   *    delayVisibility=visible / delay_bg_color=#33FF5F0F /
   *    delay_text_color=#FF5F0F / delay_22_image=delay_22.png，
   *  并且 checkInVisibility 与 separatorVisibility 都变成 gone
   *  （延误了就不再给「办理值机」入口）。
   *  黄方块控件是 tvStatus，layout_constraintStart_toEndOf=@id/tvDepartsTime，
   *  所以「延误」两个字正好贴在起飞时间右边。
   *  延误分支的真实链路同样被 IS_FANS_ROM 挡着，只有直投一条路。 */
  flight_delay: [
    { lang: "zh", label: "中文", src: "./cards/flight_delay_zh.png", alt: "航班延误卡片（中文）：MU9191「上海虹桥T2 15:00 延误 / 北京首都T2」" },
    { lang: "en", label: "English", src: "./cards/flight_delay_en.png", alt: "航班延误卡片（英文）：MU9191「Shanghai Hongqiao T2 15:00 Delayed / Beijing Capital T2」" },
    { lang: "ar", label: "العربية", src: "./cards/flight_delay_ar.png", alt: "بطاقة تأخير الرحلة (العربية)：MU9191「مطار شانغهاي هونغتشياو T2 15:00 مؤجل / مطار بكين العاصمة T2」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],

  /* 时间管理三张卡（起床闹钟延迟 / 提前打开 / 提前关闭提示）：文案同样跟着
   *  系统语言变 ——
   *
   *  起床闹钟延迟（wake_alarm_delay，真实链路触发）：
   *    中 睡得有点晚。/ 要将 04:01 的闹钟延后吗？ / 延后
   *    英 Stayed up late. / Delay the 04:01 alarm? / Delay
   *    阿 تأخر الوقت. / تأجيل منبه ٠٤:٠١؟ / تأخير
   *
   *  提前打开（alarm_early_prompt）：
   *    中 明天是工作日 / 要开启明天的闹钟吗？ / 开启
   *    英 Workday ahead. / Turn on tomorrow's alarm? / Turn On
   *    阿 يوم عمل قادم. / تشغيل منبه الغد؟ / تشغيل
   *
   *  提前关闭（alarm_early_close）：
   *    中 明天休息日 / 要关闭明天的闹钟吗？ / 关闭
   *    英 Take a break. / Turn off tomorrow's alarm? / Turn Off
   *    阿 خذ استراحة. / إيقاف تشغيل منبّه الغد؟ / إيقاف التشغيل
   *
   *  三张图同样是真机实拍（512×512 透明圆角），由
   *  `tools/collect_multilang.py <sid> --langs zh en ar` 采出。
   *  注意阿拉伯语「إيقاف تشغيل」是「关闭+启用」两个词连写，
   *  少写一个词识别就命中不了（实测踩过）。 */
  wake_alarm_delay: [
    { lang: "zh", label: "中文", src: "./cards/wake_alarm_delay_zh.png", alt: "起床闹钟延迟卡片（中文）：睡得有点晚「要将 04:01 的闹钟延后吗？」" },
    { lang: "en", label: "English", src: "./cards/wake_alarm_delay_en.png", alt: "起床闹钟延迟卡片（英文）：Stayed up late「Delay the 04:01 alarm?」" },
    { lang: "ar", label: "العربية", src: "./cards/wake_alarm_delay_ar.png", alt: "起床闹钟延迟卡片（阿拉伯语）：تأخر الوقت「تأجيل منبه ٠٤:٠١؟」" },
  ],
  alarm_early_prompt: [
    { lang: "zh", label: "中文", src: "./cards/alarm_early_prompt_zh.png", alt: "提前打开提示卡片（中文）：明天是工作日「要开启明天的闹钟吗？」" },
    { lang: "en", label: "English", src: "./cards/alarm_early_prompt_en.png", alt: "提前打开提示卡片（英文）：Workday ahead.「Turn on tomorrow's alarm?」" },
    { lang: "ar", label: "العربية", src: "./cards/alarm_early_prompt_ar.png", alt: "提前打开提示卡片（阿拉伯语）：يوم عمل قادم.「تشغيل منبه الغد؟」" },
  ],
  alarm_early_close: [
    { lang: "zh", label: "中文", src: "./cards/alarm_early_close_zh.png", alt: "提前关闭提示卡片（中文）：明天休息日「要关闭明天的闹钟吗？」" },
    { lang: "en", label: "English", src: "./cards/alarm_early_close_en.png", alt: "提前关闭提示卡片（英文）：Take a break.「Turn off tomorrow's alarm?」" },
    { lang: "ar", label: "العربية", src: "./cards/alarm_early_close_ar.png", alt: "提前关闭提示卡片（阿拉伯语）：خذ استراحة.「إيقاف تشغيل منبّه الغد؟」" },
  ],

  /* 开启礼拜模式卡（规则 10098 / AITIPS_Worship_Mode）：面向孟加拉 OOBE 国家，
   * 提示用户在礼拜前开启礼拜模式（自动切换勿扰）。
   *
   *    中 启用礼拜模式 / 立即启用
   *    英 Turn On Prayer Mode / Turn On
   *    阿 تشغيل وضع الصلاة / تشغيل
   *
   * 卡片布局与其他卡不同：标题在卡面上方、底部是米色胶囊按钮，背景是清真寺 +
   * 宣礼塔 + 地面倒影的青绿-暖黄渐变插画。三语文案取自卡片模板（TPK）
   * `assets/i18n/<locale>.json` 的 worship_card_title / worship_card_button，
   * 与真机截屏一致。
   * 注意：这张卡有硬频控（ability 15 总 3 次 / 43 三十天 2 次 / 21 间隔 7 天），
   * 采图靠 `python tools/collect_multilang.py worship_mode --langs en ar --shift N`
   * 把设备日期往后推来绕过——`pm clear` 清计数实测不可靠。 */
  worship_mode: [
    { lang: "zh", label: "中文", src: "./cards/worship_mode_zh.png", alt: "开启礼拜模式卡片（中文）：青绿渐变清真寺底图「启用礼拜模式 / 立即启用」" },
    { lang: "en", label: "English", src: "./cards/worship_mode_en.png", alt: "开启礼拜模式卡片（英文）：青绿渐变清真寺底图「Turn On Prayer Mode / Turn On」" },
    { lang: "ar", label: "العربية", src: "./cards/worship_mode_ar.png", alt: "开启礼拜模式卡片（阿拉伯语）：青绿渐变清真寺底图「تشغيل وضع الصلاة / تشغيل」" },
  ],

  /* 电量提醒卡（buddy.BATTERY_REMINDER / serviceId 82263）：通过 ADB 把电量
   * 从 >10% 改到 ≤10%（`dumpsys battery set level 8` + `set status 1` 非充电），
   * 且未进入省电模式时，智慧建议轮播里出现。文字模式渲染，rid 有
   * `estimated_time_desc`（预计还可使用）/ `standby_time`（X小时Y分钟）/
   * `save_mode_button`（省电模式）。白底圆角卡 + 中央橙色圆环 + 橙色胶囊按钮。 */
  battery: [
    { lang: "zh", label: "中文", src: "./cards/battery_zh.png", alt: "电量提醒卡片（中文）：预计还可使用 X 小时 Y 分钟，橙色「省电模式」胶囊按钮" },
    { lang: "en", label: "English", src: "./cards/battery_en.png", alt: "电量提醒卡片（英文）：Estimated time remaining, orange Battery Saver button" },
    { lang: "ar", label: "العربية", src: "./cards/battery_ar.png", alt: "电量提醒卡片（阿拉伯语）：الوقت المتبقي المقدر + زر توفير الطاقة البرتقالي" },
  ],

  /* ── 跨国卡片：一次触发轮播三张 ─────────────────────────────
   * 场景 cross_country_apps / cross_country / cross_country_translate 共用
   * 同一个 module 和同一个 method（scenario_cross_region.py --method mock_country，
   * 投 LocationEvent，country_code=IN、city_code 留空），区别只是「认哪一张卡」。
   * 投递后桌面智慧建议槽按固定顺序轮播三张，纵向 swipe 逐屏翻：
   *   第 1 张 cross_country_apps     —— TPK AITIPS_COUNTRY_APPS（宿主 com.transsnet.store
   *                                     / AppCenter），P=750100，白卡三行
   *                                     「App Center / Local Apps / Top Recommended」
   *   第 2 张 cross_country          —— TPK CROSS_BORDER_DATA_TRAFFIC（宿主
   *                                     com.transtech.gotii / Roaming），P=750050
   *   第 3 张 cross_country_translate —— TPK AITIPS_COUNTRY_TRANSLATE（宿主
   *                                     com.zaz.translate / HiTranslate），P=750000
   * 三张卡面都用裁切框 (571,220)-(1005,654) 从小部件整屏截图里抠（434x434 的
   * cardView 精确边界，见 launcher 日志 cardView:vb5{...0,0-434,434}），再缩到 512。 */

  /* 第 1 张 · 应用中心：整张白卡，顶部粗体大字「Local Apps」（另一种变体是
   * 「App Center」），副标题「Top Recommen...」被卡片宽度截断，下半部是一圈
   * 应用图标（Messenger / 1.1.1.1 / ChatGPT / X …）。
   * 三语齐：zh（Local Apps 英文标题就是系统卡原文，中文系统下也显英文）、
   * en（同 zh 版式，图标顺序不同）、ar（RTL，标题「التطبيقات المحلية…」靠右）。
   * 阿语版在 locale=ar-EG 下投 LocationEvent(IN) 轮播第 6 屏截取，英语版在
   * locale=en-US 下第 0 屏截取。 */
  cross_country_apps: [
    { lang: "zh", label: "中文", src: "./cards/cross_country_apps_zh.png", alt: "跨国卡片·应用中心（中文）：整张白卡，顶部粗体「Local Apps」，下面一行灰字副标题，右下半部 Messenger / 1.1.1.1 / ChatGPT / X 等应用图标" },
    { lang: "en", label: "English", src: "./cards/cross_country_apps_en.png", alt: "跨国卡片·应用中心（英文）：整张白卡，顶部粗体「Local Apps」，下面一行灰字「Top Recommen…」被卡宽截断，下半部 Messenger / 1.1.1.1 / ChatGPT / X 等应用图标" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_apps_ar.png", alt: "跨国卡片·应用中心（阿拉伯语，RTL 靠右）：整张白卡，顶部粗体「التطبيقات المحلية…」，下面灰字「أعلى التوصيات」，下半部 Messenger / 1.1.1.1 / ChatGPT / X 等应用图标" },
  ],

  /* 第 2 张 · 漫游流量（TPK CROSS_BORDER_DATA_TRAFFIC）：桌面智慧建议里「漫游流量」白卡，
   * 左上角是「📍 中国」定位胶囊 + 天际线插画缩略图，下方标题 + 副标题两行。
   * **没有英文版**：en-US 下这条 intent 被 TACS intentDefinition 白名单永久过滤
   * （白名单 213 条里没有它），日期/时间/区域/重启都试过，出不来。 */
  cross_country: [
    { lang: "zh", label: "中文", src: "./cards/cross_country_zh.png", alt: "跨国漫游流量卡片（中文）：白卡 + 左上「📍 中国」胶囊 + 天际线插画，「漫游流量 / 多档流量套餐，自由选择」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_ar.png", alt: "跨国漫游流量卡片（阿拉伯语，RTL 右对齐）：白卡 + 右上「📍 الصين」胶囊 + 天际线插画，「بيانات التجوال / باقات بيانات مرنة」" },
  ],

  /* 第 3 张 · 面对面翻译（TPK AITIPS_COUNTRY_TRANSLATE，宿主 com.zaz.translate）：
   * 浅绿底卡 + 两张浅蓝圆角按钮，左侧青色（面对面）/ 紫色（拍照）图标。
   * 三语齐：zh「面对面翻译 / 拍照翻译」、en「Face-to-face Translation /
   * Image Translation」、ar「الترجمة وجها لوجه / ترجمة الصور」（RTL 图标靠右）。
   * 阿语版 ar-EG 轮播第 2/7 屏、英语版 en-US 第 1 屏截取。 */
  cross_country_translate: [
    { lang: "zh", label: "中文", src: "./cards/cross_country_translate_zh.png", alt: "跨国卡片·面对面翻译（中文）：浅绿色卡 + 两张浅蓝圆角按钮，「面对面翻译 / 拍照翻译」+ 左侧青色、紫色图标" },
    { lang: "en", label: "English", src: "./cards/cross_country_translate_en.png", alt: "跨国卡片·面对面翻译（英文）：浅绿色卡 + 两张浅蓝圆角按钮，「Face-to-face Translation / Image Translation」+ 左侧青色、紫色图标" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_translate_ar.png", alt: "跨国卡片·面对面翻译（阿拉伯语，RTL 靠右）：浅绿色卡 + 两张浅蓝圆角按钮，「الترجمة وجها لوجه / ترجمة الصور」+ 右侧青色、紫色图标" },
  ],

  /* 跨城卡片 · 德里（TPK CITY_INTRO，city_code=1148）：整张是德里航拍照片，
   * 左上角两行白字「欢迎来到 / 德里」，左下角一朵白色小花图标。三语版式完全一致，
   * 只有文案语言不同（阿语版 RTL，文字靠右）。触发用场景 cross_city_delhi
   * （= scenario_cross_region.py --method mock_city_1148）。 */
  cross_city_delhi: [
    { lang: "zh", label: "中文", src: "./cards/cross_city_delhi_zh.png", alt: "跨城卡片·德里（中文）：德里城市航拍底图，左上白字「欢迎来到 德里」" },
    { lang: "en", label: "English", src: "./cards/cross_city_delhi_en.png", alt: "跨城卡片·德里（英文）：德里城市航拍底图，左上白字「Welcome to Delhi」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_delhi_ar.png", alt: "跨城卡片·德里（阿拉伯语，RTL 靠右）：德里城市航拍底图，白字「مرحبًا بكم في دلهي」" },
  ],

  /* 跨城卡片 · 新德里（TPK CITY_INTRO，city_code=1057）：莲花庙金顶 + 蓝天底图，
   * 左上两行白字「欢迎来到 / 新德里」。触发用场景 cross_city_newdelhi
   * （= scenario_cross_region.py --method mock_city_1057）。 */
  cross_city_newdelhi: [
    { lang: "zh", label: "中文", src: "./cards/cross_city_newdelhi_zh.png", alt: "跨城卡片·新德里（中文）：莲花庙金顶蓝天底图，左上白字「欢迎来到 新德里」" },
    { lang: "en", label: "English", src: "./cards/cross_city_newdelhi_en.png", alt: "跨城卡片·新德里（英文）：莲花庙金顶蓝天底图，左上白字「Welcome to New Delhi」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_newdelhi_ar.png", alt: "跨城卡片·新德里（阿拉伯语，RTL 靠右）：莲花庙金顶蓝天底图，白字「مرحبًا بكم في نيودلهي」" },
  ],

  /* BoomPlay「最近播放」卡片（TPK com.afmobi.boomplayer.recommend，serviceId 40690，
   * 模板 dualImgTxt，P=200000）。卡面是**墨绿磨砂底 + 右上圆角 B logo +
   * 左下两行文案**（标题 suggestion_title、副标题 suggestion_subTitle 由
   * brand 侧（BoomPlayManager 读歌单）传入，不是 TPK 内置文案）。
   * 因为封面图只由 brand 侧灌入，直投 mock 时拿不到真封面 → 卡面就是纯色渐变底，
   * 这是真机在本机环境下的真实形态，不要另画插图。
   * 文案三语由 mock 注入：zh「最近播放」/ en「Recently Played」/
   * ar「تم تشغيله مؤخرًا」（RTL，文字与 logo 靠右）。
   * 触发：场景 boomplay_recent_music，或用 MOCK_INTENT 直投 RuleMockService。 */
  boomplay_recent_music: [
    { lang: "zh", label: "中文", src: "./cards/boomplay_recent_zh.png", alt: "BoomPlay 最近播放卡片（中文）：墨绿磨砂渐变卡面，右上角圆角 B logo，左下「最近播放 / Lose Yourself - Eminem」" },
    { lang: "en", label: "English", src: "./cards/boomplay_recent_en.png", alt: "BoomPlay recently played card (English): dark green frosted card, rounded B logo at top right, 「Recently Played / Lose Yourself - Eminem」" },
    { lang: "ar", label: "العربية", src: "./cards/boomplay_recent_ar.png", alt: "بطاقة BoomPlay (العربية، RTL): خلفية خضراء داكنة، شعار B أعلى اليمين، «تم تشغيله مؤخرًا / Lose Yourself - Eminem»", note: "mock 直投采图 · 标题由脚本填入，真实链路需真耳机 + 装 BoomPlay" },
  ],

  /* 卫星通话卡（TPK com.transsion.atomicbrain.aitips.skill，serviceId 00003，
   * 模板 base，P=150000，intent AITIPS_SKILL + intent_sub_type=SATELLITE_CALL）。
   * 卡面是**米色奶白渐变圆角卡**：左上 2~3 行灰字副标题（sub_title_sat），
   * 下方一行橙色大字标题（title_sat），右下角一颗白色小卫星 + 信号波纹插画。
   * 文案来自 TPK i18n：zh「卫星通信」/ en「Satellite Communication」/
   * ar「الاتصال عبر الأقمار الصناعية」（RTL，文字靠右、卫星在左下）。
   *
   * 真实链路走不通：规则 SKILL_SATELLITE_CALL（ruleId 10003）绑 time ability
   * 「10_00」，并要求 ability 15（max count EQUAL 3）+ ability 17（联网时长
   * BIGGER 3 天）同时成立 —— 实测 10:00 那次 TimeTick 里规则被评估但报
   * "isRuleMatch AND not match:sb=15,17"，卡从未真正下发。
   * 所以卡面靠 **MOCK_INTENT 直投**取得（只有 X6766 的 atomicbrain 带
   * .debug.DebugService，LK7k 没有）：payload 的 data 放
   * suggestion_title/subTitle = "@tpk/strings/title_sat" 这类占位符，
   * TACS 按当前 locale 解析成三语文案。截图后按 card_box
   * (639,241,1125,727) 抠成 512。 */
  satellite_call: [
    { lang: "zh", label: "中文", src: "./cards/satellite_call_zh.png", alt: "卫星通话卡片（中文）：米白渐变圆角卡，左上两行灰字「无信号区域使用电话和短信。」，下方橙色大字「卫星通信」，右下角白色卫星 + 信号波纹插画" },
    { lang: "en", label: "English", src: "./cards/satellite_call_en.png", alt: "卫星通话卡片（英文）：米白渐变圆角卡，左上灰字「Make calls and text messages in no-signal areas.」，下方橙色大字「Satellite Communication」，右下角卫星插画" },
    { lang: "ar", label: "العربية", src: "./cards/satellite_call_ar.png", alt: "卫星通话卡片（阿拉伯语，RTL 靠右）：米白渐变圆角卡，灰字「إجراء مكالمات وإرسال رسائل نصية في مناطق لا توجد بها إشارة.」，橙色大字「الاتصال عبر الأقمار الصناعية」，下方卫星插画", note: "mock 直投采图 · 文案取自 TPK i18n 的阿语，真实链路在这台机上出不来" },
  ],
};

/* —— 沉浸页图库 ——
 * 有些卡点开后陈列的是「同一场景 / 同一城市的一组卡」，而不是同一张卡的
 * 多语言版本。跨国/跨城这一族按需求拆成 9 张卡 UI：
 *   跨国 3 张（应用中心 / 漫游流量 / 面对面翻译）
 *   跨城 6 张（德里、新德里 各「欢迎 + 美食 + 地标」）
 * cross_region（真实改定位，可能出上面任意一张）的沉浸页陈列全部 9 张；
 * cross_city_delhi / cross_city_newdelhi 各陈列自己那 3 张。
 *
 * 九张全部是真机实拍，版式同族：实拍底图 + 左上白字标题 + 灰字副标题 + 左下小图标。
 *   · 欢迎卡 / 跨国三张 —— 见上面 LANG_ART 的说明（本来就有）。
 *   · 美食 / 地标 6 张 —— 用仓库自带的
 *     tools.make_card_art.cutout_png 从真机截图里按卡片本体紧框
 *     (571,220)-(1005,654)（1080 屏；1208 屏等比放大）抠成 512 透明圆角。
 *
 * 「美食 / 地标」这两类卡一开始采不到，不是卡出不来，而是**采集脚本漏了**：
 * _cb16.py（新德里那次）只在文字含「欢迎来到 / 新德里 / 印度门」时才截图，
 * 美食卡的文案（黄油鸡 / 坦度里鸡）不含这些词，所以轮播到也不会被存下来；
 * 德里那次的 _cb14.py 没有关键词过滤、每屏都截，才捕到了坦度里鸡。
 * 改成无过滤地逐屏采集后，新德里的黄油鸡就出来了。
 *
 * 两座城各出一道菜、一处地标（都是真机出的卡，不是我们画��）：
 *   · 德里   —— 美食：坦度里鸡 Tandoori Chicken / 地标：胡马雍陵 Humayun's Tomb
 *   · 新德里 —— 美食：黄油鸡 Butter Chicken / 地标：印度门 India Gate
 *
 * 三语都采到了（中/英/阿各一张），采集方式：LK7k 切 locale → 投
 * LocationEvent {country_code: IN, city_code 1148/1057} → 小部件轮播逐屏截图。
 * 设备只有 ar-EG（没有 ar-SA），见 locale_switch.py 的说明。
 * 「漫游流量」卡除外 —— en-US 下它被 TACS 白名单过滤，真机出不来，所以只有中/阿。 */
const CROSS_CARDS: Record<string, CardLangArt[]> = {
  country_apps: [
    { lang: "zh", label: "应用中心", src: "./cards/cross_country_apps_zh.png", alt: "跨国卡片·应用中心（中文）：整张白卡，顶部粗体「Local Apps」，下半部 Messenger / 1.1.1.1 / ChatGPT / X 等应用图标" },
    { lang: "en", label: "English", src: "./cards/cross_country_apps_en.png", alt: "跨国卡片·应用中心（英文）：白卡「Local Apps / Top Recommended」+ 应用图标行" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_apps_ar.png", alt: "跨国卡片·应用中心（阿语，RTL）：白卡「التطبيقات المحلية / أعلى التوصيات」+ 应用图标行" },
  ],
  country_data: [
    { lang: "zh", label: "漫游流量", src: "./cards/cross_country_zh.png", alt: "跨国漫游流量卡片（中文）：白卡 + 左上「中国」定位胶囊 + 天际线插画，「漫游流量 / 多档流量套餐，自由选择」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_ar.png", alt: "跨国漫游流量卡片（阿语，RTL）：白卡 + 右上「الصين」定位胶囊 + 天际线插画" },
  ],
  country_translate: [
    { lang: "zh", label: "面对面翻译", src: "./cards/cross_country_translate_zh.png", alt: "跨国卡片·面对面翻译（中文）：浅绿底卡 + 两张浅蓝圆角按钮，「面对面翻译 / 拍照翻译」" },
    { lang: "en", label: "English", src: "./cards/cross_country_translate_en.png", alt: "跨国卡片·面对面翻译（英文）：「Face-to-face Translation / Image Translation」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_country_translate_ar.png", alt: "跨国卡片·面对面翻译（阿语，RTL）：「الترجمة وجها لوجه / ترجمة الصور」" },
  ],
  delhi: [
    { lang: "zh", label: "德里", src: "./cards/cross_city_delhi_zh.png", alt: "跨城卡片·德里（中文）：德里城市航拍底图，左上白字「欢迎来到 德里」" },
    { lang: "en", label: "English", src: "./cards/cross_city_delhi_en.png", alt: "跨城卡片·德里（英文）：「Welcome to Delhi」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_delhi_ar.png", alt: "跨城卡片·德里（阿语，RTL）：「مرحبًا بكم في دلهي」" },
  ],
  delhi_food: [
    { lang: "zh", label: "德里美食", src: "./cards/cross_city_delhi_food_zh.png", alt: "跨城卡片·德里美食（中文）：坦度里鸡「炭火烤香，香料与烟雾共舞」" },
    { lang: "en", label: "English", src: "./cards/cross_city_delhi_food_en.png", alt: "跨城卡片·德里美食（英文）：Tandoori Chicken「Char-Grilled Aroma, Where Spices Dance with Smoke」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_delhi_food_ar.png", alt: "跨城卡片·德里美食（阿语，RTL）：دجاج تندوري「نكهة الشواء على الفحم، حيث ترقص التوابل مع الدخان」" },
  ],
  delhi_landmark: [
    { lang: "zh", label: "德里地标", src: "./cards/cross_city_delhi_landmark_zh.png", alt: "跨城卡片·德里地标（中文）：胡马雍陵「石影静谧，王朝回声低语」" },
    { lang: "en", label: "English", src: "./cards/cross_city_delhi_landmark_en.png", alt: "跨城卡片·德里地标（英文）：Humayun's Tomb「Silent Shadows of Stone, Whispers of an Empire」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_delhi_landmark_ar.png", alt: "跨城卡片·德里地标（阿语，RTL）：ضريح همايون「ظلال صامتة من الحجر، همسات الإمبراطورية」" },
  ],
  newdelhi: [
    { lang: "zh", label: "新德里", src: "./cards/cross_city_newdelhi_zh.png", alt: "跨城卡片·新德里（中文）：莲花庙金顶蓝天底图，左上白字「欢迎来到 新德里」" },
    { lang: "en", label: "English", src: "./cards/cross_city_newdelhi_en.png", alt: "跨城卡片·新德里（英文）：「Welcome to New Delhi」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_newdelhi_ar.png", alt: "跨城卡片·新德里（阿语，RTL）：«مرحباً بكم في نيودلهي»" },
  ],
  newdelhi_food: [
    { lang: "zh", label: "新德里美食", src: "./cards/cross_city_newdelhi_food_zh.png", alt: "跨城卡片·新德里美食（中文）：黄油鸡「奶油浓郁，香气扑鼻的美味」" },
    { lang: "en", label: "English", src: "./cards/cross_city_newdelhi_food_en.png", alt: "跨城卡片·新德里美食（英文）：Butter Chicken「Creamy, Rich, and Aromatic Delight」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_newdelhi_food_ar.png", alt: "跨城卡片·新德里美食（阿语，RTL）：دجاج بالزبدة «متعة كريمية وغنية وعطرية»" },
  ],
  newdelhi_landmark: [
    { lang: "zh", label: "新德里地标", src: "./cards/cross_city_newdelhi_landmark_zh.png", alt: "跨城卡片·新德里地标（中文）：印度门「凯旋门，印度的象征」" },
    { lang: "en", label: "English", src: "./cards/cross_city_newdelhi_landmark_en.png", alt: "跨城卡片·新德里地标（英文）：India Gate「Triumphant Arch, a Symbol of India」" },
    { lang: "ar", label: "العربية", src: "./cards/cross_city_newdelhi_landmark_ar.png", alt: "跨城卡片·新德里地标（阿语，RTL）：بوابة الهند «قوس النصر، رمز الهند»" },
  ],

  /* 火车接驳沉浸页使用的三个页面：主卡、只有打车、只有公交地铁。 */
  train_transfer_ride: [
    { lang: "zh", label: "火车接驳", src: "./cards/train_transfer_ride_zh.png", alt: "火车接驳卡片（中文）：火车将发车「可选择适合你的抵达方式 / 打车 · 公交地铁」" },
    { lang: "en", label: "English", src: "./cards/train_transfer_ride_en.png", alt: "火车接驳卡片（英文）：The train will depart「Choose the arrival method that suits you / Ride-Hailing · Transit」" },
    { lang: "ar", label: "العربية", src: "./cards/train_transfer_ride_ar.png", alt: "بطاقة القطار قبل المغادرة (العربية)：سيغادر القطار「اختر وسيلة الوصول / سيارة أجرة · النقل العام」", note: "mock 直投采图 · TPK 没有阿语文案，真实链路会回退英文" },
  ],
  transfer_ride_taxi_only: [
    { lang: "zh", label: "只有打车", src: "./cards/transfer_ride_taxi_only_zh.png", alt: "火车接驳卡片·只有打车（index_taxi_only.json）：底部只剩「打车」" },
  ],
  transfer_ride_transit_only: [
    { lang: "zh", label: "只有公交地铁", src: "./cards/transfer_ride_transit_only_zh.png", alt: "火车接驳卡片·只有公交地铁（index_transit_only.json）：底部只剩「公交地铁」" },
  ],

};


/* 沉浸页陈列哪几张卡 —— 存的是 CROSS_CARDS 的键，不是图片本身。
 *   cross_region —— 真实改定位，可能出下面任意一张，所以陈列全部 9 张。
 *   cross_city_delhi / cross_city_newdelhi —— 只陈列自己那座城的 3 张。
 *
 * 注意这里存的是「卡」不是「图」：cross_region 要的是 9 张卡 UI，
 * 不是 9 张卡 × 3 种语言 = 27 张图。语言版本由 immersiveGallery 按需挑，
 * 默认给中文版（每张卡第一张就是中文）。 */
const ZOOM_GALLERY: Record<string, string[][]> = {
  cross_region: [
    ["country_apps", "country_data", "country_translate"],
    ["delhi", "delhi_food", "delhi_landmark"],
    ["newdelhi", "newdelhi_food", "newdelhi_landmark"],
  ],
  cross_city_delhi: [["delhi", "delhi_food", "delhi_landmark"]],
  cross_city_newdelhi: [["newdelhi", "newdelhi_food", "newdelhi_landmark"]],

  /* 火车接驳沉浸页：主卡与两个 App 选择对应的 UI 页面。 */
  train_transfer_ride: [[
    "train_transfer_ride",
    "transfer_ride_taxi_only",
    "transfer_ride_transit_only",
  ]],

  /* 火车卡片的六种通用变体已移除；接驳的两个页面归入
     train_transfer_ride 的沉浸页。 */
};

/** 沉浸页陈列的一组关联卡（不是多语言，而是同场景/同城市的一组卡）。
 *
 *  cross_region 返回 9 张卡 UI（跨国 3 + 跨城 6），不是 27 张图 ——
 *  每张卡只给一个语言版本。
 *
 *  @param lang 想要哪种语言就传 zh/en/ar；不传默认中文。
 *    「漫游流量」只有中/阿两版（en-US 下这条 intent 被 TACS 白名单过滤，
 *    真机出不来），所以传 en 时它自动退回中文版。
 *  没有沉浸图库的场景返回空数组，调用方退回 cardLangArts（多语言）
 *  或单图模式。 */
const ABNORMAL_WEATHER: [number, string][] = [
  [17, "小雨"], [18, "中雨"], [19, "大雨"], [21, "雷阵雨"],
  [22, "暴雨"], [23, "大暴雨"], [24, "特大暴雨"], [25, "暴风雨"],
  [30, "冻雨"], [41, "雨夹雪"], [33, "小雪"], [34, "中雪"],
  [35, "大雪"], [36, "暴雪"], [40, "暴风雪"], [31, "冰雹"],
  [43, "沙尘"], [126, "龙卷风"],
];

/** 异常天气的两套卡面（同一张卡、同一个真机链路，只是天气 App 的皮肤不同）。
 *
 *  App 的卡面底色跟「手机时钟」走：白天（10:00 前后）是蓝天渐变，
 *  夜里（20:00 之后）是深蓝星空。同一段 mock 预报在两个时钟下各采一遍，
 *  就有了两套 UI。文件名后缀 _day / _night 就是这一刻的区别，
 *  两套都真机实拍、都来自「改天气小时表 → 规则引擎下发 WeatherTipsEvent」
 *  这一条链路，没有任何 mock 直出。 */
const ABNORMAL_WEATHER_VARIANTS: { key: string; group: string; suffix: string }[] = [
  { key: "day", group: "白天 · 蓝天底", suffix: "_day" },
  { key: "night", group: "夜空 · 深蓝底", suffix: "_night" },
];

export function immersiveGallery(scenarioId: string | undefined, lang?: CardLang): CardLangArt[] {
  if (!scenarioId) return [];
  if (scenarioId === "ximalaya_audiobook_widget") {
    return [
      { lang: "zh", group: "账号状态", label: "未登录 / 暂无订阅",
        src: "./cards/ximalaya_audiobook_zh.png",
        alt: "喜马拉雅听书卡：暂无已订阅的专辑，发现专辑" },
      { lang: "zh", group: "账号状态", label: "已登录并订阅 · 真机实拍",
        src: "./cards/ximalaya_audiobook_subscribed_zh.png",
        alt: "喜马拉雅听书卡真机实拍：最近订阅，显示都市狂枭听书封面与专辑名" },
    ];
  }
  if (scenarioId === "abnormal_weather") {
    return ABNORMAL_WEATHER_VARIANTS.flatMap((v) =>
      ABNORMAL_WEATHER.map(([code, name]) => ({
        lang: "zh" as CardLang,
        group: v.group,
        label: `${name} · ${code}`,
        src: `./cards/abnormal_weather_${code}${v.suffix}_zh.png`,
        alt: `异常天气真机实拍（${v.group}）：未来 1 小时内预计有 ${name}。天气代码 ${code}`,
      })));
  }
  const groups = ZOOM_GALLERY[scenarioId];
  if (!groups) return [];
  const out: CardLangArt[] = [];
  for (const group of groups) {
    for (const key of group) {
      const versions = CROSS_CARDS[key];
      if (!versions?.length) continue;
      const hit = lang ? versions.find((a) => a.lang === lang) : undefined;
      out.push(hit ?? versions[0]);
    }
  }
  return out;
}

/** 火车卡 UI 变体的形态名（「竖排四段」「座位号」「检票口」…）。
 *
 *  六个变体共用同一个 intentId，difference 只在载荷顶层的 cardData.pageId，
 *  版式差异有时候肉眼看不出（index 与 2info 只差发车时间那行的灰/黑），
 *  所以灯箱副标题要能报出「这是哪一页」。
 *  不是变体就返回空串，调用方按原逻辑处理。 */
export function cardVariantLabel(scenarioId: string | undefined): string {
  if (!scenarioId) return "";
  if (scenarioId === "train_transfer_ride") return "";
  const versions = CROSS_CARDS[scenarioId];
  // 只有「一条记录 = 一个变体」的卡才算变体；跨国/跨城那些键各自有三语版本，
  // 它们是陈列用的卡池、不是某个场景自己的那一页，不能拿来当副标题。
  if (!versions?.length || versions.length > 1) return "";
  return versions[0].label;
}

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
 *  `serial` 指定是哪台设备拍的 —— 多机并发时同一张卡在不同机器上各有一张图，
 *  不指定就取「该场景最新采集的那一张」（单机老行为）。
 *  返回空串表示这张卡还没采集过。 */
export function shotUrl(scenarioId: string, ts?: number, serial?: string): string {
  if (!scenarioId) return "";
  const q: string[] = [];
  if (ts) q.push(`ts=${Math.round(ts)}`);
  if (serial) q.push(`serial=${encodeURIComponent(serial)}`);
  const stamp = q.length ? `?${q.join("&")}` : "";
  return `/api/cards/${encodeURIComponent(scenarioId)}.png${stamp}`;
}

/** 有素材图 / 实拍图，就应该用图片代替 SVG 图标。 */
export function hasArt(scenarioId: string | undefined): boolean {
  return cardArt(scenarioId) !== null;
}
