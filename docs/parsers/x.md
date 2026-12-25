# X（Twitter）解析说明

## 支持范围

- 公开帖子链接：`x.com/<用户名>/status/<帖子ID>`、`twitter.com/<用户名>/status/<帖子ID>`
- 提取公开视频直链、标题/正文、封面、作者信息。
- 选择 yt-dlp 返回的最高分辨率、带音轨 MP4/WebM 格式。
- 私密、受保护、年龄限制或要求登录的帖子可能无法匿名解析；是否可用取决于 X 当前接口策略。
- 可选配置 `X_COOKIE`（建议使用完整的 X 登录 Cookie），让 yt-dlp 使用登录态提取受限内容。未配置时仍按匿名方式解析。
- Cookie 由 yt-dlp 限定在 X 输入域名，避免发送给 `video.twimg.com` 等媒体域名。Cookie 属于账号凭据，不要提交到 Git 或写入日志。

## 实现来源

公开接口适配参考 [vid2context](https://github.com/nirholas/vid2context) 的 X provider（Apache-2.0）公开接口策略和 FxTwitter 响应结构，按本项目的 ParserSession、代理与超时上下文独立适配；yt-dlp 作为第二层兜底，复用其上游维护的 Twitter/X Extractor。项目仅提取元数据和媒体 URL，不在服务器下载视频文件。

## 依赖

`requirements.txt` 固定 yt-dlp 版本，避免上游版本漂移导致未验证变更。更新依赖时应运行 X 解析器测试和完整回归测试。

## Cookie 配置

在服务器环境变量中配置：

```env
X_COOKIE="auth_token=你的登录令牌; ct0=你的CSRF令牌; 其他Cookie字段=值;"
```

也可通过容器环境变量注入。配置后无需修改分享链接；原始 X 链接仍可直接提交。请使用有权访问目标帖子的账号会话，并确保 Cookie 未过期。