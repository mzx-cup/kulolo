"""Documentation entry-point contracts: a small README, a complete hub, working links."""
from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def local_link_targets(document: Path) -> list[str]:
    targets = []
    for raw in LINK.findall(document.read_text(encoding="utf-8")):
        target = raw.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        targets.append(unquote(target))
    return targets


class DocsMapTests(unittest.TestCase):
    def test_root_readme_stays_a_concise_entry_with_safety_and_commands(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 180, "细节应放 docs/topics，而不是让根 README 再长成单体")
        for required in ("python tools/check.py", "127.0.0.1", "docs/README.md", "web-src/public/cards/", "--no-publish --sign", "PHONE_REMOTE_SIGN_PFX_BASE64"):
            self.assertIn(required, text)

    def test_every_relative_link_in_entry_and_docs_hub_resolves(self):
        for document in (ROOT / "README.md", ROOT / "docs" / "README.md"):
            targets = local_link_targets(document)
            self.assertGreater(len(targets), 5, f"{document.name} should link to its navigation targets")
            for target in targets:
                self.assertTrue((document.parent / target).resolve().is_file(), f"{document.relative_to(ROOT)} -> missing {target}")

    def test_docs_hub_indexes_every_topic_and_historical_report(self):
        hub = ROOT / "docs" / "README.md"
        targets = set(local_link_targets(hub))
        topics = sorted((ROOT / "docs" / "topics").glob("*.md"))
        self.assertGreaterEqual(len(topics), 19)
        for topic in topics:
            self.assertIn(f"topics/{topic.name}", targets, f"docs/README.md 未索引 {topic.name}")
            self.assertTrue(topic.read_text(encoding="utf-8").startswith("# "), topic.name)
        for historical in ("multi-device-plan.md", "summary_card_investigation.md", "card_test_report.md", "abnormal-weather-adb-audit.md", "festival_card_repro.md"):
            self.assertTrue((ROOT / "docs" / historical).is_file())
            self.assertIn(historical, targets)


if __name__ == "__main__":
    unittest.main()
