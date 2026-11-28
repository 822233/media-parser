"""平台展示数据：主页与在线解析页共用本地品牌图标。"""

from src.parser_factory import ParserFactory


# 图标均由项目静态目录提供，不依赖第三方 CDN。
# 已核实的品牌标志使用对应素材；无可靠官方图形素材的平台使用项目原创文字型 SVG 标识。
# 文字型标识用于界面识别，不冒充平台官方商标图形。
_BRANDS = {
    "小红书": ("xiaohongshu.svg", "FF2442"),
    "抖音": ("douyin.svg", "161823"),
    "TikTok": ("tiktok.svg", "111111"),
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
    "番茄小说": ("fanqie-novel.svg", "FF4F00"),
    "腾讯元宝": ("yuanbao.svg", "00C896"),
    "央视": ("cctv.svg", "1F2937"),
    "得物": ("dewu.svg", "8B98A5"),
    "红果短剧": ("hongguo.svg", "FF4F4F"),
    "红果漫剧": ("hongguo.svg", "FF4F4F"),
    "闲鱼": ("xianyu.svg", "FEE50F"),
    "星绘AI": ("xinghui-ai.svg", "7158E2"),
    "好看视频": ("haokan-video.svg", "246BCE"),
    "快影": ("kuaijing.svg", "16A6A0"),
    "梨视频": ("pear-video.svg", "F5A623"),
    "绿洲": ("oasis.svg", "38A879"),
    "美拍": ("meipai.svg", "F05A9D"),
    "配音秀": ("peiyinxiu.svg", "7657C8"),
    "松果时刻": ("pinecone-moment.svg", "D18A35"),
    "皮皮搞笑": ("pipigaoxiao.svg", "F07835"),
    "皮皮虾": ("pipixia.svg", "F18A2A"),
    "全民K歌": ("quanmin-kge.svg", "22A6D5"),
    "Soul": ("soul.svg", "101010"),
    "腾讯频道": ("tencent-channel.svg", "1686E8"),
    "微视": ("weishi.svg", "F34F65"),
    "小云雀AI": ("xiaoyunque-ai.svg", "3B73D9"),
    "新片场": ("xinpianchang.svg", "222222"),
    "央视频": ("yangshipin.svg", "D92B32"),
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
        logo_path = f"images/platforms/{filename}"

    return {
        "name": label,
        "logo_path": logo_path,
        "color": f"#{color}",
        "monogram": label[:2] or "平台",
    }


def get_supported_platforms_display():
    """返回解析器注册表中的平台展示列表，主页与控制台共用。"""
    return [
        platform_display_info(name)
        for name in ParserFactory.get_supported_platforms()
    ]
