import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type {
  Dataset,
  InferenceRun,
  LibrariesPage,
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
import { modelDisplayName, modelFormatExt } from '../lib/mlModelDisplay'

type InferExecutor = 'mock' | 'local' | 'external'

function isPtModel(m: MlModel): boolean {
  const ext = modelFormatExt(m)
  return ext === 'pt' || ext === 'pth'
}

function InferNewInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const { canWrite } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const [params, setParams] = useSearchParams()

  const [loading, setLoading] = useState(true)
  const [models, setModels] = useState<MlModel[]>([])
  const [libraries, setLibraries] = useState<Library[]>([])
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [name, setName] = useState('')
  const [modelId, setModelId] = useState(params.get('model') || '')
  const [inputKind, setInputKind] = useState<'library' | 'dataset'>(
    params.get('input') === 'dataset' ? 'dataset' : 'library',
  )
  const [libraryId, setLibraryId] = useState(params.get('library') || '')
  const [datasetId, setDatasetId] = useState(params.get('dataset') || '')
  const [executor, setExecutor] = useState<InferExecutor>('mock')
  const [maxAssets, setMaxAssets] = useState(100)
  const [conf, setConf] = useState(0.25)
  const [iou, setIou] = useState(0.45)
  const [imgsz, setImgsz] = useState(640)
  const [baseUrl, setBaseUrl] = useState('')

  const modelChoices = useMemo(
    () => (executor === 'local' ? models.filter(isPtModel) : models),
    [executor, models],
  )

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const [mp, libs, ds] = await Promise.all([
          api<MlModelsPage>(`/v1/projects/${projectId}/models?limit=200&offset=0`),
          api<LibrariesPage>(
            `/v1/projects/${projectId}/libraries?flat=true&limit=200&offset=0`,
          ),
          api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
        ])
        if (cancelled) return
        const ready = mp.items.filter((m) => m.status === 'ready')
        setModels(ready)
        setLibraries(libs.items)
        setDatasets(ds)
        const fromUrl = params.get('model') || ''
        const initial =
          (fromUrl && ready.some((m) => m.id === fromUrl) ? fromUrl : '') ||
          ready[0]?.id ||
          ''
        setModelId(initial)
        const urlLib = params.get('library') || ''
        const urlDs = params.get('dataset') || ''
        setLibraryId(
          urlLib && libs.items.some((l) => l.id === urlLib)
            ? urlLib
            : libs.items[0]?.id || '',
        )
        setDatasetId(
          urlDs && ds.some((d) => d.id === urlDs) ? urlDs : ds[0]?.id || '',
        )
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
    // 仅随项目加载；勿因 setParams 回写反复 bootstrap
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  useEffect(() => {
    if (modelChoices.some((m) => m.id === modelId)) return
    setModelId(modelChoices[0]?.id || '')
  }, [modelChoices, modelId])

  const syncInferNewUrl = useCallback(
    (patch: {
      model?: string
      input?: 'library' | 'dataset'
      library?: string
      dataset?: string
    }) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          const model = patch.model ?? next.get('model') ?? modelId
          const input = patch.input ?? (next.get('input') === 'dataset' ? 'dataset' : inputKind)
          const library = patch.library ?? next.get('library') ?? libraryId
          const dataset = patch.dataset ?? next.get('dataset') ?? datasetId
          if (model) next.set('model', model)
          else next.delete('model')
          if (input === 'dataset') {
            next.set('input', 'dataset')
            next.delete('library')
            if (dataset) next.set('dataset', dataset)
            else next.delete('dataset')
          } else {
            next.delete('input')
            next.delete('dataset')
            if (library) next.set('library', library)
            else next.delete('library')
          }
          return next
        },
        { replace: true },
      )
    },
    [datasetId, inputKind, libraryId, modelId, setParams],
  )

  const createRun = async () => {
    const trimmed = name.trim()
    if (!trimmed) {
      appToast.error('请填写推测名称')
      return
    }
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
    const config =
      executor === 'mock'
        ? { maxAssets }
        : executor === 'external'
          ? { conf, iou, imgsz, maxAssets, baseUrl: baseUrl.trim() || undefined }
          : { conf, iou, imgsz, maxAssets }
    await run('create', async () => {
      try {
        const created = await api<InferenceRun>(
          `/v1/projects/${projectId}/inference-runs`,
          {
            method: 'POST',
            body: JSON.stringify({
              name: trimmed,
              modelId,
              inputKind,
              inputRef,
              executor,
              config,
            }),
          },
        )
        appToast.success('已创建推测任务')
        navigate(pp(`/infer/${created.id}`))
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
          <Link to={pp("/infer")} className="lt-btn lt-btn-primary">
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
          <Link to={pp("/models")} className="lt-btn lt-btn-primary">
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
            <Link to={pp("/infer")}>推测列表</Link>。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem' }}>
        <div style={{ display: 'grid', gap: 14 }}>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>名称</span>
            <input
              className="lt-input"
              placeholder="如 工服检测 · 验证集"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={256}
              autoFocus
            />
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>模型</span>
            <select
              className="lt-select"
              value={modelId}
              onChange={(e) => {
                const id = e.target.value
                setModelId(id)
                syncInferNewUrl({ model: id })
              }}
            >
              {modelChoices.length === 0 ? (
                <option value="">没有可用的 .pt 模型</option>
              ) : (
                modelChoices.map((m) => (
                  <option key={m.id} value={m.id}>
                    {modelDisplayName(m)}
                  </option>
                ))
              )}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>推测执行器</span>
            <select
              className="lt-select"
              value={executor}
              onChange={(e) => setExecutor(e.target.value as InferExecutor)}
            >
              <option value="mock">Mock（假结果）</option>
              <option value="local">本机</option>
              <option value="external">外部服务</option>
            </select>
          </label>
          {executor === 'mock' ? (
            <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-subtle)' }}>
              生成假检测框，用来走通列表、统计和导出。不调用真实模型。
            </p>
          ) : null}
          {executor === 'local' ? (
            <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-subtle)' }}>
              在本机加载 .pt 权重推理。rknn / dxnn 请改用外部服务。本机执行器尚未接入时任务会失败并写明原因。
            </p>
          ) : null}
          {executor === 'external' ? (
            <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-subtle)' }}>
              把本次参数发给外部推理服务。不填地址时用服务器环境变量里的默认地址。外部执行器尚未接入时任务会失败并写明原因。
            </p>
          ) : null}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))',
              gap: 12,
            }}
          >
            {executor !== 'mock' ? (
              <>
                <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
                  <span style={{ color: 'var(--lt-fg-muted)' }}>置信度</span>
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={conf}
                    onChange={(e) => setConf(Number(e.target.value))}
                  />
                </label>
                <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
                  <span style={{ color: 'var(--lt-fg-muted)' }}>重叠阈值</span>
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={iou}
                    onChange={(e) => setIou(Number(e.target.value))}
                  />
                </label>
                <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
                  <span style={{ color: 'var(--lt-fg-muted)' }}>输入尺寸</span>
                  <input
                    className="lt-input"
                    type="number"
                    min={32}
                    max={2048}
                    step={32}
                    value={imgsz}
                    onChange={(e) => setImgsz(Number(e.target.value))}
                  />
                </label>
              </>
            ) : null}
            <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
              <span style={{ color: 'var(--lt-fg-muted)' }}>最多张数</span>
              <input
                className="lt-input"
                type="number"
                min={1}
                max={100}
                step={1}
                value={maxAssets}
                onChange={(e) => setMaxAssets(Number(e.target.value))}
              />
            </label>
            {executor === 'external' ? (
              <label
                style={{
                  display: 'grid',
                  gap: 6,
                  fontSize: 13,
                  gridColumn: '1 / -1',
                }}
              >
                <span style={{ color: 'var(--lt-fg-muted)' }}>
                  服务地址（可选）
                </span>
                <input
                  className="lt-input"
                  placeholder="https://infer.example/v1"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                />
              </label>
            ) : null}
          </div>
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
                  onChange={() => {
                    setInputKind('library')
                    syncInferNewUrl({ input: 'library' })
                  }}
                />{' '}
                素材库
              </label>
              <label style={{ fontSize: 13 }}>
                <input
                  type="radio"
                  name="inferInput"
                  checked={inputKind === 'dataset'}
                  onChange={() => {
                    setInputKind('dataset')
                    syncInferNewUrl({ input: 'dataset' })
                  }}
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
                onChange={(e) => {
                  const id = e.target.value
                  setLibraryId(id)
                  syncInferNewUrl({ library: id, input: 'library' })
                }}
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
                onChange={(e) => {
                  const id = e.target.value
                  setDatasetId(id)
                  syncInferNewUrl({ dataset: id, input: 'dataset' })
                }}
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
              disabled={is('create') || !modelId || !name.trim()}
              onClick={() => void createRun()}
            >
              {is('create') ? '创建中…' : '开始推测'}
            </button>
            <Link to={pp("/infer")} className="lt-btn">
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
