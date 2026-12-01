import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import type { Dataset, Version, VersionsPage } from '../lib/types'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { Modal } from '../components/Modal'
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
  const [publishOpen, setPublishOpen] = useState(false)
  const [publishDatasetId, setPublishDatasetId] = useState('')
  const [parentVersion, setParentVersion] = useState<Version | null>(null)
  const [parentLoading, setParentLoading] = useState(false)
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [splitMode, setSplitMode] = useState<'random' | 'preserve'>('random')
  const [splitTrain, setSplitTrain] = useState(0.7)
  const [splitVal, setSplitVal] = useState(0.2)
  const [splitTest, setSplitTest] = useState(0.1)
  const [splitSeed, setSplitSeed] = useState(42)
  const [loading, setLoading] = useState(true)
  const [listLoading, setListLoading] = useState(true)
  const { is, run } = useActionPending()

  const publishDataset = useMemo(
    () => datasets.find((d) => d.id === publishDatasetId) ?? null,
    [datasets, publishDatasetId],
  )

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

  const openPublish = () => {
    const initial = filterDatasetId || datasets[0]?.id || ''
    setPublishDatasetId(initial)
    setName('')
    setNote('')
    setSplitMode('random')
    setSplitTrain(0.7)
    setSplitVal(0.2)
    setSplitTest(0.1)
    setSplitSeed(42)
    setPublishOpen(true)
  }

  const closePublish = () => {
    if (is('publish')) return
    setPublishOpen(false)
  }

  const splitSum =
    Math.round((splitTrain + splitVal + splitTest) * 1000) / 1000
  const splitOk = Math.abs(splitSum - 1) < 0.001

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

  useEffect(() => {
    if (!publishOpen || !publishDatasetId) {
      setParentVersion(null)
      return
    }
    let cancelled = false
    setParentLoading(true)
    void api<VersionsPage>(
      `/v1/datasets/${publishDatasetId}/versions?limit=1&offset=0`,
    )
      .then((page) => {
        if (!cancelled) setParentVersion(page.items[0] ?? null)
      })
      .catch((e) => {
        if (!cancelled) {
          setParentVersion(null)
          appToast.error(formatError(e))
        }
      })
      .finally(() => {
        if (!cancelled) setParentLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [publishOpen, publishDatasetId])

  const publish = async () => {
    if (!publishDatasetId || !name.trim()) return
    if (splitMode === 'random' && !splitOk) return
    await run('publish', async () => {
      try {
        const parent = parentVersion?.id ?? null
        const ver = await api<Version>(
          `/v1/datasets/${publishDatasetId}/versions`,
          {
            method: 'POST',
            body: JSON.stringify({
              name: name.trim(),
              note: note.trim() || null,
              parent_id: parent,
              split_mode: splitMode,
              split_train: splitTrain,
              split_val: splitVal,
              split_test: splitTest,
              split_seed: splitSeed,
            }),
          },
        )
        const dsName = publishDataset?.name || ''
        setStoredDataset(
          { id: publishDatasetId, name: dsName },
          { projectId },
        )
        setPublishOpen(false)
        const counts = ver.change_summary?.split?.counts
        appToast.success(
          splitMode === 'preserve'
            ? `已发版 ${ver.name}（保留工作区划分` +
                (counts
                  ? ` ${counts.train ?? 0}/${counts.val ?? 0}/${counts.test ?? 0}`
                  : '') +
                `）`
            : `已发版 ${ver.name}（${ver.entry_count} 条）· 按 ${splitTrain}/${splitVal}/${splitTest} 随机划分`,
        )
        // 发版后切到该数据集过滤，便于立刻看到新版本
        if (filterDatasetId !== publishDatasetId) {
          setParams({ dataset: publishDatasetId }, { replace: true })
        } else {
          await reloadVersions()
        }
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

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
          <h1>版本</h1>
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
            列出本项目全部已发版本。可按数据集过滤；点某一行进入版本详情。发版请用右上角按钮。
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
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              onClick={openPublish}
            >
              发布版本
            </button>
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

      <Modal
        open={publishOpen}
        title="发布版本"
        onClose={closePublish}
        footer={
          <>
            <button
              type="button"
              className="lt-btn"
              disabled={is('publish')}
              onClick={closePublish}
            >
              取消
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={
                is('publish') ||
                !publishDatasetId ||
                !name.trim() ||
                (splitMode === 'random' && !splitOk)
              }
              onClick={() => void publish()}
            >
              {is('publish') ? '发版中…' : '发布'}
            </button>
          </>
        }
      >
        <div style={{ display: 'grid', gap: 12 }}>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>数据集</span>
            <select
              className="lt-select"
              value={publishDatasetId}
              onChange={(e) => setPublishDatasetId(e.target.value)}
              aria-label="选择要发版的数据集"
            >
              <option value="" disabled>
                选择数据集…
              </option>
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>版本名</span>
            <input
              className="lt-input"
              placeholder="如 v1"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoFocus
            />
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>备注（可选）</span>
            <input
              className="lt-input"
              placeholder="本次发版说明"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          <fieldset style={{ margin: 0, border: 'none', padding: 0 }}>
            <legend
              style={{
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
                marginBottom: 6,
              }}
            >
              划分方式
            </legend>
            <div style={{ display: 'grid', gap: 6 }}>
              <label
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'flex-start',
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="splitMode"
                  checked={splitMode === 'random'}
                  onChange={() => setSplitMode('random')}
                  style={{ marginTop: 3 }}
                />
                <span>
                  <strong>按比例随机划分</strong>
                  <span style={{ color: 'var(--lt-fg-subtle)' }}>
                    （手建标注主路径）
                  </span>
                </span>
              </label>
              <label
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'flex-start',
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="splitMode"
                  checked={splitMode === 'preserve'}
                  onChange={() => setSplitMode('preserve')}
                  style={{ marginTop: 3 }}
                />
                <span>
                  <strong>保留工作区已有划分</strong>
                  <span style={{ color: 'var(--lt-fg-subtle)' }}>
                    （YOLO 导入 / 服务器加载的 train·val·test）
                  </span>
                </span>
              </label>
            </div>
          </fieldset>
          {splitMode === 'random' ? (
            <div>
              <div
                style={{
                  fontSize: 13,
                  color: 'var(--lt-fg-muted)',
                  marginBottom: 6,
                }}
              >
                划分比例（之和须为 1）
              </div>
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  alignItems: 'center',
                }}
              >
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  train
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitTrain}
                    onChange={(e) => setSplitTrain(Number(e.target.value))}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  val
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitVal}
                    onChange={(e) => setSplitVal(Number(e.target.value))}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  test
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitTest}
                    onChange={(e) => setSplitTest(Number(e.target.value))}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  seed
                  <input
                    className="lt-input"
                    type="number"
                    value={splitSeed}
                    onChange={(e) => setSplitSeed(Number(e.target.value))}
                    style={{ width: 80, marginLeft: 6 }}
                  />
                </label>
              </div>
            </div>
          ) : (
            <p
              style={{
                margin: 0,
                fontSize: 13,
                color: 'var(--lt-fg-subtle)',
              }}
            >
              将冻结当前工作区每张图的 train/val/test。若仍有未划分成员，发版会失败。
            </p>
          )}
          <p
            style={{
              margin: 0,
              fontSize: 13,
              color: 'var(--lt-fg-subtle)',
            }}
          >
            父版本：
            {parentLoading
              ? '加载中…'
              : (parentVersion?.name ?? '（首版无父）')}
            {splitMode === 'random'
              ? ` · 比例之和 ${splitSum}${!splitOk ? '（请调整为 1）' : ''}`
              : ' · 保留已有划分'}
            {' · '}
            未提交完会被拒绝
          </p>
        </div>
      </Modal>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        {loading && versionsTotal === 0 ? (
          <LoadingBlock />
        ) : versionsTotal === 0 ? (
          <StateBlock
            title="尚无版本"
            description={
              filterDatasetId
                ? '该数据集还没有发版。点右上角「发布版本」。'
                : '本项目还没有发版。点右上角「发布版本」选择数据集后发布。'
            }
            action={
              isOwner ? (
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  onClick={openPublish}
                >
                  发布版本
                </button>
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
