import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { appConfirm } from '../store/dialogStore'
import { ListPager } from '../components/ListPager'
import { LoadingBlock } from '../components/StateBlock'

type AssistModelRow = {
  id: string
  slug: string
  display_name: string
  kind: 'detect' | 'segment'
  weight_path: string
  weight_url: string | null
  enabled: boolean
  is_default: boolean
  sort_order: number
}

type Page = {
  items: AssistModelRow[]
  total: number
  limit: number
  offset: number
}

type Draft = {
  slug: string
  displayName: string
  kind: 'detect' | 'segment'
  weightPath: string
  weightUrl: string
  enabled: boolean
  isDefault: boolean
  sortOrder: number
}

const PAGE = 40
const emptyDraft = (): Draft => ({
  slug: '',
  displayName: '',
  kind: 'detect',
  weightPath: '',
  weightUrl: '',
  enabled: true,
  isDefault: false,
  sortOrder: 0,
})

export function AdminAssistModelsPanel() {
  const { is, run } = useActionPending()
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AssistModelRow[]>([])
  const [loading, setLoading] = useState(true)
  const [draft, setDraft] = useState<Draft>(emptyDraft)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [kindFilter, setKindFilter] = useState<'' | 'detect' | 'segment'>('')

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex: number, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (kindFilter) qs.set('kind', kindFilter)
        const data = await api<Page>(`/v1/admin/assist-models?${qs}`)
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (err) {
        logError('admin_assist_models_list_failed', err)
        appToast.error(formatError(err))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [kindFilter],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  function startEdit(row: AssistModelRow) {
    setEditingId(row.id)
    setDraft({
      slug: row.slug,
      displayName: row.display_name,
      kind: row.kind,
      weightPath: row.weight_path,
      weightUrl: row.weight_url || '',
      enabled: row.enabled,
      isDefault: row.is_default,
      sortOrder: row.sort_order,
    })
  }

  function startCreate() {
    setEditingId(null)
    setDraft(emptyDraft())
  }

  async function save() {
    const key = editingId ? `save:${editingId}` : 'create'
    await run(key, async () => {
      try {
        const body = {
          slug: draft.slug.trim(),
          displayName: draft.displayName.trim(),
          kind: draft.kind,
          weightPath: draft.weightPath.trim(),
          weightUrl: draft.weightUrl.trim() || null,
          enabled: draft.enabled,
          isDefault: draft.isDefault,
          sortOrder: draft.sortOrder,
        }
        if (editingId) {
          await api(`/v1/admin/assist-models/${editingId}`, {
            method: 'PATCH',
            body: JSON.stringify(body),
          })
          appToast.success('已更新辅助模型')
        } else {
          await api('/v1/admin/assist-models', {
            method: 'POST',
            body: JSON.stringify(body),
          })
          appToast.success('已创建辅助模型')
        }
        startCreate()
        await reload(page, true)
      } catch (err) {
        logError('admin_assist_model_save_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function remove(id: string) {
    const ok = await appConfirm({
      title: '删除辅助模型',
      description: '将从目录软删除；标注台不可再选。可在通用表管理里恢复。',
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`del:${id}`, async () => {
      try {
        await api(`/v1/admin/assist-models/${id}`, { method: 'DELETE' })
        appToast.success('已删除')
        if (editingId === id) startCreate()
        await reload(page, true)
      } catch (err) {
        logError('admin_assist_model_delete_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  return (
    <section className="lt-panel" style={{ padding: '0.85rem', marginBottom: 16 }}>
      <div style={{ marginBottom: 12 }}>
        <h2 style={{ margin: '0 0 4px', fontSize: 16 }}>辅助模型</h2>
        <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
          登记检测（YOLO .pt/.onnx）与分割（SAM stem）权重路径，供标注台选型。与项目「模型库」无关。
        </p>
      </div>

      <div
        style={{
          display: 'grid',
          gap: 8,
          marginBottom: 14,
          padding: 12,
          border: '1px solid var(--lt-border)',
          borderRadius: 8,
        }}
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <label style={{ fontSize: 13 }}>
            slug
            <input
              className="lt-input"
              value={draft.slug}
              onChange={(e) => setDraft((d) => ({ ...d, slug: e.target.value }))}
              style={{ marginLeft: 6, width: 120 }}
            />
          </label>
          <label style={{ fontSize: 13 }}>
            展示名
            <input
              className="lt-input"
              value={draft.displayName}
              onChange={(e) =>
                setDraft((d) => ({ ...d, displayName: e.target.value }))
              }
              style={{ marginLeft: 6, width: 140 }}
            />
          </label>
          <label style={{ fontSize: 13 }}>
            kind
            <select
              value={draft.kind}
              onChange={(e) =>
                setDraft((d) => ({
                  ...d,
                  kind: e.target.value as 'detect' | 'segment',
                }))
              }
              style={{ marginLeft: 6 }}
            >
              <option value="detect">detect</option>
              <option value="segment">segment</option>
            </select>
          </label>
        </div>
        <label style={{ fontSize: 13, display: 'block' }}>
          权重路径
          <input
            className="lt-input"
            value={draft.weightPath}
            onChange={(e) =>
              setDraft((d) => ({ ...d, weightPath: e.target.value }))
            }
            placeholder="绝对路径，或相对 ASSIST_WEIGHTS_DIR 的文件名/stem"
            style={{ marginLeft: 6, width: 'min(420px, 100%)' }}
          />
        </label>
        <label style={{ fontSize: 13, display: 'block' }}>
          下载 URL（可选）
          <input
            className="lt-input"
            value={draft.weightUrl}
            onChange={(e) =>
              setDraft((d) => ({ ...d, weightUrl: e.target.value }))
            }
            style={{ marginLeft: 6, width: 'min(420px, 100%)' }}
          />
        </label>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 13 }}>
          <label>
            <input
              type="checkbox"
              checked={draft.enabled}
              onChange={(e) =>
                setDraft((d) => ({ ...d, enabled: e.target.checked }))
              }
            />{' '}
            启用
          </label>
          <label>
            <input
              type="checkbox"
              checked={draft.isDefault}
              onChange={(e) =>
                setDraft((d) => ({ ...d, isDefault: e.target.checked }))
              }
            />{' '}
            该 kind 默认
          </label>
          <label>
            排序
            <input
              className="lt-input"
              type="number"
              value={draft.sortOrder}
              onChange={(e) =>
                setDraft((d) => ({
                  ...d,
                  sortOrder: Number(e.target.value) || 0,
                }))
              }
              style={{ marginLeft: 6, width: 72 }}
            />
          </label>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={
              is(editingId ? `save:${editingId}` : 'create') ||
              !draft.slug.trim() ||
              !draft.displayName.trim() ||
              !draft.weightPath.trim()
            }
            onClick={() => void save()}
          >
            {is(editingId ? `save:${editingId}` : 'create')
              ? '保存中…'
              : editingId
                ? '保存修改'
                : '新建'}
          </button>
          {editingId ? (
            <button type="button" className="lt-btn" onClick={startCreate}>
              取消编辑
            </button>
          ) : null}
        </div>
      </div>

      <div style={{ display: 'flex', gap: 12, marginBottom: 10, alignItems: 'center' }}>
        <label style={{ fontSize: 13 }}>
          筛选
          <select
            value={kindFilter}
            onChange={(e) =>
              setKindFilter(e.target.value as '' | 'detect' | 'segment')
            }
            style={{ marginLeft: 6 }}
          >
            <option value="">全部</option>
            <option value="detect">detect</option>
            <option value="segment">segment</option>
          </select>
        </label>
      </div>

      {loading ? (
        <LoadingBlock />
      ) : items.length === 0 ? (
        <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>暂无目录项</p>
      ) : (
        <table className="lt-table" style={{ width: '100%', fontSize: 13 }}>
          <thead>
            <tr>
              <th>展示名</th>
              <th>kind</th>
              <th>路径</th>
              <th>状态</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {items.map((row) => (
              <tr key={row.id}>
                <td>
                  {row.display_name}
                  <div style={{ color: 'var(--lt-fg-muted)', fontSize: 11 }}>
                    {row.slug}
                  </div>
                </td>
                <td>{row.kind}</td>
                <td style={{ maxWidth: 220, wordBreak: 'break-all' }}>
                  {row.weight_path}
                </td>
                <td>
                  {row.enabled ? '启用' : '停用'}
                  {row.is_default ? ' · 默认' : ''}
                </td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  <button
                    type="button"
                    className="lt-btn"
                    onClick={() => startEdit(row)}
                  >
                    编辑
                  </button>{' '}
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={is(`del:${row.id}`)}
                    onClick={() => void remove(row.id)}
                  >
                    {is(`del:${row.id}`) ? '删除中…' : '删除'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ListPager
        page={page}
        pageCount={pageCount}
        total={total}
        onPrev={() => void reload(page - 1)}
        onNext={() => void reload(page + 1)}
      />
    </section>
  )
}
