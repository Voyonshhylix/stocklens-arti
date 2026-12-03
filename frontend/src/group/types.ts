export interface Expert {
  id: string
  name: string
  role: string
  avatar: string
  color: string
  tools: string[]
}

export interface Evidence {
  id: string
  agent: string
  claim: string
  source: string
  source_url: string
  example: boolean
}

export interface Chart {
  title: string
  labels: string[]
  values: number[]
  unit: string
}

export interface Message {
  id: string
  author: string
  kind: 'user' | 'assignment' | 'collaboration' | 'result' | 'error' | 'report'
  at: string
  text: string
  reply_to: string | null
  mentions: string[]
  result?: { points: string[]; evidence: Evidence[]; refs: string[]; chart?: Chart | null } | null
}

export interface Task {
  id: string
  agent: string
  reply_to: string
  status: 'queued' | 'running' | 'done' | 'failed' | 'blocked'
  attempts: number
  error: string
}

export interface GroupReport {
  version: number
  partial: boolean
  summary: string
  findings: Record<string, string>
  evidence_ids: string[]
  assumptions: string[]
  invalidations: string[]
  gaps: string[]
}

export interface Group {
  id: string
  title: string
  symbol: string
  mode: 'demo' | 'mock' | 'live'
  status: 'ready' | 'running' | 'complete' | 'partial'
  version: number
  active: boolean
  messages: Message[]
  agents: Expert[]
  tasks: Task[]
  evidence: Record<string, Evidence>
  report: GroupReport | null
  simulated_used: number
  simulated_limit: number
  live_budget: { started: number; limit: number }
}
