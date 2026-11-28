import os
import tempfile
import unittest

from app import create_app
from src.parser_factory import ParserFactory
from src.utils.platform_display import get_supported_platforms_display, platform_display_info


class HomepageSupportedPlatformsTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "homepage-platforms-test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
        })

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_homepage_lists_all_registered_platforms(self):
        response = self.app.test_client().get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        platforms = get_supported_platforms_display()

        self.assertTrue(platforms)
        self.assertIn('id="supported-platform-list"', html)
        self.assertIn(f"覆盖 {len(platforms)} 个内容平台", html)
        for platform in platforms:
            self.assertIn(f">{platform['name']}</span>", html)
            self.assertIn(platform['name'], html)

    def test_brand_logo_and_fallback_data(self):
        xiaohongshu = platform_display_info("小红书")
        self.assertIn("xiaohongshu", xiaohongshu["logo_url"])
        self.assertEqual(xiaohongshu["monogram"], "小红书")
        unknown = platform_display_info("测试平台")
        self.assertEqual(unknown["logo_url"], "")
        self.assertEqual(unknown["monogram"], "测试")


if __name__ == "__main__":
    unittest.main()
