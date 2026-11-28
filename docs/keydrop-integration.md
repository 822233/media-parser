# Keydrop 卡密系统接入说明

## 部署入口

完整部署顺序、Cloudflare D1 配置、服务器 Docker Compose、`york.qd.je` Tunnel 路由及上线验收步骤见 [Keydrop 联合部署说明](keydrop-deployment.md)。Keydrop Fork 的 Worker 部署说明见 [Keydrop 仓库部署指南](https://github.com/822233/keydrop/blob/integration/media-parser/apps/web/DEPLOYMENT.md)。

## 方案与职责

本项目不自行开发卡密库存、批次、发码和管理后台，直接复用开源项目 [Keydrop](https://github.com/all-right-LLC/keydrop)。

- Keydrop：负责卡密生成、批次管理、导出、禁用、兑换校验、兑换记录和管理后台。
- Media Parser：继续使用现有用户、API Key、SQLite 额度与有效期；只增加兑换代理和签名权益接收接口。
- 卡密兑换通过 Keydrop REST API 完成；Keydrop 通过 HMAC 签名回调发放权益。
- Media Parser 用户与 Keydrop 用户通过服务端自动关联。首次兑换前，Keydrop 管理员必须先完成 `/setup` 初始安装并创建管理员账号；否则 Keydrop 会拒绝普通用户注册。首次兑换时，Media Parser 为本地用户生成并持久化随机身份主体，再结合独立身份密钥派生稳定的内部邮箱和密码：邮箱使用保留域名 `.invalid`，本地部分限制为 64 字符以内（`mp-` 加 61 位十六进制摘要），密码为 64 位十六进制摘要，不依赖真实邮箱收信。服务端通过 Keydrop 的注册/登录接口创建或恢复对应账号，并把双方 ID 映射持久化在本地 SQLite。随机身份主体不会因 SQLite 用户 ID 重用而继承旧账号。客户端不能指定 Keydrop 用户 ID；回调只接受已保存映射中的 Keydrop 账号。

Keydrop 采用 MIT 许可证，可以修改和自部署，但当前上游标记为 1.0 之前版本，正式销售前必须先完成自己的部署测试。它使用 Node.js 24、Next.js、Cloudflare Workers 和 D1；本地开发也支持本地 D1。不要把它的数据库或管理后台代码复制进本项目，优先通过官方 API 接入。

## 兑换流程

1. 用户使用自己的 Media Parser API Key 调用 `POST /api/v1/redeem`，提交卡密。
2. Media Parser 根据 API Key 识别用户，使用服务端保存的 Keydrop API Token 调用 `POST /api/v1/operations`。
3. Media Parser 先通过受限的服务间身份映射机制取得真实 Keydrop `userId`，再调用 `codes.redeem`。不得信任客户端提交的 Keydrop 用户 ID。
4. Keydrop 原子校验卡密并执行兑换，再向 Media Parser 的签名回调接口发放权益。
5. Media Parser 验证 HMAC、时间戳和幂等 ID，在一个 SQLite 事务中增加额度或延长有效期。
6. 只有回调成功持久化后，Keydrop 才会确认兑换成功。

兑换接口对同一用户和同一卡密生成稳定的幂等键。网络超时后请使用同一张卡密重试，不要更换账号或自行生成新的兑换码。

## Keydrop 端配置

### 1. 部署 Keydrop

使用自己的 Cloudflare 账号部署上游项目：

- 仓库：[all-right-LLC/keydrop](https://github.com/all-right-LLC/keydrop)
- 许可证：MIT，保留原仓库 LICENSE 和版权声明。
- 运行要求：Node.js 24+、pnpm；生产建议部署到 Cloudflare Workers + D1。
- 上游目前仍为 1.0 之前版本，先用于开发测试，不要直接作为正式收款系统。

### 2. 注册外部权益接收端

Keydrop 上游默认没有注册 Media Parser 外部服务。当前配套 Fork 的 `integration/media-parser` 分支已经在 `apps/web/src/custom/external-rewards.ts` 注册了以下端点，无需再次手动添加：

```ts
export const externalRewardEndpoints: Readonly<Record<string, ExternalRewardEndpoint>> = {
  "media-parser": {
    url: "https://york.qd.je/api/integrations/keydrop/reward",
    secretName: "MEDIA_PARSER",
  },
};
```

该配置必须随 Keydrop Fork 一起部署。不要在其他集成配置中覆盖它。回调地址固定为 `https://york.qd.je/api/integrations/keydrop/reward`；部署前仍须验证该域名 DNS、HTTPS 证书及公网可达性。

### 3. 配置签名密钥

生成一个独立的 32 字节随机密钥：

```sh
openssl rand -hex 32
```

同一密钥分别配置在：

- Keydrop Cloudflare Secret：`EXTERNAL_REWARD_SECRETS`，JSON 格式：`{"MEDIA_PARSER":"64位十六进制密钥"}`
- Media Parser 环境变量：`KEYDROP_EXTERNAL_REWARD_SECRET=64位十六进制密钥`

不要把真实密钥提交到 GitHub，也不要在聊天或日志中公开。

## Media Parser 端配置

在部署环境的 `.env` 中配置：

```dotenv
KEYDROP_API_URL=https://<你的-keydrop-workers-域名>
KEYDROP_API_TOKEN=kd_你的受限API令牌
KEYDROP_PRODUCT_ID=Keydrop商品UUID
KEYDROP_IDENTITY_SECRET=独立生成并长期保存的64位十六进制密钥
KEYDROP_EXTERNAL_REWARD_SECRET=与Keydrop相同的64位十六进制密钥
```

Keydrop 中创建 API Token 时，只授予目标商品的 `codes:redeem` 权限；不要授予批次管理、发码、商品管理等不需要的权限。Media Parser 不会向客户端返回或暴露该 Token。

## 卡密权益配置

Keydrop 中将批次类型设为 redemption，并将奖励设置为外部权益：

### 次数卡

```json
{
  "kind": "external",
  "integrationId": "media-parser",
  "payload": {
    "kind": "credits",
    "amount": 100
  },
  "repeat": "add",
  "reclaimOnRevoke": true
}
```

### 时长卡

```json
{
  "kind": "external",
  "integrationId": "media-parser",
  "payload": {
    "kind": "membership",
    "days": 30
  },
  "repeat": "add",
  "reclaimOnRevoke": true
}
```

### 组合卡

```json
{
  "kind": "external",
  "integrationId": "media-parser",
  "payload": {
    "kind": "bundle",
    "credits": 100,
    "days": 30
  },
  "repeat": "add",
  "reclaimOnRevoke": true
}
```

当前适配器支持 `repeat: "add"`，即额度累加、有效期顺延。其他重复奖励策略会被拒绝，避免误覆盖用户已有余额或期限。

撤销额度卡时，只有用户总积分仍精确等于该卡发放后的余额快照，才会恢复到发卡前余额；如果用户已消费积分、管理员调整余额或之后又兑换了其他积分卡，接口会拒绝自动撤销并交由管理员核对，避免误扣其他来源的积分。为兼容已有数据库，旧权益记录没有余额快照时也会拒绝自动扣回。撤销时长卡会从当前有效期中扣除对应天数；如果管理员已经手动改写到期时间，接口会拒绝自动修改并交由 Keydrop 管理员核对，避免覆盖人工授权。

## Media Parser API

`POST /api/v1/redeem`

请求头：

```http
Authorization: Bearer <Media Parser API Key>
Content-Type: application/json
```

请求体：

```json
{
  "code": "你的卡密"
}
```

成功返回兑换成功；失败会返回稳定错误码。每个用户每分钟最多尝试 5 次。API Key 鉴权仍由 Media Parser 原有系统负责。

Keydrop 回调地址：

`POST /api/integrations/keydrop/reward`

此接口只接受 Keydrop HMAC 签名请求，校验时间戳（允许误差 5 分钟）、幂等键和操作 ID。它不提供匿名兑换能力。

## 当前限制与待验证项

- Keydrop 上游仍处于 1.0 之前，先在独立测试商品和测试卡密上验证。
- 当前适配器只接受 `repeat: "add"`。
- 卡密回调域名已指定为 `york.qd.je`，但 DNS、HTTPS 证书和公网可达性尚未验证。
- 已实现自动创建/恢复 Keydrop 用户及本地双向映射；首次使用前必须配置 `KEYDROP_IDENTITY_SECRET`（32 字节随机密钥，64 位十六进制），并长期保持不变。该密钥与 API Token、HMAC 回调密钥相互独立。
- 仍需连接真实 Keydrop 实例验证 Better Auth 注册/登录响应、真实兑换、重复提交、超时恢复及撤销流程；在完成端到端测试前，不应投入正式使用。
- Media Parser 集成分支的专项测试与完整回归测试已通过；Keydrop 配套分支的 Node 24 / Node 26 CI、Worker 构建、本地 D1 迁移、Better Auth 影子账号注册/登录、匿名免费领码，以及受限 `codes:redeem` Token 到外部权益分派器的集成回归测试均已通过，详见 [Keydrop CI 运行记录](https://github.com/822233/keydrop/actions/runs/46101391915)。
- 仍需在 Keydrop 测试环境完成端到端兑换、重复提交、超时恢复、撤销和限流测试。
