import type { ReactNode } from 'react'
import { useLayoutEffect, useRef, useState } from 'react'
import { AuthImage } from './AuthImage'
import type { DatasetPreviewShape } from '../lib/types'

const FALLBACK_COLOR = '#0f766e'
const LABEL_CHIP_CAP = 4

type Props = {
  assetId: string
  filename: string
  previewShapes?: DatasetPreviewShape[]
  badges?: ReactNode
}

type Fit = { left: number; top: number; w: number; h: number }

function shapeId(s: DatasetPreviewShape): string {
  return s.classId || s.class_id || ''
}

function shapeName(s: DatasetPreviewShape): string {
  return s.className || s.class_name || '类别'
}

function shapeColor(s: DatasetPreviewShape): string {
  return s.color || FALLBACK_COLOR
}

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

/**
 * 数据集成员缩略图：contain 铺图 + 预览框/类名角标。
 * bbox 为原图像素；按 object-fit:contain 的 letterbox 换算到容器。
 */
export function DatasetMemberThumb({
  assetId,
  filename,
  previewShapes = [],
  badges,
}: Props) {
  const mediaRef = useRef<HTMLSpanElement>(null)
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [fit, setFit] = useState<Fit>({ left: 0, top: 0, w: 0, h: 0 })

  useLayoutEffect(() => {
    const el = mediaRef.current
    if (!el || natural.w <= 0) return
    const sync = () => {
      const r = el.getBoundingClientRect()
      setFit(containFit(natural.w, natural.h, r.width, r.height))
    }
    sync()
    const ro = new ResizeObserver(sync)
    ro.observe(el)
    return () => ro.disconnect()
  }, [natural.w, natural.h])

  const boxes = previewShapes.filter(
    (s) => Array.isArray(s.bbox) && s.bbox.length >= 4,
  )
  const labelOrder: DatasetPreviewShape[] = []
  const seen = new Set<string>()
  for (const s of previewShapes) {
    const id = shapeId(s)
    const key = id || shapeName(s)
    if (seen.has(key)) continue
    seen.add(key)
    labelOrder.push(s)
    if (labelOrder.length >= LABEL_CHIP_CAP) break
  }

  return (
    <span ref={mediaRef} className="lt-ds-pic-media">
      <AuthImage
        assetId={assetId}
        alt={filename}
        className="lt-ds-pic-img-contain"
        onLoadNatural={(w, h) => setNatural({ w, h })}
      />
      {fit.w > 0 && natural.w > 0
        ? boxes.map((s, i) => {
            const [x1, y1, x2, y2] = s.bbox as number[]
            const color = shapeColor(s)
            return (
              <span
                key={`${shapeId(s)}-${i}`}
                className="lt-ds-pic-box"
                style={{
                  left: fit.left + (x1 / natural.w) * fit.w,
                  top: fit.top + (y1 / natural.h) * fit.h,
                  width: ((x2 - x1) / natural.w) * fit.w,
                  height: ((y2 - y1) / natural.h) * fit.h,
                  borderColor: color,
                }}
              />
            )
          })
        : null}
      {badges}
      {labelOrder.length > 0 ? (
        <span className="lt-ds-pic-labels">
          {labelOrder.map((s, i) => (
            <span
              key={`${shapeId(s)}-lab-${i}`}
              className="lt-ds-pic-label"
              style={{ background: shapeColor(s) }}
              title={shapeName(s)}
            >
              {shapeName(s)}
            </span>
          ))}
          {previewShapes.length > labelOrder.length ? (
            <span className="lt-ds-pic-label lt-ds-pic-label-more">
              +{previewShapes.length - labelOrder.length}
            </span>
          ) : null}
        </span>
      ) : null}
    </span>
  )
}
