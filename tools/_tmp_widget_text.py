"""回桌面找 AI Suggestions(智慧建议)小部件，抓其文本确认接驳卡渲染。"""
import sys, time, subprocess, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
ADB=r"C:\Program Files\ADB\adb.exe"; SER="ASALE3741B000022"
dev=Device(serial=SER)
def dump():
    subprocess.run([ADB,"-s",SER,"shell","uiautomator","dump","/sdcard/ui.xml"],capture_output=True,timeout=25)
    return subprocess.run([ADB,"-s",SER,"shell","cat","/sdcard/ui.xml"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=25).stdout
def shot(p): subprocess.run(["cmd","/c",f'"{ADB}" -s {SER} exec-out screencap -p > {p}'],capture_output=True)

dev.key("KEYCODE_HOME"); time.sleep(1.5)
x=dump()
# 抓全部 text + desc
txts=[m.group(1) for m in re.finditer(r'(?:text|content-desc)="([^"]+)"',x) if m.group(1).strip()]
print("桌面全部文本:")
print("  " + " | ".join(txts))
# 找 AI Suggestions / 智慧建议 bounds
for m in re.finditer(r'<node[^>]*(?:text|content-desc)="(AI Suggestions|智慧建议|接驳|打车|公交|地铁|换乘|G3357|重庆|成都|出行|Transfer|Transit)[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',x):
    print("  HIT:", m.group(1), "bounds", m.group(2),m.group(3),m.group(4),m.group(5))
shot(r"D:\代码\phone-remote\_tmp_widget_now.png")
print("截图 _tmp_widget_now.png")
