import json
import unittest

from src.parsers.acfun_parser import AcfunParser


class AcfunParserQualityTest(unittest.TestCase):
    def test_selects_highest_resolution_representation(self):
        parser = AcfunParser.__new__(AcfunParser)
        parser.post_data = {
            "currentVideoInfo": {
                "ksPlayJson": json.dumps({
                    "adaptationSet": [{
                        "representation": [
                            {
                                "url": "https://cdn.example/h264-1080.m3u8",
                                "width": 1920,
                                "height": 1080,
                                "bitrate": 8000000,
                                "codec": "h264",
                            },
                            {
                                "url": "https://cdn.example/hevc-4k.m3u8",
                                "width": 3840,
                                "height": 2160,
                                "bitrate": 5000000,
                                "codec": "hevc",
                            },
                        ]
                    }]
                })
            }
        }
        self.assertEqual(parser.get_real_video_url(), "https://cdn.example/hevc-4k.m3u8")


if __name__ == "__main__":
    unittest.main()
