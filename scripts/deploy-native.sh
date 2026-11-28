#!/usr/bin/env bash
set -Eeuo pipefail

# 原生部署：不安装 Docker、不改防火墙、不操作其他服务。
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="media-parser"
SERVICE_USER="media-parser"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
PORT="8051"

fail() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

[[ "$(id -u)" -eq 0 ]] || fail "请使用 sudo 运行：sudo bash scripts/deploy-native.sh"
[[ -f "$ROOT_DIR/app.py" && -f "$ROOT_DIR/requirements.txt" ]] || fail "未找到项目文件，请在 Media Parser 仓库中运行。"
command -v systemctl >/dev/null 2>&1 || fail "当前系统没有 systemd。"
command -v curl >/dev/null 2>&1 || fail "缺少 curl，请先安装 curl。"
command -v runuser >/dev/null 2>&1 || fail "缺少 runuser，无法安全切换到专用服务账户。"
command -v ss >/dev/null 2>&1 || fail "缺少 ss（iproute2），无法安全检查 8051 端口占用情况。"

cd "$ROOT_DIR"
[[ "$ROOT_DIR" == "/opt/media-parser" ]] || fail "此服务模板固定使用 /opt/media-parser，请将仓库部署到该路径。"

# 若本服务已经存在，仅停止本服务；不会触碰其他服务。
if systemctl list-unit-files "${SERVICE_NAME}.service" --no-legend 2>/dev/null | grep -q "${SERVICE_NAME}.service"; then
  systemctl stop "$SERVICE_NAME" || true
fi

if ss -ltnH "sport = :$PORT" | grep -q .; then
  fail "端口 $PORT 已被其他进程占用。未停止或修改该进程。"
fi

if ! getent passwd "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$ROOT_DIR" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi

install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 \
  "$ROOT_DIR/data" "$ROOT_DIR/logs" "$ROOT_DIR/.python" "$ROOT_DIR/.uv-cache" "$ROOT_DIR/.venv"
chown -R "$SERVICE_USER:$SERVICE_USER" "$ROOT_DIR/.python" "$ROOT_DIR/.uv-cache" "$ROOT_DIR/.venv"

if [[ ! -f "$ROOT_DIR/.env" ]]; then
  [[ -f "$ROOT_DIR/.env.example" ]] || fail "缺少 .env.example，无法生成配置模板。"
  install -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0600 "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  printf '已从 .env.example 创建 .env；卡密密钥仍为空，需配置后才能启用快捷指令激活。\n'
else
  chown "$SERVICE_USER:$SERVICE_USER" "$ROOT_DIR/.env"
  chmod 0600 "$ROOT_DIR/.env"
fi

# 使用 Astral 官方 uv 安装器管理独立 Python，不替换 Ubuntu 系统 Python。
if ! command -v uv >/dev/null 2>&1; then
  installer="$(mktemp)"
  trap 'rm -f "$installer"' EXIT
  curl --fail --silent --show-error --location https://astral.sh/uv/install.sh -o "$installer" \
    || fail "无法下载 uv 官方安装脚本。"
  env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh "$installer"
  rm -f "$installer"
  trap - EXIT
fi
command -v uv >/dev/null 2>&1 || fail "uv 安装失败。"

runuser -u "$SERVICE_USER" -- env \
  UV_PYTHON_INSTALL_DIR="$ROOT_DIR/.python" \
  UV_CACHE_DIR="$ROOT_DIR/.uv-cache" \
  uv python install 3.11

runuser -u "$SERVICE_USER" -- env \
  UV_PYTHON_INSTALL_DIR="$ROOT_DIR/.python" \
  UV_CACHE_DIR="$ROOT_DIR/.uv-cache" \
  uv venv "$ROOT_DIR/.venv" --python 3.11

# 仅安装有预编译 wheel 的依赖，避免在 1GB 内存机器上本地编译大型 C/C++ 扩展。
runuser -u "$SERVICE_USER" -- env \
  UV_PYTHON_INSTALL_DIR="$ROOT_DIR/.python" \
  UV_CACHE_DIR="$ROOT_DIR/.uv-cache" \
  uv pip install --python "$ROOT_DIR/.venv/bin/python" --only-binary=:all: -r "$ROOT_DIR/requirements.txt"

chmod 0755 "$ROOT_DIR"
chmod -R a+rX "$ROOT_DIR/configs" "$ROOT_DIR/src" "$ROOT_DIR/templates" "$ROOT_DIR/static" 2>/dev/null || true
chown -R "$SERVICE_USER:$SERVICE_USER" "$ROOT_DIR/data" "$ROOT_DIR/logs"

if [[ ! -f "$SERVICE_FILE" ]]; then
  install -m 0644 "$ROOT_DIR/deploy/media-parser.service" "$SERVICE_FILE"
else
  printf '检测到已有 %s，保留现有 systemd 配置，不覆盖用户修改。\n' "$SERVICE_FILE"
fi

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
systemctl restart "$SERVICE_NAME"

health_url="http://127.0.0.1:$PORT/api/health"
for attempt in $(seq 1 60); do
  if curl --silent --fail --max-time 3 "$health_url" >/dev/null 2>&1; then
    printf '\n部署成功：健康检查通过（%s）。\n' "$health_url"
    systemctl --no-pager --full status "$SERVICE_NAME"
    exit 0
  fi
  sleep 2
done

printf '\n部署未通过：等待 120 秒后健康检查仍未成功。最近日志：\n' >&2
journalctl -u "$SERVICE_NAME" -n 100 --no-pager >&2 || true
exit 1
