import { useCallback, useEffect, useState } from 'react'
import { api, getToken } from '../lib/api'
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
  description: string | null
  source: string
  enabled: boolean
  is_default: boolean
  created_at: string
}

type AssistPage = {
  items: AssistModelRow[]
  total: number
  limit: number
  offset: number
}

type MlPick = {
  id: string
  name: string
  project_id: string
  project_name: string
  source: string
  status: string
  format: string
  weight_filename: string
  created_at: string
}

type MlPickPage = {
  items: MlPick[]
  total: number
  limit: number
  offset: number
}

type Tab = 'list' | 'add'
type AddSource = 'upload' | 'ml'

const PAGE = 40
const KIND_LABEL: Record<string, string> = {
  detect: '检测',
  segment: '分割',
}
const SOURCE_LABEL: Record<string, string> = {
  path: '服务器路径',
  upload: '上传',
  ml_model: '项目模型',
}

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString()
}

export function AssistModelsPanel() {
  const { is, run } = useActionPending()
  const [tab, setTab] = useState<Tab>('list')
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<AssistModelRow[]>([])
  const [loading, setLoading] = useState(true)
  const [kindFilter, setKindFilter] = useState<'' | 'detect' | 'segment'>('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editName, setEditName] = useState('')
  const [editDesc, setEditDesc] = useState('')
  const [editEnabled, setEditEnabled] = useState(true)
  const [editDefault, setEditDefault] = useState(false)

  const [addSource, setAddSource] = useState<AddSource>('upload')
  const [uploadKind, setUploadKind] = useState<'detect' | 'segment'>('detect')
  const [displayName, setDisplayName] = useState('')
  const [description, setDescription] = useState('')
  const [enabled, setEnabled] = useState(true)
  const [isDefault, setIsDefault] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [encoderFile, setEncoderFile] = useState<File | null>(null)
  const [decoderFile, setDecoderFile] = useState<File | null>(null)

  const [mlQ, setMlQ] = useState('')
  const [mlPage, setMlPage] = useState(0)
  const [mlTotal, setMlTotal] = useState(0)
  const [mlItems, setMlItems] = useState<MlPick[]>([])
  const [mlLoading, setMlLoading] = useState(false)
  const [pickedMlId, setPickedMlId] = useState<string | null>(null)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))
  const mlPageCount = Math.max(1, Math.ceil(mlTotal / PAGE))

  const reload = useCallback(
    async (pageIndex: number, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (kindFilter) qs.set('kind', kindFilter)
        const data = await api<AssistPage>(`/v1/admin/assist-models?${qs}`)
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

  const reloadMl = useCallback(async (pageIndex: number, quiet = false) => {
    if (!quiet) setMlLoading(true)
    try {
      const qs = new URLSearchParams({
        limit: String(PAGE),
        offset: String(pageIndex * PAGE),
      })
      if (mlQ.trim()) qs.set('q', mlQ.trim())
      const data = await api<MlPickPage>(`/v1/admin/ml-models-pickable?${qs}`)
      setMlItems(data.items)
      setMlTotal(data.total)
      setMlPage(pageIndex)
    } catch (err) {
      logError('admin_ml_pickable_failed', err)
      appToast.error(formatError(err))
      setMlItems([])
      setMlTotal(0)
    } finally {
      if (!quiet) setMlLoading(false)
    }
  }, [mlQ])

  useEffect(() => {
    if (tab === 'list') void reload(0)
  }, [tab, reload])

  useEffect(() => {
    if (tab === 'add' && addSource === 'ml') void reloadMl(0)
  }, [tab, addSource, reloadMl])

  function resetAdd() {
    setDisplayName('')
    setDescription('')
    setEnabled(true)
    setIsDefault(false)
    setFile(null)
    setEncoderFile(null)
    setDecoderFile(null)
    setUploadKind('detect')
    setPickedMlId(null)
    setMlQ('')
  }

  function startEdit(row: AssistModelRow) {
    setEditingId(row.id)
    setEditName(row.display_name)
    setEditDesc(row.description || '')
    setEditEnabled(row.enabled)
    setEditDefault(row.is_default)
  }

  async function saveEdit() {
    if (!editingId) return
    await run(`save:${editingId}`, async () => {
      try {
        await api(`/v1/admin/assist-models/${editingId}`, {
          method: 'PATCH',
          body: JSON.stringify({
            displayName: editName.trim(),
            description: editDesc.trim() || null,
            enabled: editEnabled,
            isDefault: editDefault,
          }),
        })
        appToast.success('已更新')
        setEditingId(null)
        await reload(page, true)
      } catch (err) {
        logError('admin_assist_model_save_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function toggleEnabled(row: AssistModelRow) {
    await run(`en:${row.id}`, async () => {
      try {
        await api(`/v1/admin/assist-models/${row.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ enabled: !row.enabled }),
        })
        await reload(page, true)
      } catch (err) {
        logError('admin_assist_model_toggle_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function remove(id: string) {
    const ok = await appConfirm({
      title: '删除模型',
      description: '将从目录软删除；标注台不可再选。',
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`del:${id}`, async () => {
      try {
        await api(`/v1/admin/assist-models/${id}`, { method: 'DELETE' })
        appToast.success('已删除')
        if (editingId === id) setEditingId(null)
        await reload(page, true)
      } catch (err) {
        logError('admin_assist_model_delete_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function submitAdd() {
    await run('create', async () => {
      try {
        if (addSource === 'upload') {
          const fd = new FormData()
          if (uploadKind === 'detect') {
            if (!file) {
              appToast.error('请选择权重文件')
              return
            }
            const name =
              displayName.trim() || file.name.replace(/\.[^.]+$/, '')
            if (!name) {
              appToast.error('请填写名称')
              return
            }
            fd.append('file', file)
            fd.append('displayName', name)
            fd.append('kind', 'detect')
          } else {
            if (!encoderFile || !decoderFile) {
              appToast.error('请同时选择 encoder 与 decoder（.onnx）')
              return
            }
            const name =
              displayName.trim() ||
              encoderFile.name
                .replace(/\.encoder\.onnx$/i, '')
                .replace(/\.onnx$/i, '')
            if (!name) {
              appToast.error('请填写名称')
              return
            }
            fd.append('encoder', encoderFile)
            fd.append('decoder', decoderFile)
            fd.append('displayName', name)
            fd.append('kind', 'segment')
          }
          fd.append('enabled', String(enabled))
          fd.append('isDefault', String(isDefault))
          if (description.trim()) fd.append('description', description.trim())
          const token = getToken()
          const res = await fetch('/api/v1/admin/assist-models/upload', {
            method: 'POST',
            headers: token ? { Authorization: `Bearer ${token}` } : {},
            body: fd,
          })
          if (!res.ok) {
            const text = await res.text()
            throw new Error(text || res.statusText)
          }
          appToast.success(
            uploadKind === 'segment' ? '已上传分割模型' : '已上传并登记',
          )
        } else {
          if (!pickedMlId) {
            appToast.error('请从模型库选择一项')
            return
          }
          const picked = mlItems.find((m) => m.id === pickedMlId)
          await api('/v1/admin/assist-models/from-ml-model', {
            method: 'POST',
            body: JSON.stringify({
              mlModelId: pickedMlId,
              displayName: displayName.trim() || picked?.name,
              description: description.trim() || null,
              kind: 'detect',
              enabled,
              isDefault,
            }),
          })
          appToast.success('已从模型库引入')
        }
        resetAdd()
        setTab('list')
        await reload(0, true)
      } catch (err) {
        logError('admin_assist_model_create_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  const canAdd =
    addSource === 'upload'
      ? uploadKind === 'detect'
        ? !!file
        : !!encoderFile && !!decoderFile
      : !!pickedMlId

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>模型管理</h1>
          <p>
            智能标注目录：检测可上传单文件；分割（智能点选）须上传 SAM encoder+decoder 两个
            .onnx；也可从应用内模型库引入检测权重。
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        {(
          [
            ['list', '模型列表'],
            ['add', '添加模型'],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={tab === id ? 'lt-btn lt-btn-primary' : 'lt-btn'}
            onClick={() => {
              setTab(id)
              if (id === 'list') setEditingId(null)
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'list' ? (
        <section className="lt-panel" style={{ padding: '0.85rem' }}>
          <div style={{ marginBottom: 10 }}>
            <label style={{ fontSize: 13 }}>
              类型
              <select
                value={kindFilter}
                onChange={(e) =>
                  setKindFilter(e.target.value as '' | 'detect' | 'segment')
                }
                style={{ marginLeft: 6 }}
              >
                <option value="">全部</option>
                <option value="detect">检测</option>
                <option value="segment">分割</option>
              </select>
            </label>
          </div>

          {editingId ? (
            <div
              style={{
                marginBottom: 14,
                padding: 12,
                border: '1px solid var(--lt-border)',
                borderRadius: 8,
                display: 'grid',
                gap: 8,
              }}
            >
              <strong style={{ fontSize: 13 }}>编辑</strong>
              <label style={{ fontSize: 13 }}>
                名称
                <input
                  className="lt-input"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  style={{ marginLeft: 6, width: 200 }}
                />
              </label>
              <label style={{ fontSize: 13, display: 'block' }}>
                描述
                <textarea
                  className="lt-input"
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                  rows={2}
                  style={{
                    marginLeft: 6,
                    width: 'min(480px, 100%)',
                    verticalAlign: 'top',
                  }}
                />
              </label>
              <div style={{ display: 'flex', gap: 14, fontSize: 13 }}>
                <label>
                  <input
                    type="checkbox"
                    checked={editEnabled}
                    onChange={(e) => setEditEnabled(e.target.checked)}
                  />{' '}
                  启用
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={editDefault}
                    onChange={(e) => setEditDefault(e.target.checked)}
                  />{' '}
                  默认
                </label>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  disabled={is(`save:${editingId}`) || !editName.trim()}
                  onClick={() => void saveEdit()}
                >
                  {is(`save:${editingId}`) ? '保存中…' : '保存'}
                </button>
                <button
                  type="button"
                  className="lt-btn"
                  onClick={() => setEditingId(null)}
                >
                  取消
                </button>
              </div>
            </div>
          ) : null}

          {loading ? (
            <LoadingBlock />
          ) : items.length === 0 ? (
            <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
              暂无模型。可切换到「添加模型」。
            </p>
          ) : (
            <table className="lt-table" style={{ width: '100%', fontSize: 13 }}>
              <thead>
                <tr>
                  <th>名称</th>
                  <th>类型</th>
                  <th>路径</th>
                  <th>创建时间</th>
                  <th>描述</th>
                  <th>启用</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td>
                      {row.display_name}
                      <div
                        style={{ color: 'var(--lt-fg-muted)', fontSize: 11 }}
                      >
                        {SOURCE_LABEL[row.source] || row.source}
                        {row.is_default ? ' · 默认' : ''}
                      </div>
                    </td>
                    <td>{KIND_LABEL[row.kind] || row.kind}</td>
                    <td
                      style={{
                        maxWidth: 180,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={row.weight_path}
                    >
                      {row.weight_path}
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {formatTime(row.created_at)}
                    </td>
                    <td
                      style={{
                        maxWidth: 160,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={row.description || ''}
                    >
                      {row.description || '—'}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={is(`en:${row.id}`)}
                        onClick={() => void toggleEnabled(row)}
                      >
                        {is(`en:${row.id}`)
                          ? '…'
                          : row.enabled
                            ? '已启用'
                            : '已停用'}
                      </button>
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
      ) : (
        <section className="lt-panel" style={{ padding: '0.85rem' }}>
          <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
            {(
              [
                ['upload', '上传文件'],
                ['ml', '从模型库选择'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={
                  addSource === id ? 'lt-btn lt-btn-primary' : 'lt-btn'
                }
                onClick={() => {
                  setAddSource(id)
                  setPickedMlId(null)
                  setFile(null)
                  setDisplayName('')
                }}
              >
                {label}
              </button>
            ))}
          </div>

          {addSource === 'upload' ? (
            <div style={{ display: 'grid', gap: 12, maxWidth: 560 }}>
              <div style={{ display: 'flex', gap: 8 }}>
                {(
                  [
                    ['detect', '检测（YOLO）'],
                    ['segment', '分割（SAM 点选）'],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={
                      uploadKind === id ? 'lt-btn lt-btn-primary' : 'lt-btn'
                    }
                    onClick={() => {
                      setUploadKind(id)
                      setFile(null)
                      setEncoderFile(null)
                      setDecoderFile(null)
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                <span>名称</span>
                <input
                  className="lt-input"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={
                    uploadKind === 'detect' ? '默认用文件名' : '默认用 encoder 名'
                  }
                />
              </label>
              <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                <span>描述</span>
                <textarea
                  className="lt-input"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  rows={2}
                />
              </label>
              {uploadKind === 'detect' ? (
                <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                  <span>权重文件（.pt / .onnx）</span>
                  <input
                    type="file"
                    accept=".pt,.pth,.onnx"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  />
                </label>
              ) : (
                <>
                  <p
                    style={{
                      fontSize: 13,
                      color: 'var(--lt-fg-muted)',
                      margin: 0,
                    }}
                  >
                    智能点选需要一对 ONNX：encoder + decoder（如
                    sam2.1_hiera_tiny.encoder.onnx /
                    sam2.1_hiera_tiny.decoder.onnx）。
                  </p>
                  <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                    <span>Encoder（.onnx）</span>
                    <input
                      type="file"
                      accept=".onnx"
                      onChange={(e) =>
                        setEncoderFile(e.target.files?.[0] ?? null)
                      }
                    />
                  </label>
                  <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                    <span>Decoder（.onnx）</span>
                    <input
                      type="file"
                      accept=".onnx"
                      onChange={(e) =>
                        setDecoderFile(e.target.files?.[0] ?? null)
                      }
                    />
                  </label>
                </>
              )}
              <div style={{ display: 'flex', gap: 16, fontSize: 13 }}>
                <label>
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) => setEnabled(e.target.checked)}
                  />{' '}
                  启用
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={isDefault}
                    onChange={(e) => setIsDefault(e.target.checked)}
                  />{' '}
                  设为该类型默认
                </label>
              </div>
              <div>
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  disabled={is('create') || !canAdd}
                  onClick={() => void submitAdd()}
                >
                  {is('create') ? '提交中…' : '添加'}
                </button>
              </div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  gap: 8,
                  justifyContent: 'space-between',
                }}
              >
                <p
                  style={{
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                    margin: 0,
                    flex: '1 1 220px',
                  }}
                >
                  应用内训练/导入且已就绪的权重；点选一行后添加到智能标注目录。
                </p>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <input
                    className="lt-input"
                    value={mlQ}
                    onChange={(e) => setMlQ(e.target.value)}
                    placeholder="按名称筛选"
                    style={{ width: 200 }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') void reloadMl(0)
                    }}
                  />
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={mlLoading || is('create')}
                    onClick={() => void reloadMl(0)}
                  >
                    {mlLoading ? '加载中…' : '刷新'}
                  </button>
                </div>
              </div>

              {mlLoading ? (
                <LoadingBlock />
              ) : mlItems.length === 0 ? (
                <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)', margin: 0 }}>
                  暂无可用模型（需 status=ready 且含 .pt/.onnx）。
                </p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table
                    className="lt-table"
                    style={{ width: '100%', fontSize: 13 }}
                  >
                    <thead>
                      <tr>
                        <th style={{ width: 36 }} />
                        <th>名称</th>
                        <th>项目</th>
                        <th>权重</th>
                        <th style={{ width: 160 }}>时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {mlItems.map((m) => {
                        const selected = pickedMlId === m.id
                        return (
                          <tr
                            key={m.id}
                            onClick={() => {
                              setPickedMlId(m.id)
                              setDisplayName(m.name)
                            }}
                            style={{
                              cursor: 'pointer',
                              background: selected
                                ? 'var(--lt-bg-muted)'
                                : undefined,
                            }}
                          >
                            <td>
                              <input
                                type="radio"
                                name="ml-pick"
                                checked={selected}
                                onChange={() => {
                                  setPickedMlId(m.id)
                                  setDisplayName(m.name)
                                }}
                                onClick={(e) => e.stopPropagation()}
                              />
                            </td>
                            <td>{m.name}</td>
                            <td>{m.project_name}</td>
                            <td>{m.weight_filename}</td>
                            <td style={{ whiteSpace: 'nowrap' }}>
                              {formatTime(m.created_at)}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  gap: 12,
                  justifyContent: 'space-between',
                  paddingTop: 4,
                  borderTop: '1px solid var(--lt-border)',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    gap: 10,
                    flex: '1 1 280px',
                  }}
                >
                  <span style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                    {pickedMlId
                      ? `已选：${mlItems.find((m) => m.id === pickedMlId)?.name ?? ''}`
                      : '未选择'}
                  </span>
                  <input
                    className="lt-input"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="目录展示名（可选）"
                    disabled={!pickedMlId}
                    style={{ width: 220 }}
                  />
                  <label style={{ fontSize: 13, whiteSpace: 'nowrap' }}>
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={(e) => setEnabled(e.target.checked)}
                    />{' '}
                    启用
                  </label>
                  <label style={{ fontSize: 13, whiteSpace: 'nowrap' }}>
                    <input
                      type="checkbox"
                      checked={isDefault}
                      onChange={(e) => setIsDefault(e.target.checked)}
                    />{' '}
                    默认
                  </label>
                </div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    marginLeft: 'auto',
                  }}
                >
                  <ListPager
                    page={mlPage}
                    pageCount={mlPageCount}
                    total={mlTotal}
                    onPrev={() => void reloadMl(mlPage - 1)}
                    onNext={() => void reloadMl(mlPage + 1)}
                  />
                  <button
                    type="button"
                    className="lt-btn lt-btn-primary"
                    disabled={is('create') || !canAdd}
                    onClick={() => void submitAdd()}
                  >
                    {is('create') ? '提交中…' : '添加到目录'}
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
