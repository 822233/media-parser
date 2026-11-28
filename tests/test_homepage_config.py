import unittest
from unittest.mock import patch

from src.web.views import DEFAULT_HOMEPAGE_CONFIG, get_homepage_config


class HomepageConfigTest(unittest.TestCase):
    def test_default_config_contains_all_builtin_sections(self):
        with patch("src.web.views.setting", return_value=""):
            config = get_homepage_config()
        self.assertEqual(config["order"], DEFAULT_HOMEPAGE_CONFIG["order"])
        self.assertEqual(set(config["blocks"]), set(DEFAULT_HOMEPAGE_CONFIG["blocks"]))

    def test_invalid_saved_json_falls_back_to_defaults(self):
        with patch("src.web.views.setting", return_value="{broken"):
            config = get_homepage_config()
        self.assertEqual(config, DEFAULT_HOMEPAGE_CONFIG)

    def test_custom_blocks_are_retained_and_text_is_bounded(self):
        import json
        saved = {
            "order": ["hero", "custom_one", "footer"],
            "blocks": {
                "hero": {"enabled": False, "title": "A" * 300, "description": "B"},
                "custom_one": {"custom": True, "enabled": True, "title": "自定义区块", "description": "正文"},
            },
        }
        with patch("src.web.views.setting", return_value=json.dumps(saved)):
            config = get_homepage_config()
        self.assertIn("custom_one", config["order"])
        self.assertFalse(config["blocks"]["hero"]["enabled"])
        self.assertEqual(len(config["blocks"]["hero"]["title"]), 200)
        self.assertEqual(config["blocks"]["custom_one"]["description"], "正文")


if __name__ == "__main__":
    unittest.main()
