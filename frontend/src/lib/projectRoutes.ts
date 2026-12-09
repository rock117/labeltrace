/**
 * 项目域可分享路径：`/p/:projectId/...`
 * 见 `.cursor/rules/url-shareable-context.mdc`
 */

const PROJECT_PREFIX = '/p/'

/** 拼装项目域路径。subPath 可为 `/library`、`annotate?dataset=x`、`/versions/id`。 */
export function projectPath(projectId: string, subPath: string = '/'): string {
  const id = (projectId || '').trim()
  if (!id) return '/projects'

  let raw = (subPath || '/').trim() || '/'
  // 允许误传已带前缀的路径
  if (raw.startsWith(PROJECT_PREFIX)) {
    return raw.startsWith(`${PROJECT_PREFIX}${id}`)
      ? raw
      : raw.replace(/^\/p\/[^/]+/, `${PROJECT_PREFIX}${id}`)
  }

  let path = raw
  let query = ''
  let hash = ''
  const hashIdx = path.indexOf('#')
  if (hashIdx >= 0) {
    hash = path.slice(hashIdx)
    path = path.slice(0, hashIdx)
  }
  const qIdx = path.indexOf('?')
  if (qIdx >= 0) {
    query = path.slice(qIdx)
    path = path.slice(0, qIdx)
  }
  if (!path.startsWith('/')) path = `/${path}`
  if (path === '//') path = '/'
  return `${PROJECT_PREFIX}${id}${path === '/' ? '' : path}${query}${hash}`
}

/** 从 pathname 解析 projectId；非项目域返回 null。 */
export function projectIdFromPathname(pathname: string): string | null {
  const m = pathname.match(/^\/p\/([^/]+)/)
  return m?.[1] || null
}

/** 去掉 `/p/:projectId` 前缀，得到项目内相对路径（含 query 时请单独处理）。 */
export function stripProjectPrefix(pathname: string): string {
  const m = pathname.match(/^\/p\/[^/]+(.*)$/)
  if (!m) return pathname
  const rest = m[1] || ''
  return rest || '/'
}

export function isProjectScopedPath(pathname: string): boolean {
  return pathname.startsWith(PROJECT_PREFIX)
}
