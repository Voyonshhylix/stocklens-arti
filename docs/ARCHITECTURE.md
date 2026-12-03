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
    Group --> Disk["原子 JSON 检查点"]
    Group --> Events["SSE 快照"]
    Events --> UI
```

## 运行路径

1. `POST /api/groups` 创建独立会话。浏览器打开 `GET /api/groups/demo` 可直接查看固定会话。
2. `POST /api/groups/{id}/messages` 校验回复与点名。主管生成分配消息，选择指定专家或全员研究计划。
3. Runtime 加载角色、Skill 和知识，读取该角色历史任务及公开证据，校验工具权限，然后调用 Provider。
4. 结果包含要点、证据、引用和结构化协作请求。协作请求经过权限校验与目标验证，一层补充任务按顺序插入计划。风险与主管在其后审议。
5. 启动和结果检查点写入 `artifacts/groups`。浏览器通过 SSE 获取版本化快照。失败后按任务 ID 重试，已完成任务保留。进程中断后可通过待处理任务恢复原计划。
6. 报告汇总公开结果、证据 ID、风险假设和推翻条件，显示未完成任务。失败、预算耗尽和中断时可保留部分报告。

## 本地部署边界

当前以单 FastAPI worker 为部署目标。SSE 任务表、调用并发窗口和真实预算保存在服务进程内，重启后真实额度窗口会重置。会话和 Mock 消耗写入磁盘。当前以同一群单次活动研究保障快照顺序，用户可以在两轮之间连续追问。面向公网部署时需另行实现鉴权、用户隔离、跨进程锁与持久预算。
