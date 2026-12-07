import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import type {
  Dataset,
  InferenceRun,
  Library,
  MlModel,
  MlModelsPage,
} from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { logError } from '../lib/log'
import { modelDisplayName } from '../lib/mlModelDisplay'

function InferNewInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const { canWrite } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const [params] = useSearchParams()

  const [loading, setLoading] = useState(true)
  const [models, setModels] = useState<MlModel[]>([])
  const [libraries, setLibraries] = useState<Library[]>([])
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [modelId, setModelId] = useState(params.get('model') || '')
  const [inputKind, setInputKind] = useState<'library' | 'dataset'>('library')
  const [libraryId, setLibraryId] = useState('')
  const [datasetId, setDatasetId] = useState('')

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const [mp, libs, ds] = await Promise.all([
          api<MlModelsPage>(`/v1/projects/${projectId}/models?limit=200&offset=0`),
          api<Library[]>(`/v1/projects/${projectId}/libraries?flat=true`),
          api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
        ])
        if (cancelled) return
        const ready = mp.items.filter((m) => m.status === 'ready')
        setModels(ready)
        setLibraries(libs)
        setDatasets(ds)
        const fromUrl = params.get('model') || ''
        const initial =
          (fromUrl && ready.some((m) => m.id === fromUrl) ? fromUrl : '') ||
          ready[0]?.id ||
          ''
        setModelId(initial)
        if (libs[0]) setLibraryId(libs[0].id)
        if (ds[0]) setDatasetId(ds[0].id)
      } catch (e) {
        logError('infer_new_bootstrap_failed', e)
        appToast.error(formatError(e))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, params])

  const createRun = async () => {
    if (!modelId) return
    if (inputKind === 'library' && !libraryId) {
      appToast.error('请选择素材库')
      return
    }
    if (inputKind === 'dataset' && !datasetId) {
      appToast.error('请选择数据集')
      return
    }
    const inputRef =
      inputKind === 'library'
        ? { library_id: libraryId }
        : { dataset_id: datasetId }
    await run('create', async () => {
      try {
        const created = await api<InferenceRun>(
          `/v1/projects/${projectId}/inference-runs`,
          {
            method: 'POST',
            body: JSON.stringify({
              modelId,
              inputKind,
              inputRef,
            }),
          },
        )
        appToast.success('已创建推测任务')
        navigate(`/infer/${created.id}`)
      } catch (e) {
        logError('infer_create_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  if (loading) return <LoadingBlock label="加载…" />

  if (!canWrite) {
    return (
      <StateBlock
        title="无权新建推测"
        description="标注员与负责人可新建。只读成员可在推测列表查看已有结果。"
        action={
          <Link to="/infer" className="lt-btn lt-btn-primary">
            返回推测列表
          </Link>
        }
      />
    )
  }

  if (models.length === 0) {
    return (
      <StateBlock
        title="尚无可用模型"
        description="先导入权重，或在版本详情用 mock 训练登记模型。"
        action={
          <Link to="/models" className="lt-btn lt-btn-primary">
            前往模型
          </Link>
        }
      />
    )
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>新建推测</h1>
          <p>
            选择模型与输入。完成后进入结果页。浏览已有任务请用{' '}
            <Link to="/infer">推测列表</Link>。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem' }}>
        <div style={{ display: 'grid', gap: 14 }}>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>模型</span>
            <select
              className="lt-select"
              value={modelId}
              onChange={(e) => setModelId(e.target.value)}
              disabled={is('create')}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {modelDisplayName(m)}
                </option>
              ))}
            </select>
          </label>
          <fieldset style={{ margin: 0, border: 'none', padding: 0 }}>
            <legend style={{ fontSize: 13, color: 'var(--lt-fg-muted)', marginBottom: 6 }}>
              输入
            </legend>
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
              <label style={{ fontSize: 13 }}>
                <input
                  type="radio"
                  name="inferInput"
                  checked={inputKind === 'library'}
                  onChange={() => setInputKind('library')}
                  disabled={is('create')}
                />{' '}
                素材库
              </label>
              <label style={{ fontSize: 13 }}>
                <input
                  type="radio"
                  name="inferInput"
                  checked={inputKind === 'dataset'}
                  onChange={() => setInputKind('dataset')}
                  disabled={is('create')}
                />{' '}
                数据集
              </label>
            </div>
          </fieldset>
          {inputKind === 'library' ? (
            <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
              <span style={{ color: 'var(--lt-fg-muted)' }}>素材库</span>
              <select
                className="lt-select"
                value={libraryId}
                onChange={(e) => setLibraryId(e.target.value)}
                disabled={is('create')}
              >
                {libraries.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
              <span style={{ color: 'var(--lt-fg-muted)' }}>数据集</span>
              <select
                className="lt-select"
                value={datasetId}
                onChange={(e) => setDatasetId(e.target.value)}
                disabled={is('create')}
              >
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('create') || !modelId}
              onClick={() => void createRun()}
            >
              {is('create') ? '创建中…' : '开始推测'}
            </button>
            <Link to="/infer" className="lt-btn">
              取消
            </Link>
          </div>
        </div>
      </div>
    </div>
  )
}

export function InferNewPage() {
  return (
    <RequireProject>
      <InferNewInner />
    </RequireProject>
  )
}
