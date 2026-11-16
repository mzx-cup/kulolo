"""从新 brain dex 抽 FlightExtractRules 的正则，定位 struct_flight_cn_* 的实际 pattern。"""
import logging, sys, re
logging.disable(logging.CRITICAL)
sys.path.insert(0, r"D:\代码\phone-remote\tools")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
data = open(DEX_PATH, "rb").read()
d = DEX(data)

# 找所有含 struct_flight_cn 的 const-string
hits = []
for s in d.get_strings():
    if "struct_flight_cn" in s or "flight_cn" in s:
        hits.append(s)

print("=== 含 flight_cn 的字符串 ===")
for s in sorted(set(hits)):
    print(repr(s))
print(f"\n共 {len(set(hits))} 条")
