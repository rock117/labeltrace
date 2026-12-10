import { useCallback, useEffect, useState } from 'react'
import { api, getToken } from '../lib/api'
import { logError, logWarn } from '../lib/log'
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
  description: string | null
  source: string
  xal_type: string | null
  enabled: boolean
  is_default: boolean
  downloadable: boolean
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
type AddSource = 'preset' | 'upload' | 'ml'

type PresetFile = {
  filename: string
  url: string
  role: string | null
}

type PresetRow = {
  slug: string
  display_name: string
  kind: string
  provider: string
  xal_type: string | null
  runnable: boolean
  description: string
  files: PresetFile[]
  installed: boolean
  enabled: boolean
  assist_model_id: string | null
  files_ready: boolean
}

const PAGE = 40
const KIND_LABEL: Record<string, string> = {
  detect: '检测',
  segment: '分割',
  other: '其它',
}

/** 与后端 assist.xal_types 对齐；写入 assist_models.xal_type */
const DETECT_XAL_OPTIONS: { value: string; label: string }[] = [
  { value: 'yolo11', label: '检测框（YOLO）' },
  { value: 'yolov8', label: '检测框（YOLOv8）' },
  { value: 'yolo11_cls', label: '整图分类（YOLO-cls）' },
  { value: 'yolov8_cls', label: '整图分类（YOLOv8-cls）' },
  { value: 'yolo11_obb', label: '旋转框（YOLO-obb）' },
  { value: 'yolov8_obb', label: '旋转框（YOLOv8-obb）' },
  { value: 'yolo11_seg', label: '实例分割（YOLO-seg）' },
  { value: 'yolov8_seg', label: '实例分割（YOLOv8-seg）' },
  { value: 'rtdetr', label: 'RT-DETR' },
  { value: 'rtdetrv2', label: 'RT-DETRv2' },
]
const SEGMENT_XAL_OPTIONS: { value: string; label: string }[] = [
  { value: 'segment_anything_2', label: 'SAM2 点选' },
  { value: 'segment_anything', label: 'SAM1 点选' },
  { value: 'edge_sam', label: 'EdgeSAM 点选' },
]
const XAL_LABEL: Record<string, string> = Object.fromEntries(
  [...DETECT_XAL_OPTIONS, ...SEGMENT_XAL_OPTIONS].map((o) => [o.value, o.label]),
)
const SOURCE_LABEL: Record<string, string> = {
  path: '服务器路径',
  upload: '上传',
  ml_model: '项目模型',
  preset: '官方预设',
}

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString()
}

async function copyText(text: string, okMsg: string) {
  try {
    await navigator.clipboard.writeText(text)
    appToast.success(okMsg)
  } catch (err) {
    logWarn('clipboard_copy_failed', err, { text })
    appToast.error('复制失败')
  }
}

function groupPresets(items: PresetRow[]): { provider: string; items: PresetRow[] }[] {
  const map = new Map<string, PresetRow[]>()
  for (const p of items) {
    const key = p.provider || 'Others'
    const list = map.get(key)
    if (list) list.push(p)
    else map.set(key, [p])
  }
  return [...map.entries()]
    .sort(([a], [b]) => a.localeCompare(b, 'en'))
    .map(([provider, rows]) => ({ provider, items: rows }))
}

function PresetCatalog({
  presets,
  loading,
  q,
  onQ,
  provider,
  onProvider,
  runnableOnly,
  onRunnableOnly,
  onReload,
  isPending,
  onInstall,
  onDownload,
}: {
  presets: PresetRow[]
  loading: boolean
  q: string
  onQ: (v: string) => void
  provider: string
  onProvider: (v: string) => void
  runnableOnly: boolean
  onRunnableOnly: (v: boolean) => void
  onReload: () => void
  isPending: (key: string) => boolean
  onInstall: (slug: string) => void
  onDownload: (slug: string) => void
}) {
  const providers = [...new Set(presets.map((p) => p.provider || 'Others'))].sort(
    (a, b) => a.localeCompare(b, 'en'),
  )
  const qn = q.trim().toLowerCase()
  const filtered = presets.filter((p) => {
    if (provider && (p.provider || 'Others') !== provider) return false
    if (runnableOnly && !p.runnable) return false
    if (!qn) return true
    const hay = [
      p.display_name,
      p.slug,
      p.provider,
      p.xal_type || '',
      p.description,
      ...(p.files || []).map((f) => f.filename),
    ]
      .join(' ')
      .toLowerCase()
    return hay.includes(qn)
  })
  const groups = groupPresets(filtered)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)', margin: 0 }}>
        与 X-AnyLabeling 同源模型动物园，按厂商分组。下载走后台任务（可在「后台任务」查看进度/取消）；标记「可启用」的可入队「下载并启用」，其余可复制地址或入队「下载权重」。
      </p>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 8,
          alignItems: 'center',
        }}
      >
        <input
          className="lt-input"
          value={q}
          onChange={(e) => onQ(e.target.value)}
          placeholder="搜索模型…"
          style={{ width: 220 }}
        />
        <select
          value={provider}
          onChange={(e) => onProvider(e.target.value)}
          style={{ fontSize: 13 }}
        >
          <option value="">全部分组</option>
          {providers.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <label style={{ fontSize: 13, whiteSpace: 'nowrap' }}>
          <input
            type="checkbox"
            checked={runnableOnly}
            onChange={(e) => onRunnableOnly(e.target.checked)}
          />{' '}
          仅可启用
        </label>
        <button
          type="button"
          className="lt-btn"
          disabled={loading}
          onClick={onReload}
        >
          {loading ? '加载中…' : '刷新'}
        </button>
        <span style={{ fontSize: 12, color: 'var(--lt-fg-muted)' }}>
          {filtered.length}/{presets.length} 项
        </span>
      </div>
      {loading ? (
        <LoadingBlock />
      ) : groups.length === 0 ? (
        <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)', margin: 0 }}>
          无匹配模型。
        </p>
      ) : (
        <div style={{ display: 'grid', gap: 18 }}>
          {groups.map((g) => (
            <section key={g.provider}>
              <h3
                style={{
                  margin: '0 0 8px',
                  fontSize: 14,
                  fontWeight: 700,
                  borderBottom: '1px solid var(--lt-border)',
                  paddingBottom: 6,
                }}
              >
                {g.provider}
                <span
                  style={{
                    marginLeft: 8,
                    fontWeight: 400,
                    color: 'var(--lt-fg-muted)',
                    fontSize: 12,
                  }}
                >
                  {g.items.length}
                </span>
              </h3>
              <div style={{ display: 'grid', gap: 10 }}>
                {g.items.map((p) => {
                  const urls = (p.files || []).map((f) => f.url).filter(Boolean)
                  return (
                    <div
                      key={p.slug}
                      style={{
                        border: '1px solid var(--lt-border)',
                        borderRadius: 8,
                        padding: 12,
                        display: 'grid',
                        gap: 8,
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          flexWrap: 'wrap',
                          gap: 10,
                          justifyContent: 'space-between',
                        }}
                      >
                        <div style={{ minWidth: 0, flex: '1 1 220px' }}>
                          <strong style={{ fontSize: 14 }}>
                            {p.display_name}
                          </strong>
                          <div
                            style={{
                              fontSize: 12,
                              color: 'var(--lt-fg-muted)',
                              marginTop: 2,
                            }}
                          >
                            {KIND_LABEL[p.kind] || p.kind}
                            {p.xal_type ? ` · ${p.xal_type}` : ''}
                            {p.runnable ? ' · 可启用' : ' · 后续支持'}
                            {' · '}
                            {p.installed
                              ? p.enabled
                                ? '已安装·已启用'
                                : '已安装·已停用'
                              : p.files_ready
                                ? '权重已缓存'
                                : '未缓存'}
                          </div>
                          {p.description ? (
                            <p
                              style={{
                                fontSize: 12,
                                margin: '6px 0 0',
                                color: 'var(--lt-fg-muted)',
                              }}
                            >
                              {p.description}
                            </p>
                          ) : null}
                        </div>
                        <div
                          style={{
                            display: 'flex',
                            flexWrap: 'wrap',
                            gap: 8,
                            flexShrink: 0,
                            alignItems: 'flex-start',
                          }}
                        >
                          {urls.length > 0 ? (
                            <button
                              type="button"
                              className="lt-btn"
                              onClick={() =>
                                void copyText(
                                  urls.join('\n'),
                                  urls.length > 1
                                    ? '已复制全部下载地址'
                                    : '已复制下载地址',
                                )
                              }
                            >
                              {urls.length > 1 ? '复制全部地址' : '复制地址'}
                            </button>
                          ) : null}
                          {urls.length > 0 ? (
                            <button
                              type="button"
                              className="lt-btn"
                              disabled={
                                isPending(`dl:${p.slug}`) || p.files_ready
                              }
                              onClick={() => onDownload(p.slug)}
                            >
                              {isPending(`dl:${p.slug}`)
                                ? '入队中…'
                                : p.files_ready
                                  ? '已缓存'
                                  : '下载权重'}
                            </button>
                          ) : null}
                          {p.installed ? (
                            <span
                              style={{
                                fontSize: 12,
                                color: 'var(--lt-fg-muted)',
                                alignSelf: 'center',
                              }}
                            >
                              见「模型列表」
                            </span>
                          ) : p.runnable ? (
                            <button
                              type="button"
                              className="lt-btn lt-btn-primary"
                              disabled={isPending(`install:${p.slug}`)}
                              onClick={() => onInstall(p.slug)}
                            >
                              {isPending(`install:${p.slug}`)
                                ? '入队中…'
                                : '下载并启用'}
                            </button>
                          ) : null}
                        </div>
                      </div>
                      {(p.files || []).length > 0 ? (
                        <div style={{ display: 'grid', gap: 6 }}>
                          {p.files.map((f) => (
                            <div
                              key={f.filename}
                              style={{
                                display: 'flex',
                                gap: 8,
                                alignItems: 'flex-start',
                                justifyContent: 'space-between',
                                fontSize: 12,
                              }}
                            >
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <div style={{ fontWeight: 600 }}>
                                  {f.role
                                    ? `${f.role} · ${f.filename}`
                                    : f.filename}
                                </div>
                                <code
                                  className="mono"
                                  style={{
                                    display: 'block',
                                    wordBreak: 'break-all',
                                    color: 'var(--lt-fg-muted)',
                                    marginTop: 2,
                                  }}
                                  title={f.url}
                                >
                                  {f.url}
                                </code>
                              </div>
                              <button
                                type="button"
                                className="lt-btn"
                                style={{
                                  flexShrink: 0,
                                  fontSize: 12,
                                  padding: '0.2rem 0.5rem',
                                }}
                                onClick={() =>
                                  void copyText(f.url, '已复制下载地址')
                                }
                              >
                                复制
                              </button>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p
                          style={{
                            fontSize: 12,
                            color: 'var(--lt-fg-muted)',
                            margin: 0,
                          }}
                        >
                          无直链权重（API/特殊加载类），仅作目录占位。
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  )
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
  const [editXalType, setEditXalType] = useState('')
  const [editKind, setEditKind] = useState<'detect' | 'segment'>('detect')
  const [editEnabled, setEditEnabled] = useState(true)
  const [editDefault, setEditDefault] = useState(false)

  const [addSource, setAddSource] = useState<AddSource>('preset')
  const [uploadKind, setUploadKind] = useState<'detect' | 'segment'>('detect')
  const [uploadXalType, setUploadXalType] = useState('yolo11')
  const [displayName, setDisplayName] = useState('')
  const [description, setDescription] = useState('')
  const [enabled, setEnabled] = useState(true)
  const [isDefault, setIsDefault] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [encoderFile, setEncoderFile] = useState<File | null>(null)
  const [decoderFile, setDecoderFile] = useState<File | null>(null)

  const [presets, setPresets] = useState<PresetRow[]>([])
  const [presetsLoading, setPresetsLoading] = useState(false)
  const [presetQ, setPresetQ] = useState('')
  const [presetProvider, setPresetProvider] = useState('')
  const [presetRunnableOnly, setPresetRunnableOnly] = useState(false)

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

  const reloadPresets = useCallback(async (quiet = false) => {
    if (!quiet) setPresetsLoading(true)
    try {
      const data = await api<{ items: PresetRow[] }>(
        '/v1/admin/assist-models/presets',
      )
      setPresets(data.items)
    } catch (err) {
      logError('admin_assist_presets_list_failed', err)
      appToast.error(formatError(err))
      setPresets([])
    } finally {
      if (!quiet) setPresetsLoading(false)
    }
  }, [])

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
    if (tab === 'add' && addSource === 'preset') void reloadPresets()
  }, [tab, addSource, reloadPresets])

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
    setUploadXalType('yolo11')
    setPickedMlId(null)
    setMlQ('')
  }

  function startEdit(row: AssistModelRow) {
    setEditingId(row.id)
    setEditName(row.display_name)
    setEditDesc(row.description || '')
    setEditKind(row.kind === 'segment' ? 'segment' : 'detect')
    setEditXalType(
      row.xal_type ||
        (row.kind === 'segment' ? 'segment_anything_2' : 'yolo11'),
    )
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
            xalType: editXalType || null,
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

  async function exportCatalogModel(row: AssistModelRow) {
    await run(`dlm:${row.id}`, async () => {
      try {
        const token = getToken()
        const res = await fetch(
          `/api/v1/admin/assist-models/${row.id}/export`,
          {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
          },
        )
        if (!res.ok) {
          const text = await res.text()
          let detail = text || res.statusText
          try {
            const j = JSON.parse(text) as { detail?: unknown }
            if (typeof j.detail === 'string') detail = j.detail
          } catch {
            /* 非 JSON */
          }
          throw new Error(detail)
        }
        const blob = await res.blob()
        const cd = res.headers.get('Content-Disposition') || ''
        let filename = row.weight_path || `${row.slug}.bin`
        const m = /filename\*=UTF-8''([^;]+)|filename="([^"]+)"/i.exec(cd)
        if (m) {
          filename = decodeURIComponent(m[1] || m[2] || filename)
        }
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = filename
        a.click()
        URL.revokeObjectURL(url)
        appToast.success(`已开始下载 ${filename}`)
      } catch (err) {
        logError('admin_assist_model_export_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function installPreset(slug: string) {
    await run(`install:${slug}`, async () => {
      try {
        const data = await api<{
          job_id: string
          status: string
          slug: string
          display_name: string
        }>(
          `/v1/admin/assist-models/presets/${encodeURIComponent(slug)}/install`,
          { method: 'POST' },
        )
        appToast.success(
          `已入队「下载并启用」任务（${data.display_name || slug}）。请到「后台任务」查看进度；完成后标注台可选用。`,
        )
        await reloadPresets(true)
      } catch (err) {
        logError('admin_assist_preset_install_failed', err)
        appToast.error(formatError(err))
      }
    })
  }

  async function downloadPresetOnly(slug: string) {
    await run(`dl:${slug}`, async () => {
      try {
        const data = await api<{
          job_id: string
          status: string
          slug: string
          display_name: string
        }>(
          `/v1/admin/assist-models/presets/${encodeURIComponent(slug)}/download`,
          { method: 'POST' },
        )
        appToast.success(
          `已入队「下载权重」任务（${data.display_name || slug}）。请到「后台任务」查看进度。`,
        )
        await reloadPresets(true)
      } catch (err) {
        logError('admin_assist_preset_download_failed', err)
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
          fd.append('xalType', uploadXalType)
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
              xalType: uploadXalType,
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
      : addSource === 'ml'
        ? !!pickedMlId
        : false

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>模型管理</h1>
          <p>
            智能标注目录：可从官方预设一键下载启用；也可上传权重，或从应用内模型库引入检测权重。安装并启用后，标注台即可选用。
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
              <label style={{ fontSize: 13, display: 'grid', gap: 6 }}>
                <span>任务类型</span>
                <select
                  className="lt-input"
                  value={editXalType}
                  onChange={(e) => setEditXalType(e.target.value)}
                  aria-label="编辑任务类型"
                  style={{ maxWidth: 280 }}
                >
                  {(editKind === 'segment'
                    ? SEGMENT_XAL_OPTIONS
                    : DETECT_XAL_OPTIONS
                  ).map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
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
                  <th>任务类型</th>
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
                      style={{ whiteSpace: 'nowrap' }}
                      title={row.xal_type || ''}
                    >
                      {row.xal_type
                        ? XAL_LABEL[row.xal_type] || row.xal_type
                        : '—'}
                    </td>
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
                      {row.downloadable ? (
                        <>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={is(`dlm:${row.id}`)}
                            onClick={() => void exportCatalogModel(row)}
                            title="从本应用存储下载到本地"
                          >
                            {is(`dlm:${row.id}`) ? '准备中…' : '下载'}
                          </button>{' '}
                        </>
                      ) : null}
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
                ['preset', '官方目录'],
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

          {addSource === 'preset' ? (
            <PresetCatalog
              presets={presets}
              loading={presetsLoading}
              q={presetQ}
              onQ={setPresetQ}
              provider={presetProvider}
              onProvider={setPresetProvider}
              runnableOnly={presetRunnableOnly}
              onRunnableOnly={setPresetRunnableOnly}
              onReload={() => void reloadPresets()}
              isPending={is}
              onInstall={(slug) => void installPreset(slug)}
              onDownload={(slug) => void downloadPresetOnly(slug)}
            />
          ) : addSource === 'upload' ? (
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
                      setUploadXalType(
                        id === 'segment' ? 'segment_anything_2' : 'yolo11',
                      )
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
                <span>任务类型（写入目录字段 xal_type，推理按此路由）</span>
                <select
                  className="lt-input"
                  value={uploadXalType}
                  onChange={(e) => setUploadXalType(e.target.value)}
                  aria-label="任务类型"
                >
                  {(uploadKind === 'segment'
                    ? SEGMENT_XAL_OPTIONS
                    : DETECT_XAL_OPTIONS
                  ).map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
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
              <label style={{ fontSize: 13, display: 'grid', gap: 6, maxWidth: 360 }}>
                <span>任务类型（写入目录字段 xal_type）</span>
                <select
                  className="lt-input"
                  value={uploadXalType}
                  onChange={(e) => setUploadXalType(e.target.value)}
                  aria-label="从模型库引入的任务类型"
                >
                  {DETECT_XAL_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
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
