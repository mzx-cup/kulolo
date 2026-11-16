"""找 rule/mock/a 的 sparse-switch data_type 精确串，以及 FlightManager 监听 FlightTripState 的入口。
把含 mock dispatch 的方法连同 const-string 全 dump。"""
import logging, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

data = open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex", "rb").read()
d = DEX(data)

# 找 rule/mock/a 类
target_cls = None
for c in d.get_classes():
    n = c.get_name()
    if "rule/mock/a;" in n or "rule\\mock\\a;" in n:
        target_cls = c
        print("found class:", n)
        break

# 兜底：找所有 const-string 里含 TRIP/STATE/FLIGHT/mock 事件名的串
print("\n=== 含 TRIP_STATE / FlightTrip / device/t 的串 ===")
for s in d.get_strings():
    if any(k in s for k in ["TRIP_STATE", "FlightTrip", "FLIGHT_TRIP", "TripState", "flight_trip", "FlightTripState"]):
        print(repr(s))

print("\n=== mock 分发相关的 data_type 串（rule/mock 包方法里出现的 const-string）===")
# 遍历所有方法，找 rule/mock 里的方法，dump 它们的 const-string
seen = set()
for c in d.get_classes():
    n = c.get_name()
    if "/rule/mock/" not in n and "/rule\\mock\\" not in n:
        continue
    for m in c.get_methods():
        code = m.get_code()
        if not code:
            continue
        for ins in code.get_bc().get_instructions():
            op = ins.get_name()
            if "const-string" in op:
                val = ins.get_output()
                if val not in seen:
                    seen.add(val)
                    print(f"{n} -> {m.get_name()}: {val}")
