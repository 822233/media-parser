"""X / Twitter 视频解析器，复用 yt-dlp 上游维护的提取实现。"""

from urllib.parse import urlparse

from configs.logging_config import get_logger
from src.parser_factory import register_parser
from src.parsers.base_parser import BaseParser
from src.utils.cookie_manager import get_platform_cookie
from src.utils.parser_transport import current_attempt
from src.utils.x_public_api import fetch_fx_twitter, fetch_x_syndication

logger = get_logger(__name__)


@register_parser("X")
class XParser(BaseParser):
    """提取公开 X/Twitter 帖子的公开视频直链和基础元数据。"""

    def __init__(self, real_url):
        super().__init__(real_url)
        self.data = self._fetch_syndication_data() or self._fetch_public_data() or self._fetch_data()

    def _fetch_syndication_data(self):
        """优先使用 X 自有公开接口；失败时依次回退 FxTwitter 和 yt-dlp。"""
        attempt = current_attempt()
        try:
            remaining = attempt.check() if attempt else 10
            data = fetch_x_syndication(
                self.session,
                self.real_url,
                timeout=max(1, min(10, remaining)),
            )
            if attempt:
                attempt.check()
            return data if isinstance(data, dict) else None
        except Exception as exc:
            if attempt and attempt.failure:
                raise attempt.failure
            logger.debug("X syndication API fallback unavailable: %s", type(exc).__name__)
            return None

    def _fetch_public_data(self):
        """优先使用公开接口；失败时保留 yt-dlp 原有完整兜底。"""
        attempt = current_attempt()
        try:
            remaining = attempt.check() if attempt else 10
            data = fetch_fx_twitter(
                self.session,
                self.real_url,
                timeout=max(1, min(10, remaining)),
            )
            if attempt:
                attempt.check()
            return data if isinstance(data, dict) else None
        except Exception as exc:
            # 代理管理器已判定当前代理失效时必须向上传递，不能吞掉失效状态。
            if attempt and attempt.failure:
                raise attempt.failure
            logger.debug("X public API fallback unavailable: %s", type(exc).__name__)
            return None

    def _fetch_data(self):
        try:
            from yt_dlp import YoutubeDL

            options = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
                "ignoreerrors": False,
                "socket_timeout": 15,
                "retries": 0,
                "extractor_retries": 0,
                "logger": _QuietYtDlpLogger(),
            }
            cookie = get_platform_cookie("x")
            if cookie:
                # yt-dlp 会将 Cookie Header 限定到当前输入 URL 的域名，避免泄露到 video.twimg.com。
                options["http_headers"] = {"Cookie": cookie}
            attempt = current_attempt()
            if attempt:
                remaining = attempt.check()
                options["socket_timeout"] = max(1, min(15, remaining))
                if attempt.proxy:
                    options["proxy"] = attempt.proxy.url
                else:
                    options["proxy"] = ""

            extract_url = self.real_url
            if cookie:
                parsed_url = urlparse(self.real_url)
                if parsed_url.hostname and parsed_url.hostname.lower() in {
                    "twitter.com", "www.twitter.com", "mobile.twitter.com"
                }:
                    # yt-dlp 按输入域名隔离 Cookie；旧 twitter.com 链接改用等价 x.com 地址，
                    # 使登录 Cookie 能覆盖当前上游使用的 api.x.com / x.com 接口。
                    extract_url = parsed_url._replace(netloc="x.com").geturl()

            with YoutubeDL(options) as downloader:
                data = downloader.extract_info(extract_url, download=False)

            if attempt:
                attempt.check()
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            attempt = current_attempt()
            if attempt and attempt.proxy and _is_proxy_transport_error(exc):
                attempt.fail_proxy(f"X 平台代理连接失败：{type(exc).__name__}")
            logger.warning("X video extraction failed: %s", exc)
            return {}

    @staticmethod
    def _formats(data):
        formats = data.get("formats") or []
        if not isinstance(formats, list):
            return []
        candidates = []
        for item in formats:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            if item.get("vcodec") == "none":
                continue
            if item.get("ext") not in ("mp4", "webm", "m4v"):
                continue
            if item.get("acodec") == "none":
                continue
            candidates.append(item)

        def quality(item):
            return (
                int(item.get("height") or 0),
                int(item.get("width") or 0),
                float(item.get("tbr") or 0),
                int(item.get("filesize") or item.get("filesize_approx") or 0),
            )

        return sorted(candidates, key=quality, reverse=True)

    def get_real_video_url(self):
        formats = self._formats(self.data)
        if formats:
            return formats[0].get("url")
        direct_url = self.data.get("url")
        if (
            isinstance(direct_url, str)
            and direct_url.startswith(("https://", "http://"))
            and self.data.get("vcodec") != "none"
            and self.data.get("acodec") != "none"
            and self.data.get("ext") in ("mp4", "webm", "m4v")
        ):
            return direct_url
        return None

    def get_title_content(self):
        return self.data.get("title") or self.data.get("description") or None

    def get_description(self):
        return self.data.get("description") or None

    def get_cover_photo_url(self):
        return self.data.get("thumbnail") or None

    def get_author_info(self):
        uploader = self.data.get("uploader") or self.data.get("channel") or ""
        uploader_id = self.data.get("uploader_id") or self.data.get("channel_id") or ""
        avatar = self.data.get("uploader_thumbnail") or self.data.get("channel_thumbnail") or ""
        if not any((uploader, uploader_id, avatar)):
            return None
        return {
            "author": uploader,
            "author_id": str(uploader_id),
            "avatar": avatar,
            "author_url": self.data.get("uploader_url") or self.data.get("channel_url") or "",
        }


class _QuietYtDlpLogger:
    """避免 yt-dlp 将平台响应或调试信息直接写入 Gunicorn 标准输出。"""

    def debug(self, message):
        return None

    def warning(self, message):
        logger.debug("yt-dlp: %s", message)

    def error(self, message):
        logger.warning("yt-dlp: %s", message)


def _is_proxy_transport_error(exc):
    """仅将明确的代理/网络传输故障交给代理池处理，避免误伤有效代理。"""
    pending = [exc]
    seen = set()
    while pending:
        error = pending.pop()
        if error is None or id(error) in seen:
            continue
        seen.add(id(error))
        if type(error).__name__ in {"ProxyError", "TransportError"}:
            return True
        status = getattr(error, "status", None)
        if status in (401, 403, 407, 429) or (
            isinstance(status, int) and status >= 500
        ):
            return True
        pending.extend((getattr(error, "__cause__", None), getattr(error, "__context__", None)))
    return False
