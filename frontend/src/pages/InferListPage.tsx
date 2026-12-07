import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import type {
  Dataset,
  InferenceRun,
  InferenceRunsPage,
  Library,
  MlModelsPage,
} from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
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

function InferListInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()

  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<InferenceRun[]>([])
  const [loading, setLoading] = useState(true)
  const [modelNames, setModelNames] = useState<Record<string, string>>({})
  const [libraryNames, setLibraryNames] = useState<Record<string, string>>({})
  const [datasetNames, setDatasetNames] = useState<Record<string, string>>({})

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const [mp, libs, ds] = await Promise.all([
          api<MlModelsPage>(`/v1/projects/${projectId}/models?limit=200&offset=0`),
          api<Library[]>(`/v1/projects/${projectId}/libraries?flat=true`),
          api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
        ])
        if (cancelled) return
        const mn: Record<string, string> = {}
        for (const m of mp.items) mn[m.id] = modelDisplayName(m)
        const ln: Record<string, string> = {}
        for (const l of libs) ln[l.id] = l.name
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
          <h1>推测列表</h1>
          <p>已创建的推测任务。点某一行查看结果。新建请用侧栏「新建推测」。</p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock
            title="尚无推测"
            description="侧栏「新建推测」选择模型与素材库或数据集。"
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
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => (
                    <tr
                      key={r.id}
                      onClick={() => navigate(`/infer/${r.id}`)}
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

export function InferListPage() {
  return (
    <RequireProject>
      <InferListInner />
    </RequireProject>
  )
}
