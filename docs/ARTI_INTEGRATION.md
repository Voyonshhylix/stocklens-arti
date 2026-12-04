# ARTI 集成与预算

StockLens 群聊和经典分析通过配置的 ARTI 文本生成接口取得模型回答。群组状态、角色、Skills、知识读取、证据登记、委派、报告和预算由 StockLens 实现。ARTi 官方平台也描述了自己的多角色研究系统，本项目未调用其原生团队编排入口。接口契约与未验证范围见[最小验收方案](LIVE_VALIDATION_PLAN.md)。

## 配置

| 变量 | 默认值与作用 |
| --- | --- |
| `STOCKLENS_MODE` | `mock`。设为 `live` 后，还需打开显式网络开关 |
| `ARTI_ALLOW_LIVE` | `false`。只有显式设为 `true` 才能派发请求 |
| `ARTI_API_KEY` | 空。仅后端使用 |
| `ARTI_BUDGET_DB` | `artifacts/arti-budget.sqlite3`。验收和部署时使用固定账本路径 |
| `ARTI_REQUEST_LIMIT` | 24。首次建账时写入全局上限 |
| `ARTI_SESSION_REQUEST_LIMIT` | 12。首次建账时写入会话默认上限 |
| `ARTI_AGENT_AUTO_RETRIES` | 0。经典流程可配置最多自动补发 1 次 |
| `ARTI_MAX_RETRIES` | 2。经典流程独立行情端点的重试上限为 0–2 |

独立行情和财务端点仅用于经典分析，由 `ARTI_ENDPOINTS_JSON` 等配置提供。群聊 Live 模式不发独立行情调用。浏览器首页和新建 Mock 群操作始终可零额度体验。

## 记账和调整

所有真实 HTTP 入口使用 SQLite 持久账本。一次事务检查全局及会话剩余额度，再用唯一请求 ID 写入预留。一个任务重试产生新的尝试记录。HTTP 错误和取消写为失败，进程被强制终止会保留「已发起、结果未知」的记录。两者都不退还额度。响应结构无法解析也消耗已预留的额度。重启、刷新或创建会话均保留全局计数。

只有持有本地账本权限的操作者在用户明确授权后调整上限。调整不会清空已有占用，历史记录保留前后上限。

```powershell
python -m backend.app.ledger
python -m backend.app.ledger --session <group-id> --history
python -m backend.app.ledger --set-limit 3 --confirm-budget-change
python -m backend.app.ledger --session <group-id> --set-limit 1 --confirm-budget-change
```

账本只存稳定 ID、会话、入口类别、时间、状态和重试标记，不记录认证头、URL、用户消息或模型内容。真实服务响应、账户额度和计费未实网验证。
