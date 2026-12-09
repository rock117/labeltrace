import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api, assetContentUrl, getToken } from '../lib/api'
import type {
  InferenceRun,
  MlModel,
  PredictionItem,
  PredictionsPage,
} from '../lib/types'
import { modelDisplayName } from '../lib/mlModelDisplay'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import { AuthImage } from '../components/AuthImage'
import { Modal } from '../components/Modal'
import { logError } from '../lib/log'

const PRED_PAGE = 24
const BOX_COLORS = [
  '#3b82f6',
  '#ef4444',
  '#22c55e',
  '#f59e0b',
  '#a855f7',
  '#06b6d4',
  '#ec4899',
]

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

type ParsedBox = {
  i: number
  className: string
  classId: string
  score: number | null
  bbox: [number, number, number, number]
}

function parseBoxes(shapes: Record<string, unknown>[]): ParsedBox[] {
  const out: ParsedBox[] = []
  shapes.forEach((s, i) => {
    const raw = s.bbox
    if (!Array.isArray(raw) || raw.length < 4) return
    const bbox: [number, number, number, number] = [
      Number(raw[0]),
      Number(raw[1]),
      Number(raw[2]),
      Number(raw[3]),
    ]
    if (bbox.some((n) => Number.isNaN(n))) return
    const score =
      typeof s.score === 'number'
        ? s.score
        : typeof s.score === 'string'
          ? Number(s.score)
          : null
    out.push({
      i,
      className: typeof s.className === 'string' ? s.className : 'object',
      classId: typeof s.classId === 'string' ? s.classId : '',
      score: score != null && !Number.isNaN(score) ? score : null,
      bbox,
    })
  })
  return out
}

function PredInspect({
  item,
  onClose,
}: {
  item: PredictionItem
  onClose: () => void
}) {
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [hover, setHover] = useState<number | null>(null)
  const boxes = useMemo(() => parseBoxes(item.shapes), [item.shapes])

  return (
    <Modal
      open
      xl
      title="预测详情"
      onClose={onClose}
      footer={
        <button type="button" className="lt-btn" onClick={onClose}>
          关闭
        </button>
      }
    >
      <div className="lt-infer-inspect">
        <div className="lt-infer-inspect-canvas">
          <div className="lt-infer-inspect-stage">
            <img
              src={assetContentUrl(item.asset_id)}
              alt=""
              className="lt-infer-inspect-img"
              onLoad={(e) => {
                const el = e.currentTarget
                setNatural({ w: el.naturalWidth, h: el.naturalHeight })
              }}
            />
            {natural.w > 0 && natural.h > 0
              ? boxes.map((b) => {
                  const [x1, y1, x2, y2] = b.bbox
                  const color = BOX_COLORS[b.i % BOX_COLORS.length]
                  const active = hover === b.i
                  return (
                    <div
                      key={b.i}
                      className="lt-infer-box"
                      style={{
                        left: `${(x1 / natural.w) * 100}%`,
                        top: `${(y1 / natural.h) * 100}%`,
                        width: `${((x2 - x1) / natural.w) * 100}%`,
                        height: `${((y2 - y1) / natural.h) * 100}%`,
                        borderColor: color,
                        boxShadow: active ? `0 0 0 2px ${color}` : undefined,
                        opacity: hover == null || active ? 1 : 0.35,
                      }}
                      onMouseEnter={() => setHover(b.i)}
                      onMouseLeave={() => setHover(null)}
                    >
                      <span
                        className="lt-infer-box-label"
                        style={{ background: color }}
                      >
                        {b.i + 1} {b.className}
                        {b.score != null ? ` ${b.score.toFixed(2)}` : ''}
                      </span>
                    </div>
                  )
                })
              : null}
          </div>
        </div>
        <div className="lt-infer-inspect-list">
          <p className="lt-infer-inspect-meta">
            {boxes.length} 个框
            {natural.w > 0 ? ` · 图 ${natural.w}×${natural.h}` : ''}
          </p>
          {boxes.length === 0 ? (
            <p style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>无检测框</p>
          ) : (
            <ol className="lt-infer-box-ol">
              {boxes.map((b) => {
                const color = BOX_COLORS[b.i % BOX_COLORS.length]
                const [x1, y1, x2, y2] = b.bbox
                return (
                  <li
                    key={b.i}
                    className={
                      hover === b.i
                        ? 'lt-infer-box-row active'
                        : 'lt-infer-box-row'
                    }
                    onMouseEnter={() => setHover(b.i)}
                    onMouseLeave={() => setHover(null)}
                  >
                    <span
                      className="lt-infer-swatch"
                      style={{ background: color }}
                    />
                    <div>
                      <div>
                        {b.i + 1}. {b.className}
                        {b.score != null ? (
                          <span className="mono"> {b.score.toFixed(3)}</span>
                        ) : null}
                      </div>
                      <div className="mono lt-infer-bbox">
                        {Math.round(x1)},{Math.round(y1)} – {Math.round(x2)},
                        {Math.round(y2)}
                      </div>
                    </div>
                  </li>
                )
              })}
            </ol>
          )}
        </div>
      </div>
    </Modal>
  )
}

function InferDetailInner() {
  const { runId } = useParams<{ runId: string }>()
  const { is, run: runAction } = useActionPending()
  const [run, setRun] = useState<InferenceRun | null>(null)
  const [modelName, setModelName] = useState('')
  const [preds, setPreds] = useState<PredictionItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [openId, setOpenId] = useState<string | null>(null)

  const pageCount = Math.max(1, Math.ceil(total / PRED_PAGE))
  const openItem = preds.find((p) => p.id === openId) ?? null

  const load = useCallback(
    async (pageIndex = 0, quiet = false) => {
      if (!runId) return
      if (!quiet) setLoading(true)
      try {
        const [detail, predPage] = await Promise.all([
          api<InferenceRun>(`/v1/inference-runs/${runId}`),
          api<PredictionsPage>(
            `/v1/inference-runs/${runId}/predictions?limit=${PRED_PAGE}&offset=${pageIndex * PRED_PAGE}`,
          ),
        ])
        setRun(detail)
        setPreds(predPage.items)
        setTotal(predPage.total)
        setPage(pageIndex)
        try {
          const model = await api<MlModel>(`/v1/models/${detail.model_id}`)
          setModelName(modelDisplayName(model))
        } catch (e) {
          logError('infer_model_name_failed', e)
          setModelName('')
        }
      } catch (e) {
        logError('predictions_load_failed', e)
        if (!quiet) {
          appToast.error(formatError(e))
          setRun(null)
          setPreds([])
          setTotal(0)
        }
      } finally {
        if (!quiet) setLoading(false)
      }
    },
    [runId],
  )

  useEffect(() => {
    void load(0)
  }, [load])

  useEffect(() => {
    if (!run || (run.status !== 'queued' && run.status !== 'running')) return
    const t = window.setInterval(() => void load(page, true), 1500)
    return () => window.clearInterval(t)
  }, [run, page, load])

  if (loading && !run) return <LoadingBlock label="加载结果…" />
  if (!run) {
    return (
      <StateBlock
        title="推测不存在"
        action={
          <Link to={pp("/infer")} className="lt-btn lt-btn-primary">
            返回列表
          </Link>
        }
      />
    )
  }

  const summary = run.result_summary
  const processed = summary?.processed
  const byClass = summary?.byClass ?? []

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <nav
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 4,
              alignItems: 'center',
              marginBottom: 8,
            }}
          >
            <Link to={pp("/infer")} className="lt-btn lt-btn-ghost">
              推测列表
            </Link>
            <span className="lt-muted">/</span>
            <span style={{ fontWeight: 600 }}>{run.name || '未命名推测'}</span>
          </nav>
          <h1 style={{ margin: 0 }}>{run.name || '未命名推测'}</h1>
          <p style={{ margin: '0.35rem 0 0' }}>
            {statusLabel(run.status)} · {modelName || '模型'} · {kindLabel(run.input_kind)}
            {processed != null ? ` · 处理 ${String(processed)} 张` : ''}
            。点图查看框与置信度。只读，不改工作区标注。
          </p>
        </div>
        {run.status === 'succeeded' ? (
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={is('export')}
            onClick={() =>
              void runAction('export', async () => {
                if (!runId) return
                try {
                  const headers: Record<string, string> = {}
                  const token = getToken()
                  if (token) headers.Authorization = `Bearer ${token}`
                  const res = await fetch(
                    `/api/v1/inference-runs/${runId}/export`,
                    { headers },
                  )
                  if (!res.ok) throw new Error(`导出失败（${res.status}）`)
                  const blob = await res.blob()
                  const url = URL.createObjectURL(blob)
                  const a = document.createElement('a')
                  a.href = url
                  a.download = `infer-${runId.slice(0, 8)}.csv`
                  a.click()
                  URL.revokeObjectURL(url)
                } catch (e) {
                  logError('infer_export_failed', e)
                  appToast.error(formatError(e))
                }
              })
            }
          >
            {is('export') ? '导出中…' : '导出 CSV'}
          </button>
        ) : null}
      </div>

      {summary && run.status === 'succeeded' ? (
        <section
          className="lt-panel"
          style={{ padding: '1rem', marginBottom: '1rem' }}
        >
          <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>统计</h2>
          <dl className="lt-infer-stats">
            <div>
              <dt>处理</dt>
              <dd>{processed ?? '—'}</dd>
            </div>
            <div>
              <dt>跳过</dt>
              <dd>{summary.skipped ?? 0}</dd>
            </div>
            <div>
              <dt>检测框</dt>
              <dd>{summary.boxCount ?? '—'}</dd>
            </div>
            <div>
              <dt>有框图</dt>
              <dd>{summary.imagesWithBoxes ?? '—'}</dd>
            </div>
            <div>
              <dt>空图</dt>
              <dd>{summary.emptyImages ?? '—'}</dd>
            </div>
            <div>
              <dt>均置信度</dt>
              <dd>
                {typeof summary.avgScore === 'number'
                  ? summary.avgScore.toFixed(3)
                  : '—'}
              </dd>
            </div>
            {summary.eval ? (
              <>
                <div>
                  <dt>精确率</dt>
                  <dd>
                    {typeof summary.eval.precision === 'number'
                      ? summary.eval.precision.toFixed(3)
                      : '—'}
                  </dd>
                </div>
                <div>
                  <dt>召回率</dt>
                  <dd>
                    {typeof summary.eval.recall === 'number'
                      ? summary.eval.recall.toFixed(3)
                      : '—'}
                  </dd>
                </div>
                <div>
                  <dt>F1</dt>
                  <dd>
                    {typeof summary.eval.f1 === 'number'
                      ? summary.eval.f1.toFixed(3)
                      : '—'}
                  </dd>
                </div>
              </>
            ) : null}
          </dl>
          {summary.eval ? (
            <p className="lt-infer-eval-note">
              对照数据集工作区标注（IoU ≥ {summary.eval.iou ?? 0.5}
              {summary.eval.imagesWithGt != null
                ? ` · ${summary.eval.imagesWithGt} 张有真值`
                : ''}
              ）。精确率 / 召回率 / F1 供汇报用；素材库推测无真值时不计算。
            </p>
          ) : run.input_kind !== 'dataset' ? (
            <p className="lt-infer-eval-note">
              当前输入不是数据集，无法对照标注计算精确率/召回率。要对齐指标请对已标注数据集做推测。
            </p>
          ) : (
            <p className="lt-infer-eval-note">
              数据集成员上没有可用检测框标注，精确率/召回率暂缺。
            </p>
          )}
          {byClass.length > 0 ? (
            <div className="lt-table-wrap" style={{ marginTop: 12 }}>
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>类别</th>
                    <th>检测框</th>
                    <th>出现图</th>
                    <th>均置信度</th>
                    <th>最低</th>
                    <th>最高</th>
                    {summary.eval ? (
                      <>
                        <th>精确率</th>
                        <th>召回率</th>
                        <th>F1</th>
                        <th>TP/FP/FN</th>
                      </>
                    ) : null}
                  </tr>
                </thead>
                <tbody>
                  {byClass.map((c) => (
                    <tr key={c.name}>
                      <td>{c.name}</td>
                      <td className="mono">{c.count}</td>
                      <td className="mono">{c.images ?? '—'}</td>
                      <td className="mono">
                        {typeof c.avgScore === 'number'
                          ? c.avgScore.toFixed(3)
                          : '—'}
                      </td>
                      <td className="mono">
                        {typeof c.minScore === 'number'
                          ? c.minScore.toFixed(3)
                          : '—'}
                      </td>
                      <td className="mono">
                        {typeof c.maxScore === 'number'
                          ? c.maxScore.toFixed(3)
                          : '—'}
                      </td>
                      {summary.eval ? (
                        <>
                          <td className="mono">
                            {typeof c.precision === 'number'
                              ? c.precision.toFixed(3)
                              : '—'}
                          </td>
                          <td className="mono">
                            {typeof c.recall === 'number'
                              ? c.recall.toFixed(3)
                              : '—'}
                          </td>
                          <td className="mono">
                            {typeof c.f1 === 'number' ? c.f1.toFixed(3) : '—'}
                          </td>
                          <td className="mono" style={{ fontSize: 12 }}>
                            {c.tp ?? 0}/{c.fp ?? 0}/{c.fn ?? 0}
                          </td>
                        </>
                      ) : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}

      {run.error_message ? (
        <p
          className="lt-panel"
          style={{
            padding: '0.85rem 1rem',
            marginBottom: '1rem',
            fontSize: 13,
            color: 'var(--lt-danger, #b33)',
          }}
        >
          {run.error_message}
        </p>
      ) : null}

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        {total === 0 ? (
          <StateBlock
            title={
              run.status === 'queued' || run.status === 'running'
                ? '推测进行中'
                : '暂无预测项'
            }
            description={
              run.status === 'succeeded'
                ? '输入中没有可推测的图片或抽帧。'
                : '完成后结果会出现在这里。'
            }
          />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={loading}
              unit="张"
              onPrev={() => void load(page - 1)}
              onNext={() => void load(page + 1)}
            />
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
                gap: 12,
              }}
            >
              {preds.map((p) => {
                const names = [
                  ...new Set(
                    p.shapes
                      .map((s) =>
                        typeof s.className === 'string' ? s.className : '',
                      )
                      .filter(Boolean),
                  ),
                ]
                return (
                  <button
                    key={p.id}
                    type="button"
                    className="lt-infer-card"
                    onClick={() => setOpenId(p.id)}
                  >
                    <div className="lt-infer-card-thumb">
                      <AuthImage
                        assetId={p.asset_id}
                        alt=""
                        className="lt-infer-thumb"
                      />
                    </div>
                    <div className="lt-infer-card-meta">
                      {p.shapes.length} 个框
                      {names.length ? ` · ${names.join('、')}` : ''}
                    </div>
                  </button>
                )
              })}
            </div>
          </>
        )}
      </section>
      {openItem ? (
        <PredInspect item={openItem} onClose={() => setOpenId(null)} />
      ) : null}
    </div>
  )
}

export function InferDetailPage() {
  const pp = useProjectPath()
  return (
    <RequireProject>
      <InferDetailInner />
    </RequireProject>
  )
}
