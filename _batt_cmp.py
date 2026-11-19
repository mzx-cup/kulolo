import subprocess, time, re, os
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"
OUT = r"D:\代码\.dsh-tmp"

def sh(*cmd, timeout=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*cmd], capture_output=True, timeout=timeout)
    return (p.stdout or b"").decode("utf-8","replace")

def wake():
    sh("input","keyevent","224"); time.sleep(0.6); sh("wm","dismiss-keyguard"); time.sleep(0.8)
    sh("input","keyevent","3"); time.sleep(0.8)

def ui(tag):
    sh("uiautomator","dump","/sdcard/u.xml")
    xml = sh("cat","/sdcard/u.xml")
    texts = [t for t in re.findall(r'text="([^"]*)"', xml) if t.strip()]
    sh("screencap","-p","/sdcard/s.png")
    p = subprocess.run([ADB,"-s",SER,"pull","/sdcard/s.png",os.path.join(OUT,f"_cmp_{tag}.png")], capture_output=True)
    print(f"  [{tag}] texts={texts[:24]}")
    return texts

print("=== 唤醒 home ===")
wake()
sh("settings","put","global","low_power","0")

print("\n=== 电量 50 ===")
sh("dumpsys","battery","set","level","50"); time.sleep(1.5)
t50 = ui("50")

print("\n=== 电量 8 ===")
sh("dumpsys","battery","set","level","8"); time.sleep(1.5)
t8 = ui("8")

print("\n=== 电量 5 (更低) ===")
sh("dumpsys","battery","set","level","5"); time.sleep(1.5)
t5 = ui("5")

print("\n=== 差异（8 出现、50 没有）===")
print("  +新增:", [x for x in t8 if x not in t50])
print("  -消失:", [x for x in t50 if x not in t8])
print("\n=== 差异（5 vs 8）===")
print("  +新增:", [x for x in t5 if x not in t8])

sh("dumpsys","battery","reset")
sh("input","keyevent","3")
