import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from app import create_app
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
        self.assertIn('class="hero-copy-sticky"', html)
        self.assertIn("top:calc(50% + 2rem)", html)
        self.assertIn("transform:translateY(-50%)", html)
        self.assertIn(f"支持 {len(platforms)} 个内容平台", html)
        for platform in platforms:
            self.assertIn(platform["name"], html)

    def test_major_brands_use_their_own_local_logos(self):
        root = Path(__file__).resolve().parents[1] / "static"
        expected = {
            "小红书": "images/platforms/xiaohongshu.svg",
            "抖音": "images/platforms/douyin.svg",
            "QQ音乐": "images/platforms/qq-music.svg",
            "网易云音乐": "images/platforms/netease-cloud-music.svg",
            "AcFun": "images/platforms/acfun.svg",
            "酷狗音乐": "images/platforms/kugou-music.svg",
            "汽水音乐": "images/platforms/qishui-music.svg",
            "最右": "images/platforms/zuiyou.svg",
            "拼多多": "images/platforms/pinduoduo.svg",
            "番茄小说": "images/platforms/fanqie-novel.svg",
            "腾讯元宝": "images/platforms/yuanbao.svg",
            "央视": "images/platforms/cctv.svg",
            "得物": "images/platforms/dewu.svg",
            "红果短剧": "images/platforms/hongguo.svg",
            "红果漫剧": "images/platforms/hongguo.svg",
            "闲鱼": "images/platforms/xianyu.svg",
        }
        for name, path in expected.items():
            with self.subTest(platform=name):
                info = platform_display_info(name)
                self.assertEqual(info["logo_path"], path)
                self.assertTrue((root / path).is_file())

    def test_all_registered_platforms_have_local_logos(self):
        platforms = get_supported_platforms_display()
        self.assertEqual(len(platforms), 50)
        for platform in platforms:
            with self.subTest(platform=platform["name"]):
                self.assertTrue(platform["logo_path"], f"缺少图标映射：{platform['name']}")

    def test_all_configured_local_logos_exist(self):
        root = Path(__file__).resolve().parents[1] / "static"
        for platform in get_supported_platforms_display():
            self.assertTrue(platform["logo_path"], f"缺少图标映射：{platform['name']}")
            with self.subTest(platform=platform["name"]):
                logo_file = root / platform["logo_path"]
                self.assertTrue(logo_file.is_file())
                ET.parse(logo_file)

    def test_unknown_platform_has_safe_text_fallback(self):
        unknown = platform_display_info("测试平台")
        self.assertEqual(unknown["logo_path"], "")
        self.assertEqual(unknown["monogram"], "测试")


if __name__ == "__main__":
    unittest.main()
