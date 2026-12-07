import { api } from './api'

export type AssistItem = {
  type: string
  bbox?: number[]
  points?: number[][]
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

export async function suggestImage(
  datasetId: string,
  assetId: string,
  opts?: { conf?: number; iou?: number },
) {
  return api<AssistSuggestion>(
    `/v1/datasets/${datasetId}/assist/suggest-image`,
    {
      method: 'POST',
      body: JSON.stringify({
        assetId,
        conf: opts?.conf ?? 0.25,
        iou: opts?.iou ?? 0.45,
      }),
    },
  )
}

export async function suggestClick(
  datasetId: string,
  assetId: string,
  marks: { type: 'point' | 'rectangle'; data: number[]; label?: number }[],
  opts?: { output?: 'rect' | 'polygon'; activeClassId?: string | null },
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

export async function startAssistBatch(
  datasetId: string,
  body: {
    scope: 'unlabeled' | 'assets'
    assetIds?: string[]
    conf?: number
    iou?: number
    maxAssets?: number
  },
) {
  return api<{ jobId: string; assetCount: number; status: string }>(
    `/v1/datasets/${datasetId}/assist/batch`,
    {
      method: 'POST',
      body: JSON.stringify({
        scope: body.scope,
        assetIds: body.assetIds,
        conf: body.conf ?? 0.25,
        iou: body.iou ?? 0.45,
        maxAssets: body.maxAssets ?? 40,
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
