import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type {
  Dataset,
  InferenceRun,
  InferenceRunsPage,
  LibrariesPage,
  MlModelsPage,
} from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import { Modal } from '../components/Modal'
import { logError } from '../lib/log'
import { modelDisplayName } from '../lib/mlModelDisplay'

const PAGE = 40

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function statusLabel(s: string): string {
  if (s === 'queued') return '排队'
  if (s === 'running') return '进行中'
  if (s === 'succeeded') return '完成'
  if (s === 'failed') return '失败'
  if (s === 'cancelled') return '已取消'
  return s
}

function kindLabel(s: string): string {
  if (s === 'library') return '素材库'
  if (s === 'dataset') return '数据集'
  if (s === 'assets') return '指定素材'
  return s
}

function executorLabel(s: string): string {
  if (s === 'mock') return '模拟'
  if (s === 'local') return '本机'
  if (s === 'external') return '外部'
  return s
}

function settingText(v: unknown): string {
  if (v == null || v === '') return '—'
  return String(v)
}

function InferListInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()

  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<InferenceRun[]>([])
  const [loading, setLoading] = useState(true)
  const [modelNames, setModelNames] = useState<Record<string, string>>({})
  const [libraryNames, setLibraryNames] = useState<Record<string, string>>({})
  const [datasetNames, setDatasetNames] = useState<Record<string, string>>({})
  const [settingsRun, setSettingsRun] = useState<InferenceRun | null>(null)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const [mp, libs, ds] = await Promise.all([
          api<MlModelsPage>(`/v1/projects/${projectId}/models?limit=200&offset=0`),
          api<LibrariesPage>(
            `/v1/projects/${projectId}/libraries?flat=true&limit=200&offset=0`,
          ),
          api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
        ])
        if (cancelled) return
        const mn: Record<string, string> = {}
        for (const m of mp.items) mn[m.id] = modelDisplayName(m)
        const ln: Record<string, string> = {}
        for (const l of libs.items) ln[l.id] = l.name
        const dn: Record<string, string> = {}
        for (const d of ds) dn[d.id] = d.name
        setModelNames(mn)
        setLibraryNames(ln)
        setDatasetNames(dn)
      } catch (e) {
        logError('infer_list_names_failed', e)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId])

  const reload = useCallback(
    async (pageIndex = 0, quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const data = await api<InferenceRunsPage>(
          `/v1/projects/${projectId}/inference-runs?limit=${PAGE}&offset=${pageIndex * PAGE}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (e) {
        logError('infer_runs_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [projectId],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  useEffect(() => {
    const pending = items.some(
      (r) => r.status === 'queued' || r.status === 'running',
    )
    if (!pending) return
    const t = window.setInterval(() => void reload(page, true), 1500)
    return () => window.clearInterval(t)
  }, [items, page, reload])

  const inputLabel = (r: InferenceRun): string => {
    const ref = r.input_ref || {}
    if (r.input_kind === 'library') {
      const id = String(ref.library_id || ref.libraryId || '')
      return libraryNames[id] || '素材库'
    }
    if (r.input_kind === 'dataset') {
      const id = String(ref.dataset_id || ref.datasetId || '')
      return datasetNames[id] || '数据集'
    }
    const ids = ref.asset_ids || ref.assetIds
    const n = Array.isArray(ids) ? ids.length : 0
    return n ? `${n} 张` : '指定素材'
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>推测</h1>
          <p>已创建的推测任务。点某一行查看结果。</p>
        </div>
        <Link to={pp('/infer/new')} className="lt-btn lt-btn-primary">
          新建推测
        </Link>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock
            title="尚无推测"
            description="点右上角「新建推测」，选择模型与素材库或数据集。"
            action={
              <Link to={pp('/infer/new')} className="lt-btn lt-btn-primary">
                新建推测
              </Link>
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
                    <th>状态</th>
                    <th>模型</th>
                    <th>输入</th>
                    <th>时间</th>
                    <th>设置</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => (
                    <tr
                      key={r.id}
                      onClick={() => navigate(pp(`/infer/${r.id}`))}
                      style={{ cursor: 'pointer' }}
                    >
                      <td style={{ fontWeight: 600 }}>{r.name || '未命名推测'}</td>
                      <td>{statusLabel(r.status)}</td>
                      <td>{modelNames[r.model_id] || '—'}</td>
                      <td>
                        {kindLabel(r.input_kind)} · {inputLabel(r)}
                      </td>
                      <td style={{ fontSize: 12 }}>
                        {formatCreatedAt(r.created_at)}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="lt-btn lt-btn-ghost"
                          onClick={(e) => {
                            e.stopPropagation()
                            setSettingsRun(r)
                          }}
                        >
                          查看设置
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

      <Modal
        open={settingsRun != null}
        title={settingsRun ? `${settingsRun.name || '未命名推测'} · 设置` : '推测设置'}
        onClose={() => setSettingsRun(null)}
        footer={
          <button
            type="button"
            className="lt-btn"
            onClick={() => setSettingsRun(null)}
          >
            关闭
          </button>
        }
      >
        {settingsRun ? (
          <InferSettingsBody
            run={settingsRun}
            modelName={modelNames[settingsRun.model_id] || '—'}
            inputName={inputLabel(settingsRun)}
          />
        ) : null}
      </Modal>
    </div>
  )
}

function InferSettingsBody({
  run,
  modelName,
  inputName,
}: {
  run: InferenceRun
  modelName: string
  inputName: string
}) {
  const cfg = run.config || {}
  const ref = run.input_ref || {}
  const assetIds = ref.asset_ids || ref.assetIds
  const ids = Array.isArray(assetIds) ? assetIds.map((id) => String(id)) : []
  const rows: { label: string; value: string }[] = [
    { label: '名称', value: run.name || '未命名推测' },
    { label: '模型', value: modelName },
    { label: '执行器', value: executorLabel(run.executor) },
    { label: '输入', value: `${kindLabel(run.input_kind)} · ${inputName}` },
  ]
  if ('maxAssets' in cfg) {
    rows.push({ label: '最多张数', value: settingText(cfg.maxAssets) })
  }
  if ('conf' in cfg) {
    rows.push({ label: '置信度', value: settingText(cfg.conf) })
  }
  if ('iou' in cfg) {
    rows.push({ label: '重叠阈值', value: settingText(cfg.iou) })
  }
  if ('imgsz' in cfg) {
    rows.push({ label: '输入尺寸', value: settingText(cfg.imgsz) })
  }
  if (run.executor === 'external') {
    rows.push({ label: '服务地址', value: settingText(cfg.baseUrl) })
  }
  return (
    <div>
      <dl className="lt-infer-settings">
        {rows.map((row) => (
          <div key={row.label}>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      {ids.length > 0 ? (
        <p className="lt-infer-eval-note" style={{ wordBreak: 'break-all' }}>
          素材 id：{ids.join('、')}
        </p>
      ) : null}
    </div>
  )
}

export function InferListPage() {
  return (
    <RequireProject>
      <InferListInner />
    </RequireProject>
  )
}
