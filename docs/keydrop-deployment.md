# Media Parser + Keydrop 部署说明

本文配合 [Keydrop 联合部署指南](https://github.com/822233/keydrop/blob/integration/media-parser/apps/web/DEPLOYMENT.md) 使用。Keydrop 部署在 Cloudflare Workers + D1；Media Parser 独立运行在 Ubuntu 服务器。

## 部署边界

- Media Parser 建议使用独立目录 `/opt/media-parser`。
- 不要复用或覆盖现有 `/opt/subs-check-pro`。
- 默认容器端口为 8051，默认只绑定 `127.0.0.1`。
- 通过 Cloudflare Tunnel 将 `york.qd.je` 转发到 `http://127.0.0.1:8051`。
- 保留现有 Sub-Store 的 8299 端口、域名和 Tunnel 路由。

## 1. 获取代码

当前集成尚在验收分支，先使用：

```sh
git clone -b integration/keydrop-cards https://github.com/822233/media-parser.git /opt/media-parser
cd /opt/media-parser
```

确认该分支的 GitHub Actions 全部通过后再用于正式生产；合并到主分支后可改为克隆 `main`。

## 2. 配置环境

```sh
cp .env.example .env
chmod 600 .env
```

至少配置：

```dotenv
API_ONLY=false
WEB_BIND_ADDRESS=127.0.0.1
WEB_PORT=8051
KEYDROP_API_URL=https://你的-keydrop-worker域名
KEYDROP_API_TOKEN=Keydrop受限API令牌
KEYDROP_PRODUCT_ID=Keydrop商品UUID
KEYDROP_IDENTITY_SECRET=独立生成的64位十六进制密钥
KEYDROP_EXTERNAL_REWARD_SECRET=与Keydrop相同的HMAC密钥
```

生成两项互相独立的 32 字节密钥：

```sh
openssl rand -hex 32
openssl rand -hex 32
```

- 第一项用于 `KEYDROP_IDENTITY_SECRET`，必须长期固定。
- 第二项用于 `KEYDROP_EXTERNAL_REWARD_SECRET`，并且必须与 Keydrop `EXTERNAL_REWARD_SECRETS.MEDIA_PARSER` 完全相同。
- `KEYDROP_API_URL` 填 Keydrop Worker 的 Origin，不是 `https://york.qd.je`。
- API Token 只授予目标商品的 `codes:redeem` 权限。

不要将真实 `.env` 上传到 GitHub 或粘贴到公开 Issue。

## 3. 启动与检查

服务器需预装 Docker Engine 和 Docker Compose v2：

```sh
bash scripts/deploy-server.sh
docker compose ps
docker compose logs --tail=100 web
curl -fsS http://127.0.0.1:8051/api/health
```

数据保存在项目目录的 `data/`，日志保存在 `logs/`。不要删除或覆盖这两个目录；其中包含用户、API Key、权益映射和数据库文件。

修改 `.env` 后执行：

```sh
docker compose up -d
```

如确实需要通过公网 IP:端口直连，可将 `WEB_BIND_ADDRESS` 改为 `0.0.0.0`；使用 Cloudflare Tunnel 时保持默认的 `127.0.0.1`。

## 4. 配置 york.qd.je

在 Cloudflare Tunnel 中新增 Public Hostname：

| 项目 | 值 |
|---|---|
| 主机名 | `york.qd.je` |
| 服务类型 | HTTP |
| 服务地址 | `http://127.0.0.1:8051` |

不要删除或改写现有 `scp-store.cheapyun.com` 路由。Cloudflare Tunnel 负责公网 HTTPS，Tunnel 到服务器本机使用 HTTP 即可。

## 5. 联调顺序

1. 先部署 Keydrop 并完成 `/setup` 初始化。
2. 创建目标商品和仅含 `codes:redeem` 权限的 API Token。
3. 配置 Keydrop `EXTERNAL_REWARD_SECRETS` 与 Media Parser 两端一致的 HMAC 密钥。
4. 部署 Media Parser，检查 `/api/health`。
5. 确认 `https://york.qd.je/api/health` 可访问。
6. 用测试用户、测试卡密验证次数卡、会员卡、组合卡。
7. 验证重复兑换、超时恢复、签名拒绝和撤销边界。

在双端真实联调完成前，不要发售正式卡密。对于回调超时、结果未知的操作，必须沿用原卡密和幂等操作记录核查，不能通过更换操作 ID 盲目重试。
