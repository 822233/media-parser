"""真实媒体画质验收工具的安全与元数据回归测试。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from verify_media_quality import (
    VerificationError,
    create_media_session,
    probe_media,
    validate_public_https_url,
)


class MediaQualityVerifierTests(unittest.TestCase):
    def test_media_session_does_not_inherit_parser_cookies(self):
        session = create_media_session()
        try:
            self.assertFalse(session.trust_env)
            self.assertEqual(list(session.cookies), [])
        finally:
            session.close()

    def test_rejects_plain_http(self):
        with self.assertRaisesRegex(VerificationError, "不是 HTTPS"):
            validate_public_https_url("http://cdn.example.com/video.mp4")

    def test_rejects_localhost(self):
        with self.assertRaisesRegex(VerificationError, "本地域名"):
            validate_public_https_url("https://localhost/video.mp4")

    def test_rejects_private_ip(self):
        with self.assertRaisesRegex(VerificationError, "非公网 IP"):
            validate_public_https_url("https://192.168.1.10/video.mp4")

    @patch("verify_media_quality.socket.getaddrinfo")
    def test_rejects_hostname_resolving_to_private_ip(self, resolver):
        resolver.return_value = [(None, None, None, None, ("10.0.0.8", 443))]
        with self.assertRaisesRegex(VerificationError, "非公网 IP"):
            validate_public_https_url("https://media.example.test/video.mp4")

    @patch("verify_media_quality.subprocess.run")
    def test_probe_reports_actual_video_dimensions_and_codec(self, run):
        run.return_value = Mock(
            returncode=0,
            stdout=json.dumps({
                "format": {"format_name": "mov,mp4", "duration": "12.5"},
                "streams": [
                    {
                        "codec_type": "video", "codec_name": "mjpeg",
                        "width": 600, "height": 600,
                        "disposition": {"attached_pic": 1},
                    },
                    {
                        "codec_type": "video", "codec_name": "h264",
                        "width": 1920, "height": 1080, "pix_fmt": "yuv420p",
                        "avg_frame_rate": "30/1",
                        "disposition": {"attached_pic": 0},
                    },
                ],
            }),
            stderr="",
        )
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "sample.mp4"
            media.write_bytes(b"video")
            result = probe_media(media)
        self.assertEqual(result["width"], 1920)
        self.assertEqual(result["height"], 1080)
        self.assertEqual(result["codec"], "h264")
        self.assertEqual(result["file_size_bytes"], 5)

    @patch("verify_media_quality.subprocess.run")
    def test_probe_rejects_file_without_video_stream(self, run):
        run.return_value = Mock(returncode=0, stdout='{"streams":[]}', stderr="")
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "sample.bin"
            media.write_bytes(b"not video")
            with self.assertRaisesRegex(VerificationError, "没有有效视频流"):
                probe_media(media)

    @patch("verify_media_quality.subprocess.run")
    def test_probe_does_not_mistake_attached_cover_for_video(self, run):
        run.return_value = Mock(
            returncode=0,
            stdout=json.dumps({
                "streams": [
                    {
                        "codec_type": "video", "codec_name": "mjpeg",
                        "width": 600, "height": 600,
                        "disposition": {"attached_pic": 1},
                    }
                ]
            }),
            stderr="",
        )
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "cover-only.mp4"
            media.write_bytes(b"cover")
            with self.assertRaisesRegex(VerificationError, "没有有效视频流"):
                probe_media(media)


if __name__ == "__main__":
    unittest.main()
