import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { useAppStore } from '../store/appStore'

type AccountProject = {
  id: string
  name: string
  roles: string[]
}

type Account = {
  id: string
  username: string
  is_platform_admin: boolean
  created_at: string
  projects: AccountProject[]
}

function roleLabel(r: string): string {
  if (r === 'owner') return '负责人'
  if (r === 'annotator') return '标注员'
  if (r === 'viewer') return '访客'
  return r
}

export function AccountPage() {
  const pp = useProjectPath()
  const setProject = useAppStore((s) => s.setProject)
  const { is, run } = useActionPending()
  const [account, setAccount] = useState<Account | null>(null)
  const [loading, setLoading] = useState(true)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api<Account>('/v1/me/account')
      setAccount(data)
    } catch (e) {
      logError('account_load_failed', e)
      appToast.error(formatError(e))
      setAccount(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void reload()
  }, [reload])

  const changePassword = () => {
    if (newPassword !== confirmPassword) {
      appToast.error('两次输入的新密码不一致')
      return
    }
    void run('password', async () => {
      try {
        await api('/v1/me/password', {
          method: 'POST',
          body: JSON.stringify({
            current_password: currentPassword,
            new_password: newPassword,
          }),
        })
        appToast.success('密码已更新')
        setCurrentPassword('')
        setNewPassword('')
        setConfirmPassword('')
      } catch (e) {
        logError('password_change_failed', e)
        appToast.error(formatError(e))
      }
    })
  }

  if (loading && !account) return <LoadingBlock />
  if (!account) {
    return (
      <StateBlock title="无法加载账户" description="请刷新后重试。" />
    )
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>个人资料</h1>
          <p>账户信息、密码与参与的项目。</p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem', marginBottom: '1rem' }}>
        <h2 style={{ fontSize: '1rem', marginTop: 0 }}>基本资料</h2>
        <dl
          style={{
            display: 'grid',
            gridTemplateColumns: '7rem 1fr',
            gap: '0.4rem 0.75rem',
            margin: 0,
          }}
        >
          <dt className="lt-muted">用户名</dt>
          <dd style={{ margin: 0 }}>{account.username}</dd>
          <dt className="lt-muted">用户 ID</dt>
          <dd style={{ margin: 0, wordBreak: 'break-all' }}>{account.id}</dd>
          <dt className="lt-muted">注册时间</dt>
          <dd style={{ margin: 0 }}>
            {new Date(account.created_at).toLocaleString()}
          </dd>
          <dt className="lt-muted">平台超管</dt>
          <dd style={{ margin: 0 }}>{account.is_platform_admin ? '是' : '否'}</dd>
        </dl>
      </section>

      <section className="lt-panel" style={{ padding: '0.85rem', marginBottom: '1rem' }}>
        <h2 style={{ fontSize: '1rem', marginTop: 0 }}>修改密码</h2>
        <div style={{ display: 'grid', gap: '0.65rem', maxWidth: 360 }}>
          <label>
            当前密码
            <input
              className="lt-input"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              style={{ display: 'block', width: '100%', marginTop: 4 }}
            />
          </label>
          <label>
            新密码
            <input
              className="lt-input"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              style={{ display: 'block', width: '100%', marginTop: 4 }}
            />
          </label>
          <label>
            确认新密码
            <input
              className="lt-input"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              style={{ display: 'block', width: '100%', marginTop: 4 }}
            />
          </label>
          <button
            type="button"
            className="lt-btn"
            disabled={
              is('password') ||
              !currentPassword ||
              newPassword.length < 6 ||
              !confirmPassword
            }
            onClick={changePassword}
          >
            {is('password') ? '保存中…' : '更新密码'}
          </button>
        </div>
      </section>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <h2 style={{ fontSize: '1rem', marginTop: 0 }}>我的项目</h2>
        {account.projects.length === 0 ? (
          <p className="lt-muted">尚未加入任何项目。</p>
        ) : (
          <div className="lt-table-wrap">
            <table className="lt-table">
              <thead>
                <tr>
                  <th>项目</th>
                  <th>角色</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {account.projects.map((p) => (
                  <tr key={p.id}>
                    <td style={{ fontWeight: 600 }}>{p.name}</td>
                    <td>{p.roles.map(roleLabel).join('、')}</td>
                    <td>
                      <Link
                        to={pp("/library")}
                        className="lt-btn lt-btn-ghost"
                        onClick={() => setProject(p.id, p.name)}
                      >
                        进入
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
