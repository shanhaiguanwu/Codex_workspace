"""Proxy selection uses synthetic responses; no external network is contacted."""

import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import core


class DownloadProxyTests(unittest.TestCase):
    def test_wininet_https_proxy_does_not_reuse_http_entry(self):
        value = "http=plain.example:8080;https=secure.example:8443;ftp=files.example:2121"
        self.assertEqual(core._download_proxies("https://example.invalid/file", value),
                         {"https": "http://secure.example:8443"})
        self.assertEqual(core._download_proxies("http://example.invalid/file", value),
                         {"http": "http://plain.example:8080"})
        self.assertEqual(core._download_proxies("https://example.invalid/file", "http=plain.example:8080"), {})

    def test_bare_explicit_and_ipv6_proxy_addresses(self):
        for value, normalized in (
            ("host.example:8080", "http://host.example:8080"),
            ("[2001:db8::1]:8080", "http://[2001:db8::1]:8080"),
            ("http://user:pass@host.example:8080", "http://user:pass@host.example:8080"),
            ("https://host.example:8443", "https://host.example:8443"),
        ):
            with self.subTest(value=value):
                self.assertEqual(core._download_proxies("https://example.invalid/file", value),
                                 {"http": normalized, "https": normalized})

    def test_bad_proxy_fails_with_guidance_before_creating_download_directory(self):
        bad_values = ("", "host:bad", "host:0", "host:65536", "host:", "2001:db8::1:8080",
                      "socks5://host:1080", "https://host:8080/path", "http://", "host name:8080",
                      "http=host:8080;broken", "http=host:8080;https=", "https=a;https=b", "socks=host:1080")
        with tempfile.TemporaryDirectory(prefix="gamefixkit-proxy-download-") as directory:
            dest = Path(directory) / "absent/file.exe"
            for value in bad_values:
                with self.subTest(value=value), \
                     mock.patch.object(core.urllib.request, "build_opener", side_effect=AssertionError("invalid proxy reached network")), \
                     self.assertRaisesRegex(core.DownloadError, "--proxy.*--offline-dir"):
                    core.download("https://example.invalid/file", dest, proxy=value)
                self.assertFalse(dest.parent.exists())

    def test_download_passes_selected_proxy_and_ignores_environment(self):
        payload = b"mock installer"
        for value, expected in ((None, {}), ("https=proxy.example:8443", {"https": "http://proxy.example:8443"})):
            with self.subTest(proxy=value), tempfile.TemporaryDirectory(prefix="gamefixkit-proxy-download-") as directory:
                response = io.BytesIO(payload)
                response.headers = {"Content-Length": str(len(payload))}
                opener = mock.Mock()
                opener.open.return_value = response
                with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://bad.invalid", "HTTPS_PROXY": "http://bad.invalid"}), \
                     mock.patch.object(core.urllib.request, "build_opener", return_value=opener) as build:
                    dest = Path(directory) / "file.exe"
                    core.download("https://example.invalid/file", dest, proxy=value,
                                  expected_sha256=hashlib.sha256(payload).hexdigest())
                    self.assertEqual(build.call_args.args[0].proxies, expected)
                    self.assertEqual(dest.read_bytes(), payload)
                    opener.open.assert_called_once()


if __name__ == "__main__":
    unittest.main()
