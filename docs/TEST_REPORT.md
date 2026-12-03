# StockLens V2 验收

时间为 2026-12-03，环境为 Windows、Python 3.11、Node.js 24 和本地 Chromium。后端使用 Mock 模式启动并明确关闭真实 ARTI。真实 ARTI 请求总数为 **0**。

## 检查结果

| 验收 | 结果 |
| --- | --- |
| 后端单元与集成测试 | 18 项通过。包含经典流程回归、默认关闭网络、预留预算、失败和重试计数、权限校验与私有上下文隔离 |
| TypeScript 与 Vite 生产构建 | 通过 |
| Chromium 1 · 默认 Demo | 通过。七位专家、两条用户发言、合成图表、推翻条件与真实请求计数 0 |
| Chromium 2 · 用户点名 | 通过。浏览器输入并发送 @看空研究员，观察实时执行状态 |
| Chromium 3 · 跨角色协作 | 通过。看空研究员委托基本面专家，实际 Skill 文本和来源链接进入结果，主管生成报告。用户回复后报告更新为第二版 |
| Chromium 4 · 模拟 HTTP 502 | 通过。技术面专家失败并生成部分报告，单独重试只增加一次 Mock 调用，原证据保留 |
| Chromium 5 · 预算耗尽 | 通过。上限设 2，后续点名不新增调用，前两条证据仍可读取。移动宽度下也验证了群组侧栏和研究面板 |

测试套件在 HTTPX 传输层禁止真实出站请求。预算集成用本地 HTTP 替身覆盖可选行情、经典 ARTI 文本生成和群聊 Live Provider，验证预算先于派发，额度用完后没有新增 HTTP 尝试。浏览器验收记录了页面网络请求，全部留在本地开发地址。Starlette 对当前环境的 TestClient HTTPX 后端产生一条弃用提示，测试仍通过。

## 复跑

启动两个本地服务后，在仓库根目录执行。

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ARTI_ALLOW_LIVE = 'false'
$env:STOCKLENS_MODE = 'mock'
python -m pytest backend/tests -q
npm run build --prefix frontend
$env:CHROMIUM_EXECUTABLE = '<本地 Chromium 可执行文件>'
$env:STOCKLENS_SCREENSHOT_DIR = 'docs/images'
node examples/browser-e2e.mjs
```

## 截图

- [默认群聊与示例图表](images/stocklens-demo.png)
- [研究报告](images/stocklens-report.png)
- [动态 Mock 协作](images/stocklens-collaboration.png)
- [部分报告及 502 重试](images/stocklens-retry.png)
- [移动端预算耗尽](images/stocklens-mobile.png)

Live ARTI 的真实服务响应、来源可用性和账户扣费未做联机验证。证据来源验收针对当前仓库的本地示例。
