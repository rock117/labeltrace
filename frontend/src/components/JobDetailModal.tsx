import { Modal } from './Modal'
import type { ProjectJob } from '../lib/types'
import { progressText } from '../lib/jobProgress'

const JOB_TYPE_LABELS: Record<string, string> = {
  frame_extract: '抽帧',
  server_ingest: '服务器入库',
  yolo_import: 'YOLO 导入',
  ndjson_import: 'NDJSON 导入',
  yolo_export: 'YOLO 导出',
  model_train: '模型训练',
  model_infer: '模型推测',
  assist_batch: '批量自动标注',
  assist_preset_install: '官方模型下载',
  video_classify_sample: '视频分类采样',
  echo: '回声（测试）',
}

function typeLabel(t: string): string {
  return JOB_TYPE_LABELS[t] || t
}

function jobDisplayName(job: ProjectJob): string {
  const n = (job.name || '').trim()
  return n || typeLabel(job.job_type)
}

/** 与后端 PAUSABLE_JOB_TYPES 对齐：可暂停并手动恢复续跑 */
export const PAUSABLE_JOB_TYPES = new Set(['assist_batch', 'model_train'])

function statusLabel(s: string): string {
  if (s === 'pending') return '排队'
  if (s === 'running') return '进行中'
  if (s === 'paused') return '已暂停'
  if (s === 'succeeded') return '完成'
  if (s === 'failed') return '失败'
  if (s === 'cancelled') return '已取消'
  return s
}

function formatWhen(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function prettyJson(v: unknown): string {
  try {
    return JSON.stringify(v ?? null, null, 2)
  } catch {
    return String(v)
  }
}

function asRecord(v: unknown): Record<string, unknown> | null {
  if (v && typeof v === 'object' && !Array.isArray(v)) {
    return v as Record<string, unknown>
  }
  return null
}

type DownloadUrlEntry = { filename: string; url: string }

/** 从 payload / result 取出模型下载地址列表。 */
function extractDownloadUrls(job: ProjectJob): DownloadUrlEntry[] {
  const buckets = [asRecord(job.result), asRecord(job.payload)]
  const out: DownloadUrlEntry[] = []
  const seen = new Set<string>()

  for (const bag of buckets) {
    if (!bag) continue
    const list = bag.download_urls
    if (Array.isArray(list)) {
      for (const item of list) {
        if (!item || typeof item !== 'object') continue
        const row = item as Record<string, unknown>
        const url = typeof row.url === 'string' ? row.url.trim() : ''
        if (!url || seen.has(url)) continue
        seen.add(url)
        const filename =
          typeof row.filename === 'string' && row.filename.trim()
            ? row.filename.trim()
            : url.split('/').pop() || url
        out.push({ filename, url })
      }
    }
    const currentUrl =
      typeof bag.current_url === 'string' ? bag.current_url.trim() : ''
    if (currentUrl && !seen.has(currentUrl)) {
      seen.add(currentUrl)
      const current =
        typeof bag.current === 'string' && bag.current.trim()
          ? bag.current.trim()
          : currentUrl.split('/').pop() || currentUrl
      out.push({ filename: current, url: currentUrl })
    }
  }
  return out
}

type Props = {
  open: boolean
  job: ProjectJob | null
  loading?: boolean
  onClose: () => void
}

export function extractDatasetLabel(job: ProjectJob): {
  name: string | null
  id: string | null
} {
  const bags = [asRecord(job.result), asRecord(job.payload)]
  let name: string | null = null
  let id: string | null = null
  for (const bag of bags) {
    if (!bag) continue
    if (!name && typeof bag.dataset_name === 'string' && bag.dataset_name.trim()) {
      name = bag.dataset_name.trim()
    }
    if (!id && typeof bag.dataset_id === 'string' && bag.dataset_id.trim()) {
      id = bag.dataset_id.trim()
    }
  }
  return { name, id }
}

/** 列表用：仅批量自动标注展示数据集名，其它类型为空。 */
export function jobDatasetName(job: ProjectJob): string | null {
  if (job.job_type !== 'assist_batch') return null
  return extractDatasetLabel(job).name
}

export function JobDetailModal({ open, job, loading, onClose }: Props) {
  const downloadUrls = job ? extractDownloadUrls(job) : []
  const dataset = job ? extractDatasetLabel(job) : { name: null, id: null }
  return (
    <Modal
      open={open}
      title={job ? `任务详情 · ${jobDisplayName(job)}` : '任务详情'}
      onClose={onClose}
      wide
      footer={
        <button type="button" className="lt-btn" onClick={onClose}>
          关闭
        </button>
      }
    >
      {loading && !job ? (
        <p className="lt-muted">加载中…</p>
      ) : !job ? (
        <p className="lt-muted">暂无数据</p>
      ) : (
        <div style={{ display: 'grid', gap: '0.85rem' }}>
          <dl
            style={{
              display: 'grid',
              gridTemplateColumns: '7rem 1fr',
              gap: '0.35rem 0.75rem',
              margin: 0,
              fontSize: '0.9rem',
            }}
          >
            <dt className="lt-muted">ID</dt>
            <dd style={{ margin: 0, wordBreak: 'break-all' }}>{job.id}</dd>
            <dt className="lt-muted">名称</dt>
            <dd style={{ margin: 0, wordBreak: 'break-word' }}>
              {jobDisplayName(job)}
            </dd>
            <dt className="lt-muted">类型</dt>
            <dd style={{ margin: 0 }}>
              {typeLabel(job.job_type)}
              <span className="lt-muted"> ({job.job_type})</span>
            </dd>
            <dt className="lt-muted">状态</dt>
            <dd style={{ margin: 0 }}>
              {statusLabel(job.status)}
              {job.cancel_requested ? ' · 取消中' : ''}
              {job.pause_requested && !job.cancel_requested ? ' · 暂停中' : ''}
            </dd>
            <dt className="lt-muted">进度</dt>
            <dd style={{ margin: 0, wordBreak: 'break-word' }}>
              {progressText(job)}
            </dd>
            <dt className="lt-muted">尝试</dt>
            <dd style={{ margin: 0 }}>{job.attempt}</dd>
            <dt className="lt-muted">项目</dt>
            <dd style={{ margin: 0, wordBreak: 'break-all' }}>
              {job.project_name ||
                (job.project_id ? '（项目已删）' : '—')}
              {job.project_id ? (
                <div className="lt-muted" style={{ fontSize: '0.75rem' }}>
                  {job.project_id}
                </div>
              ) : null}
            </dd>
            {job.job_type === 'assist_batch' || dataset.name || dataset.id ? (
              <>
                <dt className="lt-muted">数据集</dt>
                <dd style={{ margin: 0, wordBreak: 'break-all' }}>
                  {dataset.name || (dataset.id ? '（名称未记录）' : '—')}
                  {dataset.id ? (
                    <div className="lt-muted" style={{ fontSize: '0.75rem' }}>
                      {dataset.id}
                    </div>
                  ) : null}
                </dd>
              </>
            ) : null}
            <dt className="lt-muted">发起人</dt>
            <dd style={{ margin: 0, wordBreak: 'break-all' }}>
              {job.created_by_username ||
                (job.created_by ? '（用户已删）' : '—')}
              {job.created_by ? (
                <div className="lt-muted" style={{ fontSize: '0.75rem' }}>
                  {job.created_by}
                </div>
              ) : null}
            </dd>
            <dt className="lt-muted">入队</dt>
            <dd style={{ margin: 0 }}>{formatWhen(job.created_at)}</dd>
            <dt className="lt-muted">开始</dt>
            <dd style={{ margin: 0 }}>{formatWhen(job.started_at)}</dd>
            <dt className="lt-muted">结束</dt>
            <dd style={{ margin: 0 }}>{formatWhen(job.finished_at)}</dd>
          </dl>

          {downloadUrls.length > 0 ? (
            <div>
              <div className="lt-muted" style={{ marginBottom: 4 }}>
                下载地址
              </div>
              <ul
                style={{
                  margin: 0,
                  padding: '0.6rem 0.75rem',
                  listStyle: 'none',
                  background: 'var(--lt-surface-2, rgba(0,0,0,0.04))',
                  borderRadius: 6,
                  fontSize: '0.82rem',
                  display: 'grid',
                  gap: '0.55rem',
                }}
              >
                {downloadUrls.map((u) => (
                  <li key={u.url} style={{ wordBreak: 'break-all' }}>
                    <div style={{ fontWeight: 600, marginBottom: 2 }}>
                      {u.filename}
                    </div>
                    <a href={u.url} target="_blank" rel="noreferrer">
                      {u.url}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {(() => {
            const r = asRecord(job.result)
            const batchErr =
              job.job_type === 'assist_batch' &&
              r &&
              typeof r.last_error === 'string'
                ? r.last_error.trim()
                : ''
            const errCounts =
              job.job_type === 'assist_batch' &&
              r &&
              Array.isArray(r.error_counts)
                ? (r.error_counts as unknown[])
                    .map((row) => {
                      if (!row || typeof row !== 'object') return null
                      const o = row as Record<string, unknown>
                      const m =
                        typeof o.message === 'string' ? o.message.trim() : ''
                      const c = typeof o.count === 'number' ? o.count : 0
                      return m && c > 0 ? { message: m, count: c } : null
                    })
                    .filter(Boolean) as { message: string; count: number }[]
                : []
            const topErr = job.error_message || batchErr
            if (!topErr && errCounts.length === 0) return null
            return (
              <div>
                <div className="lt-muted" style={{ marginBottom: 4 }}>
                  错误
                </div>
                {topErr ? (
                  <pre
                    style={{
                      margin: 0,
                      padding: '0.6rem 0.75rem',
                      background: 'var(--lt-surface-2, rgba(0,0,0,0.04))',
                      borderRadius: 6,
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      fontSize: '0.82rem',
                    }}
                  >
                    {topErr}
                  </pre>
                ) : null}
                {errCounts.length > 0 ? (
                  <ul
                    style={{
                      margin: topErr ? '0.5rem 0 0' : 0,
                      paddingLeft: '1.1rem',
                      fontSize: '0.85rem',
                    }}
                  >
                    {errCounts.map((e) => (
                      <li key={`${e.count}:${e.message}`}>
                        {e.count} 次 · {e.message}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            )
          })()}

          <div>
            <div className="lt-muted" style={{ marginBottom: 4 }}>
              入队参数
            </div>
            <pre
              style={{
                margin: 0,
                padding: '0.6rem 0.75rem',
                background: 'var(--lt-surface-2, rgba(0,0,0,0.04))',
                borderRadius: 6,
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                fontSize: '0.82rem',
                maxHeight: 280,
                overflow: 'auto',
              }}
            >
              {prettyJson(job.payload)}
            </pre>
          </div>

          <div>
            <div className="lt-muted" style={{ marginBottom: 4 }}>
              结果
            </div>
            <pre
              style={{
                margin: 0,
                padding: '0.6rem 0.75rem',
                background: 'var(--lt-surface-2, rgba(0,0,0,0.04))',
                borderRadius: 6,
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                fontSize: '0.82rem',
                maxHeight: 200,
                overflow: 'auto',
              }}
            >
              {prettyJson(job.result)}
            </pre>
          </div>
        </div>
      )}
    </Modal>
  )
}

export { JOB_TYPE_LABELS, typeLabel, jobDisplayName, statusLabel, formatWhen }
