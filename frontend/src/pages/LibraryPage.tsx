import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import type { BrowseRootState } from '../layout/AppShell'
import { ApiError, api } from '../lib/api'
import { logWarn } from '../lib/log'
import type {
  Asset,
  AssetsPage,
  Dataset,
  ExtractJob,
  LibrariesPage,
  Library,
  FrameCandidate,
  FrameCandidatesPage,
  Tag,
} from '../lib/types'
import { extractJobDisplayName } from '../lib/extractJobDisplayName'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { AuthImage } from '../components/AuthImage'
import { AuthVideo } from '../components/AuthVideo'
import { AuthVideoThumb } from '../components/AuthVideoThumb'
import {
  ImageLightbox,
  type LightboxItem,
} from '../components/ImageLightbox'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { ListPager } from '../components/ListPager'
import { RequireProject } from '../components/RequireProject'
import { Modal } from '../components/Modal'
import { ServerIngestPanel } from '../components/ServerIngestPanel'
import { ServerSourceRoots } from '../components/ServerSourceRoots'
import { appConfirm, appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import {
  getStoredBrowseKind,
  getStoredDatasetId,
  getStoredLibrary,
  getStoredLibraryListMode,
  getStoredLibraryVideo,
  setStoredBrowseKind,
  setStoredDataset,
  setStoredExtractJobId,
  setStoredLibrary,
  setStoredLibraryListMode,
  setStoredLibraryVideo,
  type LibraryListMode,
} from '../lib/workspaceStorage'

const PAGE_SIZE = 60
const FRAME_PAGE_SIZE = 60

type BrowseKind = 'video' | 'image'

function extractJobParamLabel(j: {
  mode: string
  stride?: number | null
  interval_ms?: number | null
}): string {
  if (j.mode === 'stride_frames' && j.stride != null) return `每 ${j.stride} 帧`
  if (j.mode === 'interval_ms' && j.interval_ms != null) {
    return j.interval_ms % 1000 === 0
      ? `每 ${j.interval_ms / 1000} 秒`
      : `每 ${j.interval_ms} ms`
  }
  return j.mode
}

function formatCreatedAt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function formatBytes(n?: number | null): string | null {
  if (n == null || !Number.isFinite(n) || n < 0) return null
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

function formatFrameCount(n?: number | null): string | null {
  if (n == null || !Number.isFinite(n) || n <= 0) return null
  return `${Math.round(n).toLocaleString()} 帧`
}

/** stride_frames：约每 stride 取 1 帧（与后端 ffmpeg stride 一致的粗估） */
function estimateStrideFrameCount(
  video: { frame_count?: number | null; duration_ms?: number | null; fps?: number | null },
  stride: number,
): number | null {
  const s = Math.max(1, Math.floor(stride) || 1)
  let total: number | null = null
  if (video.frame_count != null && video.frame_count > 0) {
    total = Math.round(video.frame_count)
  } else if (
    video.duration_ms != null &&
    video.duration_ms > 0 &&
    video.fps != null &&
    video.fps > 0
  ) {
    total = Math.max(1, Math.round((video.duration_ms / 1000) * video.fps))
  }
  if (total == null || total <= 0) return null
  return Math.max(1, Math.ceil(total / s))
}

type DetectPipelineStep = 0 | 1 | 2

function detectPipelineStep(opts: {
  job: ExtractJob | null
  framesTotal: number
  joinedJobId: string | null
}): DetectPipelineStep {
  const { job, framesTotal, joinedJobId } = opts
  if (
    !job ||
    job.status === 'pending' ||
    job.status === 'queued' ||
    job.status === 'running'
  ) {
    return 0
  }
  if (job.status !== 'succeeded' || framesTotal <= 0) return 0
  if (joinedJobId === job.id) return 2
  return 1
}

function formatDuration(ms?: number | null): string | null {
  if (ms == null || !Number.isFinite(ms) || ms < 0) return null
  const sec = ms / 1000
  if (sec < 60) return `${sec.toFixed(1)}s`
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return `${m}:${s.toFixed(1).padStart(4, '0')}`
}

function videoMetaLine(a: Asset): string {
  const bits: string[] = []
  const dur = formatDuration(a.duration_ms)
  if (dur) bits.push(`时长 ${dur}`)
  if (a.fps != null) bits.push(`${a.fps.toFixed(1)} fps`)
  const frames = formatFrameCount(a.frame_count)
  if (frames) bits.push(frames)
  const size = formatBytes(a.size_bytes)
  if (size) bits.push(size)
  if (a.extracted) bits.push('已抽帧')
  return bits.length > 0 ? bits.join(' · ') : '视频'
}

function VideoDetailMeta({ asset }: { asset: Asset }) {
  const rows: { label: string; value: string }[] = []
  const dur = formatDuration(asset.duration_ms)
  if (dur) rows.push({ label: '时长', value: dur })
  if (asset.fps != null) rows.push({ label: '帧率', value: `${asset.fps.toFixed(1)} fps` })
  const frames = formatFrameCount(asset.frame_count)
  if (frames) rows.push({ label: '帧数', value: frames })
  const size = formatBytes(asset.size_bytes)
  if (size) rows.push({ label: '大小', value: size })
  if (asset.width && asset.height) {
    rows.push({ label: '分辨率', value: `${asset.width}×${asset.height}` })
  }
  if (rows.length === 0) {
    return (
      <p style={{ margin: '0.5rem 0 0', fontSize: 12, color: 'var(--lt-fg-subtle)' }}>
        暂无时长等元数据（旧素材可重新入库后补全）
      </p>
    )
  }
  return (
    <dl
      style={{
        margin: '0.5rem 0 0',
        display: 'grid',
        gridTemplateColumns: 'auto 1fr',
        gap: '4px 12px',
        fontSize: 12,
        color: 'var(--lt-fg-muted)',
      }}
    >
      {rows.map((r) => (
        <Fragment key={r.label}>
          <dt style={{ color: 'var(--lt-fg-subtle)' }}>{r.label}</dt>
          <dd className="mono" style={{ margin: 0 }}>
            {r.value}
          </dd>
        </Fragment>
      ))}
    </dl>
  )
}

function LibraryInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const location = useLocation()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const libraryParam = params.get('library')
  const videoParam = params.get('video')
  const jobParam = params.get('job')
  const kindParam = params.get('kind')
  const { canWrite, isOwner } = useProjectRoles(projectId)
  const [trail, setTrail] = useState<Library[]>([])
  const [childLibraries, setChildLibraries] = useState<Library[]>([])
  const [library, setLibrary] = useState<Library | null>(null)
  const [listMode, setListMode] = useState<LibraryListMode>(() =>
    getStoredLibraryListMode(),
  )
  const [flatLibraries, setFlatLibraries] = useState<Library[]>([])
  const [flatTotal, setFlatTotal] = useState(0)
  const [flatPage, setFlatPage] = useState(0)
  const [libQuery, setLibQuery] = useState('')
  type FlatSortKey = 'created_at' | 'name' | 'path'
  const [flatSortKey, setFlatSortKey] = useState<FlatSortKey>('created_at')
  const [flatSortAsc, setFlatSortAsc] = useState(false) // created_at 默认降序；名称/路径默认升序
  const [browseKind, setBrowseKind] = useState<BrowseKind>(() => {
    if (kindParam === 'image' || kindParam === 'video') return kindParam
    return getStoredBrowseKind()
  })
  const [assets, setAssets] = useState<Asset[]>([])
  const [total, setTotal] = useState(0)
  const [videoCount, setVideoCount] = useState(0)
  const [imageCount, setImageCount] = useState(0)
  const [page, setPage] = useState(0)
  const [selectedVideo, setSelectedVideo] = useState<Asset | null>(null)
  const [selectedImage, setSelectedImage] = useState<Asset | null>(null)
  const [videoJobs, setVideoJobs] = useState<ExtractJob[]>([])
  const [extractJob, setExtractJob] = useState<ExtractJob | null>(null)
  const [frames, setFrames] = useState<FrameCandidate[]>([])
  const [framesTotal, setFramesTotal] = useState(0)
  const [framesPage, setFramesPage] = useState(0)
  /** 本会话已将某抽帧任务加入数据集（用于进度「去标注」） */
  const [joinedExtractJobId, setJoinedExtractJobId] = useState<string | null>(
    null,
  )
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [stride, setStride] = useState(30)
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [projectTags, setProjectTags] = useState<Tag[]>([])
  const [targetDatasetId, setTargetDatasetId] = useState('')
  const [loading, setLoading] = useState(true)
  const [ingestRoots, setIngestRoots] = useState<string[]>([])
  const { is, run } = useActionPending()
  const [uploadProgress, setUploadProgress] = useState<{
    index: number
    total: number
    name: string
  } | null>(null)
  const [assetMenu, setAssetMenu] = useState<{
    x: number
    y: number
    asset: Asset
  } | null>(null)
  const [libraryMenu, setLibraryMenu] = useState<{
    x: number
    y: number
    library: Library
  } | null>(null)
  /** 库内视频/图片多选（与抽帧候选帧 selected 分开） */
  const [libraryPicked, setLibraryPicked] = useState<Set<string>>(
    () => new Set(),
  )
  const [tagEditor, setTagEditor] = useState<{
    mode: 'single' | 'batch'
    asset?: Asset
    assetIds?: string[]
    picked: Set<string>
  } | null>(null)
  const [lightbox, setLightbox] = useState<{
    items: LightboxItem[]
    index: number
    mode: 'library' | 'frames'
  } | null>(null)
  const [addOpen, setAddOpen] = useState(false)
  const [addView, setAddView] = useState<'choose' | 'server'>('choose')
  const [extractOpen, setExtractOpen] = useState(false)
  /** 素材库视频 → 视频分类：先选集再跳转 */
  const [videoClassifyPick, setVideoClassifyPick] = useState<{
    video: Asset
    datasetId: string
  } | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const currentParentId = library?.id ?? null
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const canAddAssets = canWrite || isOwner

  const openAddModal = () => {
    setAddView('choose')
    setAddOpen(true)
  }

  const closeAddModal = () => {
    setAddOpen(false)
    setAddView('choose')
  }

  const classificationDatasets = datasets.filter((d) =>
    (d.enabled_annotation_types || []).includes('classification'),
  )

  const openVideoClassifyPicker = (video: Asset) => {
    const stored = getStoredDatasetId()
    const preferred =
      (stored && classificationDatasets.some((d) => d.id === stored)
        ? stored
        : null) ||
      classificationDatasets[0]?.id ||
      ''
    setVideoClassifyPick({ video, datasetId: preferred })
  }

  const confirmVideoClassify = () => {
    if (!videoClassifyPick?.datasetId) return
    const ds = classificationDatasets.find(
      (d) => d.id === videoClassifyPick.datasetId,
    )
    if (!ds) {
      appToast.error('请选择已启用整图分类的数据集')
      return
    }
    setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
    setStoredLibraryVideo(
      {
        id: videoClassifyPick.video.id,
        name: videoClassifyPick.video.filename,
      },
      { projectId },
    )
    const videoId = videoClassifyPick.video.id
    const datasetId = ds.id
    setVideoClassifyPick(null)
    navigate(pp(`/annotate/video?dataset=${encodeURIComponent(datasetId)}&video=${encodeURIComponent(videoId)}`),
    )
  }

  const openLibraryLightbox = (assetId: string) => {
    const target = assets.find((a) => a.id === assetId)
    if (!target) return
    const mediaKind = target.media_kind === 'video' ? 'video' : 'image'
    const list = assets.filter((a) => a.media_kind === mediaKind)
    const index = list.findIndex((a) => a.id === assetId)
    if (index < 0) return
    setLightbox({
      mode: 'library',
      index,
      items: list.map((a) => ({
        id: a.id,
        title: a.filename,
        kind: a.media_kind === 'video' ? 'video' : 'image',
        subtitle:
          a.media_kind === 'video'
            ? videoMetaLine(a)
            : [
                a.width && a.height ? `${a.width}×${a.height}` : null,
                formatBytes(a.size_bytes),
              ]
                .filter(Boolean)
                .join(' · ') || undefined,
      })),
    })
  }

  const openFramesLightbox = (frameId: string) => {
    const index = frames.findIndex((f) => f.id === frameId)
    if (index < 0) return
    setLightbox({
      mode: 'frames',
      index,
      items: frames.map((f) => ({
        id: f.id,
        title: f.filename || `帧 #${f.frame_index ?? '—'}`,
        subtitle: `#${f.frame_index ?? '—'} · ${f.time_label}`,
      })),
    })
  }

  const navSeqRef = useRef(0)
  const libraryRef = useRef<Library | null>(null)
  /** 已处理的侧栏「回顶层」token；避免 enterLibrary 引用变化时误重置当前库 */
  const lastBrowseRootRef = useRef<number | null>(null)
  /** 防止 URL effect 与用户操作互相打断时写回过期详情 */
  const urlHydrateSeqRef = useRef(0)

  /** 素材库深链：`?library=&video=&job=&kind=`；换库清空 video/job */
  const patchLibraryUrl = useCallback(
    (patch: {
      library?: string | null
      video?: string | null
      job?: string | null
      kind?: BrowseKind | null
    }) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if ('library' in patch) {
            if (patch.library) next.set('library', patch.library)
            else {
              next.delete('library')
              next.delete('video')
              next.delete('job')
            }
          }
          if ('video' in patch) {
            if (patch.video) next.set('video', patch.video)
            else {
              next.delete('video')
              next.delete('job')
            }
          }
          if ('job' in patch) {
            if (patch.job) next.set('job', patch.job)
            else next.delete('job')
          }
          if ('kind' in patch) {
            if (patch.kind) next.set('kind', patch.kind)
            else next.delete('kind')
          }
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )

  const resolveLibraryTrail = useCallback(
    async (libraryId: string): Promise<{ library: Library; trail: Library[] } | null> => {
      const chain: Library[] = []
      let id: string | null = libraryId
      const seen = new Set<string>()
      while (id) {
        if (seen.has(id)) return null
        seen.add(id)
        try {
          const lib = await api<Library>(`/v1/libraries/${id}`)
          if (lib.project_id !== projectId) return null
          chain.unshift(lib)
          id = lib.parent_id
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) return null
          throw err
        }
      }
      if (chain.length === 0) return null
      return { library: chain[chain.length - 1], trail: chain }
    },
    [projectId],
  )

  const loadChildren = useCallback(
    async (parentId: string | null) => {
      const q = parentId ? `?parent_id=${parentId}` : ''
      return api<Library[]>(`/v1/projects/${projectId}/libraries${q}`)
    },
    [projectId],
  )

  const loadFlatLibraries = useCallback(
    async (
      pageIndex: number,
      query: string,
      sortKey: FlatSortKey,
      sortAsc: boolean,
      parentId: string | null,
    ) => {
      const qs = new URLSearchParams({
        flat: 'true',
        limit: String(PAGE_SIZE),
        offset: String(pageIndex * PAGE_SIZE),
        sort: `${sortKey}_${sortAsc ? 'asc' : 'desc'}`,
      })
      if (parentId) qs.set('parent_id', parentId)
      const term = query.trim()
      if (term) qs.set('q', term)
      return api<LibrariesPage>(
        `/v1/projects/${projectId}/libraries?${qs}`,
      )
    },
    [projectId],
  )

  const applyListMode = useCallback(
    async (next: LibraryListMode) => {
      setListMode(next)
      setStoredLibraryListMode(next, { projectId })
      if (next === 'flat') {
        setFlatPage(0)
        try {
          const data = await loadFlatLibraries(
            0,
            libQuery,
            flatSortKey,
            flatSortAsc,
            currentParentId,
          )
          setFlatLibraries(data.items)
          setFlatTotal(data.total)
        } catch (e) {
          appToast.error(formatError(e))
        }
        return
      }
      setLibQuery('')
      setFlatPage(0)
      setFlatTotal(0)
      try {
        setChildLibraries(await loadChildren(currentParentId))
      } catch (e) {
        appToast.error(formatError(e))
      }
    },
    [
      currentParentId,
      flatSortAsc,
      flatSortKey,
      libQuery,
      loadChildren,
      loadFlatLibraries,
      projectId,
    ],
  )

  const reloadFlatLibrariesIfNeeded = useCallback(async () => {
    if (listMode !== 'flat') return
    try {
      const data = await loadFlatLibraries(
        flatPage,
        libQuery,
        flatSortKey,
        flatSortAsc,
        currentParentId,
      )
      setFlatLibraries(data.items)
      setFlatTotal(data.total)
      const pageCount = Math.max(1, Math.ceil(data.total / PAGE_SIZE) || 1)
      if (flatPage > 0 && flatPage >= pageCount) {
        setFlatPage(pageCount - 1)
      }
    } catch (e) {
      appToast.error(formatError(e))
    }
  }, [
    currentParentId,
    flatPage,
    flatSortAsc,
    flatSortKey,
    libQuery,
    listMode,
    loadFlatLibraries,
  ])

  const loadAssetsPage = useCallback(
    async (
      libraryId: string,
      kind: BrowseKind,
      pageIndex: number,
      seq?: number,
    ) => {
      const offset = pageIndex * PAGE_SIZE
      const other: BrowseKind = kind === 'video' ? 'image' : 'video'
      const [data, otherPage] = await Promise.all([
        api<AssetsPage>(
          `/v1/libraries/${libraryId}/assets?media_kind=${kind}&limit=${PAGE_SIZE}&offset=${offset}`,
        ),
        api<AssetsPage>(
          `/v1/libraries/${libraryId}/assets?media_kind=${other}&limit=1&offset=0`,
        ),
      ])
      if (seq != null && seq !== navSeqRef.current) return data
      setAssets(data.items)
      setTotal(data.total)
      setPage(pageIndex)
      if (kind === 'video') {
        setVideoCount(data.total)
        setImageCount(otherPage.total)
      } else {
        setImageCount(data.total)
        setVideoCount(otherPage.total)
      }
      return data
    },
    [],
  )

  const loadVideoJobs = useCallback(async (videoId: string) => {
    const jobs = await api<ExtractJob[]>(`/v1/assets/${videoId}/extract-jobs`)
    setVideoJobs(jobs)
    return jobs
  }, [])

  const loadFramesPage = useCallback(
    async (jobId: string, pageIndex: number) => {
      const offset = pageIndex * FRAME_PAGE_SIZE
      const data = await api<FrameCandidatesPage>(
        `/v1/extract-jobs/${jobId}/frames?limit=${FRAME_PAGE_SIZE}&offset=${offset}`,
      )
      setFrames(data.items)
      setFramesTotal(data.total)
      setFramesPage(pageIndex)
      return data
    },
    [],
  )

  const openExtractJob = useCallback(
    async (
      job: ExtractJob,
      videoId?: string,
      opts?: { syncUrl?: boolean },
    ) => {
      const syncUrl = opts?.syncUrl !== false
      if (job.project_id && job.project_id !== projectId) {
        setStoredExtractJobId(null, { projectId, videoId })
        setExtractJob(null)
        setFrames([])
        setFramesTotal(0)
        setFramesPage(0)
        if (syncUrl) patchLibraryUrl({ job: null })
        return
      }
      setExtractJob(job)
      setStoredExtractJobId(job.id, {
        projectId,
        videoId: videoId || selectedVideo?.id || undefined,
      })
      if (syncUrl) {
        patchLibraryUrl({
          video: videoId || selectedVideo?.id || null,
          job: job.id,
        })
      }
      setSelected(new Set())
      if (job.status === 'succeeded') {
        await loadFramesPage(job.id, 0)
      } else {
        setFrames([])
        setFramesTotal(0)
        setFramesPage(0)
      }
    },
    [loadFramesPage, patchLibraryUrl, projectId, selectedVideo?.id],
  )

  const selectVideo = useCallback(
    async (
      video: Asset,
      opts?: {
        preferredJobId?: string | null
        syncUrl?: boolean
      },
    ) => {
      if (video.project_id && video.project_id !== projectId) {
        appToast.error('该素材不属于当前项目')
        return
      }
      const syncUrl = opts?.syncUrl !== false
      setSelectedVideo(video)
      setSelectedImage(null)
      setFrames([])
      setSelected(new Set())
      const prevVideo = getStoredLibraryVideo()
      // URL job 优先；否则仅同一视频可复用上次任务
      const savedJobId =
        opts?.preferredJobId !== undefined
          ? opts.preferredJobId
          : prevVideo && prevVideo.id === video.id
            ? prevVideo.extractJobId
            : null
      setStoredLibraryVideo(
        {
          id: video.id,
          name: video.filename,
          extractJobId: savedJobId,
        },
        { projectId },
      )
      if (syncUrl) patchLibraryUrl({ video: video.id, job: savedJobId })
      try {
        const jobs = await loadVideoJobs(video.id)
        const preferred =
          (savedJobId &&
            jobs.find(
              (j) =>
                j.id === savedJobId &&
                j.project_id != null &&
                j.project_id === projectId,
            )) ||
          jobs[0] ||
          null
        if (preferred) {
          await openExtractJob(preferred, video.id, { syncUrl })
        } else {
          setStoredExtractJobId(null, { projectId, videoId: video.id })
          setExtractJob(null)
          setVideoJobs(jobs)
          if (syncUrl) patchLibraryUrl({ video: video.id, job: null })
        }
      } catch (e) {
        appToast.error(formatError(e))
      }
    },
    [loadVideoJobs, openExtractJob, patchLibraryUrl, projectId],
  )

  const openExtractWorkspace = useCallback(
    async (video: Asset) => {
      await selectVideo(video)
      setExtractOpen(true)
    },
    [selectVideo],
  )

  const renameExtractJob = async (
    job: Pick<ExtractJob, 'id' | 'name'> & {
      video_filename?: string | null
      mode: string
      stride?: number | null
      interval_ms?: number | null
    },
  ) => {
    const current =
      job.name?.trim() ||
      extractJobDisplayName({
        name: job.name,
        video_filename: job.video_filename,
        mode: job.mode,
        stride: job.stride,
        interval_ms: job.interval_ms,
      })
    const next = await appPrompt({
      title: '重命名抽帧任务',
      label: '显示名称',
      defaultValue: current,
      confirmLabel: '保存',
    })
    if (next == null) return
    const name = next.trim()
    if (!name || name === job.name) return
    await run(`rename-extract:${job.id}`, async () => {
      try {
        const updated = await api<ExtractJob>(`/v1/extract-jobs/${job.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ name }),
        })
        setVideoJobs((prev) =>
          prev.map((j) => (j.id === updated.id ? { ...j, name: updated.name } : j)),
        )
        setExtractJob((cur) =>
          cur && cur.id === updated.id ? { ...cur, name: updated.name } : cur,
        )
        appToast.success(`已重命名：${updated.name}`)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  libraryRef.current = library

  const enterLibrary = useCallback(
    async (
      next: Library | null,
      nextTrail: Library[],
      opts?: {
        /** 进入后按 URL/storage 恢复视频（由 hydrate 传入） */
        restoreVideoId?: string | null
        restoreJobId?: string | null
        openExtract?: boolean
        syncUrl?: boolean
      },
    ) => {
      if (next && next.project_id !== projectId) {
        setStoredLibrary(null, { projectId })
        appToast.error('该素材库不属于当前项目')
        return
      }
      const syncUrl = opts?.syncUrl !== false
      const seq = ++navSeqRef.current
      // 先同步提交导航态，避免异步加载返回后仍停留在旧面包屑
      flushSync(() => {
        setLibrary(next)
        setTrail(nextTrail)
        setVideoCount(0)
        setImageCount(0)
        setSelectedVideo(null)
        setSelectedImage(null)
        setLibraryPicked(new Set())
        setAssets([])
        setTotal(0)
        setPage(0)
        setExtractJob(null)
        setFrames([])
        setVideoJobs([])
        setIngestRoots([])
        setExtractOpen(false)
        if (!next) setChildLibraries([])
      })
      if (syncUrl) {
        patchLibraryUrl({
          library: next?.id ?? null,
          video: null,
          job: null,
          kind: browseKind,
        })
      }
      try {
        if (next) {
          setStoredLibrary({ id: next.id, name: next.name }, { projectId })
          const rootsPromise = api<{ roots: string[] }>(
            `/v1/libraries/${next.id}/ingest-roots`,
          ).then(
            (r) => r.roots || [],
            (e) => {
              // 源目录辅助信息失败不阻塞进入库；api() 已记日志
              appToast.error(formatError(e))
              return [] as string[]
            },
          )
          const [kids, assetsPage, roots] = await Promise.all([
            loadChildren(next.id),
            loadAssetsPage(next.id, browseKind, 0, seq),
            rootsPromise,
          ])
          if (seq !== navSeqRef.current) return
          setChildLibraries(kids)
          setIngestRoots(roots)
          const restoreVideoId = opts?.restoreVideoId
          if (restoreVideoId) {
            // 以本库当前列表挂载为准，不把主归属 library_id 当成「在本库」
            const mounted =
              browseKind === 'video' &&
              assetsPage?.items.some((a) => a.id === restoreVideoId)
            if (mounted) {
              try {
                const video = await api<Asset>(`/v1/assets/${restoreVideoId}`)
                if (seq !== navSeqRef.current) return
                if (
                  video.project_id === projectId &&
                  video.media_kind === 'video'
                ) {
                  await selectVideo(video, {
                    preferredJobId: opts?.restoreJobId ?? null,
                    syncUrl,
                  })
                  if (opts?.openExtract) setExtractOpen(true)
                  return
                }
              } catch (err) {
                // 链接/缓存的视频失效：清空本地选中，不阻塞进入素材库
                logWarn('library_restore_video_failed', err, {
                  assetId: restoreVideoId,
                  projectId,
                })
              }
            }
            if (seq !== navSeqRef.current) return
            setStoredLibraryVideo(null, { projectId })
            if (syncUrl) patchLibraryUrl({ video: null, job: null })
          }
        } else {
          setStoredLibrary(null, { projectId })
          setStoredLibraryVideo(null, { projectId })
          const kids = await loadChildren(null)
          if (seq !== navSeqRef.current) return
          setChildLibraries(kids)
        }
      } catch (e) {
        if (seq !== navSeqRef.current) return
        appToast.error(formatError(e))
      }
    },
    [
      browseKind,
      loadAssetsPage,
      loadChildren,
      patchLibraryUrl,
      projectId,
      selectVideo,
    ],
  )

  const enterFromFlat = useCallback(
    async (target: Library) => {
      setListMode('tree')
      setStoredLibraryListMode('tree', { projectId })
      setLibQuery('')
      try {
        const resolved = await resolveLibraryTrail(target.id)
        if (!resolved) {
          appToast.error('无法打开该素材库')
          return
        }
        await enterLibrary(resolved.library, resolved.trail)
      } catch (e) {
        appToast.error(formatError(e))
      }
    },
    [enterLibrary, projectId, resolveLibraryTrail],
  )

  // 换当前目录时打平列表回到第 1 页
  useEffect(() => {
    setFlatPage(0)
  }, [currentParentId])

  useEffect(() => {
    if (listMode !== 'flat') return
    let cancelled = false
    void (async () => {
      try {
        const data = await loadFlatLibraries(
          flatPage,
          libQuery,
          flatSortKey,
          flatSortAsc,
          currentParentId,
        )
        if (cancelled) return
        setFlatLibraries(data.items)
        setFlatTotal(data.total)
        const pageCount = Math.max(1, Math.ceil(data.total / PAGE_SIZE) || 1)
        if (flatPage > 0 && flatPage >= pageCount) {
          setFlatPage(pageCount - 1)
        }
      } catch (e) {
        if (!cancelled) appToast.error(formatError(e))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [
    currentParentId,
    flatPage,
    flatSortAsc,
    flatSortKey,
    libQuery,
    listMode,
    loadFlatLibraries,
    projectId,
  ])

  useEffect(() => {
    const st = location.state as BrowseRootState | null
    const token = st?.browseRoot
    // 侧栏点「素材库」会写入新 browseRoot；同一 token 勿因回调重建再 enterLibrary(null)
    if (token == null || token === lastBrowseRootRef.current) return
    lastBrowseRootRef.current = token
    void enterLibrary(null, [])
  }, [location.state, enterLibrary])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const roots = await loadChildren(null)
        if (cancelled) return
        setChildLibraries(roots)

        try {
          const [dsList, tagList] = await Promise.all([
            api<Dataset[]>(`/v1/projects/${projectId}/datasets`),
            api<Tag[]>(`/v1/projects/${projectId}/tags`),
          ])
          if (!cancelled) {
            setDatasets(dsList)
            setProjectTags(tagList)
            setTargetDatasetId((prev) =>
              prev && dsList.some((d) => d.id === prev)
                ? prev
                : dsList[0]?.id || '',
            )
          }
        } catch (err) {
          // 辅助列表失败不阻塞素材库主流程
          logWarn('library_datasets_tags_load_failed', err, { projectId })
        }
      } catch (e) {
        if (!cancelled) appToast.error(formatError(e))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  /** URL / storage 恢复当前库（URL 优先） */
  useEffect(() => {
    if (loading) return
    const targetId = libraryParam || getStoredLibrary()?.id || null
    if (!targetId) {
      if (library) return
      return
    }
    if (library?.id === targetId) {
      // 已在目标库：仅补视频深链
      if (
        videoParam &&
        selectedVideo?.id !== videoParam &&
        browseKind === 'video'
      ) {
        const seq = ++urlHydrateSeqRef.current
        void (async () => {
          try {
            const video = await api<Asset>(`/v1/assets/${videoParam}`)
            if (seq !== urlHydrateSeqRef.current) return
            if (
              video.project_id === projectId &&
              video.media_kind === 'video'
            ) {
              await selectVideo(video, {
                preferredJobId: jobParam,
                syncUrl: false,
              })
              setExtractOpen(true)
            } else {
              patchLibraryUrl({ video: null, job: null })
            }
          } catch (err) {
            if (seq !== urlHydrateSeqRef.current) return
            logWarn('library_url_video_failed', err, { videoParam, projectId })
            patchLibraryUrl({ video: null, job: null })
          }
        })()
      } else if (
        jobParam &&
        selectedVideo &&
        extractJob?.id !== jobParam &&
        videoJobs.some((j) => j.id === jobParam)
      ) {
        const job = videoJobs.find((j) => j.id === jobParam)
        if (job) void openExtractJob(job, selectedVideo.id, { syncUrl: false })
      }
      return
    }
    const seq = ++urlHydrateSeqRef.current
    void (async () => {
      try {
        const resolved = await resolveLibraryTrail(targetId)
        if (seq !== urlHydrateSeqRef.current) return
        if (!resolved) {
          setStoredLibrary(null, { projectId })
          if (libraryParam) {
            patchLibraryUrl({ library: null })
            appToast.error('链接中的素材库不存在或不属于当前项目')
          }
          return
        }
        // 无 URL 仅有 storage 时，把库写入可分享地址
        const syncUrl = !libraryParam
        await enterLibrary(resolved.library, resolved.trail, {
          restoreVideoId:
            videoParam ||
            (libraryParam ? null : getStoredLibraryVideo()?.id) ||
            null,
          restoreJobId:
            jobParam ||
            (libraryParam ? null : getStoredLibraryVideo()?.extractJobId) ||
            null,
          openExtract: Boolean(videoParam || jobParam),
          syncUrl,
        })
      } catch (e) {
        if (seq !== urlHydrateSeqRef.current) return
        appToast.error(formatError(e))
      }
    })()
    // library / selectedVideo 由本 effect 写入，不列入 deps
    // eslint-disable-next-line react-hooks/exhaustive-deps -- URL + 首屏就绪驱动
  }, [loading, libraryParam, videoParam, jobParam, projectId, browseKind])

  const refreshAfterIngest = useCallback(async () => {
    const at = libraryRef.current
    const seq = navSeqRef.current
    try {
      if (at) {
        const rootsPromise = api<{ roots: string[] }>(
          `/v1/libraries/${at.id}/ingest-roots`,
        ).then(
          (r) => r.roots || [],
          (e) => {
            // 源目录辅助信息失败不阻塞刷新；api() 已记日志
            appToast.error(formatError(e))
            return [] as string[]
          },
        )
        const [kids, , roots] = await Promise.all([
          loadChildren(at.id),
          loadAssetsPage(at.id, browseKind, page, seq),
          rootsPromise,
        ])
        // 用户已切走素材库则丢弃过期刷新，避免写回旧列表
        if (seq !== navSeqRef.current || libraryRef.current?.id !== at.id) return
        setChildLibraries(kids)
        setIngestRoots(roots)
      } else {
        const kids = await loadChildren(null)
        if (seq !== navSeqRef.current || libraryRef.current != null) return
        setChildLibraries(kids)
      }
    } catch (e) {
      if (seq !== navSeqRef.current) return
      appToast.error(formatError(e))
    }
  }, [browseKind, loadAssetsPage, loadChildren, page])

  const switchBrowseKind = async (kind: BrowseKind) => {
    if (kind === browseKind) return
    setBrowseKind(kind)
    setStoredBrowseKind(kind, { projectId })
    patchLibraryUrl({
      kind,
      ...(kind !== 'video' ? { video: null, job: null } : {}),
    })
    if (!library) return
    setSelectedVideo(null)
    setSelectedImage(null)
    setLibraryPicked(new Set())
    setExtractJob(null)
    setFrames([])
    setVideoJobs([])
    setExtractOpen(false)
    if (kind !== 'video') setStoredLibraryVideo(null, { projectId })
    await run('assets', async () => {
      try {
        await loadAssetsPage(library.id, kind, 0)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const toggleLibraryPick = (assetId: string) => {
    setLibraryPicked((prev) => {
      const next = new Set(prev)
      if (next.has(assetId)) next.delete(assetId)
      else next.add(assetId)
      return next
    })
  }

  const togglePageLibraryPick = () => {
    const ids = assets.map((a) => a.id)
    setLibraryPicked((prev) => {
      const next = new Set(prev)
      const allOn = ids.length > 0 && ids.every((id) => next.has(id))
      if (allOn) {
        for (const id of ids) next.delete(id)
      } else {
        for (const id of ids) next.add(id)
      }
      return next
    })
  }

  const goPage = async (nextPage: number) => {
    if (!library || nextPage < 0 || nextPage >= pageCount) return
    await run('assets', async () => {
      try {
        await loadAssetsPage(library.id, browseKind, nextPage)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const createLibrary = async () => {
    const next = await appPrompt({
      title: library ? '新建子素材库' : '创建素材库',
      label: '素材库名称',
      confirmLabel: '创建',
    })
    if (next == null) return
    const name = next.trim()
    if (!name) return
    await run('create-library', async () => {
      try {
        const created = await api<Library>(
          `/v1/projects/${projectId}/libraries`,
          {
            method: 'POST',
            body: JSON.stringify({
              name,
              parent_id: currentParentId,
            }),
          },
        )
        appToast.success(`已创建素材库：${created.path}`)
        await reloadFlatLibrariesIfNeeded()
        await enterLibrary(created, [...trail, created])
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const renameLibrary = async (target: Library) => {
    const next = await appPrompt({
      title: '重命名素材库',
      label: '素材库名称',
      defaultValue: target.name,
      confirmLabel: '保存',
    })
    if (next == null) return
    const name = next.trim()
    if (!name || name === target.name) return
    await run('rename-library', async () => {
    try {
      const updated = await api<Library>(`/v1/libraries/${target.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name }),
      })
      appToast.success(`已重命名素材库：${updated.path}`)
      if (library?.id === updated.id) {
        const nextTrail = [...trail]
        const i = nextTrail.findIndex((f) => f.id === updated.id)
        if (i >= 0) nextTrail[i] = updated
        await enterLibrary(updated, nextTrail.length ? nextTrail : [updated])
      } else if (library) {
        setChildLibraries(await loadChildren(library.id))
      } else {
        setChildLibraries(await loadChildren(null))
      }
      await reloadFlatLibrariesIfNeeded()
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const deleteLibrary = async (target: Library) => {
    const ok = await appConfirm({
      title: '删除素材库',
      description: `删除「${target.path}」及其全部子素材库与其中的素材？仍被数据集或版本引用的素材会导致整次失败。服务器硬链接入库的源文件不会删除。`,
      confirmLabel: '删除素材库',
      danger: true,
    })
    if (!ok) return
    await run(`delete-library:${target.id}`, async () => {
      try {
        const result = await api<{
          deleted_libraries: number
          deleted_assets: number
        }>(`/v1/libraries/${target.id}`, { method: 'DELETE' })
        const inDeletedSubtree =
          library?.id === target.id ||
          Boolean(library?.path.startsWith(`${target.path}/`))
        if (inDeletedSubtree) {
          const parentTrail = trail.filter(
            (f) => f.id !== target.id && !f.path.startsWith(`${target.path}/`),
          )
          const parent = parentTrail.length
            ? parentTrail[parentTrail.length - 1]
            : null
          await enterLibrary(parent, parentTrail)
        } else if (library) {
          setChildLibraries(await loadChildren(library.id))
        } else {
          setChildLibraries(await loadChildren(null))
        }
        await reloadFlatLibrariesIfNeeded()
        appToast.success(
          `已删除 ${result.deleted_libraries} 个素材库、${result.deleted_assets} 个素材`,
        )
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const renameAsset = async (asset: Asset) => {
    const next = await appPrompt({
      title: '重命名素材',
      label: '显示名称',
      defaultValue: asset.filename,
      confirmLabel: '保存',
    })
    if (next == null) return
    const filename = next.trim()
    if (!filename || filename === asset.filename) return
    await run(`rename-asset:${asset.id}`, async () => {
    try {
      const updated = await api<Asset>(`/v1/assets/${asset.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ filename }),
      })
      if (library) {
        await loadAssetsPage(library.id, browseKind, page)
      }
      if (selectedVideo?.id === updated.id) setSelectedVideo(updated)
      if (selectedImage?.id === updated.id) setSelectedImage(updated)
      appToast.success(`已重命名：${updated.filename}`)
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const ensureProjectTags = async (): Promise<Tag[]> => {
    if (projectTags.length) return projectTags
    const tagList = await api<Tag[]>(`/v1/projects/${projectId}/tags`)
    setProjectTags(tagList)
    return tagList
  }

  const openTagEditor = async (asset: Asset) => {
    try {
      const [tagList, current] = await Promise.all([
        ensureProjectTags(),
        api<Tag[]>(`/v1/assets/${asset.id}/tags`),
      ])
      setProjectTags(tagList)
      setTagEditor({
        mode: 'single',
        asset,
        picked: new Set(current.map((t) => t.id)),
      })
    } catch (e) {
      appToast.error(formatError(e))
    }
  }

  const openBatchTagEditor = async () => {
    if (libraryPicked.size === 0) {
      appToast.error('请先勾选素材')
      return
    }
    try {
      await ensureProjectTags()
      setTagEditor({
        mode: 'batch',
        assetIds: [...libraryPicked],
        picked: new Set(),
      })
    } catch (e) {
      appToast.error(formatError(e))
    }
  }

  const saveAssetTags = async () => {
    if (!tagEditor) return
    if (tagEditor.mode === 'single') {
      const asset = tagEditor.asset
      if (!asset) return
      const { picked } = tagEditor
      await run(`tags:${asset.id}`, async () => {
        try {
          await api(`/v1/assets/${asset.id}/tags`, {
            method: 'PUT',
            body: JSON.stringify({ tag_ids: [...picked] }),
          })
          setTagEditor(null)
          appToast.success(`已更新「${asset.filename}」的标签`)
        } catch (e) {
          appToast.error(formatError(e))
        }
      })
      return
    }
    const assetIds = tagEditor.assetIds ?? []
    const addIds = [...tagEditor.picked]
    if (addIds.length === 0) {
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
        setTagEditor(null)
        setLibraryPicked(new Set())
        appToast.success(
          `已为 ${assetIds.length} 个素材追加 ${addIds.length} 个标签`,
        )
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const deleteAsset = async (asset: Asset) => {
    const ok = await appConfirm({
      title: '删除素材',
      description: `删除「${asset.filename}」？文件会被移除。若仍被数据集或版本引用，删除会被拒绝。`,
      confirmLabel: '删除',
      danger: true,
    })
    if (!ok) return
    await run(`delete-asset:${asset.id}`, async () => {
    try {
      await api(`/v1/assets/${asset.id}`, { method: 'DELETE' })
      if (selectedVideo?.id === asset.id) {
        setSelectedVideo(null)
        setExtractJob(null)
        setFrames([])
        setVideoJobs([])
        setStoredLibraryVideo(null, { projectId })
      }
      if (selectedImage?.id === asset.id) setSelectedImage(null)
      if (library) {
        await loadAssetsPage(library.id, browseKind, page)
      }
      appToast.success(`已删除：${asset.filename}`)
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  useEffect(() => {
    if (!assetMenu && !libraryMenu) return
    const close = () => {
      setAssetMenu(null)
      setLibraryMenu(null)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    window.addEventListener('click', close)
    window.addEventListener('scroll', close, true)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('click', close)
      window.removeEventListener('scroll', close, true)
      window.removeEventListener('keydown', onKey)
    }
  }, [assetMenu, libraryMenu])

  const upload = async (files: FileList | File[]) => {
    if (!library) {
      appToast.error('请先创建或选择一个素材库，再上传')
      return
    }
    const list = Array.from(files)
    if (list.length === 0) return
    setUploadProgress({ index: 0, total: list.length, name: list[0].name })
    await run('upload', async () => {
    try {
      let lastVideo: Asset | null = null
      let nImg = 0
      let nVid = 0
      for (let i = 0; i < list.length; i++) {
        const file = list[i]
        setUploadProgress({
          index: i + 1,
          total: list.length,
          name: file.name,
        })
        const fd = new FormData()
        fd.append('file', file)
        const asset = await api<Asset>(`/v1/libraries/${library.id}/assets`, {
          method: 'POST',
          body: fd,
        })
        // 同内容可挂多个素材库；Blob 只存一份（local / MinIO）
        if (asset.media_kind === 'video') {
          nVid += 1
          lastVideo = asset
        } else if (asset.media_kind === 'image') {
          nImg += 1
        }
      }
      const prefer: BrowseKind =
        nVid > 0 ? 'video' : nImg > 0 ? 'image' : browseKind
      setBrowseKind(prefer)
      setStoredBrowseKind(prefer, { projectId })
      await loadAssetsPage(library.id, prefer, 0)
      if (lastVideo) {
        await selectVideo(lastVideo)
      }
      const parts: string[] = []
      if (nImg) parts.push(`${nImg} 张图片`)
      if (nVid) parts.push(`${nVid} 个视频`)
      if (parts.length) appToast.success(`已上传 ${parts.join('、')}`)
      else appToast.error('没有素材成功进入当前素材库')
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setUploadProgress(null)
    }
    })
  }

  const startExtract = async () => {
    if (!selectedVideo) return
    await run('extract', async () => {
      try {
        const job = await api<ExtractJob>(
          `/v1/assets/${selectedVideo.id}/extract-jobs`,
          {
            method: 'POST',
            body: JSON.stringify({
              mode: 'stride_frames',
              stride,
            }),
          },
        )
        // 创建成功后再清审查区并提示；参数冲突拒绝时保留当前任务帧
        appToast.info('抽帧任务已提交…', { id: 'extract', duration: 0 })
        setFrames([])
        setFramesTotal(0)
        setFramesPage(0)
        setSelected(new Set())
        setJoinedExtractJobId(null)
        setExtractJob(job)
        setStoredExtractJobId(job.id, {
          projectId,
          videoId: selectedVideo.id,
        })
        await pollExtract(job.id)
        await loadVideoJobs(selectedVideo.id)
      } catch (e) {
        appToast.error(formatError(e), { id: 'extract' })
      }
    })
  }

  const pollExtract = async (id: string) => {
    // 长视频、小步长可能抽很多帧；轮询窗口放宽
    for (let i = 0; i < 900; i++) {
      const job = await api<ExtractJob>(`/v1/extract-jobs/${id}`)
      setExtractJob(job)
      if (job.status === 'succeeded') {
        const page = await loadFramesPage(id, 0)
        const total =
          typeof job.stats?.extracted_count === 'number'
            ? job.stats.extracted_count
            : page.total
        const videoId = selectedVideo?.id
        if (videoId) {
          setAssets((prev) =>
            prev.map((a) =>
              a.id === videoId ? { ...a, extracted: true } : a,
            ),
          )
          setSelectedVideo((cur) =>
            cur && cur.id === videoId ? { ...cur, extracted: true } : cur,
          )
        }
        appToast.success(
          `抽帧完成，共 ${total} 帧（按时间升序分页审查；不进入素材库列表）`,
          { id: 'extract' },
        )
        return
      }
      if (job.status === 'failed') {
        appToast.error(job.error_message || '抽帧失败', { id: 'extract' })
        return
      }
      appToast.info(`抽帧进行中… ${job.status}`, { id: 'extract', duration: 0 })
      await new Promise((r) => setTimeout(r, 1000))
    }
    appToast.error('抽帧超时，请稍后刷新查看', { id: 'extract' })
  }

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const discardSelected = async () => {
    if (!extractJob || selected.size === 0) return
    await run('discard', async () => {
    try {
      const result = await api<{ discarded_count?: number; deleted?: number }>(
        `/v1/extract-jobs/${extractJob.id}/frames/batch-delete`,
        {
          method: 'POST',
          body: JSON.stringify({ asset_ids: [...selected] }),
        },
      )
      const pageCount = Math.max(1, Math.ceil(framesTotal / FRAME_PAGE_SIZE))
      const nextPage = Math.min(framesPage, pageCount - 1)
      await loadFramesPage(extractJob.id, Math.max(0, nextPage))
      setSelected(new Set())
      setLightbox((prev) =>
        prev?.mode === 'frames' ? null : prev,
      )
      const n = result.discarded_count ?? result.deleted ?? selected.size
      appToast.success(`已删除 ${n} 帧`)
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const addCurrentJobToDataset = async (opts?: { goAnnotate?: boolean }) => {
    if (!extractJob || !targetDatasetId || framesTotal <= 0) return
    await run('add-frames', async () => {
      try {
        const added = await api<{ asset_id: string }[]>(
          `/v1/datasets/${targetDatasetId}/assets/from-extract`,
          {
            method: 'POST',
            body: JSON.stringify({
              extract_job_id: extractJob.id,
              split: 'unassigned',
            }),
          },
        )
        const dsName =
          datasets.find((d) => d.id === targetDatasetId)?.name || '数据集'
        setJoinedExtractJobId(extractJob.id)
        setStoredDataset(
          { id: targetDatasetId, name: dsName },
          { projectId },
        )
        appToast.success(`已将当前任务 ${added.length} 帧加入「${dsName}」`)
        if (opts?.goAnnotate) {
          setExtractOpen(false)
          navigate(
            pp(
              `/annotate?dataset=${encodeURIComponent(targetDatasetId)}`,
            ),
          )
        }
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const listModeControls = (
    <>
      <label
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          fontSize: 13,
          color: 'var(--lt-fg-muted)',
          whiteSpace: 'nowrap',
          cursor: 'pointer',
          userSelect: 'none',
        }}
      >
        <input
          type="checkbox"
          checked={listMode === 'flat'}
          onChange={(e) => {
            void applyListMode(e.target.checked ? 'flat' : 'tree')
          }}
        />
        显示子素材库
      </label>
      <input
        className="lt-input"
        type="search"
        placeholder="搜索名称或路径…"
        value={libQuery}
        onChange={(e) => {
          const next = e.target.value
          setLibQuery(next)
          setFlatPage(0)
          if (next.trim() && listMode === 'tree') {
            void applyListMode('flat')
          }
        }}
        style={{ minWidth: 160, flex: '1 1 160px', maxWidth: 320 }}
      />
    </>
  )

  const flatPageCount = Math.max(1, Math.ceil(flatTotal / PAGE_SIZE) || 1)

  const renderFlatLibrariesTable = () => {
    if (flatTotal === 0 && !libQuery.trim()) {
      return (
        <StateBlock
          title={currentParentId ? '当前目录下没有子素材库' : '还没有素材库'}
          description={
            currentParentId
              ? '可取消勾选「显示子素材库」回到逐层浏览，或在此创建子库。'
              : '按规格须先创建素材库，再上传素材。点右上角「创建素材库」开始。'
          }
        />
      )
    }
    if (flatTotal === 0) {
      return (
        <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
          没有匹配的素材库
        </p>
      )
    }
    return (
      <>
      <ListPager
        page={flatPage}
        pageCount={flatPageCount}
        total={flatTotal}
        unit="个素材库"
        onPrev={() => setFlatPage((p) => Math.max(0, p - 1))}
        onNext={() =>
          setFlatPage((p) => Math.min(flatPageCount - 1, p + 1))
        }
      />
      <div className="lt-table-wrap">
        <table className="lt-table">
          <thead>
            <tr>
              <th>
                <button
                  type="button"
                  className="lt-btn lt-btn-ghost"
                  style={{
                    padding: 0,
                    height: 'auto',
                    font: 'inherit',
                    fontWeight: 600,
                  }}
                  title="双击按名称排序"
                  onDoubleClick={(e) => {
                    e.stopPropagation()
                    setFlatPage(0)
                    if (flatSortKey === 'name') {
                      setFlatSortAsc((v) => !v)
                    } else {
                      setFlatSortKey('name')
                      setFlatSortAsc(true)
                    }
                  }}
                >
                  名称
                  {flatSortKey === 'name' ? (flatSortAsc ? ' ↑' : ' ↓') : ''}
                </button>
              </th>
              <th>
                <button
                  type="button"
                  className="lt-btn lt-btn-ghost"
                  style={{
                    padding: 0,
                    height: 'auto',
                    font: 'inherit',
                    fontWeight: 600,
                  }}
                  title="双击按路径排序"
                  onDoubleClick={(e) => {
                    e.stopPropagation()
                    setFlatPage(0)
                    if (flatSortKey === 'path') {
                      setFlatSortAsc((v) => !v)
                    } else {
                      setFlatSortKey('path')
                      setFlatSortAsc(true)
                    }
                  }}
                >
                  路径
                  {flatSortKey === 'path' ? (flatSortAsc ? ' ↑' : ' ↓') : ''}
                </button>
              </th>
              <th>视频 / 图片 / 子库</th>
              <th>
                <button
                  type="button"
                  className="lt-btn lt-btn-ghost"
                  style={{
                    padding: 0,
                    height: 'auto',
                    font: 'inherit',
                    fontWeight: 600,
                  }}
                  title={
                    flatSortKey === 'created_at'
                      ? flatSortAsc
                        ? '当前升序，点击改为降序'
                        : '当前降序，点击改为升序'
                      : '点击按创建时间排序'
                  }
                  onClick={(e) => {
                    e.stopPropagation()
                    setFlatPage(0)
                    if (flatSortKey === 'created_at') {
                      setFlatSortAsc((v) => !v)
                    } else {
                      setFlatSortKey('created_at')
                      setFlatSortAsc(false)
                    }
                  }}
                >
                  创建时间
                  {flatSortKey === 'created_at'
                    ? flatSortAsc
                      ? ' ↑'
                      : ' ↓'
                    : ''}
                </button>
              </th>
              <th>创建人</th>
              {canWrite ? <th style={{ textAlign: 'right' }}>操作</th> : null}
            </tr>
          </thead>
          <tbody>
            {flatLibraries.map((f) => (
              <tr
                key={f.id}
                onClick={() => void enterFromFlat(f)}
                onContextMenu={(e) => {
                  e.preventDefault()
                  if (!canWrite) return
                  setAssetMenu(null)
                  setLibraryMenu({
                    library: f,
                    x: Math.max(
                      8,
                      Math.min(e.clientX, window.innerWidth - 148 - 8),
                    ),
                    y: Math.max(
                      8,
                      Math.min(e.clientY, window.innerHeight - 88 - 8),
                    ),
                  })
                }}
              >
                <td style={{ fontWeight: 600 }}>{f.name}</td>
                <td
                  className="mono"
                  style={{ fontSize: 12, color: 'var(--lt-fg-muted)' }}
                >
                  {f.path}
                </td>
                <td className="mono">
                  {f.video_count ?? 0} / {f.image_count ?? 0} /{' '}
                  {f.child_count ?? 0}
                </td>
                <td>{formatCreatedAt(f.created_at)}</td>
                <td>{f.created_by_username || f.created_by || '—'}</td>
                {canWrite ? (
                  <td
                    className="lt-table-actions"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      className="lt-btn"
                      disabled={is('rename-library')}
                      onClick={() => void renameLibrary(f)}
                    >
                      重命名
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-btn-danger"
                      disabled={is(`delete-library:${f.id}`)}
                      onClick={() => void deleteLibrary(f)}
                    >
                      {is(`delete-library:${f.id}`) ? '删除中…' : '删除'}
                    </button>
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </>
    )
  }

  if (loading) return <LoadingBlock />

  return (
    <div>
      <input
        ref={fileInputRef}
        type="file"
        accept="video/*,image/*"
        multiple
        hidden
        disabled={!library || uploadProgress != null}
        onChange={(e) => {
          if (e.target.files?.length) {
            closeAddModal()
            void upload(e.target.files)
          }
          e.target.value = ''
        }}
      />

      <div
        className="lt-page-head"
        style={library ? { alignItems: 'center' } : undefined}
      >
        {!library ? (
          <>
            <div>
              <h1>素材库</h1>
              <p>
                用素材库归档源素材（视频 / 上传图）。抽帧图不进本列表；审查在视频弹层，项目级浏览见侧栏「素材(抽帧)」。
              </p>
            </div>
            <div
              style={{
                display: 'flex',
                gap: 8,
                alignItems: 'center',
                flexShrink: 0,
              }}
            >
              {canWrite ? (
                <button
                  type="button"
                  className="lt-btn"
                  disabled={is('create-library')}
                  onClick={() => void createLibrary()}
                >
                  {is('create-library') ? '创建中…' : '创建素材库'}
                </button>
              ) : null}
              {canAddAssets ? (
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  disabled={uploadProgress != null}
                  onClick={openAddModal}
                >
                  {uploadProgress
                    ? `上传中 ${uploadProgress.index}/${uploadProgress.total}…`
                    : '添加素材'}
                </button>
              ) : (
                <span
                  style={{
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                    alignSelf: 'center',
                  }}
                >
                  只读：可浏览素材
                </span>
              )}
            </div>
          </>
        ) : (
          <>
            <nav
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 4,
                alignItems: 'center',
                minWidth: 0,
              }}
            >
              <button
                type="button"
                className="lt-btn lt-btn-ghost"
                disabled={is('nav-root')}
                onClick={() =>
                  void run('nav-root', async () => {
                    await enterLibrary(null, [])
                  })
                }
              >
                {is('nav-root') ? '返回中…' : '全部'}
              </button>
              {trail.map((f, i) => (
                <span
                  key={f.id}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                  }}
                >
                  <span className="lt-muted">/</span>
                  <button
                    type="button"
                    className="lt-btn lt-btn-ghost"
                    onClick={() => void enterLibrary(f, trail.slice(0, i + 1))}
                  >
                    {f.name}
                  </button>
                </span>
              ))}
            </nav>
            <div
              style={{
                display: 'flex',
                gap: 8,
                alignItems: 'center',
                flexShrink: 0,
              }}
            >
              {canWrite ? (
                <>
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={is('create-library')}
                    onClick={() => void createLibrary()}
                  >
                    {is('create-library') ? '创建中…' : '新建子素材库'}
                  </button>
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={is('rename-library')}
                    onClick={() => void renameLibrary(library)}
                  >
                    重命名
                  </button>
                  <button
                    type="button"
                    className="lt-btn lt-btn-danger"
                    disabled={is(`delete-library:${library.id}`)}
                    onClick={() => void deleteLibrary(library)}
                  >
                    {is(`delete-library:${library.id}`) ? '删除中…' : '删除'}
                  </button>
                </>
              ) : null}
              {canAddAssets ? (
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  disabled={uploadProgress != null}
                  onClick={openAddModal}
                  title="本地上传或从服务器加载"
                >
                  {uploadProgress
                    ? `上传中 ${uploadProgress.index}/${uploadProgress.total}…`
                    : '添加素材'}
                </button>
              ) : null}
            </div>
          </>
        )}
      </div>

      {uploadProgress ? (
        <p style={{ color: 'var(--lt-fg-muted)', marginTop: 0 }}>
          正在上传 {uploadProgress.index}/{uploadProgress.total} ·{' '}
          {uploadProgress.name}
        </p>
      ) : null}

      <Modal
        open={addOpen}
        title={addView === 'server' ? '从服务器加载' : '添加素材'}
        wide={addView === 'server'}
        onClose={closeAddModal}
        footer={
          addView === 'server' ? (
            <button
              type="button"
              className="lt-btn"
              onClick={() => setAddView('choose')}
            >
              返回
            </button>
          ) : null
        }
      >
        {addView === 'choose' ? (
          <div className="lt-add-choice">
            <button
              type="button"
              className="lt-add-choice-btn"
              disabled={!canWrite || !library || uploadProgress != null}
              onClick={() => fileInputRef.current?.click()}
            >
              <strong>本地上传</strong>
              <span>
                {!library
                  ? '请先进入某个素材库后再上传文件'
                  : !canWrite
                    ? '当前角色不可上传'
                    : '从本机选择视频或图片，上传到当前素材库'}
              </span>
            </button>
            {isOwner ? (
              <button
                type="button"
                className="lt-add-choice-btn"
                onClick={() => setAddView('server')}
              >
                <strong>从服务器加载</strong>
                <span>
                  填写服务器可访问路径，硬链接进库（不上传文件）；可在任意层级执行
                </span>
              </button>
            ) : null}
            {!isOwner && !canWrite ? (
              <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                当前为只读，无法添加素材。
              </p>
            ) : null}
          </div>
        ) : (
          <ServerIngestPanel
            projectId={projectId}
            mode="library"
            embedded
            onSucceeded={() => void refreshAfterIngest()}
          />
        )}
      </Modal>

      {!library ? (
        <section className="lt-panel" style={{ padding: '0.85rem' }}>
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 8,
              alignItems: 'center',
              marginBottom: '0.75rem',
            }}
          >
            {listModeControls}
          </div>
          {listMode === 'flat' ? (
            renderFlatLibrariesTable()
          ) : childLibraries.length === 0 ? (
            <StateBlock
              title="还没有素材库"
              description="按规格须先创建素材库，再上传素材。点右上角「创建素材库」开始。"
            />
          ) : (
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>素材库名称</th>
                    <th>图片数量 / 子素材库</th>
                    <th>创建时间</th>
                    <th>创建人</th>
                    {canWrite ? <th style={{ textAlign: 'right' }}>操作</th> : null}
                  </tr>
                </thead>
                <tbody>
                  {childLibraries.map((f) => (
                    <tr
                      key={f.id}
                      onClick={() => void enterLibrary(f, [f])}
                      onContextMenu={(e) => {
                        e.preventDefault()
                        if (!canWrite) return
                        setAssetMenu(null)
                        setLibraryMenu({
                          library: f,
                          x: Math.max(
                            8,
                            Math.min(e.clientX, window.innerWidth - 148 - 8),
                          ),
                          y: Math.max(
                            8,
                            Math.min(e.clientY, window.innerHeight - 88 - 8),
                          ),
                        })
                      }}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{f.name}</div>
                        <div
                          className="mono"
                          style={{
                            fontSize: 11,
                            color: 'var(--lt-fg-subtle)',
                          }}
                        >
                          视频 {f.video_count ?? 0}
                        </div>
                      </td>
                      <td className="mono">
                        {f.image_count ?? 0} / {f.child_count ?? 0}
                      </td>
                      <td>{formatCreatedAt(f.created_at)}</td>
                      <td>
                        {f.created_by_username || f.created_by || '—'}
                      </td>
                      {canWrite ? (
                        <td
                          className="lt-table-actions"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={is('rename-library')}
                            onClick={() => void renameLibrary(f)}
                          >
                            重命名
                          </button>
                          <button
                            type="button"
                            className="lt-btn lt-btn-danger"
                            disabled={is(`delete-library:${f.id}`)}
                            onClick={() => void deleteLibrary(f)}
                          >
                            {is(`delete-library:${f.id}`) ? '删除中…' : '删除'}
                          </button>
                        </td>
                      ) : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <>
          <ServerSourceRoots
            paths={ingestRoots}
            label="服务器源目录（仅本库主归属的硬链接入库）"
          />
          <div className="lt-library-layout">
            <div className="lt-library-main">
            <section className="lt-panel lt-library-dirs">
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 8,
                  alignItems: 'center',
                  marginBottom: '0.75rem',
                }}
              >
                <h2 style={{ margin: 0, fontSize: '0.95rem' }}>子素材库</h2>
                {listModeControls}
              </div>
              {listMode === 'flat' ? (
                renderFlatLibrariesTable()
              ) : childLibraries.length === 0 ? (
                <p
                  style={{
                    margin: 0,
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                  }}
                >
                  暂无子素材库
                  {canWrite ? '，可在上方新建，或直接在下方上传素材。' : '。'}
                </p>
              ) : (
                <div className="lt-library-child-grid">
                  {childLibraries.map((f) => (
                    <div
                      key={f.id}
                      onContextMenu={(e) => {
                        e.preventDefault()
                        if (!canWrite) return
                        setAssetMenu(null)
                        setLibraryMenu({
                          library: f,
                          x: Math.max(
                            8,
                            Math.min(e.clientX, window.innerWidth - 148 - 8),
                          ),
                          y: Math.max(
                            8,
                            Math.min(e.clientY, window.innerHeight - 88 - 8),
                          ),
                        })
                      }}
                    >
                      <button
                        type="button"
                        className="lt-btn"
                        title={f.path}
                        style={{
                          width: '100%',
                          justifyContent: 'flex-start',
                          height: 'auto',
                          padding: '0.65rem 0.75rem',
                          minWidth: 0,
                        }}
                        onClick={() => void enterLibrary(f, [...trail, f])}
                      >
                        <span
                          style={{
                            textAlign: 'left',
                            minWidth: 0,
                            width: '100%',
                          }}
                        >
                          <div
                            style={{
                              fontWeight: 600,
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}
                          >
                            {f.name}
                          </div>
                          <div
                            className="mono"
                            style={{
                              fontSize: 11,
                              color: 'var(--lt-fg-subtle)',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}
                          >
                            视频 {f.video_count ?? 0} · 图片 {f.image_count ?? 0}
                            {' · '}子库 {f.child_count ?? 0}
                          </div>
                        </span>
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="lt-panel lt-library-browse">
              <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
                素材
              </h2>
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 8,
                  alignItems: 'center',
                  marginBottom: '0.75rem',
                }}
              >
                <div className="lt-seg">
                  <button
                    type="button"
                    className={
                      browseKind === 'video' ? 'lt-seg-item active' : 'lt-seg-item'
                    }
                    onClick={() => void switchBrowseKind('video')}
                  >
                    视频 {videoCount}
                  </button>
                  <button
                    type="button"
                    className={
                      browseKind === 'image' ? 'lt-seg-item active' : 'lt-seg-item'
                    }
                    onClick={() => void switchBrowseKind('image')}
                  >
                    图片 {imageCount}
                  </button>
                </div>
                <span
                  className="mono"
                  style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}
                >
                  第 {page + 1}/{pageCount} 页
                </span>
                <span style={{ flex: 1 }} />
                <button
                  type="button"
                  className="lt-btn"
                  disabled={is('assets') || page <= 0}
                  onClick={() => void goPage(page - 1)}
                >
                  上一页
                </button>
                <button
                  type="button"
                  className="lt-btn"
                  disabled={is('assets') || page + 1 >= pageCount}
                  onClick={() => void goPage(page + 1)}
                >
                  下一页
                </button>
              </div>

              {canWrite && assets.length > 0 ? (
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: 8,
                    alignItems: 'center',
                    marginBottom: 10,
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                  }}
                >
                  <label
                    style={{
                      display: 'inline-flex',
                      gap: 6,
                      alignItems: 'center',
                      cursor: 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={
                        assets.length > 0 &&
                        assets.every((a) => libraryPicked.has(a.id))
                      }
                      ref={(el) => {
                        if (!el) return
                        const some = assets.some((a) =>
                          libraryPicked.has(a.id),
                        )
                        const all =
                          assets.length > 0 &&
                          assets.every((a) => libraryPicked.has(a.id))
                        el.indeterminate = some && !all
                      }}
                      onChange={togglePageLibraryPick}
                    />
                    本页全选
                  </label>
                  {libraryPicked.size > 0 ? (
                    <>
                      <span>已选 {libraryPicked.size}（可跨页）</span>
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        disabled={is('tags-batch')}
                        onClick={() => void openBatchTagEditor()}
                      >
                        打标签
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={is('tags-batch')}
                        onClick={() => setLibraryPicked(new Set())}
                      >
                        清空勾选
                      </button>
                    </>
                  ) : (
                    <span>勾选后可批量打标签</span>
                  )}
                </div>
              ) : null}

              {assets.length === 0 ? (
                <StateBlock
                  title={browseKind === 'video' ? '暂无视频' : '暂无图片'}
                  description={
                    browseKind === 'video'
                      ? '上传 mp4 / mov 等到当前素材库。抽帧产生的图不会出现在这里；可到侧栏「素材(抽帧)」浏览。'
                      : '上传图片到当前素材库；抽帧帧请在侧栏「素材(抽帧)」或视频抽帧弹层中查看。'
                  }
                />
              ) : (
                <div className="lt-media-grid">
                  {assets.map((a) => {
                    const isActive =
                      (a.media_kind === 'video' && selectedVideo?.id === a.id) ||
                      (a.media_kind === 'image' && selectedImage?.id === a.id)
                    const isPicked = libraryPicked.has(a.id)
                    return (
                      <div
                        key={a.id}
                        className={`lt-media-card${isActive ? ' selected' : ''}${isPicked ? ' picked' : ''}`}
                        onContextMenu={(e) => {
                          e.preventDefault()
                          if (!canWrite) return
                          const menuW = 148
                          const menuH = a.media_kind === 'video' ? 148 : 108
                          setLibraryMenu(null)
                          setAssetMenu({
                            asset: a,
                            x: Math.max(
                              8,
                              Math.min(e.clientX, window.innerWidth - menuW - 8),
                            ),
                            y: Math.max(
                              8,
                              Math.min(e.clientY, window.innerHeight - menuH - 8),
                            ),
                          })
                        }}
                      >
                        {canWrite ? (
                          <input
                            type="checkbox"
                            className="lt-media-card-check"
                            checked={isPicked}
                            title="勾选后批量打标签"
                            aria-label={`选择 ${a.filename}`}
                            onChange={() => toggleLibraryPick(a.id)}
                            onClick={(e) => e.stopPropagation()}
                          />
                        ) : null}
                        <button
                          type="button"
                          className="lt-media-card-main"
                          title={
                            a.media_kind === 'video'
                              ? `${a.filename}（点击打开抽帧）`
                              : `${a.filename}（点击放大）`
                          }
                          onClick={() => {
                            if (a.media_kind === 'video') {
                              void openExtractWorkspace(a)
                            } else {
                              setSelectedImage(a)
                              setSelectedVideo(null)
                              setExtractOpen(false)
                              setExtractJob(null)
                              setFrames([])
                              setVideoJobs([])
                              setStoredLibraryVideo(null, { projectId })
                              patchLibraryUrl({ video: null, job: null })
                              openLibraryLightbox(a.id)
                            }
                          }}
                        >
                          <div className="lt-media-card-thumb">
                            {a.media_kind === 'video' ? (
                              <AuthVideoThumb
                                assetId={a.id}
                                className="lt-media-card-thumb-fill"
                              />
                            ) : (
                              <AuthImage assetId={a.id} alt={a.filename} />
                            )}
                            {a.media_kind === 'video' && a.extracted ? (
                              <span className="lt-media-card-flag">已抽帧</span>
                            ) : null}
                            {a.media_kind === 'video' ? (
                              <span
                                className="lt-media-card-play"
                                role="button"
                                tabIndex={0}
                                title="放大播放"
                                aria-label={`放大播放 ${a.filename}`}
                                onClick={(e) => {
                                  e.preventDefault()
                                  e.stopPropagation()
                                  void selectVideo(a)
                                  openLibraryLightbox(a.id)
                                }}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter' || e.key === ' ') {
                                    e.preventDefault()
                                    e.stopPropagation()
                                    void selectVideo(a)
                                    openLibraryLightbox(a.id)
                                  }
                                }}
                              >
                                ▶
                              </span>
                            ) : null}
                          </div>
                          <div className="lt-media-card-meta">
                            <div className="lt-media-card-name">{a.filename}</div>
                            <div className="mono lt-media-card-sub">
                              {a.media_kind === 'video'
                                ? videoMetaLine(a)
                                : [
                                    a.width && a.height
                                      ? `${a.width}×${a.height}`
                                      : '图片',
                                    formatBytes(a.size_bytes),
                                  ]
                                    .filter(Boolean)
                                    .join(' · ')}
                            </div>
                          </div>
                        </button>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>
            </div>
          </div>

          <Modal
            open={extractOpen && selectedVideo != null}
            title={
              selectedVideo
                ? `抽帧 · ${selectedVideo.filename}`
                : '抽帧'
            }
            xl
            onClose={() => setExtractOpen(false)}
          >
            {selectedVideo ? (
              <div className="lt-extract-workspace">
                {(() => {
                  const pipeStep = detectPipelineStep({
                    job: extractJob,
                    framesTotal,
                    joinedJobId: joinedExtractJobId,
                  })
                  const est = estimateStrideFrameCount(selectedVideo, stride)
                  const steps = [
                    '① 抽帧',
                    '② 审查 / 加入数据集',
                    '③ 去标注台',
                  ] as const
                  return (
                    <div
                      className="lt-video-pipeline"
                      role="status"
                      aria-label="检测框标注进度"
                    >
                      <div className="lt-video-pipeline-steps">
                        {steps.map((label, i) => (
                          <span
                            key={label}
                            className={
                              i === pipeStep
                                ? 'lt-video-pipeline-step current'
                                : i < pipeStep
                                  ? 'lt-video-pipeline-step done'
                                  : 'lt-video-pipeline-step'
                            }
                          >
                            {label}
                          </span>
                        ))}
                      </div>
                      <p className="lt-video-pipeline-hint">
                        {pipeStep === 0
                          ? '检测框路径：先抽帧落盘 → 删掉不要的帧 → 加入数据集 → 在标注台画框。整段视频上不直接画 YOLO 框。'
                          : pipeStep === 1
                            ? '抽帧已完成。按时间审查并删除模糊/重复帧，再一键加入数据集（不会自动进集）。'
                            : '帧已在数据集中。可打开标注台继续画框；需要改类别请先在数据集启用对应标注类型。'}
                      </p>
                      {pipeStep === 2 && targetDatasetId ? (
                        <Link
                          to={pp(
                            `/annotate?dataset=${encodeURIComponent(targetDatasetId)}`,
                          )}
                          className="lt-btn lt-btn-primary"
                          style={{ alignSelf: 'flex-start' }}
                          onClick={() => setExtractOpen(false)}
                        >
                          打开标注台
                        </Link>
                      ) : null}
                      {est != null && canWrite && pipeStep === 0 ? (
                        <p
                          className="lt-video-pipeline-estimate"
                          title="按视频总帧数 ÷ 步长估算，实际以抽帧结果为准"
                        >
                          预估约 <strong>{est.toLocaleString()}</strong>{' '}
                          帧（步长 {Math.max(1, stride)}
                          ；过大请加大步长）
                        </p>
                      ) : null}
                    </div>
                  )
                })()}
                <div className="lt-extract-workspace-top">
                  <div>
                    <AuthVideo assetId={selectedVideo.id} maxHeight={280} />
                    <VideoDetailMeta asset={selectedVideo} />
                    <p
                      style={{
                        margin: '0.5rem 0 0',
                        fontSize: 12,
                        color: 'var(--lt-fg-muted)',
                      }}
                    >
                      拖动进度条查看某一时刻；完整播放可用「放大播放」。
                    </p>
                    <button
                      type="button"
                      className="lt-btn"
                      style={{ marginTop: 8 }}
                      onClick={() => openLibraryLightbox(selectedVideo.id)}
                    >
                      放大播放
                    </button>
                  </div>
                  <div className="lt-library-detail-stack">
                    {canWrite ? (
                      <>
                        <label
                          style={{ fontSize: 12, color: 'var(--lt-fg-muted)' }}
                        >
                          抽帧步长（帧）
                          <input
                            className="lt-input"
                            type="number"
                            min={1}
                            value={stride}
                            onChange={(e) =>
                              setStride(Number(e.target.value) || 1)
                            }
                            style={{ marginTop: 4, maxWidth: '100%' }}
                          />
                        </label>
                        {estimateStrideFrameCount(selectedVideo, stride) !=
                        null ? (
                          <p
                            style={{
                              margin: 0,
                              fontSize: 12,
                              color: 'var(--lt-fg-subtle)',
                            }}
                          >
                            预估约{' '}
                            {estimateStrideFrameCount(
                              selectedVideo,
                              stride,
                            )!.toLocaleString()}{' '}
                            候选帧
                          </p>
                        ) : (
                          <p
                            style={{
                              margin: 0,
                              fontSize: 12,
                              color: 'var(--lt-fg-subtle)',
                            }}
                          >
                            暂无总帧数元数据，无法预估（抽帧后可见实际数量）
                          </p>
                        )}
                        <button
                          type="button"
                          className="lt-btn lt-btn-primary"
                          disabled={is('extract')}
                          onClick={() => void startExtract()}
                        >
                          {is('extract') ? '抽帧中…' : '开始抽帧'}
                        </button>
                      </>
                    ) : (
                      <p
                        style={{
                          margin: 0,
                          fontSize: 13,
                          color: 'var(--lt-fg-muted)',
                        }}
                      >
                        只读：可查看已有抽帧任务与候选帧。
                      </p>
                    )}
                    {videoJobs.length > 0 ? (
                      <div>
                        <div
                          style={{
                            fontSize: 12,
                            color: 'var(--lt-fg-muted)',
                            marginBottom: 6,
                          }}
                        >
                          该视频的抽帧任务
                        </div>
                        <div
                          style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 4,
                          }}
                        >
                          {videoJobs.map((j) => {
                            const title = extractJobDisplayName({
                              name: j.name,
                              video_filename: selectedVideo.filename,
                              mode: j.mode,
                              stride: j.stride,
                              interval_ms: j.interval_ms,
                            })
                            const renaming = is(`rename-extract:${j.id}`)
                            return (
                              <div
                                key={j.id}
                                style={{
                                  display: 'flex',
                                  gap: 4,
                                  alignItems: 'stretch',
                                }}
                              >
                                <button
                                  type="button"
                                  className="lt-btn"
                                  style={{
                                    flex: 1,
                                    justifyContent: 'flex-start',
                                    height: 'auto',
                                    padding: '0.4rem 0.55rem',
                                    minWidth: 0,
                                    background:
                                      extractJob?.id === j.id
                                        ? 'var(--lt-accent-soft)'
                                        : undefined,
                                  }}
                                  onClick={() => void openExtractJob(j)}
                                >
                                  <span
                                    style={{ textAlign: 'left', fontSize: 12 }}
                                  >
                                    <div
                                      style={{
                                        fontWeight: 600,
                                        overflow: 'hidden',
                                        textOverflow: 'ellipsis',
                                        whiteSpace: 'nowrap',
                                      }}
                                      title={title}
                                    >
                                      {title}
                                    </div>
                                    <div style={{ color: 'var(--lt-fg-subtle)' }}>
                                      {j.status}
                                      {` · ${extractJobParamLabel(j)}`}
                                    </div>
                                  </span>
                                </button>
                                {canWrite ? (
                                  <button
                                    type="button"
                                    className="lt-btn"
                                    disabled={renaming}
                                    title="重命名"
                                    onClick={() =>
                                      void renameExtractJob({
                                        ...j,
                                        video_filename: selectedVideo.filename,
                                      })
                                    }
                                  >
                                    {renaming ? '…' : '改名'}
                                  </button>
                                ) : null}
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    ) : null}
                  </div>
                </div>

                <div className="lt-extract-workspace-frames">
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                      flexWrap: 'wrap',
                      marginBottom: 8,
                    }}
                  >
                    <div>
                      <h2 style={{ margin: 0, fontSize: '0.95rem' }}>
                        候选帧审查
                      </h2>
                      <p
                        style={{
                          margin: '0.2rem 0 0',
                          color: 'var(--lt-fg-muted)',
                          fontSize: 12,
                        }}
                      >
                        {extractJob
                          ? `${extractJobDisplayName({
                              name: extractJob.name,
                              video_filename: selectedVideo.filename,
                              mode: extractJob.mode,
                              stride: extractJob.stride,
                              interval_ms: extractJob.interval_ms,
                            })} · ${extractJob.status} · 已选 ${selected.size} · 共 ${framesTotal} 帧`
                          : '抽帧后在此按时间审查（不进素材库列表）'}
                      </p>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      {canWrite ? (
                        <button
                          type="button"
                          className="lt-btn lt-btn-danger"
                          disabled={is('discard') || selected.size === 0}
                          onClick={() => void discardSelected()}
                        >
                          删除所选
                        </button>
                      ) : null}
                      <Link to={pp("/datasets")} className="lt-btn">
                        多任务加入数据集
                      </Link>
                    </div>
                  </div>
                  {extractJob?.status === 'succeeded' && framesTotal > 0 ? (
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: 8,
                        alignItems: 'center',
                        marginBottom: 8,
                      }}
                    >
                      <span
                        className="mono"
                        style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}
                      >
                        第 {framesPage + 1}/
                        {Math.max(1, Math.ceil(framesTotal / FRAME_PAGE_SIZE))}{' '}
                        页
                      </span>
                      <span style={{ flex: 1 }} />
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={
                          is('frames') || is('discard') || framesPage <= 0
                        }
                        onClick={() =>
                          void run('frames', async () => {
                            try {
                              await loadFramesPage(
                                extractJob.id,
                                framesPage - 1,
                              )
                            } catch (e) {
                              appToast.error(formatError(e))
                            }
                          })
                        }
                      >
                        上一页
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={
                          is('frames') ||
                          is('discard') ||
                          (framesPage + 1) * FRAME_PAGE_SIZE >= framesTotal
                        }
                        onClick={() =>
                          void run('frames', async () => {
                            try {
                              await loadFramesPage(
                                extractJob.id,
                                framesPage + 1,
                              )
                            } catch (e) {
                              appToast.error(formatError(e))
                            }
                          })
                        }
                      >
                        下一页
                      </button>
                    </div>
                  ) : null}
                  {canWrite &&
                  frames.length > 0 &&
                  extractJob?.status === 'succeeded' ? (
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: 8,
                        alignItems: 'center',
                        marginBottom: 8,
                      }}
                    >
                      {datasets.length === 0 ? (
                        <Link to={pp("/datasets")} className="lt-btn lt-btn-primary">
                          先创建数据集再加入
                        </Link>
                      ) : (
                        <>
                          <select
                            className="lt-select"
                            value={targetDatasetId}
                            onChange={(e) =>
                              setTargetDatasetId(e.target.value)
                            }
                            style={{ maxWidth: 180 }}
                          >
                            {datasets.map((d) => (
                              <option key={d.id} value={d.id}>
                                {d.name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="lt-btn lt-btn-primary"
                            disabled={is('add-frames') || !targetDatasetId}
                            onClick={() => void addCurrentJobToDataset()}
                            title="把本任务审查后保留的帧加入所选数据集（不自动进集）"
                          >
                            {is('add-frames')
                              ? '加入中…'
                              : '一键加入数据集'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={is('add-frames') || !targetDatasetId}
                            onClick={() =>
                              void addCurrentJobToDataset({ goAnnotate: true })
                            }
                            title="加入数据集后打开标注台"
                          >
                            加入并去标注
                          </button>
                        </>
                      )}
                    </div>
                  ) : null}
                  {frames.length === 0 ? (
                    <StateBlock
                      title="暂无候选帧"
                      description="点击「开始抽帧」或选择已有任务后，帧按时间升序展示。"
                    />
                  ) : (
                    <div className="lt-thumb-grid">
                      {frames.map((f) => (
                        <div
                          key={f.id}
                          className={`lt-thumb${selected.has(f.id) ? ' selected' : ''}`}
                          title={`${f.filename}（点击放大，勾选批量删除）`}
                        >
                          {canWrite ? (
                            <input
                              type="checkbox"
                              className="lt-thumb-check"
                              checked={selected.has(f.id)}
                              aria-label={`选中帧 ${f.frame_index ?? f.id}`}
                              onChange={() => toggle(f.id)}
                              onClick={(e) => e.stopPropagation()}
                            />
                          ) : null}
                          <button
                            type="button"
                            className="lt-thumb-main"
                            onClick={() => openFramesLightbox(f.id)}
                          >
                            <AuthImage assetId={f.id} alt={f.time_label} />
                            <div className="lt-thumb-meta">
                              #{f.frame_index ?? '—'} · {f.time_label}
                            </div>
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : null}
          </Modal>
        </>
      )}
      <Modal
        open={videoClassifyPick != null}
        title={
          videoClassifyPick
            ? `视频分类 · ${videoClassifyPick.video.filename}`
            : '视频分类'
        }
        onClose={() => setVideoClassifyPick(null)}
        footer={
          <>
            <button
              type="button"
              className="lt-btn"
              onClick={() => setVideoClassifyPick(null)}
            >
              取消
            </button>
            {classificationDatasets.length > 0 ? (
              <button
                type="button"
                className="lt-btn lt-btn-primary"
                disabled={!videoClassifyPick?.datasetId}
                onClick={confirmVideoClassify}
              >
                进入视频分类
              </button>
            ) : (
              <Link
                to={pp("/datasets")}
                className="lt-btn lt-btn-primary"
                onClick={() => setVideoClassifyPick(null)}
              >
                去数据集启用整图分类
              </Link>
            )}
          </>
        }
      >
        {videoClassifyPick ? (
          classificationDatasets.length === 0 ? (
            <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
              本项目还没有启用「整图分类」的数据集。请先到数据集详情勾选整图分类，再从素材库对视频右键进入视频分类。不会自动创建数据集。
            </p>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                这是<strong>整图分类</strong>路径：在时间轴上打段再采样进集。若要画
                YOLO 检测框，请关闭本窗，对视频右键选「抽帧并审查」。
              </p>
              <label className="lt-field" style={{ display: 'grid', gap: 6 }}>
                <span style={{ fontSize: 12, color: 'var(--lt-fg-muted)' }}>
                  目标数据集
                </span>
                <select
                  className="lt-select"
                  value={videoClassifyPick.datasetId}
                  onChange={(e) =>
                    setVideoClassifyPick((prev) =>
                      prev
                        ? { ...prev, datasetId: e.target.value }
                        : prev,
                    )
                  }
                >
                  {classificationDatasets.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )
        ) : null}
      </Modal>
      {assetMenu ? (
        <div
          className="lt-context-menu"
          style={{ left: assetMenu.x, top: assetMenu.y }}
          onContextMenu={(e) => e.preventDefault()}
          onClick={(e) => e.stopPropagation()}
        >
          {assetMenu.asset.media_kind === 'video' ? (
            <>
              <div className="lt-context-menu-label">检测框（YOLO）</div>
              <button
                type="button"
                title="抽帧 → 审查 → 加入数据集 → 标注台画框"
                onClick={() => {
                  const asset = assetMenu.asset
                  setAssetMenu(null)
                  void openExtractWorkspace(asset)
                }}
              >
                抽帧并审查…
              </button>
              <div className="lt-context-menu-label">整图分类</div>
              <button
                type="button"
                title="在时间轴上打段，再采样进启用了整图分类的数据集"
                onClick={() => {
                  const asset = assetMenu.asset
                  setAssetMenu(null)
                  openVideoClassifyPicker(asset)
                }}
              >
                视频分类…
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={() => {
              const asset = assetMenu.asset
              setAssetMenu(null)
              void renameAsset(asset)
            }}
          >
            重命名
          </button>
          <button
            type="button"
            onClick={() => {
              const asset = assetMenu.asset
              setAssetMenu(null)
              void openTagEditor(asset)
            }}
          >
            打标签
          </button>
          <button
            type="button"
            className="danger"
            onClick={() => {
              const asset = assetMenu.asset
              setAssetMenu(null)
              void deleteAsset(asset)
            }}
          >
            删除
          </button>
        </div>
      ) : null}
      {tagEditor ? (
        <div
          className="lt-panel"
          style={{
            position: 'fixed',
            left: '50%',
            top: '20%',
            transform: 'translateX(-50%)',
            zIndex: 40,
            padding: '1rem',
            minWidth: 280,
            maxWidth: '90vw',
            boxShadow: '0 8px 28px rgba(0,0,0,0.18)',
          }}
          onClick={(e) => e.stopPropagation()}
        >
          <h3 style={{ margin: '0 0 0.5rem', fontSize: '0.95rem' }}>
            {tagEditor.mode === 'batch'
              ? `打标签 · 已选 ${tagEditor.assetIds?.length ?? 0} 个`
              : `打标签 · ${tagEditor.asset?.filename ?? ''}`}
          </h3>
          {tagEditor.mode === 'batch' ? (
            <p
              style={{
                margin: '0 0 0.75rem',
                fontSize: 12,
                color: 'var(--lt-fg-muted)',
              }}
            >
              勾选的标签将<strong>追加</strong>到每个素材（保留原有标签）。
            </p>
          ) : null}
          {projectTags.length === 0 ? (
            <p style={{ margin: '0 0 0.75rem', fontSize: 13 }}>
              还没有标签。请先到{' '}
              <Link to={pp("/tags")}>标签</Link> 页创建。
            </p>
          ) : (
            <div style={{ display: 'grid', gap: 6, marginBottom: 12 }}>
              {projectTags.map((t) => {
                const on = tagEditor.picked.has(t.id)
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
                      onChange={() =>
                        setTagEditor((prev) => {
                          if (!prev) return prev
                          const next = new Set(prev.picked)
                          if (on) next.delete(t.id)
                          else next.add(t.id)
                          return { ...prev, picked: next }
                        })
                      }
                    />
                    {t.name}
                  </label>
                )
              })}
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="lt-btn"
              disabled={
                tagEditor.mode === 'batch'
                  ? is('tags-batch')
                  : is(`tags:${tagEditor.asset?.id ?? ''}`)
              }
              onClick={() => setTagEditor(null)}
            >
              取消
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={
                projectTags.length === 0 ||
                (tagEditor.mode === 'batch'
                  ? is('tags-batch')
                  : is(`tags:${tagEditor.asset?.id ?? ''}`))
              }
              onClick={() => void saveAssetTags()}
            >
              {tagEditor.mode === 'batch'
                ? is('tags-batch')
                  ? '保存中…'
                  : '追加标签'
                : is(`tags:${tagEditor.asset?.id ?? ''}`)
                  ? '保存中…'
                  : '保存'}
            </button>
          </div>
        </div>
      ) : null}
      {libraryMenu ? (
        <div
          className="lt-context-menu"
          style={{ left: libraryMenu.x, top: libraryMenu.y }}
          onContextMenu={(e) => e.preventDefault()}
          onClick={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            onClick={() => {
              const target = libraryMenu.library
              setLibraryMenu(null)
              void renameLibrary(target)
            }}
          >
            重命名
          </button>
          <button
            type="button"
            className="danger"
            disabled={is(`delete-library:${libraryMenu.library.id}`)}
            onClick={() => {
              const target = libraryMenu.library
              setLibraryMenu(null)
              void deleteLibrary(target)
            }}
          >
            {is(`delete-library:${libraryMenu.library.id}`)
              ? '删除中…'
              : '删除素材库'}
          </button>
        </div>
      ) : null}
      {lightbox ? (
        <ImageLightbox
          items={
            lightbox.mode === 'frames'
              ? frames.map((f) => ({
                  id: f.id,
                  title: f.filename || `帧 #${f.frame_index ?? '—'}`,
                  subtitle: `#${f.frame_index ?? '—'} · ${f.time_label}`,
                }))
              : lightbox.items
          }
          index={Math.min(
            lightbox.index,
            Math.max(
              0,
              (lightbox.mode === 'frames' ? frames.length : lightbox.items.length) -
                1,
            ),
          )}
          onClose={() => setLightbox(null)}
          onIndexChange={(index) =>
            setLightbox((prev) => (prev ? { ...prev, index } : prev))
          }
          selected={
            lightbox.mode === 'frames'
              ? selected.has(frames[lightbox.index]?.id ?? '')
              : undefined
          }
          onToggleSelect={
            lightbox.mode === 'frames'
              ? () => {
                  const id = frames[lightbox.index]?.id
                  if (id) toggle(id)
                }
              : undefined
          }
        />
      ) : null}
    </div>
  )
}

export function LibraryPage() {
  return (
    <RequireProject>
      <LibraryInner />
    </RequireProject>
  )
}
