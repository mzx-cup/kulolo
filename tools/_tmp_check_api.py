import sys
sys.path.insert(0, r"D:\代码\phone-remote")
import card_gallery, json

data = card_gallery.list_all()
print(f"list_all() keys: {list(data.keys())}")
print(f"birthday in list_all: {'birthday' in data}")

data2 = card_gallery.list_all(serial=None)
print(f"list_all(serial=None) keys: {list(data2.keys())}")

# Check what the API handler does
index = card_gallery.load_index()
print(f"\nRaw index keys: {list(index.keys())}")
for key in index:
    if "birthday" in key:
        print(f"  {key}: {json.dumps(index[key], ensure_ascii=False)[:100]}")
