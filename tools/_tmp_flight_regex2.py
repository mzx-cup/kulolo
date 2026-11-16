"""从新 brain dex 抽航班短信的实际正则 pattern（含 \\d / 分组 / 中文机场城市 token）。"""
import logging, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

data = open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex", "rb").read()
d = DEX(data)

# 正则特征：含 \d 或 (? 或 [ 且长度>20，且有航班相关 token
KEY = ["航班", "机场", "起飞", "到达", "预计", "取消", "登机", "值机", "舱", "\\d", "航班号"]
out = []
for s in d.get_strings():
    if len(s) < 25 or len(s) > 400:
        continue
    if not any(k in s for k in KEY):
        continue
    # 排除纯日志/中文文案（正则通常含 \d 或 (?: 或 [）
    if ("\\d" in s) or ("(?:" in s) or ("(\\d" in s) or ("[0-9" in s) or ("(?<" in s):
        out.append(s)

print(f"=== 候选正则 {len(out)} 条 ===")
for s in out:
    print("---")
    print(s)
