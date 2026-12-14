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
 * 整图分类对齐 Roboflow / Label Studio：图面保持干净，已选类在列表顶部钉住并强高亮。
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

  const isClassify = activeTool === 'classification'

  const taggedIds = useMemo(() => {
    const s = new Set<string>()
    for (const sh of shapes) {
      if (sh.type === 'classification') s.add(sh.classId)
    }
    return s
  }, [shapes])

  const taggedRows = useMemo(() => {
    const out: Row[] = []
    for (let i = 0; i < classes.length; i++) {
      const cls = classes[i]!
      if (taggedIds.has(cls.id)) out.push({ cls, index: i })
    }
    return out
  }, [classes, taggedIds])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const out: Row[] = []
    for (let i = 0; i < classes.length; i++) {
      const cls = classes[i]!
      if (needle && !cls.name.toLowerCase().includes(needle)) continue
      out.push({ cls, index: i })
    }
    // 无筛选时：已选类置顶（千级词表时仍能一眼看到本图标签）
    if (!needle && (isClassify || taggedIds.size > 0)) {
      out.sort((a, b) => {
        const at = taggedIds.has(a.cls.id) ? 0 : 1
        const bt = taggedIds.has(b.cls.id) ? 0 : 1
        if (at !== bt) return at - bt
        return a.index - b.index
      })
    }
    return out
  }, [classes, q, isClassify, taggedIds])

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
      {taggedRows.length > 0 ? (
        <div className="lt-annotate-class-tagged" aria-label="本图已选整图标签">
          <div className="lt-annotate-class-tagged-head">
            本图已选 · {taggedRows.length}
          </div>
          <ul className="lt-annotate-class-tagged-list">
            {taggedRows.map(({ cls, index }) => (
              <li key={cls.id}>
                <button
                  type="button"
                  className="lt-annotate-class-tagged-chip"
                  style={{
                    ['--lt-chip-color' as string]: classColorCss(cls, index),
                  }}
                  disabled={editLocked || !isClassify}
                  title={
                    isClassify && !editLocked
                      ? `再次点击可取消「${cls.name}」`
                      : cls.name
                  }
                  onClick={() => {
                    if (!editLocked && isClassify) onPick(cls.id)
                  }}
                >
                  <span
                    className="lt-annotate-class-tagged-swatch"
                    aria-hidden
                  />
                  <span className="lt-annotate-class-tagged-name">
                    {cls.name}
                  </span>
                  {isClassify && !editLocked ? (
                    <span className="lt-annotate-class-tagged-x" aria-hidden>
                      ×
                    </span>
                  ) : null}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : isClassify ? (
        <p className="lt-annotate-class-tagged-empty">
          尚未标注 · 在下方点选类别
        </p>
      ) : null}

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
                isClassify
                  ? tagged
                  : selectedShape != null
                    ? selectedClassId === cls.id
                    : activeClassId === cls.id
              return (
                <button
                  key={cls.id}
                  type="button"
                  className={`lt-btn lt-annotate-class${active ? ' active' : ''}${
                    isClassify && tagged ? ' tagged' : ''
                  }`}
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
                  {isClassify && tagged ? (
                    <span className="lt-annotate-class-check" aria-hidden>
                      ✓
                    </span>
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
