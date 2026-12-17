import { api } from './api'

export type AssistItem = {
  type: string
  bbox?: number[]
  points?: number[][]
  cx?: number
  cy?: number
  w?: number
  h?: number
  angle?: number
  score?: number | null
  labelHint?: string
  classId?: string | null
}

export type AssistSuggestion = {
  id: string
  dataset_id: string
  asset_id: string
  source: string
  items: AssistItem[]
  model_id: string
  job_id: string | null
}

export type AssistModelPublic = {
  id: string
  display_name: string
  kind: 'detect' | 'segment'
  is_default: boolean
  sort_order: number
  weight_label: string | null
  /** 推理集成身份；local 或具名远程 */
  provider?: string
  /** 任务类型；如 grounding_dino */
  xal_type?: string | null
}

export async function listAssistModels(kind?: 'detect' | 'segment') {
  const qs = new URLSearchParams({ limit: '100', offset: '0' })
  if (kind) qs.set('kind', kind)
  return api<{
    items: AssistModelPublic[]
    total: number
    limit: number
    offset: number
  }>(`/v1/assist-models?${qs}`)
}

export async function suggestImage(
  datasetId: string,
  assetId: string,
  opts?: {
    conf?: number
    iou?: number
    modelId?: string | null
    prompt?: string | null
  },
) {
  return api<AssistSuggestion>(
    `/v1/datasets/${datasetId}/assist/suggest-image`,
    {
      method: 'POST',
      body: JSON.stringify({
        assetId,
        conf: opts?.conf ?? 0.25,
        iou: opts?.iou ?? 0.45,
        modelId: opts?.modelId || undefined,
        prompt: opts?.prompt?.trim() || undefined,
      }),
    },
  )
}

export async function suggestClick(
  datasetId: string,
  assetId: string,
  marks: { type: 'point' | 'rectangle'; data: number[]; label?: number }[],
  opts?: {
    output?: 'rect' | 'polygon'
    activeClassId?: string | null
    modelId?: string | null
  },
) {
  return api<AssistSuggestion>(
    `/v1/datasets/${datasetId}/assist/suggest-click`,
    {
      method: 'POST',
      body: JSON.stringify({
        assetId,
        marks,
        output: opts?.output ?? 'rect',
        activeClassId: opts?.activeClassId ?? undefined,
        modelId: opts?.modelId || undefined,
      }),
    },
  )
}

export async function getAssistSuggestions(datasetId: string, assetId: string) {
  return api<AssistSuggestion | null>(
    `/v1/datasets/${datasetId}/assets/${assetId}/assist-suggestions`,
  )
}

export async function acceptAssist(
  datasetId: string,
  assetId: string,
  body: { indices?: number[] | null; classOverrides?: Record<number, string> },
) {
  return api<{ ok: boolean; status: string; itemCount: number }>(
    `/v1/datasets/${datasetId}/assets/${assetId}/assist-suggestions/accept`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export async function rejectAssist(
  datasetId: string,
  assetId: string,
  indices?: number[] | null,
) {
  return api<{ ok: boolean }>(
    `/v1/datasets/${datasetId}/assets/${assetId}/assist-suggestions/reject`,
    { method: 'POST', body: JSON.stringify({ indices: indices ?? null }) },
  )
}

/** 与数据集图片列表筛选对齐（scope=filtered） */
export type AssistBatchMemberFilter = {
  mine?: boolean
  assignee?: string
  annStatus?: string
  assist?: string
  sourceKind?: string
  extractJobId?: string
  importId?: string
  classId?: string
  frameIndexMin?: number
  frameIndexMax?: number
}

export async function startAssistBatch(
  datasetId: string,
  body: {
    scope: 'unlabeled' | 'all' | 'assets' | 'filtered'
    assetIds?: string[]
    conf?: number
    iou?: number
    /** 省略或 null = 范围内不截断 */
    maxAssets?: number | null
    modelId?: string | null
    prompt?: string | null
    filter?: AssistBatchMemberFilter | null
  },
) {
  const f = body.filter
  return api<{ jobId: string; assetCount: number; status: string }>(
    `/v1/datasets/${datasetId}/assist/batch`,
    {
      method: 'POST',
      body: JSON.stringify({
        scope: body.scope,
        assetIds: body.assetIds,
        conf: body.conf ?? 0.25,
        iou: body.iou ?? 0.45,
        ...(body.maxAssets != null ? { maxAssets: body.maxAssets } : {}),
        modelId: body.modelId || undefined,
        prompt: body.prompt?.trim() || undefined,
        ...(body.scope === 'filtered' && f
          ? {
              mine: f.mine || undefined,
              assignee: f.assignee || undefined,
              annStatus:
                f.annStatus && f.annStatus !== 'all' ? f.annStatus : undefined,
              assist: f.assist && f.assist !== 'all' ? f.assist : undefined,
              sourceKind: f.sourceKind || undefined,
              extractJobId: f.extractJobId || undefined,
              importId: f.importId || undefined,
              classId: f.classId || undefined,
              frameIndexMin: f.frameIndexMin,
              frameIndexMax: f.frameIndexMax,
            }
          : {}),
      }),
    },
  )
}

export async function assistSuggestionFlags(
  datasetId: string,
  assetIds: string[],
) {
  if (assetIds.length === 0) return {} as Record<string, boolean>
  const qs = assetIds
    .slice(0, 200)
    .map((id) => `assetId=${encodeURIComponent(id)}`)
    .join('&')
  return api<Record<string, boolean>>(
    `/v1/datasets/${datasetId}/assist/suggestion-flags?${qs}`,
  )
}
