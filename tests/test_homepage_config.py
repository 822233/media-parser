import unittest
from unittest.mock import patch

from src.web.views import DEFAULT_HOMEPAGE_CONFIG, get_homepage_config, normalize_homepage_config


class HomepageConfigTest(unittest.TestCase):
    def test_default_config_contains_sections_and_editable_content(self):
        with patch("src.web.views.setting", return_value=""):
            config = get_homepage_config()
        self.assertEqual(config["order"], DEFAULT_HOMEPAGE_CONFIG["order"])
        self.assertEqual(set(config["blocks"]), set(DEFAULT_HOMEPAGE_CONFIG["blocks"]))
        self.assertTrue(config["site"]["hero_title"])
        self.assertEqual(len(config["faq_items"]), 5)

    def test_invalid_saved_json_falls_back_to_defaults(self):
        with patch("src.web.views.setting", return_value="{broken"):
            self.assertEqual(get_homepage_config(), DEFAULT_HOMEPAGE_CONFIG)

    def test_custom_blocks_and_order_are_preserved_with_footer_last(self):
        config = normalize_homepage_config({
            "order": ["footer", "custom_one", "hero"],
            "blocks": {"hero": {"enabled": False, "title": "A" * 300},
                       "custom_one": {"custom": True, "title": "自定义", "description": "正文"}},
        })
        self.assertEqual(config["order"][-1], "footer")
        self.assertIn("custom_one", config["order"])
        self.assertFalse(config["blocks"]["hero"]["enabled"])
        self.assertEqual(len(config["blocks"]["hero"]["title"]), 200)

    def test_site_text_links_logo_features_and_faq_are_normalized(self):
        config = normalize_homepage_config({
            "blocks": {},
            "site": {"hero_title": "自定义标题", "hero_primary_url": "javascript:alert(1)",
                     "logo_url": "https://cdn.example.com/logo.png"},
            "features": [{"title": "能力", "description": "介绍"}],
            "faq_items": [{"question": "问题", "answer": "回答"}],
        })
        self.assertEqual(config["site"]["hero_title"], "自定义标题")
        self.assertEqual(config["site"]["hero_primary_url"], "")
        self.assertEqual(config["site"]["logo_url"], "https://cdn.example.com/logo.png")
        self.assertEqual(config["features"][0]["title"], "能力")
        self.assertEqual(config["faq_items"][0]["question"], "问题")

    def test_too_many_blocks_and_malformed_ports_are_rejected(self):
        blocks = {"custom_" + str(i): {"custom": True} for i in range(30)}
        with self.assertRaises(ValueError):
            normalize_homepage_config({"blocks": blocks})
        config = normalize_homepage_config({
            "blocks": {},
            "site": {"hero_primary_url": "https://example.com:invalid/path"},
        })
        self.assertEqual(config["site"]["hero_primary_url"], "")

    def test_unsafe_logo_and_protocol_relative_urls_are_rejected(self):
        config = normalize_homepage_config({"blocks": {}, "site": {
            "logo_url": "javascript:alert(1)", "docs_login_url": "//evil.example"}})
        self.assertEqual(config["site"]["logo_url"], "")
        self.assertEqual(config["site"]["docs_login_url"], "")


if __name__ == "__main__":
    unittest.main()
