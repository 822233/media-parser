import unittest
from unittest.mock import patch

from src.parsers.douyin_parser import DouyinParser
from src.parsers.xigua_parser import XiguaParser


class XiguaParserTest(unittest.TestCase):
    def test_reuses_douyin_parser(self):
        self.assertTrue(issubclass(XiguaParser, DouyinParser))

    @patch("src.parsers.douyin_parser.DouyinParser.fetch_html_data")
    def test_xigua_mobile_ssr_parsing(self, mock_douyin_fetch):
        mock_douyin_fetch.return_value = None

        sample_article_info = {
            "title": "测试西瓜视频",
            "content": "西瓜视频正文",
            "posterUrl": "https://p3.ixigua.com/test_cover.jpg",
            "mediaUser": {
                "screenName": "西瓜创作者",
                "avatarUrl": "https://sf1.ixiguastatic.com/avatar.jpg"
            },
            "playAuthTokenV2": "eyJHZXRQbGF5SW5mb1Rva2VuIjoiQWN0aW9uPUdldFBsYXlJbmZvJnZpZGVvX2lkPXYwMjAifQ=="
        }

        vod_response_data = {
            "ResponseMetadata": {"Action": "GetPlayInfo"},
            "Result": {
                "Data": {
                    "CoverUrl": "https://p3.ixigua.com/test_cover.jpg",
                    "PlayInfoList": [
                        {
                            "Definition": "1080p",
                            "Bitrate": 2000000,
                            "MainPlayUrl": "https://v26.ixiguavod.com/video_1080p.mp4"
                        },
                        {
                            "Definition": "720p",
                            "Bitrate": 1000000,
                            "MainPlayUrl": "https://v26.ixiguavod.com/video_720p.mp4"
                        }
                    ]
                }
            }
        }

        with patch.object(XiguaParser, "_fetch_xigua_mobile_ssr") as mock_ssr:
            mock_ssr.return_value = {
                "xigua_article_info": sample_article_info,
                "vod_data": vod_response_data["Result"]["Data"]
            }
            parser = XiguaParser("https://www.ixigua.com/7676450021063735414")

            self.assertEqual(parser.get_title_content(), "测试西瓜视频")
            self.assertEqual(parser.get_description(), "西瓜视频正文")
            self.assertEqual(parser.get_cover_photo_url(), "https://p3.ixigua.com/test_cover.jpg")
            self.assertEqual(parser.get_author_info(), {
                "author": "西瓜创作者",
                "avatar": "https://sf1.ixiguastatic.com/avatar.jpg"
            })
            self.assertEqual(parser.get_real_video_url(), "https://v26.ixiguavod.com/video_1080p.mp4")
            self.assertEqual(parser.get_video_list(), ["https://v26.ixiguavod.com/video_1080p.mp4"])


    def test_article_fallback_4k_beats_lower_quality_vod_main_list(self):
        parser = XiguaParser.__new__(XiguaParser)
        parser.data = {
            "vod_data": {
                "PlayInfoList": [
                    {
                        "Definition": "1080p",
                        "Bitrate": 8000000,
                        "MainPlayUrl": "https://cdn.example/vod-1080.mp4",
                    }
                ]
            },
            "xigua_article_info": {
                "playUrlList": [
                    {
                        "definition": "4k",
                        "bitrate": 5000000,
                        "mainUrl": "https://cdn.example/article-4k.mp4",
                    }
                ]
            },
        }
        self.assertEqual(
            parser.get_real_video_url(),
            "https://cdn.example/article-4k.mp4",
        )

    def test_fallback_play_url_list_selects_highest_definition(self):
        parser = XiguaParser.__new__(XiguaParser)
        parser.data = {
            "vod_data": {},
            "xigua_article_info": {
                "playUrlList": [
                    {"definition": "360p", "mainUrl": "https://cdn.example/360.mp4"},
                    {"definition": "1080p", "mainUrl": "https://cdn.example/1080.mp4"},
                ]
            },
        }
        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/1080.mp4")

if __name__ == "__main__":
    unittest.main()
