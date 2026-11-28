#!/usr/bin/env bash
set -Eeuo pipefail

# 只部署当前目录中的 Media Parser，不安装系统软件、不改防火墙、不操作其他 Compose 项目。
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

fail() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

read_env() {
  local key="$1"
  local value
  value="$(sed -nE "s/^[[:space:]]*${key}=(.*)$/\\1/p" .env | tail -n 1)"
  value="${value%$'\r'}"
  if [[ "$value" == \"*\" ]]; then value="${value:1:${#value}-2}"; fi
  if [[ "$value" == \'*\' ]]; then value="${value:1:${#value}-2}"; fi
  printf '%s' "$value"
}

[[ -f .env ]] || fail "缺少 .env。请先从 .env.example 复制并填写配置。"
command -v docker >/dev/null 2>&1 || fail "未安装 Docker Engine。"
docker compose version >/dev/null 2>&1 || fail "未安装 Docker Compose v2。"
docker info >/dev/null 2>&1 || fail "Docker 服务未运行，或当前用户没有 Docker 权限。"

for key in KEYDROP_API_URL KEYDROP_API_TOKEN KEYDROP_PRODUCT_ID KEYDROP_IDENTITY_SECRET KEYDROP_EXTERNAL_REWARD_SECRET SHORTCUT_TOKEN_SECRET; do
  value="$(read_env "$key")"
  [[ -n "$value" ]] || fail ".env 缺少必填项：$key"
done

api_url="$(read_env KEYDROP_API_URL)"
api_token="$(read_env KEYDROP_API_TOKEN)"
product_id="$(read_env KEYDROP_PRODUCT_ID)"
identity_secret="$(read_env KEYDROP_IDENTITY_SECRET)"
reward_secret="$(read_env KEYDROP_EXTERNAL_REWARD_SECRET)"
shortcut_secret="$(read_env SHORTCUT_TOKEN_SECRET)"
bind_address="$(read_env WEB_BIND_ADDRESS)"
port="$(read_env WEB_PORT)"

[[ "$api_url" =~ ^https://[^/]+/?$ ]] || fail "KEYDROP_API_URL 必须是 HTTPS Origin，不能包含路径、查询参数或片段。"
[[ "$api_token" =~ ^kd_[a-fA-F0-9]{64}$ ]] || fail "KEYDROP_API_TOKEN 格式不正确。"
[[ "$product_id" =~ ^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$ ]] || fail "KEYDROP_PRODUCT_ID 必须是 UUID。"
[[ "$identity_secret" =~ ^[a-fA-F0-9]{64}$ ]] || fail "KEYDROP_IDENTITY_SECRET 必须是 64 位十六进制密钥。"
[[ "$reward_secret" =~ ^[a-fA-F0-9]{64}$ ]] || fail "KEYDROP_EXTERNAL_REWARD_SECRET 必须是 64 位十六进制密钥。"
[[ "$shortcut_secret" =~ ^[a-fA-F0-9]{64}$ ]] || fail "SHORTCUT_TOKEN_SECRET 必须是 64 位十六进制密钥。"
[[ "$identity_secret" != "$reward_secret" ]] || fail "身份派生密钥与 HMAC 回调密钥必须相互独立。"
[[ "$shortcut_secret" != "$identity_secret" && "$shortcut_secret" != "$reward_secret" ]] || fail "快捷指令令牌密钥必须与其他密钥相互独立。"

bind_address="${bind_address:-127.0.0.1}"
port="${port:-8051}"
[[ "$bind_address" == "127.0.0.1" || "$bind_address" == "0.0.0.0" ]] || fail "WEB_BIND_ADDRESS 仅支持 127.0.0.1 或 0.0.0.0。"
[[ "$port" =~ ^[0-9]{1,5}$ ]] && (( port >= 1 && port <= 65535 )) || fail "WEB_PORT 必须是 1–65535 之间的端口。"

if [[ "$bind_address" == "0.0.0.0" ]]; then
  printf '警告：WEB_BIND_ADDRESS=0.0.0.0 将在所有网卡监听，请确认防火墙和公网访问策略。\n' >&2
fi

chmod 600 .env
mkdir -p data logs
docker compose config --quiet
printf '配置检查通过，开始构建并启动 Media Parser。\n'
docker compose up -d --build web

health_url="http://127.0.0.1:${port}/api/health"
for attempt in $(seq 1 60); do
  if curl --silent --show-error --fail --max-time 3 "$health_url" >/dev/null 2>&1; then
    printf '部署成功：Media Parser 健康检查通过（%s）。\n' "$health_url"
    docker compose ps web
    exit 0
  fi
  sleep 2
done

printf '部署未通过：等待 120 秒后健康检查仍未成功。最近日志如下：\n' >&2
docker compose logs --tail=100 web >&2 || true
exit 1
