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
import { AdminUsersPanel } from './AdminUsersPanel'
import { AdminAssistModelsPanel } from './AdminAssistModelsPanel'

type AdminTable = { name: string; label: string }
type AdminRow = { pk: string; is_deleted?: number; [key: string]: unknown }
type RowsPage = {
  items: AdminRow[]
  total: number
  limit: number
  offset: number
}

const PAGE = 40

const SHOW = ['pk', 'name', 'filename', 'username', 'status', 'is_deleted', 'deleted_at']

function cell(row: AdminRow, key: string): string {
  const value = row[key]
  if (value == null || value === '') return '—'
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  return JSON.stringify(value)
}

export function AdminPage() {
  const user = useAppStore((s) => s.user)
  const { is, run } = useActionPending()
  const [tables, setTables] = useState<AdminTable[]>([])
  const [table, setTable] = useState('')
  const [deleted, setDeleted] = useState(0)
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AdminRow[]>([])
  const [loading, setLoading] = useState(true)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex: number, quiet = false) => {
      if (!table) return
      if (!quiet) setLoading(true)
      try {
        const data = await api<RowsPage>(
          `/v1/admin/rows?table=${encodeURIComponent(table)}&is_deleted=${deleted}&limit=${PAGE}&offset=${pageIndex * PAGE}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (err) {
        logError('admin_rows_failed', err)
        appToast.error(formatError(err))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [deleted, table],
  )

  useEffect(() => {
    if (!user?.is_platform_admin) return
    let cancelled = false
    void api<AdminTable[]>('/v1/admin/tables')
      .then((rows) => {
        if (cancelled) return
        setTables(rows)
        setTable((cur) => cur || rows[0]?.name || '')
      })
      .catch((err) => {
        logError('admin_tables_failed', err)
        appToast.error(formatError(err))
      })
    return () => {
      cancelled = true
    }
  }, [user?.is_platform_admin])

  useEffect(() => {
    if (!table || !user?.is_platform_admin) return
    void reload(0)
  }, [reload, table, user?.is_platform_admin])

  if (!user?.is_platform_admin) {
    return (
      <StateBlock
        title="无权访问后台"
        description="只有平台超管可以审核用户、软删除、恢复和物理删除。"
      />
    )
  }

  async function act(kind: 'soft-delete' | 'restore' | 'hard-delete', pk: string) {
    if (kind === 'hard-delete') {
      const ok = await appConfirm({
        title: '物理删除',
        description:
          '这一行会从数据库抹掉。若仍有其他行引用，会拒绝。文件只删对象存储，不删服务器源文件。',
        confirmLabel: '物理删除',
        danger: true,
      })
      if (!ok) return
    }
    await run(`${kind}:${pk}`, async () => {
      try {
        await api(`/v1/admin/rows/${kind}`, {
          method: 'POST',
          body: JSON.stringify({ table, pk }),
        })
        appToast.success(
          kind === 'restore' ? '已恢复' : kind === 'soft-delete' ? '已软删除' : '已物理删除',
        )
        await reload(page, true)
      } catch (err) {
        logError('admin_row_action_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>后台</h1>
          <p>审核新注册用户，或对每一张表软删除、恢复或物理删除。前台只显示未删除的行。</p>
        </div>
      </div>
      <AdminUsersPanel />
      <AdminAssistModelsPanel />
      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
          <label>
            表
            <select
              value={table}
              onChange={(e) => {
                setTable(e.target.value)
                setPage(0)
              }}
              style={{ marginLeft: 8 }}
            >
              {tables.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            状态
            <select
              value={String(deleted)}
              onChange={(e) => {
                setDeleted(Number(e.target.value))
                setPage(0)
              }}
              style={{ marginLeft: 8 }}
            >
              <option value="0">未删除</option>
              <option value="1">已软删除</option>
            </select>
          </label>
        </div>
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock title="没有行" description="换一张表，或切换未删除 / 已软删除。" />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="行"
              onPrev={() => void reload(page - 1)}
              onNext={() => void reload(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    {SHOW.map((key) => (
                      <th key={key}>{key}</th>
                    ))}
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => (
                    <tr key={row.pk}>
                      {SHOW.map((key) => (
                        <td key={key} style={{ fontSize: 12, maxWidth: 220 }}>
                          {cell(row, key)}
                        </td>
                      ))}
                      <td>
                        {row.is_deleted === 1 ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`restore:${row.pk}`)}
                            onClick={() => void act('restore', row.pk)}
                          >
                            {is(`restore:${row.pk}`) ? '处理中…' : '恢复'}
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`soft-delete:${row.pk}`)}
                            onClick={() => void act('soft-delete', row.pk)}
                          >
                            {is(`soft-delete:${row.pk}`) ? '处理中…' : '软删除'}
                          </button>
                        )}
                        <button
                          type="button"
                          className="lt-btn lt-btn-ghost"
                          disabled={is(`hard-delete:${row.pk}`)}
                          onClick={() => void act('hard-delete', row.pk)}
                        >
                          {is(`hard-delete:${row.pk}`) ? '处理中…' : '物理删除'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
