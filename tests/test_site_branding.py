import json
import os
import tempfile
import unittest

from app import create_app
from src.db import get_db, set_setting
from src.web.views import DEFAULT_HOMEPAGE_CONFIG


class SiteBrandingTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "site-branding-test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
        })
        with self.app.app_context():
            config = json.loads(json.dumps(DEFAULT_HOMEPAGE_CONFIG))
            config["site"]["brand_text"] = "示例媒体平台"
            config["site"]["logo_url"] = "/static/test-brand-logo.png"
            set_setting("homepage_content_config", json.dumps(config, ensure_ascii=False))
            get_db().commit()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_login_page_uses_shared_brand_name_and_logo(self):
        response = self.app.test_client().get("/auth/login")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("示例媒体平台 控制台", html)
        self.assertIn('/static/test-brand-logo.png', html)
        self.assertNotIn(">Media Parser</span>", html)


if __name__ == "__main__":
    unittest.main()
