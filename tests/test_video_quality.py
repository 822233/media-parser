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

    def test_actual_dimensions_override_stale_higher_quality_label(self):
        candidates = [
            {"url": "mislabelled-1080p", "width": 640, "height": 360, "definition": "1080p", "bitrate": 12_000_000},
            {"url": "actual-720p", "width": 1280, "height": 720, "definition": "720p", "bitrate": 2_000_000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "actual-720p")

    def test_actual_dimensions_override_stale_lower_quality_label(self):
        candidates = [
            {"url": "actual-1080p", "width": 1920, "height": 1080, "definition": "720p", "bitrate": 1_000_000},
            {"url": "actual-720p", "width": 1280, "height": 720, "definition": "1080p", "bitrate": 20_000_000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "actual-1080p")

    def test_string_zero_h265_flag_does_not_disable_h264_preference(self):
        candidates = [
            {"url": "hevc", "width": 1920, "height": 1080, "bitrate": 4000000, "codec": "hevc", "is_h265": "1"},
            {"url": "h264", "width": 1920, "height": 1080, "bitrate": 4000000, "codec": "h264", "is_h265": "0"},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "h264")

    def test_width_without_height_is_not_treated_as_resolution(self):
        candidates = [
            {"url": "unknown-height", "width": 2160, "bitrate": 9000000},
            {"url": "known-1080p", "quality": "1080p", "bitrate": 1000000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "known-1080p")

    def test_resolution_field_is_supported(self):
        candidates = [
            {"url": "720p", "resolution": "720p", "bitrate": 9000000},
            {"url": "1440p", "resolution": "1440p", "bitrate": 1000000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "1440p")

    def test_dimension_string_uses_short_edge_not_width(self):
        candidates = [
            {"url": "1080p", "resolution": "1920x1080", "bitrate": 9_000_000},
            {"url": "1440p", "resolution": "2560×1440", "bitrate": 1_000_000},
        ]
        self.assertEqual(select_best_video_candidate(candidates)["url"], "1440p")

    def test_portrait_and_asterisk_dimension_strings(self):
        self.assertEqual(video_quality_key({"resolution": "1080*1920"})[0], 1080)
        self.assertEqual(video_quality_key({"resolution": "3840×2160"})[0], 2160)

    def test_invalid_candidates_are_ignored(self):
        self.assertIsNone(select_best_video_candidate([None, {}, {"url": ""}]))


if __name__ == "__main__":
    unittest.main()
