# StockLens 示例

- `nvda-demo.json` 是首页固定回放的对话脚本。各条消息记录说话人、类型、正文、点名和回复对象。
- `browser-e2e.mjs` 通过本地 Chromium 验证默认回放、动态点名、跨专家协作、模拟 502 单独重试和预算耗尽。启动本地服务并设置 `CHROMIUM_EXECUTABLE` 后用 Node 22+ 执行。可设置 `STOCKLENS_VIDEO_FILE` 和可选 `FFMPEG_EXECUTABLE`，从 Chromium 实时帧生成操作录像。

Mock 的三类可复现输入见 [演示脚本](../docs/DEMO_SCRIPT.md)。知识、图表和证据示例定义在 `backend/group/library/`。

## 单次真实 ARTI 冒烟测试

配置服务端 `ARTI_API_KEY` 后，在项目根目录运行 `python -m examples.live_arti_smoke --execute-live`。脚本直接经过 FastAPI 群聊入口，使用部署的全局账本并把本次会话上限设为 1。它只点名基本面专家，打印请求 ID、状态和报告版本，保留正常的群聊报告检查点。开关仅在脚本进程内生效。Live 报告可能显示「部分报告」，表示缺少已核验来源，冒烟成功以专家结构化结果和报告生成作为判据。

2026-12-04 实测使用 1 次真实请求，收到 HTTP 502。预算保存失败记录并生成第 1 版部分报告，无重试。结构化成功路径通过本地 HTTP 替身复现。
