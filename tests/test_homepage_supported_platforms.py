import os
import tempfile
import unittest

from app import create_app
from src.parser_factory import ParserFactory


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
        platforms = ParserFactory.get_supported_platforms()

        self.assertTrue(platforms)
        self.assertIn('id="supported-platform-list"', html)
        self.assertIn(f"覆盖 {len(platforms)} 个内容平台", html)
        for platform in platforms:
            self.assertIn(f">{platform}</span>", html)


if __name__ == "__main__":
    unittest.main()
