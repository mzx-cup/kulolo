"""Audit the 18 weather codes on X6766 using WeatherPro's own Dev Tools.

Stores evidence separately from accepted frontend card art. A changed dropdown
or a dispatched intent alone never qualifies as a successful weather card.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.devices.phone_ctl import Device

# Code, Chinese label, native Dev Tools entry, dropdown position.
CASES = (
    (17, "小雨", "Drizzling", 4), (18, "中雨", "Raining", 3),
    (19, "大雨", "Pouring", 1), (21, "雷阵雨", "ThunderShower", 2),
    (22, "暴雨", "Rainstorm", 9), (23, "大暴雨", "HeavyRainstorm", 10),
    (24, "特大暴雨", "VeryHeavyRainstorm", 11), (25, "暴风雨", "Tempest", 12),
    (30, "冻雨", "FreezingRain", 13), (41, "雨夹雪", "Sleet", 7),
    (33, "小雪", "LightSnow", 8), (34, "中雪", "MidSnow", 6),
    (35, "大雪", "HeavySnow", 5), (36, "暴雪", "Blizzard", 15),
    (40, "暴风雪", "Snowstorm", 16), (31, "冰雹", "Hailstone", 14),
    (43, "沙尘", "Dust", 17), (126, "龙卷风", "Tornado", 18),
)


def enter_dev(dev: Device) -> None:
    dev.shell("am start -n com.rlk.weathers/.ui.main.MainActivity")
    time.sleep(0.8)
    nodes = dev.dump()
    title = next((n for n in nodes if n.rid.endswith('/toolbar_title')), None)
    if title and title.text == "Dev Tools":
        return
    if not (title and title.text == "设置"):
        settings = next((n for n in nodes if n.clickable and n.bounds == (980, 154, 1134, 301)), None)
        if settings is None:
            raise RuntimeError("Unsupported WeatherPro layout; refusing blind input")
        dev.tap_node(settings)
        time.sleep(0.4)
    dev.shell("for i in 1 2 3 4 5 6 7 8 9 10 11 12; do input tap 500 215; done")
    time.sleep(0.4)
    if "dev.DevActivity" not in dev.focus():
        raise RuntimeError("Could not enter WeatherPro Dev Tools")


def collect(serial: str, output: Path, wait_sec: int = 60) -> list[dict]:
    dev = Device(serial)
    if dev.screen_size() != (1208, 2644):
        raise RuntimeError("Dropdown coordinates verified only for 1208x2644 X6766")
    if dev.locked():
        raise RuntimeError("Unlock the phone before running the audit")
    output.mkdir(parents=True, exist_ok=True)
    dev.stayon(True)
    results = []
    try:
        for code, name, native, position in CASES:
            enter_dev(dev)
            dev.shell("input tap 1030 786")
            time.sleep(0.4)
            if position >= 9:
                dev.shell("input swipe 550 2400 550 1050 500")
                time.sleep(0.4)
                row = position - 9
            else:
                row = position
            dev.shell(f"input tap 400 {990 + 160 * row}")
            time.sleep(0.3)
            selected = next((n.text for n in dev.dump()
                             if n.rid.endswith('/text_abnormal_weather_name')), "")
            if selected != native:
                raise RuntimeError(f"Selection mismatch for {code}: {selected!r}, expected {native}")
            (output / f"{code}_dev.png").write_bytes(dev.screenshot_png())
            raw = subprocess.check_output(
                ["adb", "-s", serial, "logcat", "-d", "-t", "2500"],
                timeout=20).decode("utf8", "replace")
            relevant = [line for line in raw.splitlines()
                        if "DevTestSupport" in line or "nextHourAbnormal" in line]
            applied = any(f"-> {code}, wthType ={native}" in line for line in relevant)
            # A known failure is observable before waiting for the card: the
            # native callback fetches the original model immediately after the
            # mutated model, and changes wcode back to the live forecast.
            changed_at = max((i for i, line in enumerate(relevant)
                              if f"-> {code}, wthType ={native}" in line), default=-1)
            subsequent = relevant[changed_at + 1:] if changed_at >= 0 else []
            hits = [line for line in subsequent if f"next={{wcode={code}," in line]
            reverted = bool(hits) and any(
                "nextHourAbnormal skip reason=not_in_abnormal_set" in line
                and f"next={{wcode={code}," not in line for line in subsequent)
            dev.key(3)
            if not reverted:
                time.sleep(max(60, wait_sec))
            else:
                time.sleep(0.8)
            nodes = dev.dump()
            texts = [n.text for n in nodes if n.text]
            (output / f"{code}_home.png").write_bytes(dev.screenshot_png())
            # Match the expected Chinese weather label inside an actual
            # abnormal forecast tip. Generic today-weather cards are rejected.
            tip = next((t for t in texts if "小时" in t and "预计" in t and name in t), "")
            verified = applied and bool(tip) and not reverted
            result = dict(code=code, name=name, native=native, input_applied=applied,
                          reverted=reverted, card_verified=verified,
                          status="verified" if verified else "input_reverted" if reverted else "card_not_verified",
                          texts=texts, logs=relevant,
                          screenshot=f"{code}_home.png", selection_screenshot=f"{code}_dev.png")
            results.append(result)
            (output / "results.json").write_text(json.dumps(
                dict(serial=serial, weather_version="17.0.0.066", cases=results),
                ensure_ascii=False, indent=2), encoding="utf8")
            print(f"{len(results)}/18 code={code} {name}: {result['status']}", flush=True)
    finally:
        # Native overrides live only in memory. Restart weather to restore the
        # real forecast; do not clear user data or change network/time settings.
        dev.shell("am force-stop com.rlk.weathers")
        dev.key(3)
        dev.stayon(False)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wait-sec", type=int, default=60)
    args = parser.parse_args()
    collect(args.serial, args.output, args.wait_sec)
