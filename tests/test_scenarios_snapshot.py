"""Lock the complete public scenario catalog while its data is split by group."""
from __future__ import annotations

import unittest

from app.runtime.registry import SCENARIOS
from tests.registry_snapshot import SCHEMA, first_mismatch, load_snapshot, snapshot_payload


class ScenarioCatalogSnapshotTest(unittest.TestCase):
    def test_complete_catalog_matches_reviewed_snapshot(self):
        expected = load_snapshot()
        actual = snapshot_payload(SCENARIOS)
        self.assertEqual(expected["schema"], SCHEMA)
        self.assertEqual(expected["scenario_count"], len(SCENARIOS))
        mismatch = first_mismatch(expected, actual)
        if mismatch or expected["sha256"] != actual["sha256"]:
            self.fail(mismatch or f"catalog sha256 {actual['sha256']} != {expected['sha256']}; "
                      "review the catalog diff before intentionally refreshing the snapshot")

    def test_ids_are_nonempty_unique_strings(self):
        ids = [item.get("id") for item in SCENARIOS]
        self.assertEqual(len(ids), len(set(ids)), "duplicate scenario ids")
        self.assertTrue(all(isinstance(sid, str) and sid for sid in ids))

    def test_snapshot_payload_has_no_memory_addresses(self):
        import json
        raw = json.dumps(snapshot_payload(SCENARIOS), ensure_ascii=False)
        self.assertNotIn(" at 0x", raw)


if __name__ == "__main__":
    unittest.main()
