import unittest
from unittest.mock import patch

from app import app


class LandingErrorFriendlyTest(unittest.TestCase):
    def setUp(self):
        app.testing = True
        self.client = app.test_client()

    def test_landing_page_has_friendly_error_elements(self):
        """验证首页渲染包含结构化的友好错误卡片及操作组件"""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        # 检查错误卡片核心 DOM 结构与排查建议框
        self.assertIn('id="errorState"', html)
        self.assertIn('id="errorTitle"', html)
        self.assertIn('id="errorMsg"', html)
        self.assertIn('id="errorHintBox"', html)
        self.assertIn('id="errorHint"', html)
        self.assertIn('id="errorTag"', html)
        self.assertIn('bg-amber-50/70', html)
        self.assertIn('border-amber-200/80', html)

    def test_disabled_public_demo_prompts_login_and_returns_to_online_parser(self):
        settings = {"homepage_enabled": "1", "global_api_enabled": "1", "demo_enabled": "0"}
        with patch("src.web.views.setting", side_effect=lambda key, default=None: settings.get(key, default)):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("在线解析请登录后使用", html)
        self.assertIn("登录后使用", html)
        self.assertRegex(html, r'href="/auth/login\?next=(?:/console/parse|%2Fconsole%2Fparse)"')
        self.assertNotIn('id="parseBtn"', html)
        self.assertNotIn('id="parseUrl" rows="3"', html)

    def test_disabled_global_api_does_not_suggest_login_as_a_workaround(self):
        settings = {"homepage_enabled": "1", "global_api_enabled": "0", "demo_enabled": "1"}
        with patch("src.web.views.setting", side_effect=lambda key, default=None: settings.get(key, default)):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("在线解析服务暂时暂停", html)
        self.assertNotIn("在线解析请登录后使用", html)
        self.assertNotIn('id="parseBtn"', html)

    def test_landing_page_script_contains_error_formatting_and_masking(self):
        """验证首页脚本包含错误码友好转译与 Cookie 等运维黑话脱敏逻辑"""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        # 检查转译函数与敏感信息脱敏逻辑
        self.assertIn("function formatUserErrorMessage(payload)", html)
        self.assertIn("function displayError(info)", html)
        self.assertIn("function fillSampleUrl()", html)
        self.assertIn("_COOKIE_REQUIRED", html)
        self.assertIn("目标平台在线体验受限", html)
        self.assertIn("未检测到有效链接", html)
        self.assertIn("建议尝试解析抖音、B站、快手等平台公开作品体验。", html)


    def test_toast_renders_message_as_text_not_html(self):
        from pathlib import Path

        template = Path("templates/landing.html").read_text(encoding="utf-8")
        self.assertIn("textSpan.textContent = message == null ? '' : String(message);", template)
        self.assertNotIn("toast.innerHTML = `${icon}<span>${message}</span>`;", template)


if __name__ == "__main__":
    unittest.main()
