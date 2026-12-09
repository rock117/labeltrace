import { useEffect, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, type AuthUser } from '../lib/api'
import { logError } from '../lib/log'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'

type Mode = 'login' | 'register'

type TokenOut = {
  access_token: string
  user: AuthUser
}

type RegisterOut = {
  approval_status: string
  access_token?: string | null
  user?: AuthUser | null
}

export function AuthPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const user = useAppStore((s) => s.user)
  const setAuth = useAppStore((s) => s.setAuth)
  const [mode, setMode] = useState<Mode>('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [password2, setPassword2] = useState('')
  const [busy, setBusy] = useState(false)
  const [needsApproval, setNeedsApproval] = useState(false)

  useEffect(() => {
    let cancelled = false
    void api<{ registration_requires_approval: boolean }>('/v1/auth/registration-policy')
      .then((policy) => {
        if (!cancelled) setNeedsApproval(policy.registration_requires_approval)
      })
      .catch((err) => {
        // 文案提示失败不阻塞注册；是否放行仍由注册接口决定
        logError('registration_policy_failed', err)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const from =
    (location.state as { from?: string } | null)?.from || '/projects'
  if (user) return <Navigate to={from} replace />

  const passwordsMatch = mode === 'login' || password === password2
  const canSubmit =
    !!username.trim() &&
    (mode === 'login'
      ? password.length >= 1
      : password.length >= 6 && passwordsMatch && password2.length >= 6)

  const switchMode = (next: Mode) => {
    setMode(next)
    setPassword2('')
  }

  const submit = async () => {
    if (!canSubmit) return
    if (mode === 'register' && password !== password2) {
      appToast.error('两次输入的密码不一致')
      return
    }
    setBusy(true)
    try {
      const path = mode === 'login' ? '/v1/auth/login' : '/v1/auth/register'
      const out = await api<TokenOut | RegisterOut>(path, {
        method: 'POST',
        body: JSON.stringify({
          username: username.trim(),
          password,
        }),
      })
      if (!out.access_token || !out.user) {
        appToast.success('注册成功，请等待管理员审核通过后再登录')
        setMode('login')
        setPassword('')
        setPassword2('')
        return
      }
      setAuth(out.access_token, out.user)
      navigate(from, { replace: true })
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="lt-auth">
      <div className="lt-auth-card lt-panel">
        <div className="lt-brand" style={{ marginBottom: '1.25rem' }}>
          <span className="lt-brand-mark">LT</span>
          <div>
            <div className="lt-brand-name">LabelTrace</div>
            <div className="lt-brand-sub">注册账号后创建项目与标注</div>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, marginBottom: '1rem' }}>
          <button
            type="button"
            className={mode === 'login' ? 'lt-btn lt-btn-primary' : 'lt-btn'}
            onClick={() => switchMode('login')}
          >
            登录
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'lt-btn lt-btn-primary' : 'lt-btn'}
            onClick={() => switchMode('register')}
          >
            注册
          </button>
        </div>

        <label className="lt-field">
          <span>用户名</span>
          <input
            className="lt-input"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void submit()}
          />
        </label>
        <label className="lt-field">
          <span>密码{mode === 'register' ? '（至少 6 位）' : ''}</span>
          <input
            className="lt-input"
            type="password"
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void submit()}
          />
        </label>
        {mode === 'register' ? (
          <label className="lt-field">
            <span>确认密码</span>
            <input
              className="lt-input"
              type="password"
              autoComplete="new-password"
              value={password2}
              onChange={(e) => setPassword2(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void submit()}
            />
            {password2.length > 0 && !passwordsMatch ? (
              <span style={{ color: 'var(--lt-danger)', fontSize: 12 }}>
                两次密码不一致
              </span>
            ) : null}
          </label>
        ) : null}
        <button
          type="button"
          className="lt-btn lt-btn-primary"
          style={{ width: '100%', marginTop: '0.75rem' }}
          disabled={busy || !canSubmit}
          onClick={() => void submit()}
        >
          {busy
            ? '提交中…'
            : mode === 'login'
              ? '登录'
              : needsApproval
                ? '注册'
                : '注册并进入'}
        </button>
        <p style={{ margin: '1rem 0 0', fontSize: 13, color: 'var(--lt-fg-muted)' }}>
          {needsApproval
            ? '当前注册需要管理员审核，通过后才能登录。'
            : '注册后即可使用。创建项目后自动成为该项目负责人。其他人需先注册，再由负责人在项目成员里按用户名邀请并勾选角色。'}
        </p>
      </div>
    </div>
  )
}
