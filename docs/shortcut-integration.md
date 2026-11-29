# iOS 快捷指令激活接口

## 功能与边界

快捷指令用户首次只需输入 Keydrop 卡密。Media Parser 自动创建一个独立内部账号、建立 Keydrop 影子账号并兑换卡密，之后使用专用访问令牌解析，不需要再输入卡密。

- Keydrop 仍负责生成、管理和核销卡密；本项目不复制卡密库存系统。
- 一张卡密只绑定一个快捷指令安装标识。相同设备在网络超时或响应丢失后可用原卡密重试；不同安装标识不能再次激活。
- 快捷指令账号初始积分为 0，不领取网页注册赠送的试用天数或默认积分；实际权益完全来自 Keydrop 回调。
- 会员期限和积分数量完全读取 Keydrop 回调，不按卡片名称或面额写死：支持 `duration.days`（例如 30、90、365 或后台配置的其他天数）、`amount`/`credits` 动态积分，以及 `bundle` 组合权益。首次会员权益从回调发放时开始计时，已有期限顺延；永久会员须显式设置 `permanent: true` 或 `duration.type: "permanent"`，不能仅凭 `plan` 名称推断。积分耗尽返回 402，有限会员到期返回 403。
- 访问令牌由服务端密钥和令牌代数派生，数据库只保存 SHA-256 哈希，不保存令牌明文；同一代可幂等重试，撤销后代数递增，旧令牌不可恢复。
- 激活码指纹使用 HMAC 计算，不保存明文卡密；请求日志不记录卡密或令牌。
- 解析继续调用项目原有解析、积分预扣/失败退款、平台限制与 QPS 规则。
- 安装标识是快捷指令生成并持久保存的随机 UUID，不是 Apple 硬件证明。它可以阻止仅拿到卡密或仅拿到令牌的人在另一份快捷指令中直接复用，但不能阻止有意把令牌和安装标识一起转卖的人。

## 必需环境变量

在 Media Parser 的 `.env` 中增加：

```dotenv
SHORTCUT_TOKEN_SECRET=请填写独立生成的64位十六进制密钥
```

生成方式：

```sh
openssl rand -hex 32
```

该密钥必须长期固定保存，并且不得与 `KEYDROP_IDENTITY_SECRET`、`KEYDROP_EXTERNAL_REWARD_SECRET` 复用。更换密钥会使此前签发的快捷指令令牌失效。部署脚本会检查该密钥格式和独立性。

## 接口

### 1. 首次激活

`POST /api/v1/shortcut/activate`

请求 JSON：

```json
{
  "code": "用户输入的Keydrop卡密",
  "installation_id": "快捷指令首次运行时生成并永久保存的UUID"
}
```

成功返回：

```json
{
  "succ": true,
  "message": "激活成功，请妥善保存快捷指令凭证",
  "data": {
    "access_token": "服务端派生的64位十六进制令牌",
    "token_type": "Bearer"
  }
}
```

快捷指令必须保存 `installation_id` 和 `access_token`。激活响应丢失时，必须使用原卡密和原安装标识重试；不要重新生成安装标识。卡密和安装标识组合生成稳定幂等身份，避免重试时创建多个账号或重复核销。

匿名激活限流：同一 IP 每 10 分钟最多 5 次；同一卡密指纹每 10 分钟最多 3 次。无效卡密、已兑换卡密和不适用卡密使用统一错误提示，避免暴露卡密状态。

### 2. 解析

`POST /api/v1/shortcut/parse`

请求头：

```http
Authorization: Bearer <快捷指令访问令牌>
X-Shortcut-Installation: <首次激活时保存的安装标识>
Content-Type: application/json
```

请求 JSON：

```json
{
  "url": "https://待解析的分享链接"
}
```

解析成功的数据结构与原有 `/api/v1/parse` 保持一致。快捷指令应从 `data.video_url`、`data.image_list` 等字段读取媒体链接。

### 3. 撤销当前令牌

`POST /api/v1/shortcut/revoke`

请求头与解析接口相同。成功后当前令牌立即失效，服务端同时递增令牌代数。使用原卡密和原安装标识重新激活时会签发全新令牌，不会重新核销卡密；旧令牌永久失效。如果卡密或安装标识均已丢失，应由管理员核对处理。

## 防止卡密转卖与凭证共享

服务端保证同一张卡密不能被不同安装标识重复激活；卡密核销也由 Keydrop 自身执行一次性校验。快捷指令访问令牌还要求同时提供首次安装标识。

这能阻止简单的重复兑换和只泄露单一凭证的情况，但不能把普通 iOS 快捷指令变成不可复制的硬件授权。用户如果主动把访问令牌和安装标识一起交给别人，对方仍可能共享账号。要进一步限制转卖，需要在服务端增加设备席位/并发策略，或改用带设备证明的原生客户端；仅靠快捷指令无法可靠识别真实手机。

## 数据与兼容性

快捷指令激活数据独立存储在 `shortcut_activations`、`shortcut_tokens` 两张新表中；旧版激活表启动时会自动增加 `token_generation` 列，不删除或重置已有激活记录。不会修改既有 `api_keys` 数据，不改变网页注册，不改变原有 `/api/v1/parse` 和 `/api/v1/redeem` 的行为。旧数据库启动时自动创建新表。

## 上线前验收

1. 配置独立的 `SHORTCUT_TOKEN_SECRET`。
2. 使用 Keydrop 测试商品和测试卡密验证首次激活。
3. 同一安装标识重复激活，确认返回同一令牌且不会重复创建用户或兑换。
4. 更换安装标识重复使用同一卡密，确认返回 409。
5. 验证无效卡密、Keydrop 超时、不同积分面额、30/90/365 天及自定义期限会员、永久会员、组合权益、会员到期、积分耗尽、权益撤销和日志脱敏。
6. 验证原有网页注册、原 API Key、`/api/v1/parse`、`/api/v1/redeem` 全部回归通过。

本功能只增加接口，不会自动修改服务器、Cloudflare Tunnel 或 Keydrop Worker。真实部署前必须完成测试与环境变量配置。

### Keydrop 外部权益 payload 约定

Keydrop 的外部权益 payload 是自定义 JSON。本服务按以下字段解释，不使用商品名称、价格或展示文案推测权限：

```json
{"plan":"pro","duration":{"days":365}}
```

表示 365 天会员；`duration.days` 可配置为任意正整数（上限 36500 天）。永久会员使用 `{"plan":"pro","duration":{"type":"permanent"}}` 或显式 `{"kind":"membership","permanent":true}`。积分卡使用 `{"kind":"credits","amount":2500}` 或 `{"credits":2500}`。组合卡使用 `{"kind":"bundle","credits":750,"duration":{"days":90}}`。发放与撤销均按原始 operationId 幂等记账；永久会员撤销时只恢复该次发放前的有效期，不覆盖其他权益来源。
