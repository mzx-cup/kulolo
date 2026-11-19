# -*- coding: utf-8 -*-
import re
t = open(r"D:\\代码\\phone-remote\\_worship_logs\\atomic_settings_ui.xml", encoding="utf-8-sig").read()
texts = [m for m in re.findall(r'text="([^"]*)"', t) if m.strip()]
descs = [m for m in re.findall(r'content-desc="([^"]*)"', t) if m.strip()]
print("TEXTS:")
for x in dict.fromkeys(texts):
    print("  ", x)
print("DESCS:")
for x in dict.fromkeys(descs):
    print("  ", x)
