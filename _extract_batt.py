import zipfile, json, os, io

CORE = r"D:\代码\phone-remote\_tmp_core_dev.apk"
Z = zipfile.ZipFile(CORE)
# 目标 tpk
targets = [
    "com.android.systemui.batteryreminder.tpk",
    "com.transsion.batterylab.lowbatteryreminder.tpk",
    "com.transsion.batterylab.secondary.lowbatteryreminder.tpk",
]
for t in targets:
    inner_name = f"assets/prebuild_tpk/{t}"
    if inner_name not in Z.namelist():
        print(f"[缺] {inner_name}"); continue
    raw = Z.read(inner_name)
    print(f"\n========== {t}  ({len(raw)} B) ==========")
    tpk = zipfile.ZipFile(io.BytesIO(raw))
    for n in sorted(tpk.namelist()):
        print(f"  {n}  {tpk.getinfo(n).file_size}B")
    # config.json
    for cfg in ["config.json"]:
        if cfg in tpk.namelist():
            try:
                j = json.loads(tpk.read(cfg).decode("utf-8","replace"))
                print(f"  --- config.json ---")
                print(f"  identifier={j.get('identifier')}")
                print(f"  name={j.get('name')} desc={j.get('description')}")
                print(f"  intent={j.get('intent')}")
                print(f"  runtime={j.get('runtime')}")
                cc = j.get("card-config") or {}
                print(f"  card-config.entry-config={json.dumps(cc.get('entry-config'), ensure_ascii=False)}")
            except Exception as e:
                print(f"  config 解析失败 {e}")
    # i18n
    i18ns = [n for n in tpk.namelist() if n.startswith("i18n/") and n.endswith(".json")]
    for loc in ["zh", "zh-rCN", "en-US", "en", "ar"]:
        fn = f"i18n/{loc}.json"
        if fn in tpk.namelist():
            try:
                j = json.loads(tpk.read(fn).decode("utf-8","replace"))
                print(f"  [i18n {loc}] {json.dumps(j, ensure_ascii=False)}")
            except Exception as e:
                print(f"  [i18n {loc}] 解析失败 {e}")
    print(f"  (i18n 文件共 {len(i18ns)} 个)")
