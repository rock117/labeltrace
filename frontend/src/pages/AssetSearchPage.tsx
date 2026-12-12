import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type {
  Dataset,
  DatasetAsset,
  LibrariesPage,
  Library,
  ProjectMember,
  Tag,
  TaggedAsset,
  TaggedAssetsPage,
} from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { AuthVideoThumb } from '../components/AuthVideoThumb'
import { Modal } from '../components/Modal'
import { logError } from '../lib/log'
import {
  setStoredBrowseKind,
  setStoredLibrary,
} from '../lib/workspaceStorage'

const PAGE_SIZE = 60
const NAME_DEBOUNCE_MS = 350

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function kindLabel(kind: string): string {
  if (kind === 'video') return '视频'
  if (kind === 'image') return '图片'
  return kind
}

function truncateName(name: string, max = 42): string {
  if (name.length <= max) return name
  const extIdx = name.lastIndexOf('.')
  if (extIdx > 0 && name.length - extIdx <= 8) {
    const ext = name.slice(extIdx)
    const head = max - ext.length - 1
    if (head > 8) return `${name.slice(0, head)}…${ext}`
  }
  return `${name.slice(0, max - 1)}…`
}

function AssetSearchInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const { canWrite } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()

  const q = params.get('q') ?? ''
  const kind = params.get('kind') ?? ''
  const libraryId = params.get('library') ?? ''
  const createdBy = params.get('created_by') ?? ''
  const createdFrom = params.get('from') ?? ''
  const createdTo = params.get('to') ?? ''
  const tagIds = params.getAll('tag')
  const page = Math.max(0, Number(params.get('page') || '0') || 0)

  const [qDraft, setQDraft] = useState(q)
  const [tags, setTags] = useState<Tag[]>([])
  const [libraries, setLibraries] = useState<Library[]>([])
  const [members, setMembers] = useState<ProjectMember[]>([])
  const [datasets, setDatasets] = useState<Dataset[]>([])
  /** 上次选用的数据集，仅作弹框默认，不出现在筛选栏 */
  const [lastDatasetId, setLastDatasetId] = useState('')
  const [addOpen, setAddOpen] = useState(false)
  const [addDatasetId, setAddDatasetId] = useState('')
  const [tagOpen, setTagOpen] = useState(false)
  const [tagPicked, setTagPicked] = useState<Set<string>>(() => new Set())
  /** id → media_kind；图片与视频均可勾选（入集时只取图片） */
  const [picked, setPicked] = useState<Map<string, string>>(
    () => new Map(),
  )
  const [result, setResult] = useState<TaggedAssetsPage | null>(null)
  const [loading, setLoading] = useState(true)
  const [metaLoading, setMetaLoading] = useState(true)
  const [preview, setPreview] = useState<TaggedAsset | null>(null)

  const hasFilters = Boolean(
    q ||
      kind ||
      libraryId ||
      createdBy ||
      createdFrom ||
      createdTo ||
      tagIds.length,
  )

  const patchParams = useCallback(
    (patch: Record<string, string | string[] | null>, resetPage = true) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          for (const [key, value] of Object.entries(patch)) {
            next.delete(key)
            if (value == null || value === '') continue
            if (Array.isArray(value)) {
              for (const v of value) {
                if (v) next.append(key, v)
              }
            } else {
              next.set(key, value)
            }
          }
          if (resetPage) next.delete('page')
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )

  useEffect(() => {
    setQDraft(q)
  }, [q])

  useEffect(() => {
    const t = window.setTimeout(() => {
      const next = qDraft.trim()
      if (next === q) return
      patchParams({ q: next || null })
    }, NAME_DEBOUNCE_MS)
    return () => window.clearTimeout(t)
  }, [qDraft, q, patchParams])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setMetaLoading(true)
      try {
        const [tagList, libList, memberList, dsList] = await Promise.all([
          api<Tag[]>(`/v1/projects/${projectId}/tags`),
          api<LibrariesPage>(
            `/v1/projects/${projectId}/libraries?flat=true&limit=200&offset=0`,
          ),
          api<ProjectMember[]>(`/v1/projects/${projectId}/members`),
          api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
        ])
        if (cancelled) return
        setTags(tagList)
        setLibraries(libList.items)
        setMembers(memberList)
        setDatasets(dsList)
        setLastDatasetId((prev) =>
          prev && dsList.some((d) => d.id === prev)
            ? prev
            : dsList[0]?.id ?? '',
        )
      } catch (e) {
        if (!cancelled) {
          logError('asset_search_meta_failed', e)
          appToast.error(formatError(e))
          setTags([])
          setLibraries([])
          setMembers([])
          setDatasets([])
          setLastDatasetId('')
        }
      } finally {
        if (!cancelled) setMetaLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId])

  const queryKey = useMemo(
    () =>
      JSON.stringify({
        q,
        kind,
        libraryId,
        createdBy,
        createdFrom,
        createdTo,
        tagIds: [...tagIds].sort(),
        page,
      }),
    [q, kind, libraryId, createdBy, createdFrom, createdTo, tagIds, page],
  )

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const qs = new URLSearchParams()
        qs.set('limit', String(PAGE_SIZE))
        qs.set('offset', String(page * PAGE_SIZE))
        if (q.trim()) qs.set('q', q.trim())
        if (kind === 'image' || kind === 'video') {
          qs.append('media_kind', kind)
        }
        if (libraryId) qs.set('library_id', libraryId)
        if (createdBy) qs.set('created_by', createdBy)
        if (createdFrom) qs.set('created_from', createdFrom)
        if (createdTo) qs.set('created_to', createdTo)
        for (const tid of tagIds) qs.append('tag_ids', tid)
        const pageRes = await api<TaggedAssetsPage>(
          `/v1/projects/${projectId}/assets?${qs.toString()}`,
        )
        if (!cancelled) setResult(pageRes)
      } catch (e) {
        if (!cancelled) {
          logError('asset_search_failed', e)
          appToast.error(formatError(e))
          setResult({ items: [], total: 0, limit: PAGE_SIZE, offset: 0 })
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, queryKey])

  const toggleTag = (id: string) => {
    const set = new Set(tagIds)
    if (set.has(id)) set.delete(id)
    else set.add(id)
    patchParams({ tag: [...set] })
  }

  const openInLibrary = (row: TaggedAsset) => {
    if (!row.library_id) {
      appToast.error('该素材没有主归属素材库')
      return
    }
    setStoredLibrary(
      {
        id: row.library_id,
        name: row.library_name || '素材库',
      },
      { projectId },
    )
    const kind =
      row.media_kind === 'image' || row.media_kind === 'video'
        ? row.media_kind
        : null
    if (kind) setStoredBrowseKind(kind, { projectId })
    const qs = new URLSearchParams()
    qs.set('library', row.library_id)
    if (kind) qs.set('kind', kind)
    if (row.media_kind === 'video') qs.set('video', row.id)
    navigate(pp(`/library?${qs}`))
  }

  const items = result?.items ?? []
  const total = result?.total ?? 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const pageIds = items.map((r) => r.id)
  const pageAllPicked =
    pageIds.length > 0 && pageIds.every((id) => picked.has(id))
  const pageSomePicked = pageIds.some((id) => picked.has(id))
  const pickedImageIds = [...picked.entries()]
    .filter(([, kind]) => kind === 'image')
    .map(([id]) => id)

  const togglePick = (row: TaggedAsset) => {
    if (row.media_kind !== 'image' && row.media_kind !== 'video') return
    setPicked((prev) => {
      const next = new Map(prev)
      if (next.has(row.id)) next.delete(row.id)
      else next.set(row.id, row.media_kind)
      return next
    })
  }

  const togglePagePick = () => {
    setPicked((prev) => {
      const next = new Map(prev)
      if (pageAllPicked) {
        for (const id of pageIds) next.delete(id)
      } else {
        for (const row of items) {
          if (row.media_kind === 'image' || row.media_kind === 'video') {
            next.set(row.id, row.media_kind)
          }
        }
      }
      return next
    })
  }

  const openAddModal = () => {
    if (!canWrite) return
    if (pickedImageIds.length === 0) {
      appToast.error(
        picked.size > 0
          ? '所选里没有图片；视频不能直接加入数据集'
          : '请先勾选图片',
      )
      return
    }
    if (datasets.length === 0) {
      appToast.error('还没有数据集，请先去创建')
      return
    }
    const preferred =
      (lastDatasetId && datasets.some((d) => d.id === lastDatasetId)
        ? lastDatasetId
        : datasets[0]?.id) || ''
    setAddDatasetId(preferred)
    setAddOpen(true)
  }

  const openTagModal = () => {
    if (!canWrite) return
    if (picked.size === 0) {
      appToast.error('请先勾选素材')
      return
    }
    if (tags.length === 0) {
      appToast.error('还没有标签，请先到标签页创建')
      return
    }
    setTagPicked(new Set())
    setTagOpen(true)
  }

  const confirmAddToDataset = async () => {
    if (!canWrite || !addDatasetId || pickedImageIds.length === 0) return
    const assetIds = [...pickedImageIds]
    const dsId = addDatasetId
    await run('add-dataset', async () => {
      try {
        const added = await api<DatasetAsset[]>(
          `/v1/datasets/${dsId}/assets`,
          {
            method: 'POST',
            body: JSON.stringify({
              asset_ids: assetIds,
              split: 'unassigned',
            }),
          },
        )
        setPicked((prev) => {
          const next = new Map(prev)
          for (const id of assetIds) next.delete(id)
          return next
        })
        setLastDatasetId(dsId)
        setAddOpen(false)
        const dsName = datasets.find((d) => d.id === dsId)?.name || '数据集'
        appToast.success(`已加入「${dsName}」${added.length} 张`)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const confirmAddTags = async () => {
    const assetIds = [...picked.keys()]
    const addIds = [...tagPicked]
    if (assetIds.length === 0 || addIds.length === 0) {
      appToast.error('请至少选择一个要追加的标签')
      return
    }
    await run('tags-batch', async () => {
      try {
        for (const assetId of assetIds) {
          const current = await api<Tag[]>(`/v1/assets/${assetId}/tags`)
          const merged = new Set([
            ...current.map((t) => t.id),
            ...addIds,
          ])
          await api(`/v1/assets/${assetId}/tags`, {
            method: 'PUT',
            body: JSON.stringify({ tag_ids: [...merged] }),
          })
        }
        setTagOpen(false)
        setPicked(new Map())
        appToast.success(
          `已为 ${assetIds.length} 个素材追加 ${addIds.length} 个标签`,
        )
        // 刷新当前页标签列
        const qs = new URLSearchParams()
        qs.set('limit', String(PAGE_SIZE))
        qs.set('offset', String(page * PAGE_SIZE))
        if (q.trim()) qs.set('q', q.trim())
        if (kind === 'image' || kind === 'video') qs.append('media_kind', kind)
        if (libraryId) qs.set('library_id', libraryId)
        if (createdBy) qs.set('created_by', createdBy)
        if (createdFrom) qs.set('created_from', createdFrom)
        if (createdTo) qs.set('created_to', createdTo)
        for (const tid of tagIds) qs.append('tag_ids', tid)
        const pageRes = await api<TaggedAssetsPage>(
          `/v1/projects/${projectId}/assets?${qs.toString()}`,
        )
        setResult(pageRes)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>素材搜索</h1>
          <p>
            按名称、类型、标签、上传人、时间与主归属库检索；可多选后打标签或将图片加入数据集。
            归档浏览请用 <Link to={pp("/library")}>素材库</Link>。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem' }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 8,
            alignItems: 'center',
            marginBottom: 10,
          }}
        >
          <input
            className="lt-input"
            placeholder="名称包含…"
            value={qDraft}
            onChange={(e) => setQDraft(e.target.value)}
            style={{ maxWidth: 220 }}
            aria-label="名称"
          />
          <select
            className="lt-select"
            value={kind}
            onChange={(e) => patchParams({ kind: e.target.value || null })}
            style={{ width: 'auto', minWidth: 110 }}
            aria-label="类型"
          >
            <option value="">全部类型</option>
            <option value="video">视频</option>
            <option value="image">图片</option>
          </select>
          <select
            className="lt-select"
            value={libraryId}
            onChange={(e) => patchParams({ library: e.target.value || null })}
            style={{ width: 'auto', minWidth: 160, maxWidth: 280 }}
            aria-label="素材库"
            disabled={metaLoading}
          >
            <option value="">全部素材库</option>
            {libraries.map((lib) => (
              <option key={lib.id} value={lib.id}>
                {lib.path || lib.name}
              </option>
            ))}
          </select>
          <select
            className="lt-select"
            value={createdBy}
            onChange={(e) =>
              patchParams({ created_by: e.target.value || null })
            }
            style={{ width: 'auto', minWidth: 120 }}
            aria-label="上传人"
            disabled={metaLoading}
          >
            <option value="">全部上传人</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.username || m.user_id}
              </option>
            ))}
          </select>
          <label
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 13,
              color: 'var(--lt-fg-muted)',
            }}
          >
            从
            <input
              className="lt-input"
              type="date"
              value={createdFrom}
              onChange={(e) => patchParams({ from: e.target.value || null })}
              style={{ width: 'auto' }}
            />
          </label>
          <label
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 13,
              color: 'var(--lt-fg-muted)',
            }}
          >
            到
            <input
              className="lt-input"
              type="date"
              value={createdTo}
              onChange={(e) => patchParams({ to: e.target.value || null })}
              style={{ width: 'auto' }}
            />
          </label>
          {hasFilters ? (
            <button
              type="button"
              className="lt-btn"
              onClick={() => {
                setQDraft('')
                setParams(new URLSearchParams(), { replace: true })
              }}
            >
              清除筛选
            </button>
          ) : null}
        </div>

        {!metaLoading && tags.length > 0 ? (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 6,
              marginBottom: 16,
              alignItems: 'center',
            }}
          >
            <span
              style={{
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
                marginRight: 4,
              }}
            >
              标签（可多选，取并集）
            </span>
            {tags.map((t) => {
              const on = tagIds.includes(t.id)
              return (
                <button
                  key={t.id}
                  type="button"
                  className={on ? 'lt-btn lt-btn-primary' : 'lt-btn'}
                  onClick={() => toggleTag(t.id)}
                  aria-pressed={on}
                  style={{ padding: '0.25rem 0.55rem', fontSize: 12 }}
                >
                  {t.name}
                </button>
              )
            })}
          </div>
        ) : null}

        {loading && !result ? (
          <LoadingBlock label="搜索素材…" />
        ) : items.length === 0 ? (
          <StateBlock
            title={hasFilters ? '没有匹配的素材' : '还没有可搜索的素材'}
            description={
              hasFilters
                ? '试试放宽名称、类型、标签、上传人或时间条件。'
                : '先在素材库上传或入库视频/图片，再回来搜索。'
            }
          />
        ) : (
          <>
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 8,
                marginBottom: 8,
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
              }}
            >
              <span>
                共 {total} 条
                {loading ? '（更新中…）' : ''}
                {picked.size > 0
                  ? ` · 已选 ${picked.size}（可跨页）`
                  : ''}
              </span>
              <span>
                第 {page + 1} / {pageCount} 页
              </span>
            </div>

            {canWrite ? (
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 8,
                  alignItems: 'center',
                  marginBottom: 12,
                }}
              >
                <button
                  type="button"
                  className="lt-btn"
                  disabled={
                    is('tags-batch') ||
                    is('add-dataset') ||
                    picked.size === 0
                  }
                  onClick={openTagModal}
                >
                  {`打标签${picked.size ? `（${picked.size}）` : ''}`}
                </button>
                <span
                  title={
                    picked.size === 0
                      ? '请先勾选图片'
                      : pickedImageIds.length === 0
                        ? '仅图片可加入数据集；视频请先抽帧，再将帧加入数据集'
                        : '将所选图片加入数据集（视频不会加入）'
                  }
                  style={{ display: 'inline-flex' }}
                >
                  <button
                    type="button"
                    className="lt-btn lt-btn-primary"
                    disabled={
                      is('add-dataset') ||
                      is('tags-batch') ||
                      pickedImageIds.length === 0
                    }
                    onClick={openAddModal}
                  >
                    {`加入数据集${pickedImageIds.length ? `（${pickedImageIds.length}）` : ''}`}
                  </button>
                </span>
                {picked.size > 0 ? (
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={is('add-dataset') || is('tags-batch')}
                    onClick={() => setPicked(new Map())}
                  >
                    清空勾选
                  </button>
                ) : null}
                {datasets.length === 0 ? (
                  <Link to={pp("/datasets")} className="lt-btn">
                    去创建数据集
                  </Link>
                ) : null}
                <span style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}>
                  图片与视频均可打标签；仅图片可加入数据集
                </span>
              </div>
            ) : null}

            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    {canWrite ? (
                      <th style={{ width: 40 }}>
                        <input
                          type="checkbox"
                          checked={pageAllPicked}
                          ref={(el) => {
                            if (el) {
                              el.indeterminate =
                                pageSomePicked && !pageAllPicked
                            }
                          }}
                          onChange={togglePagePick}
                          disabled={pageIds.length === 0}
                          title="本页全选"
                          aria-label="本页全选"
                        />
                      </th>
                    ) : null}
                    <th style={{ width: 72 }}>预览</th>
                    <th>名称</th>
                    <th style={{ width: 64 }}>类型</th>
                    <th>标签</th>
                    <th>所属素材库</th>
                    <th style={{ width: 100 }}>上传人</th>
                    <th style={{ width: 160 }}>创建时间</th>
                    <th style={{ width: 168 }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => {
                    const canPick =
                      canWrite &&
                      (row.media_kind === 'image' ||
                        row.media_kind === 'video')
                    return (
                      <tr key={row.id}>
                        {canWrite ? (
                          <td>
                            <input
                              type="checkbox"
                              checked={picked.has(row.id)}
                              disabled={!canPick}
                              onChange={() => togglePick(row)}
                              title="勾选后可打标签；图片还可加入数据集"
                              aria-label={`选择 ${row.filename}`}
                            />
                          </td>
                        ) : null}
                        <td>
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost"
                            style={{ padding: 2, lineHeight: 0 }}
                            onClick={() => setPreview(row)}
                            title="预览"
                          >
                            <AuthVideoThumb
                              assetId={row.id}
                              mediaKind={row.media_kind}
                              width={64}
                              height={40}
                            />
                          </button>
                        </td>
                        <td>
                          <div
                            style={{ fontWeight: 600 }}
                            title={row.filename}
                          >
                            {truncateName(row.filename)}
                          </div>
                        </td>
                        <td>{kindLabel(row.media_kind)}</td>
                        <td>
                          {(row.tags ?? []).length === 0
                            ? '—'
                            : (row.tags ?? []).map((t) => t.name).join('、')}
                        </td>
                        <td>{row.library_name || '—'}</td>
                        <td>
                          {row.created_by_username || row.created_by || '—'}
                        </td>
                        <td>{formatCreatedAt(row.created_at)}</td>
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
                              onClick={() => setPreview(row)}
                            >
                              预览
                            </button>
                            <button
                              type="button"
                              className="lt-btn"
                              disabled={!row.library_id}
                              onClick={() => openInLibrary(row)}
                            >
                              打开所在库
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <div
              style={{
                display: 'flex',
                gap: 8,
                marginTop: 12,
                alignItems: 'center',
              }}
            >
              <button
                type="button"
                className="lt-btn"
                disabled={page <= 0 || loading}
                onClick={() =>
                  patchParams(
                    { page: page <= 1 ? null : String(page - 1) },
                    false,
                  )
                }
              >
                上一页
              </button>
              <button
                type="button"
                className="lt-btn"
                disabled={page + 1 >= pageCount || loading}
                onClick={() =>
                  patchParams({ page: String(page + 1) }, false)
                }
              >
                下一页
              </button>
            </div>
          </>
        )}
      </div>

      <Modal
        open={tagOpen}
        title={`打标签 · 已选 ${picked.size} 个`}
        onClose={() => {
          if (!is('tags-batch')) setTagOpen(false)
        }}
        footer={
          <>
            <button
              type="button"
              className="lt-btn"
              disabled={is('tags-batch')}
              onClick={() => setTagOpen(false)}
            >
              取消
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('tags-batch') || tagPicked.size === 0}
              onClick={() => void confirmAddTags()}
            >
              {is('tags-batch') ? '保存中…' : '追加标签'}
            </button>
          </>
        }
      >
        <p style={{ margin: '0 0 12px', color: 'var(--lt-fg-muted)', fontSize: 13 }}>
          勾选的标签将追加到每个素材（保留原有标签）。
        </p>
        {tags.length === 0 ? (
          <p style={{ margin: 0, fontSize: 13 }}>
            还没有标签。请先到 <Link to={pp("/tags")}>标签</Link> 页创建。
          </p>
        ) : (
          <div style={{ display: 'grid', gap: 6 }}>
            {tags.map((t) => {
              const on = tagPicked.has(t.id)
              return (
                <label
                  key={t.id}
                  style={{
                    display: 'inline-flex',
                    gap: 6,
                    alignItems: 'center',
                    cursor: 'pointer',
                    fontSize: 13,
                  }}
                >
                  <input
                    type="checkbox"
                    checked={on}
                    disabled={is('tags-batch')}
                    onChange={() =>
                      setTagPicked((prev) => {
                        const next = new Set(prev)
                        if (on) next.delete(t.id)
                        else next.add(t.id)
                        return next
                      })
                    }
                  />
                  {t.name}
                </label>
              )
            })}
          </div>
        )}
      </Modal>

      <Modal
        open={addOpen}
        title="加入数据集"
        onClose={() => {
          if (!is('add-dataset')) setAddOpen(false)
        }}
        footer={
          <>
            <button
              type="button"
              className="lt-btn"
              disabled={is('add-dataset')}
              onClick={() => setAddOpen(false)}
            >
              取消
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('add-dataset') || !addDatasetId}
              onClick={() => void confirmAddToDataset()}
            >
              {is('add-dataset')
                ? '加入中…'
                : `确认加入（${pickedImageIds.length}）`}
            </button>
          </>
        }
      >
        <p style={{ margin: '0 0 12px', color: 'var(--lt-fg-muted)', fontSize: 13 }}>
          将已勾选的 {pickedImageIds.length} 张图片以引用方式加入所选数据集（不复制文件
          {picked.size > pickedImageIds.length
            ? `；已忽略 ${picked.size - pickedImageIds.length} 个视频`
            : ''}
          ）。
        </p>
        <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
          <span>目标数据集</span>
          <select
            className="lt-select"
            value={addDatasetId}
            onChange={(e) => setAddDatasetId(e.target.value)}
            disabled={is('add-dataset')}
            autoFocus
          >
            {datasets.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        {datasets.length === 0 ? (
          <p style={{ marginTop: 12, fontSize: 13 }}>
            <Link to={pp("/datasets")}>去创建数据集</Link>
          </p>
        ) : null}
      </Modal>

      {preview ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="素材预览"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 80,
            background: 'rgba(15, 23, 42, 0.55)',
            display: 'grid',
            placeItems: 'center',
            padding: 24,
          }}
          onClick={() => setPreview(null)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setPreview(null)
          }}
        >
          <div
            className="lt-panel"
            style={{
              maxWidth: 'min(920px, 96vw)',
              maxHeight: '90vh',
              overflow: 'auto',
              padding: 16,
              width: '100%',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 12,
                marginBottom: 12,
                alignItems: 'flex-start',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600 }} title={preview.filename}>
                  {preview.filename}
                </div>
                <div
                  style={{
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                    marginTop: 4,
                  }}
                >
                  {kindLabel(preview.media_kind)}
                  {preview.library_name
                    ? ` · ${preview.library_name}`
                    : ''}
                  {preview.created_by_username
                    ? ` · ${preview.created_by_username}`
                    : ''}
                </div>
              </div>
              <button
                type="button"
                className="lt-btn"
                onClick={() => setPreview(null)}
              >
                关闭
              </button>
            </div>
            <div
              style={{
                background: 'var(--lt-bg-canvas)',
                borderRadius: 8,
                overflow: 'hidden',
                display: 'grid',
                placeItems: 'center',
                minHeight: 240,
                padding: 8,
              }}
            >
              <AuthVideoThumb
                assetId={preview.id}
                mediaKind={preview.media_kind}
                width={820}
                height={460}
              />
            </div>
            <div style={{ marginTop: 12, display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="lt-btn lt-btn-primary"
                disabled={!preview.library_id}
                onClick={() => {
                  openInLibrary(preview)
                  setPreview(null)
                }}
              >
                打开所在库
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

export function AssetSearchPage() {
  return (
    <RequireProject>
      <AssetSearchInner />
    </RequireProject>
  )
}
