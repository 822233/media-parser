import unittest

from src.utils.url_validation import is_http_url


class HttpUrlValidationTest(unittest.TestCase):
    def test_accepts_http_and_https_urls(self):
        self.assertTrue(is_http_url("https://shop.example.com/buy?plan=1"))
        self.assertTrue(is_http_url("http://shop.example.com:8080/order"))

    def test_rejects_unsafe_or_invalid_urls(self):
        for value in (
            "",
            "javascript:alert(1)",
            "data:text/html,hello",
            "//shop.example.com/buy",
            "https://",
            "https://user:password@shop.example.com/",
            "https://shop.example.com:invalid/",
            "https://shop example.com/",
        ):
            with self.subTest(value=value):
                self.assertFalse(is_http_url(value))


if __name__ == "__main__":
    unittest.main()
