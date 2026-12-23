import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  cardArt,
  cardArtOfLang,
  cardLangArts,
  cardVariantLabel,
  hasArt,
  immersiveGallery,
  shotUrl,
} from "../src/lib/cardArt.ts";

const cardsDir = fileURLToPath(new URL("../public/cards/", import.meta.url));
const cardFiles = new Set(readdirSync(cardsDir));
const pngSignature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

/** 素材引用必须按文件名大小写精确命中，并且真的是一个 PNG 文件。 */
function assertCardPng(src: string): void {
  const prefix = "./cards/";
  assert.ok(src.startsWith(prefix), `素材路径应以 ${prefix} 开头：${src}`);
  const name = src.slice(prefix.length);
  assert.ok(cardFiles.has(name), `引用的卡片素材不存在：${src}`);
  const bytes = readFileSync(join(cardsDir, name));
  assert.ok(bytes.length > pngSignature.length, `卡片素材是空文件：${src}`);
  assert.deepEqual(bytes.subarray(0, pngSignature.length), pngSignature, `卡片素材不是有效 PNG：${src}`);
}

test("卡片素材表中每个静态 PNG 引用都真实存在且格式有效", () => {
  const source = readFileSync(new URL("../src/lib/cardArt.ts", import.meta.url), "utf8");
  const refs = Array.from(source.matchAll(/src:\s*"(\.\/cards\/[^"]+)"/g), (m) => m[1]);
  assert.ok(new Set(refs).size > 100, `未扫描到足够的素材引用：${new Set(refs).size}`);
  for (const src of new Set(refs)) assertCardPng(src);
});

test("异常天气沉浸图库固定为 18 种天气 × 白天/夜空两套实拍", () => {
  const gallery = immersiveGallery("abnormal_weather");
  assert.equal(gallery.length, 36);
  assert.equal(new Set(gallery.map((a) => a.src)).size, 36);
  assert.ok(gallery.every((a) => a.lang === "zh" && !a.shot));
  assert.deepEqual(
    [...new Set(gallery.map((a) => a.group))],
    ["白天 · 蓝天底", "夜空 · 深蓝底"],
  );
  assert.deepEqual(
    gallery.slice(0, 18).map((a) => a.label),
    [
      "小雨 · 17", "中雨 · 18", "大雨 · 19", "雷阵雨 · 21", "暴雨 · 22",
      "大暴雨 · 23", "特大暴雨 · 24", "暴风雨 · 25", "冻雨 · 30", "雨夹雪 · 41",
      "小雪 · 33", "中雪 · 34", "大雪 · 35", "暴雪 · 36", "暴风雪 · 40",
      "冰雹 · 31", "沙尘 · 43", "龙卷风 · 126",
    ],
  );
  assert.equal(gallery[0].src, "./cards/abnormal_weather_17_day_zh.png");
  assert.equal(gallery[18].src, "./cards/abnormal_weather_17_night_zh.png");
  assert.equal(gallery[35].src, "./cards/abnormal_weather_126_night_zh.png");
  for (const art of gallery) assertCardPng(art.src);
});

test("跨国沉浸图库固定陈列 9 张卡；缺失英文时只让对应卡片回退中文", () => {
  const zh = immersiveGallery("cross_region");
  assert.deepEqual(zh.map((a) => a.src), [
    "./cards/cross_country_apps_zh.png",
    "./cards/cross_country_zh.png",
    "./cards/cross_country_translate_zh.png",
    "./cards/cross_city_delhi_zh.png",
    "./cards/cross_city_delhi_food_zh.png",
    "./cards/cross_city_delhi_landmark_zh.png",
    "./cards/cross_city_newdelhi_zh.png",
    "./cards/cross_city_newdelhi_food_zh.png",
    "./cards/cross_city_newdelhi_landmark_zh.png",
  ]);
  assert.ok(zh.every((a) => a.lang === "zh"));

  const en = immersiveGallery("cross_region", "en");
  assert.equal(en.length, 9);
  assert.deepEqual(en.map((a) => a.lang), ["en", "zh", "en", "en", "en", "en", "en", "en", "en"]);
  assert.equal(en[1].src, "./cards/cross_country_zh.png");

  const ar = immersiveGallery("cross_region", "ar");
  assert.equal(ar.length, 9);
  assert.ok(ar.every((a) => a.lang === "ar"));
  for (const art of [...zh, ...en, ...ar]) assertCardPng(art.src);
});

test("跨城与火车接驳沉浸图库按自己的顺序陈列，并按需回退第一张", () => {
  assert.deepEqual(immersiveGallery("cross_city_delhi", "ar").map((a) => a.src), [
    "./cards/cross_city_delhi_ar.png",
    "./cards/cross_city_delhi_food_ar.png",
    "./cards/cross_city_delhi_landmark_ar.png",
  ]);
  assert.deepEqual(immersiveGallery("cross_city_newdelhi", "en").map((a) => a.src), [
    "./cards/cross_city_newdelhi_en.png",
    "./cards/cross_city_newdelhi_food_en.png",
    "./cards/cross_city_newdelhi_landmark_en.png",
  ]);

  const train = immersiveGallery("train_transfer_ride");
  assert.deepEqual(train.map((a) => [a.lang, a.label, a.src]), [
    ["zh", "火车接驳", "./cards/train_transfer_ride_zh.png"],
    ["zh", "只有打车", "./cards/transfer_ride_taxi_only_zh.png"],
    ["zh", "只有公交地铁", "./cards/transfer_ride_transit_only_zh.png"],
  ]);
  const trainAr = immersiveGallery("train_transfer_ride", "ar");
  assert.deepEqual(trainAr.map((a) => a.lang), ["ar", "zh", "zh"]);
  for (const art of [...train, ...trainAr]) assertCardPng(art.src);

  assert.equal(cardVariantLabel("train_transfer_ride"), "");
  assert.equal(cardVariantLabel("transfer_ride_taxi_only"), "只有打车");
  assert.equal(cardVariantLabel("transfer_ride_transit_only"), "只有公交地铁");
  assert.equal(cardVariantLabel("country_apps"), "");
  assert.equal(cardVariantLabel("cross_region"), "");
  assert.equal(cardVariantLabel(undefined), "");
  assert.deepEqual(immersiveGallery(undefined), []);
  assert.deepEqual(immersiveGallery("unknown_scenario"), []);
});

test("多语言卡按中→英→阿排序，默认素材永远是第一张中文版", () => {
  const all = cardLangArts("birthday");
  assert.deepEqual(all.map((a) => [a.lang, a.label]), [
    ["zh", "中文"], ["en", "English"], ["ar", "العربية"],
  ]);
  assert.equal(cardArt("birthday"), all[0]);
  assert.equal(cardArtOfLang("birthday", "en"), all[1]);
  assert.equal(cardArtOfLang("birthday", "ar"), all[2]);
  assert.equal(hasArt("birthday"), true);
});

test("同名多语言组优先于单图素材，单图场景仍可回退", () => {
  const all = cardLangArts("exam_greeting");
  assert.equal(all.length, 3);
  assert.equal(all[0].src, "./cards/important_exam_greeting_zh.png");
  assert.equal(cardArt("exam_greeting"), all[0]);
  assert.notEqual(cardArt("exam_greeting")?.src, "./cards/exam-blessing.png");
  assert.equal(cardArt("anti_peek_notice")?.src, "./cards/anti_peek_notice.png");
  assert.equal(cardArtOfLang("anti_peek_notice", "zh"), null);
  assert.equal(hasArt("anti_peek_notice"), true);
});

test("空场景、未知场景和未采集实拍图都有稳定回退", () => {
  assert.equal(cardArt(undefined), null);
  assert.equal(cardArt(""), null);
  assert.equal(cardArt("unknown_scenario"), null);
  assert.equal(hasArt(undefined), false);
  assert.equal(hasArt("unknown_scenario"), false);
  assert.deepEqual(cardLangArts(undefined), []);
  assert.deepEqual(cardLangArts("unknown_scenario"), []);
  assert.equal(cardArtOfLang(undefined, "zh"), null);
  assert.equal(cardArtOfLang("unknown_scenario", "ar"), null);
});

test("实拍图 URL 编码场景/设备串号，并保留时间戳破缓存", () => {
  assert.equal(shotUrl(""), "");
  assert.equal(shotUrl("a/b"), "/api/cards/a%2Fb.png");
  assert.equal(shotUrl("id", 0), "/api/cards/id.png");
  assert.equal(shotUrl("id", 12.6, "DEV 7/A"), "/api/cards/id.png?ts=13&serial=DEV%207%2FA");
  assert.equal(shotUrl("id", undefined, "DEV-7"), "/api/cards/id.png?serial=DEV-7");
});

