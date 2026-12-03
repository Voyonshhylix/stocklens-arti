# StockLens

StockLens 是一个多角色股票研究工作台。输入股票代码、市场、分析日期和深度后，七个 Agent 依次执行基本面、新闻与事件、技术面、看多、看空、风险管理和最终整合。报告汇总支持证据、反方观点、推翻条件和置信度，可导出为 JSON 或 HTML。

## 配置 ARTi

在项目根目录复制配置模板。

```powershell
Copy-Item .env.example .env
```

编辑 `.env`，填入在 ARTi 开发者页面复制的完整 Key，然后启动或重启后端。

```dotenv
ARTI_API_KEY=填写你的ARTi密钥
```

有 Key 时，七个 Agent 默认通过 ARTi 的 OpenAI 兼容 Chat Completions 接口调用 `arti-chat`。后端传递研究角色、股票代码、分析日期和前序输出。直接的独立行情与财务数据接口可选，研究报告会显示实际数据来源。配置并运行自己的 Key 会消耗所属 ARTi 账户的额度。[ARTi 开发者页面](https://www.artifin.ai/app/developer)

`.env` 由后端读取，已被 Git 忽略。留空 Key 可离线演示，也可通过 `STOCKLENS_MODE=mock` 显式选择离线模式。ARTi 接口错误会显示在进度页相应角色的记录中。

## 启动

需要 Python 3.10+（含 pip）和 Node.js 18+。Windows 可以双击 `start.bat`。手动启动时，在项目根目录开启两个终端。

```powershell
# 终端 1
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --port 8000
```

```powershell
# 终端 2
cd frontend
npm ci
npm run dev
```

打开 [研究工作台](http://localhost:5173)，输入 `NVDA` 并点击「开始研究」。进度页显示各角色的状态。完成后可以查看研究报告及证据来源，并从报告页导出 JSON 或 HTML。[后端接口文档](http://localhost:8000/docs)

## 目录

| 路径 | 用途 |
|---|---|
| `backend/app/` | API、任务编排、进度事件和 JSON 存储 |
| `backend/argi/` | 可选的独立行情数据接口 |
| `backend/report/` | 结构化报告和 HTML 导出 |
| `tradingagents_adapter/` | Agent 角色、ARTi 适配器与离线示例 |
| `frontend/` | React 和 TypeScript 工作台 |
| `sample_reports/` | 离线示例报告 |

## API

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/config` | 运行模式 |
| POST | `/api/analyses` | 创建分析任务 |
| GET | `/api/analyses` | 最近任务 |
| GET | `/api/analyses/{run_id}` | 任务快照 |
| GET | `/api/analyses/{run_id}/events` | SSE 实时进度 |
| GET | `/api/analyses/{run_id}/report` | 报告 JSON |
| GET | `/api/analyses/{run_id}/export` | HTML 下载 |

## 本地验证

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -q
npm run build --prefix frontend
```

任务与报告保存在本地 `artifacts` 目录。SSE 事件保存在进程内存中，页面可以通过轮询读取任务快照。
