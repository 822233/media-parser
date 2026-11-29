import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import Mock, patch

from app import create_app
from src.db import get_db


class ShortcutApiTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
            "KEYDROP_API_URL": "https://keydrop.example",
            "KEYDROP_API_TOKEN": "kd_test_token",
            "KEYDROP_IDENTITY_SECRET": "22" * 32,
            "KEYDROP_PRODUCT_ID": "12345678-1234-1234-1234-123456789012",
            "SHORTCUT_TOKEN_SECRET": "33" * 32,
            "KEYDROP_EXTERNAL_REWARD_SECRET": "44" * 32,
        })
        self.client = self.app.test_client()
        self.install_id = "11111111-1111-4111-8111-111111111111"

    def tearDown(self):
        self.temp_dir.cleanup()

    def activate(self, code="TEST-CARD-001", installation_id=None):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"status": "applied"}
        with patch("src.api.keydrop._ensure_keydrop_user", return_value="keydrop-user-1"), patch(
            "src.api.shortcut.requests.post", return_value=response
        ) as post:
            result = self.client.post(
                "/api/v1/shortcut/activate",
                json={"code": code, "installation_id": installation_id or self.install_id},
            )
        return result, post

    def apply_reward(self, reward_payload):
        with self.app.app_context():
            db = get_db()
            user_id = db.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            db.execute(
                "INSERT OR IGNORE INTO keydrop_user_links(user_id,keydrop_user_id,created_at) VALUES(?,?,?)",
                (user_id, "keydrop-user-1", "2026-01-01T00:00:00+00:00"),
            )
            db.commit()
        operation_id = str(uuid.uuid4())
        payload = {
            "version": 1,
            "operationId": operation_id,
            "userId": "keydrop-user-1",
            "reward": {"repeat": "add", "payload": reward_payload},
        }
        raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        timestamp = str(int(time.time()))
        signature = hmac.new(
            bytes.fromhex("44" * 32),
            timestamp.encode("ascii") + b"." + raw_body,
            hashlib.sha256,
        ).hexdigest()
        return self.client.post(
            "/api/integrations/keydrop/reward",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "Keydrop-Signature": f"t={timestamp},v1={signature}",
                "Idempotency-Key": operation_id,
            },
        )

    def test_activation_creates_one_user_without_default_trial_credits(self):
        response, post = self.activate()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["succ"])
        self.assertEqual(len(response.get_json()["data"]["access_token"]), 64)
        self.assertEqual(post.call_count, 1)
        with self.app.app_context():
            db = get_db()
            users = db.execute("SELECT id, credits, expires_at FROM users").fetchall()
            activations = db.execute("SELECT status FROM shortcut_activations").fetchall()
            tokens = db.execute("SELECT COUNT(*) AS n FROM shortcut_tokens").fetchone()["n"]
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["credits"], 0)
        self.assertIsNone(users[0]["expires_at"])
        self.assertEqual(activations[0]["status"], "active")
        self.assertEqual(tokens, 1)

    def test_same_installation_retry_is_idempotent_and_does_not_redeem_twice(self):
        first, _ = self.activate()
        second, post = self.activate()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            first.get_json()["data"]["access_token"],
            second.get_json()["data"]["access_token"],
        )
        self.assertEqual(post.call_count, 0)

    def test_same_card_cannot_be_activated_on_another_installation(self):
        first, _ = self.activate()
        second, post = self.activate(installation_id="22222222-2222-4222-8222-222222222222")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.get_json()["error_code"], "CARD_ALREADY_USED")
        self.assertEqual(post.call_count, 0)

    def test_parse_requires_token_and_bound_installation(self):
        activation, _ = self.activate()
        token = activation.get_json()["data"]["access_token"]
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE users SET credits=5")
            db.commit()
        from unittest.mock import patch
        with patch("src.api.parse._execute_parse", return_value=({"succ": True}, 200)) as parse:
            denied = self.client.post(
                "/api/v1/shortcut/parse",
                json={"url": "https://example.com/video"},
                headers={"Authorization": f"Bearer {token}", "X-Shortcut-Installation": "wrong-install"},
            )
            allowed = self.client.post(
                "/api/v1/shortcut/parse",
                json={"url": "https://example.com/video"},
                headers={"Authorization": f"Bearer {token}", "X-Shortcut-Installation": self.install_id},
            )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.get_json()["error_code"], "SHORTCUT_INSTALLATION_MISMATCH")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(parse.call_count, 1)

    def test_shortcut_membership_card_starts_expiry_at_first_reward(self):
        activation, _ = self.activate()
        self.assertEqual(activation.status_code, 200)
        response = self.apply_reward({"kind": "membership", "days": 30})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "applied")
        with self.app.app_context():
            user = get_db().execute(
                "SELECT expires_at FROM users LIMIT 1"
            ).fetchone()
        self.assertIsNotNone(user["expires_at"])
        from datetime import datetime, timedelta, timezone
        expiry = datetime.fromisoformat(user["expires_at"])
        remaining = expiry - datetime.now(timezone.utc)
        self.assertGreater(remaining.total_seconds(), 29 * 86400)
        self.assertLessEqual(remaining.total_seconds(), 30 * 86400 + 5)

        token = activation.get_json()["data"]["access_token"]
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Shortcut-Installation": self.install_id,
        }
        with self.app.app_context():
            get_db().execute(
                "UPDATE users SET expires_at='2000-01-01T00:00:00+00:00'"
            )
            get_db().commit()
        denied = self.client.post(
            "/api/v1/shortcut/parse",
            json={"url": "https://example.com/video"},
            headers=headers,
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.get_json()["error_code"], "ACCOUNT_EXPIRED")

    def test_shortcut_credit_card_is_enforced_after_balance_reaches_zero(self):
        activation, _ = self.activate()
        self.assertEqual(activation.status_code, 200)
        response = self.apply_reward({"kind": "credits", "amount": 100})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "applied")
        with self.app.app_context():
            user = get_db().execute(
                "SELECT credits, expires_at FROM users LIMIT 1"
            ).fetchone()
        self.assertEqual(user["credits"], 100)
        self.assertIsNone(user["expires_at"])

        token = activation.get_json()["data"]["access_token"]
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Shortcut-Installation": self.install_id,
        }
        with self.app.app_context():
            get_db().execute("UPDATE users SET credits=0")
            get_db().commit()
        with patch("src.api.parse._execute_parse") as parse:
            denied = self.client.post(
                "/api/v1/shortcut/parse",
                json={"url": "https://example.com/video"},
                headers=headers,
            )
        self.assertEqual(denied.status_code, 402)
        self.assertEqual(denied.get_json()["error_code"], "INSUFFICIENT_CREDITS")
        parse.assert_not_called()

    def test_revoked_token_is_rejected(self):
        activation, _ = self.activate()
        token = activation.get_json()["data"]["access_token"]
        with self.app.app_context():
            get_db().execute("UPDATE users SET credits=5")
            get_db().commit()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Shortcut-Installation": self.install_id,
        }
        revoked = self.client.post("/api/v1/shortcut/revoke", headers=headers)
        rejected = self.client.post(
            "/api/v1/shortcut/parse",
            json={"url": "https://example.com/video"},
            headers=headers,
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(rejected.status_code, 401)

        # 同一卡密、同一安装重新激活可恢复服务，但必须签发新令牌。
        reactivated, post = self.activate()
        self.assertEqual(reactivated.status_code, 200)
        new_token = reactivated.get_json()["data"]["access_token"]
        self.assertNotEqual(new_token, token)
        self.assertEqual(post.call_count, 0)  # 不重复兑换 Keydrop 卡密

        old_token_result = self.client.post(
            "/api/v1/shortcut/parse",
            json={"url": "https://example.com/video"},
            headers=headers,
        )
        self.assertEqual(old_token_result.status_code, 401)

        new_headers = {
            "Authorization": f"Bearer {new_token}",
            "X-Shortcut-Installation": self.install_id,
        }
        with patch("src.api.parse._execute_parse", return_value=({"succ": True}, 200)):
            new_token_result = self.client.post(
                "/api/v1/shortcut/parse",
                json={"url": "https://example.com/video"},
                headers=new_headers,
            )
        self.assertEqual(new_token_result.status_code, 200)
        with self.app.app_context():
            token_rows = get_db().execute("SELECT COUNT(*) AS n FROM shortcut_tokens").fetchone()["n"]
        self.assertEqual(token_rows, 1)


    def test_keydrop_documented_duration_payload_supports_year_membership(self):
        self.activate()
        response = self.apply_reward({"plan": "pro", "duration": {"days": 365}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "applied")
        with self.app.app_context():
            user = get_db().execute("SELECT expires_at FROM users LIMIT 1").fetchone()
        from datetime import datetime, timezone
        remaining = datetime.fromisoformat(user["expires_at"]) - datetime.now(timezone.utc)
        self.assertGreater(remaining.total_seconds(), 364 * 86400)
        self.assertLessEqual(remaining.total_seconds(), 365 * 86400 + 5)

    def test_credit_amount_is_dynamic_and_bundle_applies_both_entitlements(self):
        self.activate()
        credits = self.apply_reward({"amount": 2500})
        self.assertEqual(credits.get_json()["status"], "applied")
        bundle = self.apply_reward({
            "kind": "bundle", "credits": 750, "duration": {"days": 90}
        })
        self.assertEqual(bundle.get_json()["status"], "applied")
        with self.app.app_context():
            user = get_db().execute(
                "SELECT credits, expires_at FROM users LIMIT 1"
            ).fetchone()
        self.assertEqual(user["credits"], 3250)
        from datetime import datetime, timedelta, timezone
        expiry = datetime.fromisoformat(user["expires_at"])
        self.assertGreater(expiry, datetime.now(timezone.utc) + timedelta(days=89))

    def test_permanent_membership_is_recorded_and_blocks_expiring_cards(self):
        self.activate()
        lifetime = self.apply_reward({
            "plan": "pro", "duration": {"type": "permanent"}
        })
        self.assertEqual(lifetime.get_json()["status"], "applied")
        with self.app.app_context():
            db = get_db()
            user = db.execute("SELECT expires_at FROM users LIMIT 1").fetchone()
            operation = db.execute(
                "SELECT permanent, days FROM keydrop_reward_operations "
                "WHERE action='apply' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        self.assertIsNone(user["expires_at"])
        self.assertEqual(operation["permanent"], 1)
        self.assertEqual(operation["days"], 0)
        monthly = self.apply_reward({"kind": "membership", "days": 30})
        self.assertEqual(monthly.get_json()["status"], "rejected")

if __name__ == "__main__":
    unittest.main()
