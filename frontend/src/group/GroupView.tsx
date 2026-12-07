import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import {
  ArrowDown, ArrowUpRight, AtSign, BookOpen, ChartNoAxesColumn, ChevronRight, CirclePlus,
  FileText, FlaskConical, Layers3, PanelRight, Play, Reply, RotateCcw, Send, UsersRound, X, Zap,
} from 'lucide-react'
import { request } from '../api'
import { EvidenceLink, Markdown, MessageText, ReportFile, ResearchCards } from './ChatContent'
import { Avatar, ExpertProfile } from './ExpertProfile'
import type { Expert, Group, GroupReport, Message, Task } from './types'
import './group.css'

const DEMO = 'nvda-demo'
const LIBRARY = '/api/groups/library'
const statusLabel = { queued: '待执行', running: '研究中', done: '已完成', failed: '待重试', blocked: '预算暂停', idle: '待命' }
const modes = { demo: 'Demo 回放', mock: 'Mock 互动', live: 'Live ARTI' }
const tabs = { progress: '研究进度', evidence: '证据', report: '报告' }
type Tab = keyof typeof tabs
type SavedGroup = Pick<Group, 'id' | 'title' | 'mode'>

function remember(group: Group) {
  if (group.mode === 'demo') return
  const previous = savedGroups().filter(item => item.id !== group.id)
  localStorage.setItem('stocklens.groups', JSON.stringify([
    { id: group.id, title: group.title, mode: group.mode }, ...previous,
  ].slice(0, 8)))
}

function savedGroups(): SavedGroup[] {
  try { return JSON.parse(localStorage.getItem('stocklens.groups') || '[]') as SavedGroup[] }
  catch { return [] }
}

function post<T>(path: string, body?: object) {
  return request<T>(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  })
}

function ChatMessage({ group, message, grouped, onReply, openReport, openProfile, jumpTo }: {
  group: Group; message: Message; grouped: boolean; onReply: (m: Message) => void
  openReport: (version?: number) => void; openProfile: (agent: Expert) => void; jumpTo: (id: string) => void
}) {
  const author = group.agents.find(agent => agent.id === message.author)
  const parent = group.messages.find(item => item.id === message.reply_to)
  const parentName = group.agents.find(agent => agent.id === parent?.author)?.name || '你'
  const time = new Date(message.at).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit' })
  return <article className={`gv-message gv-${message.kind}${grouped ? ' gv-grouped' : ''}`} id={`message-${message.id}`}>
    {grouped ? <span className="gv-avatar-spacer" /> : author ?
      <button className="gv-avatar-button" aria-label={`查看${author.name}的专家主页`} onClick={() => openProfile(author)}><Avatar agent={author} /></button> :
      <Avatar />}
    <div className="gv-message-content">
      {!grouped && <div className="gv-author"><strong>{author?.name || '你'}</strong><span>{author?.role || '研究发起人'}</span><time dateTime={message.at}>{time}</time></div>}
      {parent && <button className="gv-reply-ref" onClick={() => jumpTo(parent.id)}>
        <Reply size={13} /> {parentName} · {parent.text}
      </button>}
      <div className="gv-bubble">
        {message.kind === 'collaboration' && <span className="gv-card-label"><UsersRound size={14} /> 协作请求</span>}
        {message.mentions.length > 0 && <div className="gv-mentions">{message.mentions.map(id => <span key={id}>@{group.agents.find(a => a.id === id)?.role || id}</span>)}</div>}
        <MessageText text={message.text} />
        {message.result && <ResearchCards result={message.result} group={group} />}
        {message.kind === 'report' && <ReportFile message={message} onOpen={openReport} />}
      </div>
      <div className="gv-msg-actions">
        {group.mode !== 'demo' && <button className="gv-reply-button" onClick={() => onReply(message)}><Reply size={13} /> 回复</button>}
        {grouped && <time dateTime={message.at}>{time}</time>}
      </div>
    </div>
  </article>
}

function ReportPane({ group, report }: { group: Group; report: GroupReport | null }) {
  if (!report) return <p className="gv-empty">专家完成审议后，报告会出现在这里。</p>
  return <section className="gv-report-pane">
    <span className="gv-mode">{report.partial ? '部分报告' : '研究报告'} · 第 {report.version} 版</span>
    <h3>{group.symbol} 投资逻辑审议</h3>
    <Markdown text={report.summary} />
    {report.findings.bull && report.findings.bear && <section className="gv-debate" aria-label="多空观点对比">
      <h4>多空观点对比</h4><div><section><strong>看多观点</strong><Markdown text={report.findings.bull} /></section>
      <section><strong>看空观点</strong><Markdown text={report.findings.bear} /></section></div>
    </section>}
    {Object.entries(report.findings).filter(([id]) => !(report.findings.bull && report.findings.bear && (id === 'bull' || id === 'bear'))).map(([id, text]) => <div key={id}>
      <h4>{group.agents.find(agent => agent.id === id)?.role}</h4><p>{text}</p>
    </div>)}
    <h4>关键假设</h4>
    {report.assumptions.length ? <ul>{report.assumptions.map(item => <li key={item}>{item}</li>)}</ul> : <p>等待风控审议。</p>}
    <h4>推翻条件</h4>
    {report.invalidations.length ? <ul>{report.invalidations.map(item => <li key={item}>{item}</li>)}</ul> : <p>等待风控审议。</p>}
    {report.gaps.length > 0 && <><h4>待补充</h4><ul>{report.gaps.map(item => <li key={item}>{item}</li>)}</ul></>}
    <h4>证据溯源</h4>
    {report.evidence_ids.map(id => group.evidence[id] && <EvidenceLink key={id} evidence={group.evidence[id]} mode={group.mode} />)}
  </section>
}

export default function GroupView() {
  const [group, setGroup] = useState<Group | null>(null)
  const [selected, setSelected] = useState(() => new URLSearchParams(location.search).get('group') || DEMO)
  const [sessions, setSessions] = useState(savedGroups)
  const [liveAvailable, setLiveAvailable] = useState(false)
  const [tab, setTab] = useState<Tab>('progress')
  const [side, setSide] = useState(() => window.innerWidth >= 1000)
  const [members, setMembers] = useState(false)
  const [library, setLibrary] = useState<'knowledge' | 'skill' | null>(null)
  const [expert, setExpert] = useState<Expert | null>(null)
  const [reportVersion, setReportVersion] = useState<number | null>(null)
  const [options, setOptions] = useState(false)
  const [limit, setLimit] = useState(40)
  const [newMode, setNewMode] = useState<'mock' | 'live'>('mock')
  const [fail, setFail] = useState('')
  const [notice, setNotice] = useState('')
  const [connection, setConnection] = useState(false)
  const [loadKey, setLoadKey] = useState(0)
  const [draft, setDraft] = useState('')
  const [reply, setReply] = useState<Message | null>(null)
  const [pending, setPending] = useState(false)
  const [visible, setVisible] = useState(Infinity)
  const input = useRef<HTMLTextAreaElement>(null)
  const transcript = useRef<HTMLDivElement>(null)
  const follow = useRef(true)

  useEffect(() => {
    let disposed = false
    const apply = (next: Group) => {
      if (!disposed) setGroup(current => current?.id === next.id && current.version > next.version ? current : next)
    }
    request<Group>(selected === DEMO ? '/groups/demo' : `/groups/${selected}`)
      .then(apply).catch(error => { if (!disposed) setNotice(error.message) })
    const stream = selected === DEMO ? null : new EventSource(`/api/groups/${selected}/events`)
    if (stream) {
      stream.onopen = () => setConnection(false)
      stream.onerror = () => { if (!disposed) setConnection(true) }
      stream.onmessage = event => apply(JSON.parse(event.data) as Group)
    }
    return () => { disposed = true; stream?.close() }
  }, [selected, loadKey])

  useEffect(() => {
    request<{ live_enabled: boolean }>('/config')
      .then(config => setLiveAvailable(config.live_enabled))
      .catch(() => setLiveAvailable(false))
  }, [])

  useEffect(() => {
    if (!group || group.mode !== 'demo' || visible >= group.messages.length) return
    const timer = window.setTimeout(() => setVisible(visible + 1), 650)
    return () => window.clearTimeout(timer)
  }, [group, visible])

  useEffect(() => {
    const feed = transcript.current
    if (feed && follow.current && (group?.mode !== 'demo' || Number.isFinite(visible))) feed.scrollTop = feed.scrollHeight
  }, [group, visible])

  const select = (id: string) => {
    setSelected(id)
    setConnection(false)
    setReportVersion(null)
    setExpert(null)
    setNotice('')
    setReply(null)
    setDraft('')
    setVisible(Infinity)
    setMembers(false)
    follow.current = true
    transcript.current?.scrollTo(0, 0)
    const url = new URL(location.href)
    if (id === DEMO) url.searchParams.delete('group')
    else url.searchParams.set('group', id)
    history.replaceState(null, '', url)
  }

  const create = async (text?: string, mode: 'mock' | 'live' = 'mock') => {
    if (pending) return
    setPending(true)
    setNotice('')
    try {
      const next = await post<Group>('/groups', {
        mode, budget: limit, fail_agent: mode === 'mock' ? fail || null : null,
      })
      remember(next)
      setSessions(savedGroups())
      select(next.id)
      setGroup(next)
      setOptions(false)
      if (text) setDraft(text)
    } catch (error) { setNotice((error as Error).message) }
    finally { setPending(false) }
  }

  const send = async (event: FormEvent) => {
    event.preventDefault()
    if (!group || group.active || pending || !draft.trim() || group.mode === 'demo') return
    setPending(true)
    setNotice('')
    follow.current = true
    try {
      const next = await post<Group>(`/groups/${group.id}/messages`, { text: draft, reply_to: reply?.id })
      setGroup(current => current?.id !== next.id || current.version > next.version ? current : next)
      setDraft('')
      setReply(null)
    } catch (error) { setNotice((error as Error).message) }
    finally { setPending(false) }
  }

  const retry = async (task: Task) => {
    setPending(true)
    setNotice('')
    follow.current = true
    try {
      const next = await post<Group>(`/groups/${group?.id}/tasks/${task.id}/retry`)
      setGroup(current => current?.id !== next.id || current.version > next.version ? current : next)
    } catch (error) { setNotice((error as Error).message) }
    finally { setPending(false) }
  }

  const addMention = (agent: Expert) => {
    if (group?.mode === 'demo') {
      void create(`@${agent.role} `)
      return
    }
    setDraft(text => `${text ? text.trimEnd() + ' ' : ''}@${agent.role} `)
    input.current?.focus()
  }

  const openPane = (next: Tab) => { setTab(next); setSide(true) }
  const openReport = (version?: number) => { setReportVersion(version ?? null); openPane('report') }
  const jumpTo = (id: string) => {
    follow.current = false
    setVisible(Infinity)
    requestAnimationFrame(() => {
      const message = document.getElementById(`message-${id}`)
      message?.scrollIntoView({ block: 'center', behavior: 'instant' })
      message?.animate([{ outline: '2px solid #5c9974' }, { outline: '2px solid transparent' }], 1100)
    })
  }
  const active = group?.active
  const ready = group && group.id === selected
  const completed = group?.tasks.filter(task => task.status === 'done').length || 0
  const interrupted = active && group?.tasks.some(task => task.status === 'running' || task.status === 'queued')
  const latest = new Map(group?.tasks.map(task => [task.agent, task]))
  const remainingLiveBudget = group?.mode === 'live' && group.session_live_budget &&
    group.session_live_budget.started < group.session_live_budget.limit &&
    group.live_budget.started < group.live_budget.limit
  const retryable = group?.tasks.filter(task => task.status === 'failed' ||
    (!active && ['running', 'queued'].includes(task.status)) ||
    (remainingLiveBudget && task.status === 'blocked')) ?? []

  return <div className={`gv-shell ${side ? 'gv-with-pane' : ''}`}>
    <aside className={`gv-sidebar ${members ? 'gv-menu-open' : ''}`}>
      <a className="gv-brand" href="/"><span><Layers3 size={21} /></span><strong>StockLens<small>投研工作台</small></strong></a>
      <div className="gv-side-heading">研究群组<button aria-label="新建研究群" title="新建研究群" onClick={() => setOptions(!options)}><CirclePlus size={17} /></button></div>
      <button className={`gv-group-link ${selected === DEMO ? 'selected' : ''}`} onClick={() => select(DEMO)}>
        <span className="gv-group-icon"><ChartNoAxesColumn size={18} /></span><span><strong>NVDA 投研专家群</strong><small>Demo · 预设会话</small></span>
      </button>
      {sessions.map(item => <button key={item.id} className={`gv-group-link ${selected === item.id ? 'selected' : ''}`} onClick={() => select(item.id)}>
        <span className="gv-group-icon"><FlaskConical size={17} /></span><span><strong>{item.title}</strong><small>{modes[item.mode]} · {item.id.slice(0, 5)}</small></span>
      </button>)}
      <div className="gv-side-heading">专家成员 <span>{group?.agents.length || 7}</span></div>
      <div className="gv-roster">
        {group?.agents.map(agent => <div className="gv-member" key={agent.id}>
          <button className="gv-member-profile" onClick={() => setExpert(agent)} aria-label={`查看${agent.name}的成员资料`}>
            <Avatar agent={agent} />
            <span><strong>{agent.name}</strong><small>{agent.role}</small></span>
            <i className={`gv-dot ${latest.get(agent.id)?.status || 'idle'}`} title={statusLabel[latest.get(agent.id)?.status || 'idle']} />
          </button>
          <button className="gv-member-mention" onClick={() => addMention(agent)} aria-label={`@${agent.role}`} title={`点名${agent.role}`}><AtSign size={14} /></button>
        </div>)}
      </div>
      <div className="gv-resources">
        <button onClick={() => setLibrary(library === 'knowledge' ? null : 'knowledge')}><BookOpen size={17} /> 知识库 <ChevronRight size={15} /></button>
        <button onClick={() => setLibrary(library === 'skill' ? null : 'skill')}><Layers3 size={17} /> Skills <ChevronRight size={15} /></button>
        <a href="#view=analyze"><FileText size={17} /> 经典报告工作台 <ArrowUpRight size={14} /></a>
      </div>
    </aside>
    <main className="gv-main">
      <header className="gv-header">
        <button className="gv-mobile-menu gv-icon-button" title="专家与群组" aria-label="专家与群组" onClick={() => setMembers(!members)}><UsersRound size={20} /></button>
        <span className="gv-header-icon"><ChartNoAxesColumn size={22} /></span>
        <div className="gv-title"><h1>{group?.title || 'NVDA 投研专家群'}</h1><p>{group?.agents.length || 7} 位专家 <span>·</span> 美股研究 <span>·</span> {group?.mode === 'live' ? '真实模式' : '本地演示'}</p></div>
        <span className="gv-mode">{group ? modes[group.mode] : 'Demo 回放'}</span>
        <button className="gv-icon-button" title="切换研究面板" aria-label="切换研究面板" onClick={() => setSide(!side)}><PanelRight size={19} /></button>
      </header>
      {notice && <div className="gv-notice" role="alert">{notice}
        {!ready && <button type="button" onClick={() => { setNotice(''); setLoadKey(key => key + 1) }}>重新加载</button>}
        <button aria-label="关闭提示" onClick={() => setNotice('')}><X size={15} /></button></div>}
      {connection && ready && <div className="gv-connection" role="status">正在重新连接研究进度…</div>}
      <div className="gv-transcript" ref={transcript} onScroll={() => {
        const el = transcript.current
        if (el) follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 100
      }}>
        {ready && <>
          <div className="gv-context">
            <span>{group.symbol} <i /> 投资逻辑</span>
            {group.mode === 'demo' && <button onClick={() => { follow.current = true; setVisible(1); transcript.current?.scrollTo(0, 0) }}><Play size={14} /> 从头回放</button>}
          </div>
          {group.messages.length ? group.messages.slice(0, visible).map((message, index) => {
            const previous = group.messages[index - 1]
            const grouped = previous?.author === message.author &&
              Math.abs(Date.parse(message.at) - Date.parse(previous.at)) <= 120000
            return <ChatMessage key={message.id} group={group} message={message} grouped={grouped}
              onReply={item => { setReply(item); input.current?.focus() }}
              openReport={openReport} openProfile={setExpert} jumpTo={jumpTo} />
          })
            : <div className="gv-start">
              <span className="gv-header-icon"><UsersRound size={24} /></span>
              <h2>向专家团发起研究</h2>
              <p>直接发送问题，或点名专家发起专项研究。</p>
              <button onClick={() => setDraft('@看空研究员 请找出英伟达长期增长逻辑中的盲点。')}>@看空研究员 找出增长逻辑盲点 <ArrowUpRight size={14} /></button>
              <button onClick={() => setDraft('我看好英伟达长期增长，请核查需求、竞争和估值风险。')}>研究英伟达的长期增长 <ArrowUpRight size={14} /></button>
            </div>}
          {interrupted && <p className="gv-work" role="status">专家正在执行研究任务…</p>}
        </>}
        {!ready && !notice && <p className="gv-empty">正在载入会话…</p>}
      </div>
      {ready && <footer className="gv-composer">
        {group.mode === 'demo' ? <div className="gv-demo-actions">
          <span><strong>NVDA 示例会话</strong><small>示例证据与图表来自本地素材</small></span>
          <button className="gv-primary" disabled={pending} onClick={() => void create()}><FlaskConical size={16} />进入 Mock 研究</button>
          {liveAvailable && <button className="gv-live-button" disabled={pending} onClick={() => void create(undefined, 'live')}><Zap size={15} />新建 Live 群</button>}
          <button className="gv-icon-button" aria-label="跳到最新消息" onClick={() => { setVisible(Infinity); requestAnimationFrame(() => transcript.current?.scrollTo(0, transcript.current.scrollHeight)) }}><ArrowDown size={19} /></button>
        </div> : <form onSubmit={send}>
          {reply && <div className="gv-replying"><Reply size={14} /> 回复：{reply.text}<button type="button" aria-label="取消回复" onClick={() => setReply(null)}><X size={13} /></button></div>}
          <label className="gv-sr" htmlFor="group-question">研究消息</label>
          <textarea id="group-question" ref={input} value={draft} onChange={event => setDraft(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(event) } }}
            maxLength={1800} placeholder="输入研究问题，或使用 @ 点名专家" rows={2} />
          <div className="gv-composer-actions">
            <button type="button" onClick={() => { setDraft(text => text + (text ? ' @' : '@')); input.current?.focus() }} aria-label="输入点名"><AtSign size={17} /></button>
            <span>{active ? '研究执行中' : 'Enter 发送 · Shift + Enter 换行'}</span>
            <button className="gv-primary" disabled={!draft.trim() || active || pending}><Send size={16} /> 发送</button>
          </div>
        </form>}
      </footer>}
    </main>
    {side && <aside className="gv-pane">
      <div className="gv-pane-header"><strong>研究面板</strong><button className="gv-icon-button" aria-label="收起研究面板" onClick={() => setSide(false)}><X size={17} /></button></div>
      <div className="gv-tabs" role="tablist">{(Object.keys(tabs) as Tab[]).map(key =>
        <button role="tab" aria-selected={key === tab} key={key} onClick={() => { if (key === 'report') setReportVersion(null); setTab(key) }}>{tabs[key]}</button>)}</div>
      {ready && <div className="gv-pane-body" role="tabpanel">
        {tab === 'progress' && <>
          <div className="gv-meter"><div><strong>任务完成</strong><span>{completed} / {group.tasks.length}</span></div>
            <progress max={Math.max(group.tasks.length, 1)} value={completed} />
          </div>
          <div className="gv-budget"><small>真实 ARTI 请求</small><strong data-testid="live-count">{group.live_budget.started}</strong>
            {group.mode === 'mock' && <small>Mock 调用 <b>{group.simulated_used} / {group.simulated_limit}</b></small>}
          </div>
          {group.mode === 'live' && group.session_live_budget && <p className="gv-session-budget">本群真实调用 {group.session_live_budget.started} / {group.session_live_budget.limit}</p>}
          <div className="gv-progress-list">{group.agents.map(agent => <div key={agent.id}>
            <Avatar agent={agent} /><span>{agent.role}</span>
            <small className={latest.get(agent.id)?.status || 'idle'}>{statusLabel[latest.get(agent.id)?.status || 'idle']}</small>
          </div>)}</div>
          {retryable.map(task => <div className="gv-retry" key={task.id}>
            <span>{group.agents.find(agent => agent.id === task.agent)?.role} · {task.error || '检查点待恢复'}</span>
            <button disabled={active || pending} onClick={() => void retry(task)}><RotateCcw size={14} /> 单独重试</button>
          </div>)}
          {group.report && <button className="gv-report-link" onClick={() => openReport()}><FileText size={16} />{group.report.partial ? '查看部分报告' : '查看研究报告'} <ChevronRight size={14} /></button>}
        </>}
        {tab === 'evidence' && (Object.keys(group.evidence).length
          ? Object.values(group.evidence).map(item => <EvidenceLink key={item.id} evidence={item} mode={group.mode} />)
          : <p className="gv-empty">证据将随专家的研究发布。</p>)}
        {tab === 'report' && <ReportPane group={group} report={reportVersion === null ? group.report : group.reports[reportVersion] || group.report} />}
      </div>}
    </aside>}
    {expert && ready && <ExpertProfile expert={expert} group={group} task={latest.get(expert.id)}
      status={statusLabel[latest.get(expert.id)?.status || 'idle']} onClose={() => setExpert(null)}
      onMention={() => { setExpert(null); setMembers(false); addMention(expert) }}
      onContribution={id => { setExpert(null); setMembers(false); jumpTo(id) }} />}
    {options && <div className="gv-overlay" onClick={() => setOptions(false)}>
      <section className="gv-dialog" role="dialog" aria-modal="true" aria-label="新建研究群" onClick={event => event.stopPropagation()}>
        <header><h2>新建研究群</h2><button className="gv-icon-button" aria-label="关闭" onClick={() => setOptions(false)}><X size={19} /></button></header>
        <label>运行模式<select value={newMode} onChange={event => setNewMode(event.target.value as 'mock' | 'live')}>
          <option value="mock">Mock · 离线模拟</option>
          <option value="live" disabled={!liveAvailable}>Live ARTI · {liveAvailable ? '消耗真实额度' : '请先配置服务端 API'}</option>
        </select></label>
        {newMode === 'mock' ? <>
          <label>Mock 调用上限<input type="number" value={limit} min={0} max={200} onChange={event => setLimit(Number(event.target.value))} /></label>
          <label>模拟一次 HTTP 502<select value={fail} onChange={event => setFail(event.target.value)}>
            <option value="">关闭模拟</option>{group?.agents.map(agent => <option value={agent.id} key={agent.id}>{agent.role}</option>)}
          </select></label>
        </> : <p className="gv-live-notice">Live 会通过服务端已配置的 ARTI Key 发起真实请求。每次请求受全局和本群 SQLite 预算限制，失败也计入。</p>}
        <button className={newMode === 'live' ? 'gv-live-button' : 'gv-primary'} disabled={pending || (newMode === 'mock' && (limit < 0 || limit > 200)) || (newMode === 'live' && !liveAvailable)} onClick={() => void create(undefined, newMode)}>
          {newMode === 'live' ? '创建 Live ARTI 群' : '创建 Mock 群'}
        </button>
      </section>
    </div>}
    {library && <div className="gv-overlay" onClick={() => setLibrary(null)}>
      <section className="gv-dialog" role="dialog" aria-modal="true" aria-label={library === 'skill' ? 'Skills' : '知识库'} onClick={event => event.stopPropagation()}>
        <header><h2>{library === 'skill' ? '专家 Skills' : '专家知识库'}</h2><button className="gv-icon-button" aria-label="关闭" onClick={() => setLibrary(null)}><X size={19} /></button></header>
        {group?.agents.map(agent => <a className="gv-library-link" key={agent.id} href={`${LIBRARY}/${agent.id}${library === 'skill' ? '#skill' : ''}`} target="_blank" rel="noreferrer">
          <Avatar agent={agent} /><span>{agent.name} · {agent.role}</span><ArrowUpRight size={15} />
        </a>)}
      </section>
    </div>}
  </div>
}
