import { useEffect, useMemo, useRef, useState } from 'react'
import { Modal } from './Modal'
import { api } from '../lib/api'
import {
  listAssistModels,
  startAssistBatch,
  type AssistBatchMemberFilter,
  type AssistModelPublic,
} from '../lib/assistApi'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appAlert } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import { logError } from '../lib/log'
import {
  getStoredAssist,
  setStoredAssistModels,
} from '../lib/workspaceStorage'

export type AssistBatchScope =
  | 'unlabeled'
  | 'all'
  | 'filtered'
  | 'assets'

type Props = {
  open: boolean
  onClose: () => void
  datasetId: string
  projectId: string
  /** 用于开放词汇默认 prompt（类名按 A . B 拼接） */
  classNames?: string[]
  /** 与标注台自动标注面板共用模型时传入 */
  modelId?: string
  onModelIdChange?: (id: string) => void
  /** 与标注台自动标注面板共用提示词时传入 */
  prompt?: string
  onPromptChange?: (prompt: string) => void
  /** 完成后弹窗补充说明 */
  resultHint?: string
  onSucceeded?: () => void | Promise<void>
  /**
   * 与图片列表一致的筛选；传入后可选「当前筛选」。
   * 摘要文案展示给用户确认范围（不静默跟筛）。
   */
  memberFilter?: AssistBatchMemberFilter | null
  memberFilterSummary?: string
  /** 勾选成员；有勾选时可选「已选」。 */
  selectedAssetIds?: string[]
}

export function AssistBatchModal({
  open,
  onClose,
  datasetId,
  projectId,
  classNames = [],
  modelId: modelIdProp,
  onModelIdChange,
  prompt: promptProp,
  onPromptChange,
  resultHint = '可在标注台打开成员，查看自动标注并采纳。',
  onSucceeded,
  memberFilter = null,
  memberFilterSummary = '',
  selectedAssetIds = [],
}: Props) {
  const { is, run } = useActionPending()
  const [detectModels, setDetectModels] = useState<AssistModelPublic[]>([])
  const [modelsLoading, setModelsLoading] = useState(false)
  const [localModelId, setLocalModelId] = useState('')
  const [localPrompt, setLocalPrompt] = useState('')
  const [batchScope, setBatchScope] = useState<AssistBatchScope>('unlabeled')
  const [batchLimitMode, setBatchLimitMode] = useState<'all' | 'custom'>('all')
  const [batchMax, setBatchMax] = useState(40)
  const [batchConf, setBatchConf] = useState(0.25)
  const [batchIou, setBatchIou] = useState(0.45)
  const pollTokenRef = useRef(0)

  const canUseFilter = Boolean(memberFilter)
  const selectedCount = selectedAssetIds.length
  const canUseSelected = selectedCount > 0

  const modelId = modelIdProp ?? localModelId
  const setModelId = (id: string) => {
    if (onModelIdChange) onModelIdChange(id)
    else setLocalModelId(id)
    setStoredAssistModels({ detectModelId: id || null }, { projectId })
  }

  const prompt = promptProp ?? localPrompt
  const setPrompt = (v: string) => {
    if (onPromptChange) onPromptChange(v)
    else setLocalPrompt(v)
  }

  const defaultPrompt = useMemo(
    () =>
      classNames
        .map((n) => n.trim())
        .filter(Boolean)
        .join(' . '),
    [classNames],
  )

  const detectIsGrounding = useMemo(() => {
    const m = detectModels.find((x) => x.id === modelId)
    const xt = (m?.xal_type || '').toLowerCase()
    return xt === 'grounding_dino' || xt === 'wevisone_vl'
  }, [detectModels, modelId])

  useEffect(() => {
    if (!open) return
    let cancelled = false
    setModelsLoading(true)
    void (async () => {
      try {
        const page = await listAssistModels('detect')
        if (cancelled) return
        const list = page.items
        setDetectModels(list)
        const stored = getStoredAssist()?.detectModelId || ''
        const preferred = modelIdProp || stored
        const pick =
          (preferred && list.some((m) => m.id === preferred)
            ? preferred
            : null) ||
          list.find((m) => m.is_default)?.id ||
          list[0]?.id ||
          ''
        if (modelIdProp === undefined) setLocalModelId(pick)
        else if (!modelIdProp && pick && onModelIdChange) onModelIdChange(pick)
      } catch (err) {
        logError('assist_batch_models_list_failed', err, { projectId })
        if (!cancelled) appToast.error(formatError(err))
      } finally {
        if (!cancelled) setModelsLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
    // 仅随打开加载；避免父级 modelId 抖动反复打 API
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open/dataset gate
  }, [open, datasetId, projectId])

  useEffect(() => {
    if (!open) return
    // 打开时若当前档不可用则回退
    setBatchScope((prev) => {
      if (prev === 'filtered' && !canUseFilter) return 'unlabeled'
      if (prev === 'assets' && !canUseSelected) return 'unlabeled'
      return prev
    })
  }, [open, canUseFilter, canUseSelected])

  useEffect(() => {
    if (!open || !detectIsGrounding) return
    if (promptProp !== undefined) {
      if (!promptProp.trim() && defaultPrompt) onPromptChange?.(defaultPrompt)
      return
    }
    setLocalPrompt((prev) => (prev.trim() ? prev : defaultPrompt))
  }, [
    open,
    detectIsGrounding,
    defaultPrompt,
    promptProp,
    onPromptChange,
  ])

  const scopeHint = (() => {
    if (batchScope === 'all') {
      return '对范围内全部成员跑检测自动标注（已有标注的也会写入自动标注层，需再接受才进工作区）。纯标注员仅含分给自己的。'
    }
    if (batchScope === 'filtered') {
      return `按图片列表当前筛选入队${
        memberFilterSummary ? `：${memberFilterSummary}` : ''
      }。筛选结果内已有标注的也会写入自动标注层。`
    }
    if (batchScope === 'assets') {
      return `对已勾选的 ${selectedCount} 张跑检测自动标注。`
    }
    return '对尚无标注记录的成员跑检测自动标注。纯标注员仅含分给自己的。'
  })()

  const submit = () => {
    void run('assist-batch', async () => {
      try {
        if (batchScope === 'assets' && selectedCount === 0) {
          appToast.error('请先勾选要自动标注的图片')
          return
        }
        if (batchScope === 'filtered' && !memberFilter) {
          appToast.error('当前页未提供筛选条件')
          return
        }
        const r = await startAssistBatch(datasetId, {
          scope: batchScope,
          assetIds: batchScope === 'assets' ? selectedAssetIds : undefined,
          conf: batchConf,
          iou: batchIou,
          maxAssets: batchLimitMode === 'custom' ? batchMax : null,
          modelId: modelId || null,
          prompt: detectIsGrounding ? prompt : null,
          filter: batchScope === 'filtered' ? memberFilter : null,
        })
        onClose()
        appToast.success(`已入队批量自动标注 ${r.assetCount} 张，完成后将弹窗提醒`)
        const token = ++pollTokenRef.current
        void (async () => {
          type JobPoll = {
            status: string
            result: Record<string, unknown> | null
            error_message: string | null
          }
          try {
            let job: JobPoll | null = null
            for (let i = 0; i < 240; i++) {
              if (token !== pollTokenRef.current) return
              job = await api<JobPoll>(`/v1/jobs/${r.jobId}`)
              if (
                job.status === 'succeeded' ||
                job.status === 'failed' ||
                job.status === 'cancelled'
              ) {
                break
              }
              await new Promise((res) => setTimeout(res, 1500))
            }
            if (token !== pollTokenRef.current || !job) return
            if (job.status === 'succeeded') {
              const done = Number(job.result?.done ?? 0)
              const failed = Number(job.result?.failed ?? 0)
              const total = Number(job.result?.total ?? r.assetCount)
              await appAlert({
                title: '批量自动标注完成',
                description: `成功 ${done} 张，失败 ${failed} 张，共 ${total} 张。${resultHint}`,
                confirmLabel: '知道了',
              })
              if (token === pollTokenRef.current) await onSucceeded?.()
            } else if (job.status === 'cancelled') {
              await appAlert({
                title: '批量自动标注已取消',
                description: '任务未跑完即被取消。',
                confirmLabel: '知道了',
              })
            } else {
              await appAlert({
                title: '批量自动标注失败',
                description:
                  job.error_message ||
                  '任务失败或超时，请到「后台任务」页查看详情。',
                confirmLabel: '知道了',
              })
            }
          } catch (err) {
            logError('assist_batch_poll_failed', err, {
              datasetId,
              jobId: r.jobId,
            })
          }
        })()
      } catch (e) {
        logError('assist_batch_failed', e, { datasetId })
        appToast.error(formatError(e))
      }
    })
  }

  return (
    <Modal open={open} onClose={onClose} title="批量自动标注">
      <p style={{ marginTop: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
        {scopeHint}
        {resultHint ? ` ${resultHint}` : ''}
      </p>
      <div style={{ marginBottom: 10, fontSize: 13 }}>
        <div style={{ marginBottom: 4 }}>范围</div>
        <div className="lt-seg" role="group" aria-label="批量自动标注范围">
          <button
            type="button"
            className={
              batchScope === 'unlabeled' ? 'lt-seg-item active' : 'lt-seg-item'
            }
            onClick={() => setBatchScope('unlabeled')}
          >
            全部未处理
          </button>
          <button
            type="button"
            className={batchScope === 'all' ? 'lt-seg-item active' : 'lt-seg-item'}
            onClick={() => setBatchScope('all')}
          >
            全部
          </button>
          {canUseFilter ? (
            <button
              type="button"
              className={
                batchScope === 'filtered' ? 'lt-seg-item active' : 'lt-seg-item'
              }
              onClick={() => setBatchScope('filtered')}
              title={
                memberFilterSummary
                  ? `与图片列表一致：${memberFilterSummary}`
                  : '与图片列表当前筛选一致'
              }
            >
              当前筛选
            </button>
          ) : null}
          {canUseSelected ? (
            <button
              type="button"
              className={
                batchScope === 'assets' ? 'lt-seg-item active' : 'lt-seg-item'
              }
              onClick={() => setBatchScope('assets')}
              title={`已勾选 ${selectedCount} 张`}
            >
              已选（{selectedCount}）
            </button>
          ) : null}
        </div>
        {batchScope === 'filtered' && memberFilterSummary ? (
          <p className="lt-muted" style={{ margin: '6px 0 0', fontSize: 12 }}>
            {memberFilterSummary}
          </p>
        ) : null}
      </div>
      <label style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>
        检测模型
        <select
          value={modelId}
          disabled={modelsLoading}
          onChange={(e) => setModelId(e.target.value)}
          style={{ marginLeft: 8, maxWidth: 240 }}
        >
          {detectModels.length === 0 ? (
            <option value="">
              {modelsLoading
                ? '加载中…'
                : '请先在后台添加并启用检测模型'}
            </option>
          ) : (
            detectModels.map((m) => (
              <option key={m.id} value={m.id}>
                {m.display_name}
                {m.provider && m.provider !== 'local' ? ' · 远程' : ''}
                {m.is_default ? '（默认）' : ''}
              </option>
            ))
          )}
        </select>
      </label>
      {detectIsGrounding ? (
        <label style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>
          检测提示词（开放词汇，整批共用）
          <textarea
            className="lt-input"
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            style={{ display: 'block', width: '100%', marginTop: 4 }}
          />
        </label>
      ) : null}
      <label style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>
        conf
        <input
          className="lt-input"
          type="number"
          min={0.01}
          max={1}
          step={0.05}
          value={batchConf}
          onChange={(e) => setBatchConf(Number(e.target.value))}
          style={{ marginLeft: 8, width: 88 }}
        />
      </label>
      <label style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>
        iou
        <input
          className="lt-input"
          type="number"
          min={0.01}
          max={1}
          step={0.05}
          value={batchIou}
          onChange={(e) => setBatchIou(Number(e.target.value))}
          style={{ marginLeft: 8, width: 88 }}
        />
      </label>
      <div style={{ marginBottom: 12, fontSize: 13 }}>
        <div style={{ marginBottom: 4 }}>张数</div>
        <div className="lt-seg" role="group" aria-label="批量自动标注张数">
          <button
            type="button"
            className={
              batchLimitMode === 'all' ? 'lt-seg-item active' : 'lt-seg-item'
            }
            onClick={() => setBatchLimitMode('all')}
          >
            不限制
          </button>
          <button
            type="button"
            className={
              batchLimitMode === 'custom' ? 'lt-seg-item active' : 'lt-seg-item'
            }
            onClick={() => setBatchLimitMode('custom')}
          >
            限制张数
          </button>
        </div>
        {batchLimitMode === 'custom' ? (
          <input
            className="lt-input"
            type="number"
            min={1}
            max={10000}
            value={batchMax}
            onChange={(e) => setBatchMax(Number(e.target.value))}
            title="最多处理张数"
            aria-label="最多处理张数"
            style={{ marginTop: 8, width: 88 }}
          />
        ) : (
          <p className="lt-muted" style={{ margin: '6px 0 0', fontSize: 12 }}>
            按所选范围处理全部匹配成员
          </p>
        )}
      </div>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="lt-btn" onClick={onClose}>
          取消
        </button>
        <button
          type="button"
          className="lt-btn lt-btn-primary"
          disabled={
            is('assist-batch') ||
            !modelId ||
            (batchLimitMode === 'custom' &&
              (!Number.isFinite(batchMax) || batchMax < 1)) ||
            (batchScope === 'assets' && selectedCount === 0)
          }
          title={
            batchLimitMode === 'custom' &&
            (!Number.isFinite(batchMax) || batchMax < 1)
              ? '请填写有效的限制张数'
              : !modelId
                ? '请先选择检测模型'
                : batchScope === 'assets' && selectedCount === 0
                  ? '请先勾选图片'
                  : undefined
          }
          onClick={submit}
        >
          {is('assist-batch') ? '入队中…' : '开始'}
        </button>
      </div>
    </Modal>
  )
}
