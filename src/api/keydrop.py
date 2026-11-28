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

from flask import Blueprint, current_app, jsonify, request

from src.db import get_db, transaction, utcnow


bp = Blueprint("keydrop", __name__)
MAX_BODY_BYTES = 16 * 1024
SIGNATURE_TOLERANCE_SECONDS = 300
USER_ID_PATTERN = re.compile(r"^mp:([1-9][0-9]{0,17})$")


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
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _external_user_id(value):
    if not isinstance(value, str):
        return None
    match = USER_ID_PATTERN.fullmatch(value)
    return int(match.group(1)) if match else None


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

    user_id = _external_user_id(payload.get("userId"))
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

    kind = reward_payload.get("kind")
    credits = reward_payload.get("amount", 0) if kind == "credits" else reward_payload.get("credits", 0)
    days = reward_payload.get("days", 0) if kind == "membership" else reward_payload.get("days", 0)
    if kind not in {"credits", "membership", "bundle"}:
        return "rejected"
    if kind == "credits":
        days = 0
    elif kind == "membership":
        credits = 0

    if (
        isinstance(credits, bool) or not isinstance(credits, int)
        or isinstance(days, bool) or not isinstance(days, int)
        or credits < 0 or days < 0
        or credits > 10_000_000 or days > 36_500
        or (credits == 0 and days == 0)
    ):
        return "rejected"
    if credits and user["credits"] == -1:
        return "rejected"

    now = datetime.now(timezone.utc)
    before_expiry = user["expires_at"]
    after_expiry = before_expiry
    if days:
        # expires_at 为空代表永久有效，不能再叠加时长卡。
        current_expiry = _parse_datetime(before_expiry)
        if current_expiry is None:
            return "rejected"
        start = max(now, current_expiry)
        after_expiry = (start + timedelta(days=days)).isoformat(timespec="seconds")

    if credits:
        db.execute(
            "UPDATE users SET credits=credits+? WHERE id=? AND credits>=0",
            (credits, user_id),
        )
    if days:
        db.execute(
            "UPDATE users SET expires_at=? WHERE id=?",
            (after_expiry, user_id),
        )

    db.execute(
        "INSERT INTO keydrop_reward_operations("
        "operation_id,request_hash,user_id,action,reward_kind,credits_amount,days,"
        "before_expiry,after_expiry,status,created_at"
        ") VALUES(?,?,?,?,?,?,?,?,?,'applied',?)",
        (
            operation_id, request_hash, user_id, "apply", kind, credits, days,
            before_expiry, after_expiry, utcnow(),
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

    # 同一发放来源只允许撤销一次；重复撤销不重复扣减。
    if original["revoked_at"] is None:
        user = db.execute(
            "SELECT credits, expires_at FROM users WHERE id=?", (original["user_id"],)
        ).fetchone()
        if user is None:
            return "rejected"

        revised_expiry = None
        if original["days"] > 0 and user["expires_at"]:
            current_expiry = _parse_datetime(user["expires_at"])
            original_after = _parse_datetime(original["after_expiry"])
            if current_expiry is None or original_after is None or current_expiry < original_after:
                # 到期时间已被管理员手动缩短/改写，不猜测如何回收，交由 Keydrop 管理员核对。
                return "rejected"
            revised_expiry = current_expiry - timedelta(days=original["days"])
            now = datetime.now(timezone.utc)
            if revised_expiry < now:
                revised_expiry = now

        if original["credits_amount"] > 0 and user["credits"] >= 0:
            db.execute(
                "UPDATE users SET credits=MAX(0, credits-?) WHERE id=? AND credits>=0",
                (original["credits_amount"], original["user_id"]),
            )
        if revised_expiry is not None:
            db.execute(
                "UPDATE users SET expires_at=? WHERE id=?",
                (revised_expiry.isoformat(timespec="seconds"), original["user_id"]),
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
