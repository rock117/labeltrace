import { useCallback } from 'react'
import { useParams } from 'react-router-dom'
import { projectPath } from '../lib/projectRoutes'
import { useAppStore } from '../store/appStore'

/**
 * 生成当前项目下的可分享路径。优先 URL `:projectId`，否则用 store。
 */
export function useProjectPath(): (subPath: string) => string {
  const { projectId: paramId } = useParams<{ projectId?: string }>()
  const storeId = useAppStore((s) => s.projectId)
  const id = paramId || storeId

  return useCallback(
    (subPath: string) => {
      if (!id) return '/projects'
      return projectPath(id, subPath)
    },
    [id],
  )
}

export function useCurrentProjectId(): string | null {
  const { projectId: paramId } = useParams<{ projectId?: string }>()
  const storeId = useAppStore((s) => s.projectId)
  return paramId || storeId
}
