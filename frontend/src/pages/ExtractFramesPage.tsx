import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import type {
  LibrariesPage,
  Library,
  ProjectExtractFrame,
  ProjectExtractFramesPage,
  ProjectExtractJob,
  ProjectExtractJobsPage,
} from '../lib/types'
import { extractJobDisplayName } from '../lib/extractJobDisplayName'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { AuthVideoThumb } from '../components/AuthVideoThumb'
import {
  ImageLightbox,
  type LightboxItem,
} from '../components/ImageLightbox'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import { appToast } from '../store/toastStore'
import { logError } from '../lib/log'

const PAGE = 40
const JOB_FILTER_LIMIT = 200

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function jobLabel(j: ProjectExtractJob | ProjectExtractFrame): string {
  if ('extract_job_name' in j) {
    return extractJobDisplayName({
      name: j.extract_job_name,
      video_filename: j.video_filename,
      mode: j.extract_job_mode,
      stride: j.extract_job_stride,
      interval_ms: j.extract_job_interval_ms,
    })
  }
  return extractJobDisplayName(j)
}

function ExtractFramesInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const { is, run } = useActionPending()
  const [params, setParams] = useSearchParams()

  const libraryId = params.get('library') ?? ''
  const videoAssetId = params.get('video') ?? ''
  const extractJobId = params.get('job') ?? ''
  const page = Math.max(0, Number(params.get('page') || '0') || 0)

  const [libraries, setLibraries] = useState<Library[]>([])
  const [jobs, setJobs] = useState<ProjectExtractJob[]>([])
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<ProjectExtractFrame[]>([])
  const [loading, setLoading] = useState(true)
  const [metaLoading, setMetaLoading] = useState(true)
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null)

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const patchParams = useCallback(
    (patch: Record<string, string | null>, resetPage = true) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          for (const [key, value] of Object.entries(patch)) {
            if (value == null || value === '') next.delete(key)
            else next.set(key, value)
          }
          if (resetPage) next.delete('page')
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )

  const loadMeta = useCallback(async () => {
    setMetaLoading(true)
    try {
      // 筛选下拉：一次取 API 上限；素材库页打平列表另走分页
      const libs = await api<LibrariesPage>(
        `/v1/projects/${projectId}/libraries?flat=true&limit=200&offset=0`,
      )
      setLibraries(libs.items)
    } catch (e) {
      logError('extract_frames_libraries_failed', e)
      appToast.error(formatError(e))
      setLibraries([])
    } finally {
      setMetaLoading(false)
    }
  }, [projectId])

  const loadJobs = useCallback(
    async (libFilter: string) => {
      await run('filter-jobs', async () => {
        try {
          const qs = new URLSearchParams({
            status: 'all',
            limit: String(JOB_FILTER_LIMIT),
            offset: '0',
          })
          if (libFilter) qs.set('library_id', libFilter)
          const data = await api<ProjectExtractJobsPage>(
            `/v1/projects/${projectId}/extract-jobs?${qs}`,
          )
          setJobs(data.items)
          const videoOk =
            videoAssetId &&
            data.items.some((j) => j.video_asset_id === videoAssetId)
          const jobOk =
            extractJobId && data.items.some((j) => j.id === extractJobId)
          if ((videoAssetId && !videoOk) || (extractJobId && !jobOk)) {
            patchParams({
              video: videoOk ? videoAssetId : null,
              job: jobOk ? extractJobId : null,
            })
          }
        } catch (e) {
          logError('extract_frames_jobs_filter_failed', e)
          appToast.error(formatError(e))
          setJobs([])
        }
      })
    },
    [extractJobId, patchParams, projectId, run, videoAssetId],
  )

  const videoOptions = useMemo(() => {
    const map = new Map<string, string>()
    for (const j of jobs) {
      if (!map.has(j.video_asset_id)) {
        map.set(j.video_asset_id, j.video_filename || j.video_asset_id)
      }
    }
    return [...map.entries()].map(([id, name]) => ({ id, name }))
  }, [jobs])

  const jobsForFilter = useMemo(() => {
    if (!videoAssetId) return jobs
    return jobs.filter((j) => j.video_asset_id === videoAssetId)
  }, [jobs, videoAssetId])

  const reload = useCallback(
    async (pageIndex = 0) => {
      setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (libraryId) qs.set('library_id', libraryId)
        if (videoAssetId) qs.set('video_asset_id', videoAssetId)
        if (extractJobId) qs.set('extract_job_id', extractJobId)
        const data = await api<ProjectExtractFramesPage>(
          `/v1/projects/${projectId}/extract-frames?${qs}`,
        )
        setItems(data.items)
        setTotal(data.total)
      } catch (e) {
        logError('extract_frames_list_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        setLoading(false)
      }
    },
    [extractJobId, libraryId, projectId, videoAssetId],
  )

  const goPage = (nextPage: number) => {
    if (nextPage < 0 || nextPage >= pageCount || is('list')) return
    patchParams({ page: nextPage > 0 ? String(nextPage) : null }, false)
  }

  useEffect(() => {
    void loadMeta()
  }, [loadMeta])

  useEffect(() => {
    void loadJobs(libraryId)
  }, [loadJobs, libraryId])

  useEffect(() => {
    if (
      extractJobId &&
      jobs.length > 0 &&
      !jobsForFilter.some((j) => j.id === extractJobId)
    ) {
      patchParams({ job: null })
    }
  }, [jobsForFilter, extractJobId, jobs.length, patchParams])

  useEffect(() => {
    void reload(page)
  }, [reload, page])

  const lightboxItems: LightboxItem[] = items.map((row) => ({
    id: row.asset_id,
    title: row.filename,
    subtitle: [
      row.library_name || '未归属库',
      row.video_filename || '源视频',
      jobLabel(row),
      formatCreatedAt(row.created_at),
    ].join(' · '),
  }))

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>素材(抽帧)</h1>
          <p>
            这些素材来源于素材库中的视频抽帧。可按素材库、源视频、抽帧任务筛选；点预览可放大并翻页。
          </p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.65rem',
            alignItems: 'center',
            marginBottom: '0.75rem',
          }}
        >
          <label>
            素材库{' '}
            <select
              value={libraryId}
              disabled={metaLoading}
              onChange={(e) => {
                patchParams({
                  library: e.target.value || null,
                  video: null,
                  job: null,
                })
              }}
            >
              <option value="">全部</option>
              {libraries.map((lib) => (
                <option key={lib.id} value={lib.id}>
                  {lib.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            源视频{' '}
            <select
              value={videoAssetId}
              disabled={is('filter-jobs')}
              onChange={(e) => {
                patchParams({
                  video: e.target.value || null,
                  job: null,
                })
              }}
            >
              <option value="">全部</option>
              {videoOptions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            抽帧任务{' '}
            <select
              value={extractJobId}
              disabled={is('filter-jobs')}
              onChange={(e) =>
                patchParams({ job: e.target.value || null })
              }
            >
              <option value="">全部</option>
              {jobsForFilter.map((j) => (
                <option key={j.id} value={j.id}>
                  {jobLabel(j)}
                </option>
              ))}
            </select>
          </label>
        </div>

        {loading && total === 0 ? (
          <LoadingBlock />
        ) : total === 0 ? (
          <StateBlock
            title="暂无抽帧素材"
            description="请先在素材库对视频抽帧；完成后会出现在此列表。"
          />
        ) : (
          <>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={is('list') || loading}
              unit="张"
              onPrev={() => goPage(page - 1)}
              onNext={() => goPage(page + 1)}
            />
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th style={{ width: 72 }}>预览</th>
                    <th>文件名</th>
                    <th>素材库</th>
                    <th>源视频</th>
                    <th>抽帧任务</th>
                    <th style={{ width: 168 }}>抽帧时间</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row, idx) => (
                    <tr key={row.asset_id}>
                      <td>
                        <button
                          type="button"
                          className="lt-btn lt-btn-ghost"
                          style={{ padding: 2, lineHeight: 0 }}
                          title="放大预览"
                          onClick={() => setLightboxIndex(idx)}
                        >
                          <AuthVideoThumb
                            assetId={row.asset_id}
                            mediaKind="image"
                            width={64}
                            height={40}
                          />
                        </button>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }} title={row.filename}>
                          {row.filename}
                        </div>
                        {row.frame_index != null ? (
                          <div
                            className="mono"
                            style={{
                              fontSize: 11,
                              color: 'var(--lt-fg-subtle)',
                            }}
                          >
                            帧 {row.frame_index}
                            {row.time_ms != null
                              ? ` · ${(row.time_ms / 1000).toFixed(3)}s`
                              : ''}
                          </div>
                        ) : null}
                      </td>
                      <td>{row.library_name || '—'}</td>
                      <td title={row.video_filename || row.video_asset_id}>
                        {row.video_filename || '—'}
                      </td>
                      <td title={jobLabel(row)}>{jobLabel(row)}</td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {formatCreatedAt(row.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ListPager
              page={page}
              pageCount={pageCount}
              total={total}
              pending={is('list') || loading}
              unit="张"
              onPrev={() => goPage(page - 1)}
              onNext={() => goPage(page + 1)}
            />
          </>
        )}
      </section>

      {lightboxIndex != null && lightboxItems.length > 0 ? (
        <ImageLightbox
          items={lightboxItems}
          index={lightboxIndex}
          onClose={() => setLightboxIndex(null)}
          onIndexChange={setLightboxIndex}
        />
      ) : null}
    </div>
  )
}

export function ExtractFramesPage() {
  return (
    <RequireProject>
      <ExtractFramesInner />
    </RequireProject>
  )
}
