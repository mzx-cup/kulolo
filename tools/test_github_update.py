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

    def test_transient_failure_is_retried(self):
        payload = b"good"
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request",
                    side_effect=[ConnectionResetError("reset"), Reply(payload)]) as request:
                self.assertEqual(github_update._download(asset, directory).read_bytes(), payload)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(sorted(p.name for p in directory.iterdir()), [asset["name"]])

    def test_truncated_response_is_retried(self):
        payload = b"good"
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request",
                    side_effect=[Reply(b"go"), Reply(payload)]) as request:
                self.assertEqual(github_update._download(asset, directory).read_bytes(), payload)
            self.assertEqual(request.call_count, 2)

    def test_gives_up_after_last_attempt(self):
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": 4, "digest": "sha256:" + hashlib.sha256(b"good").hexdigest()}
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request", side_effect=ConnectionResetError("reset")) as request:
                with self.assertRaisesRegex(ValueError, "试了 3 次"):
                    github_update._download(asset, directory)
            self.assertEqual(request.call_count, github_update.DOWNLOAD_ATTEMPTS)
            self.assertEqual(list(directory.iterdir()), [])

    def test_http_404_is_not_retried(self):
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": 4, "digest": "sha256:" + hashlib.sha256(b"good").hexdigest()}
        missing = HTTPError(asset["browser_download_url"], 404, "Not Found", None, None)
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request", side_effect=missing) as request:
                with self.assertRaises(HTTPError):
                    github_update._download(asset, directory)
            self.assertEqual(request.call_count, 1)

    def test_http_500_is_retried(self):
        payload = b"good"
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
        broken = HTTPError(asset["browser_download_url"], 503, "Unavailable", None, None)
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request", side_effect=[broken, Reply(payload)]) as request:
                self.assertEqual(github_update._download(asset, directory).read_bytes(), payload)
            self.assertEqual(request.call_count, 2)

    def test_bad_digest_is_not_retried(self):
        asset = {"name": "phone-remote-setup-v1.7.4.exe", "browser_download_url": "https://example.invalid/setup",
                 "size": 4, "digest": "sha256:" + hashlib.sha256(b"good").hexdigest()}
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request", return_value=Reply(b"bad!")) as request:
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    github_update._download(asset, directory)
            self.assertEqual(request.call_count, 1)

    def test_local_file_is_not_retried(self):
        payload = b"shared"
        with tempfile.TemporaryDirectory(dir=".dsh-tmp") as folder:
            directory = Path(folder)
            source = directory / "source.exe"
            source.write_bytes(payload)
            asset = {"name": "setup.exe", "browser_download_url": str(source),
                     "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
            with patch.object(github_update, "DOWNLOAD_RETRY_DELAY", 0), patch.object(
                    github_update, "_request", side_effect=AssertionError("must not fetch")) as request:
                self.assertEqual(github_update._download(asset, directory).read_bytes(), payload)
            request.assert_not_called()
