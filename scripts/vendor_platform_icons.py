#!/usr/bin/env python3
"""从平台映射读取真实远程图标地址，批量镜像到仓库静态目录。"""
import ast
import mimetypes
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "src/utils/platform_display.py"
ASSET_DIR = ROOT / "static/images/platforms"
MAX_BYTES = 6 * 1024 * 1024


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


def extension_for(url, content_type, data):
    content_type = content_type.split(";", 1)[0].strip().lower()
    if data.lstrip().startswith(b"<svg") or b"<svg" in data[:2048].lower():
        return ".svg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    guessed = mimetypes.guess_extension(content_type)
    if guessed in {".png", ".jpg", ".jpeg", ".svg", ".webp"}:
        return ".jpg" if guessed == ".jpeg" else guessed
    raise RuntimeError(f"无法识别图标格式：{url} ({content_type})")


def main():
    source = MAPPING.read_text(encoding="utf-8")
    entries = remote_entries(source)
    if not entries:
        print("映射中没有远程图标，无需处理。")
        return

    for index, (url, alias) in enumerate(entries.items(), start=1):
        request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MediaParserIconVendor/1.0)"})
        with urlopen(request, timeout=40) as response:
            data = response.read(MAX_BYTES + 1)
            content_type = response.headers.get("Content-Type", "")
        if not data or len(data) > MAX_BYTES:
            raise RuntimeError(f"图标为空或超过 6 MiB：{alias}")
        extension = extension_for(url, content_type, data)
        filename = f"platform-remote-{index:02d}{extension}"
        (ASSET_DIR / filename).write_bytes(data)
        source = source.replace(url, filename)
        print(f"已镜像：{alias} -> {filename}（{len(data)} 字节）")

    if "https://" in source or "http://" in source:
        raise RuntimeError("映射文件仍存在远程地址，停止提交")
    MAPPING.write_text(source, encoding="utf-8")
    print(f"完成：{len(entries)} 个唯一远程图标已本地化。")


if __name__ == "__main__":
    main()
