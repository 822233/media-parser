import unittest
from datetime import datetime, timedelta, timezone

from flask import Flask

from src.auth import _safe_local_redirect


class SafeLocalRedirectTest(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-auth-redirect-secret"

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

    def test_inactive_or_missing_user_invalidates_login_session(self):
        from unittest.mock import patch
        from flask import g, session
        from src.auth import load_logged_in_user

        class Result:
            def __init__(self, row):
                self.row = row

            def fetchone(self):
                return self.row

        class FakeDB:
            def __init__(self, row):
                self.row = row

            def execute(self, sql, params):
                return Result(self.row)

        for row in ({"active": 0}, None):
            with self.subTest(row=row):
                with self.app.test_request_context("/"):
                    session["user_id"] = 123
                    with patch("src.auth.get_db", return_value=FakeDB(row)):
                        load_logged_in_user()
                    self.assertIsNone(g.user)
                    self.assertNotIn("user_id", session)


    def test_api_base_url_ignores_forwarded_headers_without_trust(self):
        from src.auth import api_base_url

        self.app.config["TRUST_PROXY_HEADERS"] = False
        with self.app.test_request_context(
            "/", base_url="http://internal.example:8051",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "attacker.example",
            },
        ):
            self.assertEqual(api_base_url(), "http://internal.example:8051/")

    def test_api_base_url_uses_forwarded_headers_only_when_trusted(self):
        from src.auth import api_base_url

        self.app.config["TRUST_PROXY_HEADERS"] = True
        with self.app.test_request_context(
            "/", base_url="http://internal.example:8051",
            headers={
                "X-Forwarded-Proto": "https, http",
                "X-Forwarded-Host": "public.example, internal.example",
            },
        ):
            self.assertEqual(api_base_url(), "https://public.example/")


class UserExpiryTimezoneTest(unittest.TestCase):
    def test_timezone_offset_is_converted_instead_of_relabelled_as_utc(self):
        from src.auth import user_is_expired

        beijing_tz = timezone(timedelta(hours=8))
        future = (datetime.now(beijing_tz) + timedelta(hours=1)).isoformat(timespec="seconds")
        past = (datetime.now(beijing_tz) - timedelta(hours=1)).isoformat(timespec="seconds")

        self.assertFalse(user_is_expired({"role": "user", "expires_at": future}))
        self.assertTrue(user_is_expired({"role": "user", "expires_at": past}))

    def test_z_suffix_is_accepted_as_utc(self):
        from src.auth import user_is_expired

        future_utc = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
        self.assertFalse(user_is_expired({"role": "user", "expires_at": future_utc}))


if __name__ == "__main__":
    unittest.main()
