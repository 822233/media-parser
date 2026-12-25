import os
import secrets
import fcntl
from datetime import timedelta
from flask import Flask, g
from flask_cors import CORS
from src.api.parse import bp as api_bp
from src.api.keydrop import bp as keydrop_bp, api_bp as keydrop_api_bp
from src.api.shortcut import bp as shortcut_bp, init_shortcut_schema
from src.web.views import bp as web_bp, get_homepage_config
from src.auth import bp as auth_bp, register_template_helpers
from src.web.portal import bp as portal_bp
from src.web.admin import bp as admin_bp
from src.db import init_app as init_database, setting
from src.utils.url_validation import is_http_url
from src.utils.proxy_manager import ProxyManager
from src.mailer import load_smtp_config
from configs.logging_config import get_logger

logger = get_logger(__name__)


def _load_or_create_secret(data_dir):
    """为零配置部署生成可持久化的随机会话密钥。"""
    secret_path = os.path.join(data_dir, ".secret_key")
    try:
        descriptor = os.open(secret_path, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(descriptor, "r+", encoding="utf-8") as secret_file:
            fcntl.flock(secret_file.fileno(), fcntl.LOCK_EX)
            saved = secret_file.read().strip()
            if saved:
                return saved
            generated = secrets.token_hex(32)
            secret_file.seek(0)
            secret_file.write(generated)
            secret_file.flush()
            os.fsync(secret_file.fileno())
            return generated
    except (PermissionError, OSError) as e:
        logger.warning(f"无法读写密钥文件 {secret_path}，使用临时随机会话密钥: {e}")
        return secrets.token_hex(32)


def create_app(config=None):
    """应用工厂函数"""
    data_dir = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'data')
    app = Flask(__name__, instance_path=data_dir, template_folder='templates', static_folder='static')
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY') or None
    app.config['DATABASE'] = os.getenv(
        'DATABASE_PATH', os.path.join(app.instance_path, 'media_parser.db')
    )
    app.config['DYNAMIC_PROXY_API_URL'] = (os.getenv('DYNAMIC_PROXY_API_URL') or '').strip()
    app.config['PROXY_MODE'] = (os.getenv('PROXY_MODE') or '').strip().lower()
    app.config['PROXY_POOL_SIZE'] = (os.getenv('PROXY_POOL_SIZE') or '').strip()
    app.config['PROXY_FETCH_PER_SECOND'] = (os.getenv('PROXY_FETCH_PER_SECOND') or '').strip()
    app.config['MAX_CONTENT_LENGTH'] = 32 * 1024
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    if os.getenv('SESSION_COOKIE_SECURE', '').strip().lower() in {'1', 'true', 'yes', 'on'}:
        app.config['SESSION_COOKIE_SECURE'] = True
    app.config['JSON_SORT_KEYS'] = False
    app.config['TRUST_PROXY_HEADERS'] = os.getenv(
        'TRUST_PROXY_HEADERS', ''
    ).strip().lower() in {'1', 'true', 'yes', 'on'}
    app.config['API_ONLY'] = os.getenv(
        'API_ONLY', ''
    ).strip().lower() in {'1', 'true', 'yes', 'on'}
    app.config['KEYDROP_EXTERNAL_REWARD_SECRET'] = os.getenv('KEYDROP_EXTERNAL_REWARD_SECRET', '').strip()
    app.config['KEYDROP_API_URL'] = os.getenv('KEYDROP_API_URL', '').strip()
    app.config['KEYDROP_IDENTITY_SECRET'] = os.getenv('KEYDROP_IDENTITY_SECRET', '').strip()
    app.config['KEYDROP_API_TOKEN'] = os.getenv('KEYDROP_API_TOKEN', '').strip()
    app.config['KEYDROP_PRODUCT_ID'] = os.getenv('KEYDROP_PRODUCT_ID', '').strip()
    app.config['SHORTCUT_TOKEN_SECRET'] = os.getenv('SHORTCUT_TOKEN_SECRET', '').strip()
    app.config.update(load_smtp_config())
    if hasattr(app, 'json'):
        app.json.sort_keys = False
    if config:
        app.config.update(config)

    database_dir = os.path.dirname(app.config['DATABASE'])
    if database_dir:
        os.makedirs(database_dir, exist_ok=True)
    if not app.config.get('SECRET_KEY'):
        app.config['SECRET_KEY'] = _load_or_create_secret(database_dir or app.instance_path)
    init_database(app)
    with app.app_context():
        init_shortcut_schema()
    manager = ProxyManager(
        app.config["DATABASE"], app.config["DYNAMIC_PROXY_API_URL"],
        mode=app.config.get("PROXY_MODE"), pool_size=app.config.get("PROXY_POOL_SIZE"),
        fetch_per_second=app.config.get("PROXY_FETCH_PER_SECOND"),
    )
    app.extensions["proxy_manager"] = manager
    if not app.testing:
        manager.start()
        from src.utils.cookie_registry import start_auto_inspector
        start_auto_inspector(app=app)

    # 跨域配置（仅对 /api/* 接口开放，默认允许所有来源，支持通过环境变量 CORS_ORIGINS 自定义）
    cors_origins_raw = (os.getenv('CORS_ORIGINS') or '*').strip()
    cors_origins = '*' if cors_origins_raw == '*' else [
        origin.strip() for origin in cors_origins_raw.split(',') if origin.strip()
    ]
    CORS(app, resources={r"/api/*": {"origins": cors_origins}})

    @app.after_request
    def _set_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return response

    # 注册蓝图
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(keydrop_bp, url_prefix='/api/integrations/keydrop')
    app.register_blueprint(keydrop_api_bp, url_prefix='/api')
    app.register_blueprint(shortcut_bp, url_prefix='/api')
    if not app.config.get('API_ONLY'):
        register_template_helpers(app)

        @app.context_processor
        def inject_site_branding():
            site = get_homepage_config().get("site", {})
            return {
                "site_branding": {
                    "brand_text": site.get("brand_text") or "Media Parser API",
                    "logo_url": site.get("logo_url") or "",
                }
            }

        @app.context_processor
        def inject_purchase_link():
            link = setting("purchase_link_url", "")
            enabled = setting("purchase_link_enabled", "0") == "1"
            valid_link = link if enabled and is_http_url(link) else None
            user = g.get("user")
            # 主页购买入口对所有访客开放；控制台侧栏仍仅向普通用户显示。
            sidebar_link = valid_link if user and user["role"] != "admin" else None
            return {
                "purchase_link": sidebar_link,
                "homepage_purchase_link": valid_link,
            }

        app.register_blueprint(web_bp)
        app.register_blueprint(auth_bp)
        app.register_blueprint(portal_bp)
        app.register_blueprint(admin_bp)

    if app.config.get('TRUST_PROXY_HEADERS'):
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    return app


app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('WEB_PORT', '8051')))
