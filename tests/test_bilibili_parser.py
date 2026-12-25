import unittest
from unittest.mock import Mock, patch

from src.parsers.bilibili_parser import BilibiliParser


class BilibiliParserTest(unittest.TestCase):
    def make_parser(self, pages=None):
        video_info = {
            "title": "测试视频",
            "pic": "https://example.com/cover.jpg",
            "owner": {"name": "测试作者", "mid": 123, "face": "//example.com/avatar.jpg"},
            "pages": pages or [{"cid": 1001}],
        }
        with patch.object(BilibiliParser, "_fetch_video_info", return_value=video_info):
            return BilibiliParser("https://www.bilibili.com/video/BV1asTR6FEWu")

    @staticmethod
    def response(url):
        response = Mock()
        response.json.return_value = {"code": 0, "data": {"durl": [{"url": url}]}}
        return response

    def test_returns_cdn_url_without_downloading_or_merging(self):
        parser = self.make_parser()
        parser.session.get = Mock(return_value=self.response("https://cdn.example/video.mp4"))

        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/video.mp4")
        self.assertIsNone(parser.get_audio_url())
        parser.session.get.assert_called_once_with(
            parser.API_PLAYURL,
            params={
                "otype": "json",
                "fnver": 0,
                "fnval": 3,
                "player": 3,
                "qn": 112,
                "bvid": "BV1asTR6FEWu",
                "cid": 1001,
                "platform": "html5",
                "high_quality": 1,
            },
            headers=parser.headers,
            timeout=10,
        )

    def test_returns_every_page_for_multi_part_video_and_reuses_first_request(self):
        parser = self.make_parser(pages=[{"cid": 1001}, {"cid": 1002}])
        parser.session.get = Mock(side_effect=[
            self.response("https://cdn.example/first.mp4"),
            self.response("https://cdn.example/second.mp4"),
        ])

        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/first.mp4")
        self.assertEqual(
            parser.get_video_list(),
            ["https://cdn.example/first.mp4", "https://cdn.example/second.mp4"],
        )
        self.assertEqual(parser.session.get.call_count, 2)

    def test_exposes_metadata_and_normalizes_protocol_relative_avatar(self):
        parser = self.make_parser()

        self.assertEqual(parser.get_title_content(), "测试视频")
        self.assertEqual(parser.get_cover_photo_url(), "https://example.com/cover.jpg")
        self.assertEqual(
            parser.get_author_info(),
            {"nickname": "测试作者", "author_id": "123", "avatar": "https://example.com/avatar.jpg"},
        )
        self.assertIsNone(parser.get_description())

    def test_parses_dynamic_video_url(self):
        dynamic_item = {
            "modules": {
                "module_dynamic": {
                    "major": {
                        "type": "MAJOR_TYPE_ARCHIVE",
                        "archive": {"bvid": "BV1FDbP6dEfz", "title": "动态内嵌视频"},
                    }
                }
            }
        }
        video_info = {
            "title": "动态内嵌视频",
            "pic": "https://example.com/cover.jpg",
            "owner": {"name": "动态作者", "mid": 456, "face": "https://example.com/avatar.jpg"},
            "pages": [{"cid": 2002}],
        }
        with patch.object(BilibiliParser, "_fetch_dynamic_info", return_value=dynamic_item), \
             patch.object(BilibiliParser, "_fetch_video_info", return_value=video_info):
            parser = BilibiliParser("https://t.bilibili.com/1245189054385881096?share_source=pc_native")
            self.assertEqual(parser.bvid, "BV1FDbP6dEfz")
            self.assertEqual(parser.get_title_content(), "动态内嵌视频")
            self.assertEqual(parser.get_author_info()["nickname"], "动态作者")

    def test_parses_dynamic_opus_photo_url(self):
        dynamic_item = {
            "modules": {
                "module_author": {
                    "name": "图文UP主",
                    "mid": 789,
                    "face": "//example.com/author_avatar.jpg",
                },
                "module_dynamic": {
                    "major": {
                        "type": "MAJOR_TYPE_OPUS",
                        "opus": {
                            "title": "图文动态标题",
                            "summary": {"text": "图文动态正文"},
                            "pics": [
                                {"url": "https://example.com/pic1.jpg"},
                                {"url": "https://example.com/pic2.jpg"},
                            ],
                        },
                    }
                },
            }
        }
        with patch.object(BilibiliParser, "_fetch_dynamic_info", return_value=dynamic_item):
            parser = BilibiliParser("https://t.bilibili.com/opus/1245189054385881096")
            self.assertIsNone(parser.bvid)
            self.assertEqual(parser.get_title_content(), "图文动态标题")
            self.assertEqual(parser.get_description(), "图文动态正文")
            self.assertEqual(parser.get_cover_photo_url(), "https://example.com/pic1.jpg")
            self.assertEqual(
                parser.get_author_info(),
                {"nickname": "图文UP主", "author_id": "789", "avatar": "https://example.com/author_avatar.jpg"},
            )
            self.assertEqual(
                parser.get_image_list(),
                ["https://example.com/pic1.jpg", "https://example.com/pic2.jpg"],
            )
            self.assertEqual(parser.get_video_list(), [])

    def test_parses_single_dynamic_photo_as_image(self):
        dynamic_item = {
            "modules": {
                "module_dynamic": {
                    "major": {
                        "type": "MAJOR_TYPE_DRAW",
                        "draw": {
                            "items": [
                                {"src": "https://example.com/single.jpg"},
                            ],
                        },
                    }
                }
            }
        }
        with patch.object(BilibiliParser, "_fetch_dynamic_info", return_value=dynamic_item):
            parser = BilibiliParser("https://t.bilibili.com/1245189054385881096")

            self.assertEqual(parser.get_image_list(), ["https://example.com/single.jpg"])
            self.assertEqual(parser.get_video_list(), [])
    def test_parses_bangumi_episode_url(self):
        season_data = {
            "title": "凡人修仙传",
            "cover": "https://example.com/season_cover.jpg",
            "up_info": {"uname": "哔哩哔哩国创", "mid": 98627270, "avatar": "//example.com/up.jpg"},
            "episodes": [
                {
                    "id": 1231565,
                    "bvid": "BV1vT411d7QE",
                    "cid": 1022370693,
                    "title": "1",
                    "long_title": "凡人风起天南1重制版",
                    "cover": "https://example.com/ep_cover.jpg",
                }
            ],
        }
        with patch.object(BilibiliParser, "_fetch_season_info", return_value=season_data):
            parser = BilibiliParser("https://www.bilibili.com/bangumi/play/ep1231565")
            parser.session.get = Mock(return_value=self.response("https://cdn.example/bangumi.mp4"))

            self.assertEqual(parser.bvid, "BV1vT411d7QE")
            self.assertEqual(parser.get_title_content(), "凡人修仙传 1 凡人风起天南1重制版")
            self.assertEqual(parser.get_cover_photo_url(), "https://example.com/ep_cover.jpg")
            self.assertEqual(parser.get_author_info()["nickname"], "哔哩哔哩国创")
            self.assertEqual(parser.get_author_info()["avatar"], "https://example.com/up.jpg")
            self.assertEqual(parser.get_real_video_url(), "https://cdn.example/bangumi.mp4")

    def test_fetch_video_info_uses_view_headers(self):
        mock_response = Mock()
        mock_response.json.return_value = {"code": 0, "data": {"title": "直接请求测试"}}
        mock_response.raise_for_status = Mock()

        with patch("requests.Session.get", return_value=mock_response) as mock_get:
            parser = BilibiliParser("https://www.bilibili.com/video/BV1asTR6FEWu")
            self.assertEqual(parser.view_headers["User-Agent"], "okhttp/4.9.3")
            mock_get.assert_called_with(
                parser.API_VIEW,
                params={"bvid": "BV1asTR6FEWu"},
                headers=parser.view_headers,
                timeout=10,
            )

    def test_parses_aid_url(self):
        mock_response = Mock()
        mock_response.json.return_value = {
            "code": 0,
            "data": {"title": "AV视频测试", "bvid": "BV1xx411c7mD", "pages": [{"cid": 1001}]}
        }
        mock_response.raise_for_status = Mock()

        with patch("requests.Session.get", return_value=mock_response) as mock_get:
            parser = BilibiliParser("https://www.bilibili.com/video/av117586188636547")
            self.assertEqual(parser.aid, "117586188636547")
            self.assertEqual(parser.bvid, "BV1xx411c7mD")
            mock_get.assert_called_with(
                parser.API_VIEW,
                params={"aid": "117586188636547"},
                headers=parser.view_headers,
                timeout=10,
            )

    def test_video_deleted_or_invisible_sets_terminal_error(self):
        mock_response = Mock()
        mock_response.json.return_value = {"code": 62002, "message": "稿件不可见"}
        mock_response.raise_for_status = Mock()

        with patch("requests.Session.get", return_value=mock_response):
            parser = BilibiliParser("https://www.bilibili.com/video/BV1asTR6FEWu")
            self.assertIsNotNone(parser.terminal_error)
            self.assertEqual(parser.terminal_error["error_code"], "MEDIA_DELETED_OR_PRIVATE")

    def test_dynamic_invisible_sets_terminal_error(self):
        mock_response = Mock()
        mock_response.json.return_value = {"code": 4101152, "message": "动态不可见"}
        mock_response.raise_for_status = Mock()

        with patch("requests.Session.get", return_value=mock_response):
            parser = BilibiliParser("https://t.bilibili.com/1082636825840844823")
            self.assertIsNotNone(parser.terminal_error)
            self.assertEqual(parser.terminal_error["error_code"], "MEDIA_DELETED_OR_PRIVATE")


    def test_extracts_ids_from_bilibili_short_link_domains(self):
        for domain in ("b23.tv", "bili2233.cn", "bili22.cn", "bili23.cn", "bili33.cn"):
            with self.subTest(domain=domain):
                self.assertEqual(BilibiliParser._extract_ep_id(f"https://{domain}/ep1734683"), "1734683")
                self.assertEqual(BilibiliParser._extract_season_id(f"https://{domain}/ss12345"), "12345")
                self.assertEqual(BilibiliParser._extract_aid(f"https://{domain}/av170001"), "170001")


    def test_extracts_dash_video_and_audio_streams_without_merging(self):
        parser = self.make_parser()
        dash_info = {
            "dash": {
                "video": [
                    {
                        "id": 80,
                        "baseUrl": "https://cdn.example/video-1080.m4s",
                        "width": 1920,
                        "height": 1080,
                        "bandwidth": 5000000,
                        "codecs": "avc1.640028",
                    },
                    {
                        "id": 120,
                        "baseUrl": "https://cdn.example/video-4k.m4s",
                        "backupUrl": ["https://backup.example/video-4k.m4s"],
                        "width": 3840,
                        "height": 2160,
                        "bandwidth": 12000000,
                        "codecs": "hev1.1.6.L150",
                        "mimeType": "video/mp4",
                        "frameRate": "60",
                    },
                ],
                "audio": {
                    "id": 30280,
                    "baseUrl": "https://cdn.example/audio.m4s",
                    "bandwidth": 192000,
                    "codecs": "mp4a.40.2",
                },
                "dolby": {
                    "audio": {
                        "id": 30250,
                        "baseUrl": "https://cdn.example/dolby.m4s",
                        "codecs": "ec-3",
                    }
                },
                "flac": {
                    "audio": {
                        "id": 30251,
                        "baseUrl": "https://cdn.example/flac.m4s",
                        "codecs": "fLaC",
                    }
                },
            }
        }
        parser._dash_info_by_cid[1001] = dash_info

        videos = parser.get_video_streams()
        audios = parser.get_audio_streams()

        self.assertEqual([item["url"] for item in videos], [
            "https://cdn.example/video-4k.m4s",
            "https://cdn.example/video-1080.m4s",
        ])
        self.assertEqual(videos[0]["width"], 3840)
        self.assertEqual(videos[0]["backup_urls"], ["https://backup.example/video-4k.m4s"])
        self.assertEqual([item["audio_type"] for item in audios], ["standard", "dolby", "flac"])
        self.assertIsNone(parser.get_audio_url())

    def test_dash_video_sort_prioritizes_actual_resolution_over_quality_id(self):
        parser = self.make_parser()
        parser._dash_info_by_cid[1001] = {
            "dash": {
                "video": [
                    {
                        "id": 126,
                        "baseUrl": "https://cdn.example/video-1080-hdr.m4s",
                        "width": 1920,
                        "height": 1080,
                        "bandwidth": 9000000,
                        "codecs": "hev1",
                    },
                    {
                        "id": 120,
                        "baseUrl": "https://cdn.example/video-4k.m4s",
                        "width": 3840,
                        "height": 2160,
                        "bandwidth": 8000000,
                        "codecs": "avc1",
                    },
                ]
            }
        }

        streams = parser.get_video_streams()

        self.assertEqual(streams[0]["height"], 2160)
        self.assertEqual(streams[0]["url"], "https://cdn.example/video-4k.m4s")

    def test_dash_info_uses_optional_bilibili_cookie(self):
        parser = self.make_parser()
        filename = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789ab"
        nav_response = Mock()
        nav_response.raise_for_status = Mock()
        nav_response.json.return_value = {
            "code": -101,
            "data": {"wbi_img": {
                "img_url": f"https://i0.hdslb.com/bfs/wbi/{filename}.png",
                "sub_url": f"https://i0.hdslb.com/bfs/wbi/{filename}.png",
            }},
        }
        play_response = Mock()
        play_response.raise_for_status = Mock()
        play_response.json.return_value = {
            "code": 0,
            "data": {"dash": {"video": [{"baseUrl": "https://cdn.example/video.m4s"}]}},
        }
        parser.session.get = Mock(side_effect=[nav_response, play_response])

        with patch("src.parsers.bilibili_parser.get_platform_cookie", return_value="SESSDATA=test"):
            parser._fetch_dash_info(1001)

        nav_call, play_call = parser.session.get.call_args_list
        self.assertEqual(nav_call.args[0], parser.API_NAV)
        self.assertEqual(nav_call.kwargs["headers"]["Cookie"], "SESSDATA=test")
        self.assertEqual(play_call.kwargs["headers"]["Cookie"], "SESSDATA=test")
        self.assertEqual(play_call.kwargs["headers"]["Referer"], "https://www.bilibili.com/")

    def test_bangumi_dash_keeps_pgc_api_path(self):
        parser = self.make_parser()
        parser.bangumi_ep_info = {"id": 778899, "cid": 1001}
        response = Mock()
        response.raise_for_status = Mock()
        response.json.return_value = {
            "code": 0,
            "result": {"dash": {"video": [{"baseUrl": "https://cdn.example/pgc.m4s"}]}},
        }
        parser.session.get = Mock(return_value=response)

        with patch("src.parsers.bilibili_parser.get_platform_cookie", return_value=""):
            result = parser._fetch_dash_info(1001)

        self.assertIn("dash", result)
        self.assertEqual(parser.session.get.call_args.args[0], parser.API_PGC_PLAYURL)
        self.assertEqual(parser.session.get.call_args.kwargs["params"]["ep_id"], 778899)

    def test_dash_info_uses_wbi_signed_request_and_cache(self):
        parser = self.make_parser()
        nav_response = Mock()
        nav_response.raise_for_status = Mock()
        filename = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789ab"
        nav_response.json.return_value = {
            "code": -101,
            "data": {
                "wbi_img": {
                    "img_url": f"https://i0.hdslb.com/bfs/wbi/{filename}.png",
                    "sub_url": f"https://i0.hdslb.com/bfs/wbi/{filename}.png",
                }
            },
        }
        play_response = Mock()
        play_response.raise_for_status = Mock()
        play_response.json.return_value = {
            "code": 0,
            "data": {"dash": {"video": [{"baseUrl": "https://cdn.example/video.m4s"}]}},
        }
        parser.session.get = Mock(side_effect=[nav_response, play_response])

        with patch("src.parsers.bilibili_parser.get_platform_cookie", return_value=""):
            first = parser._fetch_dash_info(1001)
            second = parser._fetch_dash_info(1001)

        self.assertEqual(first, second)
        self.assertEqual(parser.session.get.call_count, 2)
        nav_call, play_call = parser.session.get.call_args_list
        self.assertEqual(nav_call.args[0], parser.API_NAV)
        self.assertEqual(play_call.args[0], parser.API_WBI_PLAYURL)
        self.assertNotIn("Cookie", nav_call.kwargs["headers"])
        params = play_call.kwargs["params"]
        self.assertEqual(params["bvid"], "BV1asTR6FEWu")
        self.assertEqual(params["cid"], "1001")
        self.assertEqual(params["fnval"], "4048")
        self.assertEqual(params["fourk"], "1")
        self.assertNotIn("platform", params)
        self.assertNotIn("high_quality", params)
        self.assertEqual(params["dm_img_list"], "[]")
        self.assertIn("dm_img_str", params)
        self.assertIn("dm_cover_img_str", params)
        self.assertIn("dm_img_inter", params)
        self.assertRegex(params["w_rid"], r"^[0-9a-f]{32}$")
        self.assertIn("wts", params)
        self.assertEqual(play_call.kwargs["timeout"], 10)

    def test_dash_info_falls_back_to_legacy_endpoint_when_wbi_unavailable(self):
        parser = self.make_parser()
        response = Mock()
        response.raise_for_status = Mock()
        response.json.return_value = {
            "code": 0,
            "data": {"dash": {"video": [{"baseUrl": "https://cdn.example/fallback.m4s"}]}},
        }
        parser.session.get = Mock(return_value=response)

        with patch.object(parser, "_sign_wbi_params", side_effect=ValueError("WBI unavailable")):
            with patch("src.parsers.bilibili_parser.get_platform_cookie", return_value=""):
                result = parser._fetch_dash_info(1001)

        self.assertEqual(result["dash"]["video"][0]["baseUrl"], "https://cdn.example/fallback.m4s")
        self.assertEqual(parser.session.get.call_args.args[0], parser.API_PLAYURL)
        self.assertEqual(parser.session.get.call_args.kwargs["params"]["fnval"], 4048)

    def test_wbi_signing_uses_sorted_cleaned_parameters(self):
        parser = self.make_parser()
        parser._wbi_key = "test-mixin-key"
        parser._wbi_key_expires_at = 9999999999
        with patch("src.parsers.bilibili_parser.time.time", return_value=1700000000):
            signed = parser._sign_wbi_params({"z": "a!b", "a": "value(1)"})
        self.assertEqual(signed["wts"], "1700000000")
        self.assertEqual(signed["a"], "value1")
        self.assertEqual(signed["z"], "ab")
        self.assertRegex(signed["w_rid"], r"^[0-9a-f]{32}$")


if __name__ == "__main__":
    unittest.main()

