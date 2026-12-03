import { useEffect, useState } from 'react'
import { BarChart3, BookOpenText, CirclePlus, ClipboardList, FileSearch, FlaskConical, LayoutDashboard } from 'lucide-react'
import { api } from './api'
import type { AppConfig, View } from './types'
import GroupView from './group/GroupView'
import AnalyzeView from './views/AnalyzeView'
import ProgressView from './views/ProgressView'
import ReportView from './views/ReportView'

const pageMeta: Record<View, { eyebrow: string; title: string }> = {
  analyze: { eyebrow: 'STOCKLENS / RESEARCH', title: '新建研究' },
  progress: { eyebrow: 'STOCKLENS / PIPELINE', title: '分析进度' },
  report: { eyebrow: 'STOCKLENS / REPORT', title: '研究报告' },
}

export default function App() {
  const [legacy, setLegacy] = useState(() => new URLSearchParams(window.location.hash.slice(1)).has('view'))
  useEffect(() => {
    const update = () => setLegacy(new URLSearchParams(window.location.hash.slice(1)).has('view'))
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return legacy ? <LegacyApp /> : <GroupView />
}

function LegacyApp() {
  const readRoute = () => {
    const params = new URLSearchParams(window.location.hash.slice(1))
    const id = params.get('run') || ''
    const page = params.get('view')
    return { id, page: (id && (page === 'report' || page === 'progress') ? page : 'analyze') as View }
  }

  const [view, setView] = useState<View>(() => readRoute().page)
  const [runId, setRunId] = useState(() => readRoute().id)
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [apiError, setApiError] = useState('')

  useEffect(() => {
    api.config().then(setConfig).catch(() => setApiError('无法连接后端服务，请先启动 FastAPI（端口 8000）。'))
  }, [])

  const goto = (next: View, id = runId) => {
    if ((next === 'progress' || next === 'report') && !id) return
    setRunId(id)
    setView(next)
    window.location.hash = new URLSearchParams({ view: next, run: id }).toString()
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const openPrinciple = (section: string) => {
    if (!runId) {
      setApiError('完成一次研究后即可查看对应章节。')
      return
    }
    goto('report', runId)
    window.setTimeout(() => document.getElementById(section)?.scrollIntoView({ behavior: 'smooth' }), 180)
  }

  useEffect(() => {
    const restore = () => {
      const route = readRoute()
      setView(route.page)
      setRunId(route.id)
    }
    window.addEventListener('hashchange', restore)
    return () => window.removeEventListener('hashchange', restore)
  }, [])
  const current = pageMeta[view]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="side-brand" onClick={() => goto('analyze')} type="button">
          <span className="brand-mark">SL</span>
          <span className="brand-text"><strong>StockLens</strong><small>研究工作台</small></span>
        </button>

        <div className="side-section-label">研究流程</div>
        <nav className="side-nav" aria-label="研究流程">
          <button className={view === 'analyze' ? 'active' : ''} onClick={() => goto('analyze')} type="button">
            <CirclePlus size={18} /><span>新建研究</span>
          </button>
          <button className={view === 'progress' ? 'active' : ''} disabled={!runId} onClick={() => goto('progress')} type="button">
            <FlaskConical size={18} /><span>分析过程</span>
          </button>
          <button className={view === 'report' ? 'active' : ''} disabled={!runId} onClick={() => goto('report')} type="button">
            <FileSearch size={18} /><span>研究报告</span>
          </button>
        </nav>

        <div className="side-section-label secondary">研究原则</div>
        <div className="sidebar-principles">
          <button type="button" onClick={() => openPrinciple('evidence')}><BookOpenText size={16} /><span>结论必须有证据</span></button>
          <button type="button" onClick={() => openPrinciple('debate')}><ClipboardList size={16} /><span>反方观点可追溯</span></button>
          <button type="button" onClick={() => openPrinciple('risks')}><BarChart3 size={16} /><span>保留推翻条件</span></button>
        </div>

        <div className="sidebar-footer">
          <small>研究用途，不构成投资建议</small>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-context">
            <span className="mobile-brand">StockLens</span>
            <span className="topbar-overline">{current.eyebrow}</span>
            <strong>{current.title}</strong>
          </div>
          {view !== 'analyze' && <button className="primary-btn topbar-action" type="button" onClick={() => goto('analyze')}><CirclePlus size={16} />发起新研究</button>}
        </header>

        {apiError && <div className="global-error">{apiError}</div>}

        <main className="main">
          {view === 'analyze' && <AnalyzeView config={config} onStarted={(id) => goto('progress', id)} />}
          {view === 'progress' && <ProgressView runId={runId} onDone={(id) => goto('report', id)} onBack={() => goto('analyze')} />}
          {view === 'report' && <ReportView runId={runId} onBack={() => goto('progress')} onNew={() => goto('analyze')} />}
        </main>

        <footer className="footer">
          <span>StockLens MVP · 可解释 / 可反驳 / 可复盘</span>
          <span>本地研究环境</span>
        </footer>
      </div>
    </div>
  )
}

