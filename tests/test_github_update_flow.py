"""Exercise the staged GitHub update without a network request or installer launch."""
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app.infra.github_update as github_update
import app.infra.updater as updater


class UpdateFlowTest(unittest.TestCase):
    def test_shared_source_and_integrity(self):
        payload = b"shared-drive-installer"
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            setup = root / "phone-remote-setup-v99.0.0.exe"
            setup.write_bytes(payload)
            (root / "phone-remote-update.json").write_text(json.dumps({
                "version": "99.0.0", "sha256": digest, "size": len(payload), "notes": "test",
            }), encoding="utf-8")
            with patch.object(github_update, "SHARED_DIR", root):
                info = github_update.check("share")
                self.assertTrue(info["newer"])
                self.assertEqual(info["channel"], "share")
                _, asset = github_update._shared_release()
                destination = root / "cache"
                destination.mkdir()
                self.assertEqual(github_update._download(asset, destination).read_bytes(), payload)
                setup.write_bytes(b"tampered")
                self.assertFalse(github_update.check("share")["configured"])

    def test_download_prepare_then_restart(self):
        payload = b"fake installer for update flow"
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            host = root / "手机遥控台.exe"
            host.write_bytes(b"old host")
            asset = {"name": "phone-remote-setup-v99.0.0.exe", "size": len(payload),
                     "digest": "sha256:" + digest, "browser_download_url": "https://example.invalid/setup.exe"}
            release = {"tag_name": "v99.0.0"}
            with patch.object(github_update.runtime_paths, "state_dir", return_value=root), \
                 patch.object(github_update, "_desktop", return_value=(12345, host)), \
                 patch.object(github_update, "_release", return_value=(release, asset)), \
                 patch.object(github_update, "_request", side_effect=lambda _url: io.BytesIO(payload)), \
                 patch.object(github_update.subprocess, "Popen") as launch:
                updater._set(state="idle", detail="", bytes_done=0, bytes_total=0)
                self.assertEqual(github_update.reserve(), "")
                github_update.download()
                self.assertEqual(updater.snapshot()["state"], "downloaded")
                launch.assert_not_called()
                github_update.prepare_install()
                self.assertEqual(updater.snapshot()["state"], "ready_to_restart")
                launch.assert_not_called()
                self.assertEqual(github_update.restart(), "")
                self.assertEqual(updater.snapshot()["state"], "restarting")
                launch.assert_called_once()
                plan = json.loads((root / "github-update" / "install.json").read_text(encoding="utf-8"))
                self.assertEqual(plan["sha256"], digest)
                self.assertEqual(plan["version"], "99.0.0")


if __name__ == "__main__":
    unittest.main()
