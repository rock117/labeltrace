/** 整图来源由当前几何 origin 派生；缺字段显示「来源未记录」。 */

import type { AnnotationShape } from './annotationShapes'

export type ImageOriginKind =
  | 'unlabeled'
  | 'empty'
  | 'manual'
  | 'assist'
  | 'import'
  | 'mixed'
  | 'unknown'

export type ImageOriginView = {
  kind: ImageOriginKind
  label: string
  modelNames: string[]
  css: 'none' | 'manual' | 'auto' | 'import' | 'mixed' | 'unknown'
}

const ORIGINS = new Set(['manual', 'assist', 'import'])

export function deriveImageOrigin(opts: {
  hasAnnotation: boolean
  shapes: AnnotationShape[]
}): ImageOriginView {
  if (!opts.hasAnnotation) {
    return { kind: 'unlabeled', label: '未标注', modelNames: [], css: 'none' }
  }
  if (opts.shapes.length === 0) {
    return { kind: 'empty', label: '无目标', modelNames: [], css: 'none' }
  }
  const origins = new Set<string>()
  const modelNames: string[] = []
  const seen = new Set<string>()
  let missing = false
  for (const s of opts.shapes) {
    if (!s.origin || !ORIGINS.has(s.origin)) {
      missing = true
      continue
    }
    origins.add(s.origin)
    if (s.origin === 'assist') {
      const name = (s.assistModelName || s.assistModelId || '').trim()
      if (name && !seen.has(name)) {
        seen.add(name)
        modelNames.push(name)
      }
    }
  }
  if (missing && origins.size === 0) {
    return {
      kind: 'unknown',
      label: '来源未记录',
      modelNames: [],
      css: 'unknown',
    }
  }
  if (missing || origins.size > 1) {
    const extra = modelNames.length ? ` · ${modelNames.join('、')}` : ''
    return {
      kind: 'mixed',
      label: `混合标注${extra}`,
      modelNames,
      css: 'mixed',
    }
  }
  const only = [...origins][0]
  if (only === 'assist') {
    const extra = modelNames.length ? ` · ${modelNames.join('、')}` : ''
    return {
      kind: 'assist',
      label: `自动标注${extra}`,
      modelNames,
      css: 'auto',
    }
  }
  if (only === 'import') {
    return { kind: 'import', label: '导入标注', modelNames: [], css: 'import' }
  }
  return { kind: 'manual', label: '人工标注', modelNames: [], css: 'manual' }
}

export function formatAnnTime(raw: string | null | undefined): string {
  if (!raw) return '—'
  const d = new Date(raw)
  if (Number.isNaN(d.getTime())) return raw
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function shapeOriginHint(s: AnnotationShape): string {
  if (s.origin === 'assist') {
    const name = (s.assistModelName || s.assistModelId || '').trim()
    return name ? `自动 · ${name}` : '自动标注'
  }
  if (s.origin === 'import') return '导入'
  if (s.origin === 'manual') return '人工'
  return '来源未记录'
}
