# 列出 brain APK manifest 里的所有 activity / service / provider（按名字过滤）
import re
import sys
import zipfile

apk = r"D:\代码\phone-remote\_tmp_brain.apk"
needle = sys.argv[1] if len(sys.argv) > 1 else ""
with zipfile.ZipFile(apk) as z:
    data = z.read("AndroidManifest.xml")
# 二进制 manifest：直接按 UTF-16LE 抽可读串，再拼
text = data.decode("utf-16-le", errors="ignore")
names = sorted(set(re.findall(r"[A-Za-z0-9_.$]{6,120}", text)))
for n in names:
    if needle and needle.lower() not in n.lower():
        continue
    if n.startswith(("com.transsion", "com.example")):
        print(n)
