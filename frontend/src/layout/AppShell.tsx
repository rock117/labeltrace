import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom'
import { api, getToken } from '../lib/api'
import { logError } from '../lib/log'
import type { ProjectTodosPage } from '../lib/types'
import { useAppStore } from '../store/appStore'
import {
  projectIdFromPathname,
  projectPath,
  stripProjectPrefix,
} from '../lib/projectRoutes'
import { NotificationBell } from '../components/NotificationBell'
import './shell.css'

type NavLeaf = { to: string; label: string }
type NavGroup = { label: string; children: NavLeaf[] }
type NavEntry = NavLeaf | NavGroup

function isGroup(entry: NavEntry): entry is NavGroup {
  return 'children' in entry
}

function buildNav(projectId: string | null): NavEntry[] {
  const p = (sub: string) =>
    projectId ? projectPath(projectId, sub) : '/projects'
  // 待办置顶（人对人队列）；标签是项目词表，一级入口；主路径三组；横切「后台任务」放侧栏脚
  return [
    { to: p('/todos'), label: '待办' },
    { to: p('/tags'), label: '标签' },
    {
      label: '素材',
      children: [
        { to: p('/library'), label: '素材库' },
        { to: p('/extract-frames'), label: '素材(抽帧)' },
        { to: p('/assets'), label: '素材搜索' },
      ],
    },
    {
      label: '标注',
      children: [
        { to: p('/datasets'), label: '数据集' },
        { to: p('/annotate'), label: '标注台' },
        { to: p('/classes'), label: 'YOLO类别' },
      ],
    },
    {
      label: '发版与模型',
      children: [
        { to: p('/versions'), label: '版本列表' },
        { to: p('/versions/publish'), label: '发布版本' },
        { to: p('/models'), label: '模型' },
        { to: p('/infer'), label: '推测' },
      ],
    },
  ]
}

/** 设备级侧栏分组展开偏好（与项目/会话无关） */
const NAV_OPEN_KEY = 'labeltrace.navOpen'

function readNavOpen(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(NAV_OPEN_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== 'object') return {}
    const out: Record<string, boolean> = {}
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof v === 'boolean') out[k] = v
    }
    return out
  } catch {
    return {}
  }
}

function writeNavOpen(map: Record<string, boolean>): void {
  try {
    localStorage.setItem(NAV_OPEN_KEY, JSON.stringify(map))
  } catch {
    // 配额满等：忽略，展开态仅本会话有效
  }
}

function pathInGroup(pathname: string, children: NavLeaf[]): boolean {
  return children.some(
    (c) => pathname === c.to || pathname.startsWith(`${c.to}/`),
  )
}

export type BrowseRootState = { browseRoot: number }

function userInitial(name: string): string {
  const t = name.trim()
  if (!t) return '?'
  return t.slice(0, 1).toUpperCase()
}

function UserMenu({
  username,
  userId,
  isAdmin,
  onLogout,
}: {
  username: string
  userId: string
  isAdmin: boolean
  onLogout: () => void
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  return (
    <div className="lt-user-menu" ref={rootRef}>
      <button
        type="button"
        className="lt-user-pill"
        title={userId}
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="lt-user-avatar" aria-hidden>
          {userInitial(username)}
        </span>
        <span className="lt-user-pill-name">{username}</span>
        <span className="lt-user-pill-caret" aria-hidden>
          ▾
        </span>
      </button>
      {open ? (
        <div className="lt-user-menu-panel" role="menu">
          <div className="lt-user-menu-meta">
            <div className="lt-user-menu-meta-name">{username}</div>
            <div className="lt-user-menu-meta-id" title={userId}>
              {userId.slice(0, 8)}…
            </div>
          </div>
          <Link
            to="/account"
            role="menuitem"
            className="lt-user-menu-item"
            onClick={() => setOpen(false)}
          >
            个人资料
          </Link>
          {isAdmin ? (
            <Link
              to="/admin"
              role="menuitem"
              className="lt-user-menu-item"
              onClick={() => setOpen(false)}
            >
              平台后台
            </Link>
          ) : null}
          <button
            type="button"
            role="menuitem"
            className="lt-user-menu-item lt-user-menu-item-danger"
            onClick={() => {
              setOpen(false)
              onLogout()
            }}
          >
            退出登录
          </button>
        </div>
      ) : null}
    </div>
  )
}

export function AppShell() {
  const theme = useAppStore((s) => s.theme)
  const flipTheme = useAppStore((s) => s.flipTheme)
  const user = useAppStore((s) => s.user)
  const setAuth = useAppStore((s) => s.setAuth)
  const logout = useAppStore((s) => s.logout)
  const projectId = useAppStore((s) => s.projectId)
  const projectName = useAppStore((s) => s.projectName)
  const location = useLocation()
  // 项目域导航以 URL 中的 projectId 为准；全局页（/projects、/account）才回落到 store
  const urlProjectId = projectIdFromPathname(location.pathname)
  const navProjectId = urlProjectId ?? projectId
  const navNeedsProject = !navProjectId
  const nav = useMemo(() => buildNav(navProjectId), [navProjectId])
  /** 侧栏「待办」红点：与我相关的待办条数（派生列表 total） */
  const [todoCount, setTodoCount] = useState(0)

  const refreshTodoCount = useCallback(async () => {
    if (!navProjectId || !getToken()) {
      setTodoCount(0)
      return
    }
    try {
      const data = await api<ProjectTodosPage>(
        `/v1/projects/${navProjectId}/todos?limit=1&offset=0`,
      )
      setTodoCount(data.total)
    } catch (e) {
      logError('nav_todos_count_failed', e)
    }
  }, [navProjectId])

  useEffect(() => {
    void refreshTodoCount()
    const t = window.setInterval(() => void refreshTodoCount(), 30000)
    return () => window.clearInterval(t)
  }, [refreshTodoCount, location.pathname])

  useEffect(() => {
    const token = getToken()
    if (!token) return
    let cancelled = false
    void api<{ id: string; username: string; is_platform_admin: boolean }>(
      '/v1/auth/me',
    )
      .then((me) => {
        if (cancelled) return
        const current = useAppStore.getState().user
        if (!current || current.is_platform_admin === me.is_platform_admin) return
        setAuth(token, {
          id: me.id,
          username: me.username,
          is_platform_admin: me.is_platform_admin,
        })
      })
      .catch((err) => logError('auth_me_failed', err))
    return () => {
      cancelled = true
    }
  }, [setAuth])

  const onProjects = location.pathname === '/projects'
  const onAnnotate = stripProjectPrefix(location.pathname).startsWith('/annotate')
  const todoBadge =
    todoCount > 0 ? (
      <span
        className="lt-nav-count-badge"
        title={`${todoCount} 项待办`}
        aria-label={`${todoCount} 项待办`}
      >
        {todoCount > 99 ? '99+' : todoCount}
      </span>
    ) : null

  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    const stored = readNavOpen()
    const next = { ...stored }
    for (const entry of nav) {
      if (!isGroup(entry)) continue
      // 默认收起；仅当用户曾展开，或下面 effect 因当前路由展开
      if (next[entry.label] === undefined) next[entry.label] = false
    }
    return next
  })

  useEffect(() => {
    // 进入分组子路由时自动展开，避免当前页被收起藏住
    setOpenGroups((prev) => {
      let changed = false
      const next = { ...prev }
      for (const entry of nav) {
        if (!isGroup(entry)) continue
        if (
          !navNeedsProject &&
          pathInGroup(location.pathname, entry.children) &&
          !next[entry.label]
        ) {
          next[entry.label] = true
          changed = true
        }
      }
      if (!changed) return prev
      writeNavOpen(next)
      return next
    })
  }, [location.pathname, nav, navNeedsProject])

  const toggleGroup = (label: string) => {
    setOpenGroups((prev) => {
      const next = { ...prev, [label]: !prev[label] }
      writeNavOpen(next)
      return next
    })
  }

  const browseRootNav = (to: string) => {
    const rel = stripProjectPrefix((to.split('?')[0] || to))
    return rel === '/library' || rel === '/datasets'
      ? ({ browseRoot: Date.now() } satisfies BrowseRootState)
      : undefined
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search + location.hash }} />
  }

  return (
    <div className={onAnnotate ? 'lt-shell lt-shell-annotate' : 'lt-shell'}>
      <aside className="lt-sidebar">
        <div className="lt-brand">
          <span className="lt-brand-mark">LT</span>
          <div>
            <div className="lt-brand-name">LabelTrace</div>
            <div className="lt-brand-sub">YOLO 标注工作台</div>
          </div>
        </div>

        <div className="lt-project-context">
          <div className="lt-muted">当前项目</div>
          <Link
            to="/projects"
            className={
              onProjects ? 'lt-project-switcher active' : 'lt-project-switcher'
            }
            title="切换或创建项目"
          >
            <span className="lt-project-switcher-name">
              {projectName || '未选择项目'}
            </span>
            <span className="lt-project-switcher-action">切换</span>
          </Link>
        </div>

        <nav className="lt-nav" aria-label="项目内工作区">
          {nav.map((entry) => {
            if (!isGroup(entry)) {
              if (navNeedsProject) {
                return (
                  <Link
                    key={entry.label}
                    to="/projects"
                    className="lt-nav-item lt-nav-idle"
                    title="请先选择项目"
                    aria-disabled="true"
                  >
                    {entry.label}
                  </Link>
                )
              }
              return (
                <NavLink
                  key={entry.label}
                  to={entry.to}
                  state={browseRootNav(entry.to)}
                  className={({ isActive }) =>
                    isActive
                      ? 'lt-nav-item lt-nav-item-row active'
                      : 'lt-nav-item lt-nav-item-row'
                  }
                >
                  <span>{entry.label}</span>
                  {entry.label === '待办' ? todoBadge : null}
                </NavLink>
              )
            }
            const open = openGroups[entry.label] !== false
            return (
              <div
                key={entry.label}
                className={[
                  'lt-nav-group',
                  open ? 'open' : 'collapsed',
                ]
                  .filter(Boolean)
                  .join(' ')}
              >
                <button
                  type="button"
                  className="lt-nav-group-label"
                  aria-expanded={open}
                  onClick={() => toggleGroup(entry.label)}
                >
                  <span>{entry.label}</span>
                  <span className="lt-nav-group-chevron" aria-hidden>
                    {open ? '▾' : '▸'}
                  </span>
                </button>
                {open ? (
                  <div className="lt-nav-group-children" role="group">
                    {entry.children.map((child) =>
                      navNeedsProject ? (
                        <Link
                          key={child.label}
                          to="/projects"
                          className="lt-nav-item lt-nav-sub lt-nav-idle"
                          title="请先选择项目"
                          aria-disabled="true"
                        >
                          {child.label}
                        </Link>
                      ) : (
                        <NavLink
                          key={child.label}
                          to={child.to}
                          // 短路径勿前缀匹配同组更长子路由（/versions、/infer）
                          end={entry.children.some(
                            (sib) =>
                              sib.to !== child.to &&
                              sib.to.startsWith(`${child.to}/`),
                          )}
                          state={browseRootNav(child.to)}
                          className={({ isActive }) =>
                            isActive
                              ? 'lt-nav-item lt-nav-sub active'
                              : 'lt-nav-item lt-nav-sub'
                          }
                        >
                          {child.label}
                        </NavLink>
                      ),
                    )}
                  </div>
                ) : null}
              </div>
            )
          })}
        </nav>

        <div className="lt-sidebar-foot">
          {navNeedsProject ? (
            <Link
              to="/projects"
              className="lt-nav-item lt-nav-idle"
              title="请先选择项目"
              aria-disabled="true"
            >
              后台任务
            </Link>
          ) : (
            <NavLink
              to={projectPath(navProjectId!, '/jobs')}
              className={({ isActive }) =>
                isActive ? 'lt-nav-item active' : 'lt-nav-item'
              }
              title="抽帧、入库、导入导出、批量自动标注等异步任务（横切全流程）"
            >
              后台任务
            </NavLink>
          )}
        </div>
      </aside>
      <div className="lt-main">
        <header className="lt-topbar">
          <div className="lt-topbar-title">
            {projectName ? (
              <>
                <span className="lt-topbar-project">{projectName}</span>
                <span className="lt-topbar-sep" aria-hidden>
                  /
                </span>
                <span>工作区</span>
              </>
            ) : (
              '选择项目'
            )}
          </div>
          <div className="lt-topbar-actions">
            <div className="lt-topbar-toolstrip" role="group" aria-label="快捷操作">
              <NotificationBell />
              <button
                type="button"
                className="lt-topbar-icon-btn"
                onClick={flipTheme}
                title={theme === 'light' ? '切换深色' : '切换浅色'}
                aria-label={theme === 'light' ? '切换深色' : '切换浅色'}
              >
                {theme === 'light' ? (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
                    <path
                      d="M21 14.3A8.5 8.5 0 0 1 9.7 3 7 7 0 1 0 21 14.3Z"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinejoin="round"
                    />
                  </svg>
                ) : (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
                    <circle cx="12" cy="12" r="4.2" stroke="currentColor" strokeWidth="1.8" />
                    <path
                      d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.2 5.2l1.6 1.6M17.2 17.2l1.6 1.6M18.8 5.2l-1.6 1.6M6.8 17.2l-1.6 1.6"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinecap="round"
                    />
                  </svg>
                )}
              </button>
            </div>
            <UserMenu
              username={user.username}
              userId={user.id}
              isAdmin={!!user.is_platform_admin}
              onLogout={logout}
            />
          </div>
        </header>
        <main className={onAnnotate ? 'lt-content lt-content-annotate' : 'lt-content'}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
