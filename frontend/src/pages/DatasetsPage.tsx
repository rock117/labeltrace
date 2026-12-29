import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import type { BrowseRootState } from '../layout/AppShell'
import { api } from '../lib/api'
import type {
  Asset,
  AssetsPage,
  Dataset,
  DatasetAsset,
  DatasetAssetsPage,
  DatasetClassCount,
  DatasetClassesPutResult,
  DatasetMemberStatusCounts,
  Library,
  MemberSource,
  ProjectClass,
  ProjectExtractJob,
  ProjectExtractJobsPage,
  ProjectMember,
} from '../lib/types'
import { extractJobDisplayName } from '../lib/extractJobDisplayName'

const EMPTY_STATUS_COUNTS: DatasetMemberStatusCounts = {
  all: 0,
  none: 0,
  draft: 0,
  in_review: 0,
  ready: 0,
  submitted: 0,
  ready_empty: 0,
  has_assist_suggestion: 0,
  has_assist_shapes: 0,
}
import { ListPager } from '../components/ListPager'

const LIBRARY_IMAGE_PAGE_SIZE = 60
const MEMBER_PAGE_SIZE = 60
const EXTRACT_JOB_PAGE_SIZE = 40
const CLASS_PAGE_SIZE = 40
const CLASS_COUNT_CHIP_CAP = 10

function formatTimeMs(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000))
  const h = Math.floor(totalSec / 3600)
  const m = Math.floor((totalSec % 3600) / 60)
  const s = totalSec % 60
  if (h > 0) {
    return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }
  return `${m}:${String(s).padStart(2, '0')}`
}

/** 时间秒 → 帧号（闭区间边界）；与后端 Asset.frame_index / fps 约定一致。 */
function timeSecToFrameIndex(
  sec: number,
  fps: number,
  edge: 'min' | 'max',
): number {
  if (!(fps > 0) || !Number.isFinite(sec)) return 0
  const raw = sec * fps
  return edge === 'min' ? Math.ceil(raw - 1e-9) : Math.floor(raw + 1e-9)
}

type DatasetDetailTab = 'overview' | 'members' | 'add'

const DATASET_DETAIL_TABS: { id: DatasetDetailTab; label: string }[] = [
  { id: 'overview', label: '概览' },
  { id: 'members', label: '图片' },
  { id: 'add', label: '加入图片' },
]

import { ANNOTATION_TYPE_OPTIONS } from '../lib/annotationShapes'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { logError } from '../lib/log'
import { AuthImage } from '../components/AuthImage'
import { AuthVideoThumb } from '../components/AuthVideoThumb'
import { DatasetMemberThumb } from '../components/DatasetMemberThumb'
import { DatasetMemberDetailModal } from '../components/DatasetMemberDetailModal'
import { DatasetTagChips, DatasetTagFilter, DatasetTags } from '../components/DatasetTags'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { Modal } from '../components/Modal'
import { AssistBatchModal } from '../components/AssistBatchModal'
import type { AssistBatchMemberFilter } from '../lib/assistApi'
import { RequireProject } from '../components/RequireProject'
import { ServerIngestPanel } from '../components/ServerIngestPanel'
import { ServerSourceRoots } from '../components/ServerSourceRoots'
import { appConfirm, appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import { setStoredDataset } from '../lib/workspaceStorage'

async function listAllLibraries(projectId: string): Promise<Library[]> {
  const out: Library[] = []
  const walk = async (parentId: string | null) => {
    const q = parentId ? `?parent_id=${parentId}` : ''
    const kids = await api<Library[]>(`/v1/projects/${projectId}/libraries${q}`)
    for (const lib of kids) {
      out.push(lib)
      await walk(lib.id)
    }
  }
  await walk(null)
  return out
}

function formatCreatedAt(iso: string | null | undefined) {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function DatasetsInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const me = useAppStore((s) => s.user)
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const datasetParam = params.get('dataset')
  const assetParam = params.get('asset')
  const tagQuery = new URLSearchParams(params.getAll('tag').map((id) => ['tag_ids', id])).toString()
  const [memberMenu, setMemberMenu] = useState<{
    x: number
    y: number
    member: DatasetAsset
  } | null>(null)
  /** 只读详情抽屉当前成员；URL ?asset= 为真相 */
  const [detailMember, setDetailMember] = useState<DatasetAsset | null>(null)
  const [datasets, setDatasets] = useState<Dataset[] | null>(null)
  const [listError, setListError] = useState('')
  const [listRetry, setListRetry] = useState(0)
  const [libraries, setLibraries] = useState<Library[]>([])
  const [libraryId, setLibraryId] = useState('')
  const [libraryImages, setLibraryImages] = useState<Asset[]>([])
  const [libraryImageTotal, setLibraryImageTotal] = useState(0)
  const [libraryImagePage, setLibraryImagePage] = useState(0)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [extractJobs, setExtractJobs] = useState<ProjectExtractJob[]>([])
  const [extractJobsTotal, setExtractJobsTotal] = useState(0)
  const [extractJobsPage, setExtractJobsPage] = useState(0)
  const [pickedJobs, setPickedJobs] = useState<Set<string>>(new Set())
  const [pickedMembers, setPickedMembers] = useState<Set<string>>(new Set())
  const [activeId, setActiveId] = useState<string | null>(null)
  const [active, setActive] = useState<Dataset | null>(null)
  const [members, setMembers] = useState<DatasetAsset[]>([])
  const [membersTotal, setMembersTotal] = useState(0)
  const [membersPage, setMembersPage] = useState(0)
  const [statusCounts, setStatusCounts] =
    useState<DatasetMemberStatusCounts>(EMPTY_STATUS_COUNTS)
  const [classCounts, setClassCounts] = useState<DatasetClassCount[]>([])
  const [classCountsExpanded, setClassCountsExpanded] = useState(false)
  const [sources, setSources] = useState<MemberSource[]>([])
  const [ingestRoots, setIngestRoots] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const { is, run } = useActionPending()
  const [importOpen, setImportOpen] = useState(false)
  const [importView, setImportView] = useState<
    'choose' | 'server' | 'zip' | 'ndjson'
  >('choose')
  const [importName, setImportName] = useState('')
  /** 导入目标：新建 | 当前数据集（可非空，追加成员） */
  const [importTarget, setImportTarget] = useState<'new' | 'current'>('new')
  /** 空=未选；zip 导入必选，避免默认 detect 误解析其它任务类型 */
  const [importProfile, setImportProfile] = useState<
    '' | 'detect' | 'segment' | 'obb' | 'pose' | 'classify'
  >('')
  const importProfileLabel: Record<
    Exclude<typeof importProfile, ''>,
    string
  > = {
    detect: '检测框',
    segment: '多边形分割',
    obb: '旋转框',
    pose: '关键点',
    classify: '整图分类',
  }
  const [projectClasses, setProjectClasses] = useState<ProjectClass[]>([])
  const [enabledIds, setEnabledIds] = useState<string[]>([])
  const [classPage, setClassPage] = useState(0)
  const [classSearch, setClassSearch] = useState('')
  const [enabledTypes, setEnabledTypes] = useState<string[]>(['rect'])
  const [projectMembers, setProjectMembers] = useState<ProjectMember[]>([])
  const [assignTo, setAssignTo] = useState('')
  /** 数据集详情内二级导航；默认图片（日常高频） */
  const [detailTab, setDetailTab] = useState<DatasetDetailTab>('members')
  /** 图片页筛选：来源 / 分配人 / 状态 / AI（空=全部） */
  const [filterSource, setFilterSource] = useState('')
  const [filterAssignee, setFilterAssignee] = useState('')
  const [filterAnnStatus, setFilterAnnStatus] = useState('all')
  const [filterAssist, setFilterAssist] = useState('all')
  /** 按标注 classId 筛选；空=全部类别 */
  const [filterClassId, setFilterClassId] = useState('')
  /**
   * 选中某次抽帧后来源时间窗（秒）；空=不限。
   * 有 fps 时换算 frame_index；无 fps 时按帧号解释。
   */
  const [filterExtractStart, setFilterExtractStart] = useState('')
  const [filterExtractEnd, setFilterExtractEnd] = useState('')
  const [batchOpen, setBatchOpen] = useState(false)

  const isOwner = projectMembers.some(
    (m) => m.user_id === me?.id && m.roles.includes('owner'),
  )
  const canWrite = projectMembers.some(
    (m) =>
      m.user_id === me?.id &&
      m.roles.some((r) => r === 'owner' || r === 'annotator'),
  )
  const writableMembers = projectMembers.filter((m) =>
    m.roles.some((r) => r === 'owner' || r === 'annotator'),
  )

  const extractJobsPageCount = Math.max(
    1,
    Math.ceil(extractJobsTotal / EXTRACT_JOB_PAGE_SIZE),
  )

  const loadExtractJobs = useCallback(
    async (datasetId: string | null, pageIndex = 0, clearPicks = true) => {
      const qs = new URLSearchParams()
      qs.set('status', 'succeeded')
      if (datasetId) qs.set('dataset_id', datasetId)
      qs.set('limit', String(EXTRACT_JOB_PAGE_SIZE))
      qs.set('offset', String(pageIndex * EXTRACT_JOB_PAGE_SIZE))
      const page = await api<ProjectExtractJobsPage>(
        `/v1/projects/${projectId}/extract-jobs?${qs}`,
      )
      setExtractJobs(page.items)
      setExtractJobsTotal(page.total)
      setExtractJobsPage(pageIndex)
      if (clearPicks) setPickedJobs(new Set())
    },
    [projectId],
  )

  const goExtractJobsPage = (pageIndex: number) => {
    if (!active) return
    void run('extract-jobs', async () => {
      try {
        await loadExtractJobs(active.id, pageIndex, false)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const buildMembersQuery = useCallback(
    (
      pageIndex: number,
      source = filterSource,
      assignee = filterAssignee,
      annStatus = filterAnnStatus,
      assist = filterAssist,
      classId = filterClassId,
      extractStart = filterExtractStart,
      extractEnd = filterExtractEnd,
      sourceMeta: MemberSource[] = sources,
    ) => {
      const qs = new URLSearchParams()
      qs.set('limit', String(MEMBER_PAGE_SIZE))
      qs.set('offset', String(pageIndex * MEMBER_PAGE_SIZE))
      if (assignee) qs.set('assignee', assignee)
      if (annStatus && annStatus !== 'all') qs.set('ann_status', annStatus)
      if (assist && assist !== 'all') qs.set('assist', assist)
      if (classId) qs.set('class_id', classId)
      if (source.startsWith('extract:')) {
        const jobId = source.slice('extract:'.length)
        qs.set('source_kind', 'extract')
        qs.set('extract_job_id', jobId)
        const meta = sourceMeta.find(
          (s) => s.kind === 'extract' && s.extractJobId === jobId,
        )
        const fps = meta?.kind === 'extract' && meta.videoFps && meta.videoFps > 0
          ? meta.videoFps : null
        const startRaw = extractStart.trim()
        const endRaw = extractEnd.trim()
        const startN = startRaw === '' ? null : Number(startRaw)
        const endN = endRaw === '' ? null : Number(endRaw)
        if (startN != null && Number.isFinite(startN) && startN >= 0) {
          qs.set(
            'frame_index_min',
            String(
              fps != null
                ? timeSecToFrameIndex(startN, fps, 'min')
                : Math.floor(startN),
            ),
          )
        }
        if (endN != null && Number.isFinite(endN) && endN >= 0) {
          qs.set(
            'frame_index_max',
            String(
              fps != null
                ? timeSecToFrameIndex(endN, fps, 'max')
                : Math.floor(endN),
            ),
          )
        }
      } else if (source.startsWith('import:')) {
        qs.set('source_kind', 'import')
        const iid = source.slice('import:'.length)
        if (iid) qs.set('import_id', iid)
      } else if (
        source === 'upload' ||
        source === 'ingest' ||
        source === 'import' ||
        source === 'extract'
      ) {
        qs.set('source_kind', source)
      }
      return qs
    },
    [
      filterAnnStatus,
      filterAssist,
      filterAssignee,
      filterClassId,
      filterExtractEnd,
      filterExtractStart,
      filterSource,
      sources,
    ],
  )

  /** 批量自动标注「当前筛选」：与图片列表同一套参数。 */
  const batchMemberFilter = useMemo((): AssistBatchMemberFilter => {
    const qs = buildMembersQuery(0)
    const out: AssistBatchMemberFilter = {}
    const assignee = qs.get('assignee')
    if (assignee) out.assignee = assignee
    const annStatus = qs.get('ann_status')
    if (annStatus) out.annStatus = annStatus
    const assist = qs.get('assist')
    if (assist) out.assist = assist
    const classId = qs.get('class_id')
    if (classId) out.classId = classId
    const sourceKind = qs.get('source_kind')
    if (sourceKind) out.sourceKind = sourceKind
    const extractJobId = qs.get('extract_job_id')
    if (extractJobId) out.extractJobId = extractJobId
    const importId = qs.get('import_id')
    if (importId) out.importId = importId
    const fmin = qs.get('frame_index_min')
    if (fmin != null && fmin !== '') out.frameIndexMin = Number(fmin)
    const fmax = qs.get('frame_index_max')
    if (fmax != null && fmax !== '') out.frameIndexMax = Number(fmax)
    return out
  }, [buildMembersQuery])

  const batchMemberFilterSummary = useMemo(() => {
    const parts: string[] = []
    if (filterAnnStatus && filterAnnStatus !== 'all') {
      const labels: Record<string, string> = {
        none: '未标注',
        todo_annotate: '未处理',
        in_review: '待审',
        rejected: '驳回待改',
        ready: '就绪',
        ready_empty: '无目标',
      }
      parts.push(`状态=${labels[filterAnnStatus] || filterAnnStatus}`)
    }
    if (filterAssist === 'suggestion') parts.push('有自动标注')
    if (filterAssist === 'shapes') parts.push('含自动标注')
    if (filterAssignee === 'unassigned') parts.push('未分配')
    else if (filterAssignee) {
      const u =
        writableMembers.find((w) => w.user_id === filterAssignee)?.username ||
        filterAssignee
      parts.push(`分配人=${u}`)
    }
    if (filterClassId) {
      const c = projectClasses.find((x) => x.id === filterClassId)
      parts.push(`类别=${c?.name || filterClassId}`)
    }
    if (filterSource.startsWith('extract:')) {
      const jobId = filterSource.slice('extract:'.length)
      const meta = sources.find(
        (s) => s.kind === 'extract' && s.extractJobId === jobId,
      )
      const extractLabel =
        meta && meta.kind === 'extract'
          ? meta.videoName || jobId.slice(0, 8)
          : jobId.slice(0, 8)
      parts.push(`抽帧=${extractLabel}`)
      if (filterExtractStart.trim() || filterExtractEnd.trim()) {
        const unit =
          meta && meta.kind === 'extract' && meta.videoFps && meta.videoFps > 0
            ? '秒'
            : '帧'
        parts.push(
          `范围 ${filterExtractStart.trim() || '…'}–${filterExtractEnd.trim() || '…'}${unit}`,
        )
      }
    } else if (filterSource.startsWith('import:')) {
      parts.push('来源=导入')
    } else if (filterSource) {
      parts.push(`来源=${filterSource}`)
    }
    if (parts.length === 0) {
      return `当前列表条件（共约 ${membersTotal} 张，未额外筛选）`
    }
    return `${parts.join(' · ')}（约 ${membersTotal} 张）`
  }, [
    filterAnnStatus,
    filterAssist,
    filterAssignee,
    filterClassId,
    filterExtractEnd,
    filterExtractStart,
    filterSource,
    membersTotal,
    projectClasses,
    sources,
    writableMembers,
  ])

  const loadMembersPage = useCallback(
    async (
      datasetId: string,
      pageIndex: number,
      overrides?: {
        source?: string
        assignee?: string
        annStatus?: string
        assist?: string
        classId?: string
        extractStart?: string
        extractEnd?: string
      },
    ) => {
      const qs = buildMembersQuery(
        pageIndex,
        overrides?.source ?? filterSource,
        overrides?.assignee ?? filterAssignee,
        overrides?.annStatus ?? filterAnnStatus,
        overrides?.assist ?? filterAssist,
        overrides?.classId ?? filterClassId,
        overrides?.extractStart ?? filterExtractStart,
        overrides?.extractEnd ?? filterExtractEnd,
      )
      const page = await api<DatasetAssetsPage>(
        `/v1/datasets/${datasetId}/assets?${qs}`,
      )
      setMembers(page.items)
      setMembersTotal(page.total)
      setMembersPage(pageIndex)
      setStatusCounts(page.status_counts ?? EMPTY_STATUS_COUNTS)
      setClassCounts(page.class_counts ?? [])
      return page
    },
    [
      buildMembersQuery,
      filterAnnStatus,
      filterAssist,
      filterAssignee,
      filterClassId,
      filterExtractEnd,
      filterExtractStart,
      filterSource,
    ],
  )

  const clearDatasetDetail = useCallback(() => {
    setActiveId(null)
    setActive(null)
    setDetailTab('members')
    setFilterSource('')
    setFilterAssignee('')
    setFilterAnnStatus('all')
    setFilterAssist('all')
    setFilterClassId('')
    setFilterExtractStart('')
    setFilterExtractEnd('')
    setDetailMember(null)
    setMembers([])
    setMembersTotal(0)
    setMembersPage(0)
    setStatusCounts(EMPTY_STATUS_COUNTS)
    setClassCounts([])
    setClassCountsExpanded(false)
    setSources([])
    setIngestRoots([])
    setExtractJobs([])
    setExtractJobsTotal(0)
    setExtractJobsPage(0)
    setPickedJobs(new Set())
    setPickedMembers(new Set())
    setEnabledIds([])
    setClassPage(0)
    setClassSearch('')
  }, [])

  const setDatasetParam = useCallback((id: string | null) => {
    setParams((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('asset')
      if (id) next.set('dataset', id)
      else next.delete('dataset')
      return next
    }, { replace: true })
  }, [setParams])

  const selectDataset = useCallback(
    async (
      id: string,
      opts?: { isCancelled?: () => boolean },
    ) => {
      // 标签筛选只约束列表。深链按详情接口校验归属，摘掉筛选标签也能留在详情。
      const ds = await api<Dataset>(`/v1/datasets/${encodeURIComponent(id)}`)
      if (opts?.isCancelled?.()) return []
      if (ds.project_id !== projectId) {
        throw new Error('该数据集不属于当前项目，已清空选择')
      }
      const [src, ingestRoots] = await Promise.all([
        api<MemberSource[]>(`/v1/datasets/${id}/member-sources`),
        api<{ roots: string[] }>(`/v1/datasets/${id}/ingest-roots`).then(
          (r) => r.roots || [],
          (e) => {
            // 源目录辅助信息失败不阻塞数据集主流程；api() 已记日志
            appToast.error(formatError(e))
            return [] as string[]
          },
        ),
      ])
      if (opts?.isCancelled?.()) return []
      setActiveId(id)
      setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
      setActive(ds)
      setDetailTab('members')
      setFilterSource('')
      setFilterAssignee('')
      setFilterAnnStatus('all')
      setFilterAssist('all')
      setEnabledIds(ds.classes.map((c) => c.id))
      setClassPage(0)
      setClassSearch('')
      setEnabledTypes(ds.enabled_annotation_types?.length
        ? [...ds.enabled_annotation_types]
        : ['rect'])
      setSources(src)
      setIngestRoots(ingestRoots)
      setPickedMembers(new Set())
      const memPage = await loadMembersPage(id, 0, {
        source: '',
        assignee: '',
        annStatus: 'all',
        assist: 'all',
      })
      await loadExtractJobs(id)
      return memPage.items
    },
    [loadExtractJobs, loadMembersPage, projectId],
  )

  const goMembersPage = (pageIndex: number) => {
    if (!active) return
    void run('members', async () => {
      try {
        await loadMembersPage(active.id, pageIndex)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const applyMemberFilters = (next: {
    source?: string
    assignee?: string
    annStatus?: string
    assist?: string
    classId?: string
    extractStart?: string
    extractEnd?: string
  }) => {
    const prevSource = filterSource
    const source = next.source ?? filterSource
    const assignee = next.assignee ?? filterAssignee
    const annStatus = next.annStatus ?? filterAnnStatus
    const assist = next.assist ?? filterAssist
    const classId = next.classId ?? filterClassId
    const sourceChanged =
      next.source !== undefined && next.source !== prevSource
    const extractStart = sourceChanged
      ? (next.extractStart ?? '')
      : (next.extractStart ?? filterExtractStart)
    const extractEnd = sourceChanged
      ? (next.extractEnd ?? '')
      : (next.extractEnd ?? filterExtractEnd)
    if (next.source !== undefined) setFilterSource(next.source)
    if (next.assignee !== undefined) setFilterAssignee(next.assignee)
    if (next.annStatus !== undefined) setFilterAnnStatus(next.annStatus)
    if (next.assist !== undefined) setFilterAssist(next.assist)
    if (next.classId !== undefined) setFilterClassId(next.classId)
    if (sourceChanged || next.extractStart !== undefined) {
      setFilterExtractStart(extractStart)
    }
    if (sourceChanged || next.extractEnd !== undefined) {
      setFilterExtractEnd(extractEnd)
    }
    if (!active) return
    setPickedMembers(new Set())
    void run('members', async () => {
      try {
        await loadMembersPage(active.id, 0, {
          source,
          assignee,
          annStatus,
          assist,
          classId,
          extractStart,
          extractEnd,
        })
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const jumpToMembersFilter = (next: {
    annStatus?: string
    assist?: string
  }) => {
    setDetailTab('members')
    applyMemberFilters({
      source: '',
      assignee: '',
      annStatus: next.annStatus ?? 'all',
      assist: next.assist ?? 'all',
      classId: '',
      extractStart: '',
      extractEnd: '',
    })
  }

  const selectedExtractSource =
    filterSource.startsWith('extract:')
      ? sources.find(
          (s) =>
            s.kind === 'extract' &&
            s.extractJobId === filterSource.slice('extract:'.length),
        )
      : undefined
  const extractFilterUsesTime = Boolean(
    selectedExtractSource &&
      selectedExtractSource.kind === 'extract' &&
      selectedExtractSource.videoFps &&
      selectedExtractSource.videoFps > 0,
  )

  const hasMemberFilters =
    Boolean(filterSource) ||
    Boolean(filterAssignee) ||
    filterAnnStatus !== 'all' ||
    filterAssist !== 'all' ||
    Boolean(filterClassId) ||
    Boolean(filterExtractStart.trim()) ||
    Boolean(filterExtractEnd.trim())

  const reviewOn = (active?.review_mode ?? 'off') === 'on'

  const membersPageCount = Math.max(
    1,
    Math.ceil(membersTotal / MEMBER_PAGE_SIZE),
  )
  const classSearchQ = classSearch.trim().toLowerCase()
  const filteredProjectClasses = classSearchQ
    ? projectClasses.filter((c) => c.name.toLowerCase().includes(classSearchQ))
    : projectClasses
  const classPageCount = Math.max(
    1,
    Math.ceil(filteredProjectClasses.length / CLASS_PAGE_SIZE),
  )
  const classPageSafe = Math.min(classPage, classPageCount - 1)
  const classPageItems = filteredProjectClasses.slice(
    classPageSafe * CLASS_PAGE_SIZE,
    classPageSafe * CLASS_PAGE_SIZE + CLASS_PAGE_SIZE,
  )
  const enabledSet = new Set(enabledIds)
  const filteredEnabledCount = filteredProjectClasses.reduce(
    (n, c) => n + (enabledSet.has(c.id) ? 1 : 0),
    0,
  )
  const allFilteredEnabled =
    filteredProjectClasses.length > 0 &&
    filteredEnabledCount === filteredProjectClasses.length
  const someFilteredEnabled =
    filteredEnabledCount > 0 && !allFilteredEnabled
  const classSelectAllRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const el = classSelectAllRef.current
    if (el) el.indeterminate = someFilteredEnabled
  }, [someFilteredEnabled])

  const saveEnabledClasses = async (classIds: string[]) => {
    if (!active) return
    const prev = enabledIds
    setEnabledIds(classIds)
    await run('classes', async () => {
      try {
        const ds = await api<DatasetClassesPutResult>(
          `/v1/datasets/${active.id}/classes`,
          {
            method: 'PUT',
            body: JSON.stringify({ classIds }),
          },
        )
        setActive(ds)
        setEnabledIds(ds.classes.map((c) => c.id))
        const skippedNames =
          ds.skipped_disable_names ?? ds.skippedDisableNames ?? []
        if (skippedNames.length > 0) {
          const preview = skippedNames.slice(0, 8).join('、')
          const more =
            skippedNames.length > 8
              ? ` 等 ${skippedNames.length} 个`
              : ''
          appToast.error(
            `以下类别仍被本集标注引用，未取消：${preview}${more}`,
          )
        }
      } catch (e) {
        setEnabledIds(prev)
        appToast.error(formatError(e))
      }
    })
  }

  const saveEnabledTypes = async (types: string[]) => {
    if (!active) return
    if (types.length === 0) {
      appToast.error('至少启用一种标注类型')
      return
    }
    const prev = enabledTypes
    setEnabledTypes(types)
    await run('ann-types', async () => {
      try {
        const ds = await api<Dataset>(
          `/v1/datasets/${active.id}/annotation-types`,
          {
            method: 'PUT',
            body: JSON.stringify({ enabledAnnotationTypes: types }),
          },
        )
        setActive(ds)
        setEnabledTypes(
          ds.enabled_annotation_types?.length
            ? [...ds.enabled_annotation_types]
            : ['rect'],
        )
      } catch (e) {
        setEnabledTypes(prev)
        appToast.error(formatError(e))
      }
    })
  }

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const [libraryList, vocabulary, roster] = await Promise.all([
        listAllLibraries(projectId),
        api<ProjectClass[]>(`/v1/projects/${projectId}/classes`),
        api<ProjectMember[]>(`/v1/projects/${projectId}/members`),
      ])
      setProjectClasses(vocabulary)
      setProjectMembers(roster)
      setLibraries(libraryList)
      const firstLibrary = libraryList[0]?.id || ''
      setLibraryId((prev) =>
        prev && libraryList.some((lib) => lib.id === prev) ? prev : firstLibrary,
      )
      // 先回到列表态；loading 结束后由 URL ?dataset= effect 再打开详情
      clearDatasetDetail()
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }, [clearDatasetDetail, projectId])

  const leaveDataset = useCallback(() => {
    clearDatasetDetail()
    setDatasetParam(null)
  }, [clearDatasetDetail, setDatasetParam])

  const openDataset = setDatasetParam

  useEffect(() => {
    setDatasets(null)
    setListError('')
    if (datasetParam || loading) return
    const controller = new AbortController()
    const query = tagQuery ? `?${tagQuery}` : ''
    api<Dataset[]>(`/v1/projects/${projectId}/datasets${query}`, { signal: controller.signal })
      .then(setDatasets)
      .catch((err) => {
        if (controller.signal.aborted) return
        logError('dataset_list_failed', err, { projectId, tagQuery })
        setListError(formatError(err))
      })
    return () => controller.abort()
  }, [projectId, datasetParam, tagQuery, loading, listRetry])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 仅随项目切换重载列表
  }, [projectId])

  /** URL ?dataset= 为详情真相：点进/返回/粘贴链接均走这里 */
  useEffect(() => {
    if (loading) return
    if (!datasetParam) {
      if (activeId) clearDatasetDetail()
      return
    }
    if (activeId === datasetParam && active) return
    clearDatasetDetail()
    let cancelled = false
    void (async () => {
      try {
        await selectDataset(datasetParam, {
          isCancelled: () => cancelled,
        })
      } catch (e) {
        if (cancelled) return
        logError('dataset_detail_failed', e, { projectId, datasetParam })
        setStoredDataset(null, { projectId })
        leaveDataset()
        appToast.error(formatError(e))
      }
    })()
    return () => {
      cancelled = true
    }
    // active/activeId 由本 effect 写入，不列入 deps，避免重复拉取
    // eslint-disable-next-line react-hooks/exhaustive-deps -- URL + 列表就绪驱动
  }, [datasetParam, loading, projectId])

  const lastBrowseRootRef = useRef<number | null>(null)
  useEffect(() => {
    const st = location.state as BrowseRootState | null
    const token = st?.browseRoot
    if (token == null || token === lastBrowseRootRef.current) return
    lastBrowseRootRef.current = token
    leaveDataset()
  }, [location.state, leaveDataset])

  const openImportModal = () => {
    setImportView('choose')
    setImportProfile('')
    setImportTarget(activeId ? 'current' : 'new')
    setImportOpen(true)
  }

  const closeImportModal = () => {
    setImportOpen(false)
    setImportView('choose')
    setImportProfile('')
    setImportTarget('new')
  }

  const create = async () => {
    const next = await appPrompt({
      title: '创建数据集',
      label: '数据集名称',
      confirmLabel: '创建',
    })
    if (next == null) return
    const trimmed = next.trim()
    if (!trimmed) return
    await run('create', async () => {
      try {
        const ds = await api<Dataset>(`/v1/projects/${projectId}/datasets`, {
          method: 'POST',
          body: JSON.stringify({
            name: trimmed,
            enabledAnnotationTypes: ['rect'],
          }),
        })
        openDataset(ds.id)
        appToast.success(`已创建数据集 ${ds.name}`)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const pollImport = async (
    file: File,
    dsName: string,
    fd: FormData,
    label: string,
  ) => {
    appToast.info(`正在导入 ${file.name}（${label}）…`, {
      id: 'import',
      duration: 0,
    })
    await run('import', async () => {
      try {
        const imp = await api<{
          id: string
          dataset_id: string | null
          status: string
          error_message: string | null
          stats: Record<string, unknown>
        }>(`/v1/projects/${projectId}/dataset-imports`, {
          method: 'POST',
          body: fd,
        })
        let row = imp
        for (let i = 0; i < 180; i++) {
          row = await api<typeof imp>(`/v1/dataset-imports/${imp.id}`)
          if (row.status === 'succeeded' || row.status === 'failed') break
          appToast.info(`导入进行中（${label}）… ${row.status}`, {
            id: 'import',
            duration: 0,
          })
          await new Promise((r) => setTimeout(r, 500))
        }
        if (row.status !== 'succeeded') {
          throw new Error(row.error_message || '导入失败或超时')
        }
        const n = (row.stats?.images as number | undefined) ?? null
        const reused = (row.stats?.reused as number | undefined) ?? 0
        const task = (row.stats?.profile as string | undefined) || label
        setImportName('')
        closeImportModal()
        await reload()
        if (row.dataset_id) openDataset(row.dataset_id)
        appToast.success(
          `导入完成（${task}）` +
            `${n != null ? `：${n} 张` : ''}` +
            (reused ? `（复用 ${reused}）` : '') +
            ` · 数据集 ${dsName}`,
          { id: 'import' },
        )
      } catch (e) {
        appToast.error(formatError(e), { id: 'import' })
      }
    })
  }

  const buildImportForm = async (
    file: File,
    opts: { needProfile: boolean },
  ): Promise<{ fd: FormData; labelName: string } | null> => {
    const fd = new FormData()
    fd.append('file', file)
    if (opts.needProfile) {
      if (!importProfile) {
        appToast.error('请先选择任务类型')
        return null
      }
      fd.append('profile', importProfile)
    }
    if (importTarget === 'current') {
      if (!activeId) {
        appToast.error('请先打开一个数据集，或改为新建')
        return null
      }
      const memberN = membersTotal
      if (memberN > 0) {
        const ok = await appConfirm({
          title: '导入到当前数据集',
          description: `当前集已有 ${memberN} 张图。将追加导入内容：同内容哈希复用素材；已是成员则更新划分与标注；类别与标注类型合并启用。`,
          confirmLabel: '追加导入',
          danger: false,
        })
        if (!ok) return null
      }
      fd.append('datasetId', activeId)
      const name =
        active?.name || importName.trim() || file.name || 'current-dataset'
      return { fd, labelName: name }
    }
    const dsName =
      importName.trim() ||
      file.name.replace(/\.(zip|ndjson|jsonl)$/i, '') ||
      'imported'
    fd.append('datasetName', dsName)
    return { fd, labelName: dsName }
  }

  const importYoloZip = async (file: File) => {
    const built = await buildImportForm(file, { needProfile: true })
    if (!built) return
    const profileName = importProfileLabel[importProfile as Exclude<typeof importProfile, ''>]
    await pollImport(file, built.labelName, built.fd, profileName)
  }

  const importNdjson = async (file: File) => {
    const built = await buildImportForm(file, { needProfile: false })
    if (!built) return
    await pollImport(file, built.labelName, built.fd, 'NDJSON')
  }

  const typeLabel = (t: string) =>
    ANNOTATION_TYPE_OPTIONS.find((o) => o.type === t)?.label ?? t

  const toggleJob = (id: string) => {
    setPickedJobs((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const addFromExtractJobs = async () => {
    if (!active || pickedJobs.size === 0) return
    await run('add-extract', async () => {
    try {
      const before = members.length
      const jobIds = [...pickedJobs]
      for (const jobId of jobIds) {
        await api<DatasetAsset[]>(
          `/v1/datasets/${active.id}/assets/from-extract`,
          {
            method: 'POST',
            body: JSON.stringify({
              extract_job_id: jobId,
              split: 'unassigned',
            }),
          },
        )
      }
      const mem = await selectDataset(active.id)
      const delta = Math.max(0, mem.length - before)
      appToast.success(
        delta > 0
          ? `已从 ${jobIds.length} 个抽帧任务新加入 ${delta} 张帧`
          : `所选 ${jobIds.length} 个任务无新帧可加（可能已全部在集中或已删光）`,
      )
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const libraryImagePageCount = Math.max(
    1,
    Math.ceil(libraryImageTotal / LIBRARY_IMAGE_PAGE_SIZE),
  )

  const loadLibraryImages = useCallback(
    async (id: string, pageIndex: number, clearPicks: boolean) => {
      if (!id) {
        setLibraryImages([])
        setLibraryImageTotal(0)
        setLibraryImagePage(0)
        if (clearPicks) setPicked(new Set())
        return
      }
      const offset = pageIndex * LIBRARY_IMAGE_PAGE_SIZE
      const page = await api<AssetsPage>(
        `/v1/libraries/${id}/assets?media_kind=image&limit=${LIBRARY_IMAGE_PAGE_SIZE}&offset=${offset}`,
      )
      setLibraryImages(page.items)
      setLibraryImageTotal(page.total)
      setLibraryImagePage(pageIndex)
      if (clearPicks) setPicked(new Set())
    },
    [],
  )

  useEffect(() => {
    if (!libraryId) {
      setLibraryImages([])
      setLibraryImageTotal(0)
      setLibraryImagePage(0)
      return
    }
    void loadLibraryImages(libraryId, 0, true).catch((e) =>
      appToast.error(formatError(e)),
    )
  }, [libraryId, loadLibraryImages])

  const goLibraryImagePage = (pageIndex: number) => {
    if (!libraryId) return
    void run('lib-images', async () => {
      try {
        await loadLibraryImages(libraryId, pageIndex, false)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const togglePick = (id: string) => {
    setPicked((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const renameDataset = async () => {
    if (!active) return
    const next = await appPrompt({
      title: '重命名数据集',
      label: '数据集名称',
      defaultValue: active.name,
      confirmLabel: '保存',
    })
    if (next == null) return
    const name = next.trim()
    if (!name || name === active.name) return
    await run('rename', async () => {
    try {
      const ds = await api<Dataset>(`/v1/datasets/${active.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name }),
      })
      setActive(ds)
      appToast.success(`已重命名为 ${ds.name}`)
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const toggleMember = (assetId: string) => {
    setPickedMembers((prev) => {
      const next = new Set(prev)
      if (next.has(assetId)) next.delete(assetId)
      else next.add(assetId)
      return next
    })
  }

  const openMemberDetail = useCallback(
    (member: DatasetAsset) => {
      if (!active) return
      setDetailMember(member)
      setParams(
        (prev) => {
          const n = new URLSearchParams(prev)
          n.set('dataset', active.id)
          n.set('asset', member.asset_id)
          return n
        },
        { replace: true },
      )
    },
    [active, setParams],
  )

  const closeMemberDetail = useCallback(() => {
    setDetailMember(null)
    setParams(
      (prev) => {
        const n = new URLSearchParams(prev)
        n.delete('asset')
        return n
      },
      { replace: true },
    )
  }, [setParams])

  /** URL ?asset= → 打开只读详情；不在当前页则 focus 拉回含该图的一页 */
  useEffect(() => {
    if (!active || !assetParam) {
      setDetailMember(null)
      return
    }
    const local = members.find((m) => m.asset_id === assetParam)
    if (local) {
      setDetailMember(local)
      return
    }
    if (is('members') || loading) return
    let cancelled = false
    void (async () => {
      try {
        const qs = new URLSearchParams()
        qs.set('limit', String(MEMBER_PAGE_SIZE))
        qs.set('offset', '0')
        qs.set('focus_asset_id', assetParam)
        const page = await api<DatasetAssetsPage>(
          `/v1/datasets/${active.id}/assets?${qs}`,
        )
        if (cancelled) return
        const hit = page.items.find((m) => m.asset_id === assetParam)
        if (!hit) {
          setDetailMember(null)
          appToast.error('该图片不在本数据集或无权查看')
          setParams(
            (prev) => {
              const n = new URLSearchParams(prev)
              n.delete('asset')
              return n
            },
            { replace: true },
          )
          return
        }
        setDetailMember(hit)
        setMembers(page.items)
        setMembersTotal(page.total)
        setMembersPage(Math.floor((page.offset ?? 0) / MEMBER_PAGE_SIZE))
        if (page.status_counts) setStatusCounts(page.status_counts)
        if (page.class_counts) setClassCounts(page.class_counts)
      } catch (err) {
        logError('dataset_member_detail_resolve_failed', err, {
          datasetId: active.id,
          assetId: assetParam,
        })
        if (!cancelled) {
          appToast.error(formatError(err))
          setDetailMember(null)
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [active, assetParam, members, is, loading, setParams])

  const detailIndex = detailMember
    ? members.findIndex((m) => m.asset_id === detailMember.asset_id)
    : -1
  const canDetailPrev =
    detailIndex > 0 || (detailIndex === 0 && membersPage > 0)
  const canDetailNext =
    (detailIndex >= 0 && detailIndex < members.length - 1) ||
    (detailIndex === members.length - 1 &&
      membersPage + 1 <
        Math.max(1, Math.ceil(membersTotal / MEMBER_PAGE_SIZE)))

  const goDetailSibling = useCallback(
    (dir: -1 | 1) => {
      if (!active || !detailMember) return
      const idx = members.findIndex((m) => m.asset_id === detailMember.asset_id)
      const nextIdx = idx + dir
      if (idx >= 0 && nextIdx >= 0 && nextIdx < members.length) {
        openMemberDetail(members[nextIdx]!)
        return
      }
      const pageCount = Math.max(1, Math.ceil(membersTotal / MEMBER_PAGE_SIZE))
      if (dir === 1 && idx === members.length - 1 && membersPage + 1 < pageCount) {
        void run('members', async () => {
          try {
            const page = await loadMembersPage(active.id, membersPage + 1)
            const first = page.items[0]
            if (first) openMemberDetail(first)
          } catch (e) {
            appToast.error(formatError(e))
          }
        })
        return
      }
      if (dir === -1 && idx === 0 && membersPage > 0) {
        void run('members', async () => {
          try {
            const page = await loadMembersPage(active.id, membersPage - 1)
            const last = page.items[page.items.length - 1]
            if (last) openMemberDetail(last)
          } catch (e) {
            appToast.error(formatError(e))
          }
        })
      }
    },
    [
      active,
      detailMember,
      loadMembersPage,
      members,
      membersPage,
      membersTotal,
      openMemberDetail,
      run,
    ],
  )

  const allPageMembersSelected =
    members.length > 0 && members.every((m) => pickedMembers.has(m.asset_id))

  const toggleAllMembers = () => {
    if (allPageMembersSelected) {
      setPickedMembers((prev) => {
        const next = new Set(prev)
        for (const m of members) next.delete(m.asset_id)
        return next
      })
      return
    }
    setPickedMembers((prev) => {
      const next = new Set(prev)
      for (const m of members) next.add(m.asset_id)
      return next
    })
  }

  const removeSelectedMembers = async () => {
    if (!active || pickedMembers.size === 0) return
    const n = pickedMembers.size
    const ok = await appConfirm({
      title: '批量移出图片',
      description: `从数据集移出已选 ${n} 张？不会删除素材库或抽帧文件。`,
      confirmLabel: '移出',
      danger: true,
    })
    if (!ok) return
    await run('remove-members', async () => {
    try {
      for (const assetId of pickedMembers) {
        await api(`/v1/datasets/${active.id}/assets/${assetId}`, {
          method: 'DELETE',
        })
      }
      await selectDataset(active.id)
      appToast.success(`已移出 ${n} 张`)
    } catch (e) {
      appToast.error(formatError(e))
    }
    })
  }

  const removeOneMember = async (member: DatasetAsset) => {
    if (!active || !canWrite) return
    const ok = await appConfirm({
      title: '移出图片',
      description: `从数据集移出「${member.filename}」？不会删除素材库或抽帧文件。`,
      confirmLabel: '移出',
      danger: true,
    })
    if (!ok) return
    await run(`remove-member:${member.asset_id}`, async () => {
      try {
        await api(`/v1/datasets/${active.id}/assets/${member.asset_id}`, {
          method: 'DELETE',
        })
        setPickedMembers((prev) => {
          if (!prev.has(member.asset_id)) return prev
          const next = new Set(prev)
          next.delete(member.asset_id)
          return next
        })
        await selectDataset(active.id)
        appToast.success('已移出')
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  useEffect(() => {
    if (!memberMenu) return
    const close = () => setMemberMenu(null)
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
  }, [memberMenu])

  const assignSelectedMembers = async (assigneeUserId: string | null) => {
    if (!active || pickedMembers.size === 0 || !isOwner) return
    const n = pickedMembers.size
    await run('assign-members', async () => {
      try {
        const updated = await api<DatasetAsset[]>(
          `/v1/datasets/${active.id}/assignments`,
          {
            method: 'POST',
            body: JSON.stringify({
              assetIds: [...pickedMembers],
              assigneeUserId,
            }),
          },
        )
        const byId = new Map(updated.map((u) => [u.asset_id, u]))
        setMembers((prev) =>
          prev.map((m) => {
            const next = byId.get(m.asset_id)
            return next
              ? {
                  ...m,
                  assignee_user_id: next.assignee_user_id,
                  assignee_username: next.assignee_username,
                }
              : m
          }),
        )
        const label =
          assigneeUserId == null
            ? '未分配'
            : writableMembers.find((w) => w.user_id === assigneeUserId)
                ?.username ?? '指定用户'
        appToast.success(`已将 ${n} 张分配给「${label}」`)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  /** 分批 POST，避免一次塞满超大 body；已在集中的由后端原样返回。 */
  const postLibraryAssetIds = async (datasetId: string, ids: string[]) => {
    const chunk = 200
    for (let i = 0; i < ids.length; i += chunk) {
      const slice = ids.slice(i, i + chunk)
      await api<DatasetAsset[]>(`/v1/datasets/${datasetId}/assets`, {
        method: 'POST',
        body: JSON.stringify({
          asset_ids: slice,
          split: 'unassigned',
        }),
      })
    }
    return ids.length
  }

  const addFromLibrary = async () => {
    if (!active) return
    if (picked.size === 0) {
      appToast.error('请先勾选素材库中的图片')
      return
    }
    await run('add-library', async () => {
      try {
        const n = await postLibraryAssetIds(active.id, [...picked])
        setPicked(new Set())
        await selectDataset(active.id)
        appToast.success(`已从素材库加入 ${n} 张（已在集中的保持不变）`)
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  type FromLibraryResult = {
    library_image_count: number
    scanned: number
    inserted: number
    existing: number
  }

  const addLibraryCurrentPage = async () => {
    if (!active || !libraryId) return
    if (libraryImages.length === 0) {
      appToast.error('当前页没有图片')
      return
    }
    await run('add-library-page', async () => {
      try {
        const res = await api<FromLibraryResult>(
          `/v1/datasets/${active.id}/assets/from-library`,
          {
            method: 'POST',
            body: JSON.stringify({
              libraryId,
              limit: LIBRARY_IMAGE_PAGE_SIZE,
              offset: libraryImagePage * LIBRARY_IMAGE_PAGE_SIZE,
            }),
          },
        )
        setPicked(new Set())
        await selectDataset(active.id)
        appToast.success(
          `当前页完成：新增 ${res.inserted}，已在集中 ${res.existing}（本页 ${res.scanned}）`,
        )
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  const addLibraryAll = async () => {
    if (!active || !libraryId) return
    if (libraryImageTotal <= 0) {
      appToast.error('该素材库没有图片')
      return
    }
    const ok = await appConfirm({
      title: '全部加入',
      description: `将「${libraries.find((l) => l.id === libraryId)?.path ?? '当前库'}」中共 ${libraryImageTotal} 张图片全部加入本数据集？已在集中的保持不变。由服务端扫描该库。`,
      confirmLabel: '全部加入',
    })
    if (!ok) return
    await run('add-library-all', async () => {
      try {
        const res = await api<FromLibraryResult>(
          `/v1/datasets/${active.id}/assets/from-library`,
          {
            method: 'POST',
            body: JSON.stringify({ libraryId }),
          },
        )
        setPicked(new Set())
        await selectDataset(active.id)
        appToast.success(
          `全部加入完成：新增 ${res.inserted}，已在集中 ${res.existing}（共扫描 ${res.scanned}）`,
        )
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (loading || (datasetParam && activeId !== datasetParam)) return <LoadingBlock />

  return (
    <div>
      <div
        className="lt-page-head"
        style={active ? { alignItems: 'center' } : undefined}
      >
        {!active ? (
          <>
            <div>
              <h1>数据集</h1>
              <p>
                图片/视频在素材库上传与抽帧审查；也可导入 YOLO。点进数据集后勾选任务或库内图片加入 →
                标注 → 发版。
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
                  disabled={is('create')}
                  onClick={() => void create()}
                >
                  {is('create') ? '创建中…' : '创建数据集'}
                </button>
              ) : null}
              {isOwner ? (
                <button
                  type="button"
                  className="lt-btn lt-btn-primary"
                  onClick={openImportModal}
                >
                  导入
                </button>
              ) : !canWrite ? (
                <span
                  style={{
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                    alignSelf: 'center',
                  }}
                >
                  只读：可浏览数据集
                </span>
              ) : null}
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
                onClick={leaveDataset}
              >
                全部
              </button>
              <span className="lt-muted">/</span>
              <span style={{ fontWeight: 600 }}>{active.name}</span>
            </nav>
            <div
              style={{
                display: 'flex',
                gap: 8,
                alignItems: 'center',
                flexShrink: 0,
                flexWrap: 'wrap',
              }}
            >
              {canWrite ? (
                <button
                  type="button"
                  className="lt-btn"
                  disabled={is('rename')}
                  onClick={() => void renameDataset()}
                >
                  重命名
                </button>
              ) : null}
              {isOwner ? (
                <button
                  type="button"
                  className="lt-btn"
                  onClick={openImportModal}
                >
                  导入
                </button>
              ) : null}
              <Link to={pp("/library")} className="lt-btn">
                去素材库
              </Link>
              <Link
                to={pp(
                  `/annotate?dataset=${active.id}${
                    filterAssignee
                      ? `&assignee=${encodeURIComponent(filterAssignee)}`
                      : ''
                  }`,
                )}
                className="lt-btn lt-btn-primary"
              >
                打开标注台
              </Link>
              {canWrite ? (
                <button
                  type="button"
                  className="lt-btn"
                  title="对本集成员跑检测自动标注，无需进入标注台"
                  onClick={() => setBatchOpen(true)}
                >
                  批量自动标注…
                </button>
              ) : null}
              <Link to={pp(`/versions?dataset=${active.id}`)} className="lt-btn">
                版本
              </Link>
            </div>
          </>
        )}
      </div>

      {active && (
        <DatasetTags
          key={active.id}
          dataset={active}
          canWrite={canWrite}
          onSaved={(tags) => setActive((ds) => ds?.id === active.id ? { ...ds, tags } : ds)}
        />
      )}

      {active && canWrite ? (
        <AssistBatchModal
          open={batchOpen}
          onClose={() => setBatchOpen(false)}
          datasetId={active.id}
          projectId={projectId}
          classNames={projectClasses
            .filter((c) => enabledIds.includes(c.id))
            .map((c) => c.name)}
          memberFilter={batchMemberFilter}
          memberFilterSummary={batchMemberFilterSummary}
          selectedAssetIds={[...pickedMembers]}
          resultHint="可在本页图片列表查看「有自动标注」筛选，或打开标注台采纳。"
          onSucceeded={async () => {
            try {
              await loadMembersPage(active.id, membersPage)
            } catch (err) {
              logError('dataset_members_after_batch_failed', err, {
                datasetId: active.id,
              })
              appToast.error(formatError(err))
            }
          }}
        />
      ) : null}

      <Modal
        open={importOpen}
        title={
          importView === 'server'
            ? '从服务器加载 YOLO'
            : importView === 'zip'
              ? '导入 YOLO zip'
              : importView === 'ndjson'
                ? '导入 Ultralytics NDJSON'
                : '导入数据集'
        }
        wide={importView === 'server'}
        onClose={closeImportModal}
        footer={
          importView !== 'choose' ? (
            <button
              type="button"
              className="lt-btn"
              onClick={() => setImportView('choose')}
            >
              返回
            </button>
          ) : null
        }
      >
        {importView === 'choose' ? (
          <div className="lt-add-choice">
            {isOwner ? (
              <button
                type="button"
                className="lt-add-choice-btn"
                onClick={() => setImportView('server')}
              >
                <strong>从服务器加载</strong>
                <span>
                  填写服务器路径（含 data.yaml），硬链接进数据集；可新建或更新已有集
                </span>
              </button>
            ) : null}
            {isOwner ? (
              <button
                type="button"
                className="lt-add-choice-btn"
                onClick={() => setImportView('zip')}
              >
                <strong>导入 YOLO zip</strong>
                <span>
                  上传 YOLO zip（检测类：images/labels；分类：类目录）；导入图不进素材库；仅负责人
                </span>
              </button>
            ) : null}
            {isOwner ? (
              <button
                type="button"
                className="lt-add-choice-btn"
                onClick={() => setImportView('ndjson')}
              >
                <strong>导入 Ultralytics NDJSON</strong>
                <span>
                  Platform 导出的 .ndjson；任务类型从文件读取；按 URL
                  拉图，走后台任务；仅负责人
                </span>
              </button>
            ) : null}
            {!isOwner ? (
              <p style={{ margin: 0, fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                当前角色不可导入；可浏览与配置已有数据集。
              </p>
            ) : null}
          </div>
        ) : null}
        {importView === 'server' ? (
          <ServerIngestPanel
            projectId={projectId}
            mode="dataset"
            embedded
            defaultDatasetId={activeId}
            onSucceeded={() => {
              closeImportModal()
              void reload()
            }}
          />
        ) : null}
        {importView === 'zip' || importView === 'ndjson' ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 12,
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
              }}
            >
              <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                <input
                  type="radio"
                  name="import-target"
                  checked={importTarget === 'new'}
                  disabled={is('import')}
                  onChange={() => setImportTarget('new')}
                />
                新建数据集
              </label>
              <label
                style={{
                  display: 'inline-flex',
                  gap: 6,
                  alignItems: 'center',
                  opacity: activeId ? 1 : 0.5,
                }}
                title={activeId ? undefined : '请先打开一个数据集'}
              >
                <input
                  type="radio"
                  name="import-target"
                  checked={importTarget === 'current'}
                  disabled={is('import') || !activeId}
                  onChange={() => setImportTarget('current')}
                />
                导入到当前
                {active ? `「${active.name}」` : '数据集'}
                {activeId && membersTotal > 0 ? `（已有 ${membersTotal} 张，将追加）` : null}
              </label>
            </div>
            {importView === 'zip' ? (
              <label
                style={{
                  display: 'inline-flex',
                  flexWrap: 'nowrap',
                  gap: 8,
                  alignItems: 'center',
                  fontSize: 13,
                  color: 'var(--lt-fg-muted)',
                  whiteSpace: 'nowrap',
                }}
              >
                任务类型（必选）
                <select
                  className="lt-input"
                  value={importProfile}
                  disabled={is('import')}
                  aria-label="导入任务类型"
                  onChange={(e) =>
                    setImportProfile(
                      e.target.value as
                        | ''
                        | 'detect'
                        | 'segment'
                        | 'obb'
                        | 'pose'
                        | 'classify',
                    )
                  }
                  style={{ maxWidth: 160 }}
                >
                  <option value="">请选择…</option>
                  <option value="detect">检测框</option>
                  <option value="segment">多边形分割</option>
                  <option value="obb">旋转框</option>
                  <option value="pose">关键点</option>
                  <option value="classify">整图分类</option>
                </select>
              </label>
            ) : null}
            {importTarget === 'new' ? (
              <input
                className="lt-input"
                placeholder={
                  importView === 'ndjson'
                    ? '新建数据集名（可空，默认用文件名 / 包内 name）'
                    : '新建数据集名（可空，默认用文件名）'
                }
                value={importName}
                onChange={(e) => setImportName(e.target.value)}
                disabled={is('import')}
              />
            ) : null}
            {importView === 'zip' ? (
              <label
                className="lt-btn lt-btn-primary"
                style={{
                  cursor:
                    is('import') || !importProfile ? 'not-allowed' : 'pointer',
                  justifySelf: 'start',
                  opacity: !importProfile ? 0.55 : 1,
                }}
              >
                {is('import') ? '处理中…' : '选择 zip'}
                <input
                  type="file"
                  accept=".zip,application/zip"
                  disabled={is('import') || !importProfile}
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    const f = e.target.files?.[0]
                    e.target.value = ''
                    if (f) void importYoloZip(f)
                  }}
                />
              </label>
            ) : (
              <label
                className="lt-btn lt-btn-primary"
                style={{
                  cursor: is('import') ? 'not-allowed' : 'pointer',
                  justifySelf: 'start',
                }}
              >
                {is('import') ? '处理中…' : '选择 NDJSON'}
                <input
                  type="file"
                  accept=".ndjson,.jsonl,application/x-ndjson,application/jsonl"
                  disabled={is('import')}
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    const f = e.target.files?.[0]
                    e.target.value = ''
                    if (f) void importNdjson(f)
                  }}
                />
              </label>
            )}
            <p style={{ margin: 0, fontSize: 12, color: 'var(--lt-fg-subtle)' }}>
              {importView === 'zip'
                ? '需含 data.yaml + train|val|test/images|labels；任务类型须与 label 格式一致。任一行解析失败会中止整次导入。'
                : '任务类型由文件首行 task 决定，无需再选。图片经签名 URL 下载（约 7 天有效）；导入为后台任务。'}
              {importTarget === 'current'
                ? ' 导入到当前集时追加成员；同图标注以本次导入为准。'
                : null}
            </p>
          </div>
        ) : null}
      </Modal>

      {!active ? (
        <section className="lt-panel" style={{ padding: '0.85rem' }}>
          <DatasetTagFilter projectId={projectId} />
          {listError ? (
            <StateBlock
              tone="error"
              title="数据集加载失败"
              description={listError}
              action={<button className="lt-btn" onClick={() => setListRetry(listRetry + 1)}>重试</button>}
            />
          ) : !datasets ? (
            <LoadingBlock label="加载数据集…" />
          ) : datasets.length === 0 ? (
            <StateBlock
              title={tagQuery ? '没有匹配的数据集' : '暂无数据集'}
              description={tagQuery ? '请更换标签或清空筛选。' : canWrite
                ? '点右上角「创建数据集」开始。' : '请联系负责人或标注员创建数据集。'}
            />
          ) : (
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>数据集名称</th>
                    <th>标签</th>
                    <th>图片</th>
                    <th>已标注</th>
                    <th>类别</th>
                    <th>标注工具</th>
                    <th>创建时间</th>
                    <th>创建人</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((d) => (
                    <tr
                      key={d.id}
                      onClick={() => openDataset(d.id)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{d.name}</div>
                      </td>
                      <td><DatasetTagChips tags={d.tags} /></td>
                      <td>{d.member_count ?? 0}</td>
                      <td>
                        {d.ready_count ?? d.submitted_count ?? 0}
                        <span
                          style={{
                            color: 'var(--lt-fg-subtle)',
                            marginLeft: 4,
                            fontSize: 12,
                          }}
                        >
                          / {d.member_count ?? 0}
                        </span>
                      </td>
                      <td>
                        {d.classes.length === 0 ? (
                          <span style={{ color: 'var(--lt-fg-subtle)' }}>
                            未启用
                          </span>
                        ) : d.classes.length <= 4 ? (
                          d.classes.map((c) => c.name).join('、')
                        ) : (
                          <span
                            title={d.classes.map((c) => c.name).join('、')}
                          >
                            {d.classes
                              .slice(0, 2)
                              .map((c) => c.name)
                              .join('、')}{' '}
                            等 {d.classes.length} 个
                          </span>
                        )}
                      </td>
                      <td>
                        {(d.enabled_annotation_types?.length
                          ? d.enabled_annotation_types
                          : ['rect']
                        )
                          .map(typeLabel)
                          .join('、')}
                      </td>
                      <td>{formatCreatedAt(d.created_at)}</td>
                      <td>
                        {d.created_by_username || d.created_by || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <section>
          <div
            className="lt-seg"
            style={{ marginBottom: '0.85rem' }}
            role="tablist"
            aria-label="数据集详情"
          >
            {DATASET_DETAIL_TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={detailTab === t.id}
                className={`lt-seg-item${detailTab === t.id ? ' active' : ''}`}
                onClick={() => {
                  setDetailTab(t.id)
                  // 概览漏斗用权限可见全集计数，不受图片页筛选项影响
                  if (t.id === 'overview' && active) {
                    const dsId = active.id
                    void run('overview-counts', async () => {
                      try {
                        const qs = new URLSearchParams()
                        qs.set('limit', '1')
                        qs.set('offset', '0')
                        const page = await api<DatasetAssetsPage>(
                          `/v1/datasets/${dsId}/assets?${qs}`,
                        )
                        setStatusCounts(page.status_counts ?? EMPTY_STATUS_COUNTS)
                      } catch (e) {
                        appToast.error(formatError(e))
                      }
                    })
                  }
                }}
              >
                {t.label}
                {t.id === 'members' && membersTotal > 0
                  ? ` (${membersTotal})`
                  : ''}
              </button>
            ))}
          </div>

          {detailTab === 'overview' ? (
            <>
          <ServerSourceRoots
            paths={ingestRoots}
            label="服务器源目录（本集 YOLO / 服务器加载任务）"
          />
          <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
            <h3 style={{ margin: '0 0 0.5rem', fontSize: '0.95rem' }}>标注进度</h3>
            <p
              style={{
                margin: '0 0 0.75rem',
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
              }}
            >
              点数字进入图片页并套用对应筛选。AI 两档：当前有自动标注建议 / 工作区含自动标注。
            </p>
            <div className="lt-ds-funnel">
              {(
                [
                  { key: 'all', label: '全部', value: statusCounts.all, ann: 'all', assist: 'all' },
                  { key: 'none', label: '未标注', value: statusCounts.none, ann: 'none', assist: 'all' },
                  ...(reviewOn
                    ? [
                        {
                          key: 'in_review',
                          label: '待审',
                          value: statusCounts.in_review ?? 0,
                          ann: 'in_review',
                          assist: 'all',
                        },
                        {
                          key: 'rejected',
                          label: '驳回待改',
                          value: statusCounts.rejected ?? 0,
                          ann: 'rejected',
                          assist: 'all',
                        },
                      ]
                    : []),
                  {
                    key: 'ready',
                    label: '就绪',
                    value: statusCounts.ready ?? statusCounts.submitted ?? 0,
                    ann: 'ready',
                    assist: 'all',
                  },
                  {
                    key: 'ready_empty',
                    label: '无目标',
                    value: statusCounts.ready_empty ?? 0,
                    ann: 'ready_empty',
                    assist: 'all',
                  },
                  {
                    key: 'suggestion',
                    label: '有自动标注',
                    value: statusCounts.has_assist_suggestion ?? 0,
                    ann: 'all',
                    assist: 'suggestion',
                  },
                  {
                    key: 'shapes',
                    label: '含自动标注',
                    value: statusCounts.has_assist_shapes ?? 0,
                    ann: 'all',
                    assist: 'shapes',
                  },
                ] as const
              ).map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={`lt-ds-funnel-item lt-ds-funnel-item--${item.key}`}
                  onClick={() =>
                    jumpToMembersFilter({
                      annStatus: item.ann,
                      assist: item.assist,
                    })
                  }
                >
                  <span className="lt-ds-funnel-value">{item.value}</span>
                  <span className="lt-ds-funnel-label">{item.label}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
            <h3 style={{ margin: '0 0 0.5rem', fontSize: '0.95rem' }}>标注类型</h3>
                <p
                  style={{
                    margin: '0 0 0.75rem',
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                  }}
                >
                  勾选后标注台出现对应工具（快捷键 B/P/W/K/O/C）。默认仅检测框；仍被本集标注引用的类型不能取消。YOLO 导出仍只含检测框。
                </p>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: 10,
                    marginBottom: '0.25rem',
                  }}
                >
                  {ANNOTATION_TYPE_OPTIONS.map((opt) => {
                    const checked = enabledTypes.includes(opt.type)
                    return (
                      <label
                        key={opt.type}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 6,
                          fontSize: 13,
                          opacity: is('ann-types') ? 0.7 : 1,
                        }}
                        title={opt.hint}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={is('ann-types') || !canWrite}
                          onChange={() => {
                            if (!canWrite) return
                            const next = checked
                              ? enabledTypes.filter((t) => t !== opt.type)
                              : [...enabledTypes, opt.type]
                            void saveEnabledTypes(next)
                          }}
                        />
                        {opt.label}
                      </label>
                    )
                  })}
                </div>
              </div>

              <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
                <h3 style={{ margin: '0 0 0.5rem', fontSize: '0.95rem' }}>标注审核</h3>
                <p
                  style={{
                    margin: '0 0 0.75rem',
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                  }}
                >
                  关闭时交本张即为就绪（可发版）。开启后须负责人通过才就绪；驳回回到草稿。发版只认就绪。关闭审核时，待审会自动升为就绪。
                </p>
                <label
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 13,
                    opacity: is('review-mode') ? 0.7 : 1,
                  }}
                >
                  <input
                    type="checkbox"
                    checked={(active.review_mode ?? 'off') === 'on'}
                    disabled={is('review-mode') || !isOwner}
                    onChange={() => {
                      if (!isOwner || !active) return
                      const dsId = active.id
                      const next =
                        (active.review_mode ?? 'off') === 'on' ? 'off' : 'on'
                      const prevMode = active.review_mode ?? 'off'
                      setActive((a) =>
                        a && a.id === dsId ? { ...a, review_mode: next } : a,
                      )
                      void run('review-mode', async () => {
                        try {
                          const ds = await api<Dataset>(
                            `/v1/datasets/${dsId}`,
                            {
                              method: 'PATCH',
                              body: JSON.stringify({ reviewMode: next }),
                            },
                          )
                          setActive(ds)
                          appToast.success(
                            next === 'on' ? '已开启标注审核' : '已关闭标注审核',
                          )
                        } catch (e) {
                          setActive((a) =>
                            a && a.id === dsId
                              ? { ...a, review_mode: prevMode }
                              : a,
                          )
                          appToast.error(formatError(e))
                        }
                      })
                    }}
                  />
                  开启审核（交本张 → 待审 → 负责人通过）
                </label>
              </div>

              <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: 8,
                    alignItems: 'center',
                    marginBottom: '0.5rem',
                  }}
                >
                  <h3 style={{ margin: 0, fontSize: '0.95rem', flex: 1 }}>
                    类别
                    <span
                      style={{
                        marginLeft: 8,
                        fontWeight: 400,
                        fontSize: 13,
                        color: 'var(--lt-fg-muted)',
                      }}
                    >
                      已启用 {enabledIds.length}/{projectClasses.length}
                    </span>
                  </h3>
                  <Link to={pp('/classes')} className="lt-btn">
                    去 YOLO类别
                  </Link>
                </div>
                <p
                  style={{
                    margin: '0 0 0.75rem',
                    fontSize: 13,
                    color: 'var(--lt-fg-muted)',
                  }}
                >
                  默认全部启用。勾选只表示本数据集用不用这个类别，没有编号。仍被本集标注引用的类别不能取消。编号在发版时才生成。
                </p>
                {projectClasses.length === 0 ? (
                  <p style={{ margin: 0, fontSize: 13 }}>
                    项目还没有类别。请先到 YOLO类别页创建。
                  </p>
                ) : (
                  <div style={{ display: 'grid', gap: 8 }}>
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: 8,
                        alignItems: 'center',
                      }}
                    >
                      <input
                        className="lt-input"
                        placeholder="搜索类别名…"
                        value={classSearch}
                        onChange={(e) => {
                          setClassSearch(e.target.value)
                          setClassPage(0)
                        }}
                        style={{ maxWidth: 260 }}
                      />
                      {classSearchQ ? (
                        <span
                          style={{
                            fontSize: 12,
                            color: 'var(--lt-fg-subtle)',
                          }}
                        >
                          匹配 {filteredProjectClasses.length} 个
                        </span>
                      ) : null}
                    </div>
                    <ListPager
                      page={classPageSafe}
                      pageCount={classPageCount}
                      total={filteredProjectClasses.length}
                      pending={is('classes')}
                      unit="个类别"
                      onPrev={() =>
                        setClassPage((p) => Math.max(0, Math.min(p, classPageCount - 1) - 1))
                      }
                      onNext={() =>
                        setClassPage((p) =>
                          Math.min(classPageCount - 1, Math.min(p, classPageCount - 1) + 1),
                        )
                      }
                    />
                    <div className="lt-table-wrap">
                      <table className="lt-table">
                        <thead>
                          <tr>
                            <th style={{ width: 72 }}>
                              <label
                                style={{
                                  display: 'inline-flex',
                                  gap: 6,
                                  alignItems: 'center',
                                  cursor:
                                    canWrite &&
                                    filteredProjectClasses.length > 0 &&
                                    !is('classes')
                                      ? 'pointer'
                                      : 'default',
                                }}
                                title={
                                  allFilteredEnabled
                                    ? '取消当前列表启用'
                                    : '启用当前列表全部'
                                }
                              >
                                <input
                                  ref={classSelectAllRef}
                                  type="checkbox"
                                  checked={allFilteredEnabled}
                                  disabled={
                                    is('classes') ||
                                    !canWrite ||
                                    filteredProjectClasses.length === 0
                                  }
                                  aria-label={
                                    allFilteredEnabled
                                      ? '取消当前列表启用'
                                      : '启用当前列表全部'
                                  }
                                  onChange={() => {
                                    if (!canWrite) return
                                    const filtered = new Set(
                                      filteredProjectClasses.map((c) => c.id),
                                    )
                                    const kept = enabledIds.filter(
                                      (id) => !filtered.has(id),
                                    )
                                    if (allFilteredEnabled) {
                                      void saveEnabledClasses(kept)
                                    } else {
                                      void saveEnabledClasses([
                                        ...kept,
                                        ...filteredProjectClasses.map(
                                          (c) => c.id,
                                        ),
                                      ])
                                    }
                                  }}
                                />
                                <span>启用</span>
                              </label>
                            </th>
                            <th style={{ width: 44 }}>颜色</th>
                            <th>名称</th>
                          </tr>
                        </thead>
                        <tbody>
                          {classPageItems.length === 0 ? (
                            <tr>
                              <td
                                colSpan={3}
                                style={{ color: 'var(--lt-fg-muted)' }}
                              >
                                无匹配类别
                              </td>
                            </tr>
                          ) : (
                            classPageItems.map((cls) => {
                              const checked = enabledIds.includes(cls.id)
                              return (
                                <tr key={cls.id}>
                                  <td>
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      disabled={is('classes') || !canWrite}
                                      aria-label={`启用 ${cls.name}`}
                                      onChange={() => {
                                        if (!canWrite) return
                                        const next = checked
                                          ? enabledIds.filter(
                                              (id) => id !== cls.id,
                                            )
                                          : [...enabledIds, cls.id]
                                        void saveEnabledClasses(next)
                                      }}
                                    />
                                  </td>
                                  <td>
                                    <span
                                      style={{
                                        display: 'inline-block',
                                        width: 14,
                                        height: 14,
                                        borderRadius: 3,
                                        background: cls.color || '#0f766e',
                                        verticalAlign: 'middle',
                                      }}
                                    />
                                  </td>
                                  <td>{cls.name}</td>
                                </tr>
                              )
                            })
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>

              <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
                <h3 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
                  来源摘要
                </h3>
                {sources.length === 0 ? (
                  <StateBlock
                    title="尚无图片"
                    description="到「加入图片」从抽帧任务或素材库加入图片。"
                    action={
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        onClick={() => setDetailTab('add')}
                      >
                        去加入图片
                      </button>
                    }
                  />
                ) : (
                  <div style={{ display: 'grid', gap: 8 }}>
                    {sources.map((s, i) => (
                      <div
                        key={i}
                        style={{
                          padding: '0.65rem 0.75rem',
                          background: 'var(--lt-bg-muted)',
                          borderRadius: 'var(--lt-radius)',
                        }}
                      >
                        {s.kind === 'extract' ? (
                          <>
                            <span className="lt-badge">抽帧</span>{' '}
                            {s.videoName || s.videoId} · {s.frameCount} 帧
                            {s.mode === 'stride_frames' && s.stride != null
                              ? ` · stride ${s.stride}`
                              : null}
                          </>
                        ) : null}
                        {s.kind === 'upload' ? (
                          <>
                            <span className="lt-badge">上传</span> {s.imageCount}{' '}
                            张
                          </>
                        ) : null}
                        {s.kind === 'ingest' ? (
                          <>
                            <span className="lt-badge">服务器入库</span>{' '}
                            {s.imageCount} 张
                          </>
                        ) : null}
                        {s.kind === 'import' ? (
                          <>
                            <span className="lt-badge">导入</span>{' '}
                            {s.packageName ? `${s.packageName} · ` : ''}
                            {s.imageCount} 张
                          </>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : null}

          {detailTab === 'add' ? (
            <>
              <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    gap: 12,
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    marginBottom: '0.75rem',
                  }}
                >
                  <div>
                    <h3 style={{ margin: 0, fontSize: '0.95rem' }}>
                      从抽帧任务加入
                    </h3>
                    <p
                      style={{
                        margin: '0.25rem 0 0',
                        color: 'var(--lt-fg-muted)',
                        fontSize: 13,
                      }}
                    >
                      多视频各自审查后，在此勾选任务，将保留帧批量加入数据集（不进素材库列表）。
                    </p>
                  </div>
                  {canWrite ? (
                    <button
                      type="button"
                      className="lt-btn lt-btn-primary"
                      disabled={is('add-extract') || pickedJobs.size === 0}
                      onClick={() => void addFromExtractJobs()}
                    >
                      加入所选任务（{pickedJobs.size}）
                    </button>
                  ) : null}
                </div>
                {extractJobsTotal === 0 ? (
                  <StateBlock
                    title="暂无成功的抽帧任务"
                    description="请先在素材库对视频抽帧并审查，再回到此处勾选任务加入。"
                  />
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <ListPager
                      page={extractJobsPage}
                      pageCount={extractJobsPageCount}
                      total={extractJobsTotal}
                      pending={is('extract-jobs')}
                      unit="个"
                      extra={
                        pickedJobs.size > 0
                          ? `已选 ${pickedJobs.size}（可跨页）`
                          : undefined
                      }
                      onPrev={() => goExtractJobsPage(extractJobsPage - 1)}
                      onNext={() => goExtractJobsPage(extractJobsPage + 1)}
                    />
                    {extractJobs.map((j) => {
                      const on = pickedJobs.has(j.id)
                      const inDs = j.in_dataset_count ?? 0
                      const remain = j.remaining_frame_count
                      const allIn = remain > 0 && inDs >= remain
                      return (
                        <label
                          key={j.id}
                          style={{
                            display: 'flex',
                            gap: 10,
                            alignItems: 'center',
                            padding: '0.55rem 0.65rem',
                            borderRadius: 'var(--lt-radius)',
                            border: `1px solid ${on ? 'var(--lt-accent)' : 'var(--lt-border)'}`,
                            background: on ? 'var(--lt-accent-soft)' : 'transparent',
                            cursor:
                              !canWrite || remain === 0 ? 'default' : 'pointer',
                            opacity: remain === 0 ? 0.55 : 1,
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={on}
                            disabled={!canWrite || remain === 0}
                            onChange={() => toggleJob(j.id)}
                          />
                          <AuthVideoThumb assetId={j.video_asset_id} width={64} height={40} />
                          <span style={{ flex: 1, minWidth: 0 }}>
                            <div
                              style={{
                                fontWeight: 600,
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                whiteSpace: 'nowrap',
                              }}
                              title={extractJobDisplayName(j)}
                            >
                              {extractJobDisplayName(j)}
                            </div>
                            <div
                              className="mono"
                              style={{ fontSize: 11, color: 'var(--lt-fg-subtle)' }}
                            >
                              {j.video_filename || '未命名视频'}
                              {' · '}
                              {j.mode === 'stride_frames' && j.stride != null
                                ? `每 ${j.stride} 帧`
                                : j.mode}
                              {` · 保留 ${remain} 帧`}
                              {j.in_dataset_count != null
                                ? ` · 已在本集 ${inDs}`
                                : ''}
                              {allIn ? ' · 已全部在集' : ''}
                            </div>
                          </span>
                        </label>
                      )
                    })}
                  </div>
                )}
              </div>

              <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    gap: 12,
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    marginBottom: '0.75rem',
                  }}
                >
                  <h3 style={{ margin: 0, fontSize: '0.95rem' }}>从素材库加入图片</h3>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    {libraries.length === 0 ? (
                      <Link to={pp("/library")} className="lt-btn">
                        先去素材库创建并上传
                      </Link>
                    ) : (
                      <>
                        <select
                          className="lt-select"
                          value={libraryId}
                          onChange={(e) => setLibraryId(e.target.value)}
                          style={{ maxWidth: 200 }}
                          disabled={!canWrite}
                        >
                          {libraries.map((lib) => (
                            <option key={lib.id} value={lib.id}>
                              {lib.path}
                            </option>
                          ))}
                        </select>
                        {canWrite ? (
                          <>
                            <button
                              type="button"
                              className="lt-btn"
                              disabled={
                                is('add-library-page') ||
                                libraryImages.length === 0
                              }
                              title="将当前页图片加入（已在集中的保持不变）"
                              onClick={() => void addLibraryCurrentPage()}
                            >
                              {is('add-library-page')
                                ? '加入中…'
                                : '加入当前页'}
                            </button>
                            <button
                              type="button"
                              className="lt-btn"
                              disabled={
                                is('add-library-all') || libraryImageTotal === 0
                              }
                              title="分页拉取本库全部图片后加入"
                              onClick={() => void addLibraryAll()}
                            >
                              {is('add-library-all')
                                ? '加入中…'
                                : `全部加入${libraryImageTotal > 0 ? `（${libraryImageTotal}）` : ''}`}
                            </button>
                            <button
                              type="button"
                              className="lt-btn lt-btn-primary"
                              disabled={is('add-library') || picked.size === 0}
                              onClick={() => void addFromLibrary()}
                            >
                              {is('add-library')
                                ? '加入中…'
                                : `加入所选（${picked.size}）`}
                            </button>
                          </>
                        ) : null}
                      </>
                    )}
                  </div>
                </div>
                {libraries.length > 0 && libraryImageTotal === 0 ? (
                  <StateBlock
                    title="该素材库没有图片"
                    description="到素材库上传图片，或换一个素材库；视频请抽帧后再加入数据集。"
                  />
                ) : null}
                {libraryImageTotal > 0 ? (
                  <>
                    <div
                      style={{
                        display: 'flex',
                        gap: 8,
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        marginBottom: '0.75rem',
                      }}
                    >
                      <span
                        className="mono"
                        style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}
                      >
                        共 {libraryImageTotal} 张 · 第 {libraryImagePage + 1}/
                        {libraryImagePageCount} 页
                        {picked.size > 0
                          ? ` · 已选 ${picked.size}（可跨页）`
                          : ''}
                      </span>
                      <span style={{ flex: 1 }} />
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={is('lib-images') || libraryImagePage <= 0}
                        onClick={() => goLibraryImagePage(libraryImagePage - 1)}
                      >
                        上一页
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={
                          is('lib-images') ||
                          libraryImagePage + 1 >= libraryImagePageCount
                        }
                        onClick={() => goLibraryImagePage(libraryImagePage + 1)}
                      >
                        下一页
                      </button>
                    </div>
                    <div className="lt-thumb-grid">
                      {libraryImages.map((img) => {
                        const already = members.some(
                          (m) => m.asset_id === img.id,
                        )
                        const on = picked.has(img.id)
                        return (
                          <button
                            key={img.id}
                            type="button"
                            className={`lt-thumb${on ? ' selected' : ''}`}
                            disabled={already || !canWrite}
                            title={
                              already
                                ? '已在数据集中'
                                : !canWrite
                                  ? '只读角色不可加入数据集'
                                  : img.filename
                            }
                            onClick={() => {
                              if (!canWrite) return
                              togglePick(img.id)
                            }}
                            style={{ opacity: already ? 0.45 : 1 }}
                          >
                            <AuthImage assetId={img.id} alt={img.filename} />
                            <div className="lt-thumb-meta">
                              {already ? '已加入' : img.filename}
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  </>
                ) : null}
              </div>
            </>
          ) : null}

          {detailTab === 'members' ? (
              <div className="lt-panel lt-ds-pics-panel">
                <div className="lt-ds-pics-head">
                  <div className="lt-ds-pics-title">
                    <h3>
                      图片（{membersTotal}）
                      {pickedMembers.size > 0
                        ? ` · 已选 ${pickedMembers.size}`
                        : ''}
                    </h3>
                    <p>
                      单击勾选；右键「详情」可查看标注（可拖动弹框，支持上一张/下一张）。可按状态 / AI / 来源 / 分配人筛选；选某次抽帧后再按时间（或帧号）筛。
                    </p>
                  </div>
                  {pickedMembers.size === 1 ? (
                    <Link
                      to={pp(
                        `/annotate?dataset=${active.id}&asset=${[...pickedMembers][0]}${
                          filterAssignee
                            ? `&assignee=${encodeURIComponent(filterAssignee)}`
                            : ''
                        }`,
                      )}
                      className="lt-btn lt-btn-primary"
                    >
                      标注所选
                    </Link>
                  ) : null}
                </div>

                <div className="lt-ds-pics-toolbar">
                  <div className="lt-ds-pics-filters">
                    <label>
                      状态
                      <select
                        className="lt-select"
                        value={filterAnnStatus}
                        disabled={is('members')}
                        onChange={(e) =>
                          applyMemberFilters({ annStatus: e.target.value })
                        }
                      >
                        <option value="all">全部状态</option>
                        <option value="none">未标注</option>
                        {reviewOn ? (
                          <>
                            <option value="in_review">待审</option>
                            <option value="rejected">驳回待改</option>
                          </>
                        ) : null}
                        <option value="ready">就绪</option>
                        <option value="ready_empty">无目标（就绪空框）</option>
                      </select>
                    </label>
                    <label>
                      AI
                      <select
                        className="lt-select"
                        value={filterAssist}
                        disabled={is('members')}
                        onChange={(e) =>
                          applyMemberFilters({ assist: e.target.value })
                        }
                      >
                        <option value="all">全部</option>
                        <option value="suggestion">有自动标注</option>
                        <option value="shapes">含自动标注</option>
                      </select>
                    </label>
                    <label>
                      来源
                      <select
                        className="lt-select"
                        value={filterSource}
                        disabled={is('members')}
                        onChange={(e) =>
                          applyMemberFilters({ source: e.target.value })
                        }
                      >
                        <option value="">全部来源</option>
                        {sources.map((s, i) => {
                          if (s.kind === 'extract') {
                            const label = `${s.videoName || '视频'} · 抽帧${
                              s.mode === 'stride_frames' && s.stride != null
                                ? ` 每${s.stride}帧`
                                : ''
                            }（${s.frameCount}）`
                            return (
                              <option
                                key={`extract:${s.extractJobId}`}
                                value={`extract:${s.extractJobId}`}
                              >
                                {label}
                              </option>
                            )
                          }
                          if (s.kind === 'upload') {
                            return (
                              <option key="upload" value="upload">
                                上传图（{s.imageCount}）
                              </option>
                            )
                          }
                          if (s.kind === 'ingest') {
                            return (
                              <option key="ingest" value="ingest">
                                服务器入库（{s.imageCount}）
                              </option>
                            )
                          }
                          const key = `import:${s.importId || i}`
                          return (
                            <option
                              key={key}
                              value={
                                s.importId ? `import:${s.importId}` : 'import'
                              }
                            >
                              导入
                              {s.packageName ? ` · ${s.packageName}` : ''}（
                              {s.imageCount}）
                            </option>
                          )
                        })}
                      </select>
                    </label>
                    <label>
                      分配人
                      <select
                        className="lt-select"
                        value={filterAssignee}
                        disabled={is('members')}
                        onChange={(e) =>
                          applyMemberFilters({ assignee: e.target.value })
                        }
                      >
                        <option value="">全部</option>
                        <option value="unassigned">未分配</option>
                        {writableMembers.map((w) => (
                          <option key={w.user_id} value={w.user_id}>
                            {w.username}
                            {w.user_id === me?.id ? '（我）' : ''}
                          </option>
                        ))}
                      </select>
                    </label>
                    {selectedExtractSource &&
                    selectedExtractSource.kind === 'extract' ? (
                      <>
                        <label
                          title={
                            extractFilterUsesTime
                              ? `本任务成员约 ${
                                  selectedExtractSource.timeMsMin != null
                                    ? formatTimeMs(
                                        selectedExtractSource.timeMsMin,
                                      )
                                    : '—'
                                }–${
                                  selectedExtractSource.timeMsMax != null
                                    ? formatTimeMs(
                                        selectedExtractSource.timeMsMax,
                                      )
                                    : '—'
                                }（按源视频 fps 换算）`
                              : `本任务帧号约 ${
                                  selectedExtractSource.frameIndexMin ?? '—'
                                }–${
                                  selectedExtractSource.frameIndexMax ?? '—'
                                }（无 fps，按帧号筛选）`
                          }
                        >
                          {extractFilterUsesTime ? '起始(秒)' : '起始帧'}
                          <input
                            className="lt-input"
                            type="number"
                            min={0}
                            step={extractFilterUsesTime ? 0.1 : 1}
                            inputMode="decimal"
                            placeholder={
                              extractFilterUsesTime
                                ? selectedExtractSource.timeMsMin != null
                                  ? String(
                                      +(
                                        selectedExtractSource.timeMsMin / 1000
                                      ).toFixed(1),
                                    )
                                  : '不限'
                                : selectedExtractSource.frameIndexMin != null
                                  ? String(selectedExtractSource.frameIndexMin)
                                  : '不限'
                            }
                            value={filterExtractStart}
                            disabled={is('members')}
                            onChange={(e) =>
                              setFilterExtractStart(e.target.value)
                            }
                            onBlur={(e) =>
                              applyMemberFilters({
                                extractStart: e.target.value,
                              })
                            }
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') {
                                e.currentTarget.blur()
                              }
                            }}
                          />
                        </label>
                        <label>
                          {extractFilterUsesTime ? '结束(秒)' : '结束帧'}
                          <input
                            className="lt-input"
                            type="number"
                            min={0}
                            step={extractFilterUsesTime ? 0.1 : 1}
                            inputMode="decimal"
                            placeholder={
                              extractFilterUsesTime
                                ? selectedExtractSource.timeMsMax != null
                                  ? String(
                                      +(
                                        selectedExtractSource.timeMsMax / 1000
                                      ).toFixed(1),
                                    )
                                  : '不限'
                                : selectedExtractSource.frameIndexMax != null
                                  ? String(selectedExtractSource.frameIndexMax)
                                  : '不限'
                            }
                            value={filterExtractEnd}
                            disabled={is('members')}
                            onChange={(e) =>
                              setFilterExtractEnd(e.target.value)
                            }
                            onBlur={(e) =>
                              applyMemberFilters({
                                extractEnd: e.target.value,
                              })
                            }
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') {
                                e.currentTarget.blur()
                              }
                            }}
                          />
                        </label>
                      </>
                    ) : null}
                    {hasMemberFilters ? (
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={is('members')}
                        onClick={() =>
                          applyMemberFilters({
                            source: '',
                            assignee: '',
                            annStatus: 'all',
                            assist: 'all',
                            classId: '',
                            extractStart: '',
                            extractEnd: '',
                          })
                        }
                      >
                        清除筛选
                      </button>
                    ) : null}
                  </div>

                  {membersTotal > 0 ? (
                    <div className="lt-ds-pics-actions">
                      <button
                        type="button"
                        className="lt-btn"
                        onClick={toggleAllMembers}
                        disabled={members.length === 0}
                      >
                        {allPageMembersSelected ? '取消本页' : '全选本页'}
                      </button>
                      {isOwner ? (
                        <>
                          <select
                            className="lt-select"
                            value={assignTo}
                            onChange={(e) => setAssignTo(e.target.value)}
                            disabled={pickedMembers.size === 0}
                            aria-label="分配给"
                          >
                            <option value="">分配给…</option>
                            {writableMembers.map((w) => (
                              <option key={w.user_id} value={w.user_id}>
                                {w.username}
                                {w.user_id === me?.id ? '（我）' : ''}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={
                              is('assign-members') ||
                              pickedMembers.size === 0 ||
                              !assignTo
                            }
                            onClick={() => void assignSelectedMembers(assignTo)}
                          >
                            分配所选
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={
                              is('assign-members') || pickedMembers.size === 0
                            }
                            onClick={() => void assignSelectedMembers(null)}
                          >
                            清空分配
                          </button>
                        </>
                      ) : null}
                      {canWrite ? (
                        <button
                          type="button"
                          className="lt-btn lt-btn-danger"
                          disabled={
                            is('remove-members') || pickedMembers.size === 0
                          }
                          onClick={() => void removeSelectedMembers()}
                        >
                          移出所选
                          {pickedMembers.size > 0
                            ? `（${pickedMembers.size}）`
                            : ''}
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </div>
                {classCounts.length > 0 ? (
                  <div className="lt-ds-class-counts">
                    <span className="lt-ds-class-counts-label">类别</span>
                    {(classCountsExpanded
                      ? classCounts
                      : classCounts.slice(0, CLASS_COUNT_CHIP_CAP)
                    ).map((c) => {
                      const id = c.classId || c.class_id || c.name
                      const active = Boolean(id) && filterClassId === id
                      return (
                        <button
                          key={id}
                          type="button"
                          className={`lt-ds-class-chip${active ? ' active' : ''}`}
                          title={
                            active
                              ? `取消筛选「${c.name}」`
                              : `只看含「${c.name}」的图片（与其它筛选联合）`
                          }
                          disabled={is('members')}
                          onClick={() =>
                            applyMemberFilters({
                              classId: active ? '' : String(id),
                            })
                          }
                        >
                          <span
                            className="lt-ds-class-chip-swatch"
                            style={{
                              background: c.color || '#0f766e',
                            }}
                          />
                          <span className="lt-ds-class-chip-name">{c.name}</span>
                          <span className="lt-ds-class-chip-count">{c.count}</span>
                        </button>
                      )
                    })}
                    {classCounts.length > CLASS_COUNT_CHIP_CAP ? (
                      <button
                        type="button"
                        className="lt-btn"
                        style={{ padding: '2px 8px', fontSize: 12 }}
                        onClick={() => setClassCountsExpanded((v) => !v)}
                      >
                        {classCountsExpanded
                          ? '收起'
                          : `展开全部（${classCounts.length}）`}
                      </button>
                    ) : null}
                  </div>
                ) : null}
                {membersTotal === 0 ? (
                  <StateBlock
                    title={hasMemberFilters ? '没有符合筛选的图片' : '空数据集'}
                    description={
                      hasMemberFilters
                        ? '试试换状态、AI、来源、分配人或类别，或清除筛选。'
                        : '到「加入图片」从抽帧任务或素材库加入图片。'
                    }
                    action={
                      hasMemberFilters ? (
                        <button
                          type="button"
                          className="lt-btn"
                          onClick={() =>
                            applyMemberFilters({
                              source: '',
                              assignee: '',
                              annStatus: 'all',
                              assist: 'all',
                              classId: '',
                            })
                          }
                        >
                          清除筛选
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="lt-btn lt-btn-primary"
                          onClick={() => setDetailTab('add')}
                        >
                          去加入图片
                        </button>
                      )
                    }
                  />
                ) : (
                  <>
                    <ListPager
                      page={membersPage}
                      pageCount={membersPageCount}
                      total={membersTotal}
                      pending={is('members')}
                      unit="张"
                      extra={
                        pickedMembers.size > 0
                          ? `已选 ${pickedMembers.size}（可跨页）`
                          : undefined
                      }
                      onPrev={() => goMembersPage(membersPage - 1)}
                      onNext={() => goMembersPage(membersPage + 1)}
                    />
                    <div className="lt-ds-pic-grid">
                      {members.map((m) => {
                        const on = pickedMembers.has(m.asset_id)
                        const who = m.assignee_username || '未分配'
                        const st = m.annotation_status
                        const readyEmpty =
                          st === 'ready' && !(m.preview_shapes?.length)
                        const stLabel =
                          st === 'ready'
                            ? readyEmpty
                              ? '无目标'
                              : '就绪'
                            : st === 'in_review'
                              ? '待审'
                              : st === 'rejected'
                                ? '驳回待改'
                                : '未标'
                        const stClass =
                          st === 'ready'
                            ? readyEmpty
                              ? 'ready-empty'
                              : 'ready'
                            : st === 'in_review'
                              ? 'review'
                              : st === 'rejected'
                                ? 'rejected'
                                : 'none'
                        return (
                          <button
                            key={m.asset_id}
                            type="button"
                            className={`lt-ds-pic${on ? ' selected' : ''}`}
                            title={`${m.filename} · ${who} · ${stLabel}${
                              m.has_assist_suggestion ? ' · 有自动标注' : ''
                            }${m.has_assist_shapes ? ' · 含自动标注' : ''} · 右键查看详情`}
                            onClick={() => toggleMember(m.asset_id)}
                            onContextMenu={(e) => {
                              e.preventDefault()
                              e.stopPropagation()
                              setMemberMenu({
                                member: m,
                                x: Math.max(
                                  8,
                                  Math.min(e.clientX, window.innerWidth - 148 - 8),
                                ),
                                y: Math.max(
                                  8,
                                  Math.min(
                                    e.clientY,
                                    window.innerHeight - 120 - 8,
                                  ),
                                ),
                              })
                            }}
                          >
                            <DatasetMemberThumb
                              assetId={m.asset_id}
                              filename={m.filename}
                              previewShapes={m.preview_shapes}
                              badges={
                                <span className="lt-ds-pic-badges">
                                  <span
                                    className={`lt-ds-pic-status lt-ds-pic-status-${stClass}`}
                                  >
                                    {stLabel}
                                  </span>
                                  {m.has_assist_suggestion ? (
                                    <span
                                      className="lt-ds-pic-ai lt-ds-pic-ai-sug"
                                      title="有自动标注待采纳"
                                    />
                                  ) : null}
                                  {m.has_assist_shapes ? (
                                    <span
                                      className="lt-ds-pic-ai lt-ds-pic-ai-acc"
                                      title="含自动标注"
                                    />
                                  ) : null}
                                </span>
                              }
                            />
                            <span className="lt-ds-pic-caption">
                              <span
                                className="lt-ds-pic-name"
                                title={m.filename}
                              >
                                {m.filename}
                              </span>
                              <span className="lt-ds-pic-assignee">{who}</span>
                            </span>
                          </button>
                        )
                      })}
                    </div>
                  </>
                )}
              </div>
          ) : null}
        </section>
      )}
      {active ? (
        <DatasetMemberDetailModal
          open={Boolean(assetParam && detailMember)}
          datasetId={active.id}
          member={detailMember}
          classes={active.classes ?? []}
          canPrev={canDetailPrev}
          canNext={canDetailNext}
          onPrev={() => goDetailSibling(-1)}
          onNext={() => goDetailSibling(1)}
          annotateTo={pp(
            `/annotate?dataset=${active.id}&asset=${detailMember?.asset_id ?? ''}${
              filterAssignee
                ? `&assignee=${encodeURIComponent(filterAssignee)}`
                : ''
            }`,
          )}
          onClose={closeMemberDetail}
        />
      ) : null}
      {memberMenu && active ? (
        <div
          className="lt-context-menu"
          style={{ left: memberMenu.x, top: memberMenu.y }}
          onContextMenu={(e) => e.preventDefault()}
          onClick={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            onClick={() => {
              const target = memberMenu.member
              setMemberMenu(null)
              openMemberDetail(target)
            }}
          >
            详情
          </button>
          <button
            type="button"
            onClick={() => {
              const assetId = memberMenu.member.asset_id
              setMemberMenu(null)
              window.open(
                pp(
                  `/annotate?dataset=${active.id}&asset=${assetId}${
                    filterAssignee
                      ? `&assignee=${encodeURIComponent(filterAssignee)}`
                      : ''
                  }`,
                ),
                '_blank',
                'noopener,noreferrer',
              )
            }}
          >
            在标注台打开
          </button>
          {canWrite ? (
            <button
              type="button"
              className="danger"
              disabled={is(`remove-member:${memberMenu.member.asset_id}`)}
              onClick={() => {
                const target = memberMenu.member
                setMemberMenu(null)
                void removeOneMember(target)
              }}
            >
              {is(`remove-member:${memberMenu.member.asset_id}`)
                ? '删除中…'
                : '删除'}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

export function DatasetsPage() {
  const projectId = useAppStore((s) => s.projectId)
  return (
    <RequireProject>
      <DatasetsInner key={projectId} />
    </RequireProject>
  )
}
