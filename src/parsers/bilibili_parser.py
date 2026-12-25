from src.parser_factory import register_parser
import base64
import functools
import hashlib
import json
import math
import random
import re
import string
import time
from urllib.parse import urlencode

import requests

from configs.general_constants import USER_AGENT_PC
from configs.logging_config import get_logger
from src.parsers.base_parser import BaseParser
from src.utils.cookie_manager import get_platform_cookie
from utils.web_fetcher import UrlParser

logger = get_logger(__name__)


@register_parser("哔哩哔哩")
class BilibiliParser(BaseParser):
    """通过 B 站官方 API 获取 MP4 直链；可选返回 DASH 音视频分轨候选。"""

    API_VIEW = "https://api.bilibili.com/x/web-interface/view"
    API_PLAYURL = "https://api.bilibili.com/x/player/playurl"
    API_WBI_PLAYURL = "https://api.bilibili.com/x/player/wbi/playurl"
    API_NAV = "https://api.bilibili.com/x/web-interface/nav"
    WBI_MIXIN_KEY_ENC_TAB = (
        46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43,
        5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16,
        24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59,
        6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
    )
    API_PGC_PLAYURL = "https://api.bilibili.com/pgc/player/web/playurl"
    API_DYNAMIC_DETAIL = "https://api.bilibili.com/x/polymer/web-dynamic/v1/detail"
    API_SEASON_VIEW = "https://api.bilibili.com/pgc/view/web/season"
    SHORT_LINK_DOMAINS_RE = r"(?:b23\.tv|bili2233\.cn|bili22\.cn|bili23\.cn|bili33\.cn)"

    def __init__(self, real_url):
        super().__init__(real_url)
        self.headers = {
            "User-Agent": random.choice(USER_AGENT_PC),
            "Referer": "https://www.bilibili.com/",
        }
        # B站 web-interface/view 接口对浏览器标识在特定网络环境下会返回 412，单独使用客户端标识
        self.view_headers = {
            "User-Agent": "okhttp/4.9.3",
            "Referer": "https://www.bilibili.com/",
        }
        self.bvid = self._extract_bvid(real_url)
        self.aid = self._extract_aid(real_url) if not self.bvid else None
        self.ep_id = self._extract_ep_id(real_url)
        self.season_id = self._extract_season_id(real_url) if not self.ep_id else None
        self.dynamic_id = None if (self.bvid or self.aid or self.ep_id or self.season_id) else self._extract_dynamic_id(real_url)
        self.dynamic_info = {}
        self.season_info = {}
        self.bangumi_ep_info = {}

        if self.ep_id or self.season_id:
            self.season_info = self._fetch_season_info(self.ep_id, self.season_id)
            if self.season_info:
                all_eps = list(self.season_info.get("episodes", []))
                for sec in self.season_info.get("section", []):
                    all_eps.extend(sec.get("episodes", []))
                if self.ep_id:
                    self.bangumi_ep_info = next((e for e in all_eps if str(e.get("id")) == str(self.ep_id)), {})
                if not self.bangumi_ep_info and all_eps:
                    self.bangumi_ep_info = all_eps[0]
                if self.bangumi_ep_info.get("bvid"):
                    self.bvid = self.bangumi_ep_info.get("bvid")

        if not self.bvid and self.dynamic_id:
            self.dynamic_info = self._fetch_dynamic_info(self.dynamic_id)
            if bvid := self._extract_bvid_from_dynamic(self.dynamic_info):
                self.bvid = bvid

        self.video_info = self._fetch_video_info() if (self.bvid or self.aid) else {}
        self._play_info_by_cid = {}
        self._dash_info_by_cid = {}
        self._wbi_key = None
        self._wbi_key_expires_at = 0

    @staticmethod
    def _extract_bvid(url):
        """从 URL 中提取 BV 号，例如 ``BV1df421v7xm``。"""
        match = re.search(r"(BV[a-zA-Z0-9]+)", url or "")
        if match:
            return match.group(1)
        return None

    @staticmethod
    def _extract_aid(url):
        """从 URL 中提取 AV 号，例如 ``av117586188636547`` 或 ``aid=123``。"""
        match = re.search(rf"(?:/video/av|{BilibiliParser.SHORT_LINK_DOMAINS_RE}/av|aid=)(\d+)", url or "", re.IGNORECASE)
        if match:
            return match.group(1)
        return None

    @staticmethod
    def _extract_ep_id(url):
        """从 URL 中提取番剧/剧集 EP 号，例如 ``ep1231565``。"""
        match = re.search(rf"(?:bangumi/play/ep|{BilibiliParser.SHORT_LINK_DOMAINS_RE}/ep|ep_id=)(\d+)", url or "")
        if match:
            return match.group(1)
        return None

    @staticmethod
    def _extract_season_id(url):
        """从 URL 中提取番剧 Season ID，例如 ``ss12345``。"""
        match = re.search(rf"(?:bangumi/play/ss|{BilibiliParser.SHORT_LINK_DOMAINS_RE}/ss|season_id=)(\d+)", url or "")
        if match:
            return match.group(1)
        return None

    def _fetch_season_info(self, ep_id=None, season_id=None):
        """通过 PGC API 获取番剧/剧集 Season 详情。"""
        params = {}
        if ep_id:
            params["ep_id"] = ep_id
        elif season_id:
            params["season_id"] = season_id
        else:
            return {}

        try:
            response = self.session.get(
                self.API_SEASON_VIEW,
                params=params,
                headers=self.headers,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("code") == 0:
                return result.get("result") or {}
            logger.warning("B站 PGC 接口返回错误: %s", result)
        except Exception as error:
            logger.error("B站 PGC 接口请求失败: %s", error)
        return {}

    @staticmethod
    def _extract_dynamic_id(url):
        """从 URL 中提取动态/Opus ID。"""
        match = re.search(r"(?:t\.bilibili\.com/|opus/|dynamic_id=)(\d{17,20})", url or "")
        if match:
            return match.group(1)
        logger.error("无法从 URL 中提取 BV 号或动态 ID: %s", url)
        return None

    def _fetch_dynamic_info(self, dynamic_id):
        """通过动态 API 获取动态详情。"""
        if not dynamic_id:
            return {}
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Referer": "https://t.bilibili.com/",
            }
            response = self.session.get(
                self.API_DYNAMIC_DETAIL,
                params={"id": dynamic_id},
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as error:
            logger.error("B站动态 API 请求失败: %s", error)
            return {}

        if result.get("code") == 0:
            return result.get("data", {}).get("item") or {}
        code = result.get("code")
        msg = result.get("message") or ""
        if code in (4101152, 4101153) or "不可见" in msg or "不存在" in msg:
            self.terminal_error = {
                "error_code": "MEDIA_DELETED_OR_PRIVATE",
                "detail_msg": "该B站动态不存在、已被删除或不可见",
            }
        logger.error(
            "B站动态 API 返回错误: code=%s, message=%s",
            result.get("code"),
            result.get("message"),
        )
        return {}

    @staticmethod
    def _extract_bvid_from_dynamic(dynamic_info):
        """从动态详情数据中提取关联的视频 BV 号。"""
        major = (
            dynamic_info.get("modules", {})
            .get("module_dynamic", {})
            .get("major", {})
        )
        if major.get("type") == "MAJOR_TYPE_ARCHIVE":
            return major.get("archive", {}).get("bvid")
        return None

    def _fetch_video_info(self):
        if not self.bvid and not getattr(self, "aid", None):
            return {}
        params = {"bvid": self.bvid} if self.bvid else {"aid": self.aid}
        try:
            response = self.session.get(
                self.API_VIEW,
                params=params,
                headers=self.view_headers,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as error:
            logger.error("B站 API 视频信息请求失败: %s", error)
            return {}

        if result.get("code") == 0:
            data = result.get("data") or {}
            if not self.bvid and data.get("bvid"):
                self.bvid = data["bvid"]
            return data

        code = result.get("code")
        msg = result.get("message") or ""
        if code in (62002, 62004, -404) or "不可见" in msg or "不存在" in msg:
            self.terminal_error = {
                "error_code": "MEDIA_DELETED_OR_PRIVATE",
                "detail_msg": "该B站稿件不存在、已被作者删除或不可见",
            }
        logger.error(
            "B站 API 返回错误: code=%s, message=%s",
            code,
            msg,
        )
        return {}

    def _fetch_play_info(self, cid):
        """获取包含音视频的 durl 单文件流，不下载或转封装媒体。"""
        if not cid:
            return {}
        if cid in self._play_info_by_cid:
            return self._play_info_by_cid[cid]

        # 1. 优先尝试番剧 / PGC 播放地址接口
        if self.bangumi_ep_info or self.season_info:
            try:
                ep_id = self.bangumi_ep_info.get("id") or self.ep_id
                params = {
                    "otype": "json",
                    "qn": 80,
                    "fnval": 1,
                    "cid": cid,
                }
                if ep_id:
                    params["ep_id"] = ep_id
                if self.bvid:
                    params["bvid"] = self.bvid
                response = self.session.get(
                    self.API_PGC_PLAYURL,
                    params=params,
                    headers=self.headers,
                    timeout=10,
                )
                response.raise_for_status()
                result = response.json()
                if result.get("code") == 0:
                    play_info = result.get("result") or result.get("data") or {}
                    if play_info.get("durl"):
                        self._play_info_by_cid[cid] = play_info
                        return play_info
            except Exception as error:
                logger.warning("B站 PGC 播放接口请求失败: %s", error)

        # 2. 常规 UGC 视频播放接口
        if not self.bvid:
            return {}

        try:
            response = self.session.get(
                self.API_PLAYURL,
                params={
                    "otype": "json",
                    "fnver": 0,
                    "fnval": 3,
                    "player": 3,
                    "qn": 112,
                    "bvid": self.bvid,
                    "cid": cid,
                    "platform": "html5",
                    "high_quality": 1,
                },
                headers=self.headers,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as error:
            logger.error("B站 API 播放地址请求失败: %s", error)
            return {}

        if result.get("code") != 0:
            code = result.get("code")
            if code == 87008 or "充电" in str(result.get("message")):
                self.terminal_error = {
                    "error_code": "MEDIA_DELETED_OR_PRIVATE",
                    "detail_msg": "该视频为B站充电专属或付费视频，无法直接提取",
                }
            logger.error(
                "B站 API playurl 返回错误: code=%s, message=%s",
                result.get("code"),
                result.get("message"),
            )
            return {}

        play_info = result.get("data") or {}
        self._play_info_by_cid[cid] = play_info
        return play_info

    def _get_wbi_key(self, headers=None):
        """按 yt-dlp 的 WBI 实现获取并缓存签名密钥（上游采用 Unlicense）。

        上游参考：yt-dlp/yt-dlp，yt_dlp/extractor/bilibili.py。
        """

        if self._wbi_key and time.time() < self._wbi_key_expires_at:
            return self._wbi_key

        response = self.session.get(
            self.API_NAV, headers=headers or self.headers, timeout=10
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("B站 WBI 导航接口响应格式无效")
        # 匿名 nav 常返回 code=-101，但 data.wbi_img 仍包含有效签名材料。
        # 只以 wbi_img 字段是否完整作为判断依据，不要求登录成功码为 0。
        data = payload.get("data") or {}
        wbi_img = data.get("wbi_img") if isinstance(data, dict) else None
        wbi_img = wbi_img or {}
        if not isinstance(wbi_img, dict):
            raise ValueError("B站 WBI 导航接口缺少 wbi_img")
        filenames = []
        for key in ("img_url", "sub_url"):
            value = wbi_img.get(key)
            if not isinstance(value, str) or not value:
                raise ValueError("B站 WBI 密钥字段缺失")
            filenames.append(value.rsplit("/", 1)[-1].split(".", 1)[0])
        source = "".join(filenames)
        if len(source) < 64:
            raise ValueError("B站 WBI 密钥长度无效")
        self._wbi_key = "".join(
            source[index] for index in self.WBI_MIXIN_KEY_ENC_TAB
        )[:32]
        self._wbi_key_expires_at = time.time() + 30
        return self._wbi_key

    @staticmethod
    @functools.cache
    def __screen_dimensions():
        dimensions, weights = zip(
            ((1920, 1080), 18),
            ((1366, 768), 18),
            ((1536, 864), 17),
            ((1280, 720), 8),
            ((2560, 1440), 7),
            ((1440, 900), 5),
            ((1600, 900), 5),
            strict=True,
        )
        return random.choices(dimensions, weights=weights)[0]

    @property
    def _wbi_dm_params(self):
        """复用 yt-dlp 的 B 站播放请求 dm 参数，降低匿名/登录态请求被降级的概率。"""
        def get_wh(width, height):
            rnd = math.floor(114 * random.random())
            return [
                2 * width + 2 * height + 3 * rnd,
                4 * width - height + rnd,
                rnd,
            ]

        def get_of(scroll_top, scroll_left=0):
            rnd = math.floor(514 * random.random())
            return [
                3 * scroll_top + 2 * scroll_left + rnd,
                4 * scroll_top - 4 * scroll_left + 2 * rnd,
                rnd,
            ]

        return {
            "dm_img_list": "[]",
            "dm_img_str": base64.b64encode(
                "".join(random.choices(string.printable, k=random.randint(16, 64))).encode()
            )[:-2].decode(),
            "dm_cover_img_str": base64.b64encode(
                "".join(random.choices(string.printable, k=random.randint(32, 128))).encode()
            )[:-2].decode(),
            "dm_img_inter": json.dumps(
                {
                    "ds": [],
                    "wh": get_wh(*self.__screen_dimensions()),
                    "of": get_of(random.randint(0, 100)),
                },
                separators=(",", ":"),
            ),
        }

    def _sign_wbi_params(self, params, headers=None):
        """对 B 站 WBI 请求参数排序、清理并生成 w_rid。"""
        signed = {
            key: "".join(
                char for char in str(value) if char not in "!'()*"
            )
            for key, value in sorted({**params, "wts": int(time.time())}.items())
        }
        query = urlencode(signed)
        signed["w_rid"] = hashlib.md5(
            f"{query}{self._get_wbi_key(headers=headers)}".encode("utf-8")
        ).hexdigest()
        return signed

    def _fetch_dash_info(self, cid):
        """按需获取 B 站 DASH 分轨信息；不改变现有 durl MP4 请求与缓存。"""
        if not cid:
            return {}
        if cid in self._dash_info_by_cid:
            return self._dash_info_by_cid[cid]

        # 仅在显式请求分轨时读取 B 站登录凭据，不影响默认解析。
        dash_headers = dict(self.headers)
        bilibili_cookie = get_platform_cookie("bilibili")
        if bilibili_cookie:
            dash_headers["Cookie"] = bilibili_cookie

        # 番剧优先使用 PGC 播放接口；保留无 BVID 的剧集解析能力。
        if self.bangumi_ep_info or self.season_info:
            try:
                ep_id = self.bangumi_ep_info.get("id") or self.ep_id
                params = {
                    "otype": "json",
                    "qn": 80,
                    "fnver": 0,
                    "fnval": 4048,
                    "fourk": 1,
                    "cid": cid,
                }
                if ep_id:
                    params["ep_id"] = ep_id
                if self.bvid:
                    params["bvid"] = self.bvid
                response = self.session.get(
                    self.API_PGC_PLAYURL,
                    params=params,
                    headers=dash_headers,
                    timeout=10,
                )
                response.raise_for_status()
                result = response.json()
                if isinstance(result, dict) and result.get("code") == 0:
                    pgc_info = result.get("result") or result.get("data") or {}
                    if isinstance(pgc_info, dict) and pgc_info.get("dash"):
                        self._dash_info_by_cid[cid] = pgc_info
                        return pgc_info
                else:
                    logger.warning(
                        "B站 PGC DASH API 返回错误: code=%s, message=%s",
                        result.get("code") if isinstance(result, dict) else None,
                        result.get("message") if isinstance(result, dict) else None,
                    )
            except Exception as error:
                logger.warning("B站 PGC DASH 接口请求失败: %s", error)

        if not self.bvid:
            self._dash_info_by_cid[cid] = {}
            return {}

        params = {
            "fnver": 0,
            "fnval": 4048,
            "fourk": 1,
            "bvid": self.bvid,
            "cid": cid,
            **self._wbi_dm_params,
        }
        play_info = {}
        try:
            response = self.session.get(
                self.API_WBI_PLAYURL,
                params=self._sign_wbi_params(params, headers=dash_headers),
                headers=dash_headers,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("B站 WBI DASH API 响应格式无效")
            if result.get("code") == 0:
                candidate = result.get("data") or {}
                play_info = candidate if isinstance(candidate, dict) else {}
                if not play_info.get("dash"):
                    logger.warning(
                        "B站 WBI DASH API 未返回分轨数据: data_keys=%s",
                        sorted(play_info),
                    )
            else:
                logger.warning(
                    "B站 WBI DASH API 返回错误: code=%s, message=%s",
                    result.get("code"), result.get("message"),
                )
        except Exception as error:
            logger.warning("B站 WBI DASH 播放地址请求失败: %s", error)

        # 兼容旧接口；只有实际返回 DASH 时才采用，不用 durl 覆盖分轨结果。
        if not play_info.get("dash"):
            try:
                response = self.session.get(
                    self.API_PLAYURL,
                    params={
                        "otype": "json",
                        "fnver": 0,
                        "fnval": 4048,
                        "player": 3,
                        "qn": 80,
                        "bvid": self.bvid,
                        "cid": cid,
                        "platform": "html5",
                        "high_quality": 1,
                        "fourk": 1,
                    },
                    headers=dash_headers,
                    timeout=10,
                )
                response.raise_for_status()
                legacy_result = response.json()
                if isinstance(legacy_result, dict) and legacy_result.get("code") == 0:
                    legacy_info = legacy_result.get("data") or {}
                    if isinstance(legacy_info, dict) and legacy_info.get("dash"):
                        play_info = legacy_info
                elif isinstance(legacy_result, dict):
                    logger.warning(
                        "B站兼容 DASH API 返回错误: code=%s, message=%s",
                        legacy_result.get("code"), legacy_result.get("message"),
                    )
            except Exception as error:
                logger.warning("B站兼容 DASH 播放地址请求失败: %s", error)

        if not play_info.get("dash"):
            logger.warning(
                "B站 DASH API 未返回分轨数据: data_keys=%s",
                sorted(play_info),
            )
        self._dash_info_by_cid[cid] = play_info
        return play_info

    @staticmethod
    def _stream_url(stream):
        if not isinstance(stream, dict):
            return None
        return stream.get("baseUrl") or stream.get("base_url") or stream.get("url")

    @staticmethod
    def _stream_backup_urls(stream):
        if not isinstance(stream, dict):
            return []
        backups = stream.get("backupUrl") or stream.get("backup_url") or stream.get("backup_urls") or []
        if isinstance(backups, str):
            backups = [backups]
        if not isinstance(backups, list):
            return []
        return [url for url in backups if isinstance(url, str) and url.strip()]

    @staticmethod
    def _video_stream_sort_key(stream):
        """将 DASH 视频候选按清晰度、分辨率、码率和帧率从高到低排列。"""
        def number(value):
            try:
                return max(0, int(float(str(value).split("/", 1)[0])))
            except (TypeError, ValueError, OverflowError):
                return 0

        width = number(stream.get("width"))
        height = number(stream.get("height"))
        codec = str(stream.get("codecs") or "").lower()
        h264_preference = any(marker in codec for marker in ("avc", "h264"))
        return (
            number(stream.get("quality_id")),
            width * height,
            number(stream.get("bandwidth")),
            number(stream.get("fps")),
            int(h264_preference),
        )

    def get_video_streams(self):
        """按需返回首个分 P 的 DASH 视频轨候选，按高画质优先排序；不下载、不合并、不替换 video_url。"""
        pages = self._get_pages()
        if not pages:
            return []
        play_info = self._fetch_dash_info(pages[0].get("cid"))
        dash = play_info.get("dash") or {}
        if not isinstance(dash, dict):
            return []
        streams = dash.get("video") or []
        if isinstance(streams, dict):
            streams = [streams]
        if not isinstance(streams, list):
            return []
        result, seen = [], set()
        for item in streams:
            url = self._stream_url(item)
            if not isinstance(url, str) or not url.strip() or url in seen:
                continue
            seen.add(url)
            stream = {
                "url": url,
                "backup_urls": self._stream_backup_urls(item),
                "quality_id": item.get("id"),
                "codecs": item.get("codecs"),
                "mime_type": item.get("mimeType") or item.get("mime_type"),
                "width": item.get("width"),
                "height": item.get("height"),
                "fps": item.get("frameRate") or item.get("frame_rate"),
                "bandwidth": item.get("bandwidth"),
            }
            result.append({key: value for key, value in stream.items() if value is not None})
        result.sort(key=self._video_stream_sort_key, reverse=True)
        return result

    def get_audio_streams(self):
        """按需返回 DASH 普通音频、杜比音频与 FLAC 音频轨候选。"""
        pages = self._get_pages()
        if not pages:
            return []
        play_info = self._fetch_dash_info(pages[0].get("cid"))
        dash = play_info.get("dash") or {}
        if not isinstance(dash, dict):
            return []
        groups = [
            ("standard", dash.get("audio")),
            ("dolby", (dash.get("dolby") or {}).get("audio") if isinstance(dash.get("dolby"), dict) else None),
            ("flac", (dash.get("flac") or {}).get("audio") if isinstance(dash.get("flac"), dict) else None),
        ]
        result, seen = [], set()
        for audio_type, items in groups:
            if isinstance(items, dict):
                items = [items]
            if not isinstance(items, list):
                continue
            for item in items:
                url = self._stream_url(item)
                if not isinstance(url, str) or not url.strip() or url in seen:
                    continue
                seen.add(url)
                stream = {
                    "url": url,
                    "backup_urls": self._stream_backup_urls(item),
                    "audio_type": audio_type,
                    "quality_id": item.get("id"),
                    "codecs": item.get("codecs"),
                    "mime_type": item.get("mimeType") or item.get("mime_type"),
                    "bandwidth": item.get("bandwidth"),
                }
                result.append({key: value for key, value in stream.items() if value is not None})
        return result

    @staticmethod
    def _get_durl(play_info):
        durls = play_info.get("durl") or []
        if not durls:
            return None
        return durls[0].get("url")

    def _get_pages(self):
        if self.bangumi_ep_info and self.bangumi_ep_info.get("cid"):
            return [{"cid": self.bangumi_ep_info["cid"], "page": 1, "part": self.bangumi_ep_info.get("title") or ""}]
        return self.video_info.get("pages") or []

    def _get_dynamic_pics(self):
        if not self.dynamic_info:
            return []
        major = (
            self.dynamic_info.get("modules", {})
            .get("module_dynamic", {})
            .get("major", {})
        )
        pics = []
        if opus := major.get("opus"):
            for pic in opus.get("pics") or []:
                if url := pic.get("url"):
                    pics.append(url)
        elif draw := major.get("draw"):
            for item in draw.get("items") or []:
                if url := item.get("src"):
                    pics.append(url)
        return pics

    def get_title_content(self):
        if self.season_info and self.bangumi_ep_info:
            s_title = self.season_info.get("title", "")
            ep_title = self.bangumi_ep_info.get("title", "")
            ep_long = self.bangumi_ep_info.get("long_title", "")
            full_title = f"{s_title} {ep_title} {ep_long}".strip()
            if full_title:
                return full_title
        if self.video_info:
            return self.video_info.get("title") or None
        if self.dynamic_info:
            modules = self.dynamic_info.get("modules", {})
            dynamic_mod = modules.get("module_dynamic", {})
            major = dynamic_mod.get("major", {})
            if opus := major.get("opus"):
                return opus.get("title") or None
        return None

    def get_description(self):
        if self.season_info:
            return self.season_info.get("evaluate") or self.season_info.get("subtitle") or self.video_info.get("desc") or None
        if self.video_info:
            return self.video_info.get("desc") or None
        if self.dynamic_info:
            dynamic_mod = self.dynamic_info.get("modules", {}).get("module_dynamic", {})
            major = dynamic_mod.get("major", {})
            if opus := major.get("opus"):
                return opus.get("summary", {}).get("text") or dynamic_mod.get("desc", {}).get("text") or None
            return dynamic_mod.get("desc", {}).get("text") or None
        return None

    def get_cover_photo_url(self):
        if self.bangumi_ep_info:
            cover = self.bangumi_ep_info.get("cover") or self.season_info.get("cover", "")
            if cover:
                return cover
        if self.video_info:
            return self.video_info.get("pic", "")
        if self.dynamic_info:
            pics = self._get_dynamic_pics()
            if pics:
                return pics[0]
        return ""

    def get_author_info(self):
        if self.season_info and self.season_info.get("up_info"):
            up = self.season_info["up_info"]
            avatar = up.get("avatar", "")
            if avatar.startswith("//"):
                avatar = "https:" + avatar
            return {
                "nickname": up.get("uname", ""),
                "author_id": str(up.get("mid", "")),
                "avatar": avatar,
            }
        if self.video_info:
            owner = self.video_info.get("owner") or {}
            avatar = owner.get("face", "")
            if avatar.startswith("//"):
                avatar = "https:" + avatar
            return {
                "nickname": owner.get("name", ""),
                "author_id": str(owner.get("mid", "")),
                "avatar": avatar,
            }
        if self.dynamic_info:
            author = (
                self.dynamic_info.get("modules", {})
                .get("module_author", {})
            )
            avatar = author.get("face", "")
            if avatar.startswith("//"):
                avatar = "https:" + avatar
            return {
                "nickname": author.get("name", ""),
                "author_id": str(author.get("mid", "")),
                "avatar": avatar,
            }
        return {"nickname": "", "author_id": "", "avatar": ""}

    def get_real_video_url(self):
        """返回首个分 P 的 B 站 CDN MP4 直链；该文件已包含音轨。"""
        pages = self._get_pages()
        if not pages:
            return None
        return self._get_durl(self._fetch_play_info(pages[0].get("cid")))

    def get_video_list(self):
        """返回多分 P 视频的 CDN MP4 直链，单分 P 保持旧响应结构。"""
        if self.video_info:
            pages = self._get_pages()
            if len(pages) <= 1:
                return []
            return [
                url
                for page in pages
                if (url := self._get_durl(self._fetch_play_info(page.get("cid"))))
            ]
        return []

    def get_image_list(self):
        """返回动态或 Opus 帖中的原始图片列表。"""
        return self._get_dynamic_pics()

    def get_audio_url(self):
        """durl 单文件已内嵌音轨，无需再下载 DASH 音频或调用 FFmpeg。"""
        return None
