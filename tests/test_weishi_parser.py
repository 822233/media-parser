import json
import unittest

from src.parsers.weishi_parser import WeishiParser


class WeishiParserQualityTest(unittest.TestCase):
    def make_parser(self, feed):
        parser = WeishiParser.__new__(WeishiParser)
        parser.data = json.dumps({"feedsList": [feed]})
        return parser

    def test_selects_highest_quality_video_spec(self):
        parser = self.make_parser({
            "videoUrl": "https://cdn.example/default.mp4",
            "videoSpecUrls": {
                "low": {
                    "url": "https://cdn.example/720p.mp4",
                    "videoQuality": 2,
                    "width": 1280,
                    "height": 720,
                    "fps": 30,
                    "size": 1000000,
                },
                "high": {
                    "url": "https://cdn.example/1080p.mp4",
                    "videoQuality": 3,
                    "width": 1920,
                    "height": 1080,
                    "fps": 30,
                    "size": 2500000,
                },
            },
        })
        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/1080p.mp4")

    def test_higher_resolution_wins_even_if_video_quality_rank_is_equal(self):
        parser = self.make_parser({
            "videoSpecUrls": {
                "h264": {
                    "url": "https://cdn.example/1080p.mp4",
                    "videoQuality": 3,
                    "width": 1920,
                    "height": 1080,
                    "fps": 30,
                },
                "uhd": {
                    "url": "https://cdn.example/4k.mp4",
                    "videoQuality": 3,
                    "width": 3840,
                    "height": 2160,
                    "fps": 30,
                },
            },
        })
        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/4k.mp4")

    def test_falls_back_to_legacy_video_url_without_specs(self):
        parser = self.make_parser({"videoUrl": "https://cdn.example/legacy.mp4"})
        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/legacy.mp4")


if __name__ == "__main__":
    unittest.main()
