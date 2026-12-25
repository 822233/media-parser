# Ubuntu 轻量原生部署

本方案面向没有 Docker、内存较小的 Ubuntu 服务器。它与现有 Docker Compose 部署并存，不修改原 Docker 文件，也不接管其他项目。

## 部署特性

- 使用独立 Python 3.11，由 Astral uv 管理；不替换系统 Python。
- 使用一个 Gunicorn 同步 Worker，降低常驻内存与并发开销。
- 仅监听 `127.0.0.1:8051`，由现有 Cloudflare Tunnel 或反向代理转发。
- 使用独立的 `media-parser` 系统账户运行。
- SQLite、会话密钥和日志保存在项目 `data/`、`logs/` 目录。
- systemd 自动重启，并启用基础文件系统隔离。
- 依赖只接受预编译 wheel；没有兼容 wheel 时停止，不在小内存服务器上现场编译。

## 部署前提

- Ubuntu 20.04 或更新版本，使用 systemd。
- 已安装 Git、curl、ca-certificates、iproute2。
- 项目放在 `/opt/media-parser`。
- 8051 端口未被其他程序占用。
- 服务器可以访问 Astral uv 下载站点和 Python 包索引。

## 首次部署

先克隆项目的集成分支：

```bash
sudo git clone --branch integration/keydrop-cards https://github.com/822233/media-parser.git /opt/media-parser
cd /opt/media-parser
sudo bash scripts/deploy-native.sh
```

脚本会创建独立服务账户、独立 Python 环境、依赖、配置模板和 systemd 服务。它不会安装 Docker、修改防火墙、重启服务器或操作其他 systemd 服务。

如果项目目录已经存在，不要再次 clone 覆盖；进入现有目录执行部署脚本即可。

## 配置卡密服务

首次运行会在项目根目录生成 `.env`。请在服务器本地编辑该文件，不要把密钥粘贴到聊天或提交到 Git：

- `KEYDROP_API_URL`
- `KEYDROP_API_TOKEN`
- `KEYDROP_PRODUCT_ID`
- `KEYDROP_IDENTITY_SECRET`
- `KEYDROP_EXTERNAL_REWARD_SECRET`
- `SHORTCUT_TOKEN_SECRET`

密钥必须使用独立随机值并长期保存；其中回调密钥须与 Keydrop Worker 的配置完全一致。配置完成后执行：

```bash
sudo systemctl restart media-parser
```

没有完成 Keydrop 生产配置时，普通解析服务仍可运行，但快捷指令卡密激活接口会返回未配置错误。

## 日常检查

```bash
sudo systemctl status media-parser --no-pager
curl --fail http://127.0.0.1:8051/api/health
sudo journalctl -u media-parser -n 100 --no-pager
free -h
```

## 回滚与数据保护

停止服务：

```bash
sudo systemctl stop media-parser
```

项目数据位于 `/opt/media-parser/data`，日志位于 `/opt/media-parser/logs`，配置位于 `/opt/media-parser/.env`。升级代码前应先备份这三个位置；不要删除数据目录或覆盖现有数据库。

本脚本不会自动配置 Cloudflare Tunnel。应在确认现有隧道运行位置和配置后，再单独添加 `york.qd.je` 到 `127.0.0.1:8051` 的路由，避免影响现有 `scp-store.cheapyun.com` 服务。
