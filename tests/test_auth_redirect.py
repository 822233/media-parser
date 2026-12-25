import unittest

from flask import Flask

from src.auth import _safe_local_redirect


class SafeLocalRedirectTest(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)

    def test_rejects_external_and_malformed_targets(self):
        fallback = "/portal/dashboard"
        targets = [
            "https://evil.example/path",
            "//evil.example/path",
            r"/\\evil.example/path",
            r"\\evil.example/path",
            "javascript:alert(1)",
            "portal/dashboard",
            "",
        ]
        with self.app.test_request_context("/", base_url="https://example.test"):
            for target in targets:
                with self.subTest(target=target):
                    self.assertEqual(_safe_local_redirect(target, fallback), fallback)

    def test_accepts_local_path_and_same_origin_absolute_url(self):
        fallback = "/portal/dashboard"
        with self.app.test_request_context("/", base_url="https://example.test"):
            self.assertEqual(_safe_local_redirect("/portal/online-parse?x=1", fallback),
                             "/portal/online-parse?x=1")
            self.assertEqual(_safe_local_redirect("https://example.test/account?tab=keys", fallback),
                             "/account?tab=keys")

    def test_rejects_different_host_and_scheme_even_if_path_is_local(self):
        fallback = "/portal/dashboard"
        with self.app.test_request_context("/", base_url="https://example.test"):
            self.assertEqual(_safe_local_redirect("http://example.test.evil/path", fallback), fallback)
            self.assertEqual(_safe_local_redirect("ftp://example.test/path", fallback), fallback)


if __name__ == "__main__":
    unittest.main()
