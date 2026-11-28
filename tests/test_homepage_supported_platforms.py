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

    def test_major_brands_use_expected_logo_sources(self):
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
            "番茄小说": "images/platforms/platform-remote-01.png",
            "腾讯元宝": "images/platforms/yuanbao.svg",
            "央视": "images/platforms/cctv.svg",
            "得物": "images/platforms/platform-remote-02.jpg",
            "红果短剧": "images/platforms/platform-remote-03.png",
            "红果漫剧": "images/platforms/platform-remote-03.png",
            "闲鱼": "images/platforms/platform-remote-04.png",
        }
        for name, path in expected.items():
            with self.subTest(platform=name):
                info = platform_display_info(name)
                self.assertEqual(info["logo_path"], path)
                if path.startswith("https://"):
                    self.assertIn("mzstatic.com", path)
                else:
                    self.assertTrue((root / path).is_file())

    def test_all_registered_platforms_have_logo_or_explicit_fallback(self):
        platforms = get_supported_platforms_display()
        self.assertGreaterEqual(len(platforms), 50)
        missing = [platform["name"] for platform in platforms if not platform["logo_path"]]
        self.assertEqual(missing, [])
        for platform in platforms:
            if "Placeholder.mill" in platform["logo_path"]:
                self.assertIn("mzstatic.com", platform["logo_path"])

    def test_all_configured_logo_sources_are_valid(self):
        root = Path(__file__).resolve().parents[1] / "static"
        for platform in get_supported_platforms_display():
            path = platform["logo_path"]
            self.assertTrue(path, f"缺少图标映射：{platform['name']}")
            with self.subTest(platform=platform["name"]):
                self.assertTrue(path.startswith("images/platforms/"), path)
                logo_file = root / path
                self.assertTrue(logo_file.is_file())
                if logo_file.suffix.lower() == ".svg":
                    ET.parse(logo_file)
                elif logo_file.suffix.lower() == ".png":
                    self.assertEqual(logo_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                elif logo_file.suffix.lower() in {".jpg", ".jpeg"}:
                    self.assertTrue(logo_file.read_bytes().startswith(b"\xff\xd8\xff"))
                elif logo_file.suffix.lower() == ".webp":
                    self.assertEqual(logo_file.read_bytes()[8:12], b"WEBP")
                else:
                    self.fail(f"不支持的图标文件类型：{logo_file}")

    def test_new_platforms_use_real_brand_or_app_store_icons(self):
        expected = {
            "星绘AI": "images/platforms/platform-remote-05.png",
            "好看视频": "images/platforms/platform-remote-06.png",
            "快影": "images/platforms/platform-remote-07.png",
            "梨视频": "images/platforms/platform-remote-08.png",
            "绿洲": "images/platforms/platform-remote-09.png",
            "美拍": "images/platforms/platform-remote-10.png",
            "配音秀": "images/platforms/platform-remote-11.jpg",
            "松果时刻": "images/platforms/platform-remote-12.png",
            "皮皮搞笑": "images/platforms/platform-remote-13.png",
            "皮皮虾": "images/platforms/platform-remote-14.png",
            "全民K歌": "images/platforms/platform-remote-15.png",
            "Soul": "images/platforms/platform-remote-16.png",
            "腾讯频道": "images/platforms/platform-remote-17.svg",
            "微视": "images/platforms/platform-remote-18.png",
            "小云雀AI": "images/platforms/platform-remote-19.png",
            "新片场": "images/platforms/platform-remote-20.png",
            "央视频": "images/platforms/platform-remote-21.png",
        }
        for name, url in expected.items():
            with self.subTest(platform=name):
                self.assertEqual(platform_display_info(name)["logo_path"], url)

    def test_corrected_platforms_use_official_square_app_icons(self):
        expected = {
            "配音秀": "images/platforms/platform-remote-11.jpg",
            "番茄小说": "images/platforms/platform-remote-01.png",
            "得物": "images/platforms/platform-remote-02.jpg",
            "微视": "images/platforms/platform-remote-18.png",
        }
        for name, url in expected.items():
            with self.subTest(platform=name):
                self.assertEqual(platform_display_info(name)["logo_path"], url)
                self.assertEqual(platform_display_info(name)["logo_variant"], "square")

    def test_kua_ying_uses_verified_app_store_icon(self):
        item = platform_display_info("快影")
        self.assertEqual(item["logo_path"], "images/platforms/platform-remote-07.png")

    def test_app_store_icons_use_verified_square_or_app_store_assets(self):
        for platform in get_supported_platforms_display():
            path = platform["logo_path"]
            if platform["name"] in {"番茄小说", "得物", "红果短剧", "红果漫剧", "闲鱼", "星绘AI", "快影", "梨视频", "绿洲", "配音秀", "皮皮搞笑", "皮皮虾", "全民K歌", "Soul", "微视", "小云雀AI", "央视频"}:
                with self.subTest(platform=platform["name"]):
                    self.assertTrue(path.startswith("images/platforms/"), path)
                    self.assertTrue((Path(__file__).resolve().parents[1] / "static" / path).is_file())

    def test_wide_brand_marks_use_wide_layout(self):
        for name in ("AcFun", "央视"):
            with self.subTest(platform=name):
                self.assertEqual(platform_display_info(name)["logo_variant"], "wide")
        for name in ("小红书", "配音秀", "番茄小说", "得物"):
            self.assertEqual(platform_display_info(name)["logo_variant"], "square")
        homepage = self.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("platform-icon-image-wide", homepage)
        portal_template = (Path(__file__).resolve().parents[1] / "templates/portal/parse.html").read_text(encoding="utf-8")
        icon_component = (Path(__file__).resolve().parents[1] / "templates/components/platform_icon.html").read_text(encoding="utf-8")
        self.assertIn("render_platform_icon(platform)", portal_template)
        self.assertIn("platform.logo_variant == 'wide'", icon_component)

    def test_homepage_and_logged_in_parse_share_platform_icon_component(self):
        root = Path(__file__).resolve().parents[1]
        homepage = (root / "templates/landing.html").read_text(encoding="utf-8")
        portal = (root / "templates/portal/parse.html").read_text(encoding="utf-8")
        component = (root / "templates/components/platform_icon.html").read_text(encoding="utf-8")
        stylesheet = (root / "static/css/platform-icons.css").read_text(encoding="utf-8")

        self.assertIn("render_platform_icon(platform", homepage)
        self.assertIn("render_platform_icon(platform)", portal)
        self.assertIn("platform-icon-box", component)
        self.assertIn("platform-icon-image", component)
        self.assertIn("platform-icon-image-wide", component)
        self.assertIn("platform-monogram", component)
        self.assertIn("object-fit:contain", stylesheet)
        self.assertIn("width:2.875rem;height:2.875rem", stylesheet)
        self.assertIn("width:2.25rem;height:2.25rem", stylesheet)
        self.assertIn("platform-icon-image[hidden]", stylesheet)
        self.assertNotIn("console-platform-icon-", portal)

    def test_unknown_platform_has_safe_text_fallback(self):
        unknown = platform_display_info("测试平台")
        self.assertEqual(unknown["logo_path"], "")
        self.assertEqual(unknown["monogram"], "测试")


if __name__ == "__main__":
    unittest.main()
