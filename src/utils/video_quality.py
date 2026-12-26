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

    # 常见尺寸字符串（如 1920x1080、1080×1920、3840*2160）按短边识别，
    # 避免把宽度误判为“1920p”。
    dimensions = re.search(r"(?<!\\d)(\\d{3,5})\\s*[x×*]\\s*(\\d{3,5})(?!\\d)", text)
    if dimensions:
        return min(_positive_int(dimensions.group(1)), _positive_int(dimensions.group(2)))

    # 清晰度标签必须带 p，不能把尺寸字符串中的宽度当作纵向分辨率。
    match = re.search(r"(?<!\\d)(\\d{3,4})\\s*p(?:\\b|$)", text)
    if match:
        return _positive_int(match.group(1))
    if text.strip().isdigit() and 3 <= len(text.strip()) <= 4:
        return _positive_int(text.strip())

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
    """返回跨平台候选流排序键；真实宽高优先于平台清晰度标签。"""
    if not isinstance(candidate, dict):
        return (0, 0, 0, 0, 0, 0, 0)

    width = _positive_int(candidate.get("width"))
    height = _positive_int(candidate.get("height"))
    has_actual_dimensions = width > 0 and height > 0
    pixels = width * height

    # API 的 definition/quality 标签可能陈旧或错误。
    # 一旦取得完整宽高，就只以实际宽高计算分辨率；标签仅用于缺少宽高时兜底。
    if has_actual_dimensions:
        resolution = min(width, height)
    else:
        resolution = _quality_resolution(
            candidate.get("quality")
            or candidate.get("definition")
            or candidate.get("qualityLabel")
            or candidate.get("resolution")
        )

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
