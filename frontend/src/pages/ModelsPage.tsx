import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api, getToken } from '../lib/api'
import type { MlModel, MlModelsPage, TrainingRun, TrainingRunsPage } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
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

function ModelsInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const { isOwner } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const fileRef = useRef<HTMLInputElement>(null)

  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<MlModel[]>([])
  const [loading, setLoading] = useState(true)
  const [importName, setImportName] = useState('')
  const [importDesc, setImportDesc] = useState('')
  const [trains, setTrains] = useState<TrainingRun[]>([])

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex = 0, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const data = await api<MlModelsPage>(
          `/v1/projects/${projectId}/models?limit=${PAGE}&offset=${pageIndex * PAGE}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (e) {
        logError('models_list_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [projectId],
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

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>模型</h1>
          <p>
            导入权重或由版本训练（mock）自动登记。可在「推测」中选用。
          </p>
        </div>
        <Link to={pp("/infer")} className="lt-btn">
          推测列表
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
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock
            title="尚无模型"
            description={
              isOwner
                ? '可导入权重，或在版本详情发起 mock 训练。'
                : '负责人导入或训练后，模型会出现在这里。'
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
                    <th>说明</th>
                    <th>来源</th>
                    <th>指标</th>
                    <th>时间</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {items.map((m) => (
                    <tr key={m.id}>
                      <td>{modelDisplayName(m)}</td>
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
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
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
  const pp = useProjectPath()
  return (
    <RequireProject>
      <ModelsInner />
    </RequireProject>
  )
}
