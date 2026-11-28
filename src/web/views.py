import json

from flask import Blueprint, redirect, render_template, session, url_for
from src.db import get_db, setting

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
}


def get_homepage_config():
    raw = setting("homepage_content_config", "")
    if not raw:
        return json.loads(json.dumps(DEFAULT_HOMEPAGE_CONFIG))
    try:
        config = json.loads(raw)
        if not isinstance(config, dict) or not isinstance(config.get("blocks"), dict):
            raise ValueError("主页配置结构无效")
        allowed = {"hero", "parser", "capabilities", "docs", "faq", "footer"}
        custom_ids = [key for key, value in config["blocks"].items()
                      if key.startswith("custom_") and isinstance(value, dict) and value.get("custom")]
        config["order"] = [key for key in config.get("order", []) if key in allowed or key in custom_ids]
        for key in allowed:
            config["blocks"].setdefault(key, DEFAULT_HOMEPAGE_CONFIG["blocks"][key].copy())
        for key, value in list(config["blocks"].items()):
            if key not in allowed and key not in custom_ids:
                continue
            if not isinstance(value, dict):
                config["blocks"][key] = DEFAULT_HOMEPAGE_CONFIG["blocks"].get(key, {}).copy()
                value = config["blocks"][key]
            value["enabled"] = bool(value.get("enabled", True))
            value["title"] = str(value.get("title", ""))[:200]
            value["description"] = str(value.get("description", ""))[:3000]
        return config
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
    )
