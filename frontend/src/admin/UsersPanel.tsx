import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { appConfirm } from '../store/dialogStore'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

type Settings = { registration_requires_approval: boolean }
type AdminUser = {
  id: string
  username: string
  approval_status: string
  is_platform_admin: boolean
  is_disabled: boolean
  is_deleted: number
  created_at: string
}
type UserPage = {
  items: AdminUser[]
  total: number
  limit: number
  offset: number
}

const PAGE = 40
const FILTERS = [
  { value: '', label: '全部审核' },
  { value: 'pending', label: '待审核' },
  { value: 'approved', label: '已通过' },
  { value: 'rejected', label: '未通过' },
] as const

function statusLabel(status: string): string {
  return FILTERS.find((item) => item.value === status)?.label ?? status
}

export function UsersPanel() {
  const me = useAppStore((s) => s.user)
  const { is, run } = useActionPending()
  const [requires, setRequires] = useState<boolean | null>(null)
  const [status, setStatus] = useState<string>('pending')
  const [deleted, setDeleted] = useState(0)
  const [disabledOnly, setDisabledOnly] = useState<'' | '0' | '1'>('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex: number, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
          is_deleted: String(deleted),
        })
        if (status) qs.set('approval_status', status)
        if (disabledOnly === '0') qs.set('is_disabled', 'false')
        if (disabledOnly === '1') qs.set('is_disabled', 'true')
        if (q.trim()) qs.set('q', q.trim())
        const data = await api<UserPage>(`/v1/admin/users?${qs}`)
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (err) {
        logError('admin_users_failed', err)
        appToast.error(formatError(err))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [deleted, disabledOnly, q, status],
  )

  useEffect(() => {
    let cancelled = false
    void api<Settings>('/v1/admin/settings')
      .then((row) => {
        if (!cancelled) setRequires(row.registration_requires_approval)
      })
      .catch((err) => {
        logError('admin_settings_failed', err)
        appToast.error(formatError(err))
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    void reload(0)
  }, [reload])

  async function toggleRequires(next: boolean) {
    const previous = requires
    setRequires(next)
    await run('approval-setting', async () => {
      try {
        const row = await api<Settings>('/v1/admin/settings', {
          method: 'PUT',
          body: JSON.stringify({ registration_requires_approval: next }),
        })
        setRequires(row.registration_requires_approval)
        appToast.success(
          row.registration_requires_approval
            ? '新注册需要审核'
            : '新注册可直接使用',
        )
      } catch (err) {
        setRequires(previous)
        logError('admin_settings_save_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function act(
    userId: string,
    kind: 'approve' | 'reject' | 'disable' | 'enable' | 'soft-delete' | 'restore',
  ) {
    if (kind === 'soft-delete') {
      const ok = await appConfirm({
        title: '软删除用户',
        description: '软删后无法登录；可稍后恢复。',
        confirmLabel: '软删除',
        danger: true,
      })
      if (!ok) return
    }
    await run(`${kind}:${userId}`, async () => {
      try {
        await api(`/v1/admin/users/${userId}/${kind}`, { method: 'POST' })
        const tip: Record<string, string> = {
          approve: '已通过',
          reject: '已拒绝',
          disable: '已禁用',
          enable: '已启用',
          'soft-delete': '已软删除',
          restore: '已恢复',
        }
        appToast.success(tip[kind] || '完成')
        await reload(page, true)
      } catch (err) {
        logError('admin_user_action_failed', err, { userId, kind })
        appToast.error(formatError(err))
      }
    })
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>用户管理</h1>
          <p>审核、禁用/启用、软删除与恢复。不能操作自己的账号。</p>
        </div>
      </div>
      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <label
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            marginBottom: 12,
          }}
        >
          <input
            type="checkbox"
            checked={requires === true}
            disabled={requires === null || is('approval-setting')}
            onChange={(e) => void toggleRequires(e.target.checked)}
          />
          <span>
            {is('approval-setting')
              ? '保存中…'
              : '新用户注册后需要管理员审核才能使用'}
          </span>
        </label>
        <div
          style={{
            display: 'flex',
            gap: 12,
            flexWrap: 'wrap',
            marginBottom: 12,
            alignItems: 'center',
          }}
        >
          <label>
            审核
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              style={{ marginLeft: 6 }}
            >
              {FILTERS.map((item) => (
                <option key={item.value || 'all'} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            软删
            <select
              value={String(deleted)}
              onChange={(e) => setDeleted(Number(e.target.value))}
              style={{ marginLeft: 6 }}
            >
              <option value="0">未删除</option>
              <option value="1">已软删除</option>
            </select>
          </label>
          <label>
            禁用
            <select
              value={disabledOnly}
              onChange={(e) =>
                setDisabledOnly(e.target.value as '' | '0' | '1')
              }
              style={{ marginLeft: 6 }}
            >
              <option value="">全部</option>
              <option value="0">未禁用</option>
              <option value="1">已禁用</option>
            </select>
          </label>
          <label>
            用户名
            <input
              className="lt-input"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              style={{ marginLeft: 6, width: 120 }}
            />
          </label>
        </div>
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock title="没有用户" description="调整筛选条件后再试。" />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="人"
              onPrev={() => void reload(page - 1)}
              onNext={() => void reload(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>用户名</th>
                    <th>状态</th>
                    <th>注册时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => {
                    const self = me?.id === row.id
                    const soft = row.is_deleted === 1
                    return (
                      <tr key={row.id}>
                        <td>
                          {row.username}
                          {row.is_platform_admin ? '（超管）' : ''}
                        </td>
                        <td>
                          {statusLabel(row.approval_status)}
                          {row.is_disabled ? ' · 禁用' : ''}
                          {soft ? ' · 已软删' : ''}
                        </td>
                        <td style={{ fontSize: 12 }}>
                          {row.created_at.replace('T', ' ').slice(0, 19)}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {soft ? (
                            <button
                              type="button"
                              className="lt-btn lt-btn-ghost"
                              disabled={is(`restore:${row.id}`)}
                              onClick={() => void act(row.id, 'restore')}
                            >
                              {is(`restore:${row.id}`) ? '处理中…' : '恢复'}
                            </button>
                          ) : (
                            <>
                              {row.approval_status !== 'approved' ? (
                                <button
                                  type="button"
                                  className="lt-btn lt-btn-ghost"
                                  disabled={is(`approve:${row.id}`)}
                                  onClick={() => void act(row.id, 'approve')}
                                >
                                  {is(`approve:${row.id}`) ? '处理中…' : '通过'}
                                </button>
                              ) : null}
                              {!self &&
                              !row.is_platform_admin &&
                              row.approval_status !== 'rejected' ? (
                                <button
                                  type="button"
                                  className="lt-btn lt-btn-ghost"
                                  disabled={is(`reject:${row.id}`)}
                                  onClick={() => void act(row.id, 'reject')}
                                >
                                  {is(`reject:${row.id}`) ? '处理中…' : '拒绝'}
                                </button>
                              ) : null}
                              {!self ? (
                                row.is_disabled ? (
                                  <button
                                    type="button"
                                    className="lt-btn lt-btn-ghost"
                                    disabled={is(`enable:${row.id}`)}
                                    onClick={() => void act(row.id, 'enable')}
                                  >
                                    {is(`enable:${row.id}`)
                                      ? '处理中…'
                                      : '启用'}
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    className="lt-btn lt-btn-ghost"
                                    disabled={is(`disable:${row.id}`)}
                                    onClick={() => void act(row.id, 'disable')}
                                  >
                                    {is(`disable:${row.id}`)
                                      ? '处理中…'
                                      : '禁用'}
                                  </button>
                                )
                              ) : null}
                              {!self ? (
                                <button
                                  type="button"
                                  className="lt-btn lt-btn-ghost"
                                  disabled={is(`soft-delete:${row.id}`)}
                                  onClick={() =>
                                    void act(row.id, 'soft-delete')
                                  }
                                >
                                  {is(`soft-delete:${row.id}`)
                                    ? '处理中…'
                                    : '软删除'}
                                </button>
                              ) : null}
                            </>
                          )}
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
    </div>
  )
}
