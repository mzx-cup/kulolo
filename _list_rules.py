import zipfile, json
Z = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_brain.apk")
rules = sorted(n for n in Z.namelist() if n.startswith("assets/rule/"))
print(f"total {len(rules)} rules\n")
for n in rules:
    try:
        j = json.loads(Z.read(n).decode("utf-8", "replace"))
    except Exception:
        continue
    rid = j.get("rule_id"); iid = (j.get("intent_id") or "").replace("transsion.intent.aitips.","")
    nm = j.get("rule_name"); desc = j.get("description")
    print(f"{rid:>6} {iid:<38} {nm} | {desc}")
