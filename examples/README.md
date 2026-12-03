# StockLens 示例

- `nvda-demo.json` 是首页固定回放的对话脚本。各条消息记录说话人、类型、正文、点名和回复对象。
- `browser-e2e.mjs` 通过本地 Chromium 验证默认回放、动态点名、跨专家协作、模拟 502 单独重试和预算耗尽。启动本地服务并设置 `CHROMIUM_EXECUTABLE` 后用 Node 22+ 执行。可设置 `STOCKLENS_VIDEO_FILE` 和可选 `FFMPEG_EXECUTABLE`，从 Chromium 实时帧生成操作录像。

Mock 的三类可复现输入见 [演示脚本](../docs/DEMO_SCRIPT.md)。知识、图表和证据示例定义在 `backend/group/library/`。
