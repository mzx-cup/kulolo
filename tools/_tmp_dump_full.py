import subprocess

SERIAL = "4426831000001993"

r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "6000"],
                   capture_output=True, timeout=25)
lines = r.stdout.decode("utf-8", errors="replace").split("\n")
keys = ["rule_check", "parseability", "isrulematch", "mintimeinterval",
        "action_init", "debugservice", "onaction", "parseinner",
        "10055", "10053", "daycount", "intentclicktime", "cardconfig",
        "tpkcardfilter", "sendintent", "dispatchservice", "annual", "monthly",
        "suggestion", "rulemanager", "timability", "recycleinvalid"]
seen = set()
for line in lines:
    low = line.lower()
    if any(k in low for k in keys):
        if line[:90] not in seen:
            seen.add(line[:90])
            print(line[:180])
