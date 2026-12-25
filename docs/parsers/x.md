# X（Twitter）解析说明

## 支持范围

- 公开帖子链接：`x.com/<用户名>/status/<帖子ID>`、`twitter.com/<用户名>/status/<帖子ID>`
- 提取公开视频直链、标题/正文、封面、作者信息。
- 选择 yt-dlp 返回的最高分辨率、带音轨 MP4/WebM 格式。
- 私密、受保护、年龄限制或要求登录的帖子可能无法匿名解析；是否可用取决于 X 当前接口策略。

## 实现来源

解析能力复用上游项目 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的 Twitter/X Extractor，不复制其内部实现。项目通过 Python API 仅提取元数据和媒体 URL，不在服务器下载视频文件。

## 依赖

`requirements.txt` 固定 yt-dlp 版本，避免上游版本漂移导致未验证变更。更新依赖时应运行 X 解析器测试和完整回归测试。
