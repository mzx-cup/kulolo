import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import github_update


class Reply(io.BytesIO):
    def __init__(self, content=b"", url=""):
        super().__init__(content)
        self.url = url

    def geturl(self):
        return self.url


class GitHubUpdateTest(unittest.TestCase):
    def test_beta_can_select_stable_release_without_api(self):
        payload = b"installer"
        base = f"https://github.com/{github_update.REPO}/releases"
        responses = [
            HTTPError(github_update.RELEASE_ENDPOINT, 403, "rate limit", None, None),
            Reply(url=base + "/tag/v1.7.4"),
            Reply(json.dumps({"version": "1.7.4", "size": len(payload),
                              "sha256": hashlib.sha256(payload).hexdigest()}).encode()),
        ]
        with patch("app_version.VERSION", "1.7.3beta"), patch.object(
                github_update, "_request", side_effect=responses):
            info = github_update.check()
        self.assertTrue(info["newer"])
        self.assertEqual(info["latest"], "1.7.4")
        self.assertEqual(info["bytes"], len(payload))

    def test_corrupted_download_cannot_replace_current_installer(self):
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": 4, "digest": "sha256:" + hashlib.sha256(b"good").hexdigest()}
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "_request", return_value=Reply(b"bad!")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    github_update._download(asset, directory)
            self.assertEqual(list(directory.iterdir()), [])
            with patch.object(github_update, "_request", return_value=Reply(b"good")):
                self.assertEqual(github_update._download(asset, directory).read_bytes(), b"good")
