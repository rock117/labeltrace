import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type { Tag } from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { appConfirm, appPrompt } from '../store/dialogStore'

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function TagsInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const { canWrite } = useProjectRoles(projectId)
  const [tags, setTags] = useState<Tag[]>([])
  const [name, setName] = useState('')
  const [loading, setLoading] = useState(true)
  const { is, run } = useActionPending()

  const reloadTags = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true)
      try {
        const list = await api<Tag[]>(`/v1/projects/${projectId}/tags`)
        setTags(list)
      } catch (e) {
        appToast.error(formatError(e))
        setTags([])
      } finally {
        setLoading(false)
      }
    },
    [projectId],
  )

  useEffect(() => {
    void reloadTags()
  }, [reloadTags])

  const create = async () => {
    const next = name.trim()
    if (!next) return
    await run('create', async () => {
      try {
        await api<Tag>(`/v1/projects/${projectId}/tags`, {
          method: 'POST',
          body: JSON.stringify({ name: next }),
        })
        setName('')
        await reloadTags(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const renameTag = async (tag: Tag) => {
    const next = await appPrompt({
      title: '重命名标签',
      label: '名称',
      defaultValue: tag.name,
      confirmLabel: '保存',
    })
    if (next == null) return
    const trimmed = next.trim()
    if (!trimmed || trimmed === tag.name) return
    await run(`rename:${tag.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/tags/${tag.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ name: trimmed }),
        })
        await reloadTags(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const removeTag = async (tag: Tag) => {
    const ok = await appConfirm({
      title: '删除标签',
      description: `删除「${tag.name}」？素材上的该标签关联会一并去掉，素材文件保留。`,
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`delete:${tag.id}`, async () => {
      try {
        await api(`/v1/projects/${projectId}/tags/${tag.id}`, {
          method: 'DELETE',
        })
        await reloadTags(true)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (loading) return <LoadingBlock label="加载标签…" />

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>标签</h1>
          <p>
            项目内扁平标签词表。在素材库右键打标签；跨库查找请用素材搜索。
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
              placeholder="新标签名"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void create()}
              style={{ maxWidth: 220 }}
            />
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('create') || !name.trim()}
              onClick={() => void create()}
            >
              {is('create') ? '添加中…' : '添加标签'}
            </button>
            <Link to={pp("/library")} className="lt-btn">
              去素材库打标签
            </Link>
            <Link to={pp("/assets")} className="lt-btn">
              素材搜索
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
            <Link to={pp("/library")} style={{ marginLeft: 8 }}>
              去素材库
            </Link>
          </p>
        )}

        {tags.length === 0 ? (
          <StateBlock
            title="还没有标签"
            description="在上方添加名称；创建后可到素材库给视频或图片打上。"
          />
        ) : (
          <div className="lt-table-wrap">
            <table className="lt-table">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>素材数</th>
                  <th>创建人</th>
                  <th>创建时间</th>
                  {canWrite ? <th>操作</th> : null}
                </tr>
              </thead>
              <tbody>
                {tags.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.name}</div>
                    </td>
                    <td className="mono">{t.asset_count ?? 0}</td>
                    <td>
                      {t.created_by_username || t.created_by || '—'}
                    </td>
                    <td>{formatCreatedAt(t.created_at)}</td>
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
                            disabled={is(`rename:${t.id}`)}
                            onClick={() => void renameTag(t)}
                          >
                            {is(`rename:${t.id}`) ? '保存中…' : '改名'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn lt-btn-danger"
                            disabled={is(`delete:${t.id}`)}
                            onClick={() => void removeTag(t)}
                          >
                            {is(`delete:${t.id}`) ? '删除中…' : '删除'}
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

export function TagsPage() {
  return (
    <RequireProject>
      <TagsInner />
    </RequireProject>
  )
}
