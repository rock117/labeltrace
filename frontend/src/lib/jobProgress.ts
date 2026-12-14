import type { ProjectJob } from './types'

function asRecord(v: unknown): Record<string, unknown> | null {
  if (v && typeof v === 'object' && !Array.isArray(v)) {
    return v as Record<string, unknown>
  }
  return null
}

/** 从 assist 预设下载等 job.result 拼可读进度。 */
export function downloadProgressDetail(job: ProjectJob): string | null {
  const r = asRecord(job.result)
  if (!r) return null
  const message = typeof r.message === 'string' ? r.message.trim() : ''
  if (message) return message

  const dlLabel =
    typeof r.bytes_downloaded_label === 'string'
      ? r.bytes_downloaded_label
      : null
  const totalLabel =
    typeof r.bytes_total_label === 'string' ? r.bytes_total_label : null
  const current = typeof r.current === 'string' ? r.current : null
  const done = typeof r.done === 'number' ? r.done : null
  const total = typeof r.total === 'number' ? r.total : null

  const speed =
    typeof r.speed_label === 'string' && r.speed_label.trim()
      ? r.speed_label.trim()
      : null

  if (dlLabel && totalLabel) {
    const filesBit =
      done != null && total != null && total > 1
        ? `（文件 ${Math.min(done + 1, total)}/${total}）`
        : ''
    const fileBit = current ? ` · ${current}` : ''
    const speedBit = speed ? ` · ${speed}` : ''
    return `${dlLabel} / ${totalLabel}${filesBit}${fileBit}${speedBit}`
  }
  if (dlLabel) {
    const speedBit = speed ? ` · ${speed}` : ''
    return `${dlLabel} 已下${current ? ` · ${current}` : ''}（总大小未知）${speedBit}`
  }
  return null
}

export function progressText(job: ProjectJob): string {
  if (job.cancel_requested && job.status === 'running') return '取消中…'

  const detail = downloadProgressDetail(job)
  let pct: string | null = null
  if (job.progress != null) {
    pct = `${Math.round(Math.min(1, Math.max(0, job.progress)) * 100)}%`
  } else if (job.status === 'succeeded') {
    pct = '100%'
  }

  if (pct && detail) return `${pct} · ${detail}`
  if (pct) return pct
  if (detail) return detail
  if (job.status === 'running') return '…'
  return '—'
}
