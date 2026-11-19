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
    { lang: "en", label: "English", src: "./cards/important_birthday_en.png", alt: "Birthday plan card (English): Hi, Your BdayNNNNNN is in / Generate Plan" },
    { lang: "ar", label: "العربية", src: "./cards/important_birthday_ar.png", alt: "بطاقة خطة عيد الميلاد (العربية)" },
  ],
  greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_greeting_zh.png", alt: "生日祝福卡片（中文）：嗨，BdayNNNNNN快乐！" },
    { lang: "en", label: "English", src: "./cards/important_greeting_en.png", alt: "生日祝福卡片（英文）：Happy BdayNNNNNN！/ Generate Video" },
    { lang: "ar", label: "العربية", src: "./cards/important_greeting_ar.png", alt: "بطاقة تهنئة عيد الميلاد (العربية)" },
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
    { lang: "en", label: "English", src: "./cards/important_show_day_en.png", alt: "Show day card (English): It's BdayNNNNNN today" },
    { lang: "ar", label: "العربية", src: "./cards/important_show_day_ar.png", alt: "بطاقة يوم العرض (العربية)" },
  ],
  important_day: [
    { lang: "zh", label: "中文", src: "./cards/important_important_day_zh.png", alt: "重要日提醒卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_important_day_en.png", alt: "重要日提醒卡片（英文）：It's BdayNNNNNN today" },
    { lang: "ar", label: "العربية", src: "./cards/important_important_day_ar.png", alt: "بطاقة اليوم المهم (العربية)" },
  ],
  anniversary: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_zh.png", alt: "纪念日策划案卡片（中文）：嗨，距离BdayNNNNNN还有 3 天" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_en.png", alt: "纪念日策划案卡片（英文）：Hi, Your BdayNNNNNN is in / Generate Plan" },
    { lang: "ar", label: "العربية", src: "./cards/important_anniversary_ar.png", alt: "بطاقة خطة الذكرى السنوية (العربية)" },
  ],
  anniversary_greeting: [
    { lang: "zh", label: "中文", src: "./cards/important_anniversary_greeting_zh.png", alt: "纪念日祝福卡片（中文）：嗨，今天是BdayNNNNNN" },
    { lang: "en", label: "English", src: "./cards/important_anniversary_greeting_en.png", alt: "纪念日祝福卡片（英文）：It's BdayNNNNNN today" },
    { lang: "ar", label: "العربية", src: "./cards/important_anniversary_greeting_ar.png", alt: "بطاقة تهنئة الذكرى السنوية (العربية)" },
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
    { lang: "ar", label: "العربية", src: "./cards/courier_parcel_ar.png", alt: "快递服务卡片（阿拉伯语）：إشعار التسليم「3375 / رمز الاستلام / عرض التفاصيل」" },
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
    { lang: "ar", label: "العربية", src: "./cards/power_outage_ar.png", alt: "停电预警卡片（阿拉伯语）：تحذير انقطاع التيار「غداً / ٠٩:٠٠-١٧:٠٠ / يرجى تجهيز مصدر طاقة احتياطي مسبقاً」" },
  ],

  /* 停电省电建议卡片（停电建议组 / KPLC 64380 / AITIPS_Power_outage_saving）。
   *  触发条件：电量 ≤ 49% + 不在充电 + 停电时段内 + 国家 KE。
   *  中 省电建议「当前所在区域处于停电，建议您及时开启省电模式以保障日常使用」
   *  英 Save Power「Power outage in your area. Enable power saving mode to extend battery life.」
   *  阿 توفير الطاقة「انقطاع التيار في منطقتك. فعّل وضع توفير الطاقة ل延长 عمر البطارية」 */
  power_outage_saving: [
    { lang: "zh", label: "中文", src: "./cards/power_outage_saving_zh.png", alt: "停电省电建议卡片（中文）：省电建议「当前所在区域处于停电，建议您及时开启省电模式以保障日常使用」" },
    { lang: "en", label: "English", src: "./cards/power_outage_saving_en.png", alt: "停电省电建议卡片（英文）：Save Power「Power outage in your area. Enable power saving mode to extend battery life.」" },
    { lang: "ar", label: "العربية", src: "./cards/power_outage_saving_ar.png", alt: "停电省电建议卡片（阿拉伯语）：توفير الطاقة「انقطاع التيار في منطقتك. فعّل وضع توفير الطاقة」" },
  ],

  /* 停电恢复卡片（停电建议组 / KPLC restoration / AITIPS_Power_outage_restoration）。
   *  触发条件：停电结束前 2 小时 + 国家 KE（不需要 mock 电量）。
   *  中 电力恢复时间「您的电力预计将于 17:00 恢复，请做好用电安排」
   *  英 Power Restoration「Your power is expected to be restored at 17:00. Plan accordingly.」
   *  阿 استعادة الطاقة「يُتوقع استعادة التيار الساعة ١٧:٠٠. خطط استخدامك」 */
  power_outage_restore: [
    { lang: "zh", label: "中文", src: "./cards/power_outage_restore_zh.png", alt: "停电恢复卡片（中文）：电力恢复时间「您的电力预计将于 17:00 恢复，请做好用电安排」" },
    { lang: "en", label: "English", src: "./cards/power_outage_restore_en.png", alt: "停电恢复卡片（英文）：Power Restoration「Your power is expected to be restored at 17:00. Plan accordingly.」" },
    { lang: "ar", label: "العربية", src: "./cards/power_outage_restore_ar.png", alt: "停电恢复卡片（阿拉伯语）：استعادة الطاقة「يُتوقع استعادة التيار الساعة ١٧:٠٠」" },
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
    { lang: "ar", label: "العربية", src: "./cards/smart_traffic_ar.png", alt: "智能路况卡片（阿拉伯语）：حركة المرور الذكية「قد تؤثر الأمطار الغزيرة على الأجرة / أمطار غزيرة ٢٤°」" },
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
