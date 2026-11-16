import sys
sys.stdout.reconfigure(encoding="utf-8")
s = open("web/assets/index-CjbI6hxl.js", encoding="utf-8").read()
keys = [
    "train_first_show",
    "train_change",
    "train_transfer_ride",
    "train_first_show_zh.png",
    "train_change_zh.png",
    "^生活",
]
for k in keys:
    print(f"{k:28s} -> {k in s}")
print("train icon key:", '"train"' in s or "train:" in s)
