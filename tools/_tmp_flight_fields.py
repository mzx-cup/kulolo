"""dump FlightTripStateEvent 附近的完整 JSON 模板 + m1.c 读取的所有字段 key。"""
import logging
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

data = open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex", "rb").read()
d = DEX(data)

# 1. 找 FlightTripStateEvent 模板串（可能跨多个 const-string 拼接）
print("=== FlightTripStateEvent 相关 const-string ===")
for s in d.get_strings():
    if "FlightTripStateEvent" in s or ("tripId" in s and "flight" in s.lower()):
        print(repr(s))

# 2. 找构造事件的 m1 类（percept/access/m1）里读的所有 key
print("\n=== percept/access/m1 类里读的字段 key（optString/getString 的 const-string）===")
for c in d.get_classes():
    n = c.get_name()
    if "/access/m1;" in n:
        print("class:", n)
        for m in c.get_methods():
            code = m.get_code()
            if not code:
                continue
            for ins in code.get_bc().get_instructions():
                if "const-string" in ins.get_name():
                    v = ins.get_output()
                    # 只看像字段 key 的（短、无空格）
                    val = v.split(",", 1)[-1].strip().strip('"')
                    if val and len(val) < 30 and " " not in val:
                        print(f"  {m.get_name()}: {val}")
        break
