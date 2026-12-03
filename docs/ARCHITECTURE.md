# StockLens V2 架构

```mermaid
flowchart LR
    UI["React 专家群聊"] --> API["FastAPI 群会话 API"]
    API --> Router["Message Router"]
    Router --> Group["Group Orchestrator"]
    Group --> Runtime["Agent Runtime"]
    Runtime --> Roles["Agent Registry · Skills · Knowledge"]
    Runtime --> Store["Session Memory · Shared Evidence"]
    Runtime --> Providers["Provider 接口"]
    Providers --> Mock["Mock · 本地模拟"]
    API --> Demo["Demo · 固定会话回放"]
    Providers --> Live["Live ARTI"]
    Legacy["经典分析与可选行情 API"] --> Gate["唯一 HTTP 出口 · 预留预算"]
    Live --> Gate --> ARTi["配置的 ARTI 端点"]
    Gate --> Ledger["SQLite · 全局与会话账本"]
    Group --> Disk["原子 JSON 检查点"]
    Group --> Events["SSE 快照"]
    Events --> UI
```

## 运行路径

1. `POST /api/groups` 创建独立会话。浏览器打开 `GET /api/groups/demo` 可直接查看固定会话。
2. `POST /api/groups/{id}/messages` 校验回复与点名。主管发布由路由生成的分配消息。点名和引用优先，其次按研究意图安排专家，开放式研究才进入完整团队计划。
3. Runtime 加载角色、Skill 和知识，读取该角色历史任务及公开证据，校验工具权限，然后调用 Provider。
4. 结果包含要点、证据、引用和结构化协作请求。协作请求经过权限校验与目标验证，一层补充任务按顺序插入计划，每轮最多接受两个。只有整组研究和有相关输入的专项请求才调度风险或主管角色。
5. 启动和结果检查点写入 `artifacts/groups`。浏览器通过 SSE 获取版本化快照。失败后按任务 ID 重试，已完成任务保留。进程中断后可通过待处理任务恢复原计划。
6. 报告汇总公开结果、证据 ID、风险假设和推翻条件，显示未完成任务。报告按轮保存版本，原卡片可打开对应版本。失败、预算耗尽和中断时可保留部分报告。

## 本地部署边界

当前以单 FastAPI worker 为部署目标。SSE 和活动任务表留在进程内。会话及 Mock 计数写入 JSON，真实请求和限额写入独立 SQLite。即使进程中断，已预留但结果未知的请求仍计入已用额度。同一群一次开展一项研究，用户可在两轮之间追问。公网部署仍需鉴权、租户隔离和跨进程会话调度。
