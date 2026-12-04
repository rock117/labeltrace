import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import type { ProjectClass } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { appConfirm, appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function ClassesInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const { canWrite } = useProjectRoles(projectId)
  const [classes, setClasses] = useState<ProjectClass[]>([])
  const [className, setClassName] = useState('')
  const [classColor, setClassColor] = useState('#0f766e')
  const [loading, setLoading] = useState(true)
  const { is, run } = useActionPending()

  const reload = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const list = await api<ProjectClass[]>(
          `/v1/projects/${projectId}/classes`,
        )
        setClasses(list)
      } catch (e) {
        appToast.error(formatError(e))
        setClasses([])
      } finally {
        setLoading(false)
      }
    },
    [projectId],
  )

  useEffect(() => {
    void reload()
  }, [reload])

  const addClass = async () => {
    const next = className.trim()
    if (!next) return
    await run('add', async () => {
      try {
        await api<ProjectClass>(`/v1/projects/${projectId}/classes`, {
          method: 'POST',
          body: JSON.stringify({ name: next, color: classColor }),
        })
        setClassName('')
        await reload(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const renameClass = async (cls: ProjectClass) => {
    const next = await appPrompt({
      title: '重命名类别',
      label: '展示名称',
      defaultValue: cls.name,
      confirmLabel: '保存',
    })
    if (next == null) return
    const name = next.trim()
    if (!name || name === cls.name) return
    await run(`rename:${cls.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/classes/${cls.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ name }),
        })
        await reload(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const changeColor = async (cls: ProjectClass, color: string) => {
    if ((cls.color || '') === color) return
    await run(`color:${cls.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/classes/${cls.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ color }),
        })
        await reload(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const removeClass = async (cls: ProjectClass) => {
    const ok = await appConfirm({
      title: '删除类别',
      description: `删除「${cls.name}」？若仍被数据集选用、标注引用或已写入版本，删除会被拒绝。`,
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`delete:${cls.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/classes/${cls.id}`, {
          method: 'DELETE',
        })
        await reload(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (loading) return <LoadingBlock label="加载类别…" />

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>YOLO类别</h1>
          <p>
            类别属于当前项目。新建后会自动出现在各数据集里；不需要的到数据集页取消勾选。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem' }}>
        {canWrite ? (
          <div
            style={{
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              alignItems: 'center',
              marginBottom: 16,
            }}
          >
            <input
              className="lt-input"
              placeholder="新类别名"
              value={className}
              onChange={(e) => setClassName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void addClass()}
              style={{ maxWidth: 220 }}
            />
            <input
              type="color"
              title="颜色"
              value={classColor}
              onChange={(e) => setClassColor(e.target.value)}
              style={{ width: 36, height: 32, padding: 0, border: 'none' }}
            />
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('add') || !className.trim()}
              onClick={() => void addClass()}
            >
              {is('add') ? '添加中…' : '添加类别'}
            </button>
            <Link to="/datasets" className="lt-btn">
              去数据集
            </Link>
          </div>
        ) : (
          <p
            style={{
              margin: '0 0 0.75rem',
              fontSize: 13,
              color: 'var(--lt-fg-muted)',
            }}
          >
            当前角色只能查看。负责人和标注员可以添加、改名和删除。
            <Link to="/datasets" style={{ marginLeft: 8 }}>
              去数据集
            </Link>
          </p>
        )}

        {classes.length === 0 ? (
          <StateBlock
            title="还没有类别"
            description="在上方添加展示名称与颜色；创建后会出现在各数据集启用列表中。"
          />
        ) : (
          <div className="lt-table-wrap">
            <table className="lt-table">
              <thead>
                <tr>
                  <th>展示名称</th>
                  <th>颜色</th>
                  <th>创建人</th>
                  <th>创建时间</th>
                  {canWrite ? <th>操作</th> : null}
                </tr>
              </thead>
              <tbody>
                {classes.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{c.name}</div>
                    </td>
                    <td>
                      {canWrite ? (
                        <label
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 8,
                            cursor: is(`color:${c.id}`)
                              ? 'not-allowed'
                              : 'pointer',
                          }}
                          title="修改颜色"
                        >
                          <span
                            style={{
                              width: 18,
                              height: 18,
                              borderRadius: 4,
                              background: c.color || '#0f766e',
                              border: '1px solid var(--lt-border)',
                              display: 'inline-block',
                            }}
                          />
                          <span className="mono" style={{ fontSize: 12 }}>
                            {c.color || '—'}
                          </span>
                          <input
                            type="color"
                            value={c.color || '#0f766e'}
                            disabled={is(`color:${c.id}`)}
                            onChange={(e) => void changeColor(c, e.target.value)}
                            style={{
                              width: 28,
                              height: 24,
                              padding: 0,
                              border: 'none',
                              background: 'transparent',
                            }}
                          />
                        </label>
                      ) : (
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 8,
                          }}
                        >
                          <span
                            style={{
                              width: 18,
                              height: 18,
                              borderRadius: 4,
                              background: c.color || '#0f766e',
                              border: '1px solid var(--lt-border)',
                              display: 'inline-block',
                            }}
                          />
                          <span className="mono" style={{ fontSize: 12 }}>
                            {c.color || '—'}
                          </span>
                        </span>
                      )}
                    </td>
                    <td>
                      {c.created_by_username || c.created_by || '—'}
                    </td>
                    <td>{formatCreatedAt(c.created_at)}</td>
                    {canWrite ? (
                      <td>
                        <div
                          style={{
                            display: 'flex',
                            gap: 6,
                            flexWrap: 'wrap',
                          }}
                        >
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={is(`rename:${c.id}`)}
                            onClick={() => void renameClass(c)}
                          >
                            {is(`rename:${c.id}`) ? '保存中…' : '改名'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn lt-btn-danger"
                            disabled={is(`delete:${c.id}`)}
                            onClick={() => void removeClass(c)}
                          >
                            {is(`delete:${c.id}`) ? '删除中…' : '删除'}
                          </button>
                        </div>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

export function ClassesPage() {
  return (
    <RequireProject>
      <ClassesInner />
    </RequireProject>
  )
}
