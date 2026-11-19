import sys
sys.path.insert(0, r"D:\代码\phone-remote")
import card_gallery
import runtime_paths

print(f"State dir: {runtime_paths.state_dir()}")
print(f"Index path: {card_gallery._index_path()}")
print(f"Index exists: {card_gallery._index_path().exists()}")

# Try to load index
index = card_gallery.load_index()
print(f"Index keys: {list(index.keys())}")

# Try to record a test entry
entry = card_gallery.record(
    "test_scenario",
    title="Test",
    png=b"\x89PNG\r\n\x1a\n",
    text="test",
    keyword="test",
    where="test",
    serial="12345"
)
print(f"Record result: {entry}")
print(f"Index exists after: {card_gallery._index_path().exists()}")
