"""Search a dex's string pool for regex patterns and dump nearby strings."""
import re
import sys
import zipfile

APK = sys.argv[1]
NEEDLE = sys.argv[2]
LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else 60

z = zipfile.ZipFile(APK)
rx = re.compile(NEEDLE)
for n in sorted(z.namelist()):
    if not n.endswith(".dex"):
        continue
    data = z.read(n)
    # MUTF-8 string pool: scan for printable ascii/utf8 runs
    found = []
    for m in re.finditer(rb"[\x20-\x7e\xc0-\xf4][\x20-\x7e\x80-\xbf]{5,120}", data):
        try:
            s = m.group(0).decode("utf-8")
        except Exception:
            continue
        if rx.search(s):
            found.append(s)
    if found:
        seen = []
        for s in found:
            if s not in seen:
                seen.append(s)
        print(f"== {n} ({len(found)} hits)")
        for s in seen[:LIMIT]:
            print("  ", s)
