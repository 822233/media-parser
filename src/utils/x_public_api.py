"""X/Twitter 公开帖子接口适配器。

参考 vid2context 的 X provider（Apache-2.0）适配 X Syndication 与 FxTwitter，
仅读取公开元数据和媒体直链；不下载媒体，也不向第三方接口发送用户 Cookie。
"""

import math
import re
from urllib.parse import urlparse

from yt_dlp.jsinterp import js_number_to_string

_API_BASE = "https://api.fxtwitter.com"
_MEDIA_HOST = "video.twimg.com"
_POST_ID = re.compile(r"/(?:status|statuses)/(\d+)(?:/|$)", re.IGNORECASE)
_MEDIA_POSITION = re.compile(r"/(?:video|photo)/(\d+)(?:/|$)", re.IGNORECASE)
_DIMENSIONS = re.compile(r"/(\d{2,5})x(\d{2,5})/")


def _media_url(value):
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    try:
        if (
            parsed.scheme != "https"
            or parsed.hostname != _MEDIA_HOST
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or not parsed.path.lower().endswith(".mp4")
        ):
            return None
    except ValueError:
        return None
    return value


def _video_formats(media):
    candidates = []
    raw_formats = media.get("formats")
    if not isinstance(raw_formats, list):
        raw_formats = media.get("variants")
    if not isinstance(raw_formats, list):
        raw_formats = []

    for item in raw_formats:
        if not isinstance(item, dict):
            continue
        container = str(item.get("container") or item.get("ext") or "").lower()
        content_type = str(item.get("content_type") or item.get("type") or "").lower()
        if container not in {"mp4", "video/mp4"} and content_type != "video/mp4":
            continue
        url = _media_url(item.get("url") or item.get("src"))
        if not url:
            continue
        dimensions = _DIMENSIONS.search(url)
        width = item.get("width") or (int(dimensions.group(1)) if dimensions else None)
        height = item.get("height") or (int(dimensions.group(2)) if dimensions else None)
        bitrate = item.get("bitrate") or 0
        try:
            bitrate = float(bitrate)
        except (TypeError, ValueError):
            bitrate = 0
        try:
            width = int(width) if width else None
            height = int(height) if height else None
        except (TypeError, ValueError):
            width = height = None
        candidates.append({
            "url": url,
            "ext": "mp4",
            "vcodec": item.get("codec") or "h264",
            # X 的 video.twimg.com MP4 档位为可直接播放的复合媒体。
            "acodec": "aac",
            "width": width,
            "height": height,
            "tbr": bitrate / 1000 if bitrate else 0,
            "filesize": 0,
        })

    if not candidates:
        url = _media_url(media.get("url"))
        if url:
            dimensions = _DIMENSIONS.search(url)
            candidates.append({
                "url": url,
                "ext": "mp4",
                "vcodec": "h264",
                "acodec": "aac",
                "width": int(dimensions.group(1)) if dimensions else media.get("width"),
                "height": int(dimensions.group(2)) if dimensions else media.get("height"),
                "tbr": 0,
                "filesize": 0,
            })
    return candidates


def fetch_fx_twitter(session, post_url, timeout=10):
    """读取公开帖子，返回与 XParser 兼容的数据；失败时返回 None。"""
    parsed = urlparse(post_url)
    match = _POST_ID.search(parsed.path)
    if not match:
        return None
    post_id = match.group(1)
    position_match = _MEDIA_POSITION.search(parsed.path)
    requested_position = int(position_match.group(1)) if position_match else None

    response = session.get(
        f"{_API_BASE}/i/status/{post_id}",
        headers={
            "Accept": "application/json",
            "User-Agent": "media-parser/1.0 (+https://github.com/822233/media-parser)",
        },
        timeout=timeout,
        allow_redirects=False,
    )
    try:
        if response.status_code != 200:
            return None
        payload = response.json()
    finally:
        response.close()

    if not isinstance(payload, dict):
        return None
    tweet = payload.get("tweet")
    if not isinstance(tweet, dict) or not tweet.get("id"):
        return None

    media_data = tweet.get("media")
    media_items = media_data.get("all") if isinstance(media_data, dict) else None
    if not isinstance(media_items, list):
        media_items = tweet.get("videos")
    if not isinstance(media_items, list):
        media_items = []

    if requested_position is not None:
        if requested_position < 1 or requested_position > len(media_items):
            return None
        selected = media_items[requested_position - 1]
    else:
        selected = next(
            (item for item in media_items
             if isinstance(item, dict) and item.get("type") in {"video", "gif"}),
            None,
        )
    if not isinstance(selected, dict) or selected.get("type") not in {"video", "gif"}:
        return None

    formats = _video_formats(selected)
    if not formats:
        return None
    formats.sort(
        key=lambda item: (
            int(item.get("height") or 0),
            int(item.get("width") or 0),
            float(item.get("tbr") or 0),
        ),
        reverse=True,
    )

    author = tweet.get("author")
    author = author if isinstance(author, dict) else {}
    description = tweet.get("text") or ""
    media_cover = selected.get("thumbnail_url") or ""
    avatar = author.get("avatar_url") or ""
    handle = author.get("screen_name") or ""
    return {
        "id": str(tweet.get("id") or post_id),
        "title": description.splitlines()[0].strip() if description.strip() else "",
        "description": description,
        "thumbnail": media_cover,
        "uploader": author.get("name") or handle,
        "uploader_id": str(author.get("id") or handle),
        "uploader_thumbnail": avatar,
        "uploader_url": f"https://x.com/{handle}" if handle else "",
        "formats": formats,
        "extractor": "FxTwitter",
    }


def _syndication_token(post_id):
    """生成 X 内嵌帖子接口要求的 JS radix-36 token。"""
    value = (int(post_id) / 1e15) * math.pi
    return js_number_to_string(value, 36).translate(str.maketrans("", "", "0."))


def fetch_x_syndication(session, post_url, timeout=10):
    """优先读取 X 自有 Syndication 接口；失败时由调用方回退 FxTwitter。"""
    parsed = urlparse(post_url)
    match = _POST_ID.search(parsed.path)
    if not match:
        return None
    post_id = match.group(1)
    position_match = _MEDIA_POSITION.search(parsed.path)
    requested_position = int(position_match.group(1)) if position_match else None

    response = session.get(
        "https://cdn.syndication.twimg.com/tweet-result",
        params={"id": post_id, "lang": "en", "token": _syndication_token(post_id)},
        headers={"Accept": "application/json", "User-Agent": "media-parser/1.0 (+https://github.com/822233/media-parser)"},
        timeout=timeout,
        allow_redirects=False,
    )
    try:
        if response.status_code != 200:
            return None
        tweet = response.json()
    finally:
        response.close()

    if not isinstance(tweet, dict) or not tweet.get("id_str"):
        return None
    media_items = tweet.get("mediaDetails")
    if not isinstance(media_items, list):
        media_items = []

    if requested_position is not None:
        if requested_position < 1 or requested_position > len(media_items):
            return None
        selected = media_items[requested_position - 1]
    else:
        selected = next(
            (item for item in media_items
             if isinstance(item, dict) and item.get("type") in {"video", "animated_gif"}),
            None,
        )
    if not isinstance(selected, dict) or selected.get("type") not in {"video", "animated_gif"}:
        return None

    video_info = selected.get("video_info")
    variants = video_info.get("variants") if isinstance(video_info, dict) else None
    formats = _video_formats({"variants": variants})
    if not formats:
        return None
    formats.sort(
        key=lambda item: (
            int(item.get("height") or 0),
            int(item.get("width") or 0),
            float(item.get("tbr") or 0),
        ),
        reverse=True,
    )

    user = tweet.get("user")
    user = user if isinstance(user, dict) else {}
    description = tweet.get("full_text") or tweet.get("text") or ""
    original_info = selected.get("original_info")
    original_info = original_info if isinstance(original_info, dict) else {}
    for item in formats:
        if not item.get("width") and original_info.get("width"):
            item["width"] = original_info["width"]
        if not item.get("height") and original_info.get("height"):
            item["height"] = original_info["height"]

    screen_name = user.get("screen_name") or ""
    return {
        "id": str(tweet.get("id_str") or post_id),
        "title": description.splitlines()[0].strip() if description.strip() else "",
        "description": description,
        "thumbnail": selected.get("media_url_https") or "",
        "uploader": user.get("name") or screen_name,
        "uploader_id": str(user.get("id_str") or screen_name),
        "uploader_thumbnail": "",
        "uploader_url": f"https://x.com/{screen_name}" if screen_name else "",
        "formats": formats,
        "extractor": "XSyndication",
    }
