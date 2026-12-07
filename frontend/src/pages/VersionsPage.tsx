import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import type { Dataset, Version, VersionsPage } from '../lib/types'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { useAppStore } from '../store/appStore'
import { appToast } from '../store/toastStore'
import { setStoredDataset } from '../lib/workspaceStorage'

const VERSION_PAGE_SIZE = 60

function formatCreatedAt(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function splitCounts(v: Version): {
  train: number | null
  val: number | null
  test: number | null
} {
  const c = v.change_summary?.split?.counts
  if (!c) return { train: null, val: null, test: null }
  return {
    train: c.train ?? 0,
    val: c.val ?? 0,
    test: c.test ?? 0,
  }
}

function VersionsInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const { isOwner } = useProjectRoles(projectId)
  const [params, setParams] = useSearchParams()
  const filterDatasetId = params.get('dataset') || ''

  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [versions, setVersions] = useState<Version[]>([])
  const [versionsTotal, setVersionsTotal] = useState(0)
  const [versionsPage, setVersionsPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [listLoading, setListLoading] = useState(true)
  const { is } = useActionPending()

  const setDatasetFilter = useCallback(
    (id: string) => {
      if (!id) {
        setParams({}, { replace: true })
        return
      }
      setParams({ dataset: id }, { replace: true })
      const ds = datasets.find((d) => d.id === id)
      if (ds) setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
    },
    [datasets, projectId, setParams],
  )

  const publishHref = filterDatasetId
    ? `/versions/publish?dataset=${filterDatasetId}`
    : '/versions/publish'

  const versionsPageCount = Math.max(
    1,
    Math.ceil(versionsTotal / VERSION_PAGE_SIZE),
  )

  const reloadVersions = useCallback(
    async (pageIndex = 0) => {
      setLoading(true)
      try {
        const qs = new URLSearchParams()
        if (filterDatasetId) qs.set('dataset_id', filterDatasetId)
        qs.set('limit', String(VERSION_PAGE_SIZE))
        qs.set('offset', String(pageIndex * VERSION_PAGE_SIZE))
        const page = await api<VersionsPage>(
          `/v1/projects/${projectId}/versions?${qs}`,
        )
        setVersions(page.items)
        setVersionsTotal(page.total)
        setVersionsPage(pageIndex)
        if (filterDatasetId) {
          const ds = datasets.find((d) => d.id === filterDatasetId)
          if (ds) setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
        }
      } catch (e) {
        appToast.error(formatError(e))
        setVersions([])
        setVersionsTotal(0)
        setVersionsPage(0)
      } finally {
        setLoading(false)
      }
    },
    [projectId, filterDatasetId, datasets],
  )

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setListLoading(true)
      try {
        const list = await api<Dataset[]>(`/v1/projects/${projectId}/datasets`)
        if (cancelled) return
        setDatasets(list)
        const fromUrl = params.get('dataset')
        if (
          fromUrl &&
          list.length > 0 &&
          !list.some((d) => d.id === fromUrl)
        ) {
          setStoredDataset(null, { projectId })
          setParams({}, { replace: true })
        }
      } catch (e) {
        if (!cancelled) appToast.error(formatError(e))
      } finally {
        if (!cancelled) setListLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  useEffect(() => {
    if (listLoading) return
    void reloadVersions(0)
  }, [listLoading, reloadVersions])

  if (listLoading && versions.length === 0) return <LoadingBlock />

  if (!listLoading && datasets.length === 0) {
    return (
      <StateBlock
        title="尚无数据集"
        description="先创建数据集并完成标注，再来发版与导出。"
        action={
          <Link to="/datasets" className="lt-btn lt-btn-primary">
            前往数据集
          </Link>
        }
      />
    )
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>版本列表</h1>
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              gap: 8,
              margin: '0.35rem 0 0.5rem',
            }}
          >
            <span style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
              数据集
            </span>
            <select
              className="lt-select"
              value={filterDatasetId}
              disabled={listLoading || datasets.length === 0}
              onChange={(e) => setDatasetFilter(e.target.value)}
              style={{ minWidth: 180 }}
              aria-label="按数据集过滤"
            >
              <option value="">全部数据集</option>
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>
          <p>
            列出本项目全部已发版本。可按数据集过滤；点某一行进入版本详情。发版请用侧栏「发布版本」。
          </p>
        </div>
        <div
          style={{
            display: 'flex',
            gap: 8,
            flexWrap: 'wrap',
            alignItems: 'center',
          }}
        >
          {filterDatasetId ? (
            <Link
              to={`/annotate?dataset=${filterDatasetId}`}
              className="lt-btn"
            >
              工作区标注
            </Link>
          ) : null}
          {isOwner ? (
            <Link to={publishHref} className="lt-btn lt-btn-primary">
              发布版本
            </Link>
          ) : null}
        </div>
      </div>

      {!isOwner ? (
        <p
          className="lt-panel"
          style={{
            padding: '0.85rem 1rem',
            marginBottom: '1rem',
            fontSize: 13,
            color: 'var(--lt-fg-muted)',
          }}
        >
          仅负责人可发版。标注员与只读成员可浏览版本并导出。
        </p>
      ) : null}

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        {loading && versionsTotal === 0 ? (
          <LoadingBlock />
        ) : versionsTotal === 0 ? (
          <StateBlock
            title="尚无版本"
            description={
              filterDatasetId
                ? '该数据集还没有发版。可前往「发布版本」。'
                : '本项目还没有发版。可前往「发布版本」选择数据集后发布。'
            }
            action={
              isOwner ? (
                <Link to={publishHref} className="lt-btn lt-btn-primary">
                  发布版本
                </Link>
              ) : undefined
            }
          />
        ) : (
          <div className="lt-table-wrap">
            <ListPager
              page={versionsPage}
              pageCount={versionsPageCount}
              total={versionsTotal}
              pending={loading || is('versions')}
              unit="个"
              onPrev={() => void reloadVersions(versionsPage - 1)}
              onNext={() => void reloadVersions(versionsPage + 1)}
            />
            <table className="lt-table">
              <thead>
                <tr>
                  <th>版本</th>
                  <th>数据集</th>
                  <th>训练集</th>
                  <th>验证集</th>
                  <th>测试集</th>
                  <th>发版时间</th>
                  <th>发版人</th>
                  <th>备注</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((v) => {
                  const counts = splitCounts(v)
                  return (
                    <tr
                      key={v.id}
                      onClick={() => navigate(`/versions/${v.id}`)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{v.name}</div>
                        {v.change_summary ? (
                          <div
                            style={{
                              fontSize: 12,
                              color: 'var(--lt-fg-subtle)',
                              marginTop: 2,
                            }}
                          >
                            +{v.change_summary.added ?? 0} / −
                            {v.change_summary.removed ?? 0} / ~
                            {v.change_summary.changedAnnotations ?? 0}
                          </div>
                        ) : (
                          <div
                            style={{
                              fontSize: 12,
                              color: 'var(--lt-fg-subtle)',
                              marginTop: 2,
                            }}
                          >
                            首版
                          </div>
                        )}
                      </td>
                      <td>{v.dataset_name || '—'}</td>
                      <td>{counts.train ?? '—'}</td>
                      <td>{counts.val ?? '—'}</td>
                      <td>{counts.test ?? '—'}</td>
                      <td>{formatCreatedAt(v.created_at)}</td>
                      <td>
                        {v.created_by_username || v.created_by || '—'}
                      </td>
                      <td
                        style={{
                          maxWidth: 220,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          color: v.note
                            ? 'var(--lt-fg)'
                            : 'var(--lt-fg-subtle)',
                        }}
                        title={v.note || undefined}
                      >
                        {v.note || '—'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export function VersionsPage() {
  return (
    <RequireProject>
      <VersionsInner />
    </RequireProject>
  )
}
