import { ArrowUpRight, BookOpen, Layers3, ShieldCheck, X } from 'lucide-react'
import type { CSSProperties } from 'react'
import type { Expert, Group, Task } from './types'

export function Avatar({ agent }: { agent?: Expert }) {
  return <span aria-hidden="true" className="gv-avatar" style={{ '--avatar': agent?.color || '#d4d7c1' } as CSSProperties}>
    {agent?.avatar ?? '你'}
  </span>
}

const toolLabels: Record<string, string> = {
  shared_evidence: '读写公开证据', delegate: '向群员发起补充研究',
  financials: '读取模拟财务数据', prices: '读取模拟价格数据', news: '读取模拟事件数据',
}

export function ExpertProfile({ expert, group, task, status, onClose, onMention, onContribution }: {
  expert: Expert; group: Group; task?: Task; status: string
  onClose: () => void; onMention: () => void; onContribution: (id: string) => void
}) {
  const contributions = group.messages.filter(message => message.author === expert.id && ['result', 'collaboration', 'report'].includes(message.kind))
  const completed = group.tasks.filter(item => item.agent === expert.id && item.status === 'done').length
  const tools = new Set(contributions.flatMap(message => message.result?.trace?.tools_used ?? []))
  return <div className="gv-overlay" onClick={onClose}>
    <section className="gv-dialog gv-profile" role="dialog" aria-modal="true" aria-label={expert.name + ' 的专家主页'}
      onClick={event => event.stopPropagation()} onKeyDown={event => { if (event.key === 'Escape') onClose() }}>
      <header>
        <Avatar agent={expert} />
        <div><h2>{expert.name}</h2><p>{expert.role} <span className="gv-mode">{status}</span></p></div>
        <button autoFocus className="gv-icon-button" onClick={onClose} aria-label="关闭专家主页"><X size={19} /></button>
      </header>
      <p>{expert.bio}</p>
      <div className="gv-profile-scope"><strong>研究范围</strong><span>{expert.scope}</span></div>
      <section><h3><Layers3 size={16} /> 专业 Skills</h3>
        {expert.skills.map(skill => <details key={skill.name}><summary>{skill.name}</summary>
          <ul>{skill.checklist.map(item => <li key={item}>{item}</li>)}</ul>
        </details>)}
      </section>
      <section><h3><BookOpen size={16} /> 知识库 · {expert.library.length} 份文档</h3>
        {expert.library.map(doc => <a className="gv-library-link" href={doc.url} key={doc.url} target="_blank" rel="noreferrer">
          {doc.title}<small>{doc.passages} 个知识片段</small><ArrowUpRight size={14} />
        </a>)}
      </section>
      <section><h3><ShieldCheck size={16} /> 工具权限</h3>
        <div className="gv-profile-tools">{expert.tools.map(tool => <span key={tool} title={tool}>
          {toolLabels[tool] || tool}{tools.has(tool) ? ' · 本会话已执行' : ''}
        </span>)}</div>
      </section>
      <section><h3>会话贡献 · {completed} 项任务完成</h3>
        {task?.error && <p>{task.error}</p>}
        {contributions.length === 0 && <p>该专家尚未在这个会话发布研究成果。</p>}
        {contributions.slice(-5).map(message => <button className="gv-profile-contribution" key={message.id}
          onClick={() => onContribution(message.id)}>{message.text.split('\n')[0]} <ArrowUpRight size={13} /></button>)}
      </section>
      <button className="gv-primary" onClick={onMention}>@{expert.role}</button>
    </section>
  </div>
}
