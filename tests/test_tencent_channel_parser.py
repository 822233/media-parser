import json
import unittest
from unittest.mock import Mock, patch

from src.parsers.tencent_channel_parser import TencentChannelParser


class TencentChannelParserTest(unittest.TestCase):
    def test_maps_json_ld_media_data(self):
        data = {
            "headline": "测试视频｜测试频道｜腾讯频道",
            "author": {"name": "测试作者", "url": "https://image.example.com/avatar.jpg"},
            "video": {
                "contentUrl": "https://qchannelvideo.photo.qq.com/video.mp4",
                "thumbnailUrl": "https://image.example.com/cover.jpg",
            },
        }
        response = Mock()
        response.text = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        with patch("requests.Session.get", return_value=response):
            parser = TencentChannelParser("https://pd.qq.com/s/code?b=2")

        self.assertEqual(parser.get_real_video_url(), "https://qchannelvideo.photo.qq.com/video.mp4")
        self.assertEqual(parser.get_cover_photo_url(), "https://image.example.com/cover.jpg")
        self.assertEqual(parser.get_author_info()["nickname"], "测试作者")
        self.assertEqual(parser.get_author_info()["guild_name"], "测试频道")

    def test_maps_fallback_media_data(self):
        response = Mock()
        response.text = ('<meta property="og:title" content="测试标题">'
                         '<meta property="og:image" content="https://image.example.com/cover.jpg">'
                         '<video src="https://qchannelvideo.photo.qq.com/video.mp4"></video>')
        with patch("requests.Session.get", return_value=response):
            parser = TencentChannelParser("https://pd.qq.com/s/code?b=2")

        self.assertEqual(parser.get_title_content(), "测试标题")
        self.assertEqual(parser.get_real_video_url(), "https://qchannelvideo.photo.qq.com/video.mp4")


    def test_waf_javascript_evaluation_has_timeouts(self):
        parser = TencentChannelParser.__new__(TencentChannelParser)
        parser.real_url = "https://pd.qq.com/s/test"
        parser.headers = {}
        parser.session = Mock()
        response = Mock()
        response.text = "<html>" + ("challenge solved " * 10) + "</html>"
        parser.session.get.return_value = response

        context = Mock()
        context.eval.side_effect = [None, "token-value", "token-name"]
        with patch("src.parsers.tencent_channel_parser.MiniRacer", return_value=context):
            result = parser._solve_waf_if_needed("<script>var r=1; var c=1; /* EO-Bot-Js-Token */</script>")

        self.assertEqual(result, response.text)
        self.assertEqual(context.eval.call_args_list[0].kwargs["timeout"], 2000)
        self.assertEqual(context.eval.call_args_list[1], unittest.mock.call("r.token", timeout=1000))
        self.assertEqual(context.eval.call_args_list[2], unittest.mock.call("c", timeout=1000))
        context.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
