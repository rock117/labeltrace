/** 工作标注状态：draft | in_review | ready（发版只认 ready）。 */

export type AnnStatus = 'draft' | 'in_review' | 'ready'
export type MemberAnnStatus = AnnStatus | 'none'
export type MemberFilter = 'all' | MemberAnnStatus
export type ReviewMode = 'off' | 'on'

export function normalizeAnnStatus(
  raw: string | null | undefined,
): AnnStatus | null {
  if (!raw) return null
  if (raw === 'ready' || raw === 'submitted') return 'ready'
  if (raw === 'in_review' || raw === 'draft') return raw
  return null
}

export function memberStatusLabel(s: MemberAnnStatus, pending?: boolean): string {
  if (s === 'ready') return '已就绪'
  if (s === 'in_review') return '待审'
  if (s === 'draft') return pending ? '编辑中' : '进行中'
  return '未处理'
}

/** 交本张 / 切图自动保存的目标态 */
export function completeStatusForMode(
  reviewMode: ReviewMode | string | null | undefined,
): AnnStatus {
  return reviewMode === 'on' ? 'in_review' : 'ready'
}
