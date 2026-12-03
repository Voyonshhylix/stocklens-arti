import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../api'
import { Search, RefreshCw, ArrowUpRight, FileText, Activity, CheckCircle2 } from 'lucide-react'
import type { AppConfig, RunSnapshot, StartPayload } from '../types'

const DEPTHS = [
  { value: 'quick', label: '快速', hint: '适合先看一下结论轮廓' },
  { value: 'standard', label: '标准', hint: '平衡速度与证据覆盖' },
  { value: 'deep', label: '深度', hint: '更完整的分歧与推翻条件' },
]

const PRESETS = ['NVDA', 'AAPL', 'MSFT', 'TSLA']

interface Props {
  config: AppConfig | null
  onStarted: (runId: string) => void
}

export default function AnalyzeView({ config, onStarted }: Props) {
  const [symbol, setSymbol] = useState('NVDA')
  const [market, setMarket] = useState('US')
  const [asOf, setAsOf] = useState('')
  const [depth, setDepth] = useState('standard')
  const [recent, setRecent] = useState<RunSnapshot[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [historyError, setHistoryError] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const visibleRuns = recent.filter(run => run.symbol.toLowerCase().includes(query.toLowerCase()) && (filter === 'all' || run.status === filter))

  const refreshRecent = () => {
    setRefreshing(true)
    api.list().then(items => { setRecent(items); setHistoryError('') })
      .catch(() => setHistoryError('历史记录暂时无法加载，请重试。'))
      .finally(() => setRefreshing(false))
  }

  useEffect(() => {
    refreshRecent()
  }, [])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const clean = symbol.trim().toUpperCase()
    if (!clean) {
      setError('请输入股票代码')
      return
    }
    setLoading(true)
    setError('')
    const payload: StartPayload = {
      symbol: clean,
      market,
      as_of: asOf,
      depth,
    }
    try {
      const run = await api.start(payload)
      onStarted(run.run_id)
    } catch (err) {
      setError(err instanceof Error ? err.message : '创建分析任务失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="view analyze-view">
      <section className="workspace-heading">
        <div>
          <div className="eyebrow">STOCKLENS / RESEARCH</div>
          <h1>研究工作台</h1>
          <p className="sub">盈利模式 · 估值 · 风险 · 推翻条件</p>
        </div>
        <div className="workspace-stats">
          <div><FileText size={18} /><strong>{recent.length}</strong><span>最近研究</span></div>
          <div><CheckCircle2 size={18} /><strong>{recent.filter(r => r.status === 'completed').length}</strong><span>已完成</span></div>
          <div><Activity size={18} /><strong>{recent.filter(r => r.status === 'running' || r.status === 'pending').length}</strong><span>进行中</span></div>
        </div>
      </section>

      <div className="workspace-grid">
        <form className="panel form-panel" onSubmit={submit}>
          <div className="panel-head">
            <h2>新建分析</h2>
            <Search size={18} aria-hidden="true" />
          </div>

          <label className="field">
            <span>股票代码</span>
            <input
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              placeholder="例如 NVDA"
              maxLength={12}
              autoComplete="off"
              required
              pattern="[A-Za-z0-9.^=:_-]+"
            />
          </label>

          <div className="preset-row">
            {PRESETS.map((item) => (
              <button key={item} type="button" onClick={() => setSymbol(item)} className={symbol === item ? 'preset active' : 'preset'}>
                {item}
              </button>
            ))}
          </div>

          <div className="field-row">
            <label className="field">
              <span>市场</span>
              <select value={market} onChange={(e) => setMarket(e.target.value)}>
                <option value="US">美股</option>
                <option value="HK">港股</option>
                <option value="CN">A 股</option>
                <option value="OTHER">其他</option>
              </select>
            </label>
            <label className="field">
              <span>分析日期</span>
              <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
              <small>留空则使用今天</small>
            </label>
          </div>

          <div className="field">
            <span>分析深度</span>
            <div className="depth-group">
              {DEPTHS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  className={depth === item.value ? 'depth active' : 'depth'}
                  onClick={() => setDepth(item.value)}
                  title={item.hint}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <small>{DEPTHS.find((item) => item.value === depth)?.hint}</small>
          </div>

          {error && <div className="inline-error">{error}</div>}

          <button className="primary-btn" type="submit" disabled={loading}>
            {loading ? '正在创建任务…' : '开始研究'} <ArrowUpRight size={17} />
          </button>
        </form>

        <section className="panel recent-panel">
          <div className="panel-head">
            <h2>最近分析</h2>
            <button className="ghost-btn icon-btn" type="button" onClick={refreshRecent} disabled={refreshing} aria-label="刷新历史" title="刷新历史"><RefreshCw size={16} className={refreshing ? 'spin' : ''} /></button>
          </div>
          <div className="history-tools">
            <label className="search-field"><Search size={16} /><input aria-label="搜索研究记录" placeholder="搜索股票代码" value={query} onChange={e => setQuery(e.target.value)} /></label>
            <select aria-label="筛选任务状态" value={filter} onChange={e => setFilter(e.target.value)}><option value="all">全部状态</option><option value="completed">已完成</option><option value="partial">部分完成</option><option value="running">进行中</option><option value="failed">失败</option></select>
          </div>
          {historyError && <div className="inline-error" role="alert">{historyError}</div>}
          {recent.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">⌁</div>
              <p>还没有分析记录</p>
              <span>暂无保存的研究报告</span>
            </div>
          ) : (
            <ul className="run-list">
              {visibleRuns.length === 0 && <li className="no-results">没有匹配的记录</li>}
              {visibleRuns.map((run) => (
                <li key={run.run_id}>
                  <button type="button" onClick={() => onStarted(run.run_id)}>
                    <div className="run-symbol">
                      {run.symbol}
                      <small>{run.market} · {run.as_of}</small>
                    </div>
                    <div className="run-meta">
                      <span className={`status-dot ${run.status}`}>{{completed: '已完成', partial: '部分完成', running: run.active ? '进行中' : '已中断', pending: '等待中', failed: '失败'}[run.status]}</span>
                    </div>
                    <div className="mini-bar"><i style={{ width: `${run.progress}%` }} /></div>
                    <div className="run-id">{run.run_id}</div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}

