import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { ProjectJob, ProjectJobsPage } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { useActionPending } from '../hooks/useActionPending'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import {
  JobDetailModal,
  JOB_TYPE_LABELS,
  PAUSABLE_JOB_TYPES,
  formatWhen,
  jobDatasetName,
  jobDisplayName,
  statusLabel,
  typeLabel,
} from '../components/JobDetailModal'
import { logError } from '../lib/log'
import { progressText } from '../lib/jobProgress'

const PAGE = 40

function formatDuration(job: ProjectJob, nowMs: number): string {
  if (!job.started_at) return '—'
  const start = new Date(job.started_at).getTime()
  if (Number.isNaN(start)) return '—'
  const end = job.finished_at
    ? new Date(job.finished_at).getTime()
    : job.status === 'running' || job.cancel_requested || job.pause_requested
      ? nowMs
      : job.status === 'paused' && job.updated_at
        ? new Date(job.updated_at).getTime()
        : start
  if (Number.isNaN(end) || end < start) return '—'
  const sec = Math.floor((end - start) / 1000)
  if (sec < 60) return `${sec}s`
  const m = Math.floor(sec / 60)
  const s = sec % 60
  if (m < 60) return `${m}m ${s}s`
  const h = Math.floor(m / 60)
  return `${h}h ${m % 60}m`
}

function JobsInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const { is, run } = useActionPending()

  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<ProjectJob[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState('')
  const [typeFilter, setTypeFilter] = useState('')
  const [mineOnly, setMineOnly] = useState(false)
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [detail, setDetail] = useState<ProjectJob | null>(null)
  const [detailOpen, setDetailOpen] = useState(false)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex = 0, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (statusFilter) qs.set('status', statusFilter)
        if (typeFilter) qs.set('job_type', typeFilter)
        if (mineOnly) qs.set('mine', 'true')
        const data = await api<ProjectJobsPage>(
          `/v1/projects/${projectId}/jobs?${qs.toString()}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (e) {
        logError('project_jobs_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [projectId, statusFilter, typeFilter, mineOnly],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  useEffect(() => {
    const active = items.some(
      (j) => j.status === 'pending' || j.status === 'running',
    )
    if (!active) return
    const t = window.setInterval(() => {
      setNowMs(Date.now())
      void reload(page, true)
    }, 2000)
    return () => window.clearInterval(t)
  }, [items, page, reload])

  const openDetail = (job: ProjectJob) => {
    void run(`detail:${job.id}`, async () => {
      try {
        setDetailOpen(true)
        setDetail(job)
        const full = await api<ProjectJob>(
          `/v1/projects/${projectId}/jobs/${job.id}`,
        )
        setDetail(full)
      } catch (e) {
        logError('project_job_detail_failed', e)
        appToast.error(formatError(e))
        setDetailOpen(false)
        setDetail(null)
      }
    })
  }

  const onCancel = (job: ProjectJob) => {
    if (job.can_manage !== true) return
    void run(`cancel:${job.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/jobs/${job.id}/cancel`, {
          method: 'POST',
        })
        appToast.success(
          job.status === 'running' ? '已请求取消' : '已取消',
        )
        await reload(page, true)
      } catch (e) {
        logError('project_job_cancel_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const onPause = (job: ProjectJob) => {
    if (job.can_manage !== true) return
    void run(`pause:${job.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/jobs/${job.id}/pause`, {
          method: 'POST',
        })
        appToast.success('已请求暂停，当前项结束后生效')
        await reload(page, true)
      } catch (e) {
        logError('project_job_pause_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const onResume = (job: ProjectJob) => {
    if (job.can_manage !== true) return
    void run(`resume:${job.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/jobs/${job.id}/resume`, {
          method: 'POST',
        })
        appToast.success('已恢复，将继续剩余项')
        await reload(0, true)
      } catch (e) {
        logError('project_job_resume_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const onRetry = (job: ProjectJob) => {
    if (job.can_manage !== true) return
    void run(`retry:${job.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/jobs/${job.id}/retry`, {
          method: 'POST',
        })
        appToast.success('已重新入队')
        await reload(0, true)
      } catch (e) {
        logError('project_job_retry_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>后台任务</h1>
          <p>
            本项目异步作业（导入、导出、抽帧、批量自动标注等）。负责人可管理全部；标注员可取消/暂停/恢复/重试自己发起的；访客只读。取消为终态；批量自动标注等可暂停后手动恢复剩余项。
          </p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div className="lt-list-toolbar">
          <label className="lt-list-toolbar-field">
            状态
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">全部</option>
              <option value="pending">排队</option>
              <option value="running">进行中</option>
              <option value="paused">已暂停</option>
              <option value="succeeded">完成</option>
              <option value="failed">失败</option>
              <option value="cancelled">已取消</option>
            </select>
          </label>
          <label className="lt-list-toolbar-field">
            类型
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
            >
              <option value="">全部</option>
              {Object.entries(JOB_TYPE_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="lt-list-toolbar-check">
            <input
              type="checkbox"
              checked={mineOnly}
              onChange={(e) => setMineOnly(e.target.checked)}
            />
            仅我发起的
          </label>
        </div>

        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock
            title="暂无后台任务"
            description="抽帧、入库、训练、推测等会显示在这里。"
          />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="个"
              onPrev={() => void reload(page - 1)}
              onNext={() => void reload(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th>类型</th>
                    <th>数据集</th>
                    <th>状态</th>
                    <th>进度</th>
                    <th>时长</th>
                    <th>入队时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((j) => {
                    const manage = j.can_manage === true
                    const canCancel =
                      manage &&
                      (j.status === 'pending' ||
                        j.status === 'paused' ||
                        (j.status === 'running' && !j.cancel_requested))
                    const canPause =
                      manage &&
                      j.status === 'running' &&
                      !j.cancel_requested &&
                      !j.pause_requested &&
                      PAUSABLE_JOB_TYPES.has(j.job_type)
                    const canResume =
                      manage && j.status === 'paused'
                    const canRetry =
                      manage &&
                      (j.status === 'failed' || j.status === 'cancelled')
                    const dsName = jobDatasetName(j)
                    return (
                      <tr key={j.id}>
                        <td style={{ fontWeight: 600, maxWidth: 220 }}>
                          <div title={jobDisplayName(j)}>{jobDisplayName(j)}</div>
                        </td>
                        <td style={{ fontSize: '0.9rem' }} title={j.job_type}>
                          {typeLabel(j.job_type)}
                        </td>
                        <td
                          style={{ fontSize: '0.9rem', maxWidth: 160 }}
                          title={dsName || undefined}
                        >
                          {j.job_type === 'assist_batch' ? dsName || '—' : '—'}
                        </td>
                        <td>
                          {statusLabel(j.status)}
                          {j.pause_requested && j.status === 'running' ? (
                            <div className="lt-muted" style={{ fontSize: '0.8rem' }}>
                              暂停中…
                            </div>
                          ) : null}
                          {j.error_message ? (
                            <div
                              className="lt-muted"
                              style={{ fontSize: '0.8rem', maxWidth: 220 }}
                              title={j.error_message}
                            >
                              {j.error_message.slice(0, 80)}
                              {j.error_message.length > 80 ? '…' : ''}
                            </div>
                          ) : null}
                        </td>
                        <td>{progressText(j)}</td>
                        <td>{formatDuration(j, nowMs)}</td>
                        <td>{formatWhen(j.created_at)}</td>
                        <td>
                          <div className="lt-table-actions">
                            <button
                              type="button"
                              className="lt-btn lt-btn-ghost"
                              disabled={is(`detail:${j.id}`)}
                              onClick={() => openDetail(j)}
                            >
                              {is(`detail:${j.id}`) ? '加载…' : '详情'}
                            </button>
                            {canPause ? (
                              <button
                                type="button"
                                className="lt-btn lt-btn-ghost"
                                disabled={is(`pause:${j.id}`)}
                                title="当前项结束后暂停；可稍后手动恢复剩余项"
                                onClick={() => onPause(j)}
                              >
                                {is(`pause:${j.id}`) ? '处理中…' : '暂停'}
                              </button>
                            ) : null}
                            {canResume ? (
                              <button
                                type="button"
                                className="lt-btn lt-btn-ghost"
                                disabled={is(`resume:${j.id}`)}
                                title="继续跑剩余未完成项（不会自动恢复）"
                                onClick={() => onResume(j)}
                              >
                                {is(`resume:${j.id}`) ? '处理中…' : '恢复'}
                              </button>
                            ) : null}
                            {canCancel ? (
                              <button
                                type="button"
                                className="lt-btn lt-btn-ghost"
                                disabled={is(`cancel:${j.id}`)}
                                title="结束任务，不可再恢复"
                                onClick={() => onCancel(j)}
                              >
                                {is(`cancel:${j.id}`) ? '处理中…' : '取消'}
                              </button>
                            ) : null}
                            {canRetry ? (
                              <button
                                type="button"
                                className="lt-btn lt-btn-ghost"
                                disabled={is(`retry:${j.id}`)}
                                onClick={() => onRetry(j)}
                              >
                                {is(`retry:${j.id}`) ? '处理中…' : '重试'}
                              </button>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <JobDetailModal
        open={detailOpen}
        job={detail}
        loading={detail != null && is(`detail:${detail.id}`)}
        onClose={() => {
          setDetailOpen(false)
          setDetail(null)
        }}
      />
    </div>
  )
}

export function JobsPage() {
  return (
    <RequireProject>
      <JobsInner />
    </RequireProject>
  )
}
