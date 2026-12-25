from src.parser_factory import register_parser
import re
import json
import random
from src.parsers.base_parser import BaseParser
from src.utils.video_quality import select_best_video_candidate
from configs.general_constants import USER_AGENT_PC
from configs.logging_config import get_logger

logger = get_logger(__name__)


@register_parser("微视")
class WeishiParser(BaseParser):
    def __init__(self, real_url):
        super().__init__(real_url)
        self.headers = {
            "content-type": "application/json; charset=UTF-8",
            'User-Agent': random.choice(USER_AGENT_PC),
            'referer': 'https://isee.weishi.qq.com'
        }
        self.data = self.fetch_html_data()

    def fetch_html_data(self):
        self.html_content = self.fetch_html_content()
        pattern = re.compile(r'window\.Vise\.initState\s*=\s*(\{.*\};)', re.DOTALL)
        json_data = BaseParser.parse_html_data(self.html_content, pattern)
        return json_data

    def get_real_video_url(self):
        try:
            data_dict = json.loads(self.data)
            feeds = data_dict.get("feedsList") or []
            if not feeds or not isinstance(feeds[0], dict):
                return None
            feed = feeds[0]

            # 微视接口可能同时返回多个规格；按清晰度、分辨率、帧率和体积排序。
            specs = feed.get("videoSpecUrls") or {}
            candidates = []
            if isinstance(specs, dict):
                for spec in specs.values():
                    if not isinstance(spec, dict) or not spec.get("url"):
                        continue
                    candidate = dict(spec)
                    candidate["url"] = spec["url"]
                    candidate["rank"] = spec.get("videoQuality")
                    candidate["filesize"] = spec.get("size")
                    candidates.append(candidate)

            best = select_best_video_candidate(candidates)
            if best:
                return best["url"]

            # 旧页面或接口未返回规格列表时保留原始 videoUrl 回退。
            return feed.get("videoUrl") or None
        except (KeyError, TypeError, json.JSONDecodeError) as e:
            logger.warning("Failed to parse video URL: %s", e)
            return None

    def get_title_content(self):
        try:
            data_dict = json.loads(self.data)
            title_content = data_dict['feedsList'][0]['feedDesc']
            return title_content
        except (KeyError, json.JSONDecodeError) as e:
            logger.warning(f"Failed to parse title content: {e}")

    def get_cover_photo_url(self):
        try:
            data_dict = json.loads(self.data)
            cover_url = data_dict['feedsList'][0]['videoCover']
            cover_url = cover_url.replace("\u002F", "/")
            return cover_url
        except (KeyError, json.JSONDecodeError) as e:
            logger.warning(f"Failed to parse cover URL: {e}")

    def get_author_info(self):
        try:
            data_dict = json.loads(self.data)
            poster = data_dict['feedsList'][0].get('poster', {})

            author_info = {
                "nickname": poster.get('nick', '未知用户'),
                "avatar": poster.get('avatar', '').replace("\u002F", "/"),
                "author_id": poster.get('id', '')
            }
            return author_info
        except (KeyError, json.JSONDecodeError, IndexError) as e:
            logger.warning(f"Failed to parse author info: {e}")
            return None
