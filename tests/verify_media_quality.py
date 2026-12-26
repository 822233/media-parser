"""真实媒体文件画质验收工具（仅手动运行，不参与服务请求路径）。

默认只解析候选地址；只有显式传入 --download 才会下载。
下载有大小、时长、跳转次数限制，并拒绝非 HTTPS / 非公网目标。
"""
import argparse
import hashlib
import ipaddress
import json
import logging
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.parser_factory import ParserFactory
from utils.web_fetcher import UrlParser, WebFetcher

SAMPLES_PATH = Path(__file__).with_name("live_parser_samples.json")
REDIRECT_CODES = {301, 302, 303, 307, 308}
CHUNK_SIZE = 64 * 1024


class VerificationError(Exception):
    """可归类展示的验证失败。"""


def validate_public_https_url(url):
    """只允许 HTTPS 公网地址，防止诊断工具访问本机或内网服务。"""
    if not isinstance(url, str) or not url.strip():
        raise VerificationError("媒体地址为空")
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() != "https":
            raise VerificationError("媒体地址不是 HTTPS")
        if not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise VerificationError("媒体地址主机名无效")
        if parsed.port not in (None, 443):
            raise VerificationError("媒体地址使用了非标准端口")
        host = parsed.hostname.rstrip(".").lower()
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
            raise VerificationError("拒绝本地域名")
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            addresses = [
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            ]
        if not addresses or any(not address.is_global for address in addresses):
            raise VerificationError("媒体地址解析到非公网 IP")
    except VerificationError:
        raise
    except (ValueError, OSError, socket.gaierror) as exc:
        raise VerificationError(f"媒体地址校验失败：{type(exc).__name__}") from exc
    return parsed


def create_media_session():
    """创建不继承解析器登录态的独立 CDN 会话。"""
    session = requests.Session()
    session.trust_env = False
    session.cookies.clear()
    return session


def download_bounded(url, session, headers, output_path, max_bytes, timeout, max_redirects=5):
    """手动跟随受限 HTTPS 跳转，并按块下载；不会把签名 URL 写入日志。"""
    current_url = url
    deadline = time.monotonic() + timeout
    total = 0
    digest = hashlib.sha256()
    source_headers = headers or {}
    safe_headers = {
        key: value for key, value in source_headers.items()
        if key.lower() in {"user-agent", "accept", "accept-language"}
    }
    # 不转发 Cookie、Authorization 或含分享令牌的完整 Referer 到媒体 CDN。
    referer = next((value for key, value in source_headers.items() if key.lower() == "referer"), None)
    if referer:
        referer_url = urlparse(referer)
        if referer_url.scheme == "https" and referer_url.hostname:
            safe_headers["Referer"] = f"https://{referer_url.hostname}/"
    session.trust_env = False

    for redirect_index in range(max_redirects + 1):
        parsed = validate_public_https_url(current_url)
        request_headers = dict(safe_headers)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise VerificationError("下载超过总时间限制")

        response = session.get(
            current_url,
            headers=request_headers,
            stream=True,
            allow_redirects=False,
            timeout=(min(10, remaining), min(15, remaining)),
        )
        try:
            if response.status_code in REDIRECT_CODES:
                location = response.headers.get("Location")
                if not location or redirect_index >= max_redirects:
                    raise VerificationError("媒体地址跳转次数超限或缺少 Location")
                current_url = urljoin(current_url, location)
                continue
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > max_bytes:
                        raise VerificationError("媒体文件超过大小限制")
                except ValueError:
                    pass
            with open(output_path, "wb") as target:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if time.monotonic() > deadline:
                        raise VerificationError("下载超过总时间限制")
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise VerificationError("媒体文件超过大小限制")
                    target.write(chunk)
                    digest.update(chunk)
            if total == 0:
                raise VerificationError("下载结果为空")
            return {"bytes": total, "sha256": digest.hexdigest(), "host": parsed.hostname}
        finally:
            response.close()
    raise VerificationError("媒体地址跳转次数超限")


def probe_media(path, ffprobe="ffprobe", timeout=25):
    """读取真实容器与视频流元数据；ffprobe 超时或失败时不伪造结果。"""
    command = [
        ffprobe, "-v", "error", "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,width,height,"
        "avg_frame_rate,r_frame_rate,bit_rate,pix_fmt,color_transfer,color_primaries,color_space:"
        "stream_disposition=attached_pic",
        "-of", "json", str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise VerificationError("未找到 ffprobe，请先安装 FFmpeg") from exc
    except subprocess.TimeoutExpired as exc:
        raise VerificationError("ffprobe 分析超时") from exc
    if result.returncode != 0:
        raise VerificationError("ffprobe 无法识别文件：" + (result.stderr or "").strip()[:300])
    try:
        data = json.loads(result.stdout)
    except (TypeError, ValueError) as exc:
        raise VerificationError("ffprobe 返回了无效 JSON") from exc
    streams = data.get("streams") or []
    # MP4/MOV 可能先列出封面图（attached_pic）；不能把封面尺寸当成视频分辨率。
    video = next(
        (
            item for item in streams
            if item.get("codec_type") == "video"
            and not (item.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    if not video or not video.get("width") or not video.get("height"):
        raise VerificationError("文件中没有有效视频流或缺少真实宽高")
    return {
        "format": (data.get("format") or {}).get("format_name"),
        "duration_seconds": (data.get("format") or {}).get("duration"),
        "file_size_bytes": Path(path).stat().st_size,
        "width": video.get("width"),
        "height": video.get("height"),
        "codec": video.get("codec_name"),
        "pixel_format": video.get("pix_fmt"),
        "avg_frame_rate": video.get("avg_frame_rate"),
        "bit_rate": video.get("bit_rate"),
        "color_transfer": video.get("color_transfer"),
        "color_primaries": video.get("color_primaries"),
        "color_space": video.get("color_space"),
    }


def verify_case(case, args):
    platform = case["platform"]
    pattern = case.get("pattern", "标准链接")
    source_url = case.get("url", "")
    if not source_url:
        return {"status": "MISSING", "platform": platform, "pattern": pattern, "reason": "未配置真实链接"}
    try:
        real_url = WebFetcher.fetch_redirect_url(source_url)
        if not real_url:
            raise VerificationError("无法获取或识别分享链接")
        if UrlParser.get_platform(real_url) != platform:
            raise VerificationError("分享链接的平台识别结果不一致")
        parser = ParserFactory.create_parser(platform, real_url)
        video_url = parser.get_real_video_url()
        if not video_url:
            videos = parser.get_video_list() or []
            video_url = next((item for item in videos if isinstance(item, str) and item.startswith("https://")), None)
        if not video_url:
            raise VerificationError("解析器没有返回可用视频地址")
        parsed = urlparse(video_url)
        result = {
            "status": "PARSED_NOT_DOWNLOADED" if not args.download else "PENDING",
            "platform": platform,
            "pattern": pattern,
            "selected_media_host": parsed.hostname,
            "downloaded": False,
        }
        if not args.download:
            return result
        with tempfile.TemporaryDirectory(prefix="media-parser-verify-") as temp_dir:
            media_path = Path(temp_dir) / "sample.media"
            # 绝不复用 parser.session：它可能携带平台登录 Cookie。
            with create_media_session() as media_session:
                download_info = download_bounded(
                    video_url, media_session, parser.headers, media_path,
                    max_bytes=args.max_bytes, timeout=args.timeout,
                )
            result["download"] = download_info
            result["probe"] = probe_media(media_path, ffprobe=args.ffprobe)
            result["downloaded"] = True
            result["status"] = "PASSED"
        return result
    except Exception as exc:
        # 不把异常中可能包含的签名 URL、Cookie 或查询参数写入报告。
        detail = "网络请求失败" if isinstance(exc, requests.RequestException) else "验证步骤发生异常"
        return {
            "status": "UNVERIFIED",
            "platform": platform,
            "pattern": pattern,
            "reason": f"{type(exc).__name__}: {detail}",
        }


def main():
    ParserFactory._discover()
    parser = argparse.ArgumentParser(description="解析真实视频并使用 ffprobe 验收下载文件画质")
    parser.add_argument("--platform", action="append", help="只验证指定平台，可重复传入")
    parser.add_argument("--limit", type=int, default=1, help="每个平台最多验证多少条（默认 1）")
    parser.add_argument("--download", action="store_true", help="明确启用真实媒体下载；默认只解析地址")
    parser.add_argument("--max-bytes", type=int, default=50 * 1024 * 1024, help="每个文件最大字节数（默认 50 MiB）")
    parser.add_argument("--timeout", type=int, default=45, help="单个文件下载总时间上限（秒，默认 45）")
    parser.add_argument("--ffprobe", default="ffprobe", help="ffprobe 可执行文件路径")
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 10:
        parser.error("--limit 必须在 1 到 10 之间")
    if args.max_bytes < 1024 * 1024 or args.max_bytes > 500 * 1024 * 1024:
        parser.error("--max-bytes 必须在 1 MiB 到 500 MiB 之间")
    if args.timeout < 5 or args.timeout > 180:
        parser.error("--timeout 必须在 5 到 180 秒之间")

    cases = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))["cases"]
    if args.platform:
        requested = set(args.platform)
        cases = [item for item in cases if item.get("platform") in requested]
        missing = requested - {item.get("platform") for item in cases}
        if missing:
            parser.error("样例清单中不存在平台：" + ", ".join(sorted(missing)))
    selected = []
    counts = {}
    for case in cases:
        platform = case.get("platform", "未知")
        if case.get("status") == "expired":
            continue
        counts[platform] = counts.get(platform, 0)
        if counts[platform] < args.limit:
            selected.append(case)
            counts[platform] += 1

    results = [verify_case(case, args) for case in selected]

    summary = {}
    for result in results:
        status = result["status"]
        summary[status] = summary.get(status, 0) + 1
    print(json.dumps({"download_enabled": args.download, "limits": {
        "max_bytes_per_file": args.max_bytes, "timeout_seconds": args.timeout,
        "max_samples_per_platform": args.limit,
    }, "summary": summary, "results": results}, ensure_ascii=False, indent=2))
    if summary.get("UNVERIFIED", 0):
        raise SystemExit(1)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    main()
