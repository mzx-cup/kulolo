
import re
log = open(r"D:\代码\phone-remote\_worship_logs\tacs_cleared.log", encoding="utf-8").read()
lines = log.splitlines()
# 找 newerTpkList 完整行
for l in lines:
    if "newerTpkList=" in l:
        ids = re.findall(r"serviceId=(\d+)", l)
        print("newerTpkList 行长度:", len(l), "serviceId 数:", len(ids))
        print("HAS_18808:", "18808" in ids or "serviceId=18808" in l)
        print("前 10:", ids[:10])
        print("含 worship:", [x for x in l.split(",") if "worship" in x.lower()][:5])
        print("---")
print("=== assets 重建/回填相关 ===")
for l in lines:
    if any(k in l for k in ["updateTpkDownloadInfoFromAssets", "updateWidgetServiceFromAssets", "done assetsTpkVersion", "newList.size", "SP_KEY"]):
        print(l[:260])
