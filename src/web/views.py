import json
import re
from urllib.parse import urlsplit

from flask import Blueprint, redirect, render_template, session, url_for
from src.db import get_db, setting
from src.utils.platform_display import get_supported_platforms_display

bp = Blueprint('web', __name__)

DEFAULT_HOMEPAGE_CONFIG = {
    "order": ["hero", "parser", "capabilities", "docs", "faq", "footer"],
    "blocks": {
        "hero": {"name": "首屏主视觉", "title": "", "description": "", "enabled": True},
        "parser": {"name": "在线解析区", "title": "", "description": "", "enabled": True},
        "capabilities": {"name": "平台能力区", "title": "", "description": "", "enabled": True},
        "docs": {"name": "API 接入说明", "title": "", "description": "", "enabled": True},
        "faq": {"name": "常见问题", "title": "", "description": "", "enabled": True},
        "footer": {"name": "页脚", "title": "", "description": "", "enabled": True},
    },
    "site": {
        "page_title": "Media Parser API - 多平台媒体解析服务",
        "meta_description": "Media Parser 提供多平台视频、图文、音频解析能力与简单易用的 API 接口。",
        "brand_text": "Media Parser API", "logo_url": "", "hero_image_url": "", "hero_image_alt": "",
        "nav_parser": "在线解析", "nav_capabilities": "平台能力", "nav_docs": "接入示例", "nav_faq": "常见问题",
        "login_text": "登录", "register_text": "创建账号",
        "hero_title": "多平台媒体解析，一个接口就够了。",
        "hero_description": "输入任意支持平台的分享链接，统一获取视频、图集、封面、音频与作者信息。无需浏览器环境，既可在线使用，也可通过 API 接入你的业务。",
        "hero_bullet_1": "统一 JSON 返回", "hero_bullet_2": "API Key 鉴权", "hero_bullet_3": "独立 QPS 限制", "hero_code_title": "GET /api/v1/parse",
        "parser_input_placeholder": "粘贴抖音、快手、小红书、B站等平台的分享链接或文案", "parser_parse_button": "开始解析", "parser_paste_button": "粘贴内容", "parser_clear_button": "清空",
        "parser_login_title": "在线解析请登录后使用", "parser_login_description": "登录账号后即可进入在线解析页面。", "parser_login_button": "登录后使用",
        "parser_disabled_title": "在线解析服务暂时暂停", "parser_disabled_description": "当前解析服务已由管理员暂停，请稍后再试。", "parser_disabled_button": "查看 API 接入说明",
        "hero_primary_text": "立即在线解析", "hero_primary_url": "#parser",
        "hero_secondary_text": "查看 API 示例", "hero_secondary_url": "#docs",
        "parser_eyebrow": "LIVE PARSER", "parser_title": "粘贴链接，立即解析", "parser_description": "支持分享短链和包含链接的完整分享文案。",
        "capabilities_eyebrow": "ONE ENDPOINT", "capabilities_title": "面向真实业务的解析能力",
        "capabilities_description": "解析器按平台独立维护，对外保持一致的数据结构。后台可随时关闭异常平台，不影响其他接口。",
        "docs_eyebrow": "QUICK START", "docs_title": "GET 接口，小白也能用",
        "docs_description": "注册并由管理员开通有效期后，在控制台创建 API Key。推荐使用请求头传递密钥，也兼容直接放入查询参数。",
        "docs_register_text": "注册账号", "docs_register_url": "/auth/register",
        "docs_login_text": "进入控制台", "docs_login_url": "/auth/login",
        "faq_eyebrow": "FREQUENTLY ASKED QUESTIONS", "faq_title": "常见问题解答",
        "faq_description": "解答你在对接与使用 Media Parser API 过程中的常见疑问。",
        "footer_text": "Media Parser API · 多平台媒体解析服务",
    },
    "features": [
        {"title": "多类型媒体", "description": "统一获取视频、图集、Live Photo、背景音频、封面及字幕。"},
        {"title": "密钥与限流", "description": "每位客户独立管理 API Key，支持用户级、密钥级和平台级 QPS。"},
        {"title": "状态可控制", "description": "管理员可控制全局服务和单个平台，并配置客户有效期。"},
        {"title": "调用可追踪", "description": "记录平台、响应状态、错误码和耗时，快速定位解析异常。"},
    ],
    "faq_items": [
        {"question": "解析出来的视频和图集是高清无水印的吗？", "answer": "Media Parser 会尽量返回目标平台当前可获取的原始媒体地址，不主动对资源进行二次压缩。实际清晰度和水印情况取决于作品、平台接口、登录状态及平台后续调整，无法对所有链接作统一保证。"},
        {"question": "提取出的音视频/图片直链会过期或遭遇防盗链吗？", "answer": "可能会。媒体地址通常由目标平台的 CDN 提供，可能包含时效签名、登录校验或防盗链策略，具体有效期由平台决定。对于拥有合法保存权且需要持久化的内容，请在解析后及时转存到自己的存储服务。"},
        {"question": "遇到目标平台改版导致解析失败怎么办？", "answer": "请检查该平台是否需要 Cookie 等额外配置。如果问题仍然存在，请联系服务管理员，并提供脱敏后的示例链接和错误日志。"},
        {"question": "如何获取和配置 API Key？", "answer": "首次使用时，访问 /auth/setup 创建管理员。用户登录控制台后可以创建和管理自己的 API Key；调用接口时推荐使用 Authorization: Bearer mp-xxx，也兼容 ?key=mp-xxx 查询参数。"},
        {"question": "QPS、有效期和解析积分如何配置？", "answer": "这些限制均由服务管理员配置，并非固定商业套餐。默认新用户试用期为 7 天、初始积分为 100、账号限制为 2 QPS；管理员可在后台调整。触发 QPS 限制时返回 429，积分耗尽时返回 402，账号未开通或过期时返回 403。"},
    ],
}

SITE_LIMITS = {
    "page_title": 200, "meta_description": 500, "brand_text": 100, "logo_url": 2048, "hero_image_url": 2048, "hero_image_alt": 200,
    "nav_parser": 60, "nav_capabilities": 60, "nav_docs": 60, "nav_faq": 60,
    "login_text": 60, "register_text": 60, "hero_title": 300, "hero_description": 1500, "hero_bullet_1": 100, "hero_bullet_2": 100, "hero_bullet_3": 100, "hero_code_title": 100,
    "parser_input_placeholder": 300, "parser_parse_button": 80, "parser_paste_button": 80, "parser_clear_button": 80,
    "parser_login_title": 200, "parser_login_description": 500, "parser_login_button": 80,
    "parser_disabled_title": 200, "parser_disabled_description": 500, "parser_disabled_button": 80,
    "hero_primary_text": 80, "hero_primary_url": 2048, "hero_secondary_text": 80, "hero_secondary_url": 2048,
    "parser_eyebrow": 100, "parser_title": 200, "parser_description": 1000,
    "capabilities_eyebrow": 100, "capabilities_title": 200, "capabilities_description": 1000,
    "docs_eyebrow": 100, "docs_title": 200, "docs_description": 1000,
    "docs_register_text": 80, "docs_register_url": 2048, "docs_login_text": 80, "docs_login_url": 2048,
    "faq_eyebrow": 100, "faq_title": 200, "faq_description": 1000, "footer_text": 200,
}


def _safe_homepage_url(value):
    value = str(value or "").strip()[:2048]
    if not value:
        return ""
    if value.startswith(("/", "#")) and not value.startswith("//"):
        return value
    parsed = urlsplit(value)
    try:
        parsed.port
    except ValueError:
        return ""
    if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password:
        return value
    return ""


def normalize_homepage_config(config):
    if not isinstance(config, dict) or not isinstance(config.get("blocks"), dict):
        raise ValueError("主页配置结构无效")
    result = json.loads(json.dumps(DEFAULT_HOMEPAGE_CONFIG))
    allowed = set(result["blocks"])
    blocks = {}
    for key, value in config["blocks"].items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        if key not in allowed and not (re.fullmatch(r"custom_[a-zA-Z0-9_-]{1,40}", key) and value.get("custom")):
            continue
        blocks[key] = {
            "name": str(value.get("name", "自定义区块"))[:80],
            "title": str(value.get("title", ""))[:200],
            "description": str(value.get("description", ""))[:3000],
            "enabled": bool(value.get("enabled", True)),
            "custom": bool(value.get("custom", False)),
        }
    for key, default in result["blocks"].items():
        blocks.setdefault(key, default.copy())
    if len(blocks) > 30:
        raise ValueError("主页区块数量超出限制")
    order = config.get("order", result["order"])
    if not isinstance(order, list) or len(order) > 30:
        raise ValueError("区块顺序无效")
    order = list(dict.fromkeys(key for key in order if isinstance(key, str) and key in blocks))
    for key in blocks:
        if key not in order:
            order.append(key)
    result["blocks"] = blocks
    result["order"] = [key for key in order if key != "footer"] + ["footer"]

    incoming_site = config.get("site", {})
    if isinstance(incoming_site, dict):
        for key, limit in SITE_LIMITS.items():
            value = str(incoming_site.get(key, result["site"][key] or ""))[:limit]
            if key.endswith("_url") or key == "logo_url":
                value = _safe_homepage_url(value)
            result["site"][key] = value

    for field, max_items in (("features", 12), ("faq_items", 30)):
        values = config.get(field, result[field])
        if not isinstance(values, list):
            values = result[field]
        clean = []
        for item in values[:max_items]:
            if not isinstance(item, dict):
                continue
            if field == "features":
                title, description = str(item.get("title", ""))[:100], str(item.get("description", ""))[:300]
                if title or description:
                    clean.append({"title": title, "description": description})
            else:
                question, answer = str(item.get("question", ""))[:300], str(item.get("answer", ""))[:1500]
                if question or answer:
                    clean.append({"question": question, "answer": answer})
        result[field] = clean
    return result


def get_homepage_config():
    raw = setting("homepage_content_config", "")
    if not raw:
        return json.loads(json.dumps(DEFAULT_HOMEPAGE_CONFIG))
    try:
        return normalize_homepage_config(json.loads(raw))
    except (TypeError, ValueError, json.JSONDecodeError):
        return json.loads(json.dumps(DEFAULT_HOMEPAGE_CONFIG))


@bp.route('/')
def index():
    """前台展示页面（Landing Page）"""
    if setting('homepage_enabled', '1') != '1':
        user_id = session.get('user_id')
        if user_id:
            user = get_db().execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
            if user:
                if user['role'] == 'admin':
                    return redirect(url_for('admin.overview'))
                return redirect(url_for('portal.overview'))
        return redirect(url_for('auth.login'))

    api_enabled = setting('global_api_enabled', '1') == '1'
    demo_enabled = setting('demo_enabled', '1') == '1'
    return render_template(
        'landing.html',
        api_enabled=api_enabled,
        demo_enabled=demo_enabled,
        parser_enabled=api_enabled and demo_enabled,
        homepage_config=get_homepage_config(),
        supported_platforms=get_supported_platforms_display(),
    )
