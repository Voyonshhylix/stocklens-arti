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

## 使用真实 ARTI API

Live 请求由本地 FastAPI 服务使用 Key 发出，浏览器和 GitHub 仓库都不会保存 Key。首次配置复制模板后，只在本机 `.env` 填入 ARTi 提供的 Key，并显式开启 Live。

```powershell
Copy-Item .env.example .env
```

```dotenv
ARTI_API_KEY=你的ARTi密钥
STOCKLENS_MODE=live
ARTI_ALLOW_LIVE=true
ARTI_REQUEST_LIMIT=24
ARTI_SESSION_REQUEST_LIMIT=12
```

保存后重启后端。在首页点「新建 Live 群」，或从左栏新建研究群并选「Live ARTI」。进度面板显示全局和本群请求数。每次专家请求都会消耗额度，失败和重试也计入。预算默认全局最多 24 次，每个群最多 12 次，使用项目根目录 `artifacts/arti-budget.sqlite3` 持久保存。修改上限需通过账本命令显式确认。

只有 Key、Live 模式和网络开关都就绪时，界面才显示 Live 入口。没有 Key 的下载者仍可以直接回放 Demo 或用 Mock 完整体验。`.env`、SQLite 预算账本和个人研究记录都在 Git 忽略范围。

点「进入 Mock 研究」并发送 `@看空研究员 请找出 NVDA 长期增长逻辑的盲点`。缺少基本面证据时，看空研究员会委托基本面专家补充证据。专项结果随即进入新版本报告。可继续请风险专家复用群内证据。点头像打开专家主页，点成员旁的 @ 填写点名，使用「回复」关联原消息。左栏的「新建研究群」可设置模拟 502 和调用上限。

经典报告工作台仍可从左栏进入，支持原分析记录、续跑、单角色重试和 HTML 导出。

## 三种运行方式

| 模式 | 执行方式 | 真实 ARTI 请求 |
| --- | --- | --- |
| Demo | 播放内置 NVDA 对话、协作、用户追问和报告 | 0 |
| Mock | 后端编排角色、知识、权限、委派和检查点，Provider 生成可复现示例结果 | 0 |
| Live | 本机 `.env` 提供 Key 并开启 Live 后，从服务端通过预算入口请求 ARTI 模型 | 消耗本地 SQLite 账本中的全局和会话额度 |

Demo 的研究素材标为示例，Mock 的研究结果与数据卡标为模拟。实时快照和报告显示研究进度、证据来源和请求次数。全局和会话的真实额度记录在本地 SQLite，重启后继续使用原额度。

Live 已尝试一次真实请求，ARTi 返回 HTTP 502，尚未验证成功响应解析。该失败调用已计入本地预算。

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
