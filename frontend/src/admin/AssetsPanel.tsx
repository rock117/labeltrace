import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { appConfirm } from '../store/dialogStore'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

type AdminAsset = {
  id: string
  filename: string
  media_kind: string
  project_id: string
  project_name?: string | null
  library_id: string | null
  is_deleted: number
  created_at: string | null
}

type Page = {
  items: AdminAsset[]
  total: number
  limit: number
  offset: number
}

const PAGE = 40

export function AssetsPanel() {
  const { is, run } = useActionPending()
  const [q, setQ] = useState('')
  const [kind, setKind] = useState('')
  const [deleted, setDeleted] = useState(0)
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AdminAsset[]>([])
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
        if (q.trim()) qs.set('q', q.trim())
        if (kind) qs.set('media_kind', kind)
        const data = await api<Page>(`/v1/admin/assets?${qs}`)
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (err) {
        logError('admin_assets_failed', err)
        appToast.error(formatError(err))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [deleted, kind, q],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  async function act(
    kindAct: 'soft-delete' | 'restore' | 'hard-delete',
    assetId: string,
  ) {
    if (kindAct === 'hard-delete') {
      const ok = await appConfirm({
        title: '物理删除素材',
        description:
          '将尝试从数据库删除。若仍有数据集成员或版本引用会拒绝。对象存储尽力删除。',
        confirmLabel: '物理删除',
        danger: true,
      })
      if (!ok) return
    }
    await run(`${kindAct}:${assetId}`, async () => {
      try {
        await api(`/v1/admin/assets/${kindAct}`, {
          method: 'POST',
          body: JSON.stringify({ assetId }),
        })
        appToast.success(
          kindAct === 'restore'
            ? '已恢复'
            : kindAct === 'soft-delete'
              ? '已软删除'
              : '已物理删除',
        )
        await reload(page, true)
      } catch (err) {
        logError('admin_asset_action_failed', err, { kindAct, assetId })
        appToast.error(formatError(err))
      }
    })
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>素材管理</h1>
          <p>跨项目检索素材，软删除、恢复或物理删除。</p>
        </div>
      </div>
      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div
          style={{
            display: 'flex',
            gap: 12,
            flexWrap: 'wrap',
            marginBottom: 12,
          }}
        >
          <label>
            文件名
            <input
              className="lt-input"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              style={{ marginLeft: 6, width: 160 }}
            />
          </label>
          <label>
            类型
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              style={{ marginLeft: 6 }}
            >
              <option value="">全部</option>
              <option value="image">image</option>
              <option value="video">video</option>
              <option value="frame">frame</option>
            </select>
          </label>
          <label>
            状态
            <select
              value={String(deleted)}
              onChange={(e) => setDeleted(Number(e.target.value))}
              style={{ marginLeft: 6 }}
            >
              <option value="0">未删除</option>
              <option value="1">已软删除</option>
            </select>
          </label>
        </div>
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock title="没有素材" description="调整筛选条件后再试。" />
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
                    <th>文件名</th>
                    <th>类型</th>
                    <th>项目</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => (
                    <tr key={row.id}>
                      <td style={{ maxWidth: 280, wordBreak: 'break-all' }}>
                        {row.filename}
                      </td>
                      <td>{row.media_kind}</td>
                      <td
                        style={{ fontSize: '0.85rem', maxWidth: 160 }}
                        title={row.project_id}
                      >
                        {row.project_name || '（项目已删）'}
                      </td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        {row.is_deleted === 1 ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`restore:${row.id}`)}
                            onClick={() => void act('restore', row.id)}
                          >
                            {is(`restore:${row.id}`) ? '处理中…' : '恢复'}
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`soft-delete:${row.id}`)}
                            onClick={() => void act('soft-delete', row.id)}
                          >
                            {is(`soft-delete:${row.id}`)
                              ? '处理中…'
                              : '软删除'}
                          </button>
                        )}
                        <button
                          type="button"
                          className="lt-btn lt-btn-ghost"
                          disabled={is(`hard-delete:${row.id}`)}
                          onClick={() => void act('hard-delete', row.id)}
                        >
                          {is(`hard-delete:${row.id}`)
                            ? '处理中…'
                            : '物理删除'}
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
