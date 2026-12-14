import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { classColorCss } from '../annotation/AnnotatorCanvas'
import { AuthVideoThumb } from '../components/AuthVideoThumb'
import { ListPager } from '../components/ListPager'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { api, assetContentUrl } from '../lib/api'
import { logError } from '../lib/log'
import type {
  Asset,
  AssetsPage,
  Dataset,
  DatasetClass,
  Library,
  VideoClassifySampleDraftsOut,
  VideoClassifySampleEstimate,
  VideoClassifySegment,
} from '../lib/types'
import { appConfirm } from '../store/dialogStore'
import {
  getStoredDatasetId,
  getStoredLibraryId,
  setStoredDataset,
  setStoredLibrary,
  setStoredLibraryVideo,
} from '../lib/workspaceStorage'
import { useAppStore } from '../store/appStore'
import { appToast } from '../store/toastStore'

const VIDEO_PAGE = 40
/** 段内每隔 N 帧取 1 帧；1 = 逐帧 */
const DEFAULT_FRAME_STRIDE = 1

function segmentClassIds(seg: {
  class_ids?: string[]
  class_id: string
}): string[] {
  const ids = (seg.class_ids ?? []).filter(Boolean)
  if (ids.length > 0) return ids
  return seg.class_id ? [seg.class_id] : []
}

function classNamesLabel(
  ids: string[],
  classMap: Map<string, { name: string }>,
): string {
  const names = ids.map((id) => classMap.get(id)?.name ?? '未知类')
  if (names.length === 0) return '未选择'
  if (names.length <= 3) return names.join('、')
  return `${names.slice(0, 2).join('、')} 等 ${names.length} 类`
}

/** 设备偏好：前进/后退步进单位与数量（非项目域） */
const JOG_PREFS_KEY = 'labeltrace.videoClassifyJog'
type JogUnit = 'sec' | 'frame'
type JogPrefs = { unit: JogUnit; amount: number }
const DEFAULT_JOG: JogPrefs = { unit: 'sec', amount: 1 }

function loadJogPrefs(): JogPrefs {
  try {
    const raw = localStorage.getItem(JOG_PREFS_KEY)
    if (!raw) return { ...DEFAULT_JOG }
    const o = JSON.parse(raw) as Partial<JogPrefs>
    const unit: JogUnit = o.unit === 'frame' ? 'frame' : 'sec'
    const n = Number(o.amount)
    const amount =
      unit === 'frame'
        ? Math.min(300, Math.max(1, Math.round(Number.isFinite(n) ? n : 1)))
        : Math.min(60, Math.max(0.1, Number.isFinite(n) ? n : 1))
    return { unit, amount }
  } catch (err) {
    logError('video_classify_jog_prefs_load_failed', err)
    return { ...DEFAULT_JOG }
  }
}

function saveJogPrefs(p: JogPrefs) {
  try {
    localStorage.setItem(JOG_PREFS_KEY, JSON.stringify(p))
  } catch (err) {
    logError('video_classify_jog_prefs_save_failed', err)
  }
}

function jogDeltaMs(prefs: JogPrefs, fps: number): number {
  const rate = fps > 0 ? fps : 25
  if (prefs.unit === 'frame') {
    return Math.max(1, Math.round((prefs.amount * 1000) / rate))
  }
  return Math.max(1, Math.round(prefs.amount * 1000))
}

function fmtMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return '0:00'
  const total = Math.floor(ms / 1000)
  const m = Math.floor(total / 60)
  const s = total % 60
  const frac = Math.floor((ms % 1000) / 100)
  return `${m}:${s.toString().padStart(2, '0')}.${frac}`
}

function statusLabel(s: string): string {
  if (s === 'draft') return '草稿'
  if (s === 'sampling') return '入库中'
  if (s === 'ready') return '已入库'
  if (s === 'failed') return '失败'
  return s
}

/** 预估合计过大时二次确认 */
const ESTIMATE_CONFIRM_THRESHOLD = 2000

function VideoClassifyInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)
  const { canWrite, isViewerOnly, loading: rolesLoading } =
    useProjectRoles(projectId)
  const [params, setParams] = useSearchParams()
  const datasetParam =
    params.get('dataset') || getStoredDatasetId() || null
  const videoParam = params.get('video')
  const { is, run } = useActionPending()

  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [loadingDs, setLoadingDs] = useState(true)
  const [libraries, setLibraries] = useState<Library[]>([])
  const [libraryId, setLibraryId] = useState<string | null>(
    () => getStoredLibraryId(),
  )
  const [videos, setVideos] = useState<Asset[]>([])
  const [videosTotal, setVideosTotal] = useState(0)
  const [videosPage, setVideosPage] = useState(0)
  const [loadingVideos, setLoadingVideos] = useState(false)
  const [video, setVideo] = useState<Asset | null>(null)
  const [segments, setSegments] = useState<VideoClassifySegment[]>([])
  const [selectedSegId, setSelectedSegId] = useState<string | null>(null)
  /** 下一段 / 正在标注的这一段要写入的整图类（可多选） */
  const [pendingClassIds, setPendingClassIds] = useState<string[]>([])
  const [frameStride, setFrameStride] = useState(DEFAULT_FRAME_STRIDE)
  const [sampleEstimate, setSampleEstimate] =
    useState<VideoClassifySampleEstimate | null>(null)

  const videoElRef = useRef<HTMLVideoElement>(null)
  const trackRef = useRef<HTMLDivElement>(null)
  const progressRef = useRef<HTMLDivElement>(null)
  const [durationMs, setDurationMs] = useState(0)
  const [currentMs, setCurrentMs] = useState(0)
  const [playing, setPlaying] = useState(false)
  /** 已点「开始标注」的起点；null = 未在标注中 */
  const [markStartMs, setMarkStartMs] = useState<number | null>(null)
  /** 右侧时间段右键菜单（增删分类） */
  const [segMenu, setSegMenu] = useState<{
    x: number
    y: number
    segId: string
  } | null>(null)
  /** 时间轴色块即时 tooltip（不用原生 title，避免悬停无感） */
  const [segTip, setSegTip] = useState<{
    x: number
    y: number
    text: string
  } | null>(null)
  /** 播放进度条 / 标注时间轴 scrub */
  const [scrubbing, setScrubbing] = useState(false)
  const scrubRef = useRef<{
    wasPlaying: boolean
    track: HTMLElement
  } | null>(null)
  /** 草稿段端点拖拽改时间 */
  const resizeRef = useRef<{
    segId: string
    edge: 'start' | 'end'
    startMs: number
    endMs: number
    track: HTMLElement
    pointerId: number
  } | null>(null)
  const [resizingSegId, setResizingSegId] = useState<string | null>(null)
  const currentMsRef = useRef(currentMs)
  currentMsRef.current = currentMs
  const segmentsRef = useRef(segments)
  segmentsRef.current = segments
  const [jogPrefs, setJogPrefs] = useState<JogPrefs>(() => loadJogPrefs())

  const classes = useMemo(
    () => (dataset?.classes ? [...dataset.classes] : []),
    [dataset],
  )
  const classMap = useMemo(() => {
    const m = new Map<string, DatasetClass>()
    for (const c of classes) m.set(c.id, c)
    return m
  }, [classes])
  const hasClassification = Boolean(
    dataset?.enabled_annotation_types?.includes('classification'),
  )
  const editLocked = isViewerOnly || !canWrite

  const selectedSeg = useMemo(
    () => segments.find((s) => s.id === selectedSegId) ?? null,
    [segments, selectedSegId],
  )

  const setVideoParam = useCallback(
    (id: string | null) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (id) next.set('video', id)
          else next.delete('video')
          if (datasetParam) next.set('dataset', datasetParam)
          return next
        },
        { replace: true },
      )
    },
    [datasetParam, setParams],
  )

  // 加载数据集
  useEffect(() => {
    if (!projectId || !datasetParam) {
      setDataset(null)
      setLoadingDs(false)
      return
    }
    let cancelled = false
    setLoadingDs(true)
    void (async () => {
      try {
        const ds = await api<Dataset>(`/v1/datasets/${datasetParam}`)
        if (cancelled) return
        if (ds.project_id !== projectId) {
          setDataset(null)
          appToast.error('数据集不属于当前项目')
          return
        }
        setDataset(ds)
        setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
        setPendingClassIds((prev) =>
          prev.length > 0 || !ds.classes?.[0] ? prev : [ds.classes[0].id],
        )
      } catch (err) {
        if (!cancelled) {
          logError('video_classify_dataset_load_failed', err, {
            datasetId: datasetParam,
          })
          setDataset(null)
          appToast.error(formatError(err) || '加载数据集失败')
        }
      } finally {
        if (!cancelled) setLoadingDs(false)
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 仅跟 dataset/project
  }, [projectId, datasetParam])

  // 素材库列表
  useEffect(() => {
    if (!projectId) return
    let cancelled = false
    void (async () => {
      try {
        const libs = await api<Library[]>(
          `/v1/projects/${projectId}/libraries`,
        )
        if (cancelled) return
        setLibraries(libs)
        const stored = getStoredLibraryId()
        const ok = stored && libs.some((l) => l.id === stored)
        if (ok) setLibraryId(stored)
        else if (libs[0]) {
          setLibraryId(libs[0].id)
          setStoredLibrary({ id: libs[0].id, name: libs[0].name })
        } else setLibraryId(null)
      } catch (err) {
        if (!cancelled) {
          logError('video_classify_libraries_failed', err, { projectId })
          appToast.error(formatError(err) || '加载素材库失败')
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId])

  // 视频分页
  useEffect(() => {
    if (!libraryId) {
      setVideos([])
      setVideosTotal(0)
      return
    }
    let cancelled = false
    setLoadingVideos(true)
    void (async () => {
      try {
        const page = await api<AssetsPage>(
          `/v1/libraries/${libraryId}/assets?media_kind=video&limit=${VIDEO_PAGE}&offset=${videosPage * VIDEO_PAGE}`,
        )
        if (cancelled) return
        setVideos(page.items)
        setVideosTotal(page.total)
        const lib = libraries.find((l) => l.id === libraryId)
        if (lib) setStoredLibrary({ id: lib.id, name: lib.name })
      } catch (err) {
        if (!cancelled) {
          logError('video_classify_videos_failed', err, { libraryId })
          appToast.error(formatError(err) || '加载视频失败')
        }
      } finally {
        if (!cancelled) setLoadingVideos(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [libraryId, videosPage, libraries])

  // 选中视频（URL / 列表）
  useEffect(() => {
    if (!videoParam) {
      setVideo(null)
      return
    }
    const fromList = videos.find((v) => v.id === videoParam)
    if (fromList) {
      setVideo(fromList)
      setStoredLibraryVideo({ id: fromList.id, name: fromList.filename })
      setDurationMs(fromList.duration_ms ?? 0)
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const a = await api<Asset>(`/v1/assets/${videoParam}`)
        if (cancelled) return
        if (a.project_id !== projectId || a.media_kind !== 'video') {
          setVideo(null)
          setVideoParam(null)
          return
        }
        setVideo(a)
        setStoredLibraryVideo({ id: a.id, name: a.filename })
        setDurationMs(a.duration_ms ?? 0)
      } catch (err) {
        if (!cancelled) {
          logError('video_classify_video_load_failed', err, {
            videoId: videoParam,
          })
          setVideo(null)
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [videoParam, videos, projectId, setVideoParam])

  const reloadSegments = useCallback(async () => {
    if (!dataset?.id || !video?.id) {
      setSegments([])
      setSampleEstimate(null)
      return
    }
    try {
      const rows = await api<VideoClassifySegment[]>(
        `/v1/datasets/${dataset.id}/video-classify-segments?video_asset_id=${video.id}`,
      )
      setSegments(rows)
    } catch (err) {
      logError('video_classify_segments_failed', err, {
        datasetId: dataset.id,
        videoId: video.id,
      })
      appToast.error(formatError(err) || '加载时间段失败')
    }
  }, [dataset?.id, video?.id])

  const reloadEstimate = useCallback(async () => {
    if (!dataset?.id || !video?.id) {
      setSampleEstimate(null)
      return
    }
    try {
      const qs = new URLSearchParams({
        video_asset_id: video.id,
        frame_stride: String(frameStride),
      })
      const data = await api<VideoClassifySampleEstimate>(
        `/v1/datasets/${dataset.id}/video-classify-segments/sample-estimate?${qs}`,
      )
      setSampleEstimate(data)
    } catch (err) {
      // 预估失败不挡主流程
      logError('video_classify_estimate_failed', err, {
        datasetId: dataset.id,
        videoId: video.id,
      })
      setSampleEstimate(null)
    }
  }, [dataset?.id, video?.id, frameStride])

  useEffect(() => {
    void reloadSegments()
    setSelectedSegId(null)
    setMarkStartMs(null)
  }, [reloadSegments])

  useEffect(() => {
    void reloadEstimate()
  }, [reloadEstimate, segments])

  // 入库中轮询
  useEffect(() => {
    const sampling = segments.some((s) => s.status === 'sampling')
    if (!sampling) return
    const t = window.setInterval(() => {
      void reloadSegments()
    }, 1500)
    return () => window.clearInterval(t)
  }, [segments, reloadSegments])

  const draftOrFailedCount = useMemo(
    () =>
      segments.filter((s) => s.status === 'draft' || s.status === 'failed')
        .length,
    [segments],
  )

  const seekTo = (ms: number) => {
    const el = videoElRef.current
    if (!el) return
    const maxMs =
      durationMs > 0
        ? durationMs
        : Number.isFinite(el.duration)
          ? Math.round(el.duration * 1000)
          : Number.POSITIVE_INFINITY
    const clamped = Math.max(0, Math.min(ms, maxMs))
    el.currentTime = clamped / 1000
    setCurrentMs(clamped)
    currentMsRef.current = clamped
  }

  const togglePlay = useCallback(() => {
    const el = videoElRef.current
    if (!el) return
    if (el.paused) void el.play()
    else el.pause()
  }, [])

  const pxToMs = (clientX: number, track: HTMLElement | null): number => {
    if (!track || durationMs <= 0) return 0
    const rect = track.getBoundingClientRect()
    if (rect.width <= 0) return 0
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width))
    return Math.round(ratio * durationMs)
  }

  /** 读播放器当前时刻；暂停/未播也可打点 */
  const readPlayheadMs = () => {
    const el = videoElRef.current
    if (el && Number.isFinite(el.currentTime)) {
      const ms = Math.max(0, Math.round(el.currentTime * 1000))
      setCurrentMs(ms)
      currentMsRef.current = ms
      return ms
    }
    return currentMsRef.current
  }

  /** 按步长瞬间跳转（秒/帧），不连续播放；跳后暂停。 */
  const jogSkip = useCallback(
    (dir: -1 | 1) => {
      const el = videoElRef.current
      if (!el || !video) return
      const fps = video.fps && video.fps > 0 ? video.fps : 25
      const delta = jogDeltaMs(jogPrefs, fps)
      const cur = readPlayheadMs()
      seekTo(cur + dir * delta)
      if (!el.paused) el.pause()
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [video, jogPrefs, durationMs],
  )

  const updateJogPrefs = (next: Partial<JogPrefs>) => {
    setJogPrefs((prev) => {
      const unit: JogUnit =
        next.unit === 'frame' || next.unit === 'sec' ? next.unit : prev.unit
      let amount = next.amount !== undefined ? Number(next.amount) : prev.amount
      if (!Number.isFinite(amount)) amount = prev.amount
      if (unit === 'frame') {
        amount = Math.min(300, Math.max(1, Math.round(amount)))
      } else {
        amount = Math.min(60, Math.max(0.1, Math.round(amount * 10) / 10))
      }
      const prefs = { unit, amount }
      saveJogPrefs(prefs)
      return prefs
    })
  }

  const createSegment = useCallback(
    async (startMs: number, endMs: number) => {
      if (!dataset || !video || pendingClassIds.length === 0 || editLocked) {
        return false
      }
      if (!(endMs > startMs)) return false
      let b = endMs
      if (durationMs > 0) b = Math.min(b, durationMs)
      if (!(b > startMs)) return false
      let ok = false
      await run('create', async () => {
        try {
          const row = await api<VideoClassifySegment>(
            `/v1/datasets/${dataset.id}/video-classify-segments`,
            {
              method: 'POST',
              body: JSON.stringify({
                video_asset_id: video.id,
                class_ids: pendingClassIds,
                start_ms: startMs,
                end_ms: b,
                frame_stride: frameStride,
              }),
            },
          )
          setSegments((prev) =>
            [...prev, row].sort((x, y) => x.start_ms - y.start_ms),
          )
          setSelectedSegId(row.id)
          appToast.success('已创建时间段')
          ok = true
        } catch (err) {
          logError('video_classify_create_failed', err, {
            datasetId: dataset.id,
          })
          appToast.error(formatError(err) || '创建失败')
        }
      })
      return ok
    },
    [
      dataset,
      video,
      pendingClassIds,
      editLocked,
      durationMs,
      frameStride,
      run,
    ],
  )

  const marking = markStartMs != null
  // 可用性只跟「是否已开始 / 选类 / 保存中」有关，与播放/暂停无关
  const canStartMark =
    !editLocked &&
    Boolean(video) &&
    pendingClassIds.length > 0 &&
    !marking &&
    !is('create')
  const canEndMark = !editLocked && marking && !is('create')
  const canCancelMark = !editLocked && marking && !is('create')
  const pendingLabel = classNamesLabel(pendingClassIds, classMap)

  const startMark = () => {
    if (!canStartMark) {
      if (pendingClassIds.length === 0) appToast.error('请先选择至少一个类别')
      else if (!video) appToast.error('请先选择视频')
      return
    }
    setMarkStartMs(readPlayheadMs())
  }

  const cancelMark = () => {
    if (!canCancelMark) return
    setMarkStartMs(null)
  }

  const endMark = () => {
    if (!canEndMark || markStartMs == null) return
    if (pendingClassIds.length === 0) {
      appToast.error('请先选择至少一个类别')
      return
    }
    const endMs = readPlayheadMs()
    if (!(endMs > markStartMs)) {
      appToast.error('结束时间必须晚于开始时间')
      return
    }
    void (async () => {
      const ok = await createSegment(markStartMs, endMs)
      if (ok) setMarkStartMs(null)
    })()
  }

  const patchSegment = useCallback(
    async (
      segId: string,
      body: Record<string, unknown>,
      key = `patch:${segId}`,
    ) => {
      if (editLocked) return
      await run(key, async () => {
        try {
          const row = await api<VideoClassifySegment>(
            `/v1/video-classify-segments/${segId}`,
            { method: 'PATCH', body: JSON.stringify(body) },
          )
          setSegments((prev) =>
            prev
              .map((s) => (s.id === segId ? row : s))
              .sort((x, y) => x.start_ms - y.start_ms),
          )
        } catch (err) {
          logError('video_classify_patch_failed', err, { segmentId: segId })
          appToast.error(formatError(err) || '更新失败')
          await reloadSegments()
        }
      })
    },
    [editLocked, run, reloadSegments],
  )

  const deleteSegment = async (segId: string) => {
    if (editLocked) return
    await run(`delete:${segId}`, async () => {
      try {
        await api(`/v1/video-classify-segments/${segId}`, { method: 'DELETE' })
        setSegments((prev) => prev.filter((s) => s.id !== segId))
        if (selectedSegId === segId) setSelectedSegId(null)
        appToast.success('已删除')
      } catch (err) {
        logError('video_classify_delete_failed', err, { segmentId: segId })
        appToast.error(formatError(err) || '删除失败')
      }
    })
  }

  const sampleSegment = async (segId: string) => {
    if (editLocked) return
    await run(`sample:${segId}`, async () => {
      try {
        const row = await api<VideoClassifySegment>(
          `/v1/video-classify-segments/${segId}/sample`,
          { method: 'POST' },
        )
        setSegments((prev) => prev.map((s) => (s.id === segId ? row : s)))
        appToast.success('已开始确认入库本段')
      } catch (err) {
        logError('video_classify_sample_failed', err, { segmentId: segId })
        appToast.error(formatError(err) || '入库失败')
      }
    })
  }

  const sampleAllDrafts = async () => {
    if (editLocked || !dataset?.id || !video?.id) return
    if (draftOrFailedCount <= 0) {
      appToast.info('没有可入库的草稿或失败段')
      return
    }
    const estTotal = sampleEstimate?.estimated_total
    const estNote =
      sampleEstimate?.estimable && estTotal != null
        ? `预估约 ${estTotal.toLocaleString()} 张帧（按各段步长粗算）。`
        : '暂无可靠帧数预估（缺视频 fps 等元数据）。'
    const needConfirm =
      sampleEstimate?.estimable &&
      estTotal != null &&
      estTotal >= ESTIMATE_CONFIRM_THRESHOLD
    const ok = await appConfirm({
      title: needConfirm ? '入库量较大，确认继续？' : '确认入库全部草稿？',
      description: `${estNote}将对当前视频的 ${draftOrFailedCount} 个草稿/失败段入队抽帧并写入数据集（使用当前「每隔 N 帧」= ${frameStride}）。已入库段不受影响。`,
      confirmLabel: '确认入库',
      danger: needConfirm,
    })
    if (!ok) return
    await run('sample-drafts', async () => {
      try {
        const out = await api<VideoClassifySampleDraftsOut>(
          `/v1/datasets/${dataset.id}/video-classify-segments/sample-drafts`,
          {
            method: 'POST',
            body: JSON.stringify({
              video_asset_id: video.id,
              frame_stride: frameStride,
            }),
          },
        )
        if (out.enqueued <= 0) {
          appToast.info('没有可入队的段')
        } else {
          appToast.success(`已入队 ${out.enqueued} 段，正在入库…`)
        }
        await reloadSegments()
      } catch (err) {
        logError('video_classify_sample_drafts_failed', err, {
          datasetId: dataset.id,
          videoId: video.id,
        })
        appToast.error(formatError(err) || '批量入库失败')
      }
    })
  }

  // 键盘：Space 播停；, / ← 后退；. / → 前进（步长随秒/帧切换）；Delete 删段
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.code === 'Space') {
        e.preventDefault()
        togglePlay()
        return
      }
      if (e.key === ',' || e.key === 'ArrowLeft') {
        e.preventDefault()
        jogSkip(-1)
        return
      }
      if (e.key === '.' || e.key === 'ArrowRight') {
        e.preventDefault()
        jogSkip(1)
        return
      }
      if (
        (e.key === 'Delete' || e.key === 'Backspace') &&
        selectedSeg &&
        (selectedSeg.status === 'draft' || selectedSeg.status === 'failed') &&
        !editLocked
      ) {
        e.preventDefault()
        void deleteSegment(selectedSeg.id)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  // 点类别只增删「下一段 / 正在打的这一段」的类集合，不改已保存段。
  const onPickClass = (classId: string) => {
    setPendingClassIds((prev) =>
      prev.includes(classId)
        ? prev.filter((id) => id !== classId)
        : [...prev, classId],
    )
  }

  useEffect(() => {
    if (!segMenu) return
    const close = () => setSegMenu(null)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    window.addEventListener('pointerdown', close)
    window.addEventListener('keydown', onKey)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('pointerdown', close)
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', close, true)
    }
  }, [segMenu])

  const beginScrub = (
    e: ReactPointerEvent,
    clientX: number,
    track: HTMLElement | null,
  ) => {
    if (durationMs <= 0 || !track) return
    e.preventDefault()
    e.stopPropagation()
    const el = videoElRef.current
    const wasPlaying = Boolean(el && !el.paused)
    if (el && wasPlaying) el.pause()
    scrubRef.current = { wasPlaying, track }
    setScrubbing(true)
    track.setPointerCapture?.(e.pointerId)
    seekTo(pxToMs(clientX, track))
  }

  const onTrackScrubMove = (e: ReactPointerEvent) => {
    const s = scrubRef.current
    if (!s) return
    seekTo(pxToMs(e.clientX, s.track))
  }

  const endScrub = (e: ReactPointerEvent) => {
    const s = scrubRef.current
    if (!s) return
    scrubRef.current = null
    setScrubbing(false)
    try {
      s.track.releasePointerCapture?.(e.pointerId)
    } catch {
      // capture 可能已释放
    }
    seekTo(pxToMs(e.clientX, s.track))
    if (s.wasPlaying) {
      const el = videoElRef.current
      if (el) void el.play()
    }
  }

  const onProgressPointerDown = (e: ReactPointerEvent) => {
    beginScrub(e, e.clientX, progressRef.current)
  }

  const onTrackPointerDownEmpty = (e: ReactPointerEvent) => {
    // 点空白轴：拖动 scrub；建段走开始/结束按钮；端点拖拽另处理
    const t = e.target as HTMLElement
    if (t.closest('.lt-vcls-seg') || t.closest('.lt-vcls-handle')) return
    setSegTip(null)
    beginScrub(e, e.clientX, trackRef.current)
  }

  const overlapsOther = (
    segId: string,
    startMs: number,
    endMs: number,
  ): boolean => {
    for (const s of segmentsRef.current) {
      if (s.id === segId) continue
      if (startMs < s.end_ms && s.start_ms < endMs) return true
    }
    return false
  }

  const beginResizeSeg = (
    e: ReactPointerEvent,
    seg: VideoClassifySegment,
    edge: 'start' | 'end',
  ) => {
    if (editLocked) return
    if (seg.status !== 'draft' && seg.status !== 'failed') return
    const track = trackRef.current
    if (!track || durationMs <= 0) return
    e.preventDefault()
    e.stopPropagation()
    setSegTip(null)
    setSelectedSegId(seg.id)
    const el = videoElRef.current
    if (el && !el.paused) el.pause()
    resizeRef.current = {
      segId: seg.id,
      edge,
      startMs: seg.start_ms,
      endMs: seg.end_ms,
      track,
      pointerId: e.pointerId,
    }
    setResizingSegId(seg.id)
    track.setPointerCapture?.(e.pointerId)
  }

  const onResizeMove = (e: ReactPointerEvent) => {
    const r = resizeRef.current
    if (!r || r.pointerId !== e.pointerId) return
    const ms = pxToMs(e.clientX, r.track)
    const minLen = 50 // 至少约 0.05s，避免零宽
    let nextStart = r.startMs
    let nextEnd = r.endMs
    if (r.edge === 'start') {
      nextStart = Math.max(0, Math.min(ms, r.endMs - minLen))
    } else {
      nextEnd = Math.min(
        durationMs > 0 ? durationMs : ms,
        Math.max(ms, r.startMs + minLen),
      )
    }
    if (overlapsOther(r.segId, nextStart, nextEnd)) return
    r.startMs = nextStart
    r.endMs = nextEnd
    setSegments((prev) =>
      prev
        .map((s) =>
          s.id === r.segId
            ? { ...s, start_ms: nextStart, end_ms: nextEnd }
            : s,
        )
        .sort((a, b) => a.start_ms - b.start_ms),
    )
  }

  const endResizeSeg = (e: ReactPointerEvent) => {
    const r = resizeRef.current
    if (!r || r.pointerId !== e.pointerId) return
    resizeRef.current = null
    setResizingSegId(null)
    try {
      r.track.releasePointerCapture?.(e.pointerId)
    } catch {
      // capture 可能已释放
    }
    if (r.endMs <= r.startMs) {
      void reloadSegments()
      return
    }
    if (overlapsOther(r.segId, r.startMs, r.endMs)) {
      appToast.error('与其它时间段重叠，已还原')
      void reloadSegments()
      return
    }
    void patchSegment(
      r.segId,
      { start_ms: Math.round(r.startMs), end_ms: Math.round(r.endMs) },
      `resize:${r.segId}`,
    )
  }

  const progressPct =
    durationMs > 0
      ? Math.min(100, Math.max(0, (currentMs / durationMs) * 100))
      : 0

  const videoPageCount = Math.max(1, Math.ceil(videosTotal / VIDEO_PAGE))

  if (!datasetParam) {
    return (
      <StateBlock
        title="未选择数据集"
        description="请从素材库对视频右键选择「视频分类」，并选定已启用整图分类的数据集。"
        action={
          <Link to={pp("/library")} className="lt-btn lt-btn-primary">
            去素材库
          </Link>
        }
      />
    )
  }

  if (loadingDs || rolesLoading) {
    return <LoadingBlock label="加载数据集…" />
  }

  if (!dataset) {
    return (
      <StateBlock
        title="数据集不可用"
        description="无法加载该数据集，请返回重试。"
        action={
          <Link to={pp("/datasets")} className="lt-btn">
            返回数据集
          </Link>
        }
      />
    )
  }

  if (!hasClassification) {
    return (
      <StateBlock
        title="未启用整图分类"
        description="请先在该数据集详情启用「整图分类」，再从素材库对视频右键进入视频分类。"
        action={
          <Link to={pp("/datasets")} className="lt-btn lt-btn-primary">
            去数据集
          </Link>
        }
      />
    )
  }

  return (
    <div className="lt-annotate-stage lt-vcls">
      <header className="lt-annotate-topbar">
        <div className="lt-annotate-topbar-title">
          <span className="lt-ann-kicker">视频分类</span>
          <span>{dataset.name}</span>
        </div>
        <span className="lt-annotate-topbar-meta">
          先选类别 → 开始/结束标注 · Space 播停 · ,/. 或 ←/→ 逐帧 · Del 删草稿段
        </span>
        <div className="lt-annotate-topbar-actions">
          <Link
            to={pp(`/annotate?dataset=${dataset.id}`)}
            className="lt-btn"
          >
            检测标注台
          </Link>
          <Link to={pp("/datasets")} className="lt-btn">
            数据集
          </Link>
        </div>
      </header>

      <div className="lt-vcls-body">
        <aside className="lt-vcls-videos" aria-label="视频列表">
          <label className="lt-vcls-field">
            <span>素材库</span>
            <select
              value={libraryId ?? ''}
              onChange={(e) => {
                const id = e.target.value || null
                setLibraryId(id)
                setVideosPage(0)
                const lib = libraries.find((l) => l.id === id)
                if (lib) setStoredLibrary({ id: lib.id, name: lib.name })
              }}
            >
              {libraries.length === 0 ? (
                <option value="">无素材库</option>
              ) : (
                libraries.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))
              )}
            </select>
          </label>
          {loadingVideos ? (
            <div className="lt-muted" style={{ padding: 8 }}>
              加载视频…
            </div>
          ) : videos.length === 0 ? (
            <div className="lt-muted" style={{ padding: 8, fontSize: 13 }}>
              本库暂无视频。请先在素材库上传。
            </div>
          ) : (
            <ul className="lt-vcls-video-list">
              {videos.map((v) => {
                const active = video?.id === v.id
                return (
                  <li key={v.id}>
                    <button
                      type="button"
                      className={
                        active
                          ? 'lt-vcls-video-item active'
                          : 'lt-vcls-video-item'
                      }
                      onClick={() => setVideoParam(v.id)}
                    >
                      <AuthVideoThumb assetId={v.id} width={72} height={40} />
                      <span className="lt-vcls-video-meta">
                        <span className="lt-vcls-video-name">{v.filename}</span>
                        <span className="mono">
                          {v.duration_ms != null
                            ? fmtMs(v.duration_ms)
                            : '—'}
                        </span>
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          <ListPager
            page={videosPage}
            pageCount={videoPageCount}
            total={videosTotal}
            unit="个视频"
            onPrev={() => setVideosPage((p) => Math.max(0, p - 1))}
            onNext={() =>
              setVideosPage((p) => Math.min(videoPageCount - 1, p + 1))
            }
          />
        </aside>

        <section className="lt-vcls-main">
          {!video ? (
            <StateBlock
              title="选择视频"
              description="从左侧点选视频，选好类别后边播边点「开始标注 / 结束标注」。"
            />
          ) : (
            <>
              <div className="lt-vcls-player">
                <video
                  ref={videoElRef}
                  key={video.id}
                  src={assetContentUrl(video.id)}
                  playsInline
                  preload="metadata"
                  onLoadedMetadata={(e) => {
                    const d = e.currentTarget.duration
                    if (Number.isFinite(d) && d > 0) {
                      setDurationMs(Math.round(d * 1000))
                    }
                  }}
                  onTimeUpdate={(e) => {
                    if (scrubRef.current) return
                    setCurrentMs(
                      Math.round(e.currentTarget.currentTime * 1000),
                    )
                  }}
                  onPlay={() => setPlaying(true)}
                  onPause={() => setPlaying(false)}
                  onClick={togglePlay}
                />
                <div
                  className={`lt-vcls-progress${scrubbing ? ' is-scrubbing' : ''}`}
                  ref={progressRef}
                  onPointerDown={onProgressPointerDown}
                  onPointerMove={onTrackScrubMove}
                  onPointerUp={endScrub}
                  onPointerCancel={endScrub}
                  role="slider"
                  aria-label="播放进度"
                  aria-valuemin={0}
                  aria-valuemax={Math.max(0, durationMs)}
                  aria-valuenow={currentMs}
                  title="拖动或点击跳转播放位置"
                >
                  <div className="lt-vcls-progress-rail">
                    <div
                      className="lt-vcls-progress-fill"
                      style={{ width: `${progressPct}%` }}
                    />
                    <div
                      className="lt-vcls-progress-thumb"
                      style={{ left: `${progressPct}%` }}
                    />
                  </div>
                </div>
                <div className="lt-vcls-player-bar">
                  <div className="lt-vcls-transport">
                    <button
                      type="button"
                      className="lt-btn lt-vcls-transport-btn"
                      title={
                        jogPrefs.unit === 'frame'
                          ? `向后跳 ${jogPrefs.amount} 帧（, 或 ←）`
                          : `向后跳 ${jogPrefs.amount} 秒（, 或 ←）`
                      }
                      aria-label="后退"
                      disabled={!video}
                      onClick={() => jogSkip(-1)}
                    >
                      <svg
                        width="14"
                        height="14"
                        viewBox="0 0 16 16"
                        fill="currentColor"
                        aria-hidden="true"
                      >
                        <path d="M8 3.2 2.8 8 8 12.8V3.2zm6.4 0L8.8 8l5.6 4.8V3.2z" />
                      </svg>
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-btn-primary lt-vcls-transport-btn lt-vcls-play-btn"
                      onClick={togglePlay}
                      title="播放 / 暂停（Space）"
                      aria-label={playing ? '暂停' : '播放'}
                    >
                      {playing ? (
                        <svg
                          width="16"
                          height="16"
                          viewBox="0 0 16 16"
                          fill="currentColor"
                          aria-hidden="true"
                        >
                          <path d="M4 2.5h3v11H4zm5 0h3v11H9z" />
                        </svg>
                      ) : (
                        <svg
                          width="16"
                          height="16"
                          viewBox="0 0 16 16"
                          fill="currentColor"
                          aria-hidden="true"
                        >
                          <path d="M4.2 2.4v11.2L13.5 8z" />
                        </svg>
                      )}
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-vcls-transport-btn"
                      title={
                        jogPrefs.unit === 'frame'
                          ? `向前跳 ${jogPrefs.amount} 帧（. 或 →）`
                          : `向前跳 ${jogPrefs.amount} 秒（. 或 →）`
                      }
                      aria-label="前进"
                      disabled={!video}
                      onClick={() => jogSkip(1)}
                    >
                      <svg
                        width="14"
                        height="14"
                        viewBox="0 0 16 16"
                        fill="currentColor"
                        aria-hidden="true"
                      >
                        <path d="M2.4 3.2v9.6L8 8 2.4 3.2zm6.4 0v9.6L14.4 8 8.8 3.2z" />
                      </svg>
                    </button>
                  </div>
                  <div
                    className="lt-vcls-jog-prefs"
                    title="前进/后退每次跳转的数量与单位"
                  >
                    <input
                      className="lt-input lt-vcls-jog-amount"
                      type="number"
                      min={jogPrefs.unit === 'frame' ? 1 : 0.1}
                      max={jogPrefs.unit === 'frame' ? 300 : 60}
                      step={jogPrefs.unit === 'frame' ? 1 : 0.1}
                      value={jogPrefs.amount}
                      disabled={!video}
                      aria-label="步长数值"
                      onChange={(e) =>
                        updateJogPrefs({ amount: Number(e.target.value) })
                      }
                    />
                    <div
                      className="lt-vcls-jog-unit-seg"
                      role="group"
                      aria-label="步长单位"
                    >
                      <button
                        type="button"
                        className={`lt-vcls-jog-unit-opt${
                          jogPrefs.unit === 'sec' ? ' is-active' : ''
                        }`}
                        disabled={!video}
                        aria-pressed={jogPrefs.unit === 'sec'}
                        onClick={() =>
                          updateJogPrefs({
                            unit: 'sec',
                            amount:
                              jogPrefs.unit === 'sec' ? jogPrefs.amount : 1,
                          })
                        }
                      >
                        秒
                      </button>
                      <button
                        type="button"
                        className={`lt-vcls-jog-unit-opt${
                          jogPrefs.unit === 'frame' ? ' is-active' : ''
                        }`}
                        disabled={!video}
                        aria-pressed={jogPrefs.unit === 'frame'}
                        onClick={() =>
                          updateJogPrefs({
                            unit: 'frame',
                            amount:
                              jogPrefs.unit === 'frame'
                                ? jogPrefs.amount
                                : Math.max(1, Math.round(jogPrefs.amount)),
                          })
                        }
                      >
                        帧
                      </button>
                    </div>
                  </div>
                  <span className="mono lt-vcls-time">
                    {fmtMs(currentMs)} / {fmtMs(durationMs)}
                    {video?.fps && video.fps > 0
                      ? ` · ${video.fps.toFixed(video.fps % 1 ? 2 : 0)} fps`
                      : ''}
                  </span>
                  {!editLocked ? (
                    <div className="lt-vcls-mark-actions">
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        disabled={!canStartMark}
                        title={
                          marking
                            ? '已开始，请结束或取消'
                            : pendingClassIds.length === 0
                              ? '请先选择至少一个类别'
                              : '记下当前时刻为起点（播/停均可）'
                        }
                        onClick={startMark}
                      >
                        开始标注
                      </button>
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        disabled={!canEndMark}
                        title={
                          !marking
                            ? '请先开始标注'
                            : is('create')
                              ? '保存中'
                              : '记下当前时刻为终点（播/停均可；须晚于起点）'
                        }
                        onClick={endMark}
                      >
                        {is('create') ? '保存中…' : '结束标注'}
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={!canCancelMark}
                        title={
                          marking ? '清除起点，退出标注中' : '尚未开始标注'
                        }
                        onClick={cancelMark}
                      >
                        取消开始标注
                      </button>
                    </div>
                  ) : null}
                </div>
                <div
                  className={`lt-vcls-current-class${
                    marking ? ' is-marking' : ''
                  }${pendingClassIds.length > 0 ? '' : ' is-empty'}`}
                  aria-live="polite"
                >
                  <span className="lt-vcls-current-class-label">
                    {marking ? '标注中 · 本段类别' : '本段类别'}
                  </span>
                  {pendingClassIds.length === 0 ? (
                    <span className="lt-vcls-current-class-chip" title="请先在右侧点选类别">
                      <strong>未选择</strong>
                    </span>
                  ) : (
                    pendingClassIds.map((id) => {
                      const cls = classMap.get(id)
                      const idx = classes.findIndex((c) => c.id === id)
                      const color = classColorCss(
                        cls,
                        idx >= 0 ? idx : 0,
                      )
                      return (
                        <span
                          key={id}
                          className="lt-vcls-current-class-chip"
                          style={{
                            borderColor: color,
                            background: `color-mix(in srgb, ${color} 22%, transparent)`,
                          }}
                          title="在右侧再点一次可取消"
                        >
                          <span
                            className="lt-vcls-current-class-swatch"
                            style={{ background: color }}
                          />
                          <strong>{cls?.name ?? '未知类'}</strong>
                        </span>
                      )
                    })
                  )}
                  {marking && markStartMs != null ? (
                    <span className="lt-vcls-current-class-range mono">
                      {fmtMs(markStartMs)} → {fmtMs(currentMs)}
                      {!(currentMs > markStartMs) ? (
                        <span className="lt-vcls-mark-warn">
                          {' '}
                          · 结束须晚于开始
                        </span>
                      ) : null}
                    </span>
                  ) : null}
                </div>
              </div>

              <div
                className={`lt-vcls-track${scrubbing ? ' is-scrubbing' : ''}${
                  resizingSegId ? ' is-resizing' : ''
                }`}
                ref={trackRef}
                onPointerDown={onTrackPointerDownEmpty}
                onPointerMove={(e) => {
                  if (resizeRef.current) onResizeMove(e)
                  else onTrackScrubMove(e)
                }}
                onPointerUp={(e) => {
                  if (resizeRef.current) endResizeSeg(e)
                  else endScrub(e)
                }}
                onPointerCancel={(e) => {
                  if (resizeRef.current) endResizeSeg(e)
                  else endScrub(e)
                }}
                role="slider"
                aria-label="播放进度，拖动可跳转；草稿段可拖两端改时间"
                aria-valuemin={0}
                aria-valuemax={Math.max(0, durationMs)}
                aria-valuenow={currentMs}
                title="点击或拖动跳转；草稿/失败段可拖左右端点改时间"
              >
                <div
                  className="lt-vcls-playhead"
                  style={{
                    left:
                      durationMs > 0
                        ? `${(currentMs / durationMs) * 100}%`
                        : 0,
                  }}
                />
                {marking &&
                durationMs > 0 &&
                currentMs > markStartMs ? (
                  <div
                    className="lt-vcls-seg draft"
                    style={{
                      left: `${(markStartMs / durationMs) * 100}%`,
                      width: `${
                        ((currentMs - markStartMs) / durationMs) * 100
                      }%`,
                      background: (() => {
                        const id = pendingClassIds[0]
                        const cls = id ? classMap.get(id) : undefined
                        const idx = id
                          ? classes.findIndex((c) => c.id === id)
                          : 0
                        return classColorCss(cls, idx >= 0 ? idx : 0)
                      })(),
                    }}
                    onPointerEnter={(e) =>
                      setSegTip({
                        x: e.clientX,
                        y: e.clientY,
                        text: `标注中 · ${pendingLabel} · ${fmtMs(markStartMs)}→${fmtMs(currentMs)}`,
                      })
                    }
                    onPointerMove={(e) =>
                      setSegTip((t) =>
                        t
                          ? { ...t, x: e.clientX, y: e.clientY }
                          : t,
                      )
                    }
                    onPointerLeave={() => setSegTip(null)}
                  >
                    <span className="lt-vcls-seg-label">{pendingLabel}</span>
                  </div>
                ) : marking && durationMs > 0 ? (
                  <div
                    className="lt-vcls-mark-start"
                    style={{
                      left: `${(markStartMs / durationMs) * 100}%`,
                    }}
                    title={`起点 ${fmtMs(markStartMs)}`}
                  />
                ) : null}
                {segments.map((seg) => {
                  if (durationMs <= 0) return null
                  const left = (seg.start_ms / durationMs) * 100
                  const width =
                    ((seg.end_ms - seg.start_ms) / durationMs) * 100
                  const ids = segmentClassIds(seg)
                  const cls = classMap.get(ids[0] ?? '')
                  const idx = classes.findIndex((c) => c.id === ids[0])
                  const color = classColorCss(cls, idx >= 0 ? idx : 0)
                  const segLabel = classNamesLabel(ids, classMap)
                  const selected = seg.id === selectedSegId
                  const canResize =
                    !editLocked &&
                    (seg.status === 'draft' || seg.status === 'failed')
                  const tipText = [
                    segLabel,
                    `${fmtMs(seg.start_ms)}–${fmtMs(seg.end_ms)}`,
                    statusLabel(seg.status),
                    canResize
                      ? '拖左右端点改时间 · 右键列表可增删分类'
                      : '时间不可拖改 · 已入库/入库中',
                  ].join(' · ')
                  return (
                    <div
                      key={seg.id}
                      className={[
                        'lt-vcls-seg',
                        `lt-vcls-seg-${seg.status}`,
                        canResize ? 'lt-vcls-seg-editable' : 'locked',
                        selected ? 'selected' : '',
                        resizingSegId === seg.id ? 'is-resizing' : '',
                      ]
                        .filter(Boolean)
                        .join(' ')}
                      style={{
                        left: `${left}%`,
                        width: `${Math.max(width, 0.4)}%`,
                        ['--lt-vcls-seg-color' as string]: color,
                        background: color,
                      }}
                      onPointerEnter={(e) =>
                        setSegTip({
                          x: e.clientX,
                          y: e.clientY,
                          text: tipText,
                        })
                      }
                      onPointerMove={(e) =>
                        setSegTip({
                          x: e.clientX,
                          y: e.clientY,
                          text: tipText,
                        })
                      }
                      onPointerLeave={() => setSegTip(null)}
                      onPointerDown={(e) => {
                        // 点中段：选中并跳转；改边界用端点
                        if ((e.target as HTMLElement).closest('.lt-vcls-handle'))
                          return
                        e.stopPropagation()
                        setSegTip(null)
                        setSelectedSegId(seg.id)
                        seekTo(seg.start_ms)
                      }}
                    >
                      {canResize ? (
                        <>
                          <button
                            type="button"
                            className="lt-vcls-handle start"
                            aria-label={`拖动调整「${segLabel}」起点`}
                            title="拖动调整起点"
                            onPointerDown={(e) => beginResizeSeg(e, seg, 'start')}
                          />
                          <button
                            type="button"
                            className="lt-vcls-handle end"
                            aria-label={`拖动调整「${segLabel}」终点`}
                            title="拖动调整终点"
                            onPointerDown={(e) => beginResizeSeg(e, seg, 'end')}
                          />
                        </>
                      ) : null}
                      <span className="lt-vcls-seg-label">{segLabel}</span>
                    </div>
                  )
                })}
              </div>
              <p className="lt-vcls-hint">
                {editLocked
                  ? '只读：可浏览时间段'
                  : marking
                    ? '调到起点之后的时刻再点「结束标注」（播/停均可）；点错用「取消开始标注」'
                    : pendingClassIds.length > 0
                      ? `本段「${pendingLabel}」· 可多选 · 调到目标时刻点「开始标注」；草稿段可拖两端改时间`
                      : '请先在右侧点选至少一个类别（可多选）；草稿段可拖两端改时间'}
              </p>
            </>
          )}
        </section>

        <aside className="lt-vcls-side" aria-label="类别与时间段">
          <h3>类别</h3>
          {classes.length === 0 ? (
            <p className="lt-muted" style={{ fontSize: 13 }}>
              数据集未启用类别。请到 YOLO 类别页创建并启用。
            </p>
          ) : (
            <>
              <p className="lt-muted" style={{ fontSize: 12, margin: '0 0 0.4rem' }}>
                {marking
                  ? '标注中：可继续增删本段类别，结束前不会改已保存的段'
                  : '可多选，同一时间段共用这些类；再点一次取消。已建段请右键增删分类'}
              </p>
              <div className="lt-vcls-classes">
                {classes.map((c, i) => {
                  const active = pendingClassIds.includes(c.id)
                  const color = classColorCss(c, i)
                  const tip = active
                    ? `${c.name}（已选 · 再点取消）`
                    : `${c.name}（点击加入本段）`
                  return (
                    <button
                      key={c.id}
                      type="button"
                      className={`lt-btn lt-vcls-class${
                        active ? ' is-active' : ''
                      }`}
                      style={
                        {
                          '--lt-vcls-class-color': color,
                        } as CSSProperties
                      }
                      disabled={editLocked}
                      title={editLocked ? '只读' : tip}
                      aria-pressed={active}
                      onClick={() => onPickClass(c.id)}
                    >
                      <span
                        className="lt-vcls-class-swatch"
                        style={{ background: color }}
                        aria-hidden="true"
                      />
                      <span className="lt-vcls-class-name">{c.name}</span>
                      {active ? (
                        <span className="lt-vcls-class-badge">已选</span>
                      ) : null}
                    </button>
                  )
                })}
              </div>
            </>
          )}

          <h3>入库参数</h3>
          <div className="lt-vcls-params">
            <label title="段内每隔 N 帧取 1 帧；1=逐帧；无数量上限；批量入库时写回各草稿段">
              每隔 N 帧
              <input
                type="number"
                min={1}
                step={1}
                value={frameStride}
                disabled={editLocked}
                onChange={(e) =>
                  setFrameStride(
                    Math.max(1, Math.floor(Number(e.target.value) || DEFAULT_FRAME_STRIDE)),
                  )
                }
              />
            </label>
            <p className="lt-muted" style={{ fontSize: 12, margin: 0 }}>
              1 = 段内每一帧都抽；例如 5 = 每 5 帧抽 1 张。无上限。
            </p>
            {draftOrFailedCount > 0 ? (
              <p className="lt-muted" style={{ fontSize: 12, margin: 0 }}>
                {sampleEstimate?.estimable &&
                sampleEstimate.estimated_total != null ? (
                  <>
                    待入库 {draftOrFailedCount} 段 · 预估约{' '}
                    <strong>
                      {sampleEstimate.estimated_total.toLocaleString()}
                    </strong>{' '}
                    张（按当前 N={frameStride} 粗算）
                  </>
                ) : (
                  <>
                    待入库 {draftOrFailedCount} 段 · 暂无帧数预估（缺视频
                    fps 等元数据）
                  </>
                )}
              </p>
            ) : (
              <p className="lt-muted" style={{ fontSize: 12, margin: 0 }}>
                暂无草稿/失败段可入库
              </p>
            )}
            {!editLocked ? (
              <button
                type="button"
                className="lt-btn lt-btn-primary"
                style={{ width: '100%', marginTop: '0.35rem' }}
                disabled={
                  draftOrFailedCount <= 0 || is('sample-drafts') || !video
                }
                title={
                  draftOrFailedCount <= 0
                    ? '没有可入库的草稿或失败段'
                    : '将该视频下全部草稿/失败段入队抽帧并写入数据集'
                }
                onClick={() => void sampleAllDrafts()}
              >
                {is('sample-drafts')
                  ? '入队中…'
                  : `确认入库：全部草稿${
                      draftOrFailedCount > 0 ? `（${draftOrFailedCount}）` : ''
                    }`}
              </button>
            ) : null}
          </div>

          <h3>时间段</h3>
          {segments.length === 0 ? (
            <p className="lt-muted" style={{ fontSize: 13 }}>
              尚无时间段。选好一个或多个类别后，点「开始标注」再点「结束标注」。
            </p>
          ) : (
            <ul className="lt-vcls-seg-list">
              {segments.map((seg) => {
                const ids = segmentClassIds(seg)
                const cls = classMap.get(ids[0] ?? '')
                const idx = classes.findIndex((c) => c.id === ids[0])
                const segLabel = classNamesLabel(ids, classMap)
                const selected = seg.id === selectedSegId
                const canEdit =
                  !editLocked &&
                  (seg.status === 'draft' || seg.status === 'failed')
                const samplingPending = is(`sample:${seg.id}`)
                return (
                  <li
                    key={seg.id}
                    className={
                      selected
                        ? 'lt-vcls-seg-row selected'
                        : 'lt-vcls-seg-row'
                    }
                    onContextMenu={(e) => {
                      e.preventDefault()
                      setSelectedSegId(seg.id)
                      if (!canEdit) {
                        appToast.info('已入库或入库中的段不能增删分类')
                        return
                      }
                      setSegMenu({
                        x: e.clientX,
                        y: e.clientY,
                        segId: seg.id,
                      })
                    }}
                  >
                    <button
                      type="button"
                      className="lt-vcls-seg-row-main"
                      title={[
                        segLabel,
                        `${fmtMs(seg.start_ms)}–${fmtMs(seg.end_ms)}`,
                        statusLabel(seg.status),
                        canEdit
                          ? '右键可增删分类'
                          : '已入库或入库中，不可增删分类',
                      ].join(' · ')}
                      onClick={() => {
                        setSelectedSegId(seg.id)
                        seekTo(seg.start_ms)
                      }}
                    >
                      <span
                        className="lt-vcls-swatch"
                        style={{
                          background: classColorCss(cls, idx >= 0 ? idx : 0),
                        }}
                      />
                      <span>
                        <strong>{segLabel}</strong>
                        <span className="mono">
                          {' '}
                          {fmtMs(seg.start_ms)}–{fmtMs(seg.end_ms)}
                        </span>
                        <br />
                        <span
                          className={`lt-vcls-status lt-vcls-status-${seg.status}`}
                        >
                          {statusLabel(seg.status)}
                          {seg.status === 'ready' &&
                          seg.stats?.sampled_count != null
                            ? ` · ${String(seg.stats.sampled_count)} 帧`
                            : ''}
                          {seg.status === 'failed' && seg.error_message
                            ? ` · ${seg.error_message}`
                            : ''}
                        </span>
                        {canEdit ? (
                          <span className="lt-muted">
                            {' '}
                            · 右键增删分类
                          </span>
                        ) : null}
                      </span>
                    </button>
                    <div className="lt-vcls-seg-actions">
                      {canEdit ? (
                        <button
                          type="button"
                          className="lt-btn lt-btn-primary"
                          disabled={samplingPending || is(`delete:${seg.id}`)}
                          onClick={() => void sampleSegment(seg.id)}
                        >
                          {samplingPending || seg.status === 'sampling'
                            ? '入库中…'
                            : '确认入库本段'}
                        </button>
                      ) : null}
                      {canEdit ? (
                        <button
                          type="button"
                          className="lt-btn"
                          disabled={is(`delete:${seg.id}`) || samplingPending}
                          onClick={() => void deleteSegment(seg.id)}
                        >
                          {is(`delete:${seg.id}`) ? '删除中…' : '删除'}
                        </button>
                      ) : null}
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </aside>
      </div>
      {segTip ? (
        <div
          className="lt-vcls-seg-tip"
          style={{ left: segTip.x + 12, top: segTip.y + 14 }}
          role="tooltip"
        >
          {segTip.text}
        </div>
      ) : null}
      {segMenu ? (
        <div
          className="lt-context-menu"
          style={{ left: segMenu.x, top: segMenu.y }}
          onContextMenu={(e) => e.preventDefault()}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="lt-context-menu-label">增删分类</div>
          {classes.map((c, i) => {
            const menuSeg = segments.find((s) => s.id === segMenu.segId)
            const ids = menuSeg ? segmentClassIds(menuSeg) : []
            const current = ids.includes(c.id)
            const color = classColorCss(c, i)
            return (
              <button
                key={c.id}
                type="button"
                className="lt-vcls-menu-class"
                disabled={is(`patch:${segMenu.segId}`)}
                title={
                  current
                    ? ids.length <= 1
                      ? `${c.name}（至少保留一个类别）`
                      : `从本段去掉「${c.name}」`
                    : `把「${c.name}」加到本段`
                }
                onClick={() => {
                  if (!menuSeg) return
                  const next = current
                    ? ids.filter((id) => id !== c.id)
                    : [...ids, c.id]
                  if (next.length === 0) {
                    appToast.error('至少保留一个类别')
                    return
                  }
                  void patchSegment(menuSeg.id, { class_ids: next })
                }}
              >
                <span
                  className="lt-vcls-class-swatch"
                  style={{ background: color }}
                  aria-hidden="true"
                />
                {current ? `✓ ${c.name}` : c.name}
              </button>
            )
          })}
        </div>
      ) : null}
    </div>
  )
}

export function VideoClassifyPage() {
  return (
    <RequireProject>
      <VideoClassifyInner />
    </RequireProject>
  )
}
