import type { ReactNode } from 'react'
import { BookOpen, ChartNoAxesColumn, FileText, Newspaper, ScanLine, ShieldCheck } from 'lucide-react'
import type { Chart, Evidence, Group, Message, Result } from './types'

const inlinePattern = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\)|@[\p{Script=Han}A-Za-z_0-9]+)/gu

function inline(text: string): ReactNode {
  return text.split(inlinePattern).map((value, index) => {
    if (value.startsWith('**') && value.endsWith('**')) return <strong key={index}>{value.slice(2, -2)}</strong>
    if (value.startsWith('`') && value.endsWith('`')) return <code key={index}>{value.slice(1, -1)}</code>
    if (value.startsWith('@')) return <mark key={index}>{value}</mark>
    const link = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(value)
    if (link) return <a key={index} href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a>
    return value
  })
}

export function Markdown({ text }: { text: string }) {
  const blocks = text.replace(/\r\n/g, '\n').split(/\n{2,}/)
  return <div className="gv-rich-text">{blocks.map((block, index) => {
    const lines = block.split('\n')
    if (lines.every(line => /^[-*] /.test(line))) return <ul key={index}>{lines.map((line, i) => <li key={i}>{inline(line.slice(2))}</li>)}</ul>
    if (lines.every(line => /^\d+\. /.test(line))) return <ol key={index}>{lines.map((line, i) => <li key={i}>{inline(line.replace(/^\d+\. /, ''))}</li>)}</ol>
    return <p key={index}>{lines.map((line, i) => <span key={i}>{i > 0 && <br />}{inline(line)}</span>)}</p>
  })}</div>
}

export function MessageText({ text }: { text: string }) {
  if (text.length <= 360) return <Markdown text={text} />
  return <details className="gv-text-fold">
    <summary>{text.slice(0, 140)}… <span>展开全文</span></summary>
    <Markdown text={text} />
  </details>
}

export function EvidenceLink({ evidence, mode }: { evidence: Evidence; mode: Group['mode'] }) {
  return <a className="gv-evidence-card" href={evidence.source_url} target="_blank" rel="noreferrer">
    <span className="gv-card-label"><BookOpen size={13} /> {evidence.example ? mode === 'mock' ? '模拟证据' : '示例证据' : '证据来源'}</span>
    <strong>{evidence.claim}</strong><small>{evidence.source} ↗</small>
  </a>
}

function ChartCard({ chart, mode }: { chart: Chart; mode: Group['mode'] }) {
  const scale = Math.max(...chart.values, 1)
  return <figure className="gv-chart" aria-label={chart.title}>
    <figcaption><ChartNoAxesColumn size={15} /> {chart.title} <small>{mode === 'mock' ? '模拟行情' : '示例数据'} · {chart.unit}</small></figcaption>
    <div className="gv-bars">
      {chart.values.map((value, index) => <div key={chart.labels[index]}>
        <strong>{value}</strong><span style={{ height: `${Math.max(2, 52 * value / scale)}px` }} />
        <small>{chart.labels[index]}</small>
      </div>)}
    </div>
  </figure>
}

export function ResearchCards({ result, group }: { result: Result; group: Group }) {
  const { financials, event, chart, assumptions, invalidations } = result
  const dataLabel = group.mode === 'mock' ? '模拟' : '示例'
  const source = result.evidence[0]?.source_url
  return <>
    {result.points.length > 0 && <details className="gv-findings"><summary>研究要点 · {result.points.length} 项</summary>
      <ul>{result.points.map((point, index) => <li key={index}><Markdown text={point} /></li>)}</ul>
    </details>}
    {financials && <section className="gv-data-card" aria-label="财务数据">
      <span className="gv-card-label"><ScanLine size={14} /> 财务数据 · {dataLabel}</span>
      <strong>{financials.title}</strong><small>{financials.period}</small>
      <dl>{financials.metrics.map(metric => <div key={metric.label}><dt>{metric.label}</dt><dd>{metric.value} <small>{metric.unit}</small></dd></div>)}</dl>
      {source && <a href={source} target="_blank" rel="noreferrer">查看来源 ↗</a>}
    </section>}
    {event && <section className="gv-data-card" aria-label="新闻事件">
      <span className="gv-card-label"><Newspaper size={14} /> 新闻与事件 · {dataLabel}</span>
      <strong>{event.title}</strong><small>{event.phase}</small><p>{event.detail}</p>
      {source && <a href={source} target="_blank" rel="noreferrer">查看来源 ↗</a>}
    </section>}
    {chart && <ChartCard chart={chart} mode={group.mode} />}
    {assumptions?.length > 0 && <section className="gv-data-card gv-risk-card" aria-label="风险评估">
      <span className="gv-card-label"><ShieldCheck size={14} /> 风险评估</span>
      <strong>关键假设</strong><ul>{assumptions.map(item => <li key={item}>{item}</li>)}</ul>
      <strong>推翻条件</strong><ul>{invalidations.map(item => <li key={item}>{item}</li>)}</ul>
    </section>}
    {result.evidence.map(item => <EvidenceLink key={item.id} evidence={item} mode={group.mode} />)}
    {result.refs.length > 0 && <details className="gv-reference-cards"><summary>引用证据 · {result.refs.length} 条</summary>
      {result.refs.map(id => group.evidence[id] && <EvidenceLink key={id} evidence={group.evidence[id]} mode={group.mode} />)}
    </details>}
  </>
}

export function ReportFile({ message, onOpen }: { message: Message; onOpen: (version?: number) => void }) {
  const title = message.report_version ? `NVDA 研究报告 · 第 ${message.report_version} 版` : 'NVDA 研究报告'
  return <button className="gv-report-file" onClick={() => onOpen(message.report_version || undefined)}>
    <span className="gv-file-icon"><FileText size={19} /></span>
    <span><strong>{title}</strong><small>完整报告 · 假设与证据</small></span><span>查看 ↗</span>
  </button>
}
