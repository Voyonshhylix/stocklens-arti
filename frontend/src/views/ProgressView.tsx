import { useEffect, useState } from 'react'
import { api } from '../api'
import type { AgentOutput, AgentStatus, RunSnapshot, RunStatus } from '../types'

const AGENTS = [
  ['fundamental', '基本面分析'],
  ['news', '新闻与事件'],
  ['technical', '技术面分析'],
  ['bull_researcher', '看多研究员'],
  ['bear_researcher', '看空研究员'],
  ['risk_management', '风险管理'],
  ['final_synthesis', '最终整合'],
]

const RUN_LABELS: Record<RunStatus, string> = {
  pending: '等待分析', running: '分析中', completed: '已完成', partial: '部分完成', failed: '分析失败',
}

const AGENT_LABELS: Record<AgentStatus, string> = {
  pending: '等待中', running: '执行中', completed: '已完成', failed: '失败', skipped: '暂未执行',
}

const SETTLED = new Set<AgentStatus>(['completed', 'failed', 'skipped'])

function duration(output: AgentOutput) {
  const elapsed = (Date.parse(output.finished_at) - Date.parse(output.started_at)) / 1000
  return Number.isFinite(elapsed) ? Math.max(0, Math.round(elapsed)) + ' 秒' : ''
}

interface Props {
  runId: string
  onDone: (runId: string) => void
  onBack: () => void
}

export default function ProgressView({ runId, onDone, onBack }: Props) {
  const [run, setRun] = useState<RunSnapshot | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    let cancelled = false
    let receivedEvent = false
    const source = new EventSource(api.eventsUrl(runId))
    const load = (initial = false) => {
      api.get(runId).then((snapshot) => {
        if (!cancelled && (!initial || !receivedEvent)) {
          setRun(snapshot)
          setError('')
        }
      }).catch((err) => {
        if (!cancelled && initial) setError(err instanceof Error ? err.message : '读取任务失败')
      })
    }
    source.addEventListener('snapshot', (event: MessageEvent) => {
      if (cancelled) return
      try {
        const snapshot = JSON.parse(event.data) as RunSnapshot
        receivedEvent = true
        setRun(snapshot)
        setError('')
      } catch { /* 轮询会重新读取完整状态 */ }
    })
    source.addEventListener('done', () => {
      source.close()
      load()
    })
    load(true)
    const timer = window.setInterval(() => {
      if (source.readyState !== EventSource.OPEN || !receivedEvent) load()
    }, 2600)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      source.close()
    }
  }, [runId, revision])

  const recover = async (agent?: string) => {
    setError('')
    setSubmitting(true)
    try {
      const snapshot = agent ? await api.retryAgent(runId, agent) : await api.resume(runId)
      setRun(snapshot)
      setRevision(value => value + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : '恢复任务失败')
    } finally {
      setSubmitting(false)
    }
  }

  const status = run?.status ?? 'pending'
  const active = run?.active ?? (status === 'running' || status === 'pending')
  const outputs = new Map(run?.agent_outputs.map(output => [output.agent, output]) ?? [])
  const settled = [...outputs.values()].filter(item => SETTLED.has(item.status)).length
  const succeeded = [...outputs.values()].filter(item => item.status === 'completed').length
  const progress = Math.floor(settled / AGENTS.length * 100)

  useEffect(() => {
    if (status !== 'completed' || active || !run?.has_report) return
    const timer = window.setTimeout(() => onDone(runId), 700)
    return () => window.clearTimeout(timer)
  }, [status, active, run?.has_report, onDone, runId])

  return (
    <div className="view progress-view">
      <div className="view-head">
        <div>
          <h1>分析进度</h1>
          <p className="sub">{run ? run.symbol + ' · ' + run.market + ' · ' + run.as_of : '正在载入任务…'}</p>
        </div>
        <button className="ghost-btn" type="button" onClick={onBack}>← 返回分析页</button>
      </div>

      {(error || run?.error) && <div className="inline-error" role="alert">{error || run?.error}</div>}
      <section className="panel progress-panel">
        <div className="progress-top">
          <div className="run-id large">{runId}</div>
          <div className={'status-pill ' + status}>{active ? RUN_LABELS.running : status === 'running' ? '执行中断' : RUN_LABELS[status]}</div>
        </div>
        <div className="progress-bar" role="progressbar" aria-label="已结束的 Agent" aria-valuenow={progress}><i style={{ width: progress + '%' }} /></div>
        <div className="progress-caption">
          <span>已结束 {settled}/{AGENTS.length} 个任务</span>
          <span>{succeeded} 个成功</span>
        </div>
      </section>

      <section className="agent-grid agent-execution-list" aria-label="Agent 执行记录">
        {AGENTS.map(([key, label]) => {
          const output = outputs.get(key)
          const state = output?.status ?? 'pending'
          const canRetry = !!run?.retryable_agents?.includes(key) && !active
          const elapsed = output ? duration(output) : ''
          return (
            <article key={key} className={'agent-card ' + state}>
              <div className="agent-body">
                <div className="agent-title">
                  <strong>{label}</strong>
                  <span className={'agent-status ' + state}>{AGENT_LABELS[state]}</span>
                </div>
                {output?.error && <p className="agent-desc">{output.error}</p>}
                {output?.summary && (
                  <details className="agent-execution-detail">
                    <summary>查看输出 · {output.evidence.filter(item => item.url).length} 条原文链接</summary>
                    <p className="agent-summary">{output.summary}</p>
                    {!!output.points.length && <ul className="agent-points">{output.points.map((point, index) => <li key={index}>{point}</li>)}</ul>}
                  </details>
                )}
                <div className="agent-execution-actions">
                  {!!output?.attempts && <span className="agent-desc">尝试 {output.attempts} 次{elapsed && ' · ' + elapsed}</span>}
                  {canRetry && (
                    <button className="ghost-btn" type="button" disabled={submitting} onClick={() => recover(key)}>
                      {state === 'completed' ? '补充证据' : '仅重试此角色'}
                    </button>
                  )}
                </div>
              </div>
            </article>
          )
        })}
      </section>

      {run && !active && (
        <div className={'done-banner ' + status}>
          <div>
            <strong>{status === 'partial' ? '部分报告可查看' : status === 'completed' ? '研究报告已生成' : '可以继续研究'}</strong>
            {status !== 'completed' && <p>{status === 'partial' ? '已保留取得的证据和尚缺的分析。' : '续跑会复用已完成的角色。'}</p>}
          </div>
          <div className="agent-execution-actions">
            {status !== 'completed' && <button className="ghost-btn" type="button" disabled={submitting} onClick={() => recover()}>续跑未完成角色</button>}
            {run.has_report && <button className="primary-btn" type="button" onClick={() => onDone(runId)}>查看研究报告 →</button>}
          </div>
        </div>
      )}
    </div>
  )
}
