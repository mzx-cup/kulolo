import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";
import { cardLangArts } from "../src/lib/cardArt.ts";

// actions/cards.ts 使用 Vite 的 @/ 别名；为纯函数测试提供最小同步解析钩子。
const sourceRoot = new URL("../src/", import.meta.url);
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("@/")) {
      return nextResolve(new URL(`${specifier.slice(2)}.ts`, sourceRoot).href, context);
    }
    return nextResolve(specifier, context);
  },
});

const { artFor, previewUrl, zoomGallery } = await import("../src/actions/cards.ts");
const { state } = await import("../src/stores/core.ts");

interface ShotFixture {
  scenario: string;
  ts: number;
  file: string;
  where: string;
  text: string;
  serial?: string;
}

function makeShot(scenario: string, serial?: string): ShotFixture {
  return {
    scenario,
    ts: 1730000000.6,
    file: `${scenario}.png`,
    where: "home",
    text: `真机识别：${scenario}`,
    ...(serial ? { serial } : {}),
  };
}

function withCardState(
  next: { zoomId?: string; selectedSerial?: string | null; cards?: Record<string, ShotFixture>; cardsBySerial?: Record<string, Record<string, ShotFixture>> },
  run: () => void,
): void {
  const before = {
    cardZoomId: state.cardZoomId,
    selectedSerial: state.selectedSerial,
    cards: state.cards,
    cardsBySerial: state.cardsBySerial,
  };
  try {
    state.cardZoomId = next.zoomId ?? "";
    state.selectedSerial = next.selectedSerial ?? null;
    state.cards = next.cards ?? {};
    state.cardsBySerial = next.cardsBySerial ?? {};
    run();
  } finally {
    state.cardZoomId = before.cardZoomId;
    state.selectedSerial = before.selectedSerial;
    state.cards = before.cards;
    state.cardsBySerial = before.cardsBySerial;
  }
}

test("多语言卡跑出实拍后：三语素材原样保留，实拍只追加在最后且重复打开不累加", () => {
  const scenario = "visha_music_suggest";
  const shot = makeShot(scenario, "serial-A");
  withCardState({
    zoomId: scenario,
    selectedSerial: "serial-A",
    cardsBySerial: { "serial-A": { [scenario]: shot } },
  }, () => {
    const staticArts = cardLangArts(scenario).map((a) => ({ ...a }));
    assert.deepEqual(staticArts.map((a) => a.lang), ["zh", "en", "ar"]);
    const expectedShot = `/api/cards/${scenario}.png?ts=${Math.round(shot.ts)}&serial=serial-A`;

    for (let open = 0; open < 3; open += 1) {
      const gallery = zoomGallery();
      assert.equal(gallery.length, 4);
      assert.deepEqual(gallery.slice(0, 3), staticArts);
      assert.ok(gallery.slice(0, 3).every((a) => !a.shot));
      assert.equal(gallery[3].label, "真机实拍");
      assert.equal(gallery[3].shot, true);
      assert.equal(gallery[3].src, expectedShot);
    }
    assert.equal(cardLangArts(scenario).length, 3, "多次打开灯箱不得污染模块级素材表");
    // 场景中心缩略图固定中文版，不跟着上次实拍的语言跳。
    assert.equal(artFor(scenario), "./cards/visha_music_actual_zh.png");
    assert.equal(previewUrl(scenario, 96), "./cards/visha_music_actual_zh.png?w=96");
  });
});

test("单图卡有实拍时素材在前、实拍在后；无实拍只返回原素材", () => {
  const scenario = "anti_peek_notice";
  const shot = makeShot(scenario, "serial-A");

  withCardState({ zoomId: scenario }, () => {
    const gallery = zoomGallery();
    assert.equal(gallery.length, 1);
    assert.equal(gallery[0].label, "素材图");
    assert.equal(gallery[0].src, "./cards/anti_peek_notice.png");
    assert.equal(gallery[0].shot, undefined);
    assert.equal(artFor(scenario), "./cards/anti_peek_notice.png");
  });

  withCardState({
    zoomId: scenario,
    selectedSerial: "serial-A",
    cardsBySerial: { "serial-A": { [scenario]: shot } },
  }, () => {
    const expectedShot = `/api/cards/${scenario}.png?ts=${Math.round(shot.ts)}&serial=serial-A`;
    for (let open = 0; open < 2; open += 1) {
      const gallery = zoomGallery();
      assert.equal(gallery.length, 2);
      assert.equal(gallery[0].label, "素材图");
      assert.equal(gallery[0].src, "./cards/anti_peek_notice.png");
      assert.ok(!gallery[0].shot);
      assert.equal(gallery[1].label, "真机实拍");
      assert.equal(gallery[1].src, expectedShot);
      assert.equal(gallery[1].shot, true);
    }
    // 单图卡的缩略图/舞台图沿用实拍优先规则，并携带破缓存与设备参数。
    assert.equal(artFor(scenario), expectedShot);
    assert.equal(
      previewUrl(scenario, 96),
      `/api/cards/${scenario}.png?w=96&ts=${Math.round(shot.ts)}&serial=serial-A`,
    );
  });
});

test("省存储卡有实拍时只展示当前设备的实拍；无实拍才回退同款静态素材", () => {
  const scenario = "storage_saving_img";
  const shot = makeShot(scenario, "serial-A");

  withCardState({ zoomId: scenario }, () => {
    const gallery = zoomGallery();
    assert.equal(gallery.length, 1);
    assert.equal(gallery[0].label, "素材图");
    assert.equal(gallery[0].src, "./cards/storage_saving_img.png");
  });
  withCardState({
    zoomId: scenario,
    selectedSerial: "serial-A",
    cardsBySerial: { "serial-A": { [scenario]: shot } },
  }, () => {
    const gallery = zoomGallery();
    assert.equal(gallery.length, 1);
    assert.equal(gallery[0].label, "真机实拍");
    assert.equal(gallery[0].shot, true);
    assert.equal(gallery[0].src, `/api/cards/${scenario}.png?ts=${Math.round(shot.ts)}&serial=serial-A`);
  });
});

test("无素材且无实拍时各入口都返回空，不伪造图片地址", () => {
  withCardState({ zoomId: "unknown_scenario" }, () => {
    assert.deepEqual(zoomGallery(), []);
    assert.equal(artFor("unknown_scenario"), "");
    assert.equal(previewUrl("unknown_scenario", 96), "");
  });
});

