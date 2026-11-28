from urllib.parse import urlsplit


def is_http_url(value):
    """仅允许不带用户凭据的 HTTP(S) 绝对 URL。"""
    if not isinstance(value, str):
        return False
    value = value.strip()
    if not value or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value)
        # 读取 port 可触发非法端口号校验。
        _ = parsed.port
        return (
            parsed.scheme.lower() in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False
