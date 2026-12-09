import { useEffect } from 'react'
import { Link, NavLink, Navigate, Outlet } from 'react-router-dom'
import { api, getToken } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { StateBlock } from '../components/StateBlock'
import './admin.css'

const NAV = [
  { to: '/admin/users', label: '用户管理', end: false },
  { to: '/admin/assets', label: '素材管理', end: false },
  { to: '/admin/assist-models', label: '模型管理', end: false },
  { to: '/admin/jobs', label: '后台任务', end: false },
  { to: '/admin/system-events', label: '系统日志', end: false },
] as const

export function AdminShell() {
  const theme = useAppStore((s) => s.theme)
  const flipTheme = useAppStore((s) => s.flipTheme)
  const user = useAppStore((s) => s.user)
  const setAuth = useAppStore((s) => s.setAuth)
  const logout = useAppStore((s) => s.logout)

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
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => (isActive ? 'active' : undefined)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <main className="lt-admin-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
