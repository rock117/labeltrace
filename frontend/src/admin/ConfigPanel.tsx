import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { appConfirm } from '../store/dialogStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

export type ConfigSectionId =
  | 'account'
  | 'ingest'
  | 'assist'
  | 'jobs'
  | 'storage'

type ConfigField = {
  key: string
  label: string
  value: unknown
  source: string
  editable_here: boolean
  secret: boolean
  hint?: string | null
}

type ConfigSection = {
  id: ConfigSectionId
  title: string
  description: string
  fields: ConfigField[]
}

type IngestRootStatus = {
  path: string
  ok: boolean
  exists: boolean
  is_dir: boolean
  readable: boolean
  message: string
}

type IngestAllowRootsOut = {
  items: IngestRootStatus[]
  roots: string[]
  source: string
}

type AssistConfigOut = {
  values: Record<string, string>
  sources: Record<string, string>
}

type JobsConfigOut = {
  values: Record<string, number>
  sources: Record<string, string>
}

const JOBS_EDITABLE_KEYS = new Set([
  'assist_batch_max_running',
  'model_train_max_running',
])

const SOURCE_LABEL: Record<string, string> = {
  database: '数据库',
  environment: '环境变量',
  default: '默认值',
}

function formatValue(value: unknown): string {
  if (value == null) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (Array.isArray(value)) {
    if (value.length === 0) return '（空列表）'
    return value.map(String).join('\n')
  }
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  return String(value)
}

function itemsFromField(value: unknown): IngestRootStatus[] {
  if (!Array.isArray(value)) return []
  return value
    .map((row) => {
      if (!row || typeof row !== 'object') return null
      const o = row as Record<string, unknown>
      if (typeof o.path !== 'string') return null
      return {
        path: o.path,
        ok: Boolean(o.ok),
        exists: Boolean(o.exists),
        is_dir: Boolean(o.is_dir),
        readable: Boolean(o.readable),
        message: typeof o.message === 'string' ? o.message : '',
      }
    })
    .filter((x): x is IngestRootStatus => x != null)
}

type Props = {
  sectionId: ConfigSectionId
}

export function ConfigPanel({ sectionId }: Props) {
  const { is, run } = useActionPending()
  const [section, setSection] = useState<ConfigSection | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [items, setItems] = useState<IngestRootStatus[]>([])
  const [editingIndex, setEditingIndex] = useState<number | null>(null)
  const [editingValue, setEditingValue] = useState('')
  const [adding, setAdding] = useState(false)
  const [addValue, setAddValue] = useState('')
  const [assistDraft, setAssistDraft] = useState<Record<string, string>>({})
  const [assistSources, setAssistSources] = useState<Record<string, string>>(
    {},
  )
  const [editingAssistKey, setEditingAssistKey] = useState<string | null>(null)
  const [assistEditValue, setAssistEditValue] = useState('')
  const [jobsDraft, setJobsDraft] = useState<Record<string, string>>({})
  const [jobsSources, setJobsSources] = useState<Record<string, string>>({})
  const [editingJobsKey, setEditingJobsKey] = useState<string | null>(null)
  const [jobsEditValue, setJobsEditValue] = useState('')

  const reload = async () => {
    setLoading(true)
    setFailed(false)
    try {
      const row = await api<ConfigSection>(`/v1/admin/config/${sectionId}`)
      setSection(row)
      if (sectionId === 'ingest') {
        const field = row.fields.find((f) => f.key === 'ingest_allow_roots')
        setItems(itemsFromField(field?.value))
        setEditingIndex(null)
        setAdding(false)
        setAddValue('')
      }
      if (sectionId === 'assist') {
        const draft: Record<string, string> = {}
        const sources: Record<string, string> = {}
        for (const f of row.fields) {
          draft[f.key] = f.value == null ? '' : String(f.value)
          sources[f.key] = f.source
        }
        setAssistDraft(draft)
        setAssistSources(sources)
        setEditingAssistKey(null)
        setAssistEditValue('')
      }
      if (sectionId === 'jobs') {
        const draft: Record<string, string> = {}
        const sources: Record<string, string> = {}
        for (const f of row.fields) {
          if (!JOBS_EDITABLE_KEYS.has(f.key)) continue
          draft[f.key] = f.value == null ? '' : String(f.value)
          sources[f.key] = f.source
        }
        setJobsDraft(draft)
        setJobsSources(sources)
        setEditingJobsKey(null)
        setJobsEditValue('')
      }
    } catch (err) {
      logError('admin_config_section_failed', err, { sectionId })
      setFailed(true)
      setSection(null)
      appToast.error(formatError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sectionId])

  const persistRoots = async (nextPaths: string[], tip: string) => {
    const cleaned = nextPaths.map((s) => s.trim()).filter(Boolean)
    const out = await api<IngestAllowRootsOut>(
      '/v1/admin/config/ingest/allow-roots',
      {
        method: 'PUT',
        body: JSON.stringify({ roots: cleaned }),
      },
    )
    setItems(out.items)
    appToast.success(tip)
    await reload()
  }

  const paths = () => items.map((it) => it.path)

  const saveEditRow = (index: number) =>
    run(`ingest-edit:${index}`, async () => {
      const path = editingValue.trim()
      if (!path) {
        appToast.error('路径不能为空')
        return
      }
      const dup = items.some(
        (r, i) => i !== index && r.path.toLowerCase() === path.toLowerCase(),
      )
      if (dup) {
        appToast.error('该路径已在列表中')
        return
      }
      const next = paths().map((r, i) => (i === index ? path : r))
      try {
        await persistRoots(next, '已更新')
        setEditingIndex(null)
      } catch (err) {
        logError('admin_ingest_root_edit_failed', err)
        appToast.error(formatError(err))
      }
    })

  const deleteRow = (index: number) =>
    run(`ingest-del:${index}`, async () => {
      const path = items[index]?.path ?? ''
      const ok = await appConfirm({
        title: '删除白名单根目录',
        description: `确定删除「${path}」？`,
        confirmLabel: '删除',
        danger: true,
      })
      if (!ok) return
      const next = paths().filter((_, i) => i !== index)
      try {
        await persistRoots(next, '已删除该条')
      } catch (err) {
        logError('admin_ingest_root_delete_failed', err)
        appToast.error(formatError(err))
      }
    })

  const addRow = () =>
    run('ingest-add', async () => {
      const path = addValue.trim()
      if (!path) {
        appToast.error('路径不能为空')
        return
      }
      if (items.some((r) => r.path.toLowerCase() === path.toLowerCase())) {
        appToast.error('该路径已在列表中')
        return
      }
      try {
        await persistRoots([...paths(), path], '已添加')
        setAdding(false)
        setAddValue('')
      } catch (err) {
        logError('admin_ingest_root_add_failed', err)
        appToast.error(formatError(err))
      }
    })

  if (loading && !section) return <LoadingBlock label="加载配置…" />
  if (failed || !section) {
    return (
      <StateBlock
        title="无法加载配置"
        description="请确认已用平台超管登录，或稍后重试。"
      />
    )
  }

  if (sectionId === 'ingest') {
    const busy =
      is('ingest-add') ||
      items.some(
        (_, i) => is(`ingest-edit:${i}`) || is(`ingest-del:${i}`),
      )

    return (
      <div className="lt-admin-config">
        <div className="lt-page-head">
          <div>
            <h1>{section.title}</h1>
            <p>{section.description}</p>
          </div>
        </div>

        <div className="lt-table-wrap">
          <table className="lt-table lt-admin-config-table">
            <thead>
              <tr>
                <th style={{ width: 56 }}>#</th>
                <th>根目录路径</th>
                <th style={{ width: 160 }}>是否可用</th>
                <th style={{ width: 160 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && !adding ? (
                <tr>
                  <td colSpan={4} style={{ color: 'var(--lt-fg-muted)' }}>
                    暂无根目录，请点击「添加」。
                  </td>
                </tr>
              ) : null}
              {items.map((row, index) => {
                const editing = editingIndex === index
                return (
                  <tr key={`${index}:${row.path}`}>
                    <td className="mono">{index + 1}</td>
                    <td>
                      {editing ? (
                        <input
                          className="lt-input lt-admin-config-path-input"
                          value={editingValue}
                          onChange={(e) => setEditingValue(e.target.value)}
                          spellCheck={false}
                          autoFocus
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') void saveEditRow(index)
                            if (e.key === 'Escape') setEditingIndex(null)
                          }}
                        />
                      ) : (
                        <code className="lt-admin-config-path">{row.path}</code>
                      )}
                    </td>
                    <td>
                      {editing ? (
                        <span className="lt-fg-muted">—</span>
                      ) : (
                        <span
                          className={
                            row.ok
                              ? 'lt-admin-config-status ok'
                              : 'lt-admin-config-status bad'
                          }
                          title={row.message}
                        >
                          {row.ok ? '可用' : row.message || '不可用'}
                        </span>
                      )}
                    </td>
                    <td>
                      {editing ? (
                        <div className="lt-admin-config-row-actions">
                          <button
                            type="button"
                            className="lt-btn lt-btn-primary"
                            disabled={busy}
                            onClick={() => void saveEditRow(index)}
                          >
                            {is(`ingest-edit:${index}`) ? '…' : '确定'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={busy}
                            onClick={() => setEditingIndex(null)}
                          >
                            取消
                          </button>
                        </div>
                      ) : (
                        <div className="lt-admin-config-row-actions">
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={busy || adding}
                            onClick={() => {
                              setAdding(false)
                              setEditingIndex(index)
                              setEditingValue(row.path)
                            }}
                          >
                            编辑
                          </button>
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={busy || adding}
                            onClick={() => void deleteRow(index)}
                          >
                            {is(`ingest-del:${index}`) ? '…' : '删除'}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
              {adding ? (
                <tr>
                  <td className="mono">+</td>
                  <td>
                    <input
                      className="lt-input lt-admin-config-path-input"
                      value={addValue}
                      onChange={(e) => setAddValue(e.target.value)}
                      placeholder="/home/data 或 C:/rock"
                      spellCheck={false}
                      autoFocus
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') void addRow()
                        if (e.key === 'Escape') {
                          setAdding(false)
                          setAddValue('')
                        }
                      }}
                    />
                  </td>
                  <td>
                    <span className="lt-fg-muted">添加时校验存在与权限</span>
                  </td>
                  <td>
                    <div className="lt-admin-config-row-actions">
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        disabled={busy}
                        onClick={() => void addRow()}
                      >
                        {is('ingest-add') ? '…' : '确定'}
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={busy}
                        onClick={() => {
                          setAdding(false)
                          setAddValue('')
                        }}
                      >
                        取消
                      </button>
                    </div>
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>

        <div className="lt-admin-config-actions" style={{ marginTop: 12 }}>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={busy || adding || editingIndex != null}
            onClick={() => {
              setEditingIndex(null)
              setAdding(true)
              setAddValue('')
            }}
          >
            添加
          </button>
        </div>
      </div>
    )
  }

  if (sectionId === 'assist') {
    const anyBusy = section.fields.some(
      (f) => is(`assist-edit:${f.key}`) || is(`assist-del:${f.key}`),
    )

    const saveAssistField = (key: string) =>
      run(`assist-edit:${key}`, async () => {
        const value = assistEditValue
        try {
          const out = await api<AssistConfigOut>(
            `/v1/admin/config/assist/${encodeURIComponent(key)}`,
            {
              method: 'PUT',
              body: JSON.stringify({ value }),
            },
          )
          setAssistDraft(out.values)
          setAssistSources(out.sources)
          setEditingAssistKey(null)
          appToast.success('已更新')
          await reload()
        } catch (err) {
          logError('admin_assist_field_save_failed', err, { key })
          appToast.error(formatError(err))
        }
      })

    const deleteAssistField = (key: string, label: string) =>
      run(`assist-del:${key}`, async () => {
        const ok = await appConfirm({
          title: '删除库内覆盖',
          description: `确定删除「${label}」的数据库配置？该键将回退环境变量。`,
          confirmLabel: '删除',
          danger: true,
        })
        if (!ok) return
        try {
          const out = await api<AssistConfigOut>(
            `/v1/admin/config/assist/${encodeURIComponent(key)}`,
            { method: 'DELETE' },
          )
          setAssistDraft(out.values)
          setAssistSources(out.sources)
          appToast.success('已回退该键到环境变量')
          await reload()
        } catch (err) {
          logError('admin_assist_field_clear_failed', err, { key })
          appToast.error(formatError(err))
        }
      })

    return (
      <div className="lt-admin-config">
        <div className="lt-page-head">
          <div>
            <h1>{section.title}</h1>
            <p>{section.description}</p>
          </div>
        </div>

        <div className="lt-table-wrap">
          <table className="lt-table lt-admin-config-table">
            <thead>
              <tr>
                <th style={{ width: 56 }}>#</th>
                <th>配置项</th>
                <th>值</th>
                <th style={{ width: 100 }}>来源</th>
                <th style={{ width: 160 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {section.fields.map((f, index) => {
                const editing = editingAssistKey === f.key
                const src = assistSources[f.key] ?? f.source
                const display = assistDraft[f.key] ?? ''
                return (
                  <tr key={f.key}>
                    <td className="mono">{index + 1}</td>
                    <td>
                      <div className="lt-admin-config-label">{f.label}</div>
                      <div className="lt-admin-config-key mono">{f.key}</div>
                      {f.hint ? (
                        <div className="lt-admin-config-hint">{f.hint}</div>
                      ) : null}
                    </td>
                    <td>
                      {editing ? (
                        f.key === 'assist_ort_device' ? (
                          <select
                            className="lt-input"
                            value={assistEditValue || 'cpu'}
                            onChange={(e) => setAssistEditValue(e.target.value)}
                            autoFocus
                          >
                            <option value="cpu">cpu</option>
                            <option value="cuda">cuda</option>
                          </select>
                        ) : (
                          <input
                            className="lt-input lt-admin-config-path-input"
                            value={assistEditValue}
                            onChange={(e) => setAssistEditValue(e.target.value)}
                            spellCheck={false}
                            autoFocus
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') void saveAssistField(f.key)
                              if (e.key === 'Escape') setEditingAssistKey(null)
                            }}
                          />
                        )
                      ) : (
                        <code className="lt-admin-config-path">
                          {display || '（空）'}
                        </code>
                      )}
                    </td>
                    <td>
                      <span className="lt-admin-config-source">
                        {SOURCE_LABEL[src] ?? src}
                      </span>
                    </td>
                    <td>
                      {editing ? (
                        <div className="lt-admin-config-row-actions">
                          <button
                            type="button"
                            className="lt-btn lt-btn-primary"
                            disabled={anyBusy}
                            onClick={() => void saveAssistField(f.key)}
                          >
                            {is(`assist-edit:${f.key}`) ? '…' : '确定'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={anyBusy}
                            onClick={() => setEditingAssistKey(null)}
                          >
                            取消
                          </button>
                        </div>
                      ) : (
                        <div className="lt-admin-config-row-actions">
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={anyBusy || editingAssistKey != null}
                            onClick={() => {
                              setEditingAssistKey(f.key)
                              setAssistEditValue(display)
                            }}
                          >
                            编辑
                          </button>
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={
                              anyBusy ||
                              editingAssistKey != null ||
                              src !== 'database'
                            }
                            title={
                              src !== 'database'
                                ? '当前来自环境变量，无需删除'
                                : '删除库内覆盖，回退环境变量'
                            }
                            onClick={() => void deleteAssistField(f.key, f.label)}
                          >
                            {is(`assist-del:${f.key}`) ? '…' : '删除'}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  if (sectionId === 'jobs') {
    const anyBusy = section.fields.some(
      (f) => is(`jobs-edit:${f.key}`) || is(`jobs-del:${f.key}`),
    )

    const saveJobsField = (key: string) =>
      void run(`jobs-edit:${key}`, async () => {
        try {
          const out = await api<JobsConfigOut>(
            `/v1/admin/config/jobs/${encodeURIComponent(key)}`,
            {
              method: 'PUT',
              body: JSON.stringify({ value: jobsEditValue }),
            },
          )
          const draft: Record<string, string> = {}
          for (const [k, v] of Object.entries(out.values)) {
            draft[k] = String(v)
          }
          setJobsDraft(draft)
          setJobsSources(out.sources)
          setEditingJobsKey(null)
          appToast.success('已更新')
          await reload()
        } catch (err) {
          logError('admin_jobs_field_save_failed', err, { key })
          appToast.error(formatError(err))
        }
      })

    const clearJobsField = (key: string, label: string) =>
      void run(`jobs-del:${key}`, async () => {
        const ok = await appConfirm({
          title: '恢复默认上限',
          description: `确定将「${label}」恢复为默认 10？`,
          confirmLabel: '恢复默认',
        })
        if (!ok) return
        try {
          const out = await api<JobsConfigOut>(
            `/v1/admin/config/jobs/${encodeURIComponent(key)}`,
            { method: 'DELETE' },
          )
          const draft: Record<string, string> = {}
          for (const [k, v] of Object.entries(out.values)) {
            draft[k] = String(v)
          }
          setJobsDraft(draft)
          setJobsSources(out.sources)
          appToast.success('已恢复默认')
          await reload()
        } catch (err) {
          logError('admin_jobs_field_clear_failed', err, { key })
          appToast.error(formatError(err))
        }
      })

    return (
      <div className="lt-admin-config">
        <div className="lt-page-head">
          <div>
            <h1>{section.title}</h1>
            <p>{section.description}</p>
          </div>
        </div>

        <div className="lt-table-wrap">
          <table className="lt-table lt-admin-config-table">
            <thead>
              <tr>
                <th>配置项</th>
                <th>当前值</th>
                <th style={{ width: 100 }}>来源</th>
                <th style={{ width: 160 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {section.fields.map((f) => {
                const editable = JOBS_EDITABLE_KEYS.has(f.key)
                const editing = editingJobsKey === f.key
                const src = editable
                  ? (jobsSources[f.key] ?? f.source)
                  : f.source
                const display = editable
                  ? (jobsDraft[f.key] ?? String(f.value ?? ''))
                  : formatValue(f.value)
                return (
                  <tr key={f.key}>
                    <td>
                      <div className="lt-admin-config-label">{f.label}</div>
                      <div className="lt-admin-config-key mono">{f.key}</div>
                      {f.hint ? (
                        <div className="lt-admin-config-hint">{f.hint}</div>
                      ) : null}
                    </td>
                    <td>
                      {editing ? (
                        <input
                          className="lt-input"
                          type="number"
                          min={1}
                          max={500}
                          value={jobsEditValue}
                          onChange={(e) => setJobsEditValue(e.target.value)}
                          style={{ width: 120 }}
                        />
                      ) : (
                        <pre
                          className={
                            f.secret
                              ? 'lt-admin-config-value secret'
                              : 'lt-admin-config-value'
                          }
                        >
                          {display}
                        </pre>
                      )}
                    </td>
                    <td>
                      <span className="lt-admin-config-source">
                        {SOURCE_LABEL[src] ?? src}
                      </span>
                    </td>
                    <td>
                      {editable ? (
                        editing ? (
                          <div className="lt-admin-config-row-actions">
                            <button
                              type="button"
                              className="lt-btn lt-btn-primary"
                              disabled={anyBusy}
                              onClick={() => saveJobsField(f.key)}
                            >
                              {is(`jobs-edit:${f.key}`) ? '…' : '确定'}
                            </button>
                            <button
                              type="button"
                              className="lt-btn"
                              disabled={anyBusy}
                              onClick={() => setEditingJobsKey(null)}
                            >
                              取消
                            </button>
                          </div>
                        ) : (
                          <div className="lt-admin-config-row-actions">
                            <button
                              type="button"
                              className="lt-btn lt-btn-ghost"
                              disabled={anyBusy || editingJobsKey != null}
                              onClick={() => {
                                setEditingJobsKey(f.key)
                                setJobsEditValue(display)
                              }}
                            >
                              编辑
                            </button>
                            <button
                              type="button"
                              className="lt-btn lt-btn-ghost"
                              disabled={
                                anyBusy ||
                                editingJobsKey != null ||
                                src !== 'database'
                              }
                              title={
                                src !== 'database'
                                  ? '当前已是默认值'
                                  : '恢复默认上限 10'
                              }
                              onClick={() => void clearJobsField(f.key, f.label)}
                            >
                              {is(`jobs-del:${f.key}`) ? '…' : '恢复默认'}
                            </button>
                          </div>
                        )
                      ) : (
                        <span className="lt-muted">只读</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  return (
    <div className="lt-admin-config">
      <div className="lt-page-head">
        <div>
          <h1>{section.title}</h1>
          <p>{section.description}</p>
        </div>
      </div>

      {sectionId === 'account' ? (
        <p className="lt-admin-config-note">
          「新注册需审核」仍在{' '}
          <Link to="/admin/users">用户管理</Link> 中开关；本页仅展示当前生效值。
        </p>
      ) : null}

      <div className="lt-table-wrap">
        <table className="lt-table lt-admin-config-table">
          <thead>
            <tr>
              <th>配置项</th>
              <th>当前值</th>
              <th>来源</th>
            </tr>
          </thead>
          <tbody>
            {section.fields.map((f) => (
              <tr key={f.key}>
                <td>
                  <div className="lt-admin-config-label">{f.label}</div>
                  <div className="lt-admin-config-key mono">{f.key}</div>
                  {f.hint ? (
                    <div className="lt-admin-config-hint">{f.hint}</div>
                  ) : null}
                </td>
                <td>
                  <pre
                    className={
                      f.secret
                        ? 'lt-admin-config-value secret'
                        : 'lt-admin-config-value'
                    }
                  >
                    {formatValue(f.value)}
                  </pre>
                </td>
                <td>
                  <span className="lt-admin-config-source">
                    {SOURCE_LABEL[f.source] ?? f.source}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
