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
            "番茄小说": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/dd/c7/af/ddc7af1b-7744-5b13-b7ca-d9986c9e9a78/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "腾讯元宝": "images/platforms/yuanbao.svg",
            "央视": "images/platforms/cctv.svg",
            "得物": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/a4/98/94/a4989486-4e95-9393-216d-f61fcfd14c63/Placeholder.mill/512x512bb.png",
            "红果短剧": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a3/ae/71/a3ae7189-4183-3563-fe6d-7cf8b0582f09/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "红果漫剧": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a3/ae/71/a3ae7189-4183-3563-fe6d-7cf8b0582f09/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "闲鱼": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/e7/fa/83/e7fa83ba-6d7c-e7a8-a2e5-a576c7635935/AppIcon-0-0-1x_U007epad-0-1-0-sRGB-85-220.png/512x512bb.png",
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
                if path.startswith("https://"):
                    self.assertIn(".", path.split("/")[2])
                    continue
                logo_file = root / path
                self.assertTrue(logo_file.is_file())
                if logo_file.suffix.lower() == ".svg":
                    ET.parse(logo_file)
                elif logo_file.suffix.lower() == ".png":
                    self.assertEqual(logo_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                else:
                    self.fail(f"不支持的图标文件类型：{logo_file}")

    def test_new_platforms_use_real_brand_or_app_store_icons(self):
        expected = {
            "星绘AI": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/d2/78/e6/d278e6cc-c337-60c5-a3aa-233f94f2e6fc/AppIcon-0-0-1x_U007ephone-0-11-0-0-85-220.png/512x512bb.png",
            "好看视频": "https://raw.githubusercontent.com/cherry2401/tai-video/main/public/icon/haokan.png",
            "快影": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/65/c1/05/65c1050c-5dca-8e6b-4874-9e531a24d618/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "梨视频": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6b/b6/fe/6bb6fe1d-c9ae-46f8-65f3-13ee715311e4/AppIcon-0-0-1x_U007emarketing-0-6-0-0-85-220.png/512x512bb.png",
            "绿洲": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/34/5b/b0/345bb010-ff63-1723-9ddb-d3166cbf1e11/AppIcon-0-0-1x_U007emarketing-0-3-0-0-85-220.png/512x512bb.png",
            "美拍": "https://raw.githubusercontent.com/WYQilin/remove-water-mark-mp/master/images/logo-meipai.png",
            "配音秀": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/1f/c0/cd/1fc0cdde-b15d-707b-dea4-e35a37fe76bb/Placeholder.mill/512x512bb.png",
            "松果时刻": "https://www.pineconemoment.com/_next/image?q=75&url=%2F_next%2Fstatic%2Fmedia%2Flogo-icon.7214a9f6.png&w=256",
            "皮皮搞笑": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/51/1d/2a/511d2acb-d927-b4e2-a910-f5983162323d/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "皮皮虾": "https://is1-ssl.mzstatic.com/image/thumb/Purple116/v4/c8/f7/2f/c8f72f74-2e4c-8a19-a4c1-2bc5f287537e/AppIcon-0-0-1x_U007emarketing-0-0-0-6-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
            "全民K歌": "https://is1-ssl.mzstatic.com/image/thumb/Purple126/v4/af/0a/87/af0a8709-c8a6-094a-830c-8cc0842f9a18/AppIcon-0-0-1x_U007emarketing-0-0-0-10-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
            "Soul": "https://is5-ssl.mzstatic.com/image/thumb/Purple112/v4/08/dc/4d/08dc4dd6-e956-7e0a-2009-55922c93fdd7/AppIcon-0-0-1x_U007emarketing-0-0-0-7-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
            "腾讯频道": "https://upload.wikimedia.org/wikipedia/commons/9/91/QQ%E9%A2%91%E9%81%93Logo.svg",
            "微视": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/4f/e3/ab/4fe3ab3b-95ae-6c4f-1a1a-7bfb9738ed3a/AppIcon-0-0-1x_U007emarketing-0-7-0-0-sRGB-85-220.png/512x512bb.png",
            "小云雀AI": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/ac/a8/ce/aca8ceb5-de67-8ef9-6e02-e712b3ae6879/AppIcon-0-0-1x_U007ephone-0-1-85-220.png/512x512bb.png",
            "新片场": "https://play-lh.googleusercontent.com/udQZA7C5CWqe57shGZdjL34Q3QKir4-gvie9pXR1sLC1e5uO9d_9gXTvzipN1KzlP3Ty43GggbKohXnePyCy=w512",
            "央视频": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/68/19/62/68196204-7949-8e89-866b-84f23eeb4210/AppIcon-1x_U007emarketing-0-8-0-0-sRGB-85-220-0.png/512x512bb.png",
        }
        for name, url in expected.items():
            with self.subTest(platform=name):
                self.assertEqual(platform_display_info(name)["logo_path"], url)

    def test_corrected_platforms_use_official_square_app_icons(self):
        expected = {
            "配音秀": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/1f/c0/cd/1fc0cdde-b15d-707b-dea4-e35a37fe76bb/Placeholder.mill/512x512bb.png",
            "番茄小说": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/dd/c7/af/ddc7af1b-7744-5b13-b7ca-d9986c9e9a78/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
            "得物": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/a4/98/94/a4989486-4e95-9393-216d-f61fcfd14c63/Placeholder.mill/512x512bb.png",
            "微视": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/4f/e3/ab/4fe3ab3b-95ae-6c4f-1a1a-7bfb9738ed3a/AppIcon-0-0-1x_U007emarketing-0-7-0-0-sRGB-85-220.png/512x512bb.png",
        }
        for name, url in expected.items():
            with self.subTest(platform=name):
                self.assertEqual(platform_display_info(name)["logo_path"], url)
                self.assertEqual(platform_display_info(name)["logo_variant"], "square")

    def test_kua_ying_uses_verified_app_store_icon(self):
        item = platform_display_info("快影")
        self.assertEqual(item["logo_path"], "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/65/c1/05/65c1050c-5dca-8e6b-4874-9e531a24d618/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png")

    def test_app_store_icons_use_verified_square_or_app_store_assets(self):
        for platform in get_supported_platforms_display():
            path = platform["logo_path"]
            if "mzstatic.com" in path:
                with self.subTest(platform=platform["name"]):
                    self.assertTrue(path.endswith("/512x512bb.png"), path)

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
