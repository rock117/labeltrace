import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { DatasetClass } from '../lib/types'
import type { AnnotationShape } from '../lib/annotationShapes'
import type { AnnotationToolType } from './toolRegistry'
import { classColorCss } from './AnnotatorCanvas'

const ROW_H = 34
const OVERSCAN = 8

type Props = {
  classes: DatasetClass[]
  shapes: AnnotationShape[]
  activeTool: AnnotationToolType
  selectedShape: number | null
  activeClassId: string | null
  editLocked: boolean
  onPick: (classId: string) => void
}

type Row = { cls: DatasetClass; index: number }

/**
 * 类别侧栏：筛选 + 虚拟列表，避免千级按钮一次挂满 DOM。
 */
export function ClassPickerList({
  classes,
  shapes,
  activeTool,
  selectedShape,
  activeClassId,
  editLocked,
  onPick,
}: Props) {
  const [q, setQ] = useState('')
  const scrollerRef = useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = useState(0)
  const [viewH, setViewH] = useState(320)

  const taggedIds = useMemo(() => {
    const s = new Set<string>()
    for (const sh of shapes) {
      if (sh.type === 'classification') s.add(sh.classId)
    }
    return s
  }, [shapes])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const out: Row[] = []
    for (let i = 0; i < classes.length; i++) {
      const cls = classes[i]!
      if (needle && !cls.name.toLowerCase().includes(needle)) continue
      out.push({ cls, index: i })
    }
    return out
  }, [classes, q])

  useEffect(() => {
    const el = scrollerRef.current
    if (!el) return
    const sync = () => setViewH(el.clientHeight || 320)
    sync()
    const ro = new ResizeObserver(sync)
    ro.observe(el)
    return () => ro.disconnect()
  }, [filtered.length])

  useEffect(() => {
    const el = scrollerRef.current
    if (el) el.scrollTop = 0
    setScrollTop(0)
  }, [q])

  const onScroll = useCallback(() => {
    const el = scrollerRef.current
    if (el) setScrollTop(el.scrollTop)
  }, [])

  const start = Math.max(0, Math.floor(scrollTop / ROW_H) - OVERSCAN)
  const visible = Math.ceil(viewH / ROW_H) + OVERSCAN * 2
  const end = Math.min(filtered.length, start + visible)
  const slice = filtered.slice(start, end)

  const selectedClassId =
    selectedShape != null ? (shapes[selectedShape]?.classId ?? null) : null

  return (
    <div className="lt-annotate-class-picker">
      <input
        className="lt-input lt-annotate-class-filter"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={`筛选类别（共 ${classes.length}）`}
        aria-label="筛选类别"
      />
      {filtered.length === 0 ? (
        <p
          style={{
            margin: '6px 0 0',
            color: 'var(--lt-fg-subtle)',
            fontSize: 12,
          }}
        >
          无匹配类别
        </p>
      ) : (
        <div
          ref={scrollerRef}
          className="lt-annotate-class-list"
          onScroll={onScroll}
        >
          <div
            className="lt-annotate-class-virtual"
            style={{ height: filtered.length * ROW_H }}
          >
            {slice.map((row, j) => {
              const abs = start + j
              const { cls, index } = row
              const tagged = taggedIds.has(cls.id)
              const active =
                activeTool === 'classification'
                  ? tagged
                  : selectedShape != null
                    ? selectedClassId === cls.id
                    : activeClassId === cls.id
              return (
                <button
                  key={cls.id}
                  type="button"
                  className={`lt-btn lt-annotate-class${active ? ' active' : ''}`}
                  disabled={editLocked}
                  style={{
                    borderLeft: `3px solid ${classColorCss(cls, index)}`,
                    top: abs * ROW_H,
                  }}
                  onClick={() => !editLocked && onPick(cls.id)}
                >
                  <span className="mono" style={{ opacity: 0.7 }}>
                    {index + 1}
                  </span>{' '}
                  {cls.name}
                  {activeTool === 'classification' && tagged ? (
                    <span style={{ marginLeft: 'auto', fontSize: 12 }}>✓</span>
                  ) : null}
                </button>
              )
            })}
          </div>
        </div>
      )}
      {q.trim() ? (
        <p className="lt-annotate-class-filter-meta">
          显示 {filtered.length} / {classes.length}
        </p>
      ) : null}
    </div>
  )
}
