import { useEffect, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom'
import { api, getToken } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { StateBlock } from '../components/StateBlock'
import './admin.css'

type NavLeaf = { to: string; label: string }
type NavGroup = { label: string; children: NavLeaf[] }
type NavEntry = NavLeaf | NavGroup

function isGroup(entry: NavEntry): entry is NavGroup {
  return 'children' in entry
}

const NAV: NavEntry[] = [
  { to: '/admin/users', label: '用户管理' },
  { to: '/admin/assets', label: '素材管理' },
  { to: '/admin/assist-models', label: '模型管理' },
  { to: '/admin/jobs', label: '后台任务' },
  { to: '/admin/system-events', label: '系统日志' },
  {
    label: '配置管理',
    children: [
      { to: '/admin/config/account', label: '账号策略' },
      { to: '/admin/config/ingest', label: '服务器入库' },
      { to: '/admin/config/assist', label: 'AI 辅助' },
      { to: '/admin/config/jobs', label: '任务与日志' },
      { to: '/admin/config/storage', label: '存储' },
    ],
  },
]

const ADMIN_NAV_OPEN_KEY = 'labeltrace.adminNavOpen'

function readNavOpen(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(ADMIN_NAV_OPEN_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    return parsed && typeof parsed === 'object'
      ? (parsed as Record<string, boolean>)
      : {}
  } catch (err) {
    logError('admin_nav_open_load_failed', err)
    return {}
  }
}

function writeNavOpen(map: Record<string, boolean>) {
  try {
    localStorage.setItem(ADMIN_NAV_OPEN_KEY, JSON.stringify(map))
  } catch (err) {
    logError('admin_nav_open_save_failed', err)
  }
}

export function AdminShell() {
  const theme = useAppStore((s) => s.theme)
  const flipTheme = useAppStore((s) => s.flipTheme)
  const user = useAppStore((s) => s.user)
  const setAuth = useAppStore((s) => s.setAuth)
  const logout = useAppStore((s) => s.logout)
  const location = useLocation()

  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    const stored = readNavOpen()
    const next = { ...stored }
    for (const entry of NAV) {
      if (!isGroup(entry)) continue
      if (next[entry.label] === undefined) next[entry.label] = false
    }
    return next
  })

  useEffect(() => {
    const token = getToken()
    if (!token) return
    let cancelled = false
    void api<{ id: string; username: string; is_platform_admin: boolean }>(
      '/v1/auth/me',
    )
      .then((me) => {
        if (cancelled) return
        setAuth(token, {
          id: me.id,
          username: me.username,
          is_platform_admin: me.is_platform_admin,
        })
      })
      .catch((err) => logError('admin_auth_me_failed', err))
    return () => {
      cancelled = true
    }
  }, [setAuth])

  useEffect(() => {
    setOpenGroups((prev) => {
      let changed = false
      const next = { ...prev }
      for (const entry of NAV) {
        if (!isGroup(entry)) continue
        const hit = entry.children.some(
          (c) =>
            location.pathname === c.to ||
            location.pathname.startsWith(`${c.to}/`),
        )
        if (hit && !next[entry.label]) {
          next[entry.label] = true
          changed = true
        }
      }
      if (!changed) return prev
      writeNavOpen(next)
      return next
    })
  }, [location.pathname])

  const toggleGroup = (label: string) => {
    setOpenGroups((prev) => {
      const next = { ...prev, [label]: !prev[label] }
      writeNavOpen(next)
      return next
    })
  }

  if (!getToken() || !user) {
    return <Navigate to="/login" replace />
  }

  if (!user.is_platform_admin) {
    return (
      <div className="lt-admin-shell">
        <header className="lt-admin-topbar">
          <Link to="/projects" className="lt-admin-brand">
            <div className="lt-admin-brand-mark">LT</div>
            <div className="lt-admin-brand-text">
              <strong>LabelTrace</strong>
              <span>平台后台</span>
            </div>
          </Link>
          <div className="lt-admin-top-actions">
            <Link to="/projects" className="lt-btn lt-btn-ghost">
              返回工作区
            </Link>
          </div>
        </header>
        <div className="lt-admin-content">
          <StateBlock
            title="无权访问后台"
            description="只有平台超管可以进入此模块。请用 PLATFORM_ADMINS 名单中的账号登录。"
          />
        </div>
      </div>
    )
  }

  return (
    <div className="lt-admin-shell">
      <header className="lt-admin-topbar">
        <Link to="/admin" className="lt-admin-brand">
          <div className="lt-admin-brand-mark">LT</div>
          <div className="lt-admin-brand-text">
            <strong>LabelTrace</strong>
            <span>平台后台</span>
          </div>
        </Link>
        <div className="lt-admin-top-actions">
          <Link to="/projects" className="lt-btn lt-btn-ghost">
            返回工作区
          </Link>
          <span className="lt-user-chip" title={user.id}>
            {user.username}
          </span>
          <button type="button" className="lt-btn lt-btn-ghost" onClick={logout}>
            退出
          </button>
          <button
            type="button"
            className="lt-btn lt-btn-ghost"
            onClick={flipTheme}
          >
            {theme === 'light' ? '深色' : '浅色'}
          </button>
        </div>
      </header>
      <div className="lt-admin-body">
        <nav className="lt-admin-nav" aria-label="后台导航">
          {NAV.map((entry) => {
            if (!isGroup(entry)) {
              return (
                <NavLink
                  key={entry.to}
                  to={entry.to}
                  className={({ isActive }) => (isActive ? 'active' : undefined)}
                >
                  {entry.label}
                </NavLink>
              )
            }
            const open = !!openGroups[entry.label]
            return (
              <div key={entry.label} className="lt-admin-nav-group">
                <button
                  type="button"
                  className="lt-admin-nav-group-toggle"
                  aria-expanded={open}
                  onClick={() => toggleGroup(entry.label)}
                >
                  <span>{entry.label}</span>
                  <span aria-hidden>{open ? '▾' : '▸'}</span>
                </button>
                {open ? (
                  <div className="lt-admin-nav-children">
                    {entry.children.map((child) => (
                      <NavLink
                        key={child.to}
                        to={child.to}
                        className={({ isActive }) =>
                          isActive ? 'active' : undefined
                        }
                      >
                        {child.label}
                      </NavLink>
                    ))}
                  </div>
                ) : null}
              </div>
            )
          })}
        </nav>
        <main className="lt-admin-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
