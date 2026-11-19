import zipfile, re
z = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
data = z.read("classes.dex")
# class descriptors mentioning Definition
descs = set(re.findall(rb"L[a-z][a-zA-Z0-9_/$]*Definition[a-zA-Z0-9_/$]*;", data))
for d in sorted(descs):
    print(d.decode("latin1"))
print("---- strings with valid/filter/window near intent ----")
strs = set(re.findall(rb"[\x20-\x7e]{4,}", data))
for s in sorted(strs):
    t = s.decode("latin1")
    tl = t.lower()
    if ("intentdefinition" in tl.replace(" ","")) or ("validstart" in tl) or ("validend" in tl) or ("validtime" in tl) or ("expiretime" in tl) or ("filtertype" in tl):
        print(t)
