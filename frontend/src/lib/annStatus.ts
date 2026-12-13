/** 工作标注状态：draft | in_review | ready（发版只认 ready）。 */

export type AnnStatus = 'draft' | 'in_review' | 'ready'
export type MemberAnnStatus = AnnStatus | 'none'
/** 胶片筛选；todo_annotate=未处理+未驳回草稿；rejected=驳回待改 */
export type MemberFilter =
  | 'all'
  | MemberAnnStatus
  | 'todo_annotate'
  | 'rejected'
export type ReviewMode = 'off' | 'on'

const MEMBER_FILTERS = new Set<string>([
  'all',
  'none',
  'draft',
  'in_review',
  'ready',
  'todo_annotate',
  'rejected',
])

export function parseMemberFilter(
  raw: string | null | undefined,
): MemberFilter {
  if (raw && MEMBER_FILTERS.has(raw)) return raw as MemberFilter
  return 'all'
}

export function parseMemberScope(
  raw: string | null | undefined,
): 'mine' | 'all' {
  return raw === 'mine' ? 'mine' : 'all'
}

export function normalizeAnnStatus(
  raw: string | null | undefined,
): AnnStatus | null {
  if (!raw) return null
  if (raw === 'ready' || raw === 'submitted') return 'ready'
  if (raw === 'in_review' || raw === 'draft') return raw
  return null
}

/** 胶片 / 缩略图角标文案。ready 且无几何 →「无目标」，与未处理区分。 */
export function memberStatusLabel(
  s: MemberAnnStatus,
  opts?: boolean | { pending?: boolean; emptyShapes?: boolean },
): string {
  const o = typeof opts === 'boolean' ? { pending: opts } : opts ?? {}
  if (s === 'ready') return o.emptyShapes ? '无目标' : '已就绪'
  if (s === 'in_review') return '待审'
  if (s === 'draft') return o.pending ? '编辑中' : '进行中'
  return '未处理'
}

/** 角标 class：ready + 空框用 ready_empty，便于与有框就绪区分配色。 */
export function memberStatusMarkClass(
  s: MemberAnnStatus,
  opts?: { pending?: boolean; emptyShapes?: boolean },
): string {
  const parts: string[] = []
  if (s === 'ready' && opts?.emptyShapes) parts.push('ready_empty')
  else parts.push(s)
  if (opts?.pending) parts.push('pending')
  return parts.join(' ')
}

/** 交本张 / 切图自动保存的目标态 */
export function completeStatusForMode(
  reviewMode: ReviewMode | string | null | undefined,
): AnnStatus {
  return reviewMode === 'on' ? 'in_review' : 'ready'
}
