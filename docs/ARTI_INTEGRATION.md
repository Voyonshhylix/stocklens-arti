# ARTI 集成边界

## 调用入口

Live 群聊和经典研究各自封装文本生成请求，沿用仓库已有的 ARTI Chat Completions 兼容请求格式和 `arti-chat` 模型标识。可选独立行情和财务路径来自操作者提供的 `ARTI_ENDPOINTS_JSON`，群聊当前用 Markdown/JSON 专业资料和文本推理。群聊的 Live Provider 不执行本地合成数据工具，也不会把模型自行生成的来源登记为核验证据。缺少可登记来源时，报告将这一缺口列为待核验项。

| 配置 | 默认值和用途 |
| --- | --- |
| `STOCKLENS_MODE` | `mock`。部署者选择 `live` 后，仍需主动开启下面的网络开关 |
| `ARTI_ALLOW_LIVE` | `false`。只有 `true` 才进入真实请求路径 |
| `ARTI_API_KEY` | 仅由服务端加载，默认空 |
| `ARTI_REQUEST_LIMIT` | 24 个请求，所有 ARTI 入口共享，0 表示禁止派发 |
| `ARTI_AGENT_AUTO_RETRIES` | 经典流程默认 0，可配置为 1 |
| `ARTI_MAX_RETRIES` | 可选独立行情数据客户端重试上限 |

`backend/argi/transport.py` 在发请求前检查开关并保留预算。失败响应、超时与重试消耗预算，自动跳转禁止。额度按进程统计，指标表示请求派发次数，无金额或 Token 计费推断。默认首页始终是 Demo，页面创建研究群的入口使用 Mock。开启 Live 后可用 `POST /api/groups` 的 `mode: "live"` 创建会话，再用 `/?group=<id>` 查看。

ARTI 在该代码集成中承担模型文本应答。团队结构、专家知识、工具权限、委派、会话、预算与报告由 StockLens 实现。本次仅使用本地 HTTP 替身验证连接契约和预算，无真实 ARTI 请求。真实响应格式、来源真实性和账户扣费未进行联机验证。
