import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import Mock, patch
from datetime import datetime, timedelta, timezone

from app import create_app
from src.db import get_db, utcnow
from src.api.keydrop import _keydrop_identity_credentials


SECRET = "11" * 32


class KeydropIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
            "KEYDROP_EXTERNAL_REWARD_SECRET": SECRET,
            "KEYDROP_API_URL": "https://keydrop.example",
            "KEYDROP_API_TOKEN": "kd_test_token",
            "KEYDROP_IDENTITY_SECRET": "22" * 32,
            "KEYDROP_PRODUCT_ID": "12345678-1234-1234-1234-123456789012",
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            db = get_db()
            expires_at = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(timespec="seconds")
            cursor = db.execute(
                "INSERT INTO users(username,password_hash,credits,expires_at,created_at) VALUES(?,?,?,?,?)",
                ("keydrop_user", "unused", 10, expires_at, utcnow()),
            )
            self.user_id = cursor.lastrowid
            self.before_expiry = expires_at
            self.keydrop_user_id = "keydrop-test-user-123"
            db.execute(
                "INSERT INTO keydrop_user_links(user_id,keydrop_user_id,created_at) VALUES(?,?,?)",
                (self.user_id, self.keydrop_user_id, utcnow()),
            )
            db.execute(
                "INSERT INTO api_keys(user_id,name,key,created_at) VALUES(?,?,?,?)",
                (self.user_id, "测试密钥", "mp_test_api_key", utcnow()),
            )
            db.commit()

    def tearDown(self):
        self.temp_dir.cleanup()

    def send(self, payload, signature_valid=True):
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        timestamp = str(int(time.time()))
        secret = bytes.fromhex(SECRET)
        signature = hmac.new(secret, timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
        if not signature_valid:
            signature = "0" * 64
        return self.client.post(
            "/api/integrations/keydrop/reward",
            data=raw,
            content_type="application/json",
            headers={
                "Keydrop-Signature": f"t={timestamp},v1={signature}",
                "Idempotency-Key": payload["operationId"],
            },
        )

    def payload(self, kind, **values):
        return {
            "version": 1,
            "operationId": str(uuid.uuid4()),
            "productId": "product-test",
            "codeId": "code-test",
            "userId": self.keydrop_user_id,
            "reward": {
                "payload": {"kind": kind, **values},
                "repeat": "add",
                "reclaimOnRevoke": True,
            },
        }

    def test_keydrop_identity_email_local_part_respects_rfc_limit(self):
        subject = str(uuid.uuid4())
        with self.app.app_context():
            first = _keydrop_identity_credentials(self.user_id, subject)
            second = _keydrop_identity_credentials(self.user_id, subject)
        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertLessEqual(len(first["email"].split("@", 1)[0]), 64)
        self.assertEqual(len(first["password"]), 64)

    def test_credit_reward_is_applied_once(self):
        payload = self.payload("credits", amount=40)
        first = self.send(payload)
        second = self.send(payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get_json()["status"], "applied")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["status"], "applied")
        with self.app.app_context():
            user = get_db().execute("SELECT credits FROM users WHERE id=?", (self.user_id,)).fetchone()
            count = get_db().execute(
                "SELECT COUNT(*) AS n FROM keydrop_reward_operations WHERE action='apply'"
            ).fetchone()["n"]
        self.assertEqual(user["credits"], 50)
        self.assertEqual(count, 1)

    def test_same_operation_id_with_different_payload_is_rejected(self):
        payload = self.payload("credits", amount=40)
        self.assertEqual(self.send(payload).status_code, 200)
        changed = dict(payload)
        changed["reward"] = {
            "payload": {"kind": "credits", "amount": 90},
            "repeat": "add",
            "reclaimOnRevoke": True,
        }
        response = self.send(changed)
        self.assertEqual(response.status_code, 409)

    def test_invalid_signature_does_not_change_account(self):
        payload = self.payload("credits", amount=40)
        response = self.send(payload, signature_valid=False)
        self.assertEqual(response.status_code, 401)
        with self.app.app_context():
            credits = get_db().execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
        self.assertEqual(credits, 10)

    def test_membership_reward_extends_existing_expiry(self):
        payload = self.payload("membership", days=30)
        response = self.send(payload)
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            expiry = get_db().execute(
                "SELECT expires_at FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["expires_at"]
        self.assertGreater(
            datetime.fromisoformat(expiry),
            datetime.fromisoformat(self.before_expiry) + timedelta(days=29),
        )

    def test_credit_revocation_restores_exact_pre_grant_balance(self):
        payload = self.payload("credits", amount=40)
        self.assertEqual(self.send(payload).get_json()["status"], "applied")
        revoke = {
            **payload,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": payload["operationId"],
        }
        response = self.send(revoke)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "applied")
        with self.app.app_context():
            credits = get_db().execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
        self.assertEqual(credits, 10)

    def test_credit_revocation_rejects_changed_balance_without_deducting_other_credits(self):
        payload = self.payload("credits", amount=40)
        self.assertEqual(self.send(payload).get_json()["status"], "applied")
        with self.app.app_context():
            db = get_db()
            # 模拟用户消费积分或管理员调整余额。
            db.execute("UPDATE users SET credits=49 WHERE id=?", (self.user_id,))
            db.commit()
        revoke = {
            **payload,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": payload["operationId"],
        }
        response = self.send(revoke)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "rejected")
        with self.app.app_context():
            db = get_db()
            credits = db.execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
            revoked_at = db.execute(
                "SELECT revoked_at FROM keydrop_reward_operations WHERE operation_id=?",
                (payload["operationId"],),
            ).fetchone()["revoked_at"]
        self.assertEqual(credits, 49)
        self.assertIsNone(revoked_at)

    def test_credit_revocation_requires_reverse_order_for_multiple_grants(self):
        first = self.payload("credits", amount=40)
        self.assertEqual(self.send(first).get_json()["status"], "applied")
        second = self.payload("credits", amount=20)
        self.assertEqual(self.send(second).get_json()["status"], "applied")

        revoke_first = {
            **first,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": first["operationId"],
        }
        self.assertEqual(self.send(revoke_first).get_json()["status"], "rejected")

        revoke_second = {
            **second,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": second["operationId"],
        }
        self.assertEqual(self.send(revoke_second).get_json()["status"], "applied")
        self.assertEqual(self.send(revoke_first).get_json()["status"], "applied")

        with self.app.app_context():
            credits = get_db().execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
        self.assertEqual(credits, 10)

    def test_membership_revocation_restores_previous_expiry(self):
        payload = self.payload("membership", days=30)
        self.assertEqual(self.send(payload).get_json()["status"], "applied")
        revoke = {
            **payload,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": payload["operationId"],
        }
        response = self.send(revoke)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "applied")
        with self.app.app_context():
            expiry = get_db().execute(
                "SELECT expires_at FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["expires_at"]
        self.assertLessEqual(
            abs((datetime.fromisoformat(expiry) - datetime.fromisoformat(self.before_expiry)).total_seconds()),
            2,
        )

    def test_revoking_earlier_membership_shifts_later_grants(self):
        first = self.payload("membership", days=30)
        second = self.payload("membership", days=10)
        self.assertEqual(self.send(first).get_json()["status"], "applied")
        self.assertEqual(self.send(second).get_json()["status"], "applied")

        revoke_first = {
            **first,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": first["operationId"],
        }
        self.assertEqual(self.send(revoke_first).get_json()["status"], "applied")
        with self.app.app_context():
            db = get_db()
            expiry_after_first_revoke = db.execute(
                "SELECT expires_at FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["expires_at"]
            second_after = db.execute(
                "SELECT after_expiry FROM keydrop_reward_operations WHERE operation_id=?",
                (second["operationId"],),
            ).fetchone()["after_expiry"]
        expected = datetime.fromisoformat(self.before_expiry) + timedelta(days=10)
        self.assertLessEqual(abs((datetime.fromisoformat(expiry_after_first_revoke) - expected).total_seconds()), 2)
        self.assertLessEqual(abs((datetime.fromisoformat(second_after) - expected).total_seconds()), 2)

        revoke_second = {
            **second,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": second["operationId"],
        }
        self.assertEqual(self.send(revoke_second).get_json()["status"], "applied")
        with self.app.app_context():
            final_expiry = get_db().execute(
                "SELECT expires_at FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["expires_at"]
        self.assertLessEqual(
            abs((datetime.fromisoformat(final_expiry) - datetime.fromisoformat(self.before_expiry)).total_seconds()),
            2,
        )

    def test_membership_revoke_rejects_manual_expiry_change(self):
        grant = self.payload("membership", days=30)
        self.assertEqual(self.send(grant).get_json()["status"], "applied")
        with self.app.app_context():
            db = get_db()
            after = db.execute(
                "SELECT after_expiry FROM keydrop_reward_operations WHERE operation_id=?",
                (grant["operationId"],),
            ).fetchone()["after_expiry"]
            changed = datetime.fromisoformat(after) + timedelta(days=5)
            db.execute(
                "UPDATE users SET expires_at=? WHERE id=?",
                (changed.isoformat(timespec="seconds"), self.user_id),
            )
            db.commit()
        revoke = {
            **grant,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": grant["operationId"],
        }
        response = self.send(revoke)
        self.assertEqual(response.get_json()["status"], "rejected")
        with self.app.app_context():
            expiry = get_db().execute(
                "SELECT expires_at FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["expires_at"]
        self.assertLessEqual(abs((datetime.fromisoformat(expiry) - changed).total_seconds()), 2)

    def test_revoke_callback_cannot_target_another_mapped_user(self):
        grant = self.payload("credits", amount=40)
        self.assertEqual(self.send(grant).get_json()["status"], "applied")
        with self.app.app_context():
            db = get_db()
            cursor = db.execute(
                "INSERT INTO users(username,password_hash,credits,expires_at,created_at) VALUES(?,?,?,?,?)",
                ("another_user", "unused", 10, self.before_expiry, utcnow()),
            )
            other_id = cursor.lastrowid
            db.execute(
                "INSERT INTO keydrop_user_links(user_id,keydrop_user_id,created_at) VALUES(?,?,?)",
                (other_id, "different-keydrop-user", utcnow()),
            )
            db.commit()

        revoke = {
            **grant,
            "operationId": str(uuid.uuid4()),
            "action": "revoke",
            "originalOperationId": grant["operationId"],
            "userId": "different-keydrop-user",
        }
        response = self.send(revoke)
        self.assertEqual(response.get_json()["status"], "rejected")
        with self.app.app_context():
            db = get_db()
            credits = db.execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
            revoked_at = db.execute(
                "SELECT revoked_at FROM keydrop_reward_operations WHERE operation_id=?",
                (grant["operationId"],),
            ).fetchone()["revoked_at"]
        self.assertEqual(credits, 50)
        self.assertIsNone(revoked_at)

    def test_unsupported_repeat_policy_is_not_applied(self):
        payload = self.payload("credits", amount=40)
        payload["reward"]["repeat"] = "replace"
        response = self.send(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "rejected")
        with self.app.app_context():
            credits = get_db().execute(
                "SELECT credits FROM users WHERE id=?", (self.user_id,)
            ).fetchone()["credits"]
        self.assertEqual(credits, 10)


    @patch("src.api.keydrop.requests.post")
    def test_api_redeem_calls_keydrop_with_external_user_id(self, mock_post):
        upstream = Mock()
        upstream.status_code = 200
        upstream.json.return_value = {"ok": True}
        mock_post.return_value = upstream
        # 余额耗尽且套餐到期时仍允许兑换续费卡。
        with self.app.app_context():
            db = get_db()
            db.execute(
                "UPDATE users SET credits=0, expires_at=? WHERE id=?",
                ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds"), self.user_id),
            )
            db.commit()

        response = self.client.post(
            "/api/v1/redeem",
            json={"code": "KD-TEST-123"},
            headers={"Authorization": "Bearer mp_test_api_key"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["succ"])
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "https://keydrop.example/api/v1/operations")
        self.assertEqual(kwargs["json"]["action"], "codes.redeem")
        self.assertEqual(kwargs["json"]["userId"], self.keydrop_user_id)
        self.assertEqual(kwargs["json"]["code"], "KD-TEST-123")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer kd_test_token")

    @patch("src.api.keydrop.requests.post")
    def test_api_redeem_provisions_and_persists_keydrop_identity(self, mock_post):
        with self.app.app_context():
            db = get_db()
            db.execute("DELETE FROM keydrop_user_links WHERE user_id=?", (self.user_id,))
            db.commit()

        signup = Mock()
        signup.status_code = 200
        signup.json.return_value = {"user": {"id": "keydrop-created-user"}}
        redeem = Mock()
        redeem.status_code = 200
        redeem.json.return_value = {"id": "redemption-1"}
        mock_post.side_effect = [signup, redeem]

        response = self.client.post(
            "/api/v1/redeem",
            json={"code": "KD-PROVISION-123"},
            headers={"Authorization": "Bearer mp_test_api_key"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_post.call_args_list[0].args[0], "https://keydrop.example/api/auth/sign-up/email")
        self.assertEqual(mock_post.call_args_list[1].kwargs["json"]["userId"], "keydrop-created-user")
        with self.app.app_context():
            link = get_db().execute(
                "SELECT keydrop_user_id FROM keydrop_user_links WHERE user_id=?",
                (self.user_id,),
            ).fetchone()
        self.assertEqual(link["keydrop_user_id"], "keydrop-created-user")
        with self.app.app_context():
            identity = get_db().execute(
                "SELECT identity_subject FROM keydrop_user_identity_subjects WHERE user_id=?",
                (self.user_id,),
            ).fetchone()
        self.assertIsNotNone(identity)
        self.assertNotEqual(identity["identity_subject"], str(self.user_id))

    @patch("src.api.keydrop.requests.post")
    def test_redeem_retry_uses_the_same_idempotency_key(self, mock_post):
        upstream = Mock()
        upstream.status_code = 200
        upstream.json.return_value = {"ok": True}
        mock_post.return_value = upstream
        headers = {"Authorization": "Bearer mp_test_api_key"}

        first = self.client.post("/api/v1/redeem", json={"code": "KD-RETRY-123"}, headers=headers)
        second = self.client.post("/api/v1/redeem", json={"code": "KD-RETRY-123"}, headers=headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_key = mock_post.call_args_list[0].kwargs["json"]["idempotencyKey"]
        second_key = mock_post.call_args_list[1].kwargs["json"]["idempotencyKey"]
        self.assertEqual(first_key, second_key)

    def test_api_only_mode_cannot_bypass_card_authentication(self):
        api_only_app = create_app({
            "TESTING": True,
            "API_ONLY": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "api-only.db"),
        })
        response = api_only_app.test_client().post(
            "/api/v1/redeem", json={"code": "KD-TEST-123"}
        )
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
