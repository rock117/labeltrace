import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import {
  parseAnnotationItems,
  shapeSummary,
  type AnnotationShape,
} from '../lib/annotationShapes'
import { memberStatusLabel, normalizeAnnStatus } from '../lib/annStatus'
import { formatError } from '../hooks/useAsync'
import { logError } from '../lib/log'
import type { Annotation, DatasetAsset, DatasetClass } from '../lib/types'
import { AuthImage } from './AuthImage'
import { CloseIcon } from './CloseIcon'
import { LoadingBlock, StateBlock } from './StateBlock'

type Props = {
  open: boolean
  datasetId: string
  member: DatasetAsset | null
  classes: DatasetClass[]
  annotateTo: string
  canPrev: boolean
  canNext: boolean
  onPrev: () => void
  onNext: () => void
  onClose: () => void
}

type Fit = { left: number; top: number; w: number; h: number }

function containFit(
  naturalW: number,
  naturalH: number,
  boxW: number,
  boxH: number,
): Fit {
  if (naturalW <= 0 || naturalH <= 0 || boxW <= 0 || boxH <= 0) {
    return { left: 0, top: 0, w: boxW, h: boxH }
  }
  const scale = Math.min(boxW / naturalW, boxH / naturalH)
  const w = naturalW * scale
  const h = naturalH * scale
  return { left: (boxW - w) / 2, top: (boxH - h) / 2, w, h }
}

function classMeta(
  classes: DatasetClass[],
  classId: string,
): { name: string; color: string } {
  const index = classes.findIndex((c) => c.id === classId)
  const cls = index >= 0 ? classes[index] : undefined
  const fallback =
    getComputedStyle(document.documentElement)
      .getPropertyValue(`--lt-class-${(index >= 0 ? index : 0) % 12}`)
      .trim() || '#0f766e'
  return {
    name: cls?.name ?? classId.slice(0, 8),
    color: cls?.color || fallback,
  }
}

/**
 * 数据集成员只读详情弹框：可拖动；上一张/下一张；不进标注台。
 */
export function DatasetMemberDetailModal({
  open,
  datasetId,
  member,
  classes,
  annotateTo,
  canPrev,
  canNext,
  onPrev,
  onNext,
  onClose,
}: Props) {
  const stageRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<{
    startX: number
    startY: number
    origX: number
    origY: number
  } | null>(null)
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [fit, setFit] = useState<Fit>({ left: 0, top: 0, w: 0, h: 0 })
  const [shapes, setShapes] = useState<AnnotationShape[]>([])
  const [annMeta, setAnnMeta] = useState<Annotation | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      setPos({ x: 0, y: 0 })
      return
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)
        return
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
        return
      }
      if (e.key === 'ArrowLeft' && canPrev) {
        e.preventDefault()
        onPrev()
      }
      if (e.key === 'ArrowRight' && canNext) {
        e.preventDefault()
        onNext()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose, onPrev, onNext, canPrev, canNext])

  const assetId = member?.asset_id
  useEffect(() => {
    if (!open || !assetId) {
      setShapes([])
      setAnnMeta(null)
      setLoadError(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setLoadError(null)
    void (async () => {
      try {
        const ann = await api<Annotation>(
          `/v1/datasets/${datasetId}/assets/${assetId}/annotation`,
        )
        if (cancelled) return
        setAnnMeta(ann)
        setShapes(parseAnnotationItems(ann.shapes?.items))
      } catch (err) {
        logError('dataset_member_detail_annotation_failed', err, {
          datasetId,
          assetId,
        })
        if (!cancelled) {
          setLoadError(formatError(err))
          setShapes([])
          setAnnMeta(null)
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [open, datasetId, assetId])

  useLayoutEffect(() => {
    const el = stageRef.current
    if (!el || natural.w <= 0 || !open) return
    const sync = () => {
      const r = el.getBoundingClientRect()
      setFit(containFit(natural.w, natural.h, r.width, r.height))
    }
    sync()
    const ro = new ResizeObserver(sync)
    ro.observe(el)
    return () => ro.disconnect()
  }, [natural.w, natural.h, open, assetId])

  useEffect(() => {
    if (!open) return
    const onMove = (e: MouseEvent) => {
      const d = dragRef.current
      if (!d) return
      setPos({
        x: d.origX + (e.clientX - d.startX),
        y: d.origY + (e.clientY - d.startY),
      })
    }
    const onUp = () => {
      dragRef.current = null
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [open])

  if (!open || !member) return null

  const status =
    normalizeAnnStatus(member.annotation_status) ??
    (annMeta?.updated_at ? normalizeAnnStatus(annMeta.status) : null)
  const statusLabel = memberStatusLabel(status ?? 'none')
  const rejectReason = member.reject_reason || annMeta?.reject_reason || null
  const hasAnn =
    Boolean(annMeta?.updated_at) ||
    shapes.length > 0 ||
    Boolean(member.annotation_status) ||
    Boolean(member.preview_shapes?.length)
  const originLabel = member.assist_accepted
    ? member.assist_model_name
      ? `自动标注 · ${member.assist_model_name}`
      : '自动标注'
    : hasAnn
      ? '人工标注'
      : '未标注'
  const sx = (x: number) => fit.left + (x / natural.w) * fit.w
  const sy = (y: number) => fit.top + (y / natural.h) * fit.h

  return (
    <div className="lt-ds-member-detail-root" role="presentation">
      <button
        type="button"
        className="lt-ds-member-detail-backdrop"
        aria-label="关闭详情"
        onClick={onClose}
      />
      <div
        className="lt-ds-member-detail-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="lt-ds-member-detail-title"
        style={{ transform: `translate(${pos.x}px, ${pos.y}px)` }}
      >
        <header
          className="lt-ds-member-detail-head"
          title="按住拖动窗口"
          onMouseDown={(e) => {
            if (e.button !== 0) return
            const t = e.target as HTMLElement
            if (t.closest('button, a, input, select, textarea')) return
            e.preventDefault()
            dragRef.current = {
              startX: e.clientX,
              startY: e.clientY,
              origX: pos.x,
              origY: pos.y,
            }
          }}
        >
          <div className="lt-ds-member-detail-titles">
            <h2 id="lt-ds-member-detail-title" title={member.filename}>
              {member.filename}
            </h2>
            <p className="lt-ds-member-detail-meta">
              <span
                className={
                  member.assist_accepted
                    ? 'lt-ds-member-detail-origin auto'
                    : hasAnn
                      ? 'lt-ds-member-detail-origin manual'
                      : 'lt-ds-member-detail-origin none'
                }
                title={
                  member.assist_accepted
                    ? '曾接受 AI 预测写入工作区标注'
                    : hasAnn
                      ? '工作区标注非 AI 采纳路径（含手绘/导入等）'
                      : '尚无工作区标注'
                }
              >
                {originLabel}
              </span>
              {' · '}
              {statusLabel}
              {' · '}
              {member.assignee_username || '未分配'}
              {shapes.length > 0 ? ` · ${shapes.length} 条标注` : ''}
              {' · 拖动标题栏可移动'}
            </p>
          </div>
          <div className="lt-ds-member-detail-actions">
            <button
              type="button"
              className="lt-btn"
              disabled={!canPrev}
              title="上一张（←）"
              onClick={onPrev}
            >
              上一张
            </button>
            <button
              type="button"
              className="lt-btn"
              disabled={!canNext}
              title="下一张（→）"
              onClick={onNext}
            >
              下一张
            </button>
            <Link to={annotateTo} className="lt-btn lt-btn-primary">
              在标注台打开
            </Link>
            <button
              type="button"
              className="lt-modal-close"
              aria-label="关闭"
              title="关闭"
              onClick={onClose}
            >
              <CloseIcon />
            </button>
          </div>
        </header>

        {rejectReason ? (
          <p className="lt-ds-member-detail-reject" title={rejectReason}>
            驳回原因：{rejectReason}
          </p>
        ) : null}

        <div className="lt-ds-member-detail-body">
          <div ref={stageRef} className="lt-ds-member-detail-stage">
            <AuthImage
              assetId={member.asset_id}
              alt={member.filename}
              className="lt-ds-member-detail-img"
              onLoadNatural={(w, h) => setNatural({ w, h })}
            />
            {fit.w > 0 && natural.w > 0 && shapes.length > 0 ? (
              <svg
                className="lt-ds-member-detail-overlay"
                width="100%"
                height="100%"
                aria-hidden
              >
                {shapes.map((s, i) => {
                  const { color, name } = classMeta(classes, s.classId)
                  if (s.type === 'rect') {
                    const [x1, y1, x2, y2] = s.bbox
                    return (
                      <g key={i}>
                        <rect
                          x={sx(x1)}
                          y={sy(y1)}
                          width={sx(x2) - sx(x1)}
                          height={sy(y2) - sy(y1)}
                          fill={`${color}33`}
                          stroke={color}
                          strokeWidth={2}
                        />
                        <title>{name}</title>
                      </g>
                    )
                  }
                  if (s.type === 'polygon') {
                    const points = s.points
                      .map(([x, y]) => `${sx(x)},${sy(y)}`)
                      .join(' ')
                    return (
                      <polygon
                        key={i}
                        points={points}
                        fill={`${color}44`}
                        stroke={color}
                        strokeWidth={2}
                      >
                        <title>{name}</title>
                      </polygon>
                    )
                  }
                  if (s.type === 'obb') {
                    const rad = (s.angle * Math.PI) / 180
                    const cos = Math.cos(rad)
                    const sin = Math.sin(rad)
                    const hw = s.w / 2
                    const hh = s.h / 2
                    const corners: [number, number][] = [
                      [-hw, -hh],
                      [hw, -hh],
                      [hw, hh],
                      [-hw, hh],
                    ].map(([lx, ly]) => [
                      s.cx + lx * cos - ly * sin,
                      s.cy + lx * sin + ly * cos,
                    ])
                    const points = corners
                      .map(([x, y]) => `${sx(x)},${sy(y)}`)
                      .join(' ')
                    return (
                      <polygon
                        key={i}
                        points={points}
                        fill={`${color}33`}
                        stroke={color}
                        strokeWidth={2}
                      >
                        <title>{name}</title>
                      </polygon>
                    )
                  }
                  if (s.type === 'keypoint') {
                    return (
                      <g key={i}>
                        {s.points.map((p, j) => (
                          <circle
                            key={j}
                            cx={sx(p.x)}
                            cy={sy(p.y)}
                            r={4}
                            fill={color}
                            stroke="#fff"
                            strokeWidth={1}
                          />
                        ))}
                        <title>{name}</title>
                      </g>
                    )
                  }
                  if (s.type === 'mask') {
                    return (
                      <g key={i} opacity={0.75}>
                        {s.strokes.map((st, j) => (
                          <polyline
                            key={j}
                            points={st.points
                              .map(([x, y]) => `${sx(x)},${sy(y)}`)
                              .join(' ')}
                            fill="none"
                            stroke={color}
                            strokeWidth={Math.max(
                              2,
                              st.width * (fit.w / natural.w),
                            )}
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        ))}
                        <title>{name}</title>
                      </g>
                    )
                  }
                  return null
                })}
              </svg>
            ) : null}
            {loading ? (
              <div className="lt-ds-member-detail-stage-busy">
                <LoadingBlock label="加载标注…" />
              </div>
            ) : null}
          </div>

          <div className="lt-ds-member-detail-side">
            <h3>标注列表</h3>
            {loadError ? (
              <StateBlock title="加载失败" description={loadError} />
            ) : loading ? (
              <p className="lt-ds-member-detail-empty">加载中…</p>
            ) : shapes.length === 0 ? (
              <p className="lt-ds-member-detail-empty">本图暂无标注</p>
            ) : (
              <ul className="lt-ds-member-detail-list">
                {shapes.map((s, i) => {
                  const { name, color } = classMeta(classes, s.classId)
                  return (
                    <li key={i}>
                      <span
                        className="lt-ds-member-detail-swatch"
                        style={{ background: color }}
                        aria-hidden
                      />
                      <span className="lt-ds-member-detail-row">
                        <strong>{name}</strong>
                        <span>{shapeSummary(s)}</span>
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
