import os
import tempfile
import unittest

from app import create_app
from src.db import get_db, set_setting


class HomepagePurchaseLinkTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "homepage-purchase-test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _configure_purchase_link(self, enabled, url):
        with self.app.app_context():
            set_setting("purchase_link_enabled", "1" if enabled else "0")
            set_setting("purchase_link_url", url)
            get_db().commit()

    def test_enabled_purchase_link_is_visible_on_desktop_and_mobile(self):
        purchase_url = "https://shop.example.com/buy?plan=basic"
        self._configure_purchase_link(True, purchase_url)

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertEqual(html.count(purchase_url), 2)
        self.assertEqual(html.count(">购买卡密</span>"), 2)
        self.assertEqual(
            html.count('href="' + purchase_url + '" target="_blank" rel="noopener noreferrer"'),
            2,
        )

    def test_disabled_purchase_link_is_hidden(self):
        self._configure_purchase_link(False, "https://shop.example.com/buy")

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("购买卡密", response.get_data(as_text=True))

    def test_invalid_purchase_link_is_hidden(self):
        self._configure_purchase_link(True, "javascript:alert(1)")

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("购买卡密", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
