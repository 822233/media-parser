import unittest
from unittest.mock import MagicMock, patch

from src.parsers.x_parser import XParser, _is_proxy_transport_error
from utils.web_fetcher import UrlParser


class XParserTest(unittest.TestCase):
    def test_recognizes_x_and_twitter_domains(self):
        self.assertEqual(UrlParser.get_platform("https://x.com/user/status/1234567890"), "X")
        self.assertEqual(UrlParser.get_platform("https://www.twitter.com/user/status/1234567890"), "X")
        self.assertEqual(UrlParser.extract_video_address("https://x.com/user/status/1234567890?s=20"), "https://x.com/user/status/1234567890")

    @patch("yt_dlp.YoutubeDL")
    def test_extracts_highest_quality_progressive_mp4(self, youtube_dl):
        downloader = MagicMock()
        youtube_dl.return_value.__enter__.return_value = downloader
        downloader.extract_info.return_value = {
            "id": "1234567890",
            "title": "X 视频标题",
            "description": "视频正文",
            "thumbnail": "https://pbs.twimg.com/media/cover.jpg",
            "uploader": "测试作者",
            "uploader_id": "tester",
            "formats": [
                {"url": "https://video.twimg.com/low.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "aac", "height": 360, "width": 640, "tbr": 500},
                {"url": "https://video.twimg.com/high.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "aac", "height": 1080, "width": 1920, "tbr": 2500},
                {"url": "https://video.twimg.com/audio.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac", "height": None},
                {"url": "https://video.twimg.com/video-only.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "none", "height": 2160},
            ],
        }

        parser = XParser("https://x.com/tester/status/1234567890")

        self.assertEqual(parser.get_real_video_url(), "https://video.twimg.com/high.mp4")
        self.assertEqual(parser.get_title_content(), "X 视频标题")
        self.assertEqual(parser.get_description(), "视频正文")
        self.assertEqual(parser.get_cover_photo_url(), "https://pbs.twimg.com/media/cover.jpg")
        self.assertEqual(parser.get_author_info()["author_id"], "tester")
        youtube_dl.assert_called_once()
        downloader.extract_info.assert_called_once_with(
            "https://x.com/tester/status/1234567890", download=False
        )

    @patch("yt_dlp.YoutubeDL")
    @patch("src.parsers.x_parser.get_platform_cookie", return_value="auth_token=test-token; ct0=test-csrf;")
    def test_passes_optional_cookie_to_ytdlp(self, get_cookie, youtube_dl):
        downloader = MagicMock()
        youtube_dl.return_value.__enter__.return_value = downloader
        downloader.extract_info.return_value = {"title": "登录可见帖子"}

        XParser("https://x.com/tester/status/1234567890")

        options = youtube_dl.call_args.args[0]
        self.assertEqual(
            options["http_headers"]["Cookie"],
            "auth_token=test-token; ct0=test-csrf;",
        )
        get_cookie.assert_called_once_with("x")

    @patch("yt_dlp.YoutubeDL")
    @patch("src.parsers.x_parser.get_platform_cookie", return_value="auth_token=test-token; ct0=test-csrf;")
    def test_twitter_domain_uses_x_domain_for_cookie_scope(self, get_cookie, youtube_dl):
        downloader = MagicMock()
        youtube_dl.return_value.__enter__.return_value = downloader
        downloader.extract_info.return_value = {"title": "登录可见帖子"}

        XParser("https://www.twitter.com/tester/status/1234567890/video/2")

        downloader.extract_info.assert_called_once_with(
            "https://x.com/tester/status/1234567890/video/2", download=False
        )
        get_cookie.assert_called_once_with("x")

    @patch("yt_dlp.YoutubeDL")
    def test_supports_twitter_domain_and_direct_video_fallback(self, youtube_dl):
        downloader = MagicMock()
        youtube_dl.return_value.__enter__.return_value = downloader
        downloader.extract_info.return_value = {
            "url": "https://video.twimg.com/ext_tw_video/123/pu/vid/avc1/720x1280/a.mp4",
            "ext": "mp4",
            "vcodec": "h264",
            "acodec": "aac",
        }

        parser = XParser("https://twitter.com/tester/status/1234567890")
        self.assertEqual(
            parser.get_real_video_url(),
            "https://video.twimg.com/ext_tw_video/123/pu/vid/avc1/720x1280/a.mp4",
        )

    @patch("yt_dlp.YoutubeDL")
    def test_returns_no_video_when_extraction_fails(self, youtube_dl):
        youtube_dl.side_effect = RuntimeError("platform unavailable")
        parser = XParser("https://x.com/tester/status/1234567890")
        self.assertIsNone(parser.get_real_video_url())
        self.assertIsNone(parser.get_cover_photo_url())

    def test_direct_video_only_url_is_rejected(self):
        parser = XParser.__new__(XParser)
        parser.data = {
            "url": "https://video.twimg.com/video-only.mp4",
            "ext": "mp4",
            "vcodec": "h264",
            "acodec": "none",
        }
        self.assertIsNone(parser.get_real_video_url())

    def test_proxy_error_classification_does_not_mark_extractor_errors(self):
        self.assertFalse(_is_proxy_transport_error(RuntimeError("tweet unavailable")))

        ProxyError = type("ProxyError", (Exception,), {})
        self.assertTrue(_is_proxy_transport_error(ProxyError("proxy unavailable")))

        wrapped = RuntimeError("yt-dlp extraction failed")
        wrapped.__cause__ = ProxyError("proxy unavailable")
        self.assertTrue(_is_proxy_transport_error(wrapped))

    def test_format_sorting_ignores_audio_only_and_video_only_formats(self):
        formats = XParser._formats({
            "formats": [
                {"url": "https://video.twimg.com/a.mp4", "ext": "mp4", "vcodec": "none", "acodec": "aac"},
                {"url": "https://video.twimg.com/b.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "none"},
                {"url": "https://video.twimg.com/c.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "aac", "height": 720},
            ]
        })
        self.assertEqual([item["url"] for item in formats], ["https://video.twimg.com/c.mp4"])


if __name__ == "__main__":
    unittest.main()
