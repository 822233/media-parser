from src.parser_factory import register_parser
import re
import json
import random
import urllib.parse
from src.parsers.base_parser import BaseParser
from src.utils.video_quality import select_best_video_candidate
from configs.general_constants import USER_AGENT_PC, USER_AGENT_M
from configs.logging_config import get_logger

logger = get_logger(__name__)

@register_parser("AcFun")
class AcfunParser(BaseParser):
    def __init__(self, real_url):
        super().__init__(real_url)
        self.headers = {
            'User-Agent': random.choice(USER_AGENT_PC),
        }
        self.video_id = self._extract_video_id()
        self.post_data = self._fetch_post_data()

    def _extract_video_id(self):
        if not self.real_url:
            return None
            
        # PC URL, like: acfun.cn/v/ac43445963
        match = re.search(r'acfun\.cn/v/(ac\d+)', self.real_url)
        if match:
            return match.group(1)
            
        return None
    def _fetch_post_data(self):
        try:
            resp = self.session.get(self.real_url, headers=self.headers, timeout=10)
            if resp.status_code == 200:
                # Find window.pageInfo
                match = re.search(r'window\.pageInfo\s*=\s*(?:window\.videoInfo\s*=\s*)?({.*?});', resp.text)
                if match:
                    json_data = json.loads(match.group(1))
                    return json_data
        except Exception as e:
            logger.warning(f"AcFun fetch failed: {e}")
            
        return {}


    def get_real_video_url(self):
        try:
            js_info = self.post_data.get('currentVideoInfo', {})
            ks_play_json = js_info.get('ksPlayJson')
            if not ks_play_json:
                return None

            play_data = json.loads(ks_play_json)
            candidates = []
            for adaptation in play_data.get('adaptationSet', []) or []:
                if not isinstance(adaptation, dict):
                    continue
                for representation in adaptation.get('representation', []) or []:
                    if not isinstance(representation, dict):
                        continue
                    url = representation.get('url')
                    if not url:
                        backup = representation.get('backupUrl') or []
                        if isinstance(backup, list):
                            url = next((item for item in backup if isinstance(item, str) and item), None)
                    if not url:
                        continue
                    candidate = dict(representation)
                    candidate["url"] = url
                    candidate["bitrate"] = (
                        representation.get("bitrate")
                        or representation.get("avgBitrate")
                        or representation.get("bandwidth")
                    )
                    candidate["quality"] = (
                        representation.get("quality")
                        or representation.get("qualityLabel")
                        or representation.get("definition")
                    )
                    candidates.append(candidate)

            best = select_best_video_candidate(candidates)
            return best["url"] if best else None

        except Exception as e:
            logger.warning("Failed to extract real video url: %s", e)
            return None

    def get_title_content(self):
        return self.post_data.get('title', '')

    def get_cover_photo_url(self):
        return self.post_data.get('coverUrl', None)

    def get_image_list(self):
        return []

    def get_author_info(self):
        try:
            author = self.post_data.get('user', {})
            if author:
                return {
                    "nickname": author.get('name', ''),
                    "author_id": str(author.get('id', '')),
                    "avatar": author.get('headUrl', '')
                }
        except:
             pass
        return None
