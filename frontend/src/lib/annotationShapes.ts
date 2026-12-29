/** 标注 shape 联合类型与解析（与后端 Registry 对齐）。 */

export type RectShape = {
  type: 'rect'
  classId: string
  bbox: [number, number, number, number]
}

export type PolygonShape = {
  type: 'polygon'
  classId: string
  points: [number, number][]
}

export type ObbShape = {
  type: 'obb'
  classId: string
  cx: number
  cy: number
  w: number
  h: number
  angle: number
}

export type KeypointShape = {
  type: 'keypoint'
  classId: string
  points: Array<{ x: number; y: number; v?: 0 | 1 | 2 }>
}

export type MaskStroke = {
  points: [number, number][]
  width: number
}

export type MaskShape = {
  type: 'mask'
  classId: string
  strokes: MaskStroke[]
}

export type ClassificationShape = {
  type: 'classification'
  classId: string
}

export type ShapeOrigin = 'manual' | 'assist' | 'import'

export type ShapeProvenance = {
  id?: string
  origin?: ShapeOrigin
  assistModelId?: string | null
  assistModelName?: string | null
}

export type AnnotationShape = (
  | RectShape
  | PolygonShape
  | ObbShape
  | KeypointShape
  | MaskShape
  | ClassificationShape
) &
  ShapeProvenance

export type AnnotationShapesPayload = {
  format: 'xyxy_abs' | 'image_abs'
  items: AnnotationShape[]
}

export const ANNOTATION_TYPE_OPTIONS: {
  type: AnnotationShape['type']
  label: string
  hint: string
}[] = [
  { type: 'rect', label: '检测框', hint: '拖拽画出矩形' },
  {
    type: 'polygon',
    label: '多边形',
    hint: '单击加点闭合；选中后可拖顶点/整体，双击顶点删除',
  },
  {
    type: 'mask',
    label: '笔刷',
    hint: '按住拖动画笔；可切换橡皮擦除笔画',
  },
  {
    type: 'keypoint',
    label: '关键点',
    hint: '依次单击落点，Enter 或「完成」提交本组；Esc 取消；可拖点，双击删点',
  },
  { type: 'obb', label: '旋转框', hint: '拖拽画框，选中后可旋转' },
  { type: 'classification', label: '整图分类', hint: '在右侧点选类别标签' },
]

function num(v: unknown): number | null {
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function asXy(raw: unknown): [number, number] | null {
  if (!Array.isArray(raw) || raw.length < 2) return null
  const x = num(raw[0])
  const y = num(raw[1])
  if (x == null || y == null) return null
  return [x, y]
}

function readProvenance(o: Record<string, unknown>): ShapeProvenance {
  const out: ShapeProvenance = {}
  if (typeof o.id === 'string' && o.id.trim()) out.id = o.id.trim()
  if (o.origin === 'manual' || o.origin === 'assist' || o.origin === 'import') {
    out.origin = o.origin
  }
  if (typeof o.assistModelId === 'string' && o.assistModelId.trim()) {
    out.assistModelId = o.assistModelId.trim()
  } else if (o.assistModelId === null) {
    out.assistModelId = null
  }
  if (typeof o.assistModelName === 'string' && o.assistModelName.trim()) {
    out.assistModelName = o.assistModelName.trim()
  } else if (o.assistModelName === null) {
    out.assistModelName = null
  }
  return out
}

function withProvenance<T extends AnnotationShape>(
  shape: T,
  o: Record<string, unknown>,
): T {
  return { ...shape, ...readProvenance(o) }
}

/** 粘贴/新画：去掉稳定 id 与来源，保存时由服务端记为人工。 */
export function asNewManualShape(s: AnnotationShape): AnnotationShape {
  const next = cloneShape(s)
  delete next.id
  delete next.origin
  delete next.assistModelId
  delete next.assistModelName
  return next
}

export function parseAnnotationItems(raw: unknown): AnnotationShape[] {
  if (!Array.isArray(raw)) return []
  const out: AnnotationShape[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const o = item as Record<string, unknown>
    const type = o.type
    const classId = typeof o.classId === 'string' ? o.classId : null
    if (!classId) continue
    if (type === 'rect') {
      const bbox = o.bbox
      if (!Array.isArray(bbox) || bbox.length < 4) continue
      const b = bbox.map(num)
      if (b.some((v) => v == null)) continue
      out.push(
        withProvenance(
          {
            type: 'rect',
            classId,
            bbox: [b[0]!, b[1]!, b[2]!, b[3]!],
          },
          o,
        ),
      )
      continue
    }
    if (type === 'polygon') {
      if (!Array.isArray(o.points) || o.points.length < 3) continue
      const points: [number, number][] = []
      for (const p of o.points) {
        const xy = asXy(p)
        if (!xy) break
        points.push(xy)
      }
      if (points.length >= 3) {
        out.push(withProvenance({ type: 'polygon', classId, points }, o))
      }
      continue
    }
    if (type === 'obb') {
      const cx = num(o.cx)
      const cy = num(o.cy)
      const w = num(o.w)
      const h = num(o.h)
      const angle = num(o.angle)
      if (
        cx == null ||
        cy == null ||
        w == null ||
        h == null ||
        angle == null ||
        w <= 0 ||
        h <= 0
      ) {
        continue
      }
      out.push(
        withProvenance({ type: 'obb', classId, cx, cy, w, h, angle }, o),
      )
      continue
    }
    if (type === 'keypoint') {
      if (!Array.isArray(o.points) || o.points.length < 1) continue
      const points: KeypointShape['points'] = []
      for (const p of o.points) {
        if (p && typeof p === 'object' && !Array.isArray(p)) {
          const r = p as Record<string, unknown>
          const x = num(r.x)
          const y = num(r.y)
          if (x == null || y == null) continue
          const pt: { x: number; y: number; v?: 0 | 1 | 2 } = { x, y }
          if (r.v === 0 || r.v === 1 || r.v === 2) pt.v = r.v
          points.push(pt)
        } else {
          const xy = asXy(p)
          if (xy) points.push({ x: xy[0], y: xy[1] })
        }
      }
      if (points.length >= 1) {
        out.push(withProvenance({ type: 'keypoint', classId, points }, o))
      }
      continue
    }
    if (type === 'mask') {
      if (!Array.isArray(o.strokes) || o.strokes.length < 1) continue
      const strokes: MaskStroke[] = []
      for (const s of o.strokes) {
        if (!s || typeof s !== 'object') continue
        const r = s as Record<string, unknown>
        if (!Array.isArray(r.points) || r.points.length < 1) continue
        const points: [number, number][] = []
        for (const p of r.points) {
          const xy = asXy(p)
          if (xy) points.push(xy)
        }
        const width = num(r.width) ?? 12
        if (points.length >= 1 && width > 0) strokes.push({ points, width })
      }
      if (strokes.length >= 1) {
        out.push(withProvenance({ type: 'mask', classId, strokes }, o))
      }
      continue
    }
    if (type === 'classification') {
      out.push(withProvenance({ type: 'classification', classId }, o))
    }
  }
  return out
}

export function shapesKey(items: AnnotationShape[]): string {
  return JSON.stringify(items)
}

export function cloneShape(s: AnnotationShape): AnnotationShape {
  return JSON.parse(JSON.stringify(s)) as AnnotationShape
}

export function cloneShapes(items: AnnotationShape[]): AnnotationShape[] {
  return items.map(cloneShape)
}

/** 粘贴时轻微偏移，避免完全重叠；classification 不偏移。 */
export function offsetShape(
  s: AnnotationShape,
  dx: number,
  dy: number,
): AnnotationShape {
  if (s.type === 'rect') {
    const [x1, y1, x2, y2] = s.bbox
    return { ...s, bbox: [x1 + dx, y1 + dy, x2 + dx, y2 + dy] }
  }
  if (s.type === 'polygon') {
    return {
      ...s,
      points: s.points.map(([x, y]) => [x + dx, y + dy] as [number, number]),
    }
  }
  if (s.type === 'obb') {
    return { ...s, cx: s.cx + dx, cy: s.cy + dy }
  }
  if (s.type === 'keypoint') {
    return {
      ...s,
      points: s.points.map((p) => ({ ...p, x: p.x + dx, y: p.y + dy })),
    }
  }
  if (s.type === 'mask') {
    return {
      ...s,
      strokes: s.strokes.map((st) => ({
        ...st,
        points: st.points.map(
          ([x, y]) => [x + dx, y + dy] as [number, number],
        ),
      })),
    }
  }
  return cloneShape(s)
}

export function shapeSummary(s: AnnotationShape): string {
  if (s.type === 'rect') {
    return `框 [${s.bbox.map((n) => Math.round(n)).join(', ')}]`
  }
  if (s.type === 'polygon') return `多边形 ${s.points.length} 点`
  if (s.type === 'obb') {
    return `旋转框 ${Math.round(s.w)}×${Math.round(s.h)} ∠${Math.round(s.angle)}°`
  }
  if (s.type === 'keypoint') return `关键点 ×${s.points.length}`
  if (s.type === 'mask') {
    const n = s.strokes.reduce((a, st) => a + st.points.length, 0)
    return `笔刷 ${s.strokes.length} 笔 / ${n} 点`
  }
  return '整图分类'
}
