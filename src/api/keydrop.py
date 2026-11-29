"""Keydrop 外部卡密权益回调。

Keydrop 负责卡密生成、批次、兑换与管理；本模块只接收已签名的权益发放/撤销请求，
并原子更新 Media Parser 现有用户额度与有效期，不重复实现卡密库存系统。
"""

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests
from flask import Blueprint, current_app, jsonify, request
from urllib.parse import urlparse, urlunparse

from src.api.access import authenticate_api_key, consume_rate_limit
from src.db import get_db, transaction, utcnow


bp = Blueprint("keydrop", __name__)
api_bp = Blueprint("keydrop_api", __name__)
MAX_BODY_BYTES = 16 * 1024
SIGNATURE_TOLERANCE_SECONDS = 300


def _secret_bytes():
    value = (
        current_app.config.get("KEYDROP_EXTERNAL_REWARD_SECRET")
        or os.getenv("KEYDROP_EXTERNAL_REWARD_SECRET", "")
    ).strip()
    try:
        secret = bytes.fromhex(value)
    except ValueError:
        return None
    return secret if len(secret) == 32 else None


def _verify_signature(raw_body):
    secret = _secret_bytes()
    header = request.headers.get("Keydrop-Signature", "")
    if secret is None or not header:
        return False

    parts = {}
    for item in header.split(","):
        if "=" not in item:
            continue
        key, value = item.strip().split("=", 1)
        parts[key] = value

    try:
        timestamp = int(parts.get("t", ""))
    except (TypeError, ValueError):
        return False
    if abs(int(time.time()) - timestamp) > SIGNATURE_TOLERANCE_SECONDS:
        return False

    supplied = parts.get("v1", "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", supplied):
        return False

    signed = str(timestamp).encode("ascii") + b"." + raw_body
    expected = hmac.new(secret, signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def _parse_datetime(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _identity_secret_bytes():
    value = (
        current_app.config.get("KEYDROP_IDENTITY_SECRET")
        or os.getenv("KEYDROP_IDENTITY_SECRET", "")
    ).strip()
    try:
        secret = bytes.fromhex(value)
    except ValueError:
        return None
    return secret if len(secret) == 32 else None


def _keydrop_identity_credentials(local_user_id, identity_subject):
    secret = _identity_secret_bytes()
    if secret is None:
        return None
    subject = identity_subject.encode("ascii")
    # RFC 5321 将邮箱 local-part 限制为最多 64 个字符；保留 244 位 HMAC 熵。
    email_digest = hmac.new(secret, b"email:" + subject, hashlib.sha256).hexdigest()[:61]
    password = hmac.new(secret, b"password:" + subject, hashlib.sha256).hexdigest()
    return {
        "name": f"Media Parser 用户 {local_user_id}",
        "email": f"mp-{email_digest}@users.invalid",
        "password": password,
    }


def _keydrop_response_user_id(response):
    if response.status_code != 200:
        return None
    try:
        body = response.json()
    except (ValueError, AttributeError):
        return None
    user = body.get("user") if isinstance(body, dict) else None
    value = user.get("id") if isinstance(user, dict) else None
    if not isinstance(value, str) or not value or len(value) > 128:
        return None
    return value


def _ensure_keydrop_user(local_user_id, base_url):
    """按本地用户 ID 幂等创建/恢复 Keydrop 影子账号，并持久化双向映射。"""
    db = get_db()
    linked = db.execute(
        "SELECT keydrop_user_id FROM keydrop_user_links WHERE user_id=?",
        (local_user_id,),
    ).fetchone()
    if linked:
        return linked["keydrop_user_id"]

    # 使用本地随机 UUID 作为不可复用的身份主体，避免用户删除后 SQLite ID 重用导致旧 Keydrop 账号被继承。
    with transaction(immediate=True) as tx:
        tx.execute(
            "INSERT OR IGNORE INTO keydrop_user_identity_subjects(user_id,identity_subject,created_at) VALUES(?,?,?)",
            (local_user_id, str(uuid.uuid4()), utcnow()),
        )
        identity = tx.execute(
            "SELECT identity_subject FROM keydrop_user_identity_subjects WHERE user_id=?",
            (local_user_id,),
        ).fetchone()
    if identity is None:
        return None

    credentials = _keydrop_identity_credentials(local_user_id, identity["identity_subject"])
    if credentials is None:
        return None

    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    auth_headers = {
        "Origin": origin,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    user_id = None

    # 若注册请求曾在 Keydrop 成功但响应丢失，下一次会遇到邮箱已存在；
    # 使用相同的确定性凭据登录即可恢复原 Keydrop 用户 ID。
    for auth_path in ("/api/auth/sign-up/email", "/api/auth/sign-in/email"):
        payload = credentials if auth_path.endswith("sign-up/email") else {
            "email": credentials["email"],
            "password": credentials["password"],
        }
        try:
            response = requests.post(
                origin + auth_path,
                json=payload,
                headers=auth_headers,
                timeout=(3, 5),
                allow_redirects=False,
            )
        except requests.RequestException:
            continue
        user_id = _keydrop_response_user_id(response)
        if user_id:
            break

    if not user_id:
        return None

    with transaction(immediate=True) as tx:
        tx.execute(
            "INSERT OR IGNORE INTO keydrop_user_links(user_id,keydrop_user_id,created_at) VALUES(?,?,?)",
            (local_user_id, user_id, utcnow()),
        )
        saved = tx.execute(
            "SELECT keydrop_user_id FROM keydrop_user_links WHERE user_id=?",
            (local_user_id,),
        ).fetchone()
        if saved is None or saved["keydrop_user_id"] != user_id:
            return None
    return user_id


def _external_user_id(db, value):
    if not isinstance(value, str) or not value or len(value) > 128:
        return None
    row = db.execute(
        "SELECT user_id FROM keydrop_user_links WHERE keydrop_user_id=?",
        (value,),
    ).fetchone()
    return row["user_id"] if row else None


def _operation_hash(payload):
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _json_result(operation_id, status):
    return jsonify({"operationId": operation_id, "status": status})


def _valid_operation_id(value):
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError, TypeError):
        return False


def _normalize_reward_payload(value):
    """将 Keydrop 自定义 JSON 权益归一化为会员/积分账本字段。

    兼容旧格式 kind/days/amount，以及 Keydrop 文档中的 plan + duration.days；
    永久会员必须显式声明，绝不根据商品名称猜测权益。
    """
    if not isinstance(value, dict):
        return None
    duration = value.get("duration", {})
    if duration is None:
        duration = {}
    if not isinstance(duration, dict):
        return None

    kind = value.get("kind", value.get("type"))
    if kind is None:
        if duration or value.get("permanent") is True:
            kind = "membership"
        elif "amount" in value or "credits" in value:
            kind = "credits"
    if kind == "subscription":
        kind = "membership"
    if kind not in {"credits", "membership", "bundle"}:
        return None

    credits = value.get("amount", value.get("credits", 0)) if kind in {"credits", "bundle"} else 0
    days = value.get("days", duration.get("days", 0)) if kind in {"membership", "bundle"} else 0
    permanent = kind in {"membership", "bundle"} and (
        value.get("permanent") is True
        or duration.get("permanent") is True
        or duration.get("type") == "permanent"
    )
    if permanent and days:
        return None
    if kind == "credits":
        days = 0
    elif kind == "membership":
        credits = 0
    if (
        isinstance(credits, bool) or not isinstance(credits, int)
        or isinstance(days, bool) or not isinstance(days, int)
        or credits < 0 or days < 0
        or credits > 10_000_000 or days > 36_500
        or (credits == 0 and days == 0 and not permanent)
    ):
        return None
    return {"kind": kind, "credits": credits, "days": days, "permanent": permanent}

def _apply_reward(db, payload):
    operation_id = payload["operationId"]
    request_hash = _operation_hash(payload)
    existing = db.execute(
        "SELECT request_hash FROM keydrop_reward_operations WHERE operation_id=?",
        (operation_id,),
    ).fetchone()
    if existing:
        if hmac.compare_digest(existing["request_hash"], request_hash):
            return "applied"
        return "conflict"

    user_id = _external_user_id(db, payload.get("userId"))
    if user_id is None:
        return "rejected"

    user = db.execute(
        "SELECT id, role, credits, expires_at FROM users WHERE id=?", (user_id,)
    ).fetchone()
    if user is None or user["role"] == "admin":
        return "rejected"

    reward = payload.get("reward")
    if not isinstance(reward, dict) or reward.get("repeat", "add") != "add":
        return "rejected"
    reward_payload = reward.get("payload")
    if not isinstance(reward_payload, dict):
        return "rejected"

    normalized = _normalize_reward_payload(reward_payload)
    if normalized is None:
        return "rejected"
    kind = normalized["kind"]
    credits = normalized["credits"]
    days = normalized["days"]
    permanent = normalized["permanent"]
    if credits and user["credits"] == -1:
        return "rejected"

    now = datetime.now(timezone.utc)
    before_expiry = user["expires_at"]
    after_expiry = before_expiry
    shortcut_account = db.execute(
        "SELECT 1 FROM shortcut_activations WHERE user_id=?",
        (user_id,),
    ).fetchone() is not None
    active_permanent = db.execute(
        "SELECT operation_id FROM keydrop_reward_operations "
        "WHERE user_id=? AND action='apply' AND permanent=1 AND revoked_at IS NULL "
        "ORDER BY rowid DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if (days or permanent) and active_permanent:
        return "rejected"
    if permanent:
        # 普通账号 expires_at 为空可能代表管理员永久授权；仅快捷指令空白账号可首次授予永久卡。
        if before_expiry is None and not shortcut_account:
            return "rejected"
        after_expiry = None
    elif days:
        current_expiry = _parse_datetime(before_expiry)
        if current_expiry is None:
            if not shortcut_account:
                return "rejected"
            start = now
        else:
            start = max(now, current_expiry)
        after_expiry = (start + timedelta(days=days)).isoformat(timespec="seconds")

    if credits:
        db.execute(
            "UPDATE users SET credits=credits+? WHERE id=? AND credits>=0",
            (credits, user_id),
        )
    if days or permanent:
        db.execute(
            "UPDATE users SET expires_at=? WHERE id=?",
            (after_expiry, user_id),
        )

    after_credits = user["credits"] + credits if credits else user["credits"]
    db.execute(
        "INSERT INTO keydrop_reward_operations("
        "operation_id,request_hash,user_id,action,reward_kind,credits_amount,days,permanent,"
        "before_credits,after_credits,before_expiry,after_expiry,status,created_at"
        ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'applied',?)",
        (
            operation_id, request_hash, user_id, "apply", kind, credits, days, int(permanent),
            user["credits"], after_credits, before_expiry, after_expiry, utcnow(),
        ),
    )
    return "applied"


def _revoke_reward(db, payload):
    operation_id = payload["operationId"]
    request_hash = _operation_hash(payload)
    existing = db.execute(
        "SELECT request_hash FROM keydrop_reward_operations WHERE operation_id=?",
        (operation_id,),
    ).fetchone()
    if existing:
        if hmac.compare_digest(existing["request_hash"], request_hash):
            return "applied"
        return "conflict"

    original_id = payload.get("originalOperationId")
    if not _valid_operation_id(original_id):
        return "rejected"
    original = db.execute(
        "SELECT * FROM keydrop_reward_operations WHERE operation_id=? AND action='apply'",
        (original_id,),
    ).fetchone()
    if original is None:
        return "rejected"

    # 撤销回调必须仍属于原始发放对应的 Keydrop 用户，避免跨账号撤销。
    callback_user_id = _external_user_id(db, payload.get("userId"))
    if callback_user_id is None or callback_user_id != original["user_id"]:
        return "rejected"

    # 同一发放来源只允许撤销一次；重复撤销不重复扣减。
    if original["revoked_at"] is None:
        user = db.execute(
            "SELECT credits, expires_at FROM users WHERE id=?", (original["user_id"],)
        ).fetchone()
        if user is None:
            return "rejected"

        revised_expiry = None
        shifted_memberships = []
        if original["permanent"]:
            latest = db.execute(
                "SELECT operation_id FROM keydrop_reward_operations "
                "WHERE user_id=? AND action='apply' AND permanent=1 AND revoked_at IS NULL "
                "ORDER BY rowid DESC LIMIT 1",
                (original["user_id"],),
            ).fetchone()
            if user["expires_at"] is not None or latest is None or latest["operation_id"] != original_id:
                return "rejected"
            revised_expiry = _parse_datetime(original["before_expiry"])
        elif original["days"] > 0:
            if not user["expires_at"]:
                # 管理员已改为永久有效，不能擅自覆盖该人工授权。
                return "rejected"
            current_expiry = _parse_datetime(user["expires_at"])
            now = datetime.now(timezone.utc)
            if current_expiry is None:
                return "rejected"

            if current_expiry > now:
                # 只允许在到期时间仍与卡密权益账本一致时自动撤销，避免覆盖管理员手动调整。
                latest = db.execute(
                    "SELECT after_expiry FROM keydrop_reward_operations "
                    "WHERE user_id=? AND action='apply' AND days>0 AND revoked_at IS NULL "
                    "ORDER BY rowid DESC LIMIT 1",
                    (original["user_id"],),
                ).fetchone()
                latest_expiry = _parse_datetime(latest["after_expiry"]) if latest else None
                if latest_expiry is None or current_expiry != latest_expiry:
                    return "rejected"

                revised_expiry = current_expiry - timedelta(days=original["days"])
                if revised_expiry < now:
                    revised_expiry = now

                later = db.execute(
                    "SELECT operation_id,before_expiry,after_expiry "
                    "FROM keydrop_reward_operations "
                    "WHERE user_id=? AND action='apply' AND days>0 AND revoked_at IS NULL "
                    "AND rowid>(SELECT rowid FROM keydrop_reward_operations WHERE operation_id=?) "
                    "ORDER BY rowid ASC",
                    (original["user_id"], original_id),
                ).fetchall()
                for item in later:
                    before = _parse_datetime(item["before_expiry"])
                    after = _parse_datetime(item["after_expiry"])
                    if before is None or after is None:
                        return "rejected"
                    shifted_memberships.append((
                        item["operation_id"],
                        (before - timedelta(days=original["days"])).isoformat(timespec="seconds"),
                        (after - timedelta(days=original["days"])).isoformat(timespec="seconds"),
                    ))
            # 若会员权益已全部自然到期，则无剩余时长可回收，仍可完成撤销记录。

        if original["credits_amount"] > 0:
            # 只有总余额仍精确等于发放后的快照，才可安全恢复发放前余额。
            # 若用户已消费、管理员调整或其他卡密再次发放，则拒绝自动撤销，
            # 避免把其他来源的积分误认为本卡剩余额度。
            if (
                original["before_credits"] is None
                or original["after_credits"] is None
                or user["credits"] != original["after_credits"]
            ):
                return "rejected"
            db.execute(
                "UPDATE users SET credits=? WHERE id=?",
                (original["before_credits"], original["user_id"]),
            )
        if original["permanent"]:
            db.execute(
                "UPDATE users SET expires_at=? WHERE id=?",
                (revised_expiry.isoformat(timespec="seconds") if revised_expiry else None, original["user_id"]),
            )
        elif revised_expiry is not None:
            db.execute(
                "UPDATE users SET expires_at=? WHERE id=?",
                (revised_expiry.isoformat(timespec="seconds"), original["user_id"]),
            )
            for membership_id, before_expiry, after_expiry in shifted_memberships:
                db.execute(
                    "UPDATE keydrop_reward_operations SET before_expiry=?,after_expiry=? WHERE operation_id=?",
                    (before_expiry, after_expiry, membership_id),
                )

        db.execute(
            "UPDATE keydrop_reward_operations SET revoked_at=? WHERE operation_id=?",
            (utcnow(), original_id),
        )

    db.execute(
        "INSERT INTO keydrop_reward_operations("
        "operation_id,request_hash,user_id,action,original_operation_id,reward_kind,"
        "credits_amount,days,status,created_at"
        ") VALUES(?,?,?,?,?,?,0,0,'applied',?)",
        (
            operation_id, request_hash, original["user_id"], "revoke",
            original_id, original["reward_kind"], utcnow(),
        ),
    )
    return "applied"


@bp.post("/reward")
def receive_reward():
    """接收 Keydrop 的 HMAC 签名权益发放/撤销回调。"""
    raw_body = request.get_data(cache=True, as_text=False)
    if len(raw_body) > MAX_BODY_BYTES:
        return jsonify({"error": "REQUEST_TOO_LARGE"}), 413
    if not _verify_signature(raw_body):
        return jsonify({"error": "INVALID_SIGNATURE"}), 401

    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"error": "INVALID_JSON"}), 400
    if not isinstance(payload, dict) or payload.get("version") != 1:
        return jsonify({"error": "INVALID_PAYLOAD"}), 400

    operation_id = payload.get("operationId")
    if not _valid_operation_id(operation_id):
        return jsonify({"error": "INVALID_OPERATION_ID"}), 400
    if request.headers.get("Idempotency-Key") != operation_id:
        return jsonify({"error": "IDEMPOTENCY_KEY_MISMATCH"}), 400

    action = payload.get("action")
    if action not in (None, "revoke"):
        return _json_result(operation_id, "rejected")

    try:
        with transaction(immediate=True) as db:
            if action == "revoke":
                result = _revoke_reward(db, payload)
            else:
                result = _apply_reward(db, payload)
    except Exception:
        current_app.logger.exception("Keydrop 权益回调处理失败")
        return jsonify({"error": "INTERNAL_ERROR"}), 500

    if result == "conflict":
        return jsonify({"error": "IDEMPOTENCY_CONFLICT"}), 409
    return _json_result(operation_id, result)


@api_bp.post("/v1/redeem")
def redeem_card():
    """通过现有 API Key 认证用户，并委托 Keydrop 完成卡密兑换。"""
    if current_app.config.get("API_ONLY"):
        return jsonify({"succ": False, "error_code": "BILLING_AUTH_REQUIRED", "message": "纯 API 模式不允许执行卡密兑换"}), 503

    authorization = request.headers.get("Authorization", "")
    if not authorization.lower().startswith("bearer "):
        return jsonify({"succ": False, "error_code": "API_KEY_REQUIRED", "message": "请在 Authorization 请求头中提供 API Key"}), 401

    # 兑换必须允许零积分和已到期用户续费，但仍要求 API Key、账号和密钥处于启用状态。
    access, error = authenticate_api_key(require_credits=False, allow_expired=True)
    if error:
        status, message, code = error
        return jsonify({"succ": False, "error_code": code, "message": message}), status

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"succ": False, "error_code": "INVALID_REQUEST", "message": "请求体必须是 JSON 对象"}), 400
    code = data.get("code")
    if not isinstance(code, str) or not code.strip() or len(code.strip()) > 128:
        return jsonify({"succ": False, "error_code": "INVALID_CARD_CODE", "message": "请提供有效卡密"}), 400
    code = code.strip()

    if not consume_rate_limit(f"keydrop_redeem:user:{access['user_id']}", 5, 60):
        return jsonify({"succ": False, "error_code": "REDEEM_RATE_LIMITED", "message": "卡密兑换过于频繁，请稍后再试"}), 429

    base_url = (current_app.config.get("KEYDROP_API_URL") or "").strip()
    api_token = (current_app.config.get("KEYDROP_API_TOKEN") or "").strip()
    product_id = (current_app.config.get("KEYDROP_PRODUCT_ID") or "").strip()
    if not base_url or not api_token or not product_id:
        return jsonify({"succ": False, "error_code": "KEYDROP_NOT_CONFIGURED", "message": "卡密兑换服务尚未配置"}), 503

    parsed = urlparse(base_url)
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or parsed.query or parsed.fragment or parsed.path not in ("", "/")
    ):
        return jsonify({"succ": False, "error_code": "KEYDROP_CONFIG_INVALID", "message": "卡密服务地址配置无效"}), 503

    # 同一账号与卡密始终使用同一个 UUID；网络超时后重试不会重复兑换。
    code_digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    idempotency_key = str(uuid.uuid5(
        uuid.NAMESPACE_URL, f"media-parser:keydrop:{access['user_id']}:{code_digest}"
    ))
    endpoint = urlunparse((parsed.scheme, parsed.netloc, "/api/v1/operations", "", "", ""))
    keydrop_user_id = _ensure_keydrop_user(access["user_id"], base_url)
    if not keydrop_user_id:
        current_app.logger.warning(
            "Keydrop 用户身份创建/恢复失败，user_id=%s", access["user_id"]
        )
        return jsonify({
            "succ": False,
            "error_code": "KEYDROP_IDENTITY_UNAVAILABLE",
            "message": "卡密账户关联暂时不可用，请稍后重试",
        }), 503

    operation = {
        "action": "codes.redeem",
        "productId": product_id,
        "userId": keydrop_user_id,
        "code": code,
        "idempotencyKey": idempotency_key,
    }
    try:
        response = requests.post(
            endpoint,
            json=operation,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=(3, 5),
            allow_redirects=False,
        )
    except requests.RequestException:
        current_app.logger.warning("Keydrop 卡密兑换请求未确认，user_id=%s", access["user_id"])
        return jsonify({
            "succ": False,
            "error_code": "REDEEM_RESULT_UNKNOWN",
            "message": "兑换结果暂时无法确认，请使用同一张卡密重试，不要更换账号",
        }), 503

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
        return jsonify({
            "succ": True,
            "message": "卡密兑换成功",
            "data": {"redeemed": True, "operation_id": idempotency_key},
        }), 200

    upstream_error = result.get("error") if isinstance(result, dict) else None
    if response.status_code == 429:
        status, error_code, message = 429, "KEYDROP_RATE_LIMITED", "卡密服务请求过于频繁，请稍后重试"
    elif response.status_code == 409:
        status, error_code, message = 409, "CARD_REDEEM_CONFLICT", "卡密不可用、已兑换或兑换结果待核实"
    elif response.status_code in (400, 404):
        status, error_code, message = 400, "CARD_INVALID", "卡密无效、已过期或不适用于当前服务"
    elif response.status_code in (401, 403):
        status, error_code, message = 503, "KEYDROP_AUTH_ERROR", "卡密服务授权配置错误"
    else:
        status, error_code, message = 503, "KEYDROP_UNAVAILABLE", "卡密服务暂时不可用"
    current_app.logger.warning(
        "Keydrop 卡密兑换失败，user_id=%s，http_status=%s，error=%s",
        access["user_id"], response.status_code, str(upstream_error or "")[:80],
    )
    return jsonify({"succ": False, "error_code": error_code, "message": message}), status
