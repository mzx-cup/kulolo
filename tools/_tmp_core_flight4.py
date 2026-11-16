"""精确定位 flightreminder 的 serviceId/operationStatus，和 65424 对账。
再看 runtime 到底把哪些 flight serviceId 装进 tpkPackageList。"""
import zipfile, re, json
APK = r"D:\代码\phone-remote\_tmp_core.apk"
z = zipfile.ZipFile(APK)
d = z.read("assets/prebuild_tpk/prebuild_tpk_package_list.json").decode("utf-8","replace")

# 原始文本定位 flightreminder 整个对象
idx = d.find("aitips.flightreminder")
print("=== flightreminder 原始上下文 ===")
print(d[max(0,idx-260):idx+220])

# 找 65424 出现处
print("\n=== 65424 在 tpk_package_list 出现处 ===")
for m in re.finditer(r"65424", d):
    i = m.start()
    print(d[max(0,i-160):i+120])
    print("---")

# serviceId 列表全量（看 65424 到底在不在这个 json）
ids = re.findall(r'"serviceId":\s*"(\d+)"', d)
print(f"\n=== serviceId 全量 {len(ids)} 个；含65424? {('65424' in ids)} ===")
print("flightreminder 那条的 serviceId 应该在上面 flightreminder 上下文里")

# settings_definition 里 65424 属于哪个 switch
sd = z.read("assets/prebuild_settings_definition/prebuild_settings_definition.json").decode("utf-8","replace")
print("\n=== settings_definition 里 65424 上下文 ===")
for m in re.finditer(r"65424", sd):
    i = m.start()
    seg = sd[max(0,i-420):i+120]
    print(seg)
    print("---")
