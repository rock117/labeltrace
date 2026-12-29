import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api, getToken } from '../lib/api'
import type { MlModel, MlModelsPage, Tag, TrainingRun, TrainingRunsPage } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import { DatasetTagChips, TagChoices } from '../components/DatasetTags'
import { Modal } from '../components/Modal'
import { appConfirm } from '../store/dialogStore'
import { logError } from '../lib/log'
import { modelDisplayName } from '../lib/mlModelDisplay'

const PAGE = 40

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function sourceLabel(s: string): string {
  if (s === 'import') return '导入'
  if (s === 'training') return '训练'
  return s
}

function ModelTagFilter({
  projectId,
  onClear,
}: {
  projectId: string
  onClear: () => void
}) {
  const [params, setParams] = useSearchParams()
  const selected = params.getAll('tag')
  const change = (ids: string[]) => {
    const next = new URLSearchParams(params)
    next.delete('tag')
    ids.forEach((id) => next.append('tag', id))
    setParams(next, { replace: true })
  }
  return (
    <div className="lt-list-toolbar" role="group" aria-label="按标签筛选">
      <span className="lt-list-toolbar-field">标签（匹配任一）</span>
      <TagChoices projectId={projectId} selected={selected} onChange={change} />
      {selected.length > 0 && (
        <button className="lt-btn" onClick={onClear}>
          清空筛选
        </button>
      )}
    </div>
  )
}

function ModelTagsEditor({
  model,
  canWrite,
  onSaved,
}: {
  model: MlModel
  canWrite: boolean
  onSaved: (tags: MlModel['tags']) => void
}) {
  const [draft, setDraft] = useState<string[] | null>(null)
  const { is, run } = useActionPending()
  const key = `tags:${model.id}`
  const tags = model.tags ?? []
  const changed =
    draft &&
    (draft.length !== tags.length || tags.some(({ id }) => !draft.includes(id)))
  const close = () => setDraft(null)
  const save = () =>
    run(key, async () => {
      try {
        const saved = await api<Tag[]>(`/v1/models/${model.id}/tags`, {
          method: 'PUT',
          body: JSON.stringify({ tag_ids: draft }),
        })
        onSaved(saved.map(({ id, name }) => ({ id, name })))
        close()
        appToast.success('模型标签已更新')
      } catch (err) {
        logError('model_tags_save_failed', err, { modelId: model.id })
        appToast.error(formatError(err))
      }
    })
  return (
    <>
      {canWrite ? (
        <button
          type="button"
          className="lt-btn lt-btn-ghost"
          onClick={() => setDraft(tags.map((t) => t.id))}
        >
          编辑标签
        </button>
      ) : null}
      {canWrite && draft ? (
        <Modal
          open
          title={`编辑标签 · ${modelDisplayName(model)}`}
          onClose={close}
          footer={
            <>
              <button className="lt-btn" onClick={close}>
                取消
              </button>
              <button
                className="lt-btn lt-btn-primary"
                disabled={!changed || is(key)}
                title={!changed ? '请先修改勾选的标签' : undefined}
                onClick={() => void save()}
              >
                {is(key) ? '保存中…' : '保存标签'}
              </button>
            </>
          }
        >
          <p>只保留勾选的标签。取消全部勾选可清空本模型的标签，不影响数据集或素材。</p>
          <div className="lt-list-toolbar">
            <TagChoices
              projectId={model.project_id}
              selected={draft}
              onChange={setDraft}
            />
          </div>
        </Modal>
      ) : null}
    </>
  )
}

function ModelsInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const { isOwner } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const fileRef = useRef<HTMLInputElement>(null)
  const [params, setParams] = useSearchParams()
  const selectedTags = params.getAll('tag')
  const tagQuery = new URLSearchParams(
    selectedTags.map((id) => ['tag_ids', id]),
  ).toString()

  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<MlModel[]>([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [importName, setImportName] = useState('')
  const [importDesc, setImportDesc] = useState('')
  const [trains, setTrains] = useState<TrainingRun[]>([])

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex = 0, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const qs = new URLSearchParams(tagQuery)
        qs.set('limit', String(PAGE))
        qs.set('offset', String(pageIndex * PAGE))
        const data = await api<MlModelsPage>(
          `/v1/projects/${projectId}/models?${qs.toString()}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
        setListError('')
      } catch (e) {
        logError('models_list_failed', e, { projectId, tagQuery })
        appToast.error(formatError(e))
        setListError(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [projectId, tagQuery],
  )

  const reloadTrains = useCallback(async () => {
    try {
      const data = await api<TrainingRunsPage>(
        `/v1/projects/${projectId}/training-runs?limit=10&offset=0`,
      )
      setTrains(data.items)
    } catch (e) {
      logError('training_runs_list_failed', e)
    }
  }, [projectId])

  useEffect(() => {
    void reload(0)
    void reloadTrains()
  }, [reload, reloadTrains])

  useEffect(() => {
    const pending = trains.some(
      (t) => t.status === 'queued' || t.status === 'running',
    )
    if (!pending) return
    const t = window.setInterval(() => {
      void reload(page, true)
      void reloadTrains()
    }, 1500)
    return () => window.clearInterval(t)
  }, [trains, page, reload, reloadTrains])

  const clearFilter = () => {
    const next = new URLSearchParams(params)
    next.delete('tag')
    setParams(next, { replace: true })
  }

  const importFile = async (file: File) => {
    await run('import', async () => {
      try {
        const fd = new FormData()
        fd.append('file', file)
        if (importName.trim()) fd.append('name', importName.trim())
        if (importDesc.trim()) fd.append('desc', importDesc.trim())
        const token = getToken()
        const res = await fetch(`/api/v1/projects/${projectId}/models/import`, {
          method: 'POST',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: fd,
        })
        if (!res.ok) {
          const text = await res.text()
          throw new Error(text || res.statusText)
        }
        setImportName('')
        setImportDesc('')
        if (fileRef.current) fileRef.current.value = ''
        appToast.success('模型已导入')
        await reload(0, true)
      } catch (e) {
        logError('model_import_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const remove = async (m: MlModel) => {
    const ok = await appConfirm({
      title: '删除模型',
      description: `删除「${m.name}」及其权重文件？`,
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`del:${m.id}`, async () => {
      try {
        await api(`/v1/models/${m.id}`, { method: 'DELETE' })
        await reload(page, true)
      } catch (e) {
        logError('model_delete_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const download = async (m: MlModel) => {
    const f = m.files.find((x) => x.kind === 'weights') || m.files[0]
    if (!f) {
      appToast.error('无权重文件')
      return
    }
    await run(`dl:${m.id}`, async () => {
      try {
        const headers: Record<string, string> = {}
        const token = getToken()
        if (token) headers.Authorization = `Bearer ${token}`
        const res = await fetch(
          `/api/v1/models/${m.id}/files/${f.id}/download`,
          { headers },
        )
        if (!res.ok) throw new Error(`下载失败（${res.status}）`)
        const blob = await res.blob()
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = f.filename
        a.click()
        URL.revokeObjectURL(url)
      } catch (e) {
        logError('model_download_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  const filteredEmpty = Boolean(tagQuery) && total === 0 && !loading && !listError
  const noModels = !tagQuery && total === 0 && !loading && !listError

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>模型</h1>
          <p>
            导入权重或由版本训练（mock）自动登记。可在「推测」中选用。导入和训练不会自动打标签。
          </p>
        </div>
        <Link to={pp('/infer')} className="lt-btn">
          推测
        </Link>
      </div>

      {isOwner ? (
        <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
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
              placeholder="名称（可选）"
              value={importName}
              onChange={(e) => setImportName(e.target.value)}
              style={{ maxWidth: 200 }}
              disabled={is('import')}
            />
            <input
              className="lt-input"
              placeholder="说明（可选）"
              value={importDesc}
              onChange={(e) => setImportDesc(e.target.value)}
              style={{ maxWidth: 280 }}
              disabled={is('import')}
            />
            <input
              ref={fileRef}
              type="file"
              accept=".pt,.pth,.onnx,.bin,*"
              disabled={is('import')}
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void importFile(f)
              }}
            />
            <span style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
              {is('import') ? '导入中…' : '选择权重文件导入'}
            </span>
          </div>
        </div>
      ) : null}

      {trains.length > 0 ? (
        <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
          <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
            最近训练
          </h2>
          <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: 13 }}>
            {trains.map((t) => (
              <li key={t.id} style={{ marginBottom: 4 }}>
                {t.status}
                {t.metrics && typeof t.metrics.map50 === 'number'
                  ? ` · mAP50 ${t.metrics.map50}`
                  : ''}
                {t.model_id ? (
                  <>
                    {' '}
                    · 已登记模型
                  </>
                ) : null}
                {t.error_message ? ` · ${t.error_message}` : ''}
                <span style={{ color: 'var(--lt-fg-subtle)' }}>
                  {' '}
                  · {formatCreatedAt(t.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <ModelTagFilter projectId={projectId} onClear={clearFilter} />
        {loading && total === 0 && items.length === 0 ? (
          <LoadingBlock />
        ) : listError ? (
          <StateBlock
            tone="error"
            title="模型列表加载失败"
            description={listError}
            action={
              <button className="lt-btn" onClick={() => void reload(0)}>
                重试
              </button>
            }
          />
        ) : noModels ? (
          <StateBlock
            title="尚无模型"
            description={
              isOwner
                ? '可导入权重，或在版本详情发起 mock 训练。'
                : '负责人导入或训练后，模型会出现在这里。'
            }
          />
        ) : filteredEmpty ? (
          <StateBlock
            title="没有匹配的模型"
            description="当前标签筛选没有命中任何模型。可更换标签或清空筛选。"
            action={
              <button className="lt-btn" onClick={clearFilter}>
                清空筛选
              </button>
            }
          />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="个"
              onPrev={() => void reload(page - 1)}
              onNext={() => void reload(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th>标签</th>
                    <th>说明</th>
                    <th>来源</th>
                    <th>指标</th>
                    <th>时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((m) => (
                    <tr key={m.id}>
                      <td>{modelDisplayName(m)}</td>
                      <td>
                        <DatasetTagChips tags={m.tags ?? []} />
                      </td>
                      <td style={{ fontSize: 12, maxWidth: 240 }}>{m.desc || '—'}</td>
                      <td>{sourceLabel(m.source)}</td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {m.metrics && typeof m.metrics.map50 === 'number'
                          ? `mAP50 ${m.metrics.map50}`
                          : '—'}
                      </td>
                      <td style={{ fontSize: 12 }}>
                        {formatCreatedAt(m.created_at)}
                      </td>
                      <td>
                        <div className="lt-table-actions">
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            disabled={is(`dl:${m.id}`)}
                            onClick={() => void download(m)}
                          >
                            {is(`dl:${m.id}`) ? '…' : '下载'}
                          </button>
                          <Link
                            to={pp(`/infer/new?model=${m.id}`)}
                            className="lt-btn lt-btn-ghost"
                          >
                            推测
                          </Link>
                          <ModelTagsEditor
                            model={m}
                            canWrite={isOwner}
                            onSaved={() => void reload(page, true)}
                          />
                          {isOwner ? (
                            <button
                              type="button"
                              className="lt-btn lt-btn-ghost"
                              disabled={is(`del:${m.id}`)}
                              onClick={() => void remove(m)}
                            >
                              {is(`del:${m.id}`) ? '…' : '删除'}
                            </button>
                          ) : null}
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
    </div>
  )
}

export function ModelsPage() {
  return (
    <RequireProject>
      <ModelsInner />
    </RequireProject>
  )
}
