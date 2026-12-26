"""人工执行的真实链接解析验证工具；不参与 unittest 自动发现。"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import logging
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.parser_factory import ParserFactory
from src.utils.video_quality import select_best_video_candidate
from src.utils.cookie_manager import get_platform_cookie
from utils.web_fetcher import UrlParser, WebFetcher


SAMPLES_PATH = Path(__file__).with_name("live_parser_samples.json")


def _normalize_quality_url(url):
    """归一化媒体 URL 的协议与主机大小写，避免把 // CDN 地址误判为不同流。"""
    if not isinstance(url, str) or not url.strip():
        return None
    from urllib.parse import urlsplit

    value = url.strip()
    if value.startswith("//"):
        value = "https:" + value
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return value
        port = parsed.port
        host = parsed.hostname.lower()
        if port and not ((parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)):
            host = f"{host}:{port}"
        return (host, parsed.path, parsed.query)
    except ValueError:
        return value


def _quality_urls_match(left, right):
    normalized_left = _normalize_quality_url(left)
    return normalized_left is not None and normalized_left == _normalize_quality_url(right)


def load_cases():
    return json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))["cases"]


def collect_media(parser):
    def call(method_name, default):
        try:
            return getattr(parser, method_name)()
        except NotImplementedError:
            return default
        except Exception:
            return default

    video_url = call("get_real_video_url", None)
    video_list = call("get_video_list", [])
    image_list = call("get_image_list", [])
    return {
        "video": bool(video_url or video_list),
        "audio": bool(call("get_audio_url", None)),
        "cover": bool(call("get_cover_photo_url", None)),
        "title": bool(call("get_title_content", "") or call("get_description", "")),
        "author": bool(call("get_author_info", {})),
        "images": bool(image_list),
        "live_media": any(
            isinstance(item, dict) and item.get("live_photo_url") for item in image_list
        ),
    }


def collect_quality_report(parser, platform):
    """输出解析器实际候选中的最高画质元数据；不下载视频文件。"""
    candidates = []
    if platform == "抖音":
        data = getattr(parser, "data", {}) or {}
        detail = data.get("aweme_detail") or {}
        if not detail and getattr(parser, "is_collection", False):
            items = data.get("aweme_list") or []
            detail = items[0] if items else {}
        if not detail and getattr(parser, "is_lvdetail", False):
            detail = data.get("episode_info") or {}
        video = detail.get("video") or {}
        # 图文笔记可能带封面/预览地址，但没有视频码率流；解析器会按图文规则返回 None。
        # 不应把预览地址当成最终视频候选并报告“选流不一致”。
        if (
            (detail.get("images") or detail.get("image_list") or detail.get("media_type") == 2)
            and not (video.get("bit_rate") or [])
        ):
            return "图文作品（无视频码率流）；解析器按图文规则不返回视频地址"
        for item in video.get("bit_rate") or []:
            if not isinstance(item, dict):
                continue
            play_addr = item.get("play_addr") or {}
            url = parser._extract_best_url_from_play_addr(play_addr)
            if not url:
                continue
            is_h265 = item.get("is_h265")
            candidates.append({
                "url": url,
                "width": play_addr.get("width") or item.get("width"),
                "height": play_addr.get("height") or item.get("height"),
                "bit_rate": item.get("bit_rate"),
                "data_size": play_addr.get("data_size") or item.get("data_size"),
                "rank": item.get("quality_type") or play_addr.get("quality_type"),
                "is_h265": is_h265,
                "codec": "h265" if str(is_h265 or "0").lower() in ("1", "true", "yes") else "h264",
            })

        if not candidates:
            dynamic = (video.get("videoModel") or {}).get("dynamicVideo") or (video.get("video_model") or {}).get("dynamic_video") or {}
            dynamic_items = (
                dynamic.get("dynamic_video_list") or dynamic.get("dynamicVideoList") or []
            ) if isinstance(dynamic, dict) else []
            for item in dynamic_items:
                if not isinstance(item, dict):
                    continue
                meta = item.get("video_meta") or {}
                url = item.get("main_url") or item.get("backup_url")
                if url:
                    candidate = dict(meta) if isinstance(meta, dict) else {}
                    candidate.update({
                        "url": url,
                        "codec": (meta.get("codec_type") or "unknown").lower() if isinstance(meta, dict) else "unknown",
                        "bitrate": (meta.get("bitrate") or 0) if isinstance(meta, dict) else 0,
                    })
                    candidates.append(candidate)

        if not candidates:
            for fallback_key in ("play_addr_h264", "play_addr", "play_addr_265"):
                play_addr = video.get(fallback_key)
                if not isinstance(play_addr, dict):
                    continue
                url = parser._extract_best_url_from_play_addr(play_addr)
                if not url:
                    continue
                candidate = dict(play_addr)
                candidate["url"] = url
                candidate["codec"] = "h265" if fallback_key == "play_addr_265" else "h264"
                candidates.append(candidate)

        if not candidates:
            selected_url = parser.get_real_video_url()
            download_addr = video.get("download_addr") or {}
            return (
                f"未暴露可排序 bit_rate/dynamicVideo/play_addr 候选；"
                f"video_keys={sorted(video)}；download_addr_keys={sorted(download_addr) if isinstance(download_addr, dict) else []}；"
                f"当前地址={'已取得' if selected_url else '缺失'}"
            )
    elif platform == "小红书":
        video_info = (getattr(parser, "note_data", {}) or {}).get("video") or {}
        if not isinstance(video_info, dict):
            return None
        consumer = video_info.get("consumer") or {}
        origin_key = (
            consumer.get("originVideoKey") or consumer.get("origin_video_key")
            or video_info.get("originVideoKey") or video_info.get("origin_video_key")
        ) if isinstance(consumer, dict) else None
        if origin_key:
            return "已选 originVideoKey 原画源（平台未提供该地址的分辨率元数据）"
        media_v2_str = video_info.get("mediaV2")
        if isinstance(media_v2_str, str):
            try:
                mv2 = json.loads(media_v2_str)
                opaque1 = (mv2.get("video") or {}).get("opaque1") or {}
                for key in ("hd_screencast_stream", "default_screencast_stream"):
                    url = opaque1.get(key)
                    if url:
                        candidates.append({"url": parser._ensure_https(url)})
            except (TypeError, ValueError):
                pass
        stream = (video_info.get("media") or {}).get("stream") or video_info.get("stream") or {}
        for codec_name in ("h264", "h265", "av1"):
            for item in stream.get(codec_name) or []:
                if not isinstance(item, dict) or not item.get("masterUrl"):
                    continue
                candidates.append({
                    "url": parser._ensure_https(item["masterUrl"]),
                    "width": item.get("width"),
                    "height": item.get("height"),
                    "fps": item.get("fps"),
                    "bitrate": item.get("videoBitrate") or item.get("avgBitrate"),
                    "filesize": item.get("size"),
                    "codec": codec_name,
                })
    elif platform == "快手":
        page_type = getattr(parser, "page_type", "")
        if page_type == "GRAPHQL":
            photo = (getattr(parser, "structured_data", {}) or {}).get("photo") or {}
            candidates.extend(parser._collect_url_candidates(photo.get("mainMvUrls")))
            candidates.extend(parser._collect_url_candidates(photo.get("photoUrl")))
            candidates.extend(parser._collect_manifest_candidates(photo.get("manifest") or {}))
        elif page_type == "VIDEO":
            client = getattr(parser, "client", {}) or {}
            if not isinstance(client, dict):
                client = {}
            for key, representation in client.items():
                if not str(key).startswith("VisionVideoSetRepresentation:") or not isinstance(representation, dict):
                    continue
                url = representation.get("url")
                if url:
                    candidate = dict(representation)
                    candidate["url"] = parser._normalize_url(url)
                    candidates.append(candidate)
        else:
            payload = parser._get_atlas_payload()
            photo = payload.get("photo") or {}
            candidates.extend(parser._collect_url_candidates(photo.get("mainMvUrls")))
            candidates.extend(parser._collect_url_candidates(photo.get("photoUrls")))
            candidates.extend(parser._collect_manifest_candidates(photo.get("manifest") or {}))
    elif platform == "微博":
        post_data = getattr(parser, "post_data", {}) or {}
        page_info = post_data.get("page_info") or {}
        if not isinstance(page_info, dict):
            page_info = {}
        media_info = page_info.get("media_info") or {}
        if not isinstance(media_info, dict):
            media_info = {}
        for field in ("mp4_hd_url", "stream_url_hd"):
            url = media_info.get(field)
            if url:
                candidates.append({"url": url, "quality": "hd"})
        urls = post_data.get("urls") or {}
        if isinstance(urls, dict):
            candidates.extend({"url": url, "quality": quality} for quality, url in urls.items() if isinstance(url, str) and url)
        for item in media_info.get("playback_list") or []:
            play_info = item.get("play_info") if isinstance(item, dict) else None
            if isinstance(play_info, dict) and play_info.get("url"):
                candidate = dict(play_info)
                candidate["url"] = play_info["url"]
                candidates.append(candidate)
    elif platform == "AcFun":
        post_data = getattr(parser, "post_data", {}) or {}
        current = post_data.get("currentVideoInfo") or {}
        if not isinstance(current, dict):
            current = {}
        raw = current.get("ksPlayJson")
        if isinstance(raw, str):
            try:
                play_data = json.loads(raw)
            except (TypeError, ValueError):
                play_data = {}
            for adaptation in play_data.get("adaptationSet") or []:
                if not isinstance(adaptation, dict):
                    continue
                for representation in adaptation.get("representation") or []:
                    if not isinstance(representation, dict):
                        continue
                    url = representation.get("url")
                    if not url:
                        backups = representation.get("backupUrl") or []
                        url = next((item for item in backups if isinstance(item, str) and item), None)
                    if url:
                        candidate = dict(representation)
                        candidate["url"] = url
                        candidate["bitrate"] = representation.get("bitrate") or representation.get("avgBitrate") or representation.get("bandwidth")
                        candidate["quality"] = representation.get("quality") or representation.get("qualityLabel") or representation.get("definition")
                        candidates.append(candidate)
    elif platform == "西瓜视频":
        data = getattr(parser, "data", {}) or {}
        vod_data = data.get("vod_data") or {}
        for item in vod_data.get("PlayInfoList") or []:
            if not isinstance(item, dict):
                continue
            url = item.get("MainPlayUrl") or item.get("BackupPlayUrl")
            if url:
                candidate = dict(item)
                candidate["url"] = url
                candidate["bitrate"] = item.get("Bitrate") or item.get("bitrate")
                candidate["quality"] = item.get("Definition") or item.get("definition")
                candidates.append(candidate)
        article_info = data.get("xigua_article_info") or {}
        for item in article_info.get("playUrlList") or []:
            if not isinstance(item, dict):
                continue
            url = item.get("mainUrl") or item.get("backupUrl")
            if url:
                candidate = dict(item)
                candidate["url"] = url
                candidate["bitrate"] = item.get("bitrate") or item.get("Bitrate")
                candidate["quality"] = item.get("definition") or item.get("Definition") or item.get("quality")
                candidates.append(candidate)
        if not candidates:
            return (
                f"未暴露 VOD/文章画质候选；vod_data_keys={sorted(vod_data) if isinstance(vod_data, dict) else []}；"
                f"PlayInfoList={len(vod_data.get('PlayInfoList') or []) if isinstance(vod_data, dict) else 0}"
            )

    best = select_best_video_candidate(candidates)
    if not best:
        return None
    width, height = best.get("width"), best.get("height")
    h265_flag = str(best.get("is_h265", "")).strip().lower() in ("1", "true", "yes", "on")
    codec = best.get("codec") or ("h265" if h265_flag else "h264" if "is_h265" in best else "未知编码")
    bitrate = best.get("bit_rate") or best.get("bitrate") or best.get("Bitrate") or 0
    selected_url = parser.get_real_video_url()
    matched = _quality_urls_match(best.get("url"), selected_url)
    selected_play_uris = []
    if platform == "抖音":
        for address_key in ("play_addr", "play_addr_h264", "play_addr_265"):
            address = video.get(address_key)
            uri = address.get("uri") if isinstance(address, dict) else None
            if isinstance(uri, str) and uri.strip():
                selected_play_uris.append(uri.strip())
    selected_play_uri = bool(
        selected_url and any(uri in selected_url for uri in selected_play_uris)
    )
    download_addr = video.get("download_addr") if platform == "抖音" else None
    download_urls = download_addr.get("url_list") or download_addr.get("download_url_list") or [] if isinstance(download_addr, dict) else []
    download_urls = [item for item in download_urls if isinstance(item, str) and item.strip()] if isinstance(download_urls, list) else []
    selected_download_addr = bool(selected_url and selected_url in download_urls)
    if selected_play_uri:
        source_note = "最终选择 play_addr 原片端点"
    elif matched:
        source_note = "最终选择已排序的清晰度候选"
    elif selected_download_addr:
        source_note = "最终选择 download_addr 兼容回退；需留意该字段可能带水印"
    else:
        source_note = "最终选中地址与已提取候选不一致"
    return (
        f"候选 {len(candidates)} 条，最高 {width or '?'}x{height or '?'} "
        f"{str(codec).upper()}，码率 {bitrate}；{source_note}"
    )


def verify_case(case, include_expired=False):
    platform = case["platform"]
    pattern = case.get("pattern", "标准链接")
    url = case.get("url", "")
    is_marked_expired = case.get("status") == "expired" or case.get("is_expired") is True
    if is_marked_expired and not include_expired:
        reason = case.get("expired_reason") or case.get("note") or "用例已标记为失效/下架"
        return "SKIPPED", platform, pattern, f"跳过已失效用例 ({reason})", url

    if not url:
        return "MISSING", platform, pattern, "未配置真实链接", url
    try:
        real_url = WebFetcher.fetch_redirect_url(url)
        if not real_url:
            cookie_key = {"小红书": "xiaohongshu", "视频号": "wechat_channels", "快手": "kuaishou"}.get(platform)
            if cookie_key and not get_platform_cookie(cookie_key):
                return "UNVERIFIED", platform, pattern, "短链跳转未成功；当前未配置平台 Cookie，无法区分访问风控与链接失效", url
            return "FAILED", platform, pattern, "无法获取或识别分享链接", url
        detected_platform = UrlParser.get_platform(real_url)
        if detected_platform != platform:
            return "FAILED", platform, pattern, f"识别为 {detected_platform or '未知平台'}", url
        parser = ParserFactory.create_parser(platform, real_url)
        found = collect_media(parser)
        expected = case.get("expected_fields", ["title"])
        missing = [field for field in expected if not found.get(field)]
        if missing:
            terminal_detail = getattr(parser, "terminal_error", None) or getattr(parser, "_terminal_filter_detail", None)
            if isinstance(terminal_detail, dict):
                detail_msg = terminal_detail.get("detail_msg") or terminal_detail.get("notice") or "作品已被作者删除或设为私密"
                cookie_key = {"小红书": "xiaohongshu", "视频号": "wechat_channels", "快手": "kuaishou"}.get(platform)
                if cookie_key and not get_platform_cookie(cookie_key) and any(
                    marker in str(detail_msg) for marker in ("安全校验", "Cookie", "登录", "风控")
                ):
                    return "UNVERIFIED", platform, pattern, f"平台访问受登录/风控限制，未配置 Cookie：{detail_msg}", url
                return "EXPIRED", platform, pattern, f"链接已失效: {detail_msg}", url
            api_error = str(getattr(parser, "_last_api_error", "") or "")
            if platform == "抖音" and "403" in api_error and "Uifid Not Found" in api_error:
                return "UNVERIFIED", platform, pattern, (
                    "抖音 Web API 被 ArgusSecurityPlugin 拦截（UIFID 缺失）；"
                    "当前无有效登录/设备凭据，不能据此判定作品失效或解析器故障"
                ), url
            if getattr(parser, "no_media_in_content", False):
                return "EXPIRED", platform, pattern, "分享内容仅为纯文本，未包含媒体资源", url
            cookie_key = {
                "抖音": "douyin",
                "小红书": "xiaohongshu",
                "视频号": "wechat_channels",
                "快手": "kuaishou",
            }.get(platform)
            if cookie_key and not get_platform_cookie(cookie_key):
                return (
                    "UNVERIFIED", platform, pattern,
                    f"缺少字段：{', '.join(missing)}；当前未配置平台 Cookie，无法判定是登录/设备风控还是链接本身失效",
                    url,
                )
            return "FAILED", platform, pattern, f"缺少字段：{', '.join(missing)}", url
        present = ", ".join(name for name, value in found.items() if value)
        detail = f"已取得：{present}"
        quality_report = collect_quality_report(parser, platform)
        if quality_report:
            detail += f"；画质诊断：{quality_report}"
        return "PASSED", platform, pattern, detail, url
    except Exception as exc:
        err_msg = str(exc)
        if "MEDIA_DELETED" in err_msg or "作品权限或已被删除" in err_msg:
            return "EXPIRED", platform, pattern, f"链接已失效: {type(exc).__name__}: {exc}", url
        cookie_key = {
            "抖音": "douyin",
            "小红书": "xiaohongshu",
            "视频号": "wechat_channels",
            "快手": "kuaishou",
        }.get(platform)
        if cookie_key and not get_platform_cookie(cookie_key) and any(
            marker in err_msg for marker in ("Uifid Not Found", "安全校验", "登录已失效", "403")
        ):
            return "UNVERIFIED", platform, pattern, "平台返回登录/设备风控限制，当前未配置有效 Cookie，无法判定链接或解析器故障", url
        return "FAILED", platform, pattern, f"{type(exc).__name__}: {exc}", url


def save_cases(cases_data):
    """回写更新后的用例到 live_parser_samples.json。"""
    raw_content = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))
    raw_content["cases"] = cases_data
    raw_content["total_cases"] = len(cases_data)
    SAMPLES_PATH.write_text(json.dumps(raw_content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    ParserFactory._discover()
    parser = argparse.ArgumentParser(description="一键多形态验证真实分享链接")
    parser.add_argument("--platform", action="append", help="仅验证指定平台；可重复传入")
    parser.add_argument("--list-missing", action="store_true", help="仅列出缺少链接的平台")
    parser.add_argument("--include-expired", action="store_true", help="强制包含标记为失效的用例一起运行")
    parser.add_argument("--auto-mark-expired", action="store_true", help="自动将检测到已失效的用例标记为 status=expired")
    parser.add_argument("--limit", type=int, default=0, help="限制每个平台运行的最大用例数 (默认全部)")
    parser.add_argument("--workers", type=int, default=20, help="并发线程数 (默认 20，0 表示单线程顺序执行)")
    parser.add_argument("--summary-only", action="store_true", help="仅输出最终汇总，适合全量回归")
    args = parser.parse_args()
    if args.summary_only:
        logging.disable(logging.CRITICAL)

    all_cases = load_cases()
    cases = all_cases
    if args.platform:
        requested = set(args.platform)
        cases = [case for case in cases if case["platform"] in requested]
        unknown = requested - {case["platform"] for case in cases}
        if unknown:
            parser.error(f"样例清单中不存在平台：{', '.join(sorted(unknown))}")
    if args.list_missing:
        for case in cases:
            if not case.get("url"):
                print(f"MISSING  {case['platform']}: {case['note']}", flush=True)
        return

    if args.limit > 0:
        limited_cases = []
        counts = {}
        for case in cases:
            p = case["platform"]
            counts[p] = counts.get(p, 0) + 1
            if counts[p] <= args.limit:
                limited_cases.append(case)
        cases = limited_cases

    platform_count = len(set(c["platform"] for c in cases))
    print(f"🧪 开始执行 {platform_count} 平台自动化多形态链接验证 (共 {len(cases)} 条用例, 线程数: {args.workers if args.workers > 0 else 1})...\n", flush=True)
    
    results = []
    status_icons = {
        "PASSED": "✅ PASSED  ",
        "FAILED": "❌ FAILED  ",
        "EXPIRED": "⚠️ EXPIRED ",
        "SKIPPED": "⚪ SKIPPED ",
        "MISSING": "⚪ MISSING ",
        "UNVERIFIED": "🟡 UNVERIFIED",
    }

    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_case = {executor.submit(verify_case, case, args.include_expired): case for case in cases}
            for future in as_completed(future_to_case):
                try:
                    res = future.result()
                except Exception as exc:
                    c = future_to_case[future]
                    res = ("FAILED", c["platform"], c.get("pattern", ""), f"{type(exc).__name__}: {exc}", c.get("url", ""))
                results.append(res)
                status, platform, pattern, detail, url = res
                status_tag = status_icons.get(status, f"[{status}]")
                if not args.summary_only:
                    print(f"{status_tag} [{platform:<6}] ({pattern[:25]}): {detail}", flush=True)
    else:
        for case in cases:
            res = verify_case(case, args.include_expired)
            results.append(res)
            status, platform, pattern, detail, url = res
            status_tag = status_icons.get(status, f"[{status}]")
            if not args.summary_only:
                print(f"{status_tag} [{platform:<6}] ({pattern[:25]}): {detail}", flush=True)

    summary = {status: sum(1 for result in results if result[0] == status) for status in ("PASSED", "FAILED", "EXPIRED", "SKIPPED", "MISSING", "UNVERIFIED")}
    print("\n" + "=" * 60, flush=True)
    print("📊 验证汇总：" + ", ".join(f"{key}={value}" for key, value in summary.items() if value > 0 or key in ("PASSED", "FAILED")), flush=True)
    
    active_total = summary["PASSED"] + summary["FAILED"] + summary["EXPIRED"] + summary["MISSING"]
    if active_total > 0:
        pass_rate = (summary["PASSED"] / active_total) * 100
        print(f"🎯 已验证用例通过率：{pass_rate:.1f}% ({summary['PASSED']}/{active_total})", flush=True)
    coverage_total = active_total + summary["SKIPPED"] + summary["UNVERIFIED"]
    if coverage_total > 0:
        judged = active_total + summary["SKIPPED"]
        print(
            f"⚠️ 验证覆盖率：{judged / coverage_total * 100:.1f}%"
            f"（已判定 {judged}/{coverage_total}，未验证 {summary['UNVERIFIED']}）",
            flush=True,
        )
    if summary.get("SKIPPED", 0) > 0:
        print(f"💡 已跳过失效/下架用例: {summary['SKIPPED']} 条 (传入 --include-expired 可强制测试)", flush=True)
    if summary.get("UNVERIFIED", 0) > 0:
        print(f"🔐 未验证用例: {summary['UNVERIFIED']} 条（缺少平台登录凭据或设备标识）", flush=True)
    
    if args.summary_only or summary.get("FAILED", 0) > 0 or summary.get("EXPIRED", 0) > 0:
        failures = [result for result in results if result[0] in ("FAILED", "EXPIRED")]
        if failures:
            print("\n🚨 需关注/异常用例：", flush=True)
            for status, platform, pattern, detail, url in failures:
                print(f"- [{status}] [{platform}] {pattern}: {detail} -> {url}", flush=True)

    if args.auto_mark_expired and summary.get("EXPIRED", 0) > 0:
        expired_urls = {res[4]: res[3] for res in results if res[0] == "EXPIRED" and res[4]}
        marked_count = 0
        for case in all_cases:
            case_url = case.get("url")
            if case_url in expired_urls and case.get("status") != "expired":
                case["status"] = "expired"
                case["expired_reason"] = expired_urls[case_url]
                marked_count += 1
        if marked_count > 0:
            save_cases(all_cases)
            print(f"\n💾 已自动将 {marked_count} 条失效链接标记为 status='expired' 并持久化回用例库。", flush=True)

    print("=" * 60, flush=True)


if __name__ == "__main__":
    main()
