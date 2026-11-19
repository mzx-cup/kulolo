import subprocess, time, os, re
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"
OUT = r"D:\代码\.dsh-tmp"

def sh(*cmd, timeout=15):
    try:
        p = subprocess.run([ADB, "-s", SER, "shell", *cmd], capture_output=True, timeout=timeout)
        return (p.stdout or b"").decode("utf-8", "replace")
    except Exception as e:
        return f"(err {e})"

def shot(tag):
    p = subprocess.run([ADB, "-s", SER, "exec-out", "screencap", "-p"], capture_output=True, timeout=15)
    fn = os.path.join(OUT, f"_batt_{tag}.png")
    open(fn, "wb").write(p.stdout)
    print(f"  shot {tag}: {len(p.stdout)}B")
    return fn

def wake_unlock():
    sh("input", "keyevent", "224")   # WAKEUP
    time.sleep(0.6)
    sh("wm", "dismiss-keyguard")
    time.sleep(0.8)
    for _ in range(2):
        f = sh("dumpsys", "window").split("mCurrentFocus")[1].split("\n")[0] if "mCurrentFocus" in sh("dumpsys","window") else ""
        if "NotificationShade" not in f:
            break
        sh("input", "keyevent", "4")
        time.sleep(0.4)

print("=== 唤醒解锁 ===")
wake_unlock()
print("  focus:", sh("dumpsys","window").split("mCurrentFocus")[1].split("\n")[0].strip() if "mCurrentFocus" in sh("dumpsys","window") else "?")
print("  screen_on:", sh("dumpsys","power").split("mWakefulness=")[1].split("\n")[0].strip() if "mWakefulness=" in sh("dumpsys","power") else "?")
shot("awake")

print("\n=== 省电关闭 + 电量 50 ===")
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","set","level","50")
time.sleep(1.2)
shot("lvl50")

print("\n=== 电量 8 触发低电量卡（连拍 5s）===")
sh("dumpsys","battery","set","level","8")
times=[0.5,1.0,1.8,2.8,4.0]
prev=0
for i,t in enumerate(times):
    time.sleep(t-prev); prev=t
    shot(f"drop_{i}")

print("\n=== 界面文字 ===")
sh("uiautomator","dump","/sdcard/ui.xml")
xml = sh("cat","/sdcard/ui.xml")
texts = re.findall(r'text="([^"]+)"', xml)
descs = re.findall(r'content-desc="([^"]+)"', xml)
print("  texts:", [t for t in texts if t.strip()][:26])
print("  descs:", [d for d in descs if d.strip()][:26])

print("\n=== 复位 ===")
sh("dumpsys","battery","reset")
sh("input","keyevent","3")
