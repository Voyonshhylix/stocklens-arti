// Node 22+ and a local Chromium executable. Run against the offline development servers.
import assert from 'node:assert/strict'
import { BrowserRecording } from './browser-recording.mjs'
import { spawn } from 'node:child_process'
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as pause } from 'node:timers/promises'

const executable = process.env.CHROMIUM_EXECUTABLE
assert.ok(executable, 'Set CHROMIUM_EXECUTABLE to Chrome or Chromium')
const base = process.env.STOCKLENS_E2E_URL || 'http://127.0.0.1:5173'
const profile = await mkdtemp(join(tmpdir(), 'stocklens-chromium-'))
const recording = new BrowserRecording(process.env.STOCKLENS_VIDEO_FILE, profile)
const chrome = spawn(executable, [
  '--headless', '--disable-gpu', '--disable-background-networking', '--no-first-run',
  '--no-default-browser-check', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
], { windowsHide: true, stdio: 'ignore' })
const errors = []
const seenRequests = []
const pending = new Map()
let socket
let sequence = 0

async function until(check, description, timeout = 25000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    const value = await check()
    if (value) return value
    await pause(50)
  }
  throw Error(`Timed out: ${description}`)
}

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++sequence
    pending.set(id, { resolve, reject })
    socket.send(JSON.stringify({ id, method, params }))
  })
}

async function evaluate(expression) {
  const response = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
  if (response.exceptionDetails) throw Error(response.exceptionDetails.exception?.description || expression)
  return response.result.value
}

const waitFor = (expr, label) => until(() => evaluate(expr), label ?? expr)
const text = (content, selector = 'body') => `document.querySelector(${JSON.stringify(selector)})?.innerText.includes(${JSON.stringify(content)})`

async function click(label, selector = 'button') {
  await waitFor(`(() => {
    const el = [...document.querySelectorAll(${JSON.stringify(selector)})].find(node =>
      !node.disabled && ((node.innerText || '').trim() === ${JSON.stringify(label)} ||
        node.getAttribute('aria-label') === ${JSON.stringify(label)}));
    if (el) { el.click(); return true; }
  })()`, `click ${label}`)
}

async function fill(selector, value) {
  await evaluate(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  })()`)
}

async function screenshot(name) {
  if (!process.env.STOCKLENS_SCREENSHOT_DIR) return
  await mkdir(process.env.STOCKLENS_SCREENSHOT_DIR, { recursive: true })
  const image = await send('Page.captureScreenshot', { format: 'png' })
  await writeFile(join(process.env.STOCKLENS_SCREENSHOT_DIR, name), Buffer.from(image.data, 'base64'))
  if (recording.output) await pause(400)
}

async function group() {
  const id = await evaluate("new URLSearchParams(location.search).get('group')")
  assert.ok(id)
  return (await fetch(`${base}/api/groups/${id}`)).json()
}

async function create({ limit = '40', fail = '' } = {}) {
  const previous = await evaluate("new URLSearchParams(location.search).get('group')")
  await click('新建研究群')
  await fill('.gv-dialog input', limit)
  await fill('.gv-dialog select', fail)
  await click('创建 Mock 群')
  await waitFor(`new URLSearchParams(location.search).get('group') !== ${JSON.stringify(previous)}
    && !document.querySelector('.gv-dialog') && !!document.querySelector('#group-question')`)
}

async function sendQuestion(question) {
  await fill('#group-question', question)
  await click('发送')
}

try {
  await until(async () => {
    try { return (await fetch(`${base}/api/groups/demo`)).ok }
    catch { return false }
  }, 'StockLens development servers', 90000)
  const port = await until(async () => {
    try { return (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0] }
    catch { return null }
  }, 'Chrome debugger')
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
  socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true })
    socket.addEventListener('error', reject, { once: true })
  })
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data)
    if (message.id) {
      const handler = pending.get(message.id)
      pending.delete(message.id)
      if (message.error) handler?.reject(Error(message.error.message))
      else handler?.resolve(message.result)
    }
    if (message.method === 'Page.screencastFrame') {
      recording.add(message.params)
      void send('Page.screencastFrameAck', { sessionId: message.params.sessionId }).catch(() => {})
    }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text)
    if (message.method === 'Network.requestWillBeSent') seenRequests.push(message.params.request.url)
  })
  await send('Runtime.enable')
  await send('Page.enable')
  await send('Network.enable')
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  if (recording.output) await send('Page.startScreencast', { format: 'jpeg', quality: 78, maxWidth: 1440, maxHeight: 1000 })
  await send('Page.navigate', { url: base })
  await waitFor(text('NVDA 投研专家群'), 'default demo')
  await waitFor(text('进入 Mock 研究'), 'demo is loaded')
  assert.equal(await evaluate("document.querySelectorAll('.gv-member-profile').length"), 7)
  assert.equal(await evaluate("document.querySelector('[data-testid=live-count]').textContent"), '0')
  assert.equal(await evaluate("document.querySelectorAll('.gv-user').length"), 2)
  await waitFor("!!document.querySelector('figure[aria-label=合成价格路径]')")
  await screenshot('stocklens-demo.png')
  await click('查看林财的专家主页')
  await waitFor(text('知识库 · 1 份文档', '.gv-profile'))
  await waitFor(text('盈利与回款核对', '.gv-profile'))
  await screenshot('stocklens-expert.png')
  await click('关闭专家主页')
  await click('报告', '[role=tab]')
  await waitFor(text('推翻条件', '.gv-pane'))
  await waitFor(text('多空观点对比', '.gv-pane'))
  await click('跳到最新消息')
  await screenshot('stocklens-report.png')
  console.log('PASS 1 — Demo, seven experts, two user messages, chart, report, zero live calls')

  await click('进入 Mock 研究')
  await waitFor("!!document.querySelector('#group-question')")
  await click('@看空研究员')
  assert.match(await evaluate("document.querySelector('#group-question').value"), /@看空研究员/)
  await sendQuestion('@看空研究员 请找出 NVDA 长期投资逻辑中的盲点。')
  await waitFor(text('专家正在执行研究任务', '.gv-transcript'))
  await waitFor(text('协作请求', '.gv-transcript'))
  await waitFor("!!document.querySelector('[aria-label=财务数据]')")
  await evaluate("[...document.querySelectorAll('.gv-findings')].forEach(el => el.open = true)")
  await waitFor(text('区分收入与现金流', '.gv-transcript'))
  await waitFor(text('第 1 版', '.gv-report-pane'))
  const first = await group()
  assert.equal(first.messages.filter(message => message.kind === 'collaboration')[0].mentions[0], 'fundamental')
  assert.deepEqual(new Set(first.tasks.map(task => task.agent)), new Set(['bear', 'fundamental']))
  assert.deepEqual(first.report.updated_agents, ['bear', 'fundamental'])
  const evidence = Object.values(first.evidence)[0]
  const source = await (await fetch(base + evidence.source_url)).text()
  assert.ok(source.includes(evidence.claim))
  await evaluate("document.querySelector('.gv-collaboration')?.scrollIntoView({ block: 'center', behavior: 'instant' })")
  await screenshot('stocklens-collaboration.png')
  await click('回复', '.gv-result .gv-reply-button')
  await waitFor(text('回复：', '.gv-replying'))
  await sendQuestion('请补充验证指标。')
  await waitFor(text('第 2 版', '.gv-report-pane'))
  assert.ok((await group()).messages.filter(message => message.kind === 'user').at(-1).reply_to)
  await evaluate("document.querySelector('.gv-report-file')?.click()")
  await waitFor(text('第 1 版', '.gv-report-pane'))
  await click('报告', '[role=tab]')
  await waitFor(text('第 2 版', '.gv-report-pane'))
  await sendQuestion('@风险专家 请基于已有证据重新分析风险。\n\n**复查重点**\n- 现金流\n- 客户采购')
  await waitFor("Array.from(document.querySelectorAll('.gv-user strong')).some(node => node.textContent === '复查重点')")
  await waitFor(text('第 3 版', '.gv-report-pane'))
  assert.deepEqual((await group()).report.updated_agents, ['risk'])
  await waitFor("!!document.querySelector('[aria-label=风险评估]')")
  console.log('PASS 2–3 — Mention, delegation, traceable evidence, reply, report history and risk-only reuse')

  const desks = [
    ['NVDA 盈利能力如何？请说明利润率。', 'fundamental', '财务数据'],
    ['这家公司近期新闻有哪些？', 'news', '新闻事件'],
  ]
  for (const [question, desk, card] of desks) {
    await create()
    await sendQuestion(question)
    await waitFor(text('第 1 版', '.gv-report-pane'))
    await waitFor(`!!document.querySelector('[aria-label=${card}]')`)
    const scoped = await group()
    assert.deepEqual(scoped.tasks.map(task => task.agent), [desk])
    assert.equal(scoped.simulated_used, 1)
  }
  console.log('PASS A/B/D — Profitability, recent news, and risk reuse route independently')

  await create({ fail: 'technical' })
  await click('研究进度', '[role=tab]')
  await sendQuestion('请研究 NVDA 的长期投资逻辑。')
  await waitFor(text('查看部分报告', '.gv-pane'))
  const failed = await group()
  assert.equal(failed.report.partial, true)
  assert.equal(failed.tasks.find(task => task.status === 'failed').agent, 'technical')
  await screenshot('stocklens-retry.png')
  await click('单独重试')
  await waitFor(text('查看研究报告', '.gv-pane'))
  const retried = await group()
  assert.equal(retried.report.version, 2)
  assert.equal(retried.simulated_used, failed.simulated_used + 1)
  assert.equal(retried.tasks.find(task => task.agent === 'technical').attempts, 2)
  assert.ok(Object.keys(failed.evidence).every(id => retried.evidence[id]))
  console.log('PASS 4 — Simulated 502, partial report, checkpointed specialist-only retry')

  await create({ limit: '2' })
  await sendQuestion('请全面研究 NVDA。')
  await waitFor(text('查看部分报告', '.gv-pane'))
  const capped = await group()
  assert.equal(capped.simulated_used, 2)
  assert.equal(Object.keys(capped.evidence).length, 2)
  await sendQuestion('@新闻专家 请再查一次。' + ' 这段文本用于验证长消息保留与折叠。'.repeat(30))
  await waitFor(text('第 2 版', '.gv-transcript'))
  const stopped = await group()
  assert.ok(await evaluate("!!document.querySelector('.gv-user details.gv-text-fold:not([open])')"))
  await evaluate("document.querySelector('.gv-user details.gv-text-fold summary')?.click()")
  assert.ok(await evaluate("!!document.querySelector('.gv-user details.gv-text-fold[open]')"))
  assert.equal(stopped.simulated_used, 2)
  assert.deepEqual(stopped.evidence, capped.evidence)
  assert.equal(stopped.live_budget.started, 0)
  await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: false })
  await click('收起研究面板')
  assert.equal(await evaluate("document.documentElement.scrollWidth"), 390)
  await click('专家与群组')
  await waitFor("document.querySelector('.gv-sidebar').classList.contains('gv-menu-open')")
  await screenshot('stocklens-mobile.png')
  await click('查看林财的成员资料')
  await waitFor(text('研究范围', '.gv-profile'))
  await screenshot('stocklens-mobile-expert.png')
  await click('关闭专家主页')
  assert.deepEqual(errors, [])
  assert.ok(seenRequests.every(url => url.startsWith(base) || url.startsWith('data:') || url === 'about:blank'))
  console.log('PASS 5 — Budget cap, no new calls, evidence retained, mobile navigation and zero outbound browser requests')
  if (recording.output) {
    await send('Page.stopScreencast')
    await recording.save()
  }
} catch (error) {
  if (socket?.readyState === WebSocket.OPEN) {
    console.error(await evaluate("({ url: location.href, title: document.title, text: document.body?.innerText.slice(0, 1200) })"))
    console.error({ errors, recent: seenRequests.slice(-12) })
    await screenshot('stocklens-browser-failure.png')
  }
  throw error
} finally {
  socket?.close()
  chrome.kill()
}
