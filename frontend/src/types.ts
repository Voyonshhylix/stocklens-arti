export type View = 'analyze' | 'progress' | 'report'
export type AgentStatus = 'pending' | 'running' | 'completed' | 'failed' | 'skipped'
export type RunStatus = 'pending' | 'running' | 'completed' | 'partial' | 'failed'
export type Stance = 'support' | 'counter' | 'neutral'

export interface Evidence {
  id: string
  claim: string
  stance: Stance
  source: string
  as_of: string
  url: string
  strength: string
  source_agent?: string
}

export interface AgentOutput {
  agent: string
  label: string
  status: AgentStatus
  summary: string
  points: string[]
  evidence: Evidence[]
  structured: Record<string, unknown>
  started_at: string
  finished_at: string
  error: string
  attempts?: number
  error_code?: string
}

export interface RunSnapshot {
  run_id: string
  symbol: string
  market: string
  as_of: string
  depth: string
  status: RunStatus
  progress: number
  current_agent: string
  data_mode: string
  error: string
  agent_outputs: AgentOutput[]
  active?: boolean
  has_report?: boolean
  retryable_agents?: string[]
}

export interface ClaimBlock {
  title: string
  detail: string
  evidence_ids: string[]
}

export interface RiskItem {
  title: string
  detail: string
  severity: string
  monitor: string
}

export interface Invalidation {
  condition: string
  trigger: string
  impact: string
  horizon: string
}

export interface ConfidenceFactor {
  factor: string
  direction: string
  detail: string
}

export interface Confidence {
  level: string
  score: number
  reasons: ConfidenceFactor[]
  what_would_change: string[]
}

export interface DissentTopic {
  topic: string
  bull_view: string
  bear_view: string
  why_disagree: string
}

export interface DataSource {
  name: string
  kind: string
  as_of: string
  note: string
}

export interface Report {
  run_id: string
  symbol: string
  company_name: string
  market: string
  as_of: string
  generated_at: string
  data_mode: string
  data_cutoff: string
  summary: {
    stance?: string
    one_liner?: string
    three_questions?: Record<string, string>
    key_takeaways?: string[]
    evidence_ids?: string[]
  }
  business_model: Record<string, unknown>
  valuation: Record<string, unknown>
  risks: RiskItem[]
  bull_case: ClaimBlock[]
  bear_case: ClaimBlock[]
  evidence: Evidence[]
  invalidation_conditions: Invalidation[]
  confidence: Confidence
  dissent: DissentTopic[]
  data_sources: DataSource[]
  agent_outputs: AgentOutput[]
  coverage?: {
    synthesized: boolean
    completed_agents: number
    total_agents: number
    missing_agents: string[]
    linked_evidence: number
    sourced_primary_agents: number
  } | null
}

export interface AppConfig {
  mode: string
  arti_configured: boolean
  analysis_engine: string
  data_mode_note: string
}

export interface StartPayload {
  symbol: string
  market: string
  as_of: string
  depth: string
}
