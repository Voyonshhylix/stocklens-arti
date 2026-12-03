import { useEffect, useState } from 'react'
import { api } from '../api'
import { Search, Download, Plus, ArrowLeft, ExternalLink } from 'lucide-react'
import type { Evidence, Report } from '../types'

interface Props {
  runId: string
  onBack: () => void
  onNew: () => void
}

const str = (value: unknown) => (value === null || value === undefined ? '' : String(value))
const strList = (value: unknown): string[] => (Array.isArray(value) ? value.map(str) : [])
const objectList = (value: unknown): Record<string, unknown>[] =>
  Array.isArray(value) ? value.filter((item) => item && typeof item === 'object') as Record<string, unknown>[] : []

const stanceLabel: Record<string, string> = {
  support: '支持',
  counter: '反方',
  neutral: '中性',
}

function EvidenceTag({ item }: { item: Evidence }) {
  return <span className={`stance-tag ${item.stance}`}>{stanceLabel[item.stance] ?? '中性'}</span>
}

export default function ReportView({ runId, onBack, onNew }: Props) {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const [evidenceQuery, setEvidenceQuery] = useState('')
  const [stance, setStance] = useState('all')
  const [selectedEvidence, setSelectedEvidence] = useState('')
  const openEvidence = (id: string) => {
    setEvidenceQuery(''); setStance('all'); setSelectedEvidence(id)
    window.setTimeout(() => document.getElementById(`evidence-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)
  }
  const evidenceLinks = (ids: string[]) => ids.map(id => <button type="button" className="citation" key={id} onClick={() => openEvidence(id)}>{id}</button>)

  useEffect(() => {
    let cancelled = false
    let timer = 0
    let attempts = 0
    setReport(null)
    setError('')

    const load = async () => {
      try {
        const data = await api.report(runId)
        if (!cancelled) {
          setReport(data)
          setError('')
        }
      } catch (err) {
        if (cancelled) return
        attempts += 1
        if (attempts >= 20) {
          setError(err instanceof Error ? err.message : '报告读取失败')
          return
        }
        timer = window.setTimeout(load, 1500)
      }
    }

    load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [runId])

  const saveJson = () => {
    if (!report) return
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `stocklens-${report.run_id}.json`
    anchor.click()
    URL.revokeObjectURL(url)
  }

  if (!report) {
    return (
      <div className="view">
        <div className="loading-state">
          {!error && <div className="spinner" />}
          <h2>{error ? '报告暂时不可用' : '正在整理研究报告…'}</h2>
          <p>{error || '结构化报告生成后会在这里展示。'}</p>
          <button className="ghost-btn" type="button" onClick={onBack}>返回进度页</button>
        </div>
      </div>
    )
  }

  const questions = report.summary?.three_questions ?? {}
  const business = report.business_model
  const valuation = report.valuation
  const metrics = objectList(valuation.metrics)
  const partial = report.coverage?.synthesized === false
  const agentLabels = new Map(report.agent_outputs.map(item => [item.agent, item.label]))
  const visibleEvidence = report.evidence.filter(item => (stance === 'all' || item.stance === stance) && `${item.id} ${item.claim} ${item.source}`.toLowerCase().includes(evidenceQuery.toLowerCase()))

  return (
    <div className="view report-view">
      <div className="view-head report-head">
        <div>
          <div className="eyebrow">RESEARCH WORKSPACE / 03</div>
          <h1>{report.company_name} <span className="symbol-suffix">({report.symbol})</span></h1>
          <p className="sub">
            {report.market} · 分析日期 {report.as_of} · 数据截止 {report.data_cutoff} · 生成于 {report.generated_at}
          </p>
        </div>
        <div className="report-actions">
          <button className="ghost-btn icon-btn" type="button" onClick={onBack} title="返回进度" aria-label="返回进度"><ArrowLeft size={17} /></button>
          <button className="ghost-btn" type="button" onClick={onNew}><Plus size={16} />新研究</button>
          <button className="ghost-btn" type="button" onClick={saveJson}><Download size={16} />JSON</button>
          <a className="primary-btn link-btn" href={api.exportUrl(report.run_id)} download><Download size={16} />导出报告</a>
        </div>
      </div>

      {partial && (
        <div className="report-coverage" role="status">
          <strong>部分结果 · 尚未形成综合判断</strong>
          <p>已完成 {report.coverage?.completed_agents}/{report.coverage?.total_agents} 个角色，取得 {report.coverage?.linked_evidence} 条原文链接。</p>
          {!!report.coverage?.missing_agents.length && <p>缺少 {report.coverage.missing_agents.join('、')}。</p>}
          <button className="ghost-btn" type="button" onClick={onBack}>返回进度并补齐分析</button>
        </div>
      )}
      <nav className="report-nav" aria-label="报告章节">
        {[['overview', '研究摘要'], ['evidence', '证据库'], ['debate', '多空分歧'], ['risks', '推翻条件'], ['confidence', '结论依据']].filter(([id]) => !partial || id !== 'debate' && id !== 'risks').map(([id, label]) => <button type="button" key={id} onClick={() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })}>{label}</button>)}
      </nav>
      <section id="overview" className="panel verdict-panel">
        <div className="verdict-head">
          <div>
            <span className="panel-tag">SUMMARY JUDGEMENT</span>
            <h2>{report.summary?.stance ?? '待验证'}</h2>
          </div>
          <div className="confidence-chip">
            结论信心：{report.confidence.level}
          </div>
        </div>
        <p className="verdict-line">{report.summary?.one_liner}</p>
        {!!report.summary?.evidence_ids?.length && <div className="evidence-ref">引用 {evidenceLinks(report.summary.evidence_ids)}</div>}
        {!partial && <div className="question-grid">
          {[
            ['business', '这家公司靠什么赚钱？'],
            ['valuation', '现在贵不贵？'],
            ['downside', '最坏可能发生什么？'],
            ['invalidation', '什么情况会推翻判断？'],
          ].map(([key, label]) => (
            <div className="question-card" key={key}>
              <div className="q-label">{label}</div>
              <p>{questions[key] ?? '待补充'}</p>
            </div>
          ))}
        </div>}
        {!!report.summary?.key_takeaways?.length && (
          <ul className="takeaway-list">
            {report.summary.key_takeaways.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        )}
      </section>

      {!partial && <div className="report-columns">
        <section className="panel">
          <div className="panel-head"><h2>公司盈利模式</h2></div>
          <p className="lead">{str(business.model)}</p>
          <div className="detail-row"><span>护城河</span><p>{str(business.moat)}</p></div>
          <div className="detail-row"><span>客户结构</span><p>{str(business.customers)}</p></div>
          <div className="detail-row"><span>毛利</span><p>{str(business.margin_note)}</p></div>
          <h3>收入驱动</h3>
          <ul className="plain-list">{strList(business.revenue_drivers).map((item, i) => <li key={i}>{item}</li>)}</ul>
        </section>

        <section className="panel">
          <div className="panel-head"><h2>当前估值</h2></div>
          <p className="lead"><strong>{str(valuation.verdict)}</strong></p>
          <p className="muted">方法：{str(valuation.method)}</p>
          <table className="data-table">
            <thead><tr><th>指标</th><th>数值</th><th>参照</th><th>说明</th></tr></thead>
            <tbody>
              {metrics.map((item, i) => (
                <tr key={i}>
                  <td>{str(item.name)}</td>
                  <td>{str(item.value)}</td>
                  <td>{str(item.peer)}</td>
                  <td>{str(item.comment)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>}

      <section className="panel" id="evidence">
        <div className="panel-head">
          <h2>支持证据 / 反方证据</h2>
          <span className="panel-tag">{report.evidence.length} ITEMS</span>
        </div>
        {(report.data_mode === 'arti' || report.data_mode === 'live') && (
          <p className="evidence-source-note">引用由 ARTi 提供，原文与引述内容待独立核验。</p>
        )}
        <div className="evidence-tools">
          <div className="filter-tabs" role="group" aria-label="证据立场">{[['all', '全部'], ['support', '支持'], ['counter', '反方'], ['neutral', '中性']].map(([value, label]) => <button key={value} type="button" aria-pressed={stance === value} className={stance === value ? 'active' : ''} onClick={() => setStance(value)}>{label} <span>{report.evidence.filter(e => value === 'all' || e.stance === value).length}</span></button>)}</div>
          <label className="search-field"><Search size={16} /><input aria-label="搜索证据" placeholder="搜索证据或来源" value={evidenceQuery} onChange={e => setEvidenceQuery(e.target.value)} /></label>
        </div>
        <table className="data-table evidence-table">
          <thead><tr><th>编号</th><th>立场</th><th>证据陈述</th><th>来源</th><th>强度</th><th>日期</th></tr></thead>
          <tbody>
            {visibleEvidence.length === 0 && <tr><td colSpan={6}>没有匹配的证据</td></tr>}
            {visibleEvidence.map((item) => (
              <tr key={item.id} id={`evidence-${item.id}`} className={selectedEvidence === item.id ? 'selected-evidence' : ''}>
                <td className="mono">{item.id}</td>
                <td><EvidenceTag item={item} /></td>
                <td>{item.claim}</td>
                <td className="muted">
                  {/^https?:\/\//i.test(item.url) ? <a className="source-link" href={item.url} target="_blank" rel="noopener noreferrer">{item.source} <ExternalLink size={12} /></a> : item.source}
                  {item.source_agent && <small className="evidence-agent">{agentLabels.get(item.source_agent) ?? item.source_agent}</small>}
                </td>
                <td>{item.strength}</td>
                <td className="muted">{item.as_of}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {!partial && <><section className="panel" id="debate">
        <div className="panel-head"><h2>多空观点与分歧原因</h2></div>
        <div className="bull-bear">
          <div>
            <h3 className="bull-title">看多观点</h3>
            {report.bull_case.map((item, i) => (
              <div className="case-card" key={i}>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
                <span className="evidence-ref">证据 {evidenceLinks(item.evidence_ids)}</span>
              </div>
            ))}
          </div>
          <div>
            <h3 className="bear-title">看空观点</h3>
            {report.bear_case.map((item, i) => (
              <div className="case-card" key={i}>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
                <span className="evidence-ref">证据 {evidenceLinks(item.evidence_ids)}</span>
              </div>
            ))}
          </div>
        </div>
        {report.dissent.map((topic, i) => (
          <div className="dissent-card" key={i}>
            <strong>分歧：{topic.topic}</strong>
            <p><span className="support-text">看多</span> {topic.bull_view}</p>
            <p><span className="counter-text">看空</span> {topic.bear_view}</p>
            <p className="muted">原因：{topic.why_disagree}</p>
          </div>
        ))}
      </section>

      <div className="report-columns" id="risks">
        <section className="panel">
          <div className="panel-head"><h2>什么情况会推翻当前判断</h2></div>
          {report.invalidation_conditions.map((item, i) => (
            <div className="invalidation-card" key={i}>
              <strong>{i + 1}. {item.condition}</strong>
              <div className="detail-row"><span>监控触发</span><p>{item.trigger}</p></div>
              <div className="detail-row"><span>影响</span><p>{item.impact}</p></div>
              <div className="detail-row"><span>时间窗</span><p>{item.horizon}</p></div>
            </div>
          ))}
        </section>

        <section className="panel">
          <div className="panel-head"><h2>主要风险</h2></div>
          {report.risks.map((item, i) => (
            <div className="risk-card" key={i}>
              <div className="risk-title"><strong>{item.title}</strong><span className="severity">{item.severity}</span></div>
              <p>{item.detail}</p>
              <div className="muted">监控：{item.monitor}</div>
            </div>
          ))}
        </section>
      </div>

      </>}
      <section className="panel" id="confidence">
        <div className="panel-head"><h2>结论信心与局限</h2></div>
        <div className="confidence-summary">
          <div className="confidence-level">{report.confidence.level}</div>
          <div className="confidence-bar"><i style={{ width: `${Math.round(report.confidence.score * 100)}%` }} /></div>
          <div className="muted">研究信心不代表收益概率。</div>
        </div>
        <table className="data-table">
          <thead><tr><th>因素</th><th>方向</th><th>说明</th></tr></thead>
          <tbody>
            {report.confidence.reasons.map((item, i) => (
              <tr key={i}>
                <td>{item.factor}</td>
                <td className={item.direction === '正向' ? 'support-text' : 'counter-text'}>{item.direction}</td>
                <td>{item.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3>哪些信息会改变置信度</h3>
        <ul className="plain-list">{report.confidence.what_would_change.map((item, i) => <li key={i}>{item}</li>)}</ul>
      </section>

      <div className="report-columns">
        <section className="panel">
          <div className="panel-head"><h2>数据来源与时间</h2></div>
          <table className="data-table">
            <thead><tr><th>来源</th><th>类型</th><th>时间</th><th>备注</th></tr></thead>
            <tbody>
              {report.data_sources.map((item, i) => (
                <tr key={i}>
                  <td>{item.name}</td>
                  <td>{item.kind}</td>
                  <td>{item.as_of}</td>
                  <td className="muted">{item.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="panel">
          <div className="panel-head"><h2>Agent 执行记录</h2></div>
          {report.agent_outputs.map((item, i) => (
            <details className="agent-detail" key={i}>
              <summary>{item.label || item.agent} · <span className={item.status === 'completed' ? 'support-text' : 'counter-text'}>{item.status}</span></summary>
              <p>{item.summary}</p>
              <ul className="plain-list">{item.points.map((point, j) => <li key={j}>{point}</li>)}</ul>
            </details>
          ))}
        </section>
      </div>

      <div className="report-footer">
        runId {report.run_id} · 结构化研究报告（可解释 / 可反驳 / 可复盘）· 研究用途，不构成投资建议
      </div>
    </div>
  )
}

