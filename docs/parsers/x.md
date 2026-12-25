# X（Twitter）解析说明

## 支持范围

- 公开帖子链接：`x.com/<用户名>/status/<帖子ID>`、`twitter.com/<用户名>/status/<帖子ID>`。
- 支持 `/video/n`、`/photo/n` 媒体位置；位置按帖子附件展示顺序选择，包含图片和视频。
- 提取公开视频直链、标题/正文、封面、作者信息。
- 枚举可用 MP4 档位，优先选择分辨率最高的直链；不在服务器下载媒体文件。
- 私密、受保护、年龄限制、已删除或要求登录的帖子可能无法匿名解析；是否可用取决于 X 当前接口策略。
- 可选配置 `X_COOKIE`，让 yt-dlp 使用登录态作为最后兜底。未配置时仍按匿名方式解析。
- Cookie 仅交给 yt-dlp 处理，并限定在 X 输入域名；不会发送给 Syndication、FxTwitter 或 `video.twimg.com` 媒体域名。Cookie 属于账号凭据，不要提交到 Git 或写入日志。

## 解析优先级

1. X 官方 Syndication 内嵌帖子接口：免 Key、免登录，读取帖子正文、作者及媒体附件。
2. FxTwitter 公开接口：作为第二层公开数据源。
3. yt-dlp 上游 Twitter/X Extractor：作为最后兜底，支持可选 X 登录 Cookie。

每一层失败都会继续尝试下一层；显式指定的媒体位置不存在或不是视频时，不会擅自改成帖子中的其他视频。

## 实现来源

- 官方 Syndication token 与媒体字段适配参考 [vid2context](https://github.com/nirholas/vid2context) 的 X provider（Apache-2.0），按本项目的 ParserSession、代理与超时上下文独立适配。
- FxTwitter 响应结构参考同一项目的公开接口适配。
- yt-dlp 复用上游维护的 Twitter/X Extractor，不复制其下载器实现。

项目仅提取元数据和媒体 URL，不在服务器下载视频文件，也不会向公开第三方 API 发送用户 Cookie。

## 依赖与验证

`requirements.txt` 固定 yt-dlp 版本；Syndication token 使用该版本提供的 JavaScript 数字进制转换实现。更新依赖时应运行 X 解析器测试和完整回归测试。

测试覆盖媒体位置、图片/视频混排、多个 MP4 清晰度、接口优先级和失败回退。真实帖子可能因删除、权限、接口限流或上游策略变化而不可用；单个帖子失败不能推断所有 X 链接均不可解析。

## Cookie 配置

在服务器环境变量中配置：

```env
X_COOKIE="auth_token=你的登录令牌; ct0=你的CSRF令牌; 其他Cookie字段=值;"
```

也可通过容器环境变量注入。配置后无需修改分享链接；原始 X 链接仍可直接提交。请使用有权访问目标帖子的账号会话，并确保 Cookie 未过期。
