"""多平台视频候选流质量排序。

排序设计参考 wcfbxw/mediafetch（MIT）中的 formats.py：
先比较真实分辨率，再比较码率、体积和编码兼容性。
这里只复用通用排序思路，不引入其下载器或服务端架构。
"""
import re


def _positive_int(value):
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _flag_enabled(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return value is True or (isinstance(value, (int, float)) and value != 0)


def _quality_resolution(value):
    if value is None:
        return 0
    text = str(value).lower().replace(",", "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p?", text)
    if match:
        return _positive_int(match.group(1))
    for marker, resolution in (
        ("8k", 4320),
        ("4k", 2160),
        ("uhd", 2160),
        ("2k", 1440),
        ("fhd", 1080),
        ("full hd", 1080),
        ("hd", 720),
        ("sd", 480),
    ):
        if marker in text:
            return resolution
    return 0


def video_quality_key(candidate):
    """返回跨平台候选流排序键；竖屏视频按短边识别清晰度。"""
    if not isinstance(candidate, dict):
        return (0, 0, 0, 0, 0, 0, 0)

    width = _positive_int(candidate.get("width"))
    height = _positive_int(candidate.get("height"))
    resolution = min(width, height) if width and height else 0
    resolution = max(
        resolution,
        _quality_resolution(
            candidate.get("quality")
            or candidate.get("definition")
            or candidate.get("qualityLabel")
            or candidate.get("resolution")
        ),
    )
    pixels = width * height
    rank = _positive_int(candidate.get("rank") or candidate.get("quality_rank"))
    bitrate = _positive_int(
        candidate.get("bit_rate")
        or candidate.get("bitrate")
        or candidate.get("Bitrate")
        or candidate.get("avgBitrate")
        or candidate.get("videoBitrate")
        or candidate.get("tbr")
    )
    size = _positive_int(
        candidate.get("data_size")
        or candidate.get("filesize")
        or candidate.get("fileSize")
        or candidate.get("size")
    )
    fps = _positive_int(candidate.get("fps") or candidate.get("frameRate"))
    codec = str(
        candidate.get("codec")
        or candidate.get("videoCodec")
        or candidate.get("vcodec")
        or ""
    ).lower()
    is_h265 = _flag_enabled(candidate.get("is_h265")) or _flag_enabled(candidate.get("is_bytevc1"))
    h264_preference = not is_h265 and any(marker in codec for marker in ("h264", "avc", "avc1"))
    return (resolution, pixels, rank, bitrate, size, fps, int(h264_preference))


def select_best_video_candidate(candidates):
    """从带有 url 字段的候选列表中返回画质最高的候选；并列时稳定保留先出现项。"""
    valid = [
        item for item in candidates
        if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"].strip()
    ]
    if not valid:
        return None
    return max(valid, key=video_quality_key)
