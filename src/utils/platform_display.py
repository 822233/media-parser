"""平台展示数据：主页与在线解析页共用本地品牌图标。"""

from src.parser_factory import ParserFactory


# 平台品牌图标优先使用 App Store 图标或可核实的品牌标志；远程来源均记录在 ATTRIBUTION.md。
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
    "番茄小说": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/dd/c7/af/ddc7af1b-7744-5b13-b7ca-d9986c9e9a78/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/1200x630wa.png", "FF4F00"),
    "腾讯元宝": ("yuanbao.svg", "00C896"),
    "央视": ("cctv.svg", "1F2937"),
    "得物": ("https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/a4/98/94/a4989486-4e95-9393-216d-f61fcfd14c63/Placeholder.mill/1200x630wa.jpg", "111111"),
    "红果短剧": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a3/ae/71/a3ae7189-4183-3563-fe6d-7cf8b0582f09/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png", "FF4F4F"),
    "红果漫剧": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a3/ae/71/a3ae7189-4183-3563-fe6d-7cf8b0582f09/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png", "FF4F4F"),
    "闲鱼": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/e7/fa/83/e7fa83ba-6d7c-e7a8-a2e5-a576c7635935/AppIcon-0-0-1x_U007epad-0-1-0-sRGB-85-220.png/512x512bb.png", "FEE50F"),
    "星绘AI": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/d2/78/e6/d278e6cc-c337-60c5-a3aa-233f94f2e6fc/AppIcon-0-0-1x_U007ephone-0-11-0-0-85-220.png/512x512bb.png", "7158E2"),
    "好看视频": ("https://raw.githubusercontent.com/cherry2401/tai-video/main/public/icon/haokan.png", "246BCE"),
    "快影": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/65/c1/05/65c1050c-5dca-8e6b-4874-9e531a24d618/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png", "16A6A0"),
    "梨视频": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6b/b6/fe/6bb6fe1d-c9ae-46f8-65f3-13ee715311e4/AppIcon-0-0-1x_U007emarketing-0-6-0-0-85-220.png/512x512bb.png", "F5A623"),
    "绿洲": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/34/5b/b0/345bb010-ff63-1723-9ddb-d3166cbf1e11/AppIcon-0-0-1x_U007emarketing-0-3-0-0-85-220.png/512x512bb.png", "38A879"),
    "美拍": ("https://raw.githubusercontent.com/WYQilin/remove-water-mark-mp/master/images/logo-meipai.png", "F05A9D"),
    "配音秀": ("https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/1f/c0/cd/1fc0cdde-b15d-707b-dea4-e35a37fe76bb/Placeholder.mill/1200x630wa.jpg", "7657C8"),
    "松果时刻": ("https://www.pineconemoment.com/_next/image?q=75&url=%2F_next%2Fstatic%2Fmedia%2Flogo-icon.7214a9f6.png&w=256", "D18A35"),
    "皮皮搞笑": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/51/1d/2a/511d2acb-d927-b4e2-a910-f5983162323d/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png", "F07835"),
    "皮皮虾": ("https://is1-ssl.mzstatic.com/image/thumb/Purple116/v4/c8/f7/2f/c8f72f74-2e4c-8a19-a4c1-2bc5f287537e/AppIcon-0-0-1x_U007emarketing-0-0-0-6-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png", "F18A2A"),
    "全民K歌": ("https://is1-ssl.mzstatic.com/image/thumb/Purple126/v4/af/0a/87/af0a8709-c8a6-094a-830c-8cc0842f9a18/AppIcon-0-0-1x_U007emarketing-0-0-0-10-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png", "22A6D5"),
    "Soul": ("https://is5-ssl.mzstatic.com/image/thumb/Purple112/v4/08/dc/4d/08dc4dd6-e956-7e0a-2009-55922c93fdd7/AppIcon-0-0-1x_U007emarketing-0-0-0-7-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png", "101010"),
    "腾讯频道": ("https://upload.wikimedia.org/wikipedia/commons/9/91/QQ%E9%A2%91%E9%81%93Logo.svg", "1686E8"),
    "微视": ("https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/4f/e3/ab/4fe3ab3b-95ae-6c4f-1a1a-7bfb9738ed3a/AppIcon-0-0-1x_U007emarketing-0-7-0-0-sRGB-85-220.png/1200x630wa.png", "111111"),
    "小云雀AI": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/ac/a8/ce/aca8ceb5-de67-8ef9-6e02-e712b3ae6879/AppIcon-0-0-1x_U007ephone-0-1-85-220.png/512x512bb.png", "3B73D9"),
    "新片场": ("https://play-lh.googleusercontent.com/udQZA7C5CWqe57shGZdjL34Q3QKir4-gvie9pXR1sLC1e5uO9d_9gXTvzipN1KzlP3Ty43GggbKohXnePyCy=w512", "222222"),
    "央视频": ("https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/68/19/62/68196204-7949-8e89-866b-84f23eeb4210/AppIcon-1x_U007emarketing-0-8-0-0-sRGB-85-220-0.png/512x512bb.png", "D92B32"),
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
