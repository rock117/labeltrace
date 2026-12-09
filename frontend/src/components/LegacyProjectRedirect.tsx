import { Navigate, useLocation } from 'react-router-dom'
import { projectPath } from '../lib/projectRoutes'
import { useAppStore } from '../store/appStore'

/** 旧无前缀路径 → `/p/:projectId/...`（有本机上次项目时）；否则去选项目。 */
export function LegacyProjectRedirect() {
  const projectId = useAppStore((s) => s.projectId)
  const location = useLocation()
  if (!projectId) {
    return <Navigate to="/projects" replace state={{ from: location }} />
  }
  const rest = location.pathname.startsWith('/')
    ? location.pathname
    : `/${location.pathname}`
  const target = projectPath(projectId, rest) + location.search + location.hash
  return <Navigate to={target} replace />
}
