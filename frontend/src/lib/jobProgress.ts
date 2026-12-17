import type { ProjectJob } from './types'

function asRecord(v: unknown): Record<string, unknown> | null {
  if (v && typeof v === 'object' && !Array.isArray(v)) {
    return v as Record<string, unknown>
  }
  return null
}

/** 批量自动标注：数据集名 + 已完成张数 / 总数。 */
export function batchProgressDetail(job: ProjectJob): string | null {
  if (job.job_type !== 'assist_batch') return null
  const r = asRecord(job.result)
  const p = asRecord(job.payload)
  const message =
    r && typeof r.message === 'string' ? r.message.trim() : ''
  if (message) return message

  const datasetName =
    (r && typeof r.dataset_name === 'string' && r.dataset_name.trim()) ||
    (p && typeof p.dataset_name === 'string' && p.dataset_name.trim()) ||
    ''
  const total =
    (r && typeof r.total === 'number' ? r.total : null) ??
    (p && typeof p.total === 'number' ? p.total : null)
  const processed =
    r && typeof r.processed === 'number'
      ? r.processed
      : r && typeof r.done === 'number' && typeof r.failed === 'number'
        ? r.done + r.failed
        : r && typeof r.done === 'number'
          ? r.done
          : null
  const failed = r && typeof r.failed === 'number' ? r.failed : 0
  const done = r && typeof r.done === 'number' ? r.done : null
  const lastError =
    r && typeof r.last_error === 'string' ? r.last_error.trim() : ''
  let countBit: string | null = null
  if (processed != null && total != null) {
    if (failed > 0 && (done == null || done === 0)) {
      countBit = `失败 ${failed}/${total}`
    } else if (failed > 0) {
      countBit = `成功 ${done ?? processed - failed}/${total}（失败 ${failed}）`
    } else {
      countBit = `成功 ${done ?? processed}/${total}`
    }
    if (lastError) {
      const short =
        lastError.length > 80 ? `${lastError.slice(0, 77)}…` : lastError
      countBit = `${countBit} · ${short}`
    }
  } else if (total != null) {
    countBit = `共 ${total} 张`
  }
  if (datasetName && countBit) return `「${datasetName}」· ${countBit}`
  if (datasetName) return `「${datasetName}」`
  return countBit
}

/** 从 assist 预设下载等 job.result 拼可读进度。 */
export function downloadProgressDetail(job: ProjectJob): string | null {
  const r = asRecord(job.result)
  if (!r) return null
  // 下载专用字段；有字节进度时优先，避免误用通用 message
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
  const message = typeof r.message === 'string' ? r.message.trim() : ''
  if (message && job.job_type === 'assist_preset_install') return message
  return null
}

export function progressText(job: ProjectJob): string {
  if (job.cancel_requested && job.status === 'running') return '取消中…'
  if (job.pause_requested && job.status === 'running') return '暂停中…'
  if (job.status === 'paused') {
    const detail =
      batchProgressDetail(job) || downloadProgressDetail(job)
    return detail ? `已暂停 · ${detail}` : '已暂停'
  }

  const detail =
    batchProgressDetail(job) || downloadProgressDetail(job)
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
