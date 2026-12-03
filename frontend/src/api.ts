import type { AppConfig, Report, RunSnapshot, StartPayload } from './types'

const BASE = '/api'

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init)
  if (!response.ok) {
    let detail = `请求失败（HTTP ${response.status}）`
    try {
      const body = await response.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      // 忽略非 JSON 错误响应
    }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export const api = {
  config: () => request<AppConfig>('/config'),
  list: () => request<RunSnapshot[]>('/analyses'),
  get: (runId: string) => request<RunSnapshot>(`/analyses/${runId}`),
  report: (runId: string) => request<Report>(`/analyses/${runId}/report`),
  start: (payload: StartPayload) =>
    request<RunSnapshot>('/analyses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  resume: (runId: string) =>
    request<RunSnapshot>(`/analyses/${runId}/resume`, { method: 'POST' }),
  retryAgent: (runId: string, agent: string) =>
    request<RunSnapshot>(`/analyses/${runId}/agents/${agent}/retry`, { method: 'POST' }),
  eventsUrl: (runId: string) => `${BASE}/analyses/${runId}/events`,
  exportUrl: (runId: string) => `${BASE}/analyses/${runId}/export`,
}
