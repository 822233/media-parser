import io
import os
import tempfile
import unittest

from app import create_app
from src.db import get_db, utcnow


class HomepageImageUploadTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            cursor = get_db().execute(
                "INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)",
                ("admin_upload", "unused", "admin", utcnow()),
            )
            get_db().commit()
            self.admin_id = cursor.lastrowid
        with self.client.session_transaction() as session:
            session["user_id"] = self.admin_id
            session["csrf_token"] = "upload-test-csrf"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_upload_png_and_serve_it(self):
        png = bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
            "0000000b49444154789c636000020000050001a5f61fa00000000049454e44ae426082"
        )
        response = self.client.post(
            "/admin/homepage/upload",
            data={
                "csrf_token": "upload-test-csrf",
                "image": (io.BytesIO(png), "homepage.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertTrue(payload["url"].startswith("/admin/uploads/homepage/"))
        served = self.client.get(payload["url"])
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served.data, png)
        self.assertEqual(served.headers["X-Content-Type-Options"], "nosniff")

    def test_rejects_fake_image_and_missing_csrf(self):
        response = self.client.post(
            "/admin/homepage/upload",
            data={
                "csrf_token": "upload-test-csrf",
                "image": (io.BytesIO(b"<html>not an image</html>"), "fake.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["success"])

        denied = self.client.post(
            "/admin/homepage/upload",
            data={"image": (io.BytesIO(b"not-an-image"), "x.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(denied.status_code, 302)


if __name__ == "__main__":
    unittest.main()
