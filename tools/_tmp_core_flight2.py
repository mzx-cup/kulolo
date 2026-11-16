"""读 prebuild_settings_definition.json 与 prebuild_tpk_package_list.json 里 flight 部分完整结构，
搞清 flight_reminder 开关/加载机制。"""
import zipfile, re, json
APK = r"D:\代码\phone-remote\_tmp_core.apk"
z = zipfile.ZipFile(APK)

for cand in ["assets/prebuild_settings_definition/prebuild_settings_definition.json",
             "assets/prebuild_tpk/prebuild_tpk_package_list.json"]:
    d = z.read(cand).decode("utf-8", "replace")
    print(f"\n{'='*70}\n{cand}  ({len(d)}B)\n{'='*70}")
    # 尝试 json 漂亮打印 flight 段
    try:
        obj = json.loads(d)
        s = json.dumps(obj, ensure_ascii=False, indent=1)
    except Exception:
        s = d
    # 找 flight_reminder / 65424 附近 40 行
    lines = s.splitlines()
    for i, l in enumerate(lines):
        if re.search(r"flight_reminder|65424|AITIPS_Flight|flightbaggage|flightshuttle|flight\.island|variflight|flight\.number", l, re.I):
            lo, hi = max(0, i-3), min(len(lines), i+6)
            print(f"--- 命中 {cand.split('/')[-1]} L{i} ---")
            for j in range(lo, hi):
                print(("  >>" if j==i else "   "), lines[j][:180])
