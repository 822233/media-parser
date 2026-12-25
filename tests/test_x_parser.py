import unittest
from unittest.mock import MagicMock, patch

from src.parsers.x_parser import XParser, _is_proxy_transport_error
from utils.web_fetcher import UrlParser
from src.utils.x_public_api import fetch_fx_twitter, fetch_x_syndication


class XParserTest(unittest.TestCase):
    def setUp(self):
        # 原有 yt-dlp 行为测试不访问外网；公开接口由独立 Mock 测试覆盖。
        for method in ("_fetch_syndication_data", "_fetch_public_data"):
            patcher = patch.object(XParser, method, return_value=None)
            patcher.start()
            self.addCleanup(patcher.stop)


    def test_syndication_selects_requested_media_and_all_mp4_quality_levels(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "id_str": "1234567890",
            "text": "官方接口正文",
            "user": {"name": "官方测试作者", "screen_name": "tester", "id_str": "42"},
            "mediaDetails": [
                {"type": "photo", "media_url_https": "https://pbs.twimg.com/photo.jpg"},
                {
                    "type": "video",
                    "media_url_https": "https://pbs.twimg.com/video-cover.jpg",
                    "video_info": {"variants": [
                        {"content_type": "application/x-mpegURL", "url": "https://video.twimg.com/playlist.m3u8"},
                        {"content_type": "video/mp4", "url": "https://video.twimg.com/vid/640x360/low.mp4", "bitrate": 500000},
                        {"content_type": "video/mp4", "url": "https://video.twimg.com/vid/1920x1080/high.mp4", "bitrate": 5000000},
                        {"content_type": "video/mp4", "url": "https://video.twimg.com/vid/3840x2160/4k.mp4", "bitrate": 25000000},
                    ]},
                },
            ],
        }
        session.get.return_value = response

        data = fetch_x_syndication(
            session, "https://x.com/tester/status/1234567890/video/2?source=share"
        )

        self.assertEqual(data["title"], "官方接口正文")
        self.assertEqual(data["uploader"], "官方测试作者")
        self.assertEqual(data["thumbnail"], "https://pbs.twimg.com/video-cover.jpg")
        self.assertEqual([item["height"] for item in XParser._formats(data)], [2160, 1080, 360])
        self.assertEqual(XParser._formats(data)[0]["url"], "https://video.twimg.com/vid/3840x2160/4k.mp4")
        self.assertEqual(session.get.call_args.args[0], "https://cdn.syndication.twimg.com/tweet-result")
        self.assertEqual(session.get.call_args.kwargs["params"]["id"], "1234567890")
        self.assertNotIn("Cookie", session.get.call_args.kwargs["headers"])
        response.close.assert_called_once()

    def test_syndication_default_skips_photo_and_uses_first_video(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "id_str": "1234567890",
            "mediaDetails": [
                {"type": "photo"},
                {"type": "video", "video_info": {"variants": [
                    {"content_type": "video/mp4", "url": "https://video.twimg.com/vid/720x1280/portrait.mp4", "bitrate": 900000}
                ]}},
            ],
        }
        session.get.return_value = response

        data = fetch_x_syndication(session, "https://x.com/tester/status/1234567890")

        self.assertEqual(data["formats"][0]["height"], 1280)
        self.assertEqual(data["formats"][0]["width"], 720)

    def test_syndication_rejects_missing_or_non_video_media_position(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "id_str": "1234567890",
            "mediaDetails": [{"type": "photo"}],
        }
        session.get.return_value = response

        self.assertIsNone(fetch_x_syndication(session, "https://x.com/tester/status/1234567890/video/2"))
        self.assertIsNone(fetch_x_syndication(session, "https://x.com/tester/status/1234567890/video/1"))

    def test_parser_prefers_syndication_before_fxtwitter_and_ytdlp(self):
        syndication_data = {
            "title": "官方接口标题",
            "formats": [{
                "url": "https://video.twimg.com/vid/1920x1080/syndication.mp4",
                "ext": "mp4", "vcodec": "h264", "acodec": "aac",
                "height": 1080, "width": 1920, "tbr": 5000,
            }],
        }
        with patch.object(XParser, "_fetch_syndication_data", return_value=syndication_data):
            with patch.object(XParser, "_fetch_public_data") as fx_api:
                with patch("yt_dlp.YoutubeDL") as youtube_dl:
                    parser = XParser("https://x.com/tester/status/1234567890")
        self.assertEqual(parser.get_title_content(), "官方接口标题")
        self.assertIn("syndication.mp4", parser.get_real_video_url())
        fx_api.assert_not_called()
        youtube_dl.assert_not_called()

    def test_fx_twitter_selects_requested_media_and_all_quality_levels(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "code": 200,
            "tweet": {
                "id": "1234567890",
                "text": "公开帖子正文",
                "author": {
                    "name": "测试作者",
                    "screen_name": "tester",
                    "id": "42",
                    "avatar_url": "https://pbs.twimg.com/profile.jpg",
                },
                "media": {"all": [
                    {"type": "video", "thumbnail_url": "https://pbs.twimg.com/first.jpg",
                     "formats": [{"container": "mp4", "url": "https://video.twimg.com/vid/640x360/first.mp4", "bitrate": 500000}]},
                    {"type": "video", "thumbnail_url": "https://pbs.twimg.com/second.jpg",
                     "formats": [
                         {"container": "mp4", "url": "https://video.twimg.com/vid/640x360/low.mp4", "bitrate": 500000},
                         {"container": "mp4", "url": "https://video.twimg.com/vid/1920x1080/medium.mp4", "bitrate": 5000000},
                         {"container": "mp4", "url": "https://video.twimg.com/vid/3840x2160/4k.mp4", "bitrate": 25000000},
                         {"container": "m3u8", "url": "https://video.twimg.com/playlist.m3u8"},
                     ]},
                ]},
            },
        }
        session.get.return_value = response

        data = fetch_fx_twitter(
            session, "https://x.com/tester/status/1234567890/video/2?source=share"
        )

        self.assertEqual(data["title"], "公开帖子正文")
        self.assertEqual(data["uploader"], "测试作者")
        self.assertEqual(data["thumbnail"], "https://pbs.twimg.com/second.jpg")
        formats = XParser._formats(data)
        self.assertEqual([item["height"] for item in formats], [2160, 1080, 360])
        self.assertEqual(formats[0]["url"], "https://video.twimg.com/vid/3840x2160/4k.mp4")
        self.assertEqual(session.get.call_args.args[0], "https://api.fxtwitter.com/i/status/1234567890")
        self.assertNotIn("Cookie", session.get.call_args.kwargs["headers"])
        response.close.assert_called_once()

    def test_fx_twitter_default_uses_first_video_not_photo(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "tweet": {
                "id": "1234567890",
                "media": {"all": [
                    {"type": "photo", "url": "https://pbs.twimg.com/photo.jpg"},
                    {"type": "video", "formats": [
                        {"container": "mp4", "url": "https://video.twimg.com/vid/720x1280/portrait.mp4", "bitrate": 900000}
                    ]},
                ]},
            }
        }
        session.get.return_value = response

        data = fetch_fx_twitter(session, "https://x.com/tester/status/1234567890")

        self.assertEqual(data["formats"][0]["height"], 1280)
        self.assertEqual(data["formats"][0]["width"], 720)

    def test_fx_twitter_rejects_non_video_hosts_and_missing_media_position(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "tweet": {
                "id": "1234567890",
                "media": {"all": [
                    {"type": "video", "formats": [
                        {"container": "mp4", "url": "https://evil.example/video.mp4"},
                        {"container": "mp4", "url": "https://video.twimg.com:444/video.mp4"}
                    ]}
                ]},
            }
        }
        session.get.return_value = response

        self.assertIsNone(fetch_fx_twitter(session, "https://x.com/tester/status/1234567890"))
        self.assertIsNone(fetch_fx_twitter(session, "https://x.com/tester/status/1234567890/video/2"))

    def test_parser_prefers_public_api_and_keeps_ytdlp_as_fallback(self):
        public_data = {
            "title": "公开接口标题",
            "formats": [{
                "url": "https://video.twimg.com/vid/1920x1080/public.mp4",
                "ext": "mp4", "vcodec": "h264", "acodec": "aac",
                "height": 1080, "width": 1920, "tbr": 5000,
            }],
        }
        with patch.object(XParser, "_fetch_public_data", return_value=public_data):
            with patch("yt_dlp.YoutubeDL") as youtube_dl:
                parser = XParser("https://x.com/tester/status/1234567890")
        self.assertEqual(parser.get_real_video_url(), "https://video.twimg.com/vid/1920x1080/public.mp4")
        self.assertEqual(parser.get_title_content(), "公开接口标题")
        youtube_dl.assert_not_called()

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
