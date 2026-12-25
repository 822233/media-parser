import unittest

from app import app


class PortalOnlineParseAccessTest(unittest.TestCase):
    def setUp(self):
        app.testing = True
        self.client = app.test_client()

    def test_online_parse_page_requires_login(self):
        response = self.client.get("/console/parse")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/auth/login", response.headers.get("Location", ""))

    def test_online_parse_submit_requires_login(self):
        response = self.client.post("/console/parse", data={"text": "https://example.com"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/auth/login", response.headers.get("Location", ""))


if __name__ == "__main__":
    unittest.main()
