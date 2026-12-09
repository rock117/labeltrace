import { useEffect, useState } from 'react'
import { Link, Outlet, useParams } from 'react-router-dom'
import { ApiError, api } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import type { Project } from '../lib/types'

/**
 * `/p/:projectId/*`：以 URL 项目为准，API 校验成员后写入 store。
 */
export function ProjectScope() {
  const { projectId } = useParams<{ projectId: string }>()
  const setProject = useAppStore((s) => s.setProject)
  const [status, setStatus] = useState<'loading' | 'ok' | 'forbidden' | 'missing'>(
    'loading',
  )

  useEffect(() => {
    if (!projectId) {
      setStatus('missing')
      return
    }
    let cancelled = false
    setStatus('loading')
    void (async () => {
      try {
        const p = await api<Project>(`/v1/projects/${projectId}`)
        if (cancelled) return
        setProject(p.id, p.name)
        setStatus('ok')
      } catch (err) {
        logError('project_scope_load_failed', err, { projectId })
        if (cancelled) return
        if (err instanceof ApiError && err.status === 404) setStatus('missing')
        else setStatus('forbidden')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, setProject])

  if (!projectId || status === 'missing') {
    return (
      <StateBlock
        title="项目不存在或无效链接"
        description="地址中的项目无法打开。请从项目列表重新进入。"
        action={
          <Link to="/projects" className="lt-btn lt-btn-primary">
            选择项目
          </Link>
        }
      />
    )
  }

  if (status === 'loading') {
    return <LoadingBlock label="加载项目…" />
  }

  if (status === 'forbidden') {
    return (
      <StateBlock
        title="无权访问该项目"
        description="当前账号不是此项目成员。可换账号登录，或请负责人添加成员。"
        action={
          <Link to="/projects" className="lt-btn lt-btn-primary">
            返回项目列表
          </Link>
        }
      />
    )
  }

  return <Outlet />
}
