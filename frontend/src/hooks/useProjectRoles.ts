import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { useAppStore } from '../store/appStore'

export type ProjectRole = 'owner' | 'annotator' | 'viewer'

type Member = {
  user_id: string
  roles: ProjectRole[] | string[]
}

/**
 * 当前用户在当前项目的角色能力（与后端 WRITE_ROLES / OWNER_ROLES 对齐）。
 * - canWrite: owner | annotator（上传、抽帧、入集、标注、改类别/标签等）
 * - isOwner: 仅 owner（发版、导入 YOLO、管成员、任务分配、重命名项目）
 */
export function useProjectRoles(projectId?: string | null) {
  const me = useAppStore((s) => s.user)
  const storeProjectId = useAppStore((s) => s.projectId)
  const pid = projectId ?? storeProjectId
  const [roles, setRoles] = useState<string[]>([])
  const [loading, setLoading] = useState(Boolean(pid && me))

  const reload = useCallback(async () => {
    if (!pid || !me) {
      setRoles([])
      setLoading(false)
      return
    }
    setLoading(true)
    try {
      const members = await api<Member[]>(`/v1/projects/${pid}/members`)
      const mine = members.find((m) => m.user_id === me.id)
      setRoles((mine?.roles ?? []).map(String))
    } catch {
      setRoles([])
    } finally {
      setLoading(false)
    }
  }, [pid, me])

  useEffect(() => {
    void reload()
  }, [reload])

  return useMemo(() => {
    const isOwner = roles.includes('owner')
    const canWrite = roles.some((r) => r === 'owner' || r === 'annotator')
    const isViewerOnly = Boolean(me && pid && !loading && !canWrite)
    return {
      roles,
      loading,
      isOwner,
      canWrite,
      isViewerOnly,
      reload,
    }
  }, [roles, loading, me, pid, reload])
}
