"""iOS 快捷指令专用激活与解析接口。

激活码由 Keydrop 一次性核销；本地仅保存激活码指纹与访问令牌哈希。
快捷指令安装标识用于恢复激活结果及降低凭证被意外转发的风险，不视为强设备指纹。
"""

import hashlib
import hmac
import json
import os
import uuid
from urllib.parse import urlparse, urlunparse

import requests
from flask import Blueprint, current_app, jsonify, request
from werkzeug.security import generate_password_hash

from src.api.access import consume_rate_limit, consume_rate_limits, global_api_enabled
from src.api.response import make_response
from src.db import get_db, transaction, setting, utcnow
from src.auth import user_is_expired


bp = Blueprint("shortcut", __name__)
MAX_CODE_LENGTH = 128
MAX_INSTALL_ID_LENGTH = 64


def _secret():
    value = (
        current_app.config.get("SHORTCUT_TOKEN_SECRET")
        or os.getenv("SHORTCUT_TOKEN_SECRET", "")
    ).strip()
    try:
        raw = bytes.fromhex(value)
    except ValueError:
        return None
    return raw if len(raw) == 32 else None


def init_shortcut_schema():
    """创建快捷指令专用表；不修改既有用户、API Key 或 Keydrop 表结构。"""
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS shortcut_activations (
            card_fingerprint TEXT PRIMARY KEY,
            install_fingerprint TEXT NOT NULL,
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK(status IN ('pending', 'active')),
            token_generation INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shortcut_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_shortcut_tokens_user
            ON shortcut_tokens(user_id, active);
        """
    )
    # 兼容已创建过旧版快捷指令表的数据库，安全补充令牌代数列。
    activation_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(shortcut_activations)").fetchall()
    }
    if "token_generation" not in activation_columns:
        db.execute(
            "ALTER TABLE shortcut_activations "
            "ADD COLUMN token_generation INTEGER NOT NULL DEFAULT 0"
        )
    db.commit()


def _fingerprint(secret, purpose, value):
    return hmac.new(secret, purpose.encode("ascii") + b":" + value.encode("utf-8"), hashlib.sha256).hexdigest()


def _token_for(secret, card_fingerprint, install_fingerprint, generation):
    # 同一代令牌可幂等重试；撤销会递增代数，确保旧令牌永远无法重新启用。
    message = (
        f"media-parser-shortcut-v1:{card_fingerprint}:"
        f"{install_fingerprint}:{generation}"
    ).encode("ascii")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def _create_or_resume_activation(secret, card_fingerprint, install_fingerprint):
    db = get_db()
    with transaction(immediate=True) as tx:
        existing = tx.execute(
            "SELECT user_id, install_fingerprint, status FROM shortcut_activations WHERE card_fingerprint=?",
            (card_fingerprint,),
        ).fetchone()
        if existing:
            if not hmac.compare_digest(existing["install_fingerprint"], install_fingerprint):
                return None, "CARD_ALREADY_USED"
            return existing["user_id"], existing["status"]

        user_id = uuid.uuid4().hex
        username = "shortcut_" + user_id
        password_hash = generate_password_hash(uuid.uuid4().hex + uuid.uuid4().hex)
        cursor = tx.execute(
            "INSERT INTO users(username,password_hash,role,active,qps_limit,expires_at,credits,created_at,register_ip,last_login_ip,last_login_at) "
            "VALUES(?,?,'user',1,?,NULL,0,?,?,?,?)",
            (
                username, password_hash, max(1, int(setting("default_user_qps", "2"))),
                utcnow(), request.remote_addr or "127.0.0.1",
                request.remote_addr or "127.0.0.1", utcnow(),
            ),
        )
        local_user_id = cursor.lastrowid
        tx.execute(
            "INSERT INTO shortcut_activations(card_fingerprint,install_fingerprint,user_id,status,created_at) "
            "VALUES(?,?,?,'pending',?)",
            (card_fingerprint, install_fingerprint, local_user_id, utcnow()),
        )
        return local_user_id, "pending"


def _redeem_keydrop_card(local_user_id, card_code, card_fingerprint):
    from src.api.keydrop import _ensure_keydrop_user

    base_url = (current_app.config.get("KEYDROP_API_URL") or "").strip()
    api_token = (current_app.config.get("KEYDROP_API_TOKEN") or "").strip()
    product_id = (current_app.config.get("KEYDROP_PRODUCT_ID") or "").strip()
    if not base_url or not api_token or not product_id:
        return False, (503, "KEYDROP_NOT_CONFIGURED", "卡密服务尚未配置")

    parsed = urlparse(base_url)
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or parsed.query or parsed.fragment or parsed.path not in ("", "/")
    ):
        return False, (503, "KEYDROP_CONFIG_INVALID", "卡密服务地址配置无效")

    keydrop_user_id = _ensure_keydrop_user(local_user_id, base_url)
    if not keydrop_user_id:
        return False, (503, "KEYDROP_IDENTITY_UNAVAILABLE", "卡密账户关联暂时不可用，请稍后重试")

    operation_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "media-parser:shortcut:" + card_fingerprint))
    endpoint = urlunparse((parsed.scheme, parsed.netloc, "/api/v1/operations", "", "", ""))
    try:
        response = requests.post(
            endpoint,
            json={
                "action": "codes.redeem",
                "productId": product_id,
                "userId": keydrop_user_id,
                "code": card_code,
                "idempotencyKey": operation_id,
            },
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=(3, 8),
            allow_redirects=False,
        )
    except requests.RequestException:
        return False, (503, "REDEEM_RESULT_UNKNOWN", "兑换结果暂时无法确认，请使用原设备和原卡密重试")

    try:
        result = response.json()
    except ValueError:
        result = {}
    if (
        response.status_code == 200
        and isinstance(result, dict)
        and not result.get("error")
        and result.get("status") != "rejected"
    ):
        return True, None
    if response.status_code in (400, 404, 409):
        return False, (400, "CARD_INVALID", "卡密无效、已兑换、已过期或不适用于当前服务")
    if response.status_code in (401, 403):
        return False, (503, "KEYDROP_AUTH_ERROR", "卡密服务授权配置错误")
    if response.status_code == 429:
        return False, (429, "KEYDROP_RATE_LIMITED", "卡密服务请求过于频繁，请稍后重试")
    current_app.logger.warning(
        "快捷指令卡密兑换失败，user_id=%s，http_status=%s",
        local_user_id, response.status_code,
    )
    return False, (503, "KEYDROP_UNAVAILABLE", "卡密服务暂时不可用，请稍后重试")


@bp.post("/v1/shortcut/activate")
def activate():
    if not global_api_enabled():
        return jsonify({"succ": False, "error_code": "API_DISABLED", "message": "解析服务已暂停"}), 503
    secret = _secret()
    if secret is None:
        return jsonify({"succ": False, "error_code": "SHORTCUT_NOT_CONFIGURED", "message": "快捷指令激活服务尚未配置"}), 503

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"succ": False, "error_code": "INVALID_REQUEST", "message": "请求体必须是 JSON 对象"}), 400
    code = payload.get("code")
    install_id = payload.get("installation_id")
    if not isinstance(code, str) or not code.strip() or len(code.strip()) > MAX_CODE_LENGTH:
        return jsonify({"succ": False, "error_code": "INVALID_CARD_CODE", "message": "请提供有效卡密"}), 400
    if not isinstance(install_id, str) or not install_id.strip() or len(install_id) > MAX_INSTALL_ID_LENGTH:
        return jsonify({"succ": False, "error_code": "INVALID_INSTALLATION", "message": "快捷指令安装标识无效"}), 400
    code = code.strip()
    install_id = install_id.strip()
    try:
        install_id = str(uuid.UUID(install_id))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"succ": False, "error_code": "INVALID_INSTALLATION", "message": "快捷指令安装标识必须是有效 UUID"}), 400

    card_fingerprint = _fingerprint(secret, "card", code)
    install_fingerprint = _fingerprint(secret, "install", install_id)
    ip = request.remote_addr or "127.0.0.1"
    if consume_rate_limits([
        (f"shortcut:activate:ip:{ip}", 5, 600),
        (f"shortcut:activate:card:{card_fingerprint}", 3, 600),
    ]):
        return jsonify({"succ": False, "error_code": "ACTIVATION_RATE_LIMITED", "message": "激活尝试过于频繁，请稍后再试"}), 429

    user_id, state = _create_or_resume_activation(secret, card_fingerprint, install_fingerprint)
    if user_id is None:
        return jsonify({"succ": False, "error_code": state, "message": "该卡密已绑定其他快捷指令安装，请联系管理员处理"}), 409

    if state != "active":
        ok, error = _redeem_keydrop_card(user_id, code, card_fingerprint)
        if not ok:
            status, error_code, message = error
            # 卡密内容不写日志；pending 记录保留，允许原设备以同一幂等键安全重试。
            return jsonify({"succ": False, "error_code": error_code, "message": message}), status
        with transaction(immediate=True) as tx:
            tx.execute(
                "UPDATE shortcut_activations SET status='active' WHERE card_fingerprint=? AND user_id=?",
                (card_fingerprint, user_id),
            )

    with transaction(immediate=True) as tx:
        activation = tx.execute(
            "SELECT token_generation FROM shortcut_activations WHERE card_fingerprint=? AND user_id=?",
            (card_fingerprint, user_id),
        ).fetchone()
        if activation is None:
            current_app.logger.error("快捷指令激活记录丢失，user_id=%s", user_id)
            return jsonify({"succ": False, "error_code": "ACTIVATION_STATE_MISSING", "message": "激活状态异常，请联系管理员"}), 500
        token = _token_for(
            secret, card_fingerprint, install_fingerprint, activation["token_generation"]
        )
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        tx.execute(
            "INSERT INTO shortcut_tokens(token_hash,user_id,active,created_at) VALUES(?,?,1,?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "token_hash=excluded.token_hash, active=1, created_at=excluded.created_at, revoked_at=NULL",
            (token_hash, user_id, utcnow()),
        )
    return jsonify({
        "succ": True,
        "message": "激活成功，请妥善保存快捷指令凭证",
        "data": {"access_token": token, "token_type": "Bearer"},
    }), 200


def authenticate_shortcut_token(require_credits=True):
    authorization = request.headers.get("Authorization", "")
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    install_id = request.headers.get("X-Shortcut-Installation", "").strip()
    secret = _secret()
    if not token or len(token) != 64 or secret is None or not install_id:
        return None, (401, "快捷指令凭证无效", "INVALID_SHORTCUT_TOKEN")
    try:
        bytes.fromhex(token)
    except ValueError:
        return None, (401, "快捷指令凭证无效", "INVALID_SHORTCUT_TOKEN")

    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    row = get_db().execute(
        "SELECT t.user_id, t.active token_active, u.role, u.active user_active, u.expires_at, "
        "u.qps_limit user_qps, u.credits user_credits, a.install_fingerprint "
        "FROM shortcut_tokens t JOIN users u ON u.id=t.user_id "
        "JOIN shortcut_activations a ON a.user_id=t.user_id "
        "WHERE t.token_hash=?",
        (token_hash,),
    ).fetchone()
    if row is None or not row["token_active"] or not row["user_active"]:
        return None, (401, "快捷指令凭证已失效", "SHORTCUT_TOKEN_REVOKED")
    expected_install = _fingerprint(secret, "install", install_id)
    if not hmac.compare_digest(row["install_fingerprint"], expected_install):
        return None, (403, "该凭证不属于当前快捷指令安装", "SHORTCUT_INSTALLATION_MISMATCH")
    if user_is_expired(row):
        return None, (403, "账号已到期", "ACCOUNT_EXPIRED")
    if require_credits and row["role"] != "admin" and row["user_credits"] is not None and row["user_credits"] != -1 and row["user_credits"] <= 0:
        return None, (402, "解析积分已耗尽，请兑换新的额度卡", "INSUFFICIENT_CREDITS")
    if not consume_rate_limit(f"shortcut:user:{row['user_id']}", row["user_qps"], 1):
        return None, (429, "请求过于频繁，请稍后再试", "RATE_LIMITED")
    return {"id": None, "user_id": row["user_id"]}, None


@bp.post("/v1/shortcut/parse")
def shortcut_parse():
    if not global_api_enabled():
        return make_response(503, "解析服务已暂停", None, False, "API_DISABLED"), 503
    access, error = authenticate_shortcut_token()
    if error:
        status, message, code = error
        return make_response(status, message, None, False, code), status
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return make_response(400, "请求体必须是 JSON 对象", None, False, "INVALID_REQUEST"), 400
    text = payload.get("url") or payload.get("text")
    from src.api.parse import _execute_parse
    return _execute_parse(text, access)


@bp.post("/v1/shortcut/revoke")
def revoke_shortcut_token():
    access, error = authenticate_shortcut_token(require_credits=False)
    if error:
        status, message, code = error
        return jsonify({"succ": False, "error_code": code, "message": message}), status
    authorization = request.headers.get("Authorization", "")
    token = authorization[7:].strip()
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with transaction(immediate=True) as tx:
        # 先推进代数，再停用当前哈希；后续同卡密重激活只会签发新令牌。
        tx.execute(
            "UPDATE shortcut_activations SET token_generation=token_generation+1 WHERE user_id=?",
            (access["user_id"],),
        )
        tx.execute(
            "UPDATE shortcut_tokens SET active=0, revoked_at=? WHERE token_hash=? AND user_id=?",
            (utcnow(), token_hash, access["user_id"]),
        )
    return jsonify({"succ": True, "message": "快捷指令凭证已撤销"}), 200
