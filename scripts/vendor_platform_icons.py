#!/usr/bin/env python3
"""将平台展示映射中的远程图标下载为仓库内静态资源。"""
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "src/utils/platform_display.py"
ASSET_DIR = ROOT / "static/images/platforms"

ASSETS = {
    "fanqie-novel.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/dd/c7/af/ddc7af1b-7744-5b13-b7ca-d9986c9e9a78/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
    "dewu.png": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/a4/98/94/a4989486-4e95-9393-216d-f61fcfd14c63/Placeholder.mill/512x512bb.png",
    "hongguo.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a3/ae/71/a3ae7189-4183-3563-fe6d-7cf8b0582f09/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
    "xianyu.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/e7/fa/83/e7fa83ba-6d7c-e7a8-a2e5-a576c7635935/AppIcon-0-0-1x_U007epad-0-1-0-sRGB-85-220.png/512x512bb.png",
    "xinghui-ai.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/d2/78/e6/d278e6cc-c337-60c5-a3aa-233f94f2e6fc/AppIcon-0-0-1x_U007ephone-0-11-0-0-85-220.png/512x512bb.png",
    "haokan.png": "https://raw.githubusercontent.com/cherry2401/tai-video/main/public/icon/haokan.png",
    "kuaiying.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/65/c1/05/65c1050c-5dca-8e6b-4874-9e531a24d618/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
    "梨视频.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6b/b6/fe/6bb6fe1d-c9ae-46f8-65f3-13ee715311e4/AppIcon-0-0-1x_U007emarketing-0-6-0-0-85-220.png/512x512bb.png",
    "lvzhou.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/34/5b/b0/345bb010-ff63-1723-9ddb-d3166cbf1e11/AppIcon-0-0-1x_U007emarketing-0-3-0-0-85-220.png/512x512bb.png",
    "meipai.png": "https://raw.githubusercontent.com/WYQilin/remove-water-mark-mp/master/images/logo-meipai.png",
    "peiyinxiu.png": "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource221/v4/1f/c0/cd/1fc0cdde-b15d-707b-dea4-e35a37fe76bb/Placeholder.mill/512x512bb.png",
    "songguo.png": "https://www.pineconemoment.com/_next/image?q=75&url=%2F_next%2Fstatic%2Fmedia%2Flogo-icon.7214a9f6.png&w=256",
    "pipigagaoxiao.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/51/1d/2a/511d2acb-d927-b4e2-a910-f5983162323d/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.png",
    "pipixia.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple116/v4/c8/f7/2f/c8f72f74-2e4c-8a19-a4c1-2bc5f287537e/AppIcon-0-0-1x_U007emarketing-0-0-0-6-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
    "全民k歌.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple126/v4/af/0a/87/af0a8709-c8a6-094a-830c-8cc0842f9a18/AppIcon-0-0-1x_U007emarketing-0-0-0-10-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
    "soul.png": "https://is5-ssl.mzstatic.com/image/thumb/Purple112/v4/08/dc/4d/08dc4dd6-e956-7e0a-2009-55922c93fdd7/AppIcon-0-0-1x_U007emarketing-0-0-0-7-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/512x512bb.png",
    "qq-channel.svg": "https://upload.wikimedia.org/wikipedia/commons/9/91/QQ%E9%A2%91%E9%81%93Logo.svg",
    "weishi.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/4f/e3/ab/4fe3ab3b-95ae-6c4f-1a1a-7bfb9738ed3a/AppIcon-0-0-1x_U007emarketing-0-7-0-0-sRGB-85-220.png/512x512bb.png",
    "xiaoyunque-ai.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/ac/a8/ce/aca8ceb5-de67-8ef9-6e02-e712b3ae6879/AppIcon-0-0-1x_U007ephone-0-1-85-220.png/512x512bb.png",
    "xinpianchang.png": "https://play-lh.googleusercontent.com/udQZA7C5CWqe57shGZdjL34Q3QKir4-gvie9pXR1sLC1e5uO9d_9gXTvzipN1KzlP3Ty43GggbKohXnePyCy=w512",
    "yangshipin.png": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/68/19/62/68196204-7949-8e89-866b-84f23eeb4210/AppIcon-1x_U007emarketing-0-8-0-0-sRGB-85-220-0.png/512x512bb.png",
}

def main():
    source = MAPPING.read_text(encoding="utf-8")
    replacements = {}
    for filename, url in ASSETS.items():
        request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MediaParserIconVendor/1.0)"})
        with urlopen(request, timeout=35) as response:
            data = response.read(6 * 1024 * 1024 + 1)
            content_type = response.headers.get("Content-Type", "").lower()
        if len(data) > 6 * 1024 * 1024:
            raise RuntimeError(f"图标文件过大：{filename}")
        if filename.endswith(".svg"):
            if b"<svg" not in data[:4096].lower():
                raise RuntimeError(f"SVG内容无效：{filename} ({content_type})")
        elif not (data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8\xff")):
            raise RuntimeError(f"图片内容无效：{filename} ({content_type})")
        (ASSET_DIR / filename).write_bytes(data)
        replacements[url] = filename
        print(f"已本地化：{filename}（{len(data)} 字节）")

    for url, filename in replacements.items():
        if url not in source:
            raise RuntimeError(f"映射源已变化，未找到URL：{url}")
        source = source.replace(url, filename)
    if "https://" in source:
        raise RuntimeError("平台图标映射仍包含远程HTTPS地址，停止提交")
    MAPPING.write_text(source, encoding="utf-8")
    print(f"完成：{len(ASSETS)} 个图标已写入 static/images/platforms，映射已改为本地路径。")

if __name__ == "__main__":
    main()
