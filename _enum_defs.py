# -*- coding: utf-8 -*-
import json, subprocess, sys

ids = [e["intentId"] for e in json.load(open(r"D:\\代码\\phone-remote\\_prebuild_intent_definition.json", encoding="utf-8"))["intentList"]]
print("total ids", len(ids))
open(r"D:\\代码\\phone-remote\\_ids.txt", "w", encoding="utf-8").write("\n".join(ids))
SERIAL = "ASALE3741B000022"
res = {}
for i, iid in enumerate(ids):
    q = "content query --uri content://com.transsion.tcs.channel.provider/atomicCheckIntentId/" + iid
    out = subprocess.run(["adb", "-s", SERIAL, "shell", q], capture_output=True, text=True, timeout=30).stdout
    v = -1
    if "result=1" in out:
        v = 1
    elif "result=0" in out:
        v = 0
    res[iid] = v
present = [k for k, v in res.items() if v == 1]
absent = [k for k, v in res.items() if v == 0]
unknown = [k for k, v in res.items() if v == -1]
print("PRESENT", len(present))
print("ABSENT", len(absent))
print("UNKNOWN", len(unknown))
for k in absent:
    print("  MISSING:", k)
for k in unknown[:10]:
    print("  UNPARSED:", k)
