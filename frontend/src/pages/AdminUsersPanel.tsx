import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

type Settings = { registration_requires_approval: boolean }
type AdminUser = {
  id: string
  username: string
  approval_status: string
  is_platform_admin: boolean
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
  { value: 'pending', label: '待审核' },
  { value: 'approved', label: '已通过' },
  { value: 'rejected', label: '未通过' },
] as const

function statusLabel(status: string): string {
  return FILTERS.find((item) => item.value === status)?.label ?? status
}

export function AdminUsersPanel() {
  const me = useAppStore((s) => s.user)
  const { is, run } = useActionPending()
  const [requires, setRequires] = useState<boolean | null>(null)
  const [status, setStatus] = useState<(typeof FILTERS)[number]['value']>('pending')
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex: number, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const data = await api<UserPage>(
          `/v1/admin/users?approval_status=${status}&limit=${PAGE}&offset=${pageIndex * PAGE}`,
        )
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
    [status],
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
        appToast.success(row.registration_requires_approval ? '新注册需要审核' : '新注册可直接使用')
      } catch (err) {
        setRequires(previous)
        logError('admin_settings_save_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function decide(userId: string, kind: 'approve' | 'reject') {
    await run(`${kind}:${userId}`, async () => {
      try {
        await api(`/v1/admin/users/${userId}/${kind}`, { method: 'POST' })
        appToast.success(kind === 'approve' ? '已通过' : '已拒绝')
        await reload(page, true)
      } catch (err) {
        logError('admin_user_decision_failed', err, { userId, kind })
        appToast.error(formatError(err))
      }
    })
  }

  return (
    <section className="lt-panel" style={{ padding: '0.85rem', marginBottom: '1rem' }}>
      <h2 style={{ margin: '0 0 0.75rem', fontSize: '1.05rem' }}>用户管理</h2>
      <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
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
      <p style={{ margin: '0 0 12px', fontSize: 13, color: 'var(--lt-fg-muted)' }}>
        {requires === null
          ? '正在读取审核开关…'
          : requires
            ? '已打开：新注册账号为待审核，通过后才能登录。已有账号不受影响。'
            : '已关闭：注册成功即可登录。此前待审核的账号仍须通过。'}
      </p>
      <label>
        状态
        <select
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as (typeof FILTERS)[number]['value'])
            setPage(0)
          }}
          style={{ marginLeft: 8 }}
        >
          {FILTERS.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      {loading && total === 0 ? (
        <LoadingBlock />
      ) : total === 0 ? (
        <StateBlock title="没有用户" description={`当前筛选「${statusLabel(status)}」下没有账号。`} />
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
                  const canReject = !self && !row.is_platform_admin && row.approval_status !== 'rejected'
                  const canApprove = row.approval_status !== 'approved'
                  return (
                    <tr key={row.id}>
                      <td>
                        {row.username}
                        {row.is_platform_admin ? '（超管）' : ''}
                      </td>
                      <td>{statusLabel(row.approval_status)}</td>
                      <td style={{ fontSize: 12 }}>{row.created_at.replace('T', ' ').slice(0, 19)}</td>
                      <td>
                        {canApprove ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`approve:${row.id}`)}
                            onClick={() => void decide(row.id, 'approve')}
                          >
                            {is(`approve:${row.id}`) ? '处理中…' : '通过'}
                          </button>
                        ) : null}
                        {canReject ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`reject:${row.id}`)}
                            onClick={() => void decide(row.id, 'reject')}
                          >
                            {is(`reject:${row.id}`) ? '处理中…' : '拒绝'}
                          </button>
                        ) : null}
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
  )
}
