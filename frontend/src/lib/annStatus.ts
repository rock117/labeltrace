/** 工作标注状态：in_review | rejected | ready（发版只认 ready）。无记录=未处理。 */

export type AnnStatus = 'in_review' | 'rejected' | 'ready'
export type MemberAnnStatus = AnnStatus | 'none'
/** 胶片筛选；todo_annotate=未处理；rejected=驳回待改 */
export type MemberFilter =
  | 'all'
  | MemberAnnStatus
  | 'todo_annotate'
  | 'rejected'
export type ReviewMode = 'off' | 'on'

const MEMBER_FILTERS = new Set<string>([
  'all',
  'none',
  'in_review',
  'rejected',
  'ready',
  'todo_annotate',
])

export function parseMemberFilter(
  raw: string | null | undefined,
): MemberFilter {
  if (raw === 'draft') return 'todo_annotate' // 旧链兼容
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
  if (raw === 'in_review') return 'in_review'
  if (raw === 'rejected') return 'rejected'
  // 历史 draft：无 rejected 标记时按就绪读（列表用 annotation_rejected 区分）
  if (raw === 'draft') return 'ready'
  return null
}

/** 胶片 / 缩略图角标文案。ready 且无几何 →「无目标」。 */
export function memberStatusLabel(
  s: MemberAnnStatus,
  opts?: boolean | { pending?: boolean; emptyShapes?: boolean },
): string {
  const o = typeof opts === 'boolean' ? { pending: opts } : opts ?? {}
  if (s === 'ready') return o.emptyShapes ? '无目标' : '已就绪'
  if (s === 'in_review') return '待审'
  if (s === 'rejected') return o.pending ? '编辑中' : '驳回待改'
  return '未处理'
}

/** 角标 class。 */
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

/**
 * 交本张 / 切图自动保存的目标态。
 * 审核开：标注员 → in_review；负责人自己标注 → ready（免自审）。
 */
export function completeStatusForMode(
  reviewMode: ReviewMode | string | null | undefined,
  opts?: { asOwner?: boolean },
): AnnStatus {
  if (reviewMode === 'on' && !opts?.asOwner) return 'in_review'
  return 'ready'
}
