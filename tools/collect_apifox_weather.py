"""采集一张已在真机验证过的异常天气卡片。

天气来源默认是本机反代（tools/local_weather_mock.py --tls，端口 8899）：脚本先把
所选天气代码写进 tools/_mock_state.json，反代据此改写 /weather/hours 的前两条预报；
反代没起时自动回退到 Apifox mock。因此运行前必须先启动反代并
adb reverse tcp:8899 tcp:8899。

产物：screenshots/abnormal_weather_apifox_20261127/<code>_verified.{png,json}
      + web-src/public/cards/abnormal_weather_<code>_zh.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app.cards.card_gallery as card_gallery
import app.cards.card_art_worker as card_art_worker
import app.cards.card_probe as card_probe
from app.devices.phone_ctl import Device
from app.scenarios.scenario_abnormal_weather import run


VARIANTS = {
    # variant: (截图目录, 公开图文件名模板, 卡片库 id 后缀)
    "night": ("abnormal_weather_apifox_20261127", "abnormal_weather_{code}_night_zh.png", ""),
    "day": ("abnormal_weather_day_20261128", "abnormal_weather_{code}_day_zh.png", "_day"),
}


def collect(code: int, serial: str, longitude: str = "106.673", latitude: str = "29.677",
            variant: str = "night") -> dict:
    dev = Device(serial)
    def report(event):
        if event.get("t") == "step" and event.get("state") == "start":
            print(event.get("title", ""), flush=True)
        elif event.get("t") == "log":
            print(event.get("msg", ""), flush=True)
    result = run(dev, report, weather_code=code, longitude=longitude, latitude=latitude)
    if not result["ok"] or not result["box"]:
        raise RuntimeError("Card not verified; refusing to export frontend art")
    subdir, template, gallery_suffix = VARIANTS[variant]
    directory = ROOT / "screenshots" / subdir
    directory.mkdir(exist_ok=True)
    sid = f"abnormal_weather_{code}{gallery_suffix}"
    hit = card_probe.CardHit("home", result["text"], result["text"])
    screenshot, result["box"] = card_art_worker.capture_card(dev, hit)
    art = card_art_worker.crop(screenshot, result["box"], sid)
    (directory / f"{code}_verified.png").write_bytes(screenshot)
    public = ROOT / "web-src" / "public" / "cards"
    public.mkdir(exist_ok=True)
    fname = template.format(code=code)
    (public / fname).write_bytes(art)
    if variant == "day":
        # 缩略图（cardArt.ts 里的 ART）默认取白天版，保持和展馆首屏一致
        (public / f"abnormal_weather_{code}_zh.png").write_bytes(art)
    result["file"] = fname
    result["variant"] = variant
    result["serial"] = serial
    (directory / f"{code}_verified.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    card_gallery.record(sid,
                        title=f"异常天气 · {result['weather_name']}（{code}）·{'白天' if variant == 'day' else '夜空'}",
                        png=art, text=result["text"], keyword=result["weather_name"],
                        where="home", serial=serial)
    print(json.dumps({"code": code, "name": result["weather_name"], "text": result["text"],
                      "box": result["box"], "file": result["file"]}, ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code", type=int, required=True)
    parser.add_argument("--serial", default="7b34f7b8")
    parser.add_argument("--longitude", default="106.673")
    parser.add_argument("--latitude", default="29.677")
    parser.add_argument("--variant", choices=("night", "day"), default="night",
                        help="night=夜空皮肤（旧档目录），day=白天蓝底皮肤（新档目录）")
    args = parser.parse_args()
    collect(args.code, args.serial, args.longitude, args.latitude, args.variant)
