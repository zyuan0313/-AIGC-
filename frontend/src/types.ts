export type AssetKind = 'image' | 'video' | 'audio' | 'other'
export type ReviewStatus = 'pending' | 'qualified' | 'unqualified'

export interface Asset {
  id: string
  original_name: string
  kind: AssetKind
  content_type: string
  size_bytes: number
  storage_backend: string
  public_url: string
  metadata: Record<string, unknown>
  uses_ark_asset_library: boolean
  ark_asset_id: string
  ark_asset_group_id: string
  ark_asset_status: 'none' | 'queued' | 'processing' | 'active' | 'failed' | 'deleting' | 'delete_failed' | 'deleted'
  ark_asset_error: string
  created_at: string
}

export interface Output {
  id: string
  job_id: string | null
  asset: Asset | null
  index: number
  media_url: string
  media_type: 'image' | 'video'
  display_prompt: string
  model_prompt: string
  parameters: Record<string, unknown>
  request_id: string
  task_id: string
  review_status: ReviewStatus
  review_note: string
  reviewed_at: string | null
  created_at: string
}

export interface Job {
  id: string
  work_order_id: string | null
  kind: 'requirement' | 'image' | 'video' | 'optimization'
  video_mode: '' | 'full' | 'sample'
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  display_prompt: string
  model_prompt: string
  parameters: Record<string, unknown>
  request_body: Record<string, unknown>
  result_text: string
  result_data: Record<string, unknown>
  provider_model: string
  request_id: string
  response_id: string
  task_id: string
  response_headers: Record<string, string>
  response_text: string
  error_message: string
  started_at: string | null
  finished_at: string | null
  elapsed_ms: number | null
  created_at: string
  outputs: Output[]
}

export interface WorkOrder {
  id: string
  title: string
  kind: 'image' | 'video'
  has_references: boolean
  customer_brief: string
  status: string
  created_at: string
  updated_at: string
}

export interface Health {
  ok: boolean
  database: string
  ark_configured: boolean
  tos_configured: boolean
  ark_asset_library_configured: boolean
  models: { responses: string; image: string; video: string; video_sample: string }
}

export interface RequestLookup {
  jobs: Job[]
  outputs: Output[]
  calls: Array<{
    id: string
    parent_task_id: string
    request_id: string
    endpoint: string
    method: string
    request_body: Record<string, unknown>
    response_status: number | null
    response_headers: Record<string, string>
    response_text: string
    error_message: string
    started_at: string
    finished_at: string | null
    elapsed_ms: number | null
  }>
}
