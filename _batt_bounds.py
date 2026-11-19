import subprocess, re
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"

def sh(*cmd, timeout=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*cmd], capture_output=True, timeout=timeout)
    return (p.stdout or b"").decode("utf-8","replace")

xml = sh("cat","/sdcard/ui.xml")
# 每个 node: text/desc/bounds
nodes = re.findall(r'<node[^>]*?text="([^"]*)"[^>]*?content-desc="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"[^>]*?/>', xml)
# 也匹配属性顺序不同
if not nodes:
    for m in re.finditer(r'<node\b[^>]*?/?>', xml):
        s = m.group(0)
        t = re.search(r'text="([^"]*)"', s)
        d = re.search(r'content-desc="([^"]*)"', s)
        b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', s)
        rid = re.search(r'resource-id="([^"]*)"', s)
        cls = re.search(r'class="([^"]*)"', s)
        if b:
            nodes.append(((t.group(1) if t else ""), (d.group(1) if d else ""), b.group(1),b.group(2),b.group(3),b.group(4), (rid.group(1) if rid else ""), (cls.group(1) if cls else "")))

print(f"共 {len(nodes)} 个可见节点\n")
KEY = re.compile(r"battery|saver|est\.?|time remaining|省电|电量|24|38|min|h ", re.I)
for nd in nodes:
    if len(nd) == 8:
        t,d,x1,y1,x2,y2,rid,cls = nd
    else:
        t,d,x1,y1,x2,y2 = nd; rid=cls=""
    label = t or d
    if label and KEY.search(label):
        print(f"  [{x1},{y1}][{x2},{y2}]  text='{t}' desc='{d}' rid='{rid}' cls='{cls}'")
