"""平台展示数据：统一为主页与在线解析页提供品牌图标和名称。"""

from src.parser_factory import ParserFactory


# Simple Icons 官方 CDN；未配置品牌图标的平台会使用文字标识兜底。
_BRANDS = {
    "小红书": ("xiaohongshu", "E4405F"),
    "抖音": ("tiktok", "111111"),
    "TikTok": ("tiktok", "111111"),
    "快手": ("kuaishou", "FF4906"),
    "哔哩哔哩": ("bilibili", "00A1D6"),
    "B站": ("bilibili", "00A1D6"),
    "微博": ("sinaweibo", "E6162D"),
    "新浪微博": ("sinaweibo", "E6162D"),
    "知乎": ("zhihu", "0084FF"),
    "AcFun": ("acfun", "F09199"),
    "豆瓣": ("douban", "2D963D"),
    "网易云音乐": ("neteasecloudmusic", "C20C0C"),
    "QQ音乐": ("qqmusic", "31C27C"),
    "酷狗音乐": ("kugou", "1E90FF"),
    "微信视频号": ("wechat", "07C160"),
    "视频号": ("wechat", "07C160"),
    "微信公众号": ("wechat", "07C160"),
    "西瓜视频": ("bytedance", "111111"),
    "今日头条": ("bytedance", "E1251B"),
    "剪映": ("capcut", "111111"),
    "得物": ("poizon", "111111"),
    "拼多多": ("pinduoduo", "E02E24"),
    "闲鱼": ("alibaba", "FF6A00"),
    "即梦": ("bytedance", "111111"),
    "豆包": ("bytedance", "111111"),
    "可灵": ("kuaishou", "FF4906"),
    "海螺AI": ("minimax", "111111"),
}


def platform_display_info(name):
    """将解析器注册名转换为可直接用于界面展示的数据。"""
    label = str(name or "").strip()
    brand = _BRANDS.get(label)
    if brand is None:
        normalized = label.replace(" ", "").lower()
        for alias, value in _BRANDS.items():
            if alias.replace(" ", "").lower() in normalized:
                brand = value
                break

    logo_url = ""
    color = "64748B"
    if brand:
        slug, color = brand
        logo_url = f"https://cdn.simpleicons.org/{slug}/{color}"

    return {
        "name": label,
        "logo_url": logo_url,
        "color": f"#{color}",
        "monogram": label[:2] or "平台",
    }


def get_supported_platforms_display():
    """返回解析器注册表中的平台展示列表，主页与控制台共用。"""
    return [
        platform_display_info(name)
        for name in ParserFactory.get_supported_platforms()
    ]
