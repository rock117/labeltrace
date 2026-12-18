import { Fragment, useEffect, useRef, useState } from 'react'
import {
  Stage,
  Layer,
  Image as KonvaImage,
  Rect,
  Line,
  Circle,
  Transformer,
  Label,
  Tag,
  Text,
  Group,
} from 'react-konva'
import type Konva from 'konva'
import type { DatasetClass } from '../lib/types'
import type { AnnotationShape } from '../lib/annotationShapes'
import { screenToImage } from '../lib/imageCoords'
import type { AnnotationToolType } from './toolRegistry'
import { matchesAction, type ShortcutMap } from './shortcuts'

function resolveColor(cls: DatasetClass | undefined, fallbackIdx: number): string {
  if (cls?.color) return cls.color
  const el = document.documentElement
  const key = `--lt-class-${fallbackIdx % 12}`
  return getComputedStyle(el).getPropertyValue(key).trim() || '#0f766e'
}

/** OBB：沿 p1→p2 为长轴（w），垂直方向半宽为 halfH → h=2*halfH；angle 为度。 */
function obbFromAxis(
  p1: [number, number],
  p2: [number, number],
  halfH: number,
): { cx: number; cy: number; w: number; h: number; angle: number } {
  const dx = p2[0] - p1[0]
  const dy = p2[1] - p1[1]
  const len = Math.hypot(dx, dy)
  return {
    cx: (p1[0] + p2[0]) / 2,
    cy: (p1[1] + p2[1]) / 2,
    w: Math.max(2, len),
    h: Math.max(2, halfH * 2),
    angle: (Math.atan2(dy, dx) * 180) / Math.PI,
  }
}

function distPointToSegment(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax
  const dy = by - ay
  const len2 = dx * dx + dy * dy
  if (len2 < 1e-8) return Math.hypot(px - ax, py - ay)
  // 无限直线距离（定宽阶段跟指针垂直距离，不钳到线段）
  return Math.abs(dy * px - dx * py + bx * ay - by * ax) / Math.sqrt(len2)
}

type ObbDraft =
  | {
      phase: 'axis'
      p1: [number, number]
      p2: [number, number]
    }
  | {
      phase: 'width'
      p1: [number, number]
      p2: [number, number]
      halfH: number
    }

export type AssistOverlayItem = {
  type: string
  bbox?: number[]
  points?: number[][]
  cx?: number
  cy?: number
  w?: number
  h?: number
  angle?: number
  labelHint?: string
  classId?: string | null
  score?: number | null
}

type Props = {
  imageUrl: string
  naturalWidth: number
  naturalHeight: number
  shapes: AnnotationShape[]
  classes: DatasetClass[]
  activeClassId: string | null
  activeTool: AnnotationToolType
  readOnly?: boolean
  selectedIndex: number | null
  onSelect: (index: number | null) => void
  onChange: (shapes: AnnotationShape[]) => void
  brushWidth?: number
  /** 笔刷：绘制 / 擦除（擦碰到的 stroke） */
  brushMode?: 'paint' | 'erase'
  /** AI 自动标注叠层（虚线，不可编辑） */
  assistItems?: AssistOverlayItem[]
  /** 智能点选：点击发正点 */
  assistClickMode?: boolean
  onAssistPoint?: (x: number, y: number) => void
  /** 可配置快捷键（复位视图等）；缺省用内置默认 */
  shortcutMap?: ShortcutMap
  /** 快捷键弹层打开时不响应画布快捷键 */
  shortcutsUiOpen?: boolean
  /** 画布隐藏这些类别的已有标注（不删数据，仅不绘制/不可点选） */
  hiddenClassIds?: ReadonlySet<string>
}

export function AnnotatorCanvas({
  imageUrl,
  naturalWidth,
  naturalHeight,
  shapes,
  classes,
  activeClassId,
  activeTool,
  readOnly = false,
  selectedIndex,
  shortcutMap,
  shortcutsUiOpen = false,
  onSelect,
  onChange,
  brushWidth = 18,
  brushMode = 'paint',
  assistItems = [],
  assistClickMode = false,
  onAssistPoint,
  hiddenClassIds,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<Konva.Stage>(null)
  const [img, setImg] = useState<HTMLImageElement | null>(null)
  /** 以解码后的图片尺寸为准（asset.width/height 可能为空，不能用 640×480 假尺寸叠真实框） */
  const [imgSize, setImgSize] = useState<{ w: number; h: number } | null>(null)
  const [viewport, setViewport] = useState({ w: 640, h: 480 })
  const [fitScale, setFitScale] = useState(1)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const drawW =
    imgSize && imgSize.w > 0
      ? imgSize.w
      : naturalWidth > 0
        ? naturalWidth
        : 640
  const drawH =
    imgSize && imgSize.h > 0
      ? imgSize.h
      : naturalHeight > 0
        ? naturalHeight
        : 480
  const [spaceDown, setSpaceDown] = useState(false)
  const [panning, setPanning] = useState(false)
  const panLast = useRef<{ x: number; y: number } | null>(null)
  const [drawingRect, setDrawingRect] = useState<{
    x: number
    y: number
  } | null>(null)
  const [draftRect, setDraftRect] = useState<
    [number, number, number, number] | null
  >(null)
  /** OBB：先拖长轴，再移鼠标定宽度后单击确认 */
  const [obbDraft, setObbDraft] = useState<ObbDraft | null>(null)
  const [polyDraft, setPolyDraft] = useState<[number, number][]>([])
  const [polyCursor, setPolyCursor] = useState<[number, number] | null>(null)
  /** 贯穿图像 X/Y 的瞄准辅助线（图像坐标） */
  const [guidePt, setGuidePt] = useState<[number, number] | null>(null)
  const [hoverClose, setHoverClose] = useState(false)
  /** 关键点草稿：依次落点，Enter /「完成」提交为一组 */
  const [kptDraft, setKptDraft] = useState<
    Array<{ x: number; y: number; v: 0 | 1 | 2 }>
  >([])
  /** 末点到鼠标的橡皮筋（同多边形） */
  const [kptCursor, setKptCursor] = useState<[number, number] | null>(null)
  const [brushDraft, setBrushDraft] = useState<[number, number][] | null>(null)
  /** 多边形/关键点：当前正在编辑的顶点下标 */
  const [editPoint, setEditPoint] = useState<{
    shapeIndex: number
    pointIndex: number
  } | null>(null)
  const editPointRef = useRef(editPoint)
  const trRef = useRef<Konva.Transformer>(null)
  const nodeRefs = useRef<(Konva.Node | null)[]>([])
  const shapesRef = useRef(shapes)
  const viewScale = fitScale * zoom

  useEffect(() => {
    shapesRef.current = shapes
  }, [shapes])

  useEffect(() => {
    editPointRef.current = editPoint
  }, [editPoint])

  useEffect(() => {
    setEditPoint(null)
    setGuidePt(null)
  }, [selectedIndex, imageUrl])

  const byId = new Map(classes.map((c) => [c.id, c]))
  const canDraw =
    !readOnly &&
    (activeTool === 'mask' && brushMode === 'erase'
      ? true
      : Boolean(activeClassId)) &&
    activeTool !== 'classification' &&
    !spaceDown &&
    !panning

  const replaceShape = (index: number, next: AnnotationShape | null) => {
    const cur = shapesRef.current
    if (next == null) {
      onChange(cur.filter((_, j) => j !== index))
      if (selectedIndex === index) onSelect(null)
      setEditPoint(null)
      return
    }
    onChange(cur.map((s, j) => (j === index ? next : s)))
  }

  const eraseMasksAt = (ix: number, iy: number) => {
    const r = Math.max(2, brushWidth * 0.55)
    const r2 = r * r
    const cur = shapesRef.current
    let changed = false
    const next: AnnotationShape[] = []
    for (const s of cur) {
      if (s.type !== 'mask') {
        next.push(s)
        continue
      }
      const strokes = s.strokes.filter(
        (st) =>
          !st.points.some(([x, y]) => {
            const dx = x - ix
            const dy = y - iy
            return dx * dx + dy * dy <= r2
          }),
      )
      if (strokes.length !== s.strokes.length) changed = true
      if (strokes.length > 0) next.push({ ...s, strokes })
      else changed = true
    }
    if (changed) onChange(next)
  }

  useEffect(() => {
    const image = new window.Image()
    image.onload = () => {
      setImg(image)
      if (image.naturalWidth > 0 && image.naturalHeight > 0) {
        setImgSize({ w: image.naturalWidth, h: image.naturalHeight })
      }
    }
    setImg(null)
    setImgSize(null)
    image.src = imageUrl
  }, [imageUrl])

  useEffect(() => {
    const el = containerRef.current
    if (!el || !drawW || !drawH) return
    const fit = () => {
      const pad = 8
      const maxW = Math.max(320, el.clientWidth - pad)
      const maxH = Math.max(240, el.clientHeight - pad || window.innerHeight - 260)
      const fs = Math.min(maxW / drawW, maxH / drawH, 2)
      setViewport({ w: maxW, h: maxH })
      setFitScale(fs)
      setZoom(1)
      // 水平居中、垂直贴顶（画布很高时勿垂直居中把图顶到中间）
      setPan({
        x: (maxW - drawW * fs) / 2,
        y: pad,
      })
    }
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(el)
    return () => ro.disconnect()
  }, [drawW, drawH, imageUrl])

  useEffect(() => {
    setPolyDraft([])
    setPolyCursor(null)
    setHoverClose(false)
    setKptDraft([])
    setKptCursor(null)
    setBrushDraft(null)
    setDrawingRect(null)
    setDraftRect(null)
  }, [activeTool, imageUrl, activeClassId])

  useEffect(() => {
    const tr = trRef.current
    if (!tr) return
    const node =
      selectedIndex != null ? nodeRefs.current[selectedIndex] : null
    const shape = selectedIndex != null ? shapes[selectedIndex] : null
    const transformable =
      !readOnly &&
      node &&
      shape &&
      (shape.type === 'rect' || shape.type === 'obb')
    if (!transformable) {
      tr.nodes([])
      tr.getLayer()?.batchDraw()
      return
    }
    tr.nodes([node])
    tr.rotateEnabled(shape.type === 'obb')
    tr.getLayer()?.batchDraw()
  }, [selectedIndex, shapes, readOnly, viewScale, pan])

  const finishPolygon = () => {
    if (!activeClassId || polyDraft.length < 3) return
    onChange([
      ...shapes,
      { type: 'polygon', classId: activeClassId, points: polyDraft },
    ])
    setPolyDraft([])
    setPolyCursor(null)
    setHoverClose(false)
  }

  const cancelPolygon = () => {
    setPolyDraft([])
    setPolyCursor(null)
    setHoverClose(false)
  }

  const finishKeypoint = () => {
    if (!activeClassId || kptDraft.length < 1) return
    onChange([
      ...shapesRef.current,
      {
        type: 'keypoint',
        classId: activeClassId,
        points: kptDraft.map((p) => ({ ...p })),
      },
    ])
    setKptDraft([])
    setKptCursor(null)
    onSelect(shapesRef.current.length)
  }

  const cancelKeypoint = () => {
    setKptDraft([])
    setKptCursor(null)
  }

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (shortcutsUiOpen) return
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)
        return
      if (e.code === 'Space') {
        e.preventDefault()
        setSpaceDown(true)
      }
      if (e.key === 'Escape') {
        cancelPolygon()
        cancelKeypoint()
        setBrushDraft(null)
        setDrawingRect(null)
        setDraftRect(null)
        setObbDraft(null)
        setEditPoint(null)
        onSelect(null)
      }
      if (
        (e.key === 'Enter' || e.key === 'NumpadEnter') &&
        activeTool === 'obb' &&
        obbDraft?.phase === 'width' &&
        activeClassId
      ) {
        e.preventDefault()
        const { p1, p2, halfH } = obbDraft
        const geom = obbFromAxis(p1, p2, halfH)
        onChange([
          ...shapesRef.current,
          { type: 'obb', classId: activeClassId, ...geom },
        ])
        setObbDraft(null)
      }
      if (
        shortcutMap &&
        matchesAction(e, shortcutMap, 'edit.delete') &&
        editPointRef.current &&
        !readOnly
      ) {
        e.preventDefault()
        e.stopPropagation()
        const { shapeIndex, pointIndex } = editPointRef.current
        const s = shapesRef.current[shapeIndex]
        if (!s) return
        if (s.type === 'polygon') {
          if (s.points.length <= 3) {
            replaceShape(shapeIndex, null)
            return
          }
          replaceShape(shapeIndex, {
            ...s,
            points: s.points.filter((_, i) => i !== pointIndex),
          })
          setEditPoint(null)
          return
        }
        if (s.type === 'keypoint') {
          if (s.points.length <= 1) {
            replaceShape(shapeIndex, null)
            return
          }
          replaceShape(shapeIndex, {
            ...s,
            points: s.points.filter((_, i) => i !== pointIndex),
          })
          setEditPoint(null)
        }
        return
      }
      if (
        !shortcutMap &&
        (e.key === 'Backspace' || e.key === 'Delete') &&
        editPointRef.current &&
        !readOnly
      ) {
        e.preventDefault()
        e.stopPropagation()
        const { shapeIndex, pointIndex } = editPointRef.current
        const s = shapesRef.current[shapeIndex]
        if (!s) return
        if (s.type === 'polygon') {
          if (s.points.length <= 3) {
            replaceShape(shapeIndex, null)
            return
          }
          replaceShape(shapeIndex, {
            ...s,
            points: s.points.filter((_, i) => i !== pointIndex),
          })
          setEditPoint(null)
          return
        }
        if (s.type === 'keypoint') {
          if (s.points.length <= 1) {
            replaceShape(shapeIndex, null)
            return
          }
          replaceShape(shapeIndex, {
            ...s,
            points: s.points.filter((_, i) => i !== pointIndex),
          })
          setEditPoint(null)
        }
      }
      if (
        (e.key === 'Enter' || e.key === 'NumpadEnter') &&
        activeTool === 'polygon' &&
        polyDraft.length >= 3
      ) {
        e.preventDefault()
        finishPolygon()
      }
      if (
        (e.key === 'Enter' || e.key === 'NumpadEnter') &&
        activeTool === 'keypoint' &&
        kptDraft.length >= 1
      ) {
        e.preventDefault()
        finishKeypoint()
      }
      const fit =
        shortcutMap != null
          ? matchesAction(e, shortcutMap, 'view.fit')
          : (e.key === '0' || e.code === 'Digit0') && !e.ctrlKey && !e.metaKey
      if (fit) {
        e.preventDefault()
        const el = containerRef.current
        if (!el) return
        const maxW = Math.max(320, el.clientWidth - 8)
        const maxH = Math.max(240, el.clientHeight - 8 || window.innerHeight - 260)
        const fs = Math.min(maxW / drawW, maxH / drawH, 2)
        setFitScale(fs)
        setZoom(1)
        setPan({
          x: (maxW - drawW * fs) / 2,
          y: 8,
        })
      }
    }
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        setSpaceDown(false)
        setPanning(false)
        panLast.current = null
      }
    }
    // capture：顶点删除优先于页面级 Del 删整条
    window.addEventListener('keydown', onKeyDown, true)
    window.addEventListener('keyup', onKeyUp)
    return () => {
      window.removeEventListener('keydown', onKeyDown, true)
      window.removeEventListener('keyup', onKeyUp)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    activeTool,
    polyDraft,
    kptDraft,
    obbDraft,
    shortcutMap,
    shortcutsUiOpen,
    activeClassId,
    shapes,
    onChange,
    onSelect,
    drawW,
    drawH,
  ])

  useEffect(() => {
    if (activeTool !== 'obb') setObbDraft(null)
    if (activeTool !== 'keypoint') {
      setKptDraft([])
      setKptCursor(null)
    }
    if (activeTool !== 'polygon') {
      setPolyDraft([])
      setPolyCursor(null)
      setHoverClose(false)
    }
    if (activeTool !== 'rect') {
      setDrawingRect(null)
      setDraftRect(null)
    }
  }, [activeTool])

  const pointerImage = (): [number, number] | null => {
    const stage = stageRef.current
    if (!stage) return null
    const pos = stage.getPointerPosition()
    if (!pos) return null
    return screenToImage(pos.x, pos.y, pan, viewScale)
  }

  const nearFirstVertex = (ix: number, iy: number) => {
    if (polyDraft.length < 3) return false
    const [fx, fy] = polyDraft[0]
    const thresh = 12 / viewScale
    const dx = ix - fx
    const dy = iy - fy
    return dx * dx + dy * dy <= thresh * thresh
  }

  const hitUI = (e: Konva.KonvaEventObject<MouseEvent>) => {
    const kind = e.target.getClassName()
    return (
      kind === 'Transformer' ||
      kind === 'Label' ||
      kind === 'Tag' ||
      kind === 'Text'
    )
  }

  const onWheel = (e: Konva.KonvaEventObject<WheelEvent>) => {
    // Shift+滚轮：微调选中 OBB 角度（不缩放）
    if (
      e.evt.shiftKey &&
      !e.evt.ctrlKey &&
      !e.evt.metaKey &&
      !readOnly &&
      selectedIndex != null
    ) {
      const cur = shapes[selectedIndex]
      if (cur?.type === 'obb') {
        e.evt.preventDefault()
        const step = e.evt.deltaY > 0 ? 2 : -2
        onChange(
          shapes.map((s, i) =>
            i === selectedIndex && s.type === 'obb'
              ? { ...s, angle: s.angle + step }
              : s,
          ),
        )
        return
      }
    }
    // 与常见标注台一致：仅 Ctrl/⌘ + 滚轮缩放；裸滚轮不改视图（避免误触）
    if (!(e.evt.ctrlKey || e.evt.metaKey)) return
    e.evt.preventDefault()
    const stage = stageRef.current
    if (!stage) return
    const pointer = stage.getPointerPosition()
    if (!pointer) return
    const oldScale = viewScale
    const [mx, my] = screenToImage(pointer.x, pointer.y, pan, oldScale)
    const mousePointTo = { x: mx, y: my }
    const direction = e.evt.deltaY > 0 ? -1 : 1
    const factor = direction > 0 ? 1.12 : 1 / 1.12
    const nextZoom = Math.min(8, Math.max(0.25, zoom * factor))
    const nextScale = fitScale * nextZoom
    setZoom(nextZoom)
    setPan({
      x: pointer.x - mousePointTo.x * nextScale,
      y: pointer.y - mousePointTo.y * nextScale,
    })
  }

  const onMouseDown = (e: Konva.KonvaEventObject<MouseEvent>) => {
    const isMiddle = e.evt.button === 1
    if (spaceDown || isMiddle) {
      e.evt.preventDefault()
      setPanning(true)
      panLast.current = { x: e.evt.clientX, y: e.evt.clientY }
      return
    }
    if (hitUI(e)) return
    const imgPos = pointerImage()
    if (!imgPos) return
    const [ix, iy] = imgPos

    if (assistClickMode && !readOnly && onAssistPoint) {
      onAssistPoint(ix, iy)
      return
    }

    if (!canDraw || !activeClassId) return

    if (activeTool === 'obb') {
      // 定宽阶段：再点一下确认
      if (obbDraft?.phase === 'width') {
        const geom = obbFromAxis(obbDraft.p1, obbDraft.p2, obbDraft.halfH)
        onChange([
          ...shapes,
          { type: 'obb', classId: activeClassId, ...geom },
        ])
        setObbDraft(null)
        return
      }
      if (
        e.target.getClassName() === 'Rect' ||
        e.target.getClassName() === 'Group'
      ) {
        return
      }
      onSelect(null)
      setObbDraft({ phase: 'axis', p1: [ix, iy], p2: [ix, iy] })
      return
    }

    if (activeTool === 'rect') {
      if (
        e.target.getClassName() === 'Rect' ||
        e.target.getClassName() === 'Group'
      ) {
        return
      }
      onSelect(null)
      setDrawingRect({ x: ix, y: iy })
      setDraftRect([ix, iy, ix, iy])
      return
    }

    if (activeTool === 'polygon') {
      const name = e.target.name?.() ?? ''
      if (
        (e.target.getClassName() === 'Line' ||
          e.target.getClassName() === 'Circle') &&
        !name.startsWith('poly-draft')
      ) {
        return
      }
      onSelect(null)
      if (name === 'poly-draft-0' || nearFirstVertex(ix, iy)) {
        finishPolygon()
        return
      }
      setPolyDraft((prev) => [...prev, [ix, iy]])
      return
    }

    if (activeTool === 'keypoint') {
      const cls = e.target.getClassName?.() ?? ''
      // 点在已有关键点上：交给选中/拖点，不往草稿里加
      if (cls === 'Circle' || cls === 'Group') {
        return
      }
      onSelect(null)
      setEditPoint(null)
      setKptDraft((prev) => [...prev, { x: ix, y: iy, v: 2 }])
      return
    }

    if (activeTool === 'mask') {
      onSelect(null)
      setEditPoint(null)
      if (brushMode === 'erase') {
        eraseMasksAt(ix, iy)
        setBrushDraft([[ix, iy]])
        return
      }
      if (!activeClassId) return
      setBrushDraft([[ix, iy]])
    }
  }

  const onMouseMove = (e: Konva.KonvaEventObject<MouseEvent>) => {
    if (panning && panLast.current) {
      const dx = e.evt.clientX - panLast.current.x
      const dy = e.evt.clientY - panLast.current.y
      panLast.current = { x: e.evt.clientX, y: e.evt.clientY }
      setPan((p) => ({ x: p.x + dx, y: p.y + dy }))
      setGuidePt(null)
      return
    }
    const imgPos = pointerImage()
    if (!imgPos) {
      setGuidePt(null)
      return
    }
    const [ix, iy] = imgPos
    setGuidePt([ix, iy])

    if (activeTool === 'polygon' && polyDraft.length > 0) {
      setPolyCursor([ix, iy])
    }
    if (activeTool === 'keypoint' && kptDraft.length > 0) {
      setKptCursor([ix, iy])
    }
    if (drawingRect) {
      setDraftRect([drawingRect.x, drawingRect.y, ix, iy])
    }
    if (obbDraft?.phase === 'axis') {
      setObbDraft({ phase: 'axis', p1: obbDraft.p1, p2: [ix, iy] })
    } else if (obbDraft?.phase === 'width') {
      const halfH = Math.max(
        2,
        distPointToSegment(
          ix,
          iy,
          obbDraft.p1[0],
          obbDraft.p1[1],
          obbDraft.p2[0],
          obbDraft.p2[1],
        ),
      )
      setObbDraft({ ...obbDraft, halfH })
    }
    if (brushDraft) {
      if (brushMode === 'erase' && activeTool === 'mask') {
        eraseMasksAt(ix, iy)
      }
      setBrushDraft((prev) => (prev ? [...prev, [ix, iy]] : prev))
    }
  }

  const finishBrush = () => {
    if (!brushDraft) {
      setBrushDraft(null)
      return
    }
    if (brushMode === 'erase') {
      setBrushDraft(null)
      return
    }
    if (!activeClassId || brushDraft.length < 1) {
      setBrushDraft(null)
      return
    }
    onChange([
      ...shapesRef.current,
      {
        type: 'mask',
        classId: activeClassId,
        strokes: [{ points: brushDraft, width: brushWidth }],
      },
    ])
    setBrushDraft(null)
  }

  const onMouseUp = () => {
    if (panning) {
      setPanning(false)
      panLast.current = null
      return
    }
    if (brushDraft) {
      finishBrush()
      return
    }
    // OBB：松手锁定长轴，进入定宽
    if (obbDraft?.phase === 'axis') {
      const { p1, p2 } = obbDraft
      const len = Math.hypot(p2[0] - p1[0], p2[1] - p1[1])
      if (len < 8) {
        setObbDraft(null)
        return
      }
      const halfH = Math.max(4, len * 0.06)
      setObbDraft({ phase: 'width', p1, p2, halfH })
      return
    }
    if (!drawingRect || !draftRect || !activeClassId) {
      setDrawingRect(null)
      setDraftRect(null)
      return
    }
    const [x1s, y1s, x2s, y2s] = draftRect
    const x1 = Math.min(x1s, x2s)
    const y1 = Math.min(y1s, y2s)
    const x2 = Math.max(x1s, x2s)
    const y2 = Math.max(y1s, y2s)
    setDrawingRect(null)
    setDraftRect(null)
    if (x2 - x1 < 4 || y2 - y1 < 4) return
    onChange([
      ...shapes,
      { type: 'rect', classId: activeClassId, bbox: [x1, y1, x2, y2] },
    ])
  }

  const updateRect = (index: number, node: Konva.Rect) => {
    const sx = node.x()
    const sy = node.y()
    const sw = node.width() * node.scaleX()
    const sh = node.height() * node.scaleY()
    node.scaleX(1)
    node.scaleY(1)
    onChange(
      shapes.map((s, i) =>
        i === index && s.type === 'rect'
          ? {
              ...s,
              bbox: [sx, sy, sx + sw, sy + sh] as [
                number,
                number,
                number,
                number,
              ],
            }
          : s,
      ),
    )
  }

  const updateObb = (index: number, node: Konva.Rect) => {
    const s = shapes[index]
    if (!s || s.type !== 'obb') return
    const w = node.width() * node.scaleX()
    const h = node.height() * node.scaleY()
    node.scaleX(1)
    node.scaleY(1)
    onChange(
      shapes.map((item, i) =>
        i === index && item.type === 'obb'
          ? {
              ...item,
              cx: node.x(),
              cy: node.y(),
              w: Math.max(2, w),
              h: Math.max(2, h),
              angle: node.rotation(),
            }
          : item,
      ),
    )
  }

  const activeCls = activeClassId ? byId.get(activeClassId) : undefined
  const activeIdx = classes.findIndex((c) => c.id === activeClassId)
  const activeColor = resolveColor(activeCls, activeIdx >= 0 ? activeIdx : 0)

  const showAxisGuide =
    !readOnly &&
    !spaceDown &&
    !panning &&
    (assistClickMode ||
      activeTool === 'rect' ||
      activeTool === 'polygon' ||
      activeTool === 'obb' ||
      activeTool === 'keypoint')

  const cursor =
    spaceDown || panning
      ? panning
        ? 'grabbing'
        : 'grab'
      : readOnly || activeTool === 'classification'
        ? 'default'
        : activeTool === 'mask' && !assistClickMode
          ? 'cell'
          : showAxisGuide
            ? 'none'
            : 'crosshair'

  const strokeScreen = (n: number) => n / viewScale

  return (
    <div
      ref={containerRef}
      style={{
        width: '100%',
        height: '100%',
        minHeight: 320,
        overflow: 'hidden',
        position: 'relative',
      }}
    >
      {activeTool === 'polygon' && !readOnly && polyDraft.length > 0 ? (
        <div
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            flexWrap: 'wrap',
            marginBottom: 8,
            fontSize: 13,
            color: 'var(--lt-fg-muted)',
          }}
        >
          <span>
            已点 {polyDraft.length} 个角
            {polyDraft.length >= 3
              ? ' · 悬停起点变红后单击闭合，或 Enter /「完成」'
              : ' · 至少 3 点才能闭合'}
          </span>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={polyDraft.length < 3}
            onClick={finishPolygon}
          >
            完成
          </button>
          <button type="button" className="lt-btn" onClick={cancelPolygon}>
            取消
          </button>
        </div>
      ) : null}
      {activeTool === 'keypoint' && !readOnly && kptDraft.length > 0 ? (
        <div
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            flexWrap: 'wrap',
            marginBottom: 8,
            fontSize: 13,
            color: 'var(--lt-fg-muted)',
          }}
        >
          <span>
            已点 {kptDraft.length} 个关键点 · Enter /「完成」提交本组 · Esc
            取消
          </span>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            onClick={finishKeypoint}
          >
            完成
          </button>
          <button type="button" className="lt-btn" onClick={cancelKeypoint}>
            取消
          </button>
        </div>
      ) : null}
      {activeTool === 'obb' && !readOnly && obbDraft ? (
        <div
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            flexWrap: 'wrap',
            marginBottom: 8,
            fontSize: 13,
            color: 'var(--lt-fg-muted)',
          }}
        >
          <span>
            {obbDraft.phase === 'axis'
              ? '沿物体长边拖出轴线，松手锁定方向'
              : '移动鼠标定宽度，单击或 Enter 确认 · Esc 取消'}
          </span>
          <button
            type="button"
            className="lt-btn"
            onClick={() => setObbDraft(null)}
          >
            取消
          </button>
        </div>
      ) : null}
      <div className="lt-annotate-zoom-hud" aria-hidden>
        {Math.round(zoom * 100)}% · Ctrl+滚轮缩放
        {activeTool === 'obb' ||
        (selectedIndex != null && shapes[selectedIndex]?.type === 'obb')
          ? ' · Shift+滚轮调角度'
          : ''}{' '}
        · 空格/中键平移 · 0 复位
      </div>
      <Stage
        ref={stageRef}
        width={viewport.w}
        height={viewport.h}
        onWheel={onWheel}
        onMouseDown={onMouseDown}
        onMousemove={onMouseMove}
        onMouseup={onMouseUp}
        onDblClick={() => {
          if (activeTool === 'polygon' && polyDraft.length >= 3) {
            finishPolygon()
          } else if (activeTool === 'keypoint' && kptDraft.length >= 1) {
            finishKeypoint()
          }
        }}
        onMouseLeave={() => {
          setGuidePt(null)
          if (panning) {
            setPanning(false)
            panLast.current = null
          } else if (brushDraft) finishBrush()
          else onMouseUp()
        }}
        style={{
          background: 'var(--lt-bg-muted)',
          borderRadius: 8,
          cursor,
        }}
      >
        <Layer>
          <Group x={pan.x} y={pan.y} scaleX={viewScale} scaleY={viewScale}>
            {img ? (
              <KonvaImage image={img} width={drawW} height={drawH} />
            ) : null}

            {assistItems.map((s, i) => {
              const dash = [6 / viewScale, 4 / viewScale]
              const color = '#c2410c'
              if (s.type === 'classification') {
                return null
              }
              if (s.type === 'polygon' && s.points && s.points.length >= 3) {
                const flat = s.points.flat()
                return (
                  <Line
                    key={`assist-poly-${i}`}
                    points={flat}
                    closed
                    stroke={color}
                    strokeWidth={strokeScreen(2)}
                    strokeScaleEnabled={false}
                    dash={dash}
                    listening={false}
                  />
                )
              }
              if (
                s.type === 'obb' &&
                s.cx != null &&
                s.cy != null &&
                s.w != null &&
                s.h != null
              ) {
                return (
                  <Rect
                    key={`assist-obb-${i}`}
                    x={s.cx}
                    y={s.cy}
                    width={s.w}
                    height={s.h}
                    offsetX={s.w / 2}
                    offsetY={s.h / 2}
                    rotation={s.angle ?? 0}
                    stroke={color}
                    strokeWidth={strokeScreen(2)}
                    strokeScaleEnabled={false}
                    dash={dash}
                    fill={`${color}22`}
                    listening={false}
                  />
                )
              }
              const bbox = s.bbox
              if (!bbox || bbox.length < 4) return null
              const [x1, y1, x2, y2] = bbox
              return (
                <Rect
                  key={`assist-rect-${i}`}
                  x={x1}
                  y={y1}
                  width={x2 - x1}
                  height={y2 - y1}
                  stroke={color}
                  strokeWidth={strokeScreen(2)}
                  strokeScaleEnabled={false}
                  dash={dash}
                  fill={`${color}22`}
                  listening={false}
                />
              )
            })}

            {shapes.map((s, i) => {
              if (hiddenClassIds?.has(s.classId)) {
                nodeRefs.current[i] = null
                return null
              }
              const cls = byId.get(s.classId)
              const idx = classes.findIndex((c) => c.id === s.classId)
              const color = resolveColor(cls, idx >= 0 ? idx : i)
              const label = cls?.name ?? s.classId.slice(0, 8)
              const selected = selectedIndex === i

              if (s.type === 'rect') {
                const [x1, y1, x2, y2] = s.bbox
                return (
                  <Fragment key={i}>
                    <Rect
                      ref={(node) => {
                        nodeRefs.current[i] = node
                      }}
                      x={x1}
                      y={y1}
                      width={x2 - x1}
                      height={y2 - y1}
                      stroke={color}
                      strokeWidth={selected ? strokeScreen(3) : strokeScreen(2)}
                      strokeScaleEnabled={false}
                      fill={`${color}33`}
                      draggable={!readOnly && !spaceDown}
                      onClick={(ev) => {
                        ev.cancelBubble = true
                        if (!readOnly) onSelect(i)
                      }}
                      onTap={(ev) => {
                        ev.cancelBubble = true
                        if (!readOnly) onSelect(i)
                      }}
                      onDragEnd={(ev) => updateRect(i, ev.target as Konva.Rect)}
                      onTransformEnd={(ev) =>
                        updateRect(i, ev.target as Konva.Rect)
                      }
                    />
                    <Label x={x1} y={Math.max(0, y1 - 18 / viewScale)}>
                      <Tag fill={color} opacity={0.9} />
                      <Text
                        text={label}
                        fontSize={11 / viewScale}
                        fill="#fff"
                        padding={3 / viewScale}
                        fontFamily="ui-sans-serif, system-ui"
                      />
                    </Label>
                  </Fragment>
                )
              }

              if (s.type === 'polygon') {
                const flat = s.points.flatMap(([x, y]) => [x, y])
                return (
                  <Fragment key={i}>
                    <Line
                      ref={(node) => {
                        nodeRefs.current[i] = node
                      }}
                      points={flat}
                      closed
                      stroke={color}
                      strokeWidth={selected ? strokeScreen(3) : strokeScreen(2)}
                      strokeScaleEnabled={false}
                      fill={`${color}44`}
                      draggable={!readOnly && selected && !spaceDown}
                      onClick={(ev) => {
                        ev.cancelBubble = true
                        if (!readOnly) {
                          onSelect(i)
                          setEditPoint(null)
                        }
                      }}
                      onDragEnd={(ev) => {
                        const node = ev.target
                        const dx = node.x()
                        const dy = node.y()
                        node.position({ x: 0, y: 0 })
                        if (dx === 0 && dy === 0) return
                        const cur = shapesRef.current[i]
                        if (!cur || cur.type !== 'polygon') return
                        replaceShape(i, {
                          ...cur,
                          points: cur.points.map(
                            ([x, y]) => [x + dx, y + dy] as [number, number],
                          ),
                        })
                      }}
                    />
                    {selected && !readOnly
                      ? s.points.map(([px, py], pi) => {
                          const hot =
                            editPoint?.shapeIndex === i &&
                            editPoint.pointIndex === pi
                          return (
                            <Circle
                              key={`pv-${i}-${pi}`}
                              x={px}
                              y={py}
                              radius={(hot ? 7 : 5) / viewScale}
                              fill={hot ? '#fff' : color}
                              stroke={hot ? color : '#fff'}
                              strokeWidth={2 / viewScale}
                              draggable={!spaceDown}
                              onMouseDown={(ev) => {
                                ev.cancelBubble = true
                                setEditPoint({ shapeIndex: i, pointIndex: pi })
                              }}
                              onClick={(ev) => {
                                ev.cancelBubble = true
                                onSelect(i)
                                setEditPoint({ shapeIndex: i, pointIndex: pi })
                              }}
                              onDragMove={(ev) => {
                                const nx = ev.target.x()
                                const ny = ev.target.y()
                                const cur = shapesRef.current[i]
                                if (!cur || cur.type !== 'polygon') return
                                // 拖动中即时反馈（不进 undo 栈外层；松手一次 onChange）
                                const pts = cur.points.map((p, j) =>
                                  j === pi
                                    ? ([nx, ny] as [number, number])
                                    : p,
                                )
                                const line = nodeRefs.current[i] as Konva.Line | null
                                if (line) {
                                  line.points(pts.flatMap((p) => p))
                                  line.getLayer()?.batchDraw()
                                }
                              }}
                              onDragEnd={(ev) => {
                                const nx = ev.target.x()
                                const ny = ev.target.y()
                                const cur = shapesRef.current[i]
                                if (!cur || cur.type !== 'polygon') return
                                replaceShape(i, {
                                  ...cur,
                                  points: cur.points.map((p, j) =>
                                    j === pi
                                      ? ([nx, ny] as [number, number])
                                      : p,
                                  ),
                                })
                                setEditPoint({ shapeIndex: i, pointIndex: pi })
                              }}
                              onDblClick={(ev) => {
                                ev.cancelBubble = true
                                const cur = shapesRef.current[i]
                                if (!cur || cur.type !== 'polygon') return
                                if (cur.points.length <= 3) {
                                  replaceShape(i, null)
                                  return
                                }
                                replaceShape(i, {
                                  ...cur,
                                  points: cur.points.filter((_, j) => j !== pi),
                                })
                                setEditPoint(null)
                              }}
                            />
                          )
                        })
                      : null}
                    <Label
                      x={s.points[0][0]}
                      y={Math.max(0, s.points[0][1] - 18 / viewScale)}
                    >
                      <Tag fill={color} opacity={0.9} />
                      <Text
                        text={label}
                        fontSize={11 / viewScale}
                        fill="#fff"
                        padding={3 / viewScale}
                      />
                    </Label>
                  </Fragment>
                )
              }

              if (s.type === 'obb') {
                return (
                  <Fragment key={i}>
                    <Rect
                      ref={(node) => {
                        nodeRefs.current[i] = node
                      }}
                      x={s.cx}
                      y={s.cy}
                      width={s.w}
                      height={s.h}
                      offsetX={s.w / 2}
                      offsetY={s.h / 2}
                      rotation={s.angle}
                      stroke={color}
                      strokeWidth={selected ? strokeScreen(3) : strokeScreen(2)}
                      strokeScaleEnabled={false}
                      fill={`${color}33`}
                      draggable={!readOnly && !spaceDown}
                      onClick={(ev) => {
                        ev.cancelBubble = true
                        if (!readOnly) onSelect(i)
                      }}
                      onDragEnd={(ev) => updateObb(i, ev.target as Konva.Rect)}
                      onTransformEnd={(ev) =>
                        updateObb(i, ev.target as Konva.Rect)
                      }
                    />
                    <Label
                      x={s.cx - 20 / viewScale}
                      y={Math.max(0, s.cy - s.h * 0.5 - 18 / viewScale)}
                    >
                      <Tag fill={color} opacity={0.9} />
                      <Text
                        text={label}
                        fontSize={11 / viewScale}
                        fill="#fff"
                        padding={3 / viewScale}
                      />
                    </Label>
                  </Fragment>
                )
              }

              if (s.type === 'keypoint') {
                return (
                  <Group
                    key={i}
                    ref={(node) => {
                      nodeRefs.current[i] = node
                    }}
                    onClick={(ev) => {
                      ev.cancelBubble = true
                      if (!readOnly) {
                        onSelect(i)
                        setEditPoint(null)
                      }
                    }}
                  >
                    {s.points.length > 1 ? (
                      <Line
                        points={s.points.flatMap((p) => [p.x, p.y])}
                        stroke={color}
                        strokeWidth={strokeScreen(1.5)}
                        strokeScaleEnabled={false}
                        dash={[4 / viewScale, 4 / viewScale]}
                      />
                    ) : null}
                    {s.points.map((p, pi) => {
                      const hot =
                        editPoint?.shapeIndex === i &&
                        editPoint.pointIndex === pi
                      return (
                        <Circle
                          key={pi}
                          x={p.x}
                          y={p.y}
                          radius={(hot ? 7 : selected ? 6 : 5) / viewScale}
                          fill={hot ? '#fff' : color}
                          stroke={hot ? color : '#fff'}
                          strokeWidth={(hot ? 2 : 1) / viewScale}
                          draggable={!readOnly && !spaceDown}
                          onMouseDown={(ev) => {
                            if (readOnly) return
                            ev.cancelBubble = true
                            onSelect(i)
                            setEditPoint({ shapeIndex: i, pointIndex: pi })
                          }}
                          onDragEnd={(ev) => {
                            if (readOnly) return
                            const nx = ev.target.x()
                            const ny = ev.target.y()
                            const cur = shapesRef.current[i]
                            if (!cur || cur.type !== 'keypoint') return
                            replaceShape(i, {
                              ...cur,
                              points: cur.points.map((pt, j) =>
                                j === pi ? { ...pt, x: nx, y: ny } : pt,
                              ),
                            })
                            setEditPoint({ shapeIndex: i, pointIndex: pi })
                          }}
                          onDblClick={(ev) => {
                            if (readOnly) return
                            ev.cancelBubble = true
                            const cur = shapesRef.current[i]
                            if (!cur || cur.type !== 'keypoint') return
                            if (cur.points.length <= 1) {
                              replaceShape(i, null)
                              return
                            }
                            replaceShape(i, {
                              ...cur,
                              points: cur.points.filter((_, j) => j !== pi),
                            })
                            setEditPoint(null)
                          }}
                        />
                      )
                    })}
                    <Label
                      x={s.points[0].x}
                      y={Math.max(0, s.points[0].y - 18 / viewScale)}
                    >
                      <Tag fill={color} opacity={0.9} />
                      <Text
                        text={label}
                        fontSize={11 / viewScale}
                        fill="#fff"
                        padding={3 / viewScale}
                      />
                    </Label>
                  </Group>
                )
              }

              if (s.type === 'mask') {
                return (
                  <Group
                    key={i}
                    ref={(node) => {
                      nodeRefs.current[i] = node
                    }}
                    onClick={(ev) => {
                      ev.cancelBubble = true
                      if (!readOnly) onSelect(i)
                    }}
                  >
                    {s.strokes.map((st, si) => (
                      <Line
                        key={si}
                        points={st.points.flatMap(([x, y]) => [x, y])}
                        stroke={color}
                        strokeWidth={st.width}
                        lineCap="round"
                        lineJoin="round"
                        opacity={selected ? 0.85 : 0.65}
                        tension={0.2}
                      />
                    ))}
                  </Group>
                )
              }

              nodeRefs.current[i] = null
              return null
            })}

            {polyDraft.length > 0 ? (
              <Line
                points={[
                  ...polyDraft.flatMap(([x, y]) => [x, y]),
                  ...(polyCursor ? [polyCursor[0], polyCursor[1]] : []),
                ]}
                stroke={activeColor}
                strokeWidth={strokeScreen(1.5)}
                strokeScaleEnabled={false}
                dash={[6 / viewScale, 4 / viewScale]}
              />
            ) : null}
            {polyDraft.map(([x, y], i) => {
              const isFirst = i === 0
              const canClose = polyDraft.length >= 3 && isFirst
              const hot = canClose && hoverClose
              return (
                <Circle
                  key={`pd-${i}`}
                  name={`poly-draft-${i}`}
                  x={x}
                  y={y}
                  radius={(hot ? 10 : 4) / viewScale}
                  fill={hot ? '#dc2626' : activeColor}
                  stroke={hot ? '#fff' : undefined}
                  strokeWidth={hot ? 2 / viewScale : 0}
                  hitStrokeWidth={canClose ? 16 / viewScale : 0}
                  onMouseEnter={() => {
                    if (canClose) setHoverClose(true)
                  }}
                  onMouseLeave={() => setHoverClose(false)}
                  onMouseDown={(ev) => {
                    if (!canClose) return
                    ev.cancelBubble = true
                    finishPolygon()
                  }}
                />
              )
            })}

            {kptDraft.length > 0 ? (
              <>
                <Line
                  points={[
                    ...kptDraft.flatMap((p) => [p.x, p.y]),
                    ...(kptCursor ? [kptCursor[0], kptCursor[1]] : []),
                  ]}
                  stroke={activeColor}
                  strokeWidth={strokeScreen(1.5)}
                  strokeScaleEnabled={false}
                  dash={[6 / viewScale, 4 / viewScale]}
                  listening={false}
                  opacity={0.55}
                />
                {kptDraft.map((p, i) => (
                  <Fragment key={`kd-${i}`}>
                    <Circle
                      name={`kpt-draft-${i}`}
                      x={p.x}
                      y={p.y}
                      radius={5 / viewScale}
                      fill={activeColor}
                      stroke="#fff"
                      strokeWidth={1.5 / viewScale}
                      listening={false}
                    />
                    <Label
                      x={p.x + 6 / viewScale}
                      y={p.y - 14 / viewScale}
                      listening={false}
                    >
                      <Tag fill={activeColor} opacity={0.85} />
                      <Text
                        text={String(i + 1)}
                        fontSize={10 / viewScale}
                        fill="#fff"
                        padding={2 / viewScale}
                      />
                    </Label>
                  </Fragment>
                ))}
              </>
            ) : null}

            {brushDraft && brushDraft.length > 0 ? (
              <Line
                points={brushDraft.flatMap(([x, y]) => [x, y])}
                stroke={brushMode === 'erase' ? '#ef4444' : activeColor}
                strokeWidth={brushWidth}
                lineCap="round"
                lineJoin="round"
                opacity={brushMode === 'erase' ? 0.35 : 0.7}
                dash={brushMode === 'erase' ? [8, 6] : undefined}
              />
            ) : null}

            {draftRect ? (
              <Rect
                x={Math.min(draftRect[0], draftRect[2])}
                y={Math.min(draftRect[1], draftRect[3])}
                width={Math.abs(draftRect[2] - draftRect[0])}
                height={Math.abs(draftRect[3] - draftRect[1])}
                stroke={activeColor}
                dash={[4 / viewScale, 4 / viewScale]}
                strokeWidth={strokeScreen(1.5)}
                strokeScaleEnabled={false}
              />
            ) : null}

            {obbDraft ? (
              <>
                <Line
                  points={[
                    obbDraft.p1[0],
                    obbDraft.p1[1],
                    obbDraft.p2[0],
                    obbDraft.p2[1],
                  ]}
                  stroke={activeColor}
                  strokeWidth={strokeScreen(2)}
                  strokeScaleEnabled={false}
                  dash={[6 / viewScale, 4 / viewScale]}
                  listening={false}
                />
                <Circle
                  x={obbDraft.p1[0]}
                  y={obbDraft.p1[1]}
                  radius={4 / viewScale}
                  fill={activeColor}
                  listening={false}
                />
                <Circle
                  x={obbDraft.p2[0]}
                  y={obbDraft.p2[1]}
                  radius={4 / viewScale}
                  fill={activeColor}
                  listening={false}
                />
                {(() => {
                  const halfH =
                    obbDraft.phase === 'width'
                      ? obbDraft.halfH
                      : Math.max(
                          3,
                          Math.hypot(
                            obbDraft.p2[0] - obbDraft.p1[0],
                            obbDraft.p2[1] - obbDraft.p1[1],
                          ) * 0.04,
                        )
                  const geom = obbFromAxis(obbDraft.p1, obbDraft.p2, halfH)
                  if (geom.w < 4) return null
                  return (
                    <Rect
                      x={geom.cx}
                      y={geom.cy}
                      width={geom.w}
                      height={geom.h}
                      offsetX={geom.w / 2}
                      offsetY={geom.h / 2}
                      rotation={geom.angle}
                      stroke={activeColor}
                      dash={[4 / viewScale, 4 / viewScale]}
                      strokeWidth={strokeScreen(1.5)}
                      strokeScaleEnabled={false}
                      fill={`${activeColor}22`}
                      listening={false}
                    />
                  )
                })()}
              </>
            ) : null}

            {/* 贯穿整图的 X/Y 准线（对齐 Roboflow 画框瞄准） */}
            {showAxisGuide && guidePt ? (
              <>
                <Line
                  points={[0, guidePt[1], drawW, guidePt[1]]}
                  stroke="rgba(255,255,255,0.55)"
                  strokeWidth={strokeScreen(1)}
                  strokeScaleEnabled={false}
                  listening={false}
                />
                <Line
                  points={[0, guidePt[1], drawW, guidePt[1]]}
                  stroke="rgba(15,23,42,0.45)"
                  strokeWidth={strokeScreen(1)}
                  strokeScaleEnabled={false}
                  dash={[6 / viewScale, 4 / viewScale]}
                  listening={false}
                />
                <Line
                  points={[guidePt[0], 0, guidePt[0], drawH]}
                  stroke="rgba(255,255,255,0.55)"
                  strokeWidth={strokeScreen(1)}
                  strokeScaleEnabled={false}
                  listening={false}
                />
                <Line
                  points={[guidePt[0], 0, guidePt[0], drawH]}
                  stroke="rgba(15,23,42,0.45)"
                  strokeWidth={strokeScreen(1)}
                  strokeScaleEnabled={false}
                  dash={[6 / viewScale, 4 / viewScale]}
                  listening={false}
                />
              </>
            ) : null}

            {!readOnly ? (
              <Transformer
                ref={trRef}
                rotateEnabled={false}
                ignoreStroke
                boundBoxFunc={(oldBox, newBox) =>
                  newBox.width < 4 || newBox.height < 4 ? oldBox : newBox
                }
              />
            ) : null}
          </Group>
        </Layer>
      </Stage>
    </div>
  )
}

export function classColorCss(cls: DatasetClass | undefined, idx: number): string {
  if (cls?.color) return cls.color
  return `var(--lt-class-${((idx % 12) + 12) % 12})`
}
