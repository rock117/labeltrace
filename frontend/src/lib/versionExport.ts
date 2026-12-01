import { api, getToken } from './api'
import { logError, logWarn } from './log'

export type ExportProfile =
  | 'detect'
  | 'segment'
  | 'obb'
  | 'pose'
  | 'classify'

export const EXPORT_PROFILE_LABEL: Record<ExportProfile, string> = {
  detect: '检测框',
  segment: '多边形分割',
  obb: '旋转框',
  pose: '关键点',
  classify: '整图分类',
}

type JobStatus = {
  id: string
  status: string
  progress: number | null
  result: Record<string, unknown> | null
  error_message: string | null
}

export async function downloadExportZip(
  versionId: string,
  profile: ExportProfile,
): Promise<void> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(
    `/api/v1/versions/${versionId}/export/download?profile=${encodeURIComponent(profile)}`,
    { headers },
  )
  if (!res.ok) {
    let detail: unknown = await res.text()
    try {
      detail = JSON.parse(detail as string)
    } catch (err) {
      // 非 JSON 错误体：保留原文即可，记录便于排查网关/代理异常
      logWarn('export_error_body_not_json', err, { versionId, status: res.status })
    }
    const obj = detail as { detail?: unknown } | null
    const message =
      typeof obj?.detail === 'string'
        ? obj.detail
        : `下载失败（${res.status}）`
    logError('export_download_failed', undefined, {
      versionId,
      profile,
      status: res.status,
      detail,
    })
    throw new Error(message)
  }
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') || ''
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd)
  const quoted = /filename="([^"]+)"/i.exec(cd)
  const plain = /filename=([^;]+)/i.exec(cd)
  let filename = 'export.zip'
  const raw = (star?.[1] || quoted?.[1] || plain?.[1] || '').trim()
  if (raw) {
    try {
      filename = decodeURIComponent(raw)
    } catch (err) {
      // 非标准编码的文件名：保持原文，不阻断下载
      logWarn('export_filename_decode_failed', err, { raw })
      filename = raw
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export async function runYoloExport(
  versionId: string,
  profile: ExportProfile,
  onProgress?: (msg: string) => void,
): Promise<number | null> {
  const enq = await api<{ job_id: string; status: string }>(
    `/v1/versions/${versionId}/export`,
    {
      method: 'POST',
      body: JSON.stringify({ profile }),
    },
  )
  let job: JobStatus | null = null
  for (let i = 0; i < 120; i++) {
    job = await api<JobStatus>(`/v1/jobs/${enq.job_id}`)
    if (job.status === 'succeeded' || job.status === 'failed') break
    onProgress?.(
      `${job.status}` +
        (job.progress != null ? ` ${Math.round(job.progress * 100)}%` : ''),
    )
    await new Promise((r) => setTimeout(r, 500))
  }
  if (!job || job.status !== 'succeeded') {
    throw new Error(job?.error_message || '导出失败或超时')
  }
  await downloadExportZip(versionId, profile)
  return (job.result?.imageCount as number | undefined) ?? null
}
