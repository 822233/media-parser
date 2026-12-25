"""平台展示数据：主页与在线解析页共用本地品牌图标。"""

from src.parser_factory import ParserFactory


# 平台品牌图标优先使用 App Store 图标或可核实的品牌标志；远程来源均记录在 ATTRIBUTION.md。
_BRANDS = {
    "小红书": ("xiaohongshu.svg", "FF2442"),
    "抖音": ("douyin.svg", "161823"),
    "TikTok": ("tiktok.svg", "111111"),
    "X": ("x.svg", "000000"),
    "快手": ("kuaishou.svg", "FF4906"),
    "哔哩哔哩": ("bilibili.svg", "00A1D6"),
    "B站": ("bilibili.svg", "00A1D6"),
    "微博": ("weibo.svg", "E6162D"),
    "新浪微博": ("weibo.svg", "E6162D"),
    "知乎": ("zhihu.svg", "0084FF"),
    "豆瓣": ("douban.svg", "06B30C"),
    "网易云音乐": ("netease-cloud-music.svg", "D81E06"),
    "QQ音乐": ("qq-music.svg", "00C853"),
    "视频号": ("wechat-channels.svg", "07C160"),
    "微信视频号": ("wechat-channels.svg", "07C160"),
    "微信公众号": ("wechat-mp.svg", "00CC7A"),
    "微信": ("wechat.svg", "6BB657"),
    "西瓜视频": ("xigua-video.svg", "FF2C61"),
    "今日头条": ("toutiao.svg", "FF353C"),
    "虎牙": ("huya.svg", "FFD732"),
    "斗鱼": ("douyu.svg", "FF7A00"),
    "网易LOFTER": ("lofter.svg", "A5B8B8"),
    "LOFTER": ("lofter.svg", "A5B8B8"),
    "即梦": ("jimeng.svg", "615CED"),
    "即梦AI": ("jimeng.svg", "615CED"),
    "豆包": ("doubao.svg", "1E37FC"),
    "可灵": ("kling.svg", "0DF35E"),
    "可灵AI": ("kling.svg", "0DF35E"),
    "海螺AI": ("hailuo.svg", "E9405D"),
    "通义千问": ("qwen.svg", "615CED"),
    "千问": ("qwen.svg", "615CED"),
    "夸克": ("quark.svg", "0D53FF"),
    "夸克AI": ("quark.svg", "0D53FF"),
    "百度": ("baidu.svg", "2932E1"),
    "QQ": ("qq.svg", "EA1C26"),
    "剪映": ("capcut.svg", "111111"),
    "AcFun": ("acfun.svg", "FD4C5D"),
    "酷狗音乐": ("kugou-music.svg", "3D8BFA"),
    "汽水音乐": ("qishui-music.svg", "16B8A6"),
    "最右": ("zuiyou.svg", "5F27CD"),
    "拼多多": ("pinduoduo.svg", "E32C1C"),
    "番茄小说": ("platform-remote-01.png", "FF4F00"),
    "腾讯元宝": ("yuanbao.svg", "00C896"),
    "央视": ("cctv.svg", "1F2937"),
    "得物": ("platform-remote-02.jpg", "111111"),
    "红果短剧": ("platform-remote-03.png", "FF4F4F"),
    "红果漫剧": ("platform-remote-03.png", "FF4F4F"),
    "闲鱼": ("platform-remote-04.png", "FEE50F"),
    "星绘AI": ("platform-remote-05.png", "7158E2"),
    "好看视频": ("platform-remote-06.png", "246BCE"),
    "快影": ("platform-remote-07.png", "16A6A0"),
    "梨视频": ("platform-remote-08.png", "F5A623"),
    "绿洲": ("platform-remote-09.png", "38A879"),
    "美拍": ("platform-remote-10.png", "F05A9D"),
    "配音秀": ("platform-remote-11.jpg", "7657C8"),
    "松果时刻": ("platform-remote-12.png", "D18A35"),
    "皮皮搞笑": ("platform-remote-13.png", "F07835"),
    "皮皮虾": ("platform-remote-14.png", "F18A2A"),
    "全民K歌": ("platform-remote-15.png", "22A6D5"),
    "Soul": ("platform-remote-16.png", "101010"),
    "腾讯频道": ("platform-remote-17.svg", "1686E8"),
    "微视": ("platform-remote-18.png", "111111"),
    "小云雀AI": ("platform-remote-19.png", "3B73D9"),
    "新片场": ("platform-remote-20.png", "222222"),
    "央视频": ("platform-remote-21.png", "D92B32"),
}


def platform_display_info(name):
    """将解析器注册名转换为本地品牌图标和文字兜底数据。"""
    label = str(name or "").strip()
    brand = _BRANDS.get(label)
    if brand is None:
        normalized = label.replace(" ", "").casefold()
        brand = next(
            (
                value
                for alias, value in _BRANDS.items()
                if alias.replace(" ", "").casefold() == normalized
            ),
            None,
        )

    logo_path = ""
    color = "64748B"
    if brand:
        filename, color = brand
        logo_path = filename if filename.startswith("https://") else f"images/platforms/{filename}"

    logo_variant = "wide" if brand and filename in {"acfun.svg", "cctv.svg"} else "square"

    return {
        "name": label,
        "logo_path": logo_path,
        "logo_variant": logo_variant,
        "color": f"#{color}",
        "monogram": label[:2] or "平台",
    }


def get_supported_platforms_display():
    """返回解析器注册表中的平台展示列表，主页与控制台共用。"""
    return [
        platform_display_info(name)
        for name in ParserFactory.get_supported_platforms()
    ]
