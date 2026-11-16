import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
s = open("_dom_train.html", encoding="utf-8", errors="replace").read()
print("dom len:", len(s))
pat = re.compile(
    r'catnav-thumb has-art" title="([^"]+)" aria-label="[^"]*"><img src="([^"]+)"'
)
rows = pat.findall(s)
print("thumbnails with art:", len(rows))
for title, src in rows:
    print(f"  {title}  ->  {src}")
print()
print("disabled thumbs (no art):")
for m in re.finditer(
    r'catnav-thumb"[^>]*title="([^"]+)"[^>]*disabled', s
):
    print("  ", m.group(1))
