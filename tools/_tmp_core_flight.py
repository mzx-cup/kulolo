"""查 _tmp_core.apk 的 prebuild_tpk / prebuild_widget_service 里有没有 flight 相关 TPK。
重点：flight_reminder serviceId 65424 对应哪个 tpk、prebuild 里有没有。"""
import zipfile, re, json
APK = r"D:\代码\phone-remote\_tmp_core.apk"
z = zipfile.ZipFile(APK)
names = z.namelist()

# 列出 prebuild_tpk 目录里的 tpk 文件
tpks = [n for n in names if n.startswith("assets/prebuild_tpk/") and n.endswith(".tpk")]
print(f"=== prebuild_tpk: {len(tpks)} 个 ===")
flight = []
for n in tpks:
    base = n.split("/")[-1]
    if re.search(r"flight|air|plane|board|baggage|variflight|umetrip", base, re.I):
        flight.append(base)
print("flight 相关 tpk:", flight or "(无)")

# prebuild_widget_service.json 里搜 65424 / flight
for cand in ["assets/prebuild_widget_service/prebuild_widget_service.json",
             "assets/prebuild_widget_service.json"]:
    if cand in names:
        data = z.read(cand).decode("utf-8", "replace")
        print(f"\n=== {cand} ({len(data)}B) flight/65424 命中 ===")
        for m in re.finditer(r".{0,80}(flight|65424|Flight|air|baggage).{0,80}", data, re.I):
            print(" ", m.group(0)[:200])

# 任何 assets json 里搜 65424
print("\n=== 全 assets 搜 65424 / flight_reminder ===")
for n in names:
    if n.endswith(".json") or n.endswith(".xml"):
        try:
            d = z.read(n).decode("utf-8", "replace")
        except Exception:
            continue
        if re.search(r"65424|flight_reminder|AITIPS_Flight", d, re.I):
            print(f"  [{n}]")
            for m in re.finditer(r".{0,60}(65424|flight_reminder|AITIPS_Flight).{0,60}", d, re.I):
                print("    ", m.group(0)[:180])
