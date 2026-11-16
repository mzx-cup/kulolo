# 读共享盘上的 .bat，看它怎么设置常住区
from pathlib import Path

p = Path(r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\设置常住区-0727.bat")
data = p.read_bytes()
print("size", len(data))
for enc in ("gbk", "utf-8", "utf-16"):
    try:
        print("=== " + enc + " ===")
        print(data.decode(enc))
        break
    except Exception as exc:
        print("fail", enc, exc)
