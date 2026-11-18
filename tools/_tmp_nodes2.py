import re
import sys

x = open(sys.argv[1], encoding="utf-8", errors="replace").read()
for m in re.finditer(r"<node[^>]*>", x):
    s = m.group(0)
    b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', s)
    if not b:
        continue
    y1, y2 = int(b.group(2)), int(b.group(4))
    x1, x2 = int(b.group(1)), int(b.group(3))
    if y1 >= 150 and y2 <= 800 and x1 >= 480:
        cls = re.search(r'class="([^"]+)"', s)
        txt = re.search(r'text="([^"]*)"', s)
        rid = re.search(r'resource-id="([^"]*)"', s)
        clsn = cls.group(1).split(".")[-1] if cls else "?"
        t = txt.group(1)[:24] if txt else ""
        i = rid.group(1).split("/")[-1] if rid else ""
        print(clsn, b.group(0), "text=", t, "id=", i)
