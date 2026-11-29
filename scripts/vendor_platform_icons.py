#!/usr/bin/env python3
"""批量镜像平台官方图标，并验证映射引用的本地图片完整性。"""
import argparse
import ast
import json
import mimetypes
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "src/utils/platform_display.py"
ASSET_DIR = ROOT / "static/images/platforms"
MAX_BYTES = 6 * 1024 * 1024
APP_STORE_IDS = {"得物": "1012871328", "配音秀": "746925035"}


def remote_entries(source):
    tree = ast.parse(source)
    brands = next(
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_BRANDS" for target in node.targets)
    )
    entries = {}
    for alias, pair in ast.literal_eval(brands).items():
        url = pair[0]
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            entries.setdefault(url, alias)
    return entries


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MediaParserIconVendor/1.0)"})
    with urlopen(request, timeout=40) as response:
        data = response.read(MAX_BYTES + 1)
        content_type = response.headers.get("Content-Type", "")
    if not data or len(data) > MAX_BYTES:
        raise RuntimeError(f"资源为空或超过 6 MiB：{url}")
    return data, content_type


def resolve_placeholder(alias, url):
    if "Placeholder.mill" not in url:
        return url
    app_id = APP_STORE_IDS.get(alias)
    if not app_id:
        raise RuntimeError(f"{alias} 使用了 Apple 占位图，但没有配置 App Store 应用 ID")
    lookup = "https://itunes.apple.com/lookup?" + urlencode({"id": app_id, "country": "cn"})
    payload, _ = fetch(lookup)
    apps = json.loads(payload.decode("utf-8")).get("results") or []
    if not apps or not apps[0].get("artworkUrl512"):
        raise RuntimeError(f"无法从 Apple App Store 获取 {alias} 的官方应用图标")
    return apps[0]["artworkUrl512"]


def image_extension(data, content_type, url):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) < 24:
            raise RuntimeError(f"PNG 文件头不完整：{url}")
        width, height = struct.unpack(">II", data[16:24])
        if not width or not height:
            raise RuntimeError(f"PNG 图片尺寸无效：{url}")
        return ".png"
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 13:
        return ".gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    try:
        root = ET.fromstring(data)
        if root.tag.rsplit("}", 1)[-1].lower() == "svg":
            return ".svg"
    except ET.ParseError:
        pass
    raise RuntimeError(f"下载内容不是可识别的图片文件：{url}（{content_type}）")


def validate_local_assets(source):
    tree = ast.parse(source)
    brands = next(
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_BRANDS" for target in node.targets)
    )
    failures = []
    for alias, pair in ast.literal_eval(brands).items():
        filename = pair[0]
        if not isinstance(filename, str) or filename.startswith(("https://", "http://")):
            failures.append(f"{alias}：仍引用远程地址")
            continue
        path = ASSET_DIR / filename
        if not path.is_file() or path.stat().st_size == 0:
            failures.append(f"{alias}：缺少 {filename}")
            continue
        try:
            image_extension(path.read_bytes(), mimetypes.guess_type(path.name)[0] or "", str(path))
        except RuntimeError as exc:
            failures.append(f"{alias}：{exc}")
    if failures:
        raise RuntimeError("本地图标校验失败：\n" + "\n".join(failures))
    print(f"本地图标校验通过：{len(ast.literal_eval(brands))} 个平台映射均有有效图片文件。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只验证映射和本地图片，不下载")
    args = parser.parse_args()
    source = MAPPING.read_text(encoding="utf-8")
    entries = remote_entries(source)
    if args.check:
        if entries:
            raise RuntimeError(f"仍有 {len(entries)} 个远程图标地址未本地化")
        validate_local_assets(source)
        return

    if entries:
        for index, (original_url, alias) in enumerate(entries.items(), start=1):
            url = resolve_placeholder(alias, original_url)
            data, content_type = fetch(url)
            extension = image_extension(data, content_type, url)
            filename = f"platform-remote-{index:02d}{extension}"
            ASSET_DIR.mkdir(parents=True, exist_ok=True)
            (ASSET_DIR / filename).write_bytes(data)
            source = source.replace(original_url, filename)
            print(f"已镜像：{alias} -> {filename}（{len(data)} 字节）")
        if remote_entries(source):
            raise RuntimeError("平台映射中仍存在远程图标地址，停止提交")
        MAPPING.write_text(source, encoding="utf-8")
    else:
        print("映射中没有远程图标，执行完整性检查。")
    validate_local_assets(source)


if __name__ == "__main__":
    main()
