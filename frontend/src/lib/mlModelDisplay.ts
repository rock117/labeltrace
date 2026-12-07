import type { MlModel } from './types'

/** 权重文件扩展名（不含点），如 pt / rknn / dxnn。 */
export function modelFormatExt(m: Pick<MlModel, 'format' | 'files'>): string {
  const weights = m.files?.find((f) => f.kind === 'weights') || m.files?.[0]
  const fromFile = weights?.filename?.match(/\.([A-Za-z0-9]+)$/)
  if (fromFile) return fromFile[1].toLowerCase()
  const fmt = (m.format || '').trim().toLowerCase()
  if (fmt && fmt !== 'bin') return fmt.replace(/^\./, '')
  return ''
}

/** 展示名始终带扩展名，便于区分 pt / rknn / dxnn 等。 */
export function modelDisplayName(m: Pick<MlModel, 'name' | 'format' | 'files'>): string {
  const base = (m.name || '').trim() || '未命名模型'
  const ext = modelFormatExt(m)
  if (!ext) return base
  const lower = base.toLowerCase()
  if (lower.endsWith(`.${ext}`)) return base
  return `${base}.${ext}`
}
