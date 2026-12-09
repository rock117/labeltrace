import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type { ProjectClass } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { ListPager } from '../components/ListPager'
import { Modal } from '../components/Modal'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { appConfirm, appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'

const CLASS_PAGE_SIZE = 40

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function ClassesInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const { canWrite } = useProjectRoles(projectId)
  const [classes, setClasses] = useState<ProjectClass[]>([])
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [addOpen, setAddOpen] = useState(false)
  const [addName, setAddName] = useState('')
  const [addColor, setAddColor] = useState('#0f766e')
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

  const searchQ = search.trim().toLowerCase()
  const filtered = searchQ
    ? classes.filter((c) => c.name.toLowerCase().includes(searchQ))
    : classes
  const pageCount = Math.max(1, Math.ceil(filtered.length / CLASS_PAGE_SIZE))
  const pageSafe = Math.min(page, pageCount - 1)
  const pageItems = filtered.slice(
    pageSafe * CLASS_PAGE_SIZE,
    pageSafe * CLASS_PAGE_SIZE + CLASS_PAGE_SIZE,
  )

  const openAdd = () => {
    setAddName('')
    setAddColor('#0f766e')
    setAddOpen(true)
  }

  const closeAdd = () => {
    if (is('add')) return
    setAddOpen(false)
  }

  const addClass = async () => {
    const next = addName.trim()
    if (!next) return
    await run('add', async () => {
      try {
        await api<ProjectClass>(`/v1/projects/${projectId}/classes`, {
          method: 'POST',
          body: JSON.stringify({ name: next, color: addColor }),
        })
        setAddOpen(false)
        setAddName('')
        await reload(true)
        appToast.success(`已添加「${next}」`)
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
            placeholder="搜索类别名…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(0)
            }}
            style={{ maxWidth: 260 }}
          />
          {searchQ ? (
            <span style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}>
              匹配 {filtered.length} / {classes.length}
            </span>
          ) : null}
          <span style={{ flex: 1 }} />
          {canWrite ? (
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              onClick={openAdd}
            >
              添加类别
            </button>
          ) : (
            <span style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
              当前角色只能查看
            </span>
          )}
          <Link to={pp('/datasets')} className="lt-btn">
            去数据集
          </Link>
        </div>

        {classes.length === 0 ? (
          <StateBlock
            title="还没有类别"
            description="点「添加类别」创建展示名称与颜色；创建后会出现在各数据集启用列表中。"
            action={
              canWrite ? (
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  onClick={openAdd}
                >
                  添加类别
                </button>
              ) : undefined
            }
          />
        ) : (
          <div style={{ display: 'grid', gap: 8 }}>
            <ListPager
              page={pageSafe}
              pageCount={pageCount}
              total={filtered.length}
              unit="个类别"
              onPrev={() =>
                setPage((p) => Math.max(0, Math.min(p, pageCount - 1) - 1))
              }
              onNext={() =>
                setPage((p) =>
                  Math.min(pageCount - 1, Math.min(p, pageCount - 1) + 1),
                )
              }
            />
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
                  {pageItems.length === 0 ? (
                    <tr>
                      <td
                        colSpan={canWrite ? 5 : 4}
                        style={{ color: 'var(--lt-fg-muted)' }}
                      >
                        无匹配类别
                      </td>
                    </tr>
                  ) : (
                    pageItems.map((c) => (
                      <tr key={c.id}>
                        <td>
                          <div style={{ fontWeight: 600 }}>{c.name}</div>
                        </td>
                        <td>
                          <span
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 8,
                            }}
                          >
                            {canWrite ? (
                              <input
                                type="color"
                                title="修改颜色"
                                value={c.color || '#0f766e'}
                                disabled={is(`color:${c.id}`)}
                                onChange={(e) =>
                                  void changeColor(c, e.target.value)
                                }
                                style={{
                                  width: 28,
                                  height: 28,
                                  padding: 0,
                                  border: '1px solid var(--lt-border)',
                                  borderRadius: 4,
                                  background: 'transparent',
                                  cursor: is(`color:${c.id}`)
                                    ? 'not-allowed'
                                    : 'pointer',
                                }}
                              />
                            ) : (
                              <span
                                style={{
                                  width: 28,
                                  height: 28,
                                  borderRadius: 4,
                                  background: c.color || '#0f766e',
                                  border: '1px solid var(--lt-border)',
                                  display: 'inline-block',
                                }}
                              />
                            )}
                            <span className="mono" style={{ fontSize: 12 }}>
                              {c.color || '—'}
                            </span>
                          </span>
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
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      <Modal
        open={addOpen}
        title="添加类别"
        onClose={closeAdd}
        footer={
          <>
            <button
              type="button"
              className="lt-btn"
              disabled={is('add')}
              onClick={closeAdd}
            >
              取消
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('add') || !addName.trim()}
              onClick={() => void addClass()}
            >
              {is('add') ? '添加中…' : '添加'}
            </button>
          </>
        }
      >
        <div style={{ display: 'grid', gap: 12 }}>
          <label style={{ display: 'grid', gap: 6 }}>
            <span style={{ fontSize: 13 }}>展示名称</span>
            <input
              className="lt-input"
              autoFocus
              placeholder="例如：划痕"
              value={addName}
              onChange={(e) => setAddName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void addClass()
              }}
            />
          </label>
          <label
            style={{
              display: 'flex',
              gap: 10,
              alignItems: 'center',
              fontSize: 13,
            }}
          >
            <span>颜色</span>
            <input
              type="color"
              title="颜色"
              value={addColor}
              onChange={(e) => setAddColor(e.target.value)}
              style={{ width: 36, height: 32, padding: 0, border: 'none' }}
            />
            <span className="mono" style={{ fontSize: 12 }}>
              {addColor}
            </span>
          </label>
        </div>
      </Modal>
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
