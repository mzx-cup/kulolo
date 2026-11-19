import zipfile, json, re
Z = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_brain.apk")
rules = [n for n in Z.namelist() if n.startswith("assets/rule/")]
print(f"rules total={len(rules)}")
kw = re.compile(r"batter|power|low|charg|electric|energy|省电|电量|电池|充电", re.I)
for n in sorted(rules):
    data = Z.read(n).decode("utf-8", "replace")
    m = kw.search(data) or kw.search(n)
    if m:
        try:
            j = json.loads(data)
            rid = j.get("rule_id"); iid = j.get("intent_id"); nm = j.get("rule_name"); desc = j.get("description")
        except Exception:
            rid = iid = nm = desc = "?"
        print(f"\n=== {n}  rid={rid} intent={iid}\n    name={nm} desc={desc}")
        # 打印约束
        try:
            for c in j.get("rule_constraints", []):
                print(f"      ab{c.get('ability')} {c.get('logic')} {c.get('value_type')} {c.get('values')} extra={c.get('extra')}")
        except Exception:
            pass
