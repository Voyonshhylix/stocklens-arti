import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { AgentOutput, RunSnapshot } from '../types'

const AGENTS = [
  { key: 'fundamental', label: '基本面分析', desc: '盈利模式、收入驱动、毛利与客户结构' },
  { key: 'news', label: '新闻与事件', desc: '催化因素、监管环境与替代威胁' },
  { key: 'technical', label: '技术面分析', desc: '趋势、波动率与成交确认' },
  { key: 'bull_researcher', label: '看多研究员', desc: '增长 runway 与护城河' },
  { key: 'bear_researcher', label: '看空研究员', desc: '估值透支与外部约束' },
  { key: 'risk_management', label: '风险管理', desc: '推翻条件与监控清单' },
  { key: 'final_synthesis', label: '最终整合', desc: '三问式结论与置信度解释' },
]

const PHASES: Record<string, string> = {
  fundamental: '拆解盈利模式与收入驱动',
  news: '汇总事件与外部变量',
  technical: '校验趋势与波动结构',
  bull_researcher: '构建支持当前判断的论据',
  bear_researcher: '寻找反方证据与估值压力',
  risk_management: '整理风险边界与监控条件',
  final_synthesis: '交叉核对证据并形成结论',
}

interface Props {
  runId: string
  onDone: (runId: string) => void
  onBack: () => void
}

export default function ProgressView({ runId, onDone, onBack }: Props) {
  const [run, setRun] = useState<RunSnapshot | null>(null)
  const [agents, setAgents] = useState<Record<string, AgentOutput>>({})
  const [error, setError] = useState('')
  const doneRef = useRef(onDone)
  doneRef.current = onDone

  useEffect(() => {
    let cancelled = false
    let finished = false
    let finishTimer = 0
    const finish = (id: string) => {
      if (finished) return
      finished = true
      finishTimer = window.setTimeout(() => { if (!cancelled) doneRef.current(id) }, 700)
    }

    api.get(runId).then((snapshot) => {
      if (cancelled) return
      setRun(snapshot)
      const initial: Record<string, AgentOutput> = {}
      snapshot.agent_outputs.forEach((item) => { initial[item.agent] = item })
      setAgents(initial)
      if (snapshot.status === 'completed') finish(runId)
      if (snapshot.status === 'failed') setError(snapshot.error || '分析未完成，请返回重新分析。')
    }).catch((err) => setError(err instanceof Error ? err.message : '读取任务失败'))

    const source = new EventSource(api.eventsUrl(runId))

    const applySnapshot = (event: MessageEvent) => {
      try {
        const snapshot = JSON.parse(event.data) as RunSnapshot
        if (cancelled) return
        setRun(snapshot)
        const next: Record<string, AgentOutput> = {}
        snapshot.agent_outputs.forEach((item) => { next[item.agent] = item })
        setAgents(next)
      } catch { /* 忽略损坏的事件 */ }
    }

    const applyAgent = (event: MessageEvent) => {
      try {
        const payload = JSON.parse(event.data) as AgentOutput & { progress?: number }
        if (cancelled) return
        setAgents((prev) => ({ ...prev, [payload.agent]: payload }))
        if (typeof payload.progress === 'number') {
          setRun((prev) => prev ? {
            ...prev,
            progress: typeof payload.progress === 'number' ? payload.progress : prev.progress,
            current_agent: payload.agent,
          } : prev)
        }
      } catch { /* 忽略损坏的事件 */ }
    }

    const onStarted = (event: MessageEvent) => {
      try {
        const payload = JSON.parse(event.data) as { agent: string; label: string; progress: number }
        if (cancelled) return
        setAgents((prev) => ({
          ...prev,
          [payload.agent]: {
            agent: payload.agent,
            label: payload.label,
            status: 'running',
            summary: '',
            points: [],
            evidence: [],
            structured: {},
            started_at: '',
            finished_at: '',
            error: '',
          },
        }))
        setRun((prev) => prev ? { ...prev, progress: payload.progress, current_agent: payload.agent } : prev)
      } catch { /* 忽略损坏的事件 */ }
    }

    source.addEventListener('snapshot', applySnapshot)
    source.addEventListener('run_started', applySnapshot)
    source.addEventListener('agent_started', onStarted)
    source.addEventListener('agent_completed', applyAgent)
    source.addEventListener('report_ready', () => finish(runId))
    source.addEventListener('done', (event) => {
      const payload = JSON.parse(event.data) as { status: string }
      source.close()
      if (payload.status === 'completed') finish(runId)
    })
    source.addEventListener('failed', (event) => {
      try {
        const payload = JSON.parse(event.data) as { error?: string }
        setError(payload.error || '分析失败')
        setRun((prev) => prev ? { ...prev, status: 'failed' } : prev)
        source.close()
      } catch { setError('分析失败') }
    })
    source.onerror = () => {
      // SSE 不可用时依赖下面的轮询兜底
    }

    const timer = window.setInterval(() => {
      api.get(runId).then((snapshot) => {
        if (cancelled) return
        setRun(snapshot)
        const next: Record<string, AgentOutput> = {}
        snapshot.agent_outputs.forEach((item) => { next[item.agent] = item })
        setAgents(next)
        if (snapshot.status === 'completed') finish(runId)
        if (snapshot.status === 'failed') {
          setError(snapshot.error || '分析失败，请返回重新分析。')
          source.close()
          window.clearInterval(timer)
        }
      }).catch(() => undefined)
    }, 2500)

    return () => {
      cancelled = true
      source.close()
      window.clearInterval(timer)
      window.clearTimeout(finishTimer)
    }
  }, [runId])

  const status = run?.status ?? 'pending'
  const progress = run?.progress ?? 0

  return (
    <div className="view progress-view">
      <div className="view-head">
        <div>
          <div className="eyebrow">RESEARCH WORKSPACE / 02</div>
          <h1>分析进度</h1>
          <p className="sub">
            {run ? `${run.symbol} · ${run.market} · ${run.as_of} · ${run.depth}` : '正在载入任务…'}
          </p>
        </div>
        <button className="ghost-btn" type="button" onClick={onBack}>← 返回分析页</button>
      </div>

      {error && <div className="inline-error">{error}</div>}

      <section className="panel progress-panel">
        <div className="progress-top">
          <div>
            <span className="panel-tag">RUN ID</span>
            <div className="run-id large">{runId}</div>
          </div>
          <div className={`status-pill ${status}`}>{status.toUpperCase()}</div>
        </div>
        <div className="progress-bar"><i style={{ width: `${progress}%` }} /></div>
        <div className="progress-caption">
          <span>{progress}% 完成</span>
          <span>{status === 'completed' ? '已生成报告' : '正在' + (PHASES[run?.current_agent || ''] || '准备分析')}</span>
        </div>
      </section>

      <section className="agent-grid">
        {AGENTS.map((agent, index) => {
          const output = agents[agent.key]
          const agentStatus = output?.status ?? 'pending'
          return (
            <article key={agent.key} className={`agent-card ${agentStatus}`}>
              <div className="agent-index">{String(index + 1).padStart(2, '0')}</div>
              <div className="agent-body">
                <div className="agent-title">
                  <strong>{agent.label}</strong>
                  <span className={`agent-status ${agentStatus}`}>{agentStatus}</span>
                </div>
                <p className="agent-desc">{agent.desc}</p>
                {output?.summary && <p className="agent-summary">{output.summary}</p>}
                {output?.points?.length ? (
                  <ul className="agent-points">
                    {output.points.slice(0, 3).map((point, i) => <li key={i}>{point}</li>)}
                  </ul>
                ) : null}
                {output?.error && <div className="inline-error small">{output.error}</div>}
              </div>
            </article>
          )
        })}
      </section>

      {status === 'completed' && (
        <div className="done-banner">
          <div>
            <strong>报告已生成</strong>
            <p>结论、证据、反方观点与推翻条件均已就绪。</p>
          </div>
          <button className="primary-btn" type="button" onClick={() => onDone(runId)}>查看研究报告 →</button>
        </div>
      )}
    </div>
  )
}



