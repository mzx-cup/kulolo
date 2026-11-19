import zipfile, json
Z = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_brain.apk")
rules = [n for n in Z.namelist() if n.startswith("assets/rule/")]
print(f"rules total={len(rules)}")
for n in sorted(rules):
    try:
        j = json.loads(Z.read(n).decode("utf-8", "replace"))
    except Exception:
        continue
    cons = j.get("rule_constraints", [])
    # 找 ability 31（电量）与 51（省电模式）等
    ab = {c.get("ability"): c for c in cons}
    has_batt = 31 in ab or any("batter" in str(c).lower() or "power" in str(c).lower() for c in cons)
    # 显示含 31(电量) 或 51(省电) 的规则
    if 31 in ab or 51 in ab:
        print(f"\n=== {n.split('/')[-1]}  rid={j.get('rule_id')} intent={j.get('intent_id')}")
        print(f"    name={j.get('rule_name')}  desc={j.get('description')}")
        for c in cons:
            print(f"      ab{c.get('ability')} {c.get('logic')} {c.get('value_type')} {c.get('values')} extra={c.get('extra')}")
