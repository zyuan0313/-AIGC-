import type { Asset, Health, Job, Output, RequestLookup, WorkOrder } from './types'

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  const text = await response.text()
  let payload: unknown = {}
  try {
    payload = text ? JSON.parse(text) : {}
  } catch {
    payload = { detail: text || `请求失败（${response.status}）` }
  }
  if (!response.ok) {
    const body = payload as { detail?: unknown }
    const detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? payload)
    throw new Error(detail || `请求失败（${response.status}）`)
  }
  return payload as T
}

const json = (value: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(value),
})

export const api = {
  health: () => request<Health>('/api/health/'),
  upload: async (files: FileList | File[]) => {
    const form = new FormData()
    Array.from(files).forEach((file) => form.append('files', file))
    return request<Asset[]>('/api/assets/', { method: 'POST', body: form })
  },
  assets: () => request<Asset[]>('/api/assets/'),
  asset: (id: string) => request<Asset>(`/api/assets/${encodeURIComponent(id)}/`),
  retryArkAsset: (id: string) => request<Asset>(`/api/assets/${encodeURIComponent(id)}/retry-ark-asset/`, { method: 'POST' }),
  deleteAsset: (id: string) => request<void>(`/api/assets/${encodeURIComponent(id)}/delete/`, { method: 'DELETE' }),
  analyze: (data: { brief: string; kind: 'image' | 'video'; has_references: boolean; reference_asset_ids: string[] }) =>
    request<{ work_order: WorkOrder; job: Job; warnings: string[] }>('/api/requirements/analyze/', json(data)),
  createGeneration: (data: {
    kind: 'image' | 'video'
    prompt: string
    model_prompt?: string
    parameters: Record<string, unknown>
    reference_asset_ids: string[]
    video_mode?: 'full' | 'sample'
    work_order_id?: string
  }) => request<Job>('/api/generation-jobs/', json(data)),
  getJob: (id: string) => request<Job>(`/api/generation-jobs/${encodeURIComponent(id)}/`),
  jobs: () => request<Job[]>('/api/generation-jobs/'),
  review: (id: string, review: 'qualified' | 'unqualified', note = '') =>
    request<Output>(`/api/outputs/${encodeURIComponent(id)}/review/`, json({ review, note })),
  cases: (kind: 'excellent' | 'badcase') => request<Output[]>(`/api/cases/?kind=${kind}`),
  lookup: (id: string) => request<RequestLookup>(`/api/requests/${encodeURIComponent(id)}/`),
  optimize: (request_id: string, direction: string) =>
    request<{ source: Record<string, unknown>; job: Job }>('/api/prompts/optimize/', json({ request_id, direction })),
}
