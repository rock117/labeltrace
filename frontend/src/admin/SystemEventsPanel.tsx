import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appConfirm } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

const PAGE = 40

type SystemEvent = {
  id: string
  occurred_at: string
  kind: string
  level: string
  actor_user_id: string | null
  actor_username: string | null
  project_id: string | null
  project_name: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  outcome: string | null
  request_id: string | null
  job_id: string | null
  http_method: string | null
  http_path: string | null
  http_status: number | null
  summary: string
  detail: Record<string, unknown> | null
}

type SystemEventsPage = {
  items: SystemEvent[]
  total: number
  limit: number
  offset: number
}

function formatWhen(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString()
}

function kindLabel(kind: string): string {
  if (kind === 'audit') return '操作'
  if (kind === 'error') return '错误'
  return kind
}

type Filters = {
  kind: string
  action: string
  actor: string
  project: string
  requestId: string
  q: string
}

const EMPTY_FILTERS: Filters = {
  kind: '',
  action: '',
  actor: '',
  project: '',
  requestId: '',
  q: '',
}

export function SystemEventsPanel() {
  const { is, run } = useActionPending()
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<SystemEvent[]>([])
  const [loading, setLoading] = useState(true)
  /** 表单草稿：改筛选不立刻请求 */
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS)
  /** 已提交的查询条件：点「搜索」或翻页时使用 */
  const [query, setQuery] = useState<Filters>(EMPTY_FILTERS)
  const queryRef = useRef(query)
  queryRef.current = query
  const [detail, setDetail] = useState<SystemEvent | null>(null)
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [purgeBefore, setPurgeBefore] = useState('')

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex = 0, quiet = false, filters?: Filters) => {
      const f = filters ?? queryRef.current
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (f.kind) qs.set('kind', f.kind)
        if (f.action.trim()) qs.set('action', f.action.trim())
        if (f.actor.trim()) qs.set('actor', f.actor.trim())
        if (f.project.trim()) qs.set('project', f.project.trim())
        if (f.requestId.trim()) qs.set('request_id', f.requestId.trim())
        if (f.q.trim()) qs.set('q', f.q.trim())
        const data = await api<SystemEventsPage>(
          `/v1/admin/system-events?${qs}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
        setSelected(new Set())
      } catch (e) {
        logError('admin_system_events_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  const onSearch = async () => {
    setQuery(draft)
    await reload(0, false, draft)
  }

  const onFilterKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      void run('search', onSearch)
    }
  }

  const toggleOne = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const togglePage = () => {
    const ids = items.map((x) => x.id)
    const allOn = ids.length > 0 && ids.every((id) => selected.has(id))
    setSelected((prev) => {
      const next = new Set(prev)
      if (allOn) {
        for (const id of ids) next.delete(id)
      } else {
        for (const id of ids) next.add(id)
      }
      return next
    })
  }

  const hardDeleteOne = (ev: SystemEvent) => {
    void run(`del:${ev.id}`, async () => {
      const ok = await appConfirm({
        title: '物理删除系统事件',
        description: `将永久删除：「${ev.summary}」。不可恢复。`,
        confirmLabel: '物理删除',
        danger: true,
      })
      if (!ok) return
      try {
        await api(`/v1/admin/system-events/${ev.id}`, { method: 'DELETE' })
        appToast.success('已物理删除')
        if (detail?.id === ev.id) setDetail(null)
        await reload(page, true)
      } catch (e) {
        logError('admin_system_event_delete_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const hardDeleteSelected = () => {
    const ids = [...selected]
    if (ids.length === 0) return
    void run('del:selected', async () => {
      const ok = await appConfirm({
        title: '物理删除所选',
        description: `将永久删除已选 ${ids.length} 条系统事件。不可恢复。`,
        confirmLabel: '物理删除',
        danger: true,
      })
      if (!ok) return
      try {
        const res = await api<{ deleted: number }>(
          '/v1/admin/system-events/hard-delete',
          {
            method: 'POST',
            body: JSON.stringify({ ids }),
          },
        )
        appToast.success(`已物理删除 ${res.deleted} 条`)
        setDetail(null)
        await reload(page, true)
      } catch (e) {
        logError('admin_system_events_bulk_delete_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const hardDeleteBefore = () => {
    if (!purgeBefore.trim()) {
      appToast.error('请先选择截止日期')
      return
    }
    const beforeIso = new Date(purgeBefore).toISOString()
    void run('del:before', async () => {
      const kindHint = query.kind
        ? query.kind === 'audit'
          ? '仅操作'
          : '仅错误'
        : '全部类型'
      const ok = await appConfirm({
        title: '按时间清理',
        description: `永久删除发生早于 ${new Date(purgeBefore).toLocaleString()} 的事件（${kindHint}）。不可恢复。`,
        confirmLabel: '物理删除',
        danger: true,
      })
      if (!ok) return
      try {
        const body: { before: string; kind?: string } = { before: beforeIso }
        if (query.kind === 'audit' || query.kind === 'error') {
          body.kind = query.kind
        }
        const res = await api<{ deleted: number }>(
          '/v1/admin/system-events/hard-delete',
          {
            method: 'POST',
            body: JSON.stringify(body),
          },
        )
        appToast.success(`已物理删除 ${res.deleted} 条`)
        setDetail(null)
        await reload(0, true)
      } catch (e) {
        logError('admin_system_events_purge_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const pageAllSelected =
    items.length > 0 && items.every((x) => selected.has(x.id))

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>系统日志</h1>
          <p>
            操作审计与关键错误。可按用户、项目、action、request_id
            筛选；支持单条/所选/按时间硬删除。
          </p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.65rem',
            alignItems: 'center',
            marginBottom: '0.75rem',
          }}
        >
          <label>
            类型{' '}
            <select
              value={draft.kind}
              onChange={(e) =>
                setDraft((d) => ({ ...d, kind: e.target.value }))
              }
            >
              <option value="">全部</option>
              <option value="audit">操作</option>
              <option value="error">错误</option>
            </select>
          </label>
          <label>
            关键词{' '}
            <input
              className="lt-input"
              value={draft.q}
              onChange={(e) => setDraft((d) => ({ ...d, q: e.target.value }))}
              onKeyDown={onFilterKeyDown}
              placeholder="summary / action"
              style={{ width: 160, marginLeft: 4 }}
            />
          </label>
          <label>
            action{' '}
            <input
              className="lt-input"
              value={draft.action}
              onChange={(e) =>
                setDraft((d) => ({ ...d, action: e.target.value }))
              }
              onKeyDown={onFilterKeyDown}
              placeholder="dataset.create"
              style={{ width: 140, marginLeft: 4 }}
            />
          </label>
          <label>
            用户{' '}
            <input
              className="lt-input"
              value={draft.actor}
              onChange={(e) =>
                setDraft((d) => ({ ...d, actor: e.target.value }))
              }
              onKeyDown={onFilterKeyDown}
              placeholder="用户名"
              style={{ width: 120, marginLeft: 4 }}
            />
          </label>
          <label>
            项目名称{' '}
            <input
              className="lt-input"
              value={draft.project}
              onChange={(e) =>
                setDraft((d) => ({ ...d, project: e.target.value }))
              }
              onKeyDown={onFilterKeyDown}
              placeholder="模糊匹配"
              style={{ width: 160, marginLeft: 4 }}
            />
          </label>
          <label>
            request_id{' '}
            <input
              className="lt-input"
              value={draft.requestId}
              onChange={(e) =>
                setDraft((d) => ({ ...d, requestId: e.target.value }))
              }
              onKeyDown={onFilterKeyDown}
              style={{ width: 180, marginLeft: 4 }}
            />
          </label>
          <button
            type="button"
            className="lt-btn"
            disabled={is('search')}
            onClick={() => void run('search', onSearch)}
          >
            {is('search') ? '搜索中…' : '搜索'}
          </button>
        </div>

        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.65rem',
            alignItems: 'center',
            marginBottom: '0.75rem',
          }}
        >
          <button
            type="button"
            className="lt-btn lt-btn-ghost"
            disabled={selected.size === 0 || is('del:selected')}
            onClick={hardDeleteSelected}
          >
            {is('del:selected')
              ? '删除中…'
              : `物理删除所选${selected.size ? `（${selected.size}）` : ''}`}
          </button>
          <label>
            早于{' '}
            <input
              className="lt-input"
              type="datetime-local"
              value={purgeBefore}
              onChange={(e) => setPurgeBefore(e.target.value)}
              style={{ marginLeft: 4 }}
            />
          </label>
          <button
            type="button"
            className="lt-btn lt-btn-ghost"
            disabled={!purgeBefore || is('del:before')}
            onClick={hardDeleteBefore}
          >
            {is('del:before') ? '清理中…' : '按时间清理'}
          </button>
          <span className="lt-muted" style={{ fontSize: '0.85rem' }}>
            按时间清理沿用最近一次「搜索」的类型（未搜则全部）
          </span>
        </div>

        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock title="暂无系统事件" description="调整筛选后再试。" />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="条"
              onPrev={() => void reload(page - 1)}
              onNext={() => void reload(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th style={{ width: 36 }}>
                      <input
                        type="checkbox"
                        checked={pageAllSelected}
                        onChange={togglePage}
                        aria-label="本页全选"
                      />
                    </th>
                    <th>时间</th>
                    <th>类型</th>
                    <th>摘要</th>
                    <th>用户</th>
                    <th>项目</th>
                    <th>request_id</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((ev) => (
                    <tr key={ev.id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={selected.has(ev.id)}
                          onChange={() => toggleOne(ev.id)}
                          aria-label={`选择 ${ev.summary}`}
                        />
                      </td>
                      <td style={{ whiteSpace: 'nowrap', fontSize: '0.85rem' }}>
                        {formatWhen(ev.occurred_at)}
                      </td>
                      <td>
                        <span
                          title={ev.action}
                          style={{
                            fontWeight: 600,
                            color:
                              ev.kind === 'error'
                                ? 'var(--lt-danger, #c44)'
                                : undefined,
                          }}
                        >
                          {kindLabel(ev.kind)}
                        </span>
                        <div
                          className="lt-muted"
                          style={{ fontSize: '0.75rem' }}
                        >
                          {ev.action}
                        </div>
                      </td>
                      <td style={{ maxWidth: 320 }} title={ev.summary}>
                        {ev.summary}
                      </td>
                      <td
                        style={{ fontSize: '0.85rem', maxWidth: 120 }}
                        title={ev.actor_user_id || undefined}
                      >
                        {ev.actor_username ||
                          (ev.actor_user_id ? '（用户）' : '—')}
                      </td>
                      <td
                        style={{ fontSize: '0.85rem', maxWidth: 140 }}
                        title={ev.project_id || undefined}
                      >
                        {ev.project_name ||
                          (ev.project_id ? '（项目）' : '—')}
                      </td>
                      <td
                        style={{
                          fontSize: '0.75rem',
                          maxWidth: 120,
                          fontFamily: 'monospace',
                        }}
                        title={ev.request_id || undefined}
                      >
                        {ev.request_id
                          ? `${ev.request_id.slice(0, 8)}…`
                          : '—'}
                      </td>
                      <td>
                        <div
                          style={{
                            display: 'flex',
                            gap: '0.35rem',
                            flexWrap: 'wrap',
                          }}
                        >
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            onClick={() => setDetail(ev)}
                          >
                            详情
                          </button>
                          {ev.job_id ? (
                            <Link
                              className="lt-btn lt-btn-ghost"
                              to="/admin/jobs"
                              title={ev.job_id}
                            >
                              后台任务
                            </Link>
                          ) : null}
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`del:${ev.id}`)}
                            onClick={() => hardDeleteOne(ev)}
                          >
                            {is(`del:${ev.id}`) ? '删除中…' : '物理删除'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {detail ? (
        <div
          className="lt-modal-backdrop"
          role="presentation"
          onClick={() => setDetail(null)}
        >
          <div
            className="lt-modal"
            role="dialog"
            aria-label="系统事件详情"
            onClick={(e) => e.stopPropagation()}
            style={{ maxWidth: 640, width: '92vw' }}
          >
            <header
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: '0.5rem',
                marginBottom: '0.75rem',
              }}
            >
              <strong>
                {kindLabel(detail.kind)} · {detail.action}
              </strong>
              <div style={{ display: 'flex', gap: '0.35rem' }}>
                <button
                  type="button"
                  className="lt-btn lt-btn-ghost"
                  disabled={is(`del:${detail.id}`)}
                  onClick={() => hardDeleteOne(detail)}
                >
                  {is(`del:${detail.id}`) ? '删除中…' : '物理删除'}
                </button>
                <button
                  type="button"
                  className="lt-btn lt-btn-ghost"
                  onClick={() => setDetail(null)}
                >
                  关闭
                </button>
              </div>
            </header>
            <p style={{ marginTop: 0 }}>{detail.summary}</p>
            <dl
              style={{
                display: 'grid',
                gridTemplateColumns: '7rem 1fr',
                gap: '0.35rem 0.75rem',
                fontSize: '0.9rem',
              }}
            >
              <dt className="lt-muted">时间</dt>
              <dd style={{ margin: 0 }}>{formatWhen(detail.occurred_at)}</dd>
              <dt className="lt-muted">用户</dt>
              <dd style={{ margin: 0 }}>
                {detail.actor_username || detail.actor_user_id || '—'}
              </dd>
              <dt className="lt-muted">项目</dt>
              <dd style={{ margin: 0 }}>
                {detail.project_name || detail.project_id || '—'}
              </dd>
              <dt className="lt-muted">资源</dt>
              <dd style={{ margin: 0 }}>
                {detail.resource_type || '—'}
                {detail.resource_id ? ` / ${detail.resource_id}` : ''}
              </dd>
              <dt className="lt-muted">request_id</dt>
              <dd style={{ margin: 0, fontFamily: 'monospace' }}>
                {detail.request_id || '—'}
              </dd>
              <dt className="lt-muted">job_id</dt>
              <dd style={{ margin: 0, fontFamily: 'monospace' }}>
                {detail.job_id || '—'}
              </dd>
              {detail.http_status != null ? (
                <>
                  <dt className="lt-muted">HTTP</dt>
                  <dd style={{ margin: 0 }}>
                    {detail.http_method} {detail.http_path} →{' '}
                    {detail.http_status}
                  </dd>
                </>
              ) : null}
            </dl>
            {detail.detail && Object.keys(detail.detail).length > 0 ? (
              <pre
                style={{
                  marginTop: '0.85rem',
                  padding: '0.75rem',
                  background: 'var(--lt-bg)',
                  border: '1px solid var(--lt-border)',
                  borderRadius: 6,
                  fontSize: '0.8rem',
                  overflow: 'auto',
                  maxHeight: '40vh',
                }}
              >
                {JSON.stringify(detail.detail, null, 2)}
              </pre>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  )
}
