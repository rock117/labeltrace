import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'

type NotificationItem = {
  id: string
  kind: string
  title: string
  body: string | null
  ref: Record<string, unknown>
  read_at: string | null
  created_at: string
}

type Page = {
  items: NotificationItem[]
  total: number
  limit: number
  offset: number
}

function formatWhen(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

export function NotificationBell() {
  const pp = useProjectPath()
  const { is, run } = useActionPending()
  const [open, setOpen] = useState(false)
  const [unread, setUnread] = useState(0)
  const [items, setItems] = useState<NotificationItem[]>([])
  const rootRef = useRef<HTMLDivElement>(null)

  const refreshCount = useCallback(async () => {
    try {
      const data = await api<{ count: number }>(
        '/v1/me/notifications/unread-count',
      )
      setUnread(data.count)
    } catch (e) {
      logError('notifications_unread_failed', e)
    }
  }, [])

  const refreshList = useCallback(async () => {
    try {
      const data = await api<Page>(
        '/v1/me/notifications?limit=20&offset=0',
      )
      setItems(data.items)
    } catch (e) {
      logError('notifications_list_failed', e)
      appToast.error(formatError(e))
    }
  }, [])

  useEffect(() => {
    void refreshCount()
    const t = window.setInterval(() => void refreshCount(), 20000)
    return () => window.clearInterval(t)
  }, [refreshCount])

  useEffect(() => {
    if (!open) return
    void refreshList()
  }, [open, refreshList])

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  const markRead = (id: string) => {
    void run(`read:${id}`, async () => {
      try {
        await api(`/v1/me/notifications/${id}/read`, { method: 'POST' })
        setItems((prev) =>
          prev.map((n) =>
            n.id === id
              ? { ...n, read_at: n.read_at || new Date().toISOString() }
              : n,
          ),
        )
        await refreshCount()
      } catch (e) {
        logError('notification_read_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const markAll = () => {
    void run('read-all', async () => {
      try {
        await api('/v1/me/notifications/read-all', { method: 'POST' })
        setItems((prev) =>
          prev.map((n) => ({
            ...n,
            read_at: n.read_at || new Date().toISOString(),
          })),
        )
        setUnread(0)
      } catch (e) {
        logError('notifications_read_all_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const badge = unread > 99 ? '99+' : unread > 0 ? String(unread) : null

  return (
    <div className="lt-notify" ref={rootRef}>
      <button
        type="button"
        className="lt-topbar-icon-btn lt-notify-btn"
        aria-label={badge ? `消息，${unread} 条未读` : '消息'}
        aria-expanded={open}
        title="消息"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="lt-notify-icon" aria-hidden>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
            <path
              d="M12 22a2.2 2.2 0 0 0 2.2-2.2H9.8A2.2 2.2 0 0 0 12 22Zm7-5.5V11a7 7 0 1 0-14 0v5.5L3 18.5V20h18v-1.5l-2-2Z"
              fill="currentColor"
            />
          </svg>
        </span>
        {badge ? <span className="lt-notify-badge">{badge}</span> : null}
      </button>
      {open ? (
        <div className="lt-notify-panel" role="dialog" aria-label="消息列表">
          <div className="lt-notify-panel-head">
            <strong>消息</strong>
            <button
              type="button"
              className="lt-btn lt-btn-ghost"
              disabled={is('read-all') || unread === 0}
              onClick={markAll}
            >
              {is('read-all') ? '处理中…' : '全部已读'}
            </button>
          </div>
          {items.length === 0 ? (
            <div className="lt-notify-empty">暂无消息</div>
          ) : (
            <ul className="lt-notify-list">
              {items.map((n) => {
                const projectId =
                  typeof n.ref.project_id === 'string' ? n.ref.project_id : null
                const unreadRow = !n.read_at
                return (
                  <li
                    key={n.id}
                    className={
                      unreadRow ? 'lt-notify-item unread' : 'lt-notify-item'
                    }
                  >
                    <div className="lt-notify-item-title">{n.title}</div>
                    {n.body ? (
                      <div className="lt-notify-item-body">{n.body}</div>
                    ) : null}
                    <div className="lt-notify-item-meta">
                      <span>{formatWhen(n.created_at)}</span>
                      <span className="lt-notify-item-actions">
                        {projectId ? (
                          <Link
                            to={pp("/jobs")}
                            onClick={() => setOpen(false)}
                            className="lt-btn lt-btn-ghost"
                          >
                            任务
                          </Link>
                        ) : null}
                        {unreadRow ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`read:${n.id}`)}
                            onClick={() => markRead(n.id)}
                          >
                            {is(`read:${n.id}`) ? '…' : '已读'}
                          </button>
                        ) : null}
                      </span>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  )
}
