# StockLens V2 最终验收

验收基于原分支的体验优化版本。运行环境为 Windows、Python 3.11、Node.js 24 和本地 Chromium。连接到实际 ARTI API 的请求数为 **0**。

## 自动化结果

| 检查 | 结果 |
| --- | --- |
| Python 单元与集成 | 29 项通过。验证规则调度、权限、Skill 选择、上下文隔离、证据复用、历史报告、真实 HTTP 入口的替身测试和经典分析回归 |
| SQLite 预算 | 通过。验证跨实例并发和双层限额、唯一 ID、重复提交、确认调整、进程异常退出后持久化、取消与失败、预算恢复后重试 |
| TypeScript | 独立 `tsc --noEmit` 通过 |
| 生产构建 | Vite 通过 |
| 浏览器测试 1 | 默认 Demo、七位专家、财务卡、示例图表、专家主页、两次用户发言、多空对比和报告通过 |
| 浏览器测试 2–3 与 A–D | 用户点名、角色条件委派、证据追溯、引用回复、历史报告卡、仅基本面、仅新闻、只复跑风控及 Markdown 样式通过 |
| 浏览器测试 4–5 | 502 部分报告与单专家重试、预算封顶且保留证据、长消息折叠和移动端导航通过 |

浏览器验收账本显示 `started: 0`、`succeeded: 0`、`failed: 0`、`retries: 0`。后端测试替换 HTTP 传输层，浏览器只访问本地开发服务。Starlette 对当前环境的 HTTPX TestClient 后端有一条弃用提示，测试通过。

## 复现

按 [README](../README.md) 启动两个本地服务，然后在仓库根目录运行。

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ARTI_ALLOW_LIVE = 'false'
$env:STOCKLENS_MODE = 'mock'
python -m pytest backend/tests -q
npm exec --prefix frontend -- tsc --noEmit -p frontend/tsconfig.json
npm run build --prefix frontend
$env:CHROMIUM_EXECUTABLE = '<本地 Chromium 可执行文件>'
$env:STOCKLENS_SCREENSHOT_DIR = 'docs/images'
$env:STOCKLENS_VIDEO_FILE = 'docs/media/stocklens-walkthrough.mp4'
node examples/browser-e2e.mjs
```

录像需要 FFmpeg。未设置录像路径时，浏览器测试可独立运行。

## 截图与录像

- [桌面群聊与财务卡](images/stocklens-demo.png)
- [专家主页](images/stocklens-expert.png)
- [动态 Mock 协作](images/stocklens-collaboration.png)
- [版本化报告与多空比较](images/stocklens-report.png)
- [部分报告与 502 重试](images/stocklens-retry.png)
- [移动群组列表](images/stocklens-mobile.png)与[移动专家主页](images/stocklens-mobile-expert.png)
- [29 秒浏览器操作录像](media/stocklens-walkthrough.mp4)

截图由本轮浏览器测试生成并逐项抽查。历史 Pachat 原截图未提供给当前环境，核对采用需求中的控件和交互清单。真实模型、服务输出、来源与账单仍待按[最小验证方案](LIVE_VALIDATION_PLAN.md)另行验证。
