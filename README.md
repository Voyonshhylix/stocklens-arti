# StockLens V2

StockLens 是一个面向个股投资逻辑复核的专家群聊。基本面、技术面、新闻、多空研究员和风险专家公开研究、发起追问，主管分工并汇总带证据和推翻条件的报告。

![NVDA 研究群首页](docs/images/stocklens-demo.png)

## 无 API Key 启动

需要 Python 3.10+ 和 Node.js 18+。在仓库根目录开启两个终端。首次安装依赖需要包仓库访问，启动后的 Demo 和 Mock 只访问本地服务。

终端 1 启动 API。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:STOCKLENS_MODE = 'mock'
$env:ARTI_ALLOW_LIVE = 'false'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

终端 2 启动前端。

```powershell
npm ci --prefix frontend
npm run dev --prefix frontend -- --host 127.0.0.1
```

打开 [StockLens](http://127.0.0.1:5173)。首页提供完整 NVDA Demo，可点击「从头回放」，也可直接查看证据、图表和最终报告。

点「进入 Mock 研究」并发送 `@看空研究员 请找出 NVDA 长期增长逻辑的盲点`。缺少基本面证据时，看空研究员会委托基本面专家补充证据。专项结果随即进入新版本报告。可继续请风险专家复用群内证据。点头像打开专家主页，点成员旁的 @ 填写点名，使用「回复」关联原消息。左栏的「新建研究群」可设置模拟 502 和调用上限。

经典报告工作台仍可从左栏进入，支持原分析记录、续跑、单角色重试和 HTML 导出。

## 三种运行方式

| 模式 | 执行方式 | 真实 ARTI 请求 |
| --- | --- | --- |
| Demo | 播放内置 NVDA 对话、协作、用户追问和报告 | 0 |
| Mock | 后端编排角色、知识、权限、委派和检查点，Provider 生成可复现示例结果 | 0 |
| Live | 部署者主动开启后，通过预算入口请求配置的 ARTI 模型 | 消耗启用者的请求额度，本次未联机验证 |

Demo 的研究素材标为示例，Mock 的研究结果与数据卡标为模拟。实时快照和报告显示研究进度、证据来源和请求次数。全局和会话的真实额度记录在本地 SQLite，重启后继续使用原额度。

可直接阅读 [NVDA Demo 对话脚本](examples/nvda-demo.json) 和 [经典报告样例](sample_reports/NVDA.sample.json)。

## 验证

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm run build --prefix frontend
```

用 Node.js 22+ 和本地 Chromium 可运行浏览器验收。保持两个本地服务运行，设置 `CHROMIUM_EXECUTABLE` 为 Chrome 或 Chromium 的实际路径，然后运行 `node examples/browser-e2e.mjs`。设置 `STOCKLENS_SCREENSHOT_DIR` 可保存截图。

## 交付索引

- [产品说明](docs/PRODUCT_BRIEF.md)
- [架构与数据流](docs/ARCHITECTURE.md)
- [七位专家与执行权限](docs/AGENTS.md)
- [ARTI 集成与预算](docs/ARTI_INTEGRATION.md)
- [零额度演示流程](docs/DEMO_SCRIPT.md) 与 [操作录像](docs/media/stocklens-walkthrough.mp4)
- [Agent Group 审计](docs/AGENT_GROUP_AUDIT.md) 与 [Live 最小验收方案](docs/LIVE_VALIDATION_PLAN.md)
- [验收结果](docs/TEST_REPORT.md)
- [示例与浏览器验收](examples/)
- [FastAPI 本地 API 文档](http://127.0.0.1:8000/docs)
