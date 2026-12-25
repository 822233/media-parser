import unittest

from src.utils.video_quality import select_best_video_candidate, video_quality_key


class VideoQualitySelectionTest(unittest.TestCase):
    def test_resolution_beats_codec_preference(self):
        candidates = [
            {"url": "h264-1080", "width": 1920, "height": 1080, "bitrate": 8_000_000, "codec": "h264"},
            {"url": "hevc-4k", "width": 3840, "height": 2160, "bitrate": 5_000_000, "codec": "hevc"},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "hevc-4k")

    def test_h264_wins_only_when_quality_is_equal(self):
        candidates = [
            {"url": "hevc", "width": 1920, "height": 1080, "bitrate": 4_000_000, "codec": "hevc"},
            {"url": "h264", "width": 1920, "height": 1080, "bitrate": 4_000_000, "codec": "h264"},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "h264")

    def test_vertical_resolution_uses_short_edge(self):
        vertical = {"width": 1080, "height": 1920}
        landscape = {"width": 1280, "height": 720}
        self.assertGreater(video_quality_key(vertical), video_quality_key(landscape))

    def test_quality_label_and_bitrate_fallback(self):
        candidates = [
            {"url": "720p", "quality": "720p", "bitrate": 9_000_000},
            {"url": "1080p", "definition": "1080p", "bitrate": 2_000_000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "1080p")

    def test_invalid_candidates_are_ignored(self):
        self.assertIsNone(select_best_video_candidate([None, {}, {"url": ""}]))


if __name__ == "__main__":
    unittest.main()
