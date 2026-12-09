import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { projectPath } from '../lib/projectRoutes'
import { api } from '../lib/api'
import { logWarn } from '../lib/log'
import type { Project } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'

type ProjectRole = 'owner' | 'annotator' | 'viewer'

type Member = {
  user_id: string
  username: string
  roles: ProjectRole[] | string[]
}

type UserHit = {
  id: string
  username: string
}

const ROLE_OPTIONS: { value: ProjectRole; label: string }[] = [
  { value: 'owner', label: '负责人' },
  { value: 'annotator', label: '标注员' },
  { value: 'viewer', label: '只读' },
]

function roleLabel(role: string): string {
  return ROLE_OPTIONS.find((o) => o.value === role)?.label ?? role
}

function rolesLabel(roles: string[]): string {
  return roles.map(roleLabel).join(' · ') || '（无）'
}

function toggleRole(roles: ProjectRole[], role: ProjectRole): ProjectRole[] {
  return roles.includes(role)
    ? roles.filter((r) => r !== role)
    : [...roles, role]
}

export function ProjectsPage() {
  const pp = useProjectPath()
  const navigate = useNavigate()
  const setProject = useAppStore((s) => s.setProject)
  const projectId = useAppStore((s) => s.projectId)
  const me = useAppStore((s) => s.user)
  const [items, setItems] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [name, setName] = useState('')
  const { is, run } = useActionPending()

  const [membersOf, setMembersOf] = useState<string | null>(null)
  const [members, setMembers] = useState<Member[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  /** 各项目当前用户角色（用于按钮级隐藏；打开成员面板时同步刷新） */
  const [myRolesByProject, setMyRolesByProject] = useState<
    Record<string, string[]>
  >({})
  const [newMemberId, setNewMemberId] = useState('')
  const [newMemberRoles, setNewMemberRoles] = useState<ProjectRole[]>([
    'annotator',
  ])
  const [userHits, setUserHits] = useState<UserHit[]>([])
  const [userSearchOpen, setUserSearchOpen] = useState(false)
  const [userSearching, setUserSearching] = useState(false)
  const userSearchSeq = useRef(0)

  const enterProject = (id: string, projectName: string) => {
    setProject(id, projectName)
    navigate(projectPath(id, '/library'))
  }

  const rename = async (p: Project) => {
    const next = await appPrompt({
      title: '重命名项目',
      label: '项目名称',
      defaultValue: p.name,
      confirmLabel: '保存',
    })
    if (next == null) return
    const name = next.trim()
    if (!name || name === p.name) return
    await run(`rename:${p.id}`, async () => {
      try {
        const updated = await api<Project>(`/v1/projects/${p.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ name }),
        })
        if (p.id === projectId) setProject(updated.id, updated.name)
        await reload()
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const reload = async () => {
    setLoading(true)
    try {
      const list = await api<Project[]>('/v1/projects')
      setItems(list)
      if (me?.id && list.length > 0) {
        const roleEntries = await Promise.all(
          list.map(async (p) => {
            try {
              const roster = await api<Member[]>(`/v1/projects/${p.id}/members`)
              const mine = roster.find((m) => m.user_id === me.id)
              return [p.id, (mine?.roles ?? []).map(String)] as const
            } catch (err) {
              // 单项目成员失败不阻塞项目列表；角色按空降级
              logWarn('project_member_roles_load_failed', err, {
                projectId: p.id,
              })
              return [p.id, [] as string[]] as const
            }
          }),
        )
        setMyRolesByProject(Object.fromEntries(roleEntries))
      } else {
        setMyRolesByProject({})
      }
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  const loadMembers = async (pid: string) => {
    setMembersLoading(true)
    try {
      const list = await api<Member[]>(`/v1/projects/${pid}/members`)
      setMembers(list)
      if (me?.id) {
        const mine = list.find((m) => m.user_id === me.id)
        setMyRolesByProject((prev) => ({
          ...prev,
          [pid]: (mine?.roles ?? []).map(String),
        }))
      }
    } catch (e) {
      appToast.error(formatError(e))
      setMembers([])
    } finally {
      setMembersLoading(false)
    }
  }

  const toggleMembers = (pid: string) => {
    if (membersOf === pid) {
      setMembersOf(null)
      setUserHits([])
      setUserSearchOpen(false)
      return
    }
    setMembersOf(pid)
    setNewMemberId('')
    setNewMemberRoles(['annotator'])
    setUserHits([])
    setUserSearchOpen(false)
    void loadMembers(pid)
  }

  const searchUsers = (pid: string, q: string) => {
    const seq = ++userSearchSeq.current
    setUserSearching(true)
    const params = new URLSearchParams({
      q: q.trim(),
      limit: '20',
      exclude_project_id: pid,
    })
    void api<UserHit[]>(`/v1/users?${params}`)
      .then((list) => {
        if (seq !== userSearchSeq.current) return
        setUserHits(list)
        setUserSearchOpen(true)
      })
      .catch((e) => {
        if (seq !== userSearchSeq.current) return
        setUserHits([])
        appToast.error(formatError(e))
      })
      .finally(() => {
        if (seq === userSearchSeq.current) setUserSearching(false)
      })
  }

  useEffect(() => {
    if (!membersOf) return
    const t = window.setTimeout(() => {
      searchUsers(membersOf, newMemberId)
    }, 220)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 仅跟输入与当前展开项目
  }, [newMemberId, membersOf])

  const addMember = async (pid: string, username?: string) => {
    const uid = (username ?? newMemberId).trim()
    if (!uid || newMemberRoles.length === 0) return
    await run(`add-member:${pid}`, async () => {
      try {
        await api<Member>(`/v1/projects/${pid}/members`, {
          method: 'POST',
          body: JSON.stringify({ username: uid, roles: newMemberRoles }),
        })
        setNewMemberId('')
        setNewMemberRoles(['annotator'])
        setUserHits([])
        setUserSearchOpen(false)
        appToast.success(`已添加成员 ${uid}`)
        await loadMembers(pid)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const saveRoles = async (pid: string, uid: string, roles: ProjectRole[]) => {
    if (roles.length === 0) {
      appToast.error('至少保留一个角色')
      return
    }
    await run(`roles:${pid}:${uid}`, async () => {
      try {
        await api<Member>(
          `/v1/projects/${pid}/members/${encodeURIComponent(uid)}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ roles }),
          },
        )
        await loadMembers(pid)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  useEffect(() => {
    void reload()
  }, [])

  const create = async () => {
    if (!name.trim()) return
    await run('create', async () => {
      try {
        const p = await api<Project>('/v1/projects', {
          method: 'POST',
          body: JSON.stringify({ name: name.trim() }),
        })
        setName('')
        enterProject(p.id, p.name)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const myRoles = (pid: string) => {
    if (membersOf === pid) {
      return (members.find((m) => m.user_id === me?.id)?.roles ?? []).map(String)
    }
    return myRolesByProject[pid] ?? []
  }
  const canManage = (pid: string) => myRoles(pid).includes('owner')

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>选择项目</h1>
          <p>
            登录后创建项目即成为负责人；邀请同事用对方注册的用户名，并勾选角色（可多选，权限取并集）。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            className="lt-input"
            placeholder="新项目名称"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void create()}
          />
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={is('create') || !name.trim()}
            onClick={() => void create()}
          >
            创建项目
          </button>
        </div>
      </div>

      {loading ? <LoadingBlock /> : null}
      {!loading && items.length === 0 ? (
        <StateBlock title="还没有项目" description="创建一个项目开始上传视频与标注。" />
      ) : null}

      <div style={{ display: 'grid', gap: '0.5rem' }}>
        {items.map((p) => {
          const active = p.id === projectId
          const open = membersOf === p.id
          return (
            <div
              key={p.id}
              className="lt-panel"
              style={{
                padding: '0.85rem 1rem',
                borderColor: active ? 'var(--lt-accent)' : undefined,
                background: active ? 'var(--lt-accent-soft)' : undefined,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  gap: 12,
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <button
                  type="button"
                  style={{
                    flex: 1,
                    textAlign: 'left',
                    background: 'transparent',
                    border: 'none',
                    cursor: 'pointer',
                    color: 'inherit',
                    padding: 0,
                  }}
                  onClick={() => enterProject(p.id, p.name)}
                >
                  <div style={{ fontWeight: 600 }}>{p.name}</div>
                  <div className="mono" style={{ color: 'var(--lt-fg-subtle)', fontSize: 12 }}>
                    {p.id}
                  </div>
                  {active ? (
                    <span className="lt-badge" style={{ marginTop: 6 }}>
                      当前 · 进入素材库
                    </span>
                  ) : (
                    <span className="lt-muted" style={{ marginTop: 6, display: 'block' }}>
                      进入此项目
                    </span>
                  )}
                </button>
                <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
                  <button
                    type="button"
                    className="lt-btn"
                    onClick={() => toggleMembers(p.id)}
                  >
                    {open ? '收起成员' : '成员'}
                  </button>
                  {canManage(p.id) ? (
                    <button
                      type="button"
                      className="lt-btn"
                      disabled={is(`rename:${p.id}`)}
                      onClick={() => void rename(p)}
                    >
                      重命名
                    </button>
                  ) : null}
                </div>
              </div>

              {open ? (
                <div
                  style={{
                    marginTop: 12,
                    paddingTop: 12,
                    borderTop: '1px solid var(--lt-border)',
                  }}
                >
                  <p
                    style={{
                      margin: '0 0 0.5rem',
                      fontSize: 13,
                      color: 'var(--lt-fg-muted)',
                    }}
                  >
                    你在此项目的角色：{rolesLabel(myRoles(p.id) as string[])}。
                    {canManage(p.id)
                      ? ' 负责人可添加成员并勾选多个角色。'
                      : ' 仅负责人可添加或改角色。'}
                  </p>
                  {membersLoading ? (
                    <p style={{ fontSize: 13, color: 'var(--lt-fg-subtle)' }}>加载成员…</p>
                  ) : (
                    <ul
                      style={{
                        listStyle: 'none',
                        margin: '0 0 0.75rem',
                        padding: 0,
                        display: 'grid',
                        gap: 10,
                      }}
                    >
                      {members.map((m) => {
                        const roles = m.roles as ProjectRole[]
                        return (
                          <li
                            key={m.user_id}
                            style={{
                              display: 'flex',
                              gap: 10,
                              alignItems: 'flex-start',
                              flexWrap: 'wrap',
                              fontSize: 13,
                            }}
                          >
                            <span style={{ minWidth: 100, paddingTop: 4 }}>
                              <strong>{m.username || m.user_id}</strong>
                              {m.user_id === me?.id ? '（我）' : ''}
                            </span>
                            {canManage(p.id) ? (
                              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                {ROLE_OPTIONS.map((o) => {
                                  const on = roles.includes(o.value)
                                  return (
                                    <label
                                      key={o.value}
                                      style={{
                                        display: 'inline-flex',
                                        gap: 4,
                                        alignItems: 'center',
                                        cursor: is(`roles:${p.id}:${m.user_id}`)
                                          ? 'default'
                                          : 'pointer',
                                      }}
                                    >
                                      <input
                                        type="checkbox"
                                        checked={on}
                                        disabled={is(`roles:${p.id}:${m.user_id}`)}
                                        onChange={() => {
                                          const next = toggleRole(roles, o.value)
                                          void saveRoles(p.id, m.user_id, next)
                                        }}
                                      />
                                      {o.label}
                                    </label>
                                  )
                                })}
                              </div>
                            ) : (
                              <span className="lt-badge">{rolesLabel(roles)}</span>
                            )}
                          </li>
                        )
                      })}
                    </ul>
                  )}
                  {canManage(p.id) ? (
                    <div
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 8,
                        alignItems: 'stretch',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          gap: 8,
                          flexWrap: 'wrap',
                          alignItems: 'center',
                        }}
                      >
                        <div style={{ position: 'relative', minWidth: 220, flex: '1 1 220px' }}>
                          <input
                            className="lt-input"
                            placeholder="搜索已注册用户名…"
                            value={newMemberId}
                            onChange={(e) => setNewMemberId(e.target.value)}
                            onFocus={() => {
                              setUserSearchOpen(true)
                              if (userHits.length === 0) searchUsers(p.id, newMemberId)
                            }}
                            onBlur={() => {
                              window.setTimeout(() => setUserSearchOpen(false), 150)
                            }}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') void addMember(p.id)
                            }}
                            style={{ width: '100%' }}
                            autoComplete="off"
                          />
                          {userSearchOpen ? (
                            <div
                              className="lt-panel"
                              style={{
                                position: 'absolute',
                                zIndex: 20,
                                left: 0,
                                right: 0,
                                top: 'calc(100% + 4px)',
                                maxHeight: 220,
                                overflow: 'auto',
                                padding: 4,
                                boxShadow: 'var(--lt-shadow)',
                              }}
                            >
                              {userSearching ? (
                                <div
                                  style={{
                                    padding: '8px 10px',
                                    fontSize: 13,
                                    color: 'var(--lt-fg-muted)',
                                  }}
                                >
                                  搜索中…
                                </div>
                              ) : userHits.length === 0 ? (
                                <div
                                  style={{
                                    padding: '8px 10px',
                                    fontSize: 13,
                                    color: 'var(--lt-fg-muted)',
                                  }}
                                >
                                  {newMemberId.trim()
                                    ? '无匹配用户，请确认对方已注册'
                                    : '输入关键字，或从下方点选'}
                                </div>
                              ) : (
                                userHits.map((u) => (
                                  <button
                                    key={u.id}
                                    type="button"
                                    className="lt-btn"
                                    style={{
                                      width: '100%',
                                      justifyContent: 'flex-start',
                                      marginBottom: 2,
                                    }}
                                    onMouseDown={(e) => e.preventDefault()}
                                    onClick={() => {
                                      setNewMemberId(u.username)
                                      setUserSearchOpen(false)
                                      void addMember(p.id, u.username)
                                    }}
                                  >
                                    {u.username}
                                  </button>
                                ))
                              )}
                            </div>
                          ) : null}
                        </div>
                        {ROLE_OPTIONS.map((o) => {
                          const on = newMemberRoles.includes(o.value)
                          return (
                            <label
                              key={o.value}
                              style={{
                                display: 'inline-flex',
                                gap: 4,
                                alignItems: 'center',
                                fontSize: 13,
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={on}
                                onChange={() =>
                                  setNewMemberRoles((prev) =>
                                    toggleRole(prev, o.value),
                                  )
                                }
                              />
                              {o.label}
                            </label>
                          )
                        })}
                        <button
                          type="button"
                          className="lt-btn lt-btn-primary"
                          disabled={
                            is(`add-member:${p.id}`) ||
                            !newMemberId.trim() ||
                            newMemberRoles.length === 0
                          }
                          onClick={() => void addMember(p.id)}
                        >
                          添加成员
                        </button>
                      </div>
                      <p
                        style={{
                          margin: 0,
                          fontSize: 12,
                          color: 'var(--lt-fg-subtle)',
                        }}
                      >
                        对方需先注册账号；点输入框可搜索用户名，点选即添加。
                      </p>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}
