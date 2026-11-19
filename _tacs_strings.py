import zipfile, re
z = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
dexnames = [n for n in z.namelist() if n.endswith(".dex")]
print("dex files:", dexnames)
needle = b"filter by intentDefinition"
for n in dexnames:
    data = z.read(n)
    i = data.find(needle)
    if i == -1:
        continue
    print("== found in", n, "at", i)
    # dump nearby printable strings (UTF-8 MUTF-8 rough)
    window = data[max(0, i-3000):i+3000]
    strs = re.findall(rb"[\x20-\x7e]{6,}", window)
    for s in strs:
        print("   ", s.decode("latin1"))
