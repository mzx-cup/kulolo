import subprocess, time, json, threading

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清 logcat
sh("logcat -c")

# 启动 logcat 后台采集
logcat_proc = subprocess.Popen(
    ["adb", "-s", SERIAL, "logcat", "-v", "time"],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE
)

# 读取 logcat 的线程
log_lines = []
def read_logcat():
    for line in logcat_proc.stdout:
        log_lines.append(line.decode("utf-8", errors="replace"))

t = threading.Thread(target=read_logcat, daemon=True)
t.start()

# 触发年度总结卡
import urllib.request
req = urllib.request.Request(
    "http://127.0.0.1:8765/api/scenario/yearly_summary",
    data=json.dumps({"wait_sec": 60}).encode(),
    headers={"Content-Type": "application/json"}
)
with urllib.request.urlopen(req, timeout=15) as r:
    print("trigger:", json.loads(r.read()))

# 等 90 秒（场景流程：设时间→息屏→唤醒→等卡片）
time.sleep(90)

# 停止 logcat
logcat_proc.terminate()
time.sleep(2)

# 分析 logcat
print("\n=== brain/rule/card logs ===")
for line in log_lines:
    low = line.lower()
    if any(k in low for k in ["tab.", "rule", "memrule", "card_ctr", "ability", "sendintent", "aitips", "summary", "annual", "monthly", "dispatch", "widget", "serviceinfo", "tpk", "suggestion", "card", "intent_def"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low and "bluetooth" not in low and "battery" not in low and "network" not in low and "water" not in low:
            print(line.rstrip()[:160])

print(f"\ntotal logcat lines: {len(log_lines)}")
