import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useBlocker, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api, assetContentUrl, getToken } from '../lib/api'
import type {
  Annotation,
  Asset,
  AssetLineage,
  Dataset,
  DatasetAsset,
  DatasetAssetsPage,
  DatasetClass,
  DatasetMemberStatusCounts,
  ProjectMember,
  Version,
  VersionManifest,
  VersionManifestEntry,
} from '../lib/types'
import {
  asNewManualShape,
  cloneShape,
  cloneShapes,
  offsetShape,
  parseAnnotationItems,
  shapeSummary,
  shapesKey,
  type AnnotationShape,
} from '../lib/annotationShapes'
import {
  deriveImageOrigin,
  formatAnnTime,
} from '../lib/annotationOrigin'
import {
  completeStatusForMode,
  memberStatusLabel,
  memberStatusMarkClass,
  normalizeAnnStatus,
  parseMemberFilter,
  parseMemberScope,
  type AnnStatus,
  type MemberAnnStatus,
  type MemberFilter,
} from '../lib/annStatus'
import {
  resolveToolbarTools,
  type AnnotationToolType,
} from '../annotation/toolRegistry'
import { AnnotatorCanvas, classColorCss } from '../annotation/AnnotatorCanvas'
import { ClassPickerList } from '../annotation/ClassPickerList'
import { ShortcutsModal } from '../annotation/ShortcutsModal'
import {
  formatChord,
  loadShortcutMap,
  matchesAction,
  toolActionId,
  type ShortcutMap,
} from '../annotation/shortcuts'
import {
  acceptAssist,
  assistSuggestionFlags,
  getAssistSuggestions,
  listAssistModels,
  rejectAssist,
  suggestClick,
  suggestImage,
  type AssistItem,
  type AssistModelPublic,
  type AssistSuggestion,
} from '../lib/assistApi'
import { AssistBatchModal } from '../components/AssistBatchModal'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { AuthImage } from '../components/AuthImage'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { Modal } from '../components/Modal'
import { RequireProject } from '../components/RequireProject'
import { useAppStore } from '../store/appStore'
import { appAlert, appConfirm, appPrompt } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import { logError } from '../lib/log'
import {
  getStoredAssist,
  getStoredDatasetAssetId,
  getStoredDatasetId,
  setStoredAssistModels,
  setStoredDataset,
  setStoredDatasetAssetId,
  setStoredDatasetVersionId,
} from '../lib/workspaceStorage'

const MEMBER_PAGE_SIZE = 60
const emptyStatusCounts = (): DatasetMemberStatusCounts => ({
  all: 0,
  none: 0,
  draft: 0,
  in_review: 0,
  rejected: 0,
  ready: 0,
  submitted: 0,
})

function normalizeClasses(raw: unknown): DatasetClass[] {
  if (!Array.isArray(raw)) return []
  return raw
    .map((item, i): DatasetClass | null => {
      if (typeof item === 'string') {
        return { id: `legacy-${i}`, name: item, idx: i, color: null }
      }
      if (item && typeof item === 'object') {
        const o = item as Record<string, unknown>
        const id = typeof o.id === 'string' ? o.id : `legacy-${i}`
        const name = typeof o.name === 'string' ? o.name : `class${i}`
        return {
          id,
          name,
          idx: typeof o.idx === 'number' ? o.idx : i,
          color: typeof o.color === 'string' ? o.color : null,
        }
      }
      return null
    })
    .filter((c): c is DatasetClass => c !== null)
}

/** 本地增减 status_counts；ready 与 submitted 保持同步。to 可为 none（纠偏）。 */
function bumpStatusCount(
  c: DatasetMemberStatusCounts,
  from: string | null | undefined,
  to: MemberAnnStatus,
): DatasetMemberStatusCounts {
  const prev: MemberAnnStatus = normalizeAnnStatus(from) ?? 'none'
  if (prev === to) return c
  const next: DatasetMemberStatusCounts = {
    ...c,
    in_review: c.in_review ?? 0,
    rejected: c.rejected ?? 0,
    ready: c.ready ?? c.submitted ?? 0,
  }
  if (prev === 'ready') {
    next.ready = Math.max(0, (next.ready ?? 0) - 1)
    next.submitted = Math.max(0, next.submitted - 1)
  } else if (prev === 'in_review') {
    next.in_review = Math.max(0, (next.in_review ?? 0) - 1)
  } else if (prev === 'rejected') {
    next.rejected = Math.max(0, (next.rejected ?? 0) - 1)
  } else {
    next.none = Math.max(0, next.none - 1)
  }
  if (to === 'ready') {
    next.ready = (next.ready ?? 0) + 1
    next.submitted += 1
  } else if (to === 'in_review') {
    next.in_review = (next.in_review ?? 0) + 1
  } else if (to === 'rejected') {
    next.rejected = (next.rejected ?? 0) + 1
  } else {
    next.none += 1
  }
  return next
}

/** 当前胶片按状态筛时，成员离开/进入该桶则调整分页总数。 */
function membersTotalDeltaForFilter(
  filter: MemberFilter,
  from: MemberAnnStatus,
  to: MemberAnnStatus,
): number {
  if (filter === 'all' || from === to) return 0
  const wasIn = from === filter
  const nowIn = to === filter
  if (wasIn && !nowIn) return -1
  if (!wasIn && nowIn) return 1
  return 0
}

function AnnotateInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)
  const me = useAppStore((s) => s.user)
  const { isOwner, canWrite, isViewerOnly, loading: rolesLoading } =
    useProjectRoles(projectId)
  const [params, setParams] = useSearchParams()
  const versionParam = params.get('version')
  const datasetParam =
    params.get('dataset') ||
    (!versionParam ? getStoredDatasetId() : null)
  /** URL 优先；无 ?asset 时用 dataset.assetId 恢复 */
  const assetParam =
    params.get('asset') ||
    (!versionParam ? getStoredDatasetAssetId() : null)
  const readOnly = Boolean(versionParam)
  /** 版本快照或只读角色：不可改标注 */
  const editLocked = readOnly || isViewerOnly

  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [datasetOptions, setDatasetOptions] = useState<Dataset[]>([])
  const [datasetPickerOpen, setDatasetPickerOpen] = useState(false)
  const { is, run } = useActionPending()
  const [version, setVersion] = useState<Version | null>(null)
  const [snapshotEntries, setSnapshotEntries] = useState<VersionManifestEntry[]>(
    [],
  )
  const [members, setMembers] = useState<DatasetAsset[]>([])
  const [membersTotal, setMembersTotal] = useState(0)
  const [membersPage, setMembersPage] = useState(0)
  const [statusCounts, setStatusCounts] =
    useState<DatasetMemberStatusCounts>(emptyStatusCounts)
  const [index, setIndex] = useState(0)
  const [asset, setAsset] = useState<Asset | null>(null)
  const [lineage, setLineage] = useState<AssetLineage | null>(null)
  const [shapes, setShapes] = useState<AnnotationShape[]>([])
  const [annMeta, setAnnMeta] = useState<Annotation | null>(null)
  const [imageUrl, setImageUrl] = useState<string | null>(null)
  const [activeClassId, setActiveClassId] = useState<string | null>(null)
  const [activeTool, setActiveTool] = useState<AnnotationToolType>('rect')
  const [selectedShape, setSelectedShape] = useState<number | null>(null)
  const [brushWidth, setBrushWidth] = useState(18)
  const [brushMode, setBrushMode] = useState<'paint' | 'erase'>('paint')
  const [assistClickMode, setAssistClickMode] = useState(false)
  const [shortcutMap, setShortcutMap] = useState<ShortcutMap>(() =>
    loadShortcutMap(),
  )
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [assistSuggestion, setAssistSuggestion] =
    useState<AssistSuggestion | null>(null)
  const [assistFlags, setAssistFlags] = useState<Record<string, boolean>>({})
  /** 右侧：标注（类/shapes）| 自动标注（AI） */
  const [sidePanelTab, setSidePanelTab] = useState<'annotate' | 'assist'>(
    'annotate',
  )
  const [batchOpen, setBatchOpen] = useState(false)
  const [detectModels, setDetectModels] = useState<AssistModelPublic[]>([])
  const [segmentModels, setSegmentModels] = useState<AssistModelPublic[]>([])
  const [detectModelId, setDetectModelId] = useState<string>('')
  const [segmentModelId, setSegmentModelId] = useState<string>('')
  /** GroundingDINO 等开放词汇本图/批量提示词 */
  const [groundingPrompt, setGroundingPrompt] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [loadFailed, setLoadFailed] = useState(false)
  const [applying, setApplying] = useState(false)
  const [dirty, setDirty] = useState(false)
  /**
   * 画布类别过滤：空集 = 全部显示（默认）；
   * 非空 = 只显示勾选的类别（仅影响绘制，不删标注）。
   */
  const [canvasClassFilter, setCanvasClassFilter] = useState(
    () => new Set<string>(),
  )
  const [memberFilter, setMemberFilter] = useState<MemberFilter>(() =>
    parseMemberFilter(params.get('filter')),
  )
  /** owner 可切全部；annotator 后端强制 mine；URL ?scope= 优先 */
  const [memberScope, setMemberScope] = useState<'mine' | 'all'>(() =>
    parseMemberScope(params.get('scope')),
  )
  /** owner 按分配人筛：users.id | unassigned | ''=不限；URL ?assignee= */
  const [assigneeFilter, setAssigneeFilter] = useState(
    () => (params.get('assignee') || '').trim(),
  )
  const [projectMembers, setProjectMembers] = useState<ProjectMember[]>([])
  /** 胶片右键菜单 */
  const [filmMenu, setFilmMenu] = useState<{
    memberIndex: number
    x: number
    y: number
  } | null>(null)
  const stripRef = useRef<HTMLDivElement>(null)
  const baselineKeyRef = useRef('')
  const shapesRef = useRef<AnnotationShape[]>([])
  const dirtyRef = useRef(false)
  const leaveGuardBusyRef = useRef(false)
  const selectedShapeRef = useRef<number | null>(null)
  const datasetRef = useRef<Dataset | null>(null)
  const assetRef = useRef<Asset | null>(null)
  const editLockedRef = useRef(editLocked)
  const isOwnerRef = useRef(isOwner)
  const memberFilterRef = useRef<MemberFilter>(memberFilter)
  const undoStackRef = useRef<AnnotationShape[][]>([])
  const redoStackRef = useRef<AnnotationShape[][]>([])
  const clipboardRef = useRef<AnnotationShape | null>(null)
  const pasteCountRef = useRef(0)

  useEffect(() => {
    shapesRef.current = shapes
  }, [shapes])
  useEffect(() => {
    dirtyRef.current = dirty
  }, [dirty])
  useEffect(() => {
    selectedShapeRef.current = selectedShape
  }, [selectedShape])
  useEffect(() => {
    datasetRef.current = dataset
  }, [dataset])
  useEffect(() => {
    assetRef.current = asset
  }, [asset])
  useEffect(() => {
    editLockedRef.current = editLocked
  }, [editLocked])
  useEffect(() => {
    isOwnerRef.current = isOwner
  }, [isOwner])
  useEffect(() => {
    memberFilterRef.current = memberFilter
  }, [memberFilter])

  /** 同步胶片角标、进度计数，以及当前状态筛选下的分页总数。 */
  const applyLocalMemberStatus = useCallback(
    (
      assetId: string,
      nextStatus: MemberAnnStatus,
      prevRaw: string | null | undefined,
      opts?: { shapeItemCount?: number },
    ) => {
      const from: MemberAnnStatus = normalizeAnnStatus(prevRaw) ?? 'none'
      const to = nextStatus
      const shapeN = opts?.shapeItemCount
      setMembers((prev) =>
        prev.map((m) => {
          if (m.asset_id !== assetId) return m
          const next: DatasetAsset = {
            ...m,
            annotation_status: to === 'none' ? null : to,
            annotation_rejected: to === 'rejected',
            reject_reason:
              to === 'rejected' ? m.reject_reason : null,
          }
          if (shapeN !== undefined) {
            // 仅用 length 驱动「无目标」角标；有框时保留已有预览或占位
            next.preview_shapes =
              shapeN === 0
                ? []
                : m.preview_shapes && m.preview_shapes.length > 0
                  ? m.preview_shapes
                  : [{ type: '_' }]
          }
          return next
        }),
      )
      if (from === to) return
      setStatusCounts((c) => bumpStatusCount(c, prevRaw, to))
      const delta = membersTotalDeltaForFilter(
        memberFilterRef.current,
        from,
        to,
      )
      if (delta !== 0) {
        setMembersTotal((t) => Math.max(0, t + delta))
      }
    },
    [],
  )

  useEffect(() => {
    if (editLocked || !projectId) return
    let cancelled = false
    void (async () => {
      try {
        const [det, seg] = await Promise.all([
          listAssistModels('detect'),
          listAssistModels('segment'),
        ])
        if (cancelled) return
        setDetectModels(det.items)
        setSegmentModels(seg.items)
        const stored = getStoredAssist()
        const pick = (
          list: AssistModelPublic[],
          prefer: string | null | undefined,
        ) => {
          if (prefer && list.some((m) => m.id === prefer)) return prefer
          const d = list.find((m) => m.is_default)
          return d?.id || list[0]?.id || ''
        }
        setDetectModelId(pick(det.items, stored?.detectModelId))
        setSegmentModelId(pick(seg.items, stored?.segmentModelId))
      } catch (err) {
        logError('assist_models_list_failed', err, { projectId })
        // 列表失败不阻塞标注主流程；智能标注需后台目录有启用项
        setDetectModels([])
        setSegmentModels([])
        setDetectModelId('')
        setSegmentModelId('')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [editLocked, projectId])

  const applyShapes = useCallback((next: AnnotationShape[], recordHistory: boolean) => {
    if (recordHistory) {
      const prev = cloneShapes(shapesRef.current)
      undoStackRef.current.push(prev)
      if (undoStackRef.current.length > 80) undoStackRef.current.shift()
      redoStackRef.current = []
    }
    shapesRef.current = next
    setShapes(next)
    const dirtyNext = shapesKey(next) !== baselineKeyRef.current
    setDirty(dirtyNext)
    dirtyRef.current = dirtyNext
  }, [])

  const markShapes = useCallback(
    (next: AnnotationShape[]) => {
      applyShapes(next, true)
    },
    [applyShapes],
  )

  const resetShapeHistory = useCallback(() => {
    undoStackRef.current = []
    redoStackRef.current = []
    pasteCountRef.current = 0
  }, [])

  const undoShapes = useCallback(() => {
    if (editLockedRef.current) return
    const prev = undoStackRef.current.pop()
    if (!prev) return
    redoStackRef.current.push(cloneShapes(shapesRef.current))
    applyShapes(prev, false)
    setSelectedShape(null)
  }, [applyShapes])

  const redoShapes = useCallback(() => {
    if (editLockedRef.current) return
    const next = redoStackRef.current.pop()
    if (!next) return
    undoStackRef.current.push(cloneShapes(shapesRef.current))
    applyShapes(next, false)
    setSelectedShape(null)
  }, [applyShapes])

  const copySelected = useCallback(() => {
    if (editLockedRef.current) return
    const sel = selectedShapeRef.current
    const cur = shapesRef.current
    const src =
      sel != null && cur[sel]
        ? cur[sel]
        : cur.length > 0
          ? cur[cur.length - 1]
          : null
    if (!src || src.type === 'classification') {
      appToast.info('没有可复制的几何标注')
      return
    }
    clipboardRef.current = cloneShape(src)
    pasteCountRef.current = 0
    appToast.success('已复制标注')
  }, [])

  const pasteClipboard = useCallback(() => {
    if (editLockedRef.current) return
    const clip = clipboardRef.current
    if (!clip) {
      appToast.info('剪贴板为空')
      return
    }
    pasteCountRef.current += 1
    const n = pasteCountRef.current
    const offset = 12 * n
    const pasted = asNewManualShape(offsetShape(clip, offset, offset))
    const next = [...shapesRef.current, pasted]
    applyShapes(next, true)
    setSelectedShape(next.length - 1)
  }, [applyShapes])

  const toggleClassification = useCallback(
    (classId: string) => {
      if (editLocked) return
      setActiveClassId(classId)
      // 有选中几何：点类 = 改选中项类别（不必重画）
      const sel = selectedShapeRef.current
      if (
        sel != null &&
        activeTool !== 'classification' &&
        shapesRef.current[sel] &&
        shapesRef.current[sel].type !== 'classification'
      ) {
        const cur = shapesRef.current[sel]
        if (cur.classId !== classId) {
          markShapes(
            shapesRef.current.map((s, i) =>
              i === sel ? { ...s, classId } : s,
            ),
          )
        }
        return
      }
      if (activeTool !== 'classification') return
      const cur = shapesRef.current
      const idx = cur.findIndex(
        (s) => s.type === 'classification' && s.classId === classId,
      )
      if (idx >= 0) {
        markShapes(cur.filter((_, i) => i !== idx))
      } else {
        markShapes([...cur, { type: 'classification', classId }])
      }
    },
    [editLocked, activeTool, markShapes],
  )

  const deleteSelectedShape = useCallback(() => {
    if (editLocked) return
    const sel = selectedShapeRef.current
    if (sel != null) {
      markShapes(shapesRef.current.filter((_, i) => i !== sel))
      setSelectedShape(null)
      return
    }
    if (shapesRef.current.length > 0) {
      markShapes(shapesRef.current.slice(0, -1))
    }
  }, [editLocked, markShapes])

  const applyVersionToWorkspace = async () => {
    if (!versionParam || !version) return
    const ok = await appConfirm({
      title: '应用到工作区',
      description:
        `将版本「${version.name}」合并应用到工作区？\n` +
        `· 同图：覆盖工作区标注（变为草稿）\n` +
        `· 快照多出的图：加入工作区\n` +
        `· 工作区多出的图：保留\n` +
        `不会修改该版本快照本身。`,
      confirmLabel: '应用',
    })
    if (!ok) return
    setApplying(true)
    try {
      const r = await api<{
        added: number
        overwritten: number
        skipped: number
        dataset_id: string
      }>(`/v1/versions/${versionParam}/apply-to-workspace`, { method: 'POST' })
      setStoredDataset({ id: r.dataset_id, name: '' }, { projectId })
      setStoredDatasetVersionId(null, {
        projectId,
        datasetId: r.dataset_id,
      })
      appToast.success(
        `已应用到工作区：新增 ${r.added} · 覆盖 ${r.overwritten}` +
          (r.skipped ? ` · 跳过 ${r.skipped}` : '') +
          '，可点「打开工作区」继续编辑',
      )
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setApplying(false)
    }
  }

  const enabledTypes = useMemo(() => {
    if (readOnly && version) {
      return (version.enabled_annotation_types as string[]) ?? ['rect']
    }
    return dataset?.enabled_annotation_types ?? ['rect']
  }, [readOnly, version, dataset])

  const tools = useMemo(
    () => resolveToolbarTools(enabledTypes),
    [enabledTypes],
  )

  const classes: DatasetClass[] = useMemo(() => {
    if (readOnly && version) return normalizeClasses(version.classes)
    return normalizeClasses(dataset?.classes)
  }, [readOnly, version, dataset])

  /** 本图几何标注用到的类别（不含整图 classification），供画布显隐勾选 */
  const canvasClassOptions = useMemo(() => {
    const seen = new Set<string>()
    const out: { id: string; name: string; color: string; index: number }[] = []
    for (const s of shapes) {
      if (s.type === 'classification') continue
      if (seen.has(s.classId)) continue
      seen.add(s.classId)
      const idx = classes.findIndex((c) => c.id === s.classId)
      const cls = idx >= 0 ? classes[idx] : undefined
      out.push({
        id: s.classId,
        name: cls?.name ?? s.classId.slice(0, 8),
        color: classColorCss(cls, idx >= 0 ? idx : out.length),
        index: idx >= 0 ? idx : out.length,
      })
    }
    out.sort((a, b) => a.index - b.index)
    return out
  }, [shapes, classes])

  const canvasHiddenClassIds = useMemo(() => {
    if (canvasClassFilter.size === 0) return new Set<string>()
    const hidden = new Set<string>()
    for (const s of shapes) {
      if (s.type === 'classification') continue
      if (!canvasClassFilter.has(s.classId)) hidden.add(s.classId)
    }
    return hidden
  }, [canvasClassFilter, shapes])

  const toggleCanvasClassFilter = useCallback((classId: string) => {
    setCanvasClassFilter((prev) => {
      const next = new Set(prev)
      if (next.has(classId)) next.delete(classId)
      else next.add(classId)
      return next
    })
  }, [])

  const showAllCanvasClasses = useCallback(() => {
    setCanvasClassFilter(new Set())
  }, [])

  useEffect(() => {
    if (selectedShape == null) return
    const s = shapes[selectedShape]
    if (
      s &&
      s.type !== 'classification' &&
      canvasHiddenClassIds.has(s.classId)
    ) {
      setSelectedShape(null)
    }
  }, [canvasHiddenClassIds, selectedShape, shapes])

  const detectIsGrounding = useMemo(() => {
    const m = detectModels.find((x) => x.id === detectModelId)
    const xt = (m?.xal_type || '').toLowerCase()
    return xt === 'grounding_dino' || xt === 'wevisone_vl'
  }, [detectModels, detectModelId])

  const defaultGroundingPrompt = useMemo(
    () =>
      classes
        .map((c) => c.name.trim())
        .filter(Boolean)
        .join(' . '),
    [classes],
  )

  useEffect(() => {
    if (!classes.length) {
      setActiveClassId(null)
      return
    }
    setActiveClassId((prev) =>
      prev && classes.some((c) => c.id === prev) ? prev : classes[0].id,
    )
  }, [classes])

  useEffect(() => {
    if (!detectIsGrounding) return
    setGroundingPrompt((prev) =>
      prev.trim() ? prev : defaultGroundingPrompt,
    )
  }, [detectIsGrounding, defaultGroundingPrompt])

  useEffect(() => {
    if (!projectId || readOnly) return
    let cancelled = false
    ;(async () => {
      try {
        const list = await api<Dataset[]>(`/v1/projects/${projectId}/datasets`)
        if (!cancelled) setDatasetOptions(list)
      } catch (err) {
        logError('annotate_datasets_list_failed', err, { projectId })
        if (!cancelled) appToast.error(formatError(err))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, readOnly])

  const titleName = readOnly
    ? version?.name ?? '版本'
    : dataset?.name ?? '数据集'

  const memberStatusAt = useCallback(
    (i: number): MemberAnnStatus => {
      if (readOnly) {
        const norm = normalizeAnnStatus(snapshotEntries[i]?.annotationStatus)
        if (norm) return norm
        // 快照里有框也视为已有标注，不进「未处理」
        const items = snapshotEntries[i]?.shapes?.items
        if (items && items.length > 0) return 'ready'
        return 'none'
      }
      if (i === index && (dirty || shapes.length > 0)) {
        const m = members[i]
        const norm = normalizeAnnStatus(m?.annotation_status)
        if (norm) return norm
      }
      return normalizeAnnStatus(members[i]?.annotation_status) ?? 'none'
    },
    [members, readOnly, snapshotEntries, dirty, index, shapes.length],
  )

  const reviewModeOn = dataset?.review_mode === 'on'
  /** 审核开且非负责人：主操作是交审；负责人自己标注直接提交就绪（免自审） */
  const needsPeerReview = reviewModeOn && !isOwner

  const progress = useMemo(
    () => ({
      total: statusCounts.all || membersTotal,
      ready: statusCounts.ready ?? statusCounts.submitted,
      in_review: statusCounts.in_review ?? 0,
      rejected: statusCounts.rejected ?? 0,
      unlabeled: statusCounts.none,
    }),
    [statusCounts, membersTotal],
  )

  const membersPageCount = Math.max(
    1,
    Math.ceil(Math.max(membersTotal, 1) / MEMBER_PAGE_SIZE),
  )

  const filterMatchesStatus = useCallback(
    (filter: MemberFilter | 'submitted', s: MemberAnnStatus): boolean => {
      if (filter === 'all') return true
      if (filter === 'todo_annotate') {
        return s === 'none'
      }
      if (filter === 'rejected') {
        return s === 'rejected'
      }
      // 兼容旧筛选值 submitted → ready
      const want: MemberFilter = filter === 'submitted' ? 'ready' : filter
      return s === want
    },
    [],
  )

  /** 服务端已按 ann_status 拉页；本地再筛一层，避免刚改状态后胶片短暂错乱。 */
  const filteredMemberIndices = useMemo(() => {
    return members.map((_, i) => i).filter((i) => {
      const s = memberStatusAt(i)
      return filterMatchesStatus(memberFilter, s)
    })
  }, [members, memberFilter, memberStatusAt, filterMatchesStatus])

  useEffect(() => {
    if (tools.length === 0) return
    if (!tools.some((t) => t.type === activeTool)) {
      setActiveTool(tools[0].type)
    }
  }, [tools, activeTool])

  const loadContent = useCallback(async (assetId: string) => {
    // 内网 content 免 Token，直链即可（勿再整包 blob）
    setImageUrl(assetContentUrl(assetId))
  }, [])

  const showMember = useCallback(
    async (opts: {
      dsId: string | null
      verId: string | null
      mem: DatasetAsset[]
      entries: VersionManifestEntry[]
      idx: number
    }) => {
      const { dsId, verId, mem, entries, idx } = opts
      if (mem.length === 0) {
        setAsset(null)
        setShapes([])
        setAnnMeta(null)
        setAssistSuggestion(null)
        setLineage(null)
        setImageUrl(null)
        baselineKeyRef.current = ''
        setDirty(false)
        dirtyRef.current = false
        resetShapeHistory()
        return
      }
      const safe = Math.max(0, Math.min(idx, mem.length - 1))
      setIndex(safe)
      const member = mem[safe]
      const nextParams: Record<string, string> = { asset: member.asset_id }
      if (verId) nextParams.version = verId
      if (dsId) nextParams.dataset = dsId
      setParams(nextParams, { replace: true })
      if (dsId && projectId) {
        setStoredDatasetAssetId(member.asset_id, {
          projectId,
          datasetId: dsId,
        })
        setStoredDatasetVersionId(verId, { projectId, datasetId: dsId })
      }

      if (verId) {
        const entry = entries[safe]
        const [a, lin] = await Promise.all([
          api<Asset>(`/v1/assets/${member.asset_id}`),
          api<AssetLineage>(`/v1/assets/${member.asset_id}/lineage`),
        ])
        const loaded = parseAnnotationItems(entry?.shapes?.items)
        setAsset(a)
        setLineage(lin)
        setAnnMeta({
          dataset_id: dsId || '',
          asset_id: member.asset_id,
          shapes: { format: 'xyxy_abs', items: loaded },
          status: entry?.annotationStatus || 'ready',
          rejected_at: entry?.rejectedAt ?? null,
          rejected_by: entry?.rejectedBy ?? null,
          reject_reason: entry?.rejectReason ?? null,
          annotated_at: entry?.annotatedAt ?? null,
          annotated_by: entry?.annotatedBy ?? null,
          approved_at: entry?.approvedAt ?? null,
          approved_by: entry?.approvedBy ?? null,
          updated_by: '',
          updated_at: entry?.annotatedAt ?? null,
        })
        setShapes(loaded)
        shapesRef.current = loaded
        baselineKeyRef.current = shapesKey(loaded)
        setSelectedShape(null)
        setAssistSuggestion(null)
        setDirty(false)
        dirtyRef.current = false
        resetShapeHistory()
        await loadContent(member.asset_id)
        return
      }

      if (!dsId) return
      const [a, ann, lin, sug] = await Promise.all([
        api<Asset>(`/v1/assets/${member.asset_id}`),
        api<Annotation>(
          `/v1/datasets/${dsId}/assets/${member.asset_id}/annotation`,
        ),
        api<AssetLineage>(`/v1/assets/${member.asset_id}/lineage`),
        getAssistSuggestions(dsId, member.asset_id).catch((err) => {
          logError('assist_suggestions_load_failed', err, {
            datasetId: dsId,
            assetId: member.asset_id,
          })
          return null
        }),
      ])
      const loaded = parseAnnotationItems(ann.shapes?.items)
      setAnnMeta(ann)
      // 与库中真实标注对齐：列表状态可能滞后；有记录/有框时同步到 members + 进度
      // GET 无记录时 updated_at=null → 仍视为未处理
      const syncedStatus: MemberAnnStatus =
        ann.updated_at != null || loaded.length > 0
          ? normalizeAnnStatus(ann.status) ?? 'ready'
          : 'none'
      applyLocalMemberStatus(
        member.asset_id,
        syncedStatus,
        member.annotation_status,
      )
      if (syncedStatus === 'rejected') {
        setMembers((prev) =>
          prev.map((m) =>
            m.asset_id === member.asset_id
              ? {
                  ...m,
                  reject_reason: ann.reject_reason ?? null,
                  annotation_rejected: true,
                }
              : m,
          ),
        )
      }
      setAsset(a)
      setLineage(lin)
      setShapes(loaded)
      shapesRef.current = loaded
      baselineKeyRef.current = shapesKey(loaded)
      setSelectedShape(null)
      setAssistSuggestion(sug)
      setSidePanelTab(
        sug && sug.items.length > 0 ? 'assist' : 'annotate',
      )
      setDirty(false)
      dirtyRef.current = false
      resetShapeHistory()
      await loadContent(member.asset_id)
    },
    [
      setParams,
      loadContent,
      projectId,
      resetShapeHistory,
      applyLocalMemberStatus,
    ],
  )

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      if (!versionParam && !datasetParam) {
        setLoading(false)
        return
      }
      // 工作区需等角色就绪，才能按 owner/mine 拉成员列表
      if (!versionParam && rolesLoading) return
      setLoading(true)
    setLoadFailed(false)
      try {
        if (versionParam) {
          const qs = new URLSearchParams()
          qs.set('ann_status', 'all')
          qs.set('limit', String(MEMBER_PAGE_SIZE))
          qs.set('offset', '0')
          if (assetParam) qs.set('focus_asset_id', assetParam)
          const [ver, manifest] = await Promise.all([
            api<Version>(`/v1/versions/${versionParam}`),
            api<VersionManifest>(
              `/v1/versions/${versionParam}/manifest?${qs}`,
            ),
          ])
          if (cancelled) return
          setVersion(ver)
          setDataset(null)
          const entries = manifest.entries ?? []
          setSnapshotEntries(entries)
          const mem: DatasetAsset[] = entries.map((e) => ({
            asset_id: e.assetId,
            split: e.split,
            media_kind: e.mediaKind,
            filename: e.filename,
          }))
          setMembers(mem)
          setMembersTotal(manifest.total ?? entries.length)
          setMembersPage(
            Math.floor((manifest.offset ?? 0) / MEMBER_PAGE_SIZE),
          )
          if (manifest.status_counts) {
            setStatusCounts(manifest.status_counts)
          }
          // 版本浏览：校验所属数据集是否在当前项目
          try {
            const dsOfVer = await api<Dataset>(
              `/v1/datasets/${ver.dataset_id}`,
            )
            if (projectId && dsOfVer.project_id !== projectId) {
              setStoredDataset(null, { projectId })
              setVersion(null)
              setMembers([])
              setMembersTotal(0)
              setParams({}, { replace: true })
              setLoadFailed(true)
              appToast.error('该版本不属于当前项目')
              return
            }
            setStoredDataset(
              { id: dsOfVer.id, name: dsOfVer.name },
              { projectId },
            )
          } catch (e) {
            // 未校验归属则禁止写入 storage，避免把猜测当真相
            setStoredDataset(null, { projectId })
            appToast.error(formatError(e))
          }
          let idx = 0
          if (assetParam) {
            const found = mem.findIndex((m) => m.asset_id === assetParam)
            if (found >= 0) idx = found
          }
          await showMember({
            dsId: ver.dataset_id,
            verId: versionParam,
            mem,
            entries,
            idx,
          })
        } else if (datasetParam) {
          setVersion(null)
          setSnapshotEntries([])
          const ds = await api<Dataset>(`/v1/datasets/${datasetParam}`)
          if (cancelled) return
          if (projectId && ds.project_id !== projectId) {
            setStoredDataset(null, { projectId })
            setDataset(null)
            setMembers([])
            setParams({}, { replace: true })
            setLoadFailed(true)
            appToast.error('该数据集不属于当前项目，请从数据集页重新打开')
            return
          }
          const urlFilter = parseMemberFilter(params.get('filter'))
          const urlAssignee = (params.get('assignee') || '').trim()
          // 带 assignee 时视为看「全部」里某人的图，勿再 mine
          const urlScope = urlAssignee
            ? 'all'
            : parseMemberScope(params.get('scope'))
          setMemberFilter(urlFilter)
          setMemberScope(urlScope)
          setAssigneeFilter(urlAssignee)
          const scopeMine = !isOwner || urlScope === 'mine'
          const qs = new URLSearchParams()
          if (scopeMine) qs.set('mine', '1')
          else if (isOwner && urlAssignee) qs.set('assignee', urlAssignee)
          qs.set('ann_status', urlFilter === 'all' ? 'all' : urlFilter)
          qs.set('limit', String(MEMBER_PAGE_SIZE))
          qs.set('offset', '0')
          if (assetParam) qs.set('focus_asset_id', assetParam)
          const page = await api<DatasetAssetsPage>(
            `/v1/datasets/${datasetParam}/assets?${qs}`,
          )
          if (cancelled) return
          setDataset(ds)
          setMembers(page.items)
          setMembersTotal(page.total)
          setMembersPage(Math.floor(page.offset / MEMBER_PAGE_SIZE))
          setStatusCounts(page.status_counts)
          setStoredDataset({ id: ds.id, name: ds.name }, { projectId })
          let idx = 0
          if (assetParam) {
            const found = page.items.findIndex((m) => m.asset_id === assetParam)
            if (found >= 0) idx = found
          }
          await showMember({
            dsId: datasetParam,
            verId: null,
            mem: page.items,
            entries: [],
            idx,
          })
        }
      } catch (e) {
        if (!cancelled) {
          setLoadFailed(true)
          appToast.error(formatError(e))
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
    // 仅归属范围变化重拉；filter 由 applyFilmStatusFilter 拉取，URL 深链在进集时读入
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    datasetParam,
    versionParam,
    projectId,
    memberScope,
    assigneeFilter,
    me?.id,
    isOwner,
    rolesLoading,
  ])

  useEffect(() => {
    if (!projectId || !isOwner || editLocked) {
      setProjectMembers([])
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const rows = await api<ProjectMember[]>(
          `/v1/projects/${projectId}/members`,
        )
        if (!cancelled) setProjectMembers(rows)
      } catch (err) {
        logError('annotate_project_members_failed', err)
        if (!cancelled) setProjectMembers([])
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, isOwner, editLocked])

  const save = async (
    status: AnnStatus = 'ready',
    opts?: { silent?: boolean; items?: AnnotationShape[] },
  ): Promise<boolean> => {
    if (editLocked || !dataset || !asset) return false
    const items = opts?.items ?? shapes
    setSaving(true)
    try {
      const saved = await api<Annotation>(
        `/v1/datasets/${dataset.id}/assets/${asset.id}/annotation`,
        {
          method: 'PUT',
          body: JSON.stringify({
            shapes: { format: 'xyxy_abs', items },
            status,
          }),
        },
      )
      const loaded = parseAnnotationItems(saved.shapes?.items)
      setShapes(loaded)
      shapesRef.current = loaded
      setAnnMeta(saved)
      baselineKeyRef.current = shapesKey(loaded)
      setDirty(false)
      dirtyRef.current = false
      const aid = asset.id
      const prevStatus = members.find((m) => m.asset_id === aid)?.annotation_status
      applyLocalMemberStatus(aid, status, prevStatus, {
        shapeItemCount: items.length,
      })
      const doneLabel =
        status === 'ready'
          ? items.length === 0
            ? '已标为无目标'
            : '已就绪'
          : status === 'in_review'
            ? '已交审'
            : status === 'rejected'
              ? '已标为驳回待改'
              : '已保存'
      if (!opts?.silent) {
        appToast.success(doneLabel)
      } else if (status === 'ready' || status === 'in_review') {
        appToast.success(`已随切图${status === 'ready' ? '就绪' : '交审'}`)
      } else {
        appToast.success('已自动保存')
      }
      return true
    } catch (e) {
      appToast.error(formatError(e))
      return false
    } finally {
      setSaving(false)
    }
  }

  /** 切图：有改动则按审核模式推进到目标态，无需再点主按钮。 */
  const flushOnNavigate = async (): Promise<boolean> => {
    if (editLocked || !dirtyRef.current) return true
    if (!dataset || !asset) return true
    return save(
      completeStatusForMode(dataset.review_mode, { asOwner: isOwner }),
      {
        silent: true,
        items: shapesRef.current,
      },
    )
  }

  /**
   * 离开标注台 / 切换数据集：未提交时先弹框，确认后再提交；
   * 取消或提交失败则留在当前页。
   */
  const ensureSubmittedBeforeLeave = async (): Promise<boolean> => {
    if (editLockedRef.current || !dirtyRef.current) return true
    const ds = datasetRef.current
    const a = assetRef.current
    if (!ds || !a) return true
    const confirmed = await appConfirm({
      title: '尚未提交',
      description:
        '当前图片有未提交的标注改动。请先提交后再离开；取消则留在本页。',
      confirmLabel: '提交并离开',
    })
    if (!confirmed) return false
    const ok = await save(
      completeStatusForMode(ds.review_mode, { asOwner: isOwnerRef.current }),
      { silent: true, items: shapesRef.current },
    )
    if (!ok) {
      await appAlert({
        title: '提交失败',
        description: '未能提交成功，请检查后重试，或留在本页继续编辑。',
      })
      return false
    }
    return true
  }

  /** 工作区切换数据集：先确认提交未保存，立刻进 loading，再写 storage + URL（换 id 清空 asset/version 子树）。 */
  const switchWorkspaceDataset = async (nextId: string) => {
    if (!projectId || !nextId || readOnly) return
    if (nextId === datasetParam) {
      setDatasetPickerOpen(false)
      return
    }
    const ok = await ensureSubmittedBeforeLeave()
    if (!ok) return
    const meta = datasetOptions.find((d) => d.id === nextId)
    const name = meta?.name || ''
    setDatasetPickerOpen(false)
    // 先卸掉当前画布，避免慢请求期间仍显示旧集内容
    setLoading(true)
    setLoadFailed(false)
    setDataset(null)
    setVersion(null)
    setSnapshotEntries([])
    setMembers([])
    setMembersTotal(0)
    setMembersPage(0)
    setStatusCounts(emptyStatusCounts())
    setIndex(0)
    setAsset(null)
    setLineage(null)
    setShapes([])
    setAnnMeta(null)
    setImageUrl(null)
    setSelectedShape(null)
    baselineKeyRef.current = ''
    setDirty(false)
    dirtyRef.current = false
    setStoredDataset({ id: nextId, name }, { projectId })
    setParams({ dataset: nextId }, { replace: true })
  }

  const datasetSelectBusy = is('switch-dataset') || saving || loading

  const renderDatasetTrigger = (label: string) => (
    <button
      type="button"
      className="lt-btn lt-annotate-dataset-trigger"
      disabled={datasetSelectBusy}
      aria-haspopup="dialog"
      aria-expanded={datasetPickerOpen}
      aria-busy={datasetSelectBusy || undefined}
      title={loading ? '正在加载数据集…' : '打开弹层切换数据集'}
      onClick={() => setDatasetPickerOpen(true)}
    >
      <span className="lt-annotate-dataset-trigger-name">{label}</span>
      <span className="lt-annotate-dataset-trigger-caret" aria-hidden>
        ▾
      </span>
    </button>
  )

  const shortcutsModal = (
    <ShortcutsModal
      open={shortcutsOpen}
      map={shortcutMap}
      onClose={() => setShortcutsOpen(false)}
      onChange={setShortcutMap}
    />
  )

  const datasetPickerModal =
    !readOnly ? (
      <Modal
        open={datasetPickerOpen}
        title="切换数据集"
        onClose={() => {
          if (!is('switch-dataset')) setDatasetPickerOpen(false)
        }}
        wide
        footer={
          <div
            style={{
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              justifyContent: 'flex-end',
            }}
          >
            <Link
              to={
                datasetParam
                  ? pp(`/datasets?dataset=${datasetParam}`)
                  : pp('/datasets')
              }
              className="lt-btn"
              onClick={() => setDatasetPickerOpen(false)}
            >
              前往数据集页
            </Link>
            <button
              type="button"
              className="lt-btn"
              disabled={is('switch-dataset')}
              onClick={() => setDatasetPickerOpen(false)}
            >
              取消
            </button>
          </div>
        }
      >
        {datasetOptions.length === 0 ? (
          <p style={{ margin: 0, color: 'var(--lt-fg-muted)' }}>
            本项目暂无数据集，请先前往数据集页创建。
          </p>
        ) : (
          <ul className="lt-annotate-dataset-picker">
            {datasetOptions.map((d) => {
              const current = d.id === datasetParam
              const ready = d.ready_count ?? d.submitted_count ?? 0
              const total = d.member_count ?? 0
              return (
                <li key={d.id}>
                  <button
                    type="button"
                    className={
                      current
                        ? 'lt-annotate-dataset-picker-item current'
                        : 'lt-annotate-dataset-picker-item'
                    }
                    disabled={datasetSelectBusy || current}
                    onClick={() => {
                      void run('switch-dataset', async () => {
                        await switchWorkspaceDataset(d.id)
                      })
                    }}
                  >
                    <span className="lt-annotate-dataset-picker-name">
                      {d.name}
                      {current ? (
                        <span className="lt-annotate-dataset-picker-badge">
                          当前
                        </span>
                      ) : null}
                    </span>
                    <span className="lt-annotate-dataset-picker-meta mono">
                      {ready}/{total} 就绪
                      {d.classes.length
                        ? ` · ${d.classes.length} 类`
                        : ' · 未启用类别'}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </Modal>
    ) : null

  /** 关页/刷新：尽力保存未保存改动（与切图一致，免最后一张再点主按钮）。 */
  const flushSubmitKeepalive = () => {
    if (editLockedRef.current || !dirtyRef.current) return
    const ds = datasetRef.current
    const a = assetRef.current
    if (!ds || !a) return
    const token = getToken()
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    if (token) headers.Authorization = `Bearer ${token}`
    void fetch(`/api/v1/datasets/${ds.id}/assets/${a.id}/annotation`, {
      method: 'PUT',
      headers,
      body: JSON.stringify({
        shapes: { format: 'xyxy_abs', items: shapesRef.current },
        status: completeStatusForMode(ds.review_mode, {
          asOwner: isOwnerRef.current,
        }),
      }),
      keepalive: true,
    })
  }

  useEffect(() => {
    const onLeave = () => flushSubmitKeepalive()
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (!dirtyRef.current || editLockedRef.current) return
      flushSubmitKeepalive()
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('pagehide', onLeave)
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => {
      window.removeEventListener('pagehide', onLeave)
      window.removeEventListener('beforeunload', onBeforeUnload)
      // SPA 内跳转离开标注台时 beforeunload 不触发；若已通过弹框提交则 dirty=false，此处为空操作
      flushSubmitKeepalive()
    }
  }, [])

  /** SPA 内点链接/返回键离开标注台：未提交则弹框，提交成功再放行。同页改 query（切图/筛选）不拦。 */
  const leaveBlocker = useBlocker(({ currentLocation, nextLocation }) => {
    if (editLockedRef.current || !dirtyRef.current) return false
    return currentLocation.pathname !== nextLocation.pathname
  })

  useEffect(() => {
    if (leaveBlocker.state !== 'blocked') return
    if (leaveGuardBusyRef.current) return
    leaveGuardBusyRef.current = true
    void (async () => {
      try {
        const ok = await ensureSubmittedBeforeLeave()
        if (ok) leaveBlocker.proceed?.()
        else leaveBlocker.reset?.()
      } finally {
        leaveGuardBusyRef.current = false
      }
    })()
  }, [leaveBlocker])

  const applyManifestPage = useCallback((manifest: VersionManifest) => {
    const entries = manifest.entries ?? []
    setSnapshotEntries(entries)
    const mem: DatasetAsset[] = entries.map((e) => ({
      asset_id: e.assetId,
      split: e.split,
      media_kind: e.mediaKind,
      filename: e.filename,
    }))
    setMembers(mem)
    setMembersTotal(manifest.total ?? entries.length)
    setMembersPage(Math.floor((manifest.offset ?? 0) / MEMBER_PAGE_SIZE))
    if (manifest.status_counts) setStatusCounts(manifest.status_counts)
    return { mem, entries }
  }, [])

  const fetchMembersPage = useCallback(
    async (
      pageIndex: number,
      opts?: { focusAssetId?: string | null; annStatus?: MemberFilter },
    ): Promise<{
      mem: DatasetAsset[]
      entries: VersionManifestEntry[]
    } | null> => {
      const ann = opts?.annStatus ?? memberFilter
      if (readOnly && versionParam) {
        const qs = new URLSearchParams()
        qs.set('ann_status', ann)
        qs.set('limit', String(MEMBER_PAGE_SIZE))
        qs.set('offset', String(pageIndex * MEMBER_PAGE_SIZE))
        if (opts?.focusAssetId) qs.set('focus_asset_id', opts.focusAssetId)
        const manifest = await api<VersionManifest>(
          `/v1/versions/${versionParam}/manifest?${qs}`,
        )
        return applyManifestPage(manifest)
      }
      if (!dataset?.id || readOnly) return null
      const scopeMine = !isOwner || memberScope === 'mine'
      const qs = new URLSearchParams()
      if (scopeMine) qs.set('mine', '1')
      else if (isOwner && assigneeFilter) qs.set('assignee', assigneeFilter)
      qs.set('ann_status', ann)
      qs.set('limit', String(MEMBER_PAGE_SIZE))
      qs.set('offset', String(pageIndex * MEMBER_PAGE_SIZE))
      if (opts?.focusAssetId) qs.set('focus_asset_id', opts.focusAssetId)
      const page = await api<DatasetAssetsPage>(
        `/v1/datasets/${dataset.id}/assets?${qs}`,
      )
      setMembers(page.items)
      setMembersTotal(page.total)
      setMembersPage(Math.floor(page.offset / MEMBER_PAGE_SIZE))
      setStatusCounts(page.status_counts)
      return { mem: page.items, entries: [] }
    },
    [
      dataset?.id,
      readOnly,
      isOwner,
      memberScope,
      assigneeFilter,
      memberFilter,
      versionParam,
      applyManifestPage,
    ],
  )

  const applyFilmStatusFilter = async (next: MemberFilter) => {
    if (!dataset && !versionParam) return
    setMemberFilter(next)
    setParams(
      (prev) => {
        const n = new URLSearchParams(prev)
        if (next === 'all') n.delete('filter')
        else n.set('filter', next)
        return n
      },
      { replace: true },
    )
    setLoading(true)
    try {
      const ok = await flushOnNavigate()
      if (!ok) return
      const page = await fetchMembersPage(0, { annStatus: next })
      if (!page) return
      if (page.mem.length === 0) {
        setMembers([])
        setMembersTotal(0)
        setMembersPage(0)
        return
      }
      const keepIdx = page.mem.findIndex((m) => m.asset_id === asset?.id)
      await showMember({
        dsId: dataset?.id ?? version?.dataset_id ?? null,
        verId: versionParam,
        mem: page.mem,
        entries: readOnly ? page.entries : [],
        idx: keepIdx >= 0 ? keepIdx : 0,
      })
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  /** 将胶片条滚到指定成员（双 rAF 等列表先绘完，翻页后 index 不变也能对准）。 */
  const scrollFilmstripToMember = (memberIndex: number) => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const strip = stripRef.current
        if (!strip) return
        const el = strip.querySelector<HTMLElement>(
          `[data-member-index="${memberIndex}"]`,
        )
        if (!el) return
        // 只用胶片条自身滚动；scrollIntoView 会连带滚动画布祖先
        const vertical = strip.scrollHeight > strip.clientHeight + 4
        if (vertical) {
          const top =
            el.offsetTop - (strip.clientHeight - el.clientHeight) / 2
          strip.scrollTo({ top: Math.max(0, top), behavior: 'smooth' })
        } else {
          const left =
            el.offsetLeft - (strip.clientWidth - el.clientWidth) / 2
          strip.scrollTo({ left: Math.max(0, left), behavior: 'smooth' })
        }
      })
    })
  }

  const goTo = async (
    next: number,
    opts?: { scrollFilm?: boolean },
  ) => {
    if (members.length === 0) return
    if (next < 0 || next >= members.length) return
    if (next === index && asset) return
    setLoading(true)
    try {
      const ok = await flushOnNavigate()
      if (!ok) return
      await showMember({
        dsId: dataset?.id ?? version?.dataset_id ?? null,
        verId: versionParam,
        mem: members,
        entries: snapshotEntries,
        idx: next,
      })
      // 默认跟随滚动（上一张/下一张/快捷键）；点胶片条传 scrollFilm:false
      if (opts?.scrollFilm !== false) {
        scrollFilmstripToMember(next)
      }
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  /** 在当前筛选结果内的位置；不在筛选中则为 -1 */
  const filterPos = useMemo(
    () => filteredMemberIndices.indexOf(index),
    [filteredMemberIndices, index],
  )
  const canGoPrevInFilter =
    filterPos > 0 ||
    (filterPos < 0 && filteredMemberIndices.some((i) => i < index)) ||
    membersPage > 0
  const canGoNextInFilter =
    (filterPos >= 0 && filterPos < filteredMemberIndices.length - 1) ||
    (filterPos < 0 && filteredMemberIndices.some((i) => i > index)) ||
    (membersPage + 1) * MEMBER_PAGE_SIZE < membersTotal

  /** 上一张/下一张：本页筛选内翻；到边则翻成员页 */
  const go = async (delta: number) => {
    const list = filteredMemberIndices
    if (list.length === 0 && readOnly) return
    const pos = list.indexOf(index)
    if (pos >= 0) {
      const nextPos = pos + delta
      if (nextPos >= 0 && nextPos < list.length) {
        await goTo(list[nextPos])
        return
      }
    } else if (list.length > 0) {
      if (delta > 0) {
        const next = list.find((i) => i > index)
        if (next != null) {
          await goTo(next)
          return
        }
      } else {
        let prev: number | undefined
        for (let k = list.length - 1; k >= 0; k--) {
          if (list[k] < index) {
            prev = list[k]
            break
          }
        }
        if (prev != null) {
          await goTo(prev)
          return
        }
      }
    }
    const nextPage = membersPage + (delta > 0 ? 1 : -1)
    if (nextPage < 0 || nextPage * MEMBER_PAGE_SIZE >= membersTotal) return
    setLoading(true)
    try {
      const ok = await flushOnNavigate()
      if (!ok) return
      const page = await fetchMembersPage(nextPage)
      if (!page || page.mem.length === 0) return
      const idx = delta > 0 ? 0 : page.mem.length - 1
      await showMember({
        dsId: dataset?.id ?? version?.dataset_id ?? null,
        verId: versionParam,
        mem: page.mem,
        entries: readOnly ? page.entries : [],
        idx,
      })
      scrollFilmstripToMember(idx)
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  const goNextUnlabeled = async () => {
    if (readOnly) {
      if (members.length === 0) return
      for (let i = index + 1; i < members.length; i++) {
        if (memberStatusAt(i) === 'none') {
          await goTo(i)
          return
        }
      }
      for (let i = 0; i < index; i++) {
        if (memberStatusAt(i) === 'none') {
          await goTo(i)
          return
        }
      }
      appToast.info('没有未标注的图片了')
      return
    }
    if (!dataset || statusCounts.none === 0) {
      appToast.info('没有未标注的图片了')
      return
    }
    const focusUnlabeled = async (targetId: string) => {
      setLoading(true)
      try {
        const ok = await flushOnNavigate()
        if (!ok) return
        setMemberFilter('none')
        const page = await fetchMembersPage(0, {
          focusAssetId: targetId,
          annStatus: 'none',
        })
        if (!page || page.mem.length === 0) {
          appToast.info('没有未标注的图片了')
          return
        }
        const idx = page.mem.findIndex((m) => m.asset_id === targetId)
        const at = idx >= 0 ? idx : 0
        await showMember({
          dsId: dataset.id,
          verId: null,
          mem: page.mem,
          entries: [],
          idx: at,
        })
        scrollFilmstripToMember(at)
      } catch (e) {
        appToast.error(formatError(e))
      } finally {
        setLoading(false)
      }
    }

    // 本页先找；切到「未处理」筛选时必须重拉，避免 membersTotal 仍是「全部」
    for (let i = index + 1; i < members.length; i++) {
      if (memberStatusAt(i) === 'none') {
        if (memberFilter === 'none') {
          await goTo(i)
        } else {
          await focusUnlabeled(members[i].asset_id)
        }
        return
      }
    }
    for (let i = 0; i < index; i++) {
      if (memberStatusAt(i) === 'none') {
        if (memberFilter === 'none') {
          await goTo(i)
        } else {
          await focusUnlabeled(members[i].asset_id)
        }
        return
      }
    }
    setLoading(true)
    try {
      const ok = await flushOnNavigate()
      if (!ok) return
      const scopeMine = !isOwner || memberScope === 'mine'
      const findQs = new URLSearchParams()
      if (scopeMine) findQs.set('mine', '1')
      else if (isOwner && assigneeFilter) findQs.set('assignee', assigneeFilter)
      findQs.set('ann_status', 'none')
      findQs.set('limit', '1')
      findQs.set('offset', '0')
      const found = await api<DatasetAssetsPage>(
        `/v1/datasets/${dataset.id}/assets?${findQs}`,
      )
      const targetId = found.items[0]?.asset_id
      if (!targetId) {
        appToast.info('没有未标注的图片了')
        return
      }
      if (targetId === asset?.id) {
        appToast.info('没有未标注的图片了')
        return
      }
      setMemberFilter('none')
      const page = await fetchMembersPage(0, {
        focusAssetId: targetId,
        annStatus: 'none',
      })
      if (!page || page.mem.length === 0) {
        appToast.info('没有未标注的图片了')
        return
      }
      const idx = page.mem.findIndex((m) => m.asset_id === targetId)
      const at = idx >= 0 ? idx : 0
      await showMember({
        dsId: dataset.id,
        verId: null,
        mem: page.mem,
        entries: [],
        idx: at,
      })
      scrollFilmstripToMember(at)
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  const goMembersFilmPage = async (pageIndex: number) => {
    if (!dataset && !versionParam) return
    setLoading(true)
    try {
      const ok = await flushOnNavigate()
      if (!ok) return
      const page = await fetchMembersPage(pageIndex)
      if (!page || page.mem.length === 0) return
      await showMember({
        dsId: dataset?.id ?? version?.dataset_id ?? null,
        verId: versionParam,
        mem: page.mem,
        entries: readOnly ? page.entries : [],
        idx: 0,
      })
      scrollFilmstripToMember(0)
    } catch (e) {
      appToast.error(formatError(e))
    } finally {
      setLoading(false)
    }
  }

  const currentStoredStatus = normalizeAnnStatus(
    members[index]?.annotation_status,
  )
  const showReviewActions =
    isOwner &&
    reviewModeOn &&
    !editLocked &&
    (currentStoredStatus === 'in_review' ||
      members[index]?.annotation_status === 'in_review') &&
    Boolean(dataset && asset)

  const goNextPendingReview = async () => {
    if (!dataset) return
    if (memberFilter !== 'in_review') {
      setMemberFilter('in_review')
    }
    // 等筛选刷新后由调用方再 go；此处在当前页找下一张待审
    const start = index
    for (let step = 1; step <= members.length; step++) {
      const i = (start + step) % members.length
      if (i === start && step > 0 && members.length === 1) break
      const st = normalizeAnnStatus(members[i]?.annotation_status)
      if (st === 'in_review') {
        await goTo(i, { scrollFilm: true })
        return
      }
    }
    appToast.info('没有更多待审')
  }

  const approveCurrent = () => {
    if (!dataset || !asset) return
    void run('approve', async () => {
      try {
        await api(
          `/v1/datasets/${dataset.id}/assets/${asset.id}/annotation/approve`,
          { method: 'POST' },
        )
        const aid = asset.id
        const prev = members.find((m) => m.asset_id === aid)?.annotation_status
        applyLocalMemberStatus(aid, 'ready', prev)
        appToast.success('已通过')
        await goNextPendingReview()
      } catch (e) {
        logError('annotate_approve_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const rejectCurrent = () => {
    if (!dataset || !asset) return
    void run('reject', async () => {
      try {
        const reason = await appPrompt({
          title: '驳回原因（可选）',
          label: '写给标注员看的说明',
          confirmLabel: '驳回',
        })
        if (reason === null) return
        await api(
          `/v1/datasets/${dataset.id}/assets/${asset.id}/annotation/reject`,
          {
            method: 'POST',
            body: JSON.stringify({ reason: reason.trim() || null }),
          },
        )
        const aid = asset.id
        const prev = members.find((m) => m.asset_id === aid)?.annotation_status
        setMembers((prevM) =>
          prevM.map((m) =>
            m.asset_id === aid
              ? { ...m, reject_reason: reason.trim() || null }
              : m,
          ),
        )
        applyLocalMemberStatus(aid, 'rejected', prev)
        appToast.success('已驳回')
        await goNextPendingReview()
      } catch (e) {
        logError('annotate_reject_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const approveAllInReview = async () => {
    if (!dataset || !isOwner || editLocked) return
    const n = progress.in_review
    if (n <= 0) {
      appToast.info('没有待审')
      return
    }
    const ok = await appConfirm({
      title: '全部通过',
      description: `将本数据集全部 ${n} 张待审标为已就绪。`,
      confirmLabel: '全部通过',
    })
    if (!ok) return
    await run('approve-all', async () => {
      try {
        const r = await api<{ updated: number }>(
          `/v1/datasets/${dataset.id}/annotations/approve-in-review`,
          { method: 'POST' },
        )
        setMembers((prev) =>
          prev.map((m) =>
            m.annotation_status === 'in_review'
              ? {
                  ...m,
                  annotation_status: 'ready',
                  annotation_rejected: false,
                  reject_reason: null,
                }
              : m,
          ),
        )
        setStatusCounts((c) => ({
          ...c,
          in_review: 0,
          ready: (c.ready ?? 0) + (c.in_review ?? 0),
          submitted: c.submitted + (c.in_review ?? 0),
        }))
        if (memberFilter === 'in_review') setMembersTotal(0)
        appToast.success(`已通过 ${r.updated} 张`)
      } catch (e) {
        logError('annotate_approve_all_failed', e, { datasetId: dataset.id })
        appToast.error(formatError(e))
      }
    })
  }

  const rejectAllInReview = async () => {
    if (!dataset || !isOwner || editLocked) return
    const n = progress.in_review
    if (n <= 0) {
      appToast.info('没有待审')
      return
    }
    const reason = await appPrompt({
      title: `全部驳回（${n} 张）`,
      label: '统一驳回原因（可选）',
      confirmLabel: '全部驳回',
    })
    if (reason === null) return
    await run('reject-all', async () => {
      try {
        const r = await api<{ updated: number }>(
          `/v1/datasets/${dataset.id}/annotations/reject-in-review`,
          {
            method: 'POST',
            body: JSON.stringify({ reason: reason.trim() || null }),
          },
        )
        const reasonTrim = reason.trim() || null
        setMembers((prev) =>
          prev.map((m) =>
            m.annotation_status === 'in_review'
              ? {
                  ...m,
                  annotation_status: 'rejected',
                  annotation_rejected: true,
                  reject_reason: reasonTrim,
                }
              : m,
          ),
        )
        setStatusCounts((c) => ({
          ...c,
          in_review: 0,
          rejected: (c.rejected ?? 0) + (c.in_review ?? 0),
        }))
        if (memberFilter === 'in_review') setMembersTotal(0)
        appToast.success(`已驳回 ${r.updated} 张`)
      } catch (e) {
        logError('annotate_reject_all_failed', e, { datasetId: dataset.id })
        appToast.error(formatError(e))
      }
    })
  }

  useEffect(() => {
    if (!filmMenu) return
    const close = () => setFilmMenu(null)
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
  }, [filmMenu])

  /** 对胶片某张写入标注状态（可清空框）；非当前张先 flush 当前改动。 */
  const writeFilmMember = useCallback(
    async (
      memberIndex: number,
      status: AnnStatus,
      items: AnnotationShape[],
      toastOk: string,
    ) => {
      if (editLocked || !dataset) return
      const m = members[memberIndex]
      if (!m) return
      const key = `film:${status}:${m.asset_id}`
      await run(key, async () => {
        try {
          if (dirtyRef.current && memberIndex !== index) {
            const flushed = await flushOnNavigate()
            if (!flushed) return
          }
          const saved = await api<Annotation>(
            `/v1/datasets/${dataset.id}/assets/${m.asset_id}/annotation`,
            {
              method: 'PUT',
              body: JSON.stringify({
                shapes: { format: 'xyxy_abs', items },
                status,
              }),
            },
          )
          const prev = members.find((x) => x.asset_id === m.asset_id)
            ?.annotation_status
          applyLocalMemberStatus(m.asset_id, status, prev, {
            shapeItemCount: items.length,
          })
          if (memberIndex === index) {
            const loaded = parseAnnotationItems(saved.shapes?.items)
            setShapes(loaded)
            shapesRef.current = loaded
            setAnnMeta(saved)
            baselineKeyRef.current = shapesKey(loaded)
            setDirty(false)
            dirtyRef.current = false
            setSelectedShape(null)
          }
          appToast.success(toastOk)
        } catch (e) {
          logError('annotate_film_menu_failed', e, {
            datasetId: dataset.id,
            assetId: m.asset_id,
            status,
          })
          appToast.error(formatError(e))
        }
      })
    },
    // flushOnNavigate / applyLocalMemberStatus / index 随渲染更新；run 稳定
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [editLocked, dataset, members, index, run, applyLocalMemberStatus],
  )

  const resolveFilmItems = async (
    memberIndex: number,
  ): Promise<AnnotationShape[] | null> => {
    if (!dataset) return null
    if (memberIndex === index) return cloneShapes(shapesRef.current)
    const m = members[memberIndex]
    if (!m) return null
    try {
      const ann = await api<Annotation>(
        `/v1/datasets/${dataset.id}/assets/${m.asset_id}/annotation`,
      )
      return parseAnnotationItems(ann.shapes?.items)
    } catch (e) {
      logError('annotate_film_load_failed', e, {
        datasetId: dataset.id,
        assetId: m.asset_id,
      })
      appToast.error(formatError(e))
      return null
    }
  }

  const onFilmMarkEmpty = async (memberIndex: number) => {
    setFilmMenu(null)
    if (editLocked || !dataset) return
    const existing = await resolveFilmItems(memberIndex)
    if (existing == null) return
    if (existing.length > 0) {
      const ok = await appConfirm({
        title: '标为无目标',
        description: '将清空本图全部框，并标记为就绪无目标（负样本）。确定？',
        confirmLabel: '清空并标无目标',
      })
      if (!ok) return
    }
    const canReady = !reviewModeOn || isOwner
    if (canReady) {
      await writeFilmMember(memberIndex, 'ready', [], '已标为无目标')
      return
    }
    await writeFilmMember(
      memberIndex,
      'in_review',
      [],
      '已交审（空框，通过后为无目标）',
    )
  }

  const onFilmComplete = async (memberIndex: number) => {
    setFilmMenu(null)
    if (editLocked || !dataset) return
    const items = await resolveFilmItems(memberIndex)
    if (items == null) return
    const target = completeStatusForMode(dataset.review_mode, {
      asOwner: isOwner,
    })
    const toastOk =
      target === 'in_review'
        ? '已交审'
        : items.length === 0
          ? '已标为无目标'
          : '已就绪'
    await writeFilmMember(memberIndex, target, items, toastOk)
  }

  const onFilmApprove = async (memberIndex: number) => {
    setFilmMenu(null)
    if (!dataset || !isOwner || editLocked) return
    const m = members[memberIndex]
    if (!m) return
    await run(`film:approve:${m.asset_id}`, async () => {
      try {
        if (dirtyRef.current && memberIndex !== index) {
          const flushed = await flushOnNavigate()
          if (!flushed) return
        }
        await api(
          `/v1/datasets/${dataset.id}/assets/${m.asset_id}/annotation/approve`,
          { method: 'POST' },
        )
        applyLocalMemberStatus(m.asset_id, 'ready', m.annotation_status)
        appToast.success('已通过')
      } catch (e) {
        logError('annotate_film_approve_failed', e, {
          datasetId: dataset.id,
          assetId: m.asset_id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const onFilmReject = async (memberIndex: number) => {
    setFilmMenu(null)
    if (!dataset || !isOwner || editLocked) return
    const m = members[memberIndex]
    if (!m) return
    const reason = await appPrompt({
      title: '驳回原因（可选）',
      label: '写给标注员看的说明',
      confirmLabel: '驳回',
    })
    if (reason === null) return
    await run(`film:reject:${m.asset_id}`, async () => {
      try {
        if (dirtyRef.current && memberIndex !== index) {
          const flushed = await flushOnNavigate()
          if (!flushed) return
        }
        await api(
          `/v1/datasets/${dataset.id}/assets/${m.asset_id}/annotation/reject`,
          {
            method: 'POST',
            body: JSON.stringify({ reason: reason.trim() || null }),
          },
        )
        setMembers((prev) =>
          prev.map((row) =>
            row.asset_id === m.asset_id
              ? { ...row, reject_reason: reason.trim() || null }
              : row,
          ),
        )
        applyLocalMemberStatus(m.asset_id, 'rejected', m.annotation_status)
        appToast.success('已驳回')
      } catch (e) {
        logError('annotate_film_reject_failed', e, {
          datasetId: dataset.id,
          assetId: m.asset_id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  useEffect(() => {
    if (editLocked || !dataset?.id || members.length === 0) {
      setAssistFlags({})
      return
    }
    let cancelled = false
    const ids = members.map((m) => m.asset_id)
    void assistSuggestionFlags(dataset.id, ids)
      .then((flags) => {
        if (!cancelled) setAssistFlags(flags)
      })
      .catch((err) => {
        logError('assist_flags_failed', err, { datasetId: dataset.id })
      })
    return () => {
      cancelled = true
    }
  }, [dataset?.id, members, editLocked, assistSuggestion])

  const reloadAssist = useCallback(async () => {
    if (!dataset?.id || !asset?.id || editLocked) {
      setAssistSuggestion(null)
      return
    }
    try {
      const sug = await getAssistSuggestions(dataset.id, asset.id)
      setAssistSuggestion(sug)
    } catch (err) {
      logError('assist_reload_failed', err, {
        datasetId: dataset.id,
        assetId: asset.id,
      })
    }
  }, [dataset?.id, asset?.id, editLocked])

  const runSuggestImage = () => {
    if (!dataset?.id || !asset?.id || editLocked) return
    void run('assist-image', async () => {
      try {
        const sug = await suggestImage(dataset.id, asset.id, {
          modelId: detectModelId || null,
          prompt: detectIsGrounding ? groundingPrompt : null,
        })
        setAssistSuggestion(sug)
        setAssistFlags((f) => ({ ...f, [asset.id]: true }))
        setSidePanelTab('assist')
        await appAlert({
          title: '本图自动标注完成',
          description: sug.items.length
            ? `检测到 ${sug.items.length} 条结果，可在右侧「自动标注」面板查看与采纳。`
            : '未检测到目标。',
          confirmLabel: '知道了',
        })
      } catch (e) {
        logError('assist_suggest_image_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const onAssistPoint = (x: number, y: number) => {
    if (!dataset?.id || !asset?.id || editLocked) return
    void run('assist-click', async () => {
      try {
        const sug = await suggestClick(
          dataset.id,
          asset.id,
          [{ type: 'point', data: [x, y], label: 1 }],
          {
            output: enabledTypes.includes('polygon') ? 'polygon' : 'rect',
            activeClassId,
            modelId: segmentModelId || null,
          },
        )
        setAssistSuggestion(sug)
        setAssistFlags((f) => ({ ...f, [asset.id]: true }))
        setSidePanelTab('assist')
      } catch (e) {
        logError('assist_suggest_click_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const acceptAssistItems = (indices: number[] | null) => {
    if (!dataset?.id || !asset?.id || editLocked) return
    const items = assistSuggestion?.items ?? []
    // 整图分类：全部接受只取 Top-1，避免 5 条相同/错类叠在一起
    let pick = indices ?? items.map((_, i) => i)
    if (indices == null && items.every((it) => it.type === 'classification')) {
      pick = items.length > 0 ? [0] : []
    }
    // 无 classId 的自动标注结果交给后端按当前词表解析 labelHint（本页 classes 可能未刷新）
    void run('assist-accept', async () => {
      try {
        const aid = asset.id
        const prevStatus = members.find((m) => m.asset_id === aid)
          ?.annotation_status
        await acceptAssist(dataset.id, asset.id, {
          indices: pick,
        })
        const ann = await api<Annotation>(
          `/v1/datasets/${dataset.id}/assets/${asset.id}/annotation`,
        )
        const loaded = parseAnnotationItems(ann.shapes?.items)
        setShapes(loaded)
        shapesRef.current = loaded
        setAnnMeta(ann)
        baselineKeyRef.current = shapesKey(loaded)
        setDirty(false)
        dirtyRef.current = false
        resetShapeHistory()
        setSidePanelTab('annotate')
        // 采纳后保留/落到交审或就绪；同步胶片角标
        const nextStatus: MemberAnnStatus =
          normalizeAnnStatus(ann.status) ??
          (loaded.length > 0
            ? completeStatusForMode(dataset.review_mode, { asOwner: isOwner })
            : 'none')
        applyLocalMemberStatus(aid, nextStatus, prevStatus)
        setAssistFlags((f) => {
          const next = { ...f }
          delete next[aid]
          return next
        })
        await reloadAssist()
        appToast.success('已采纳自动标注')
      } catch (e) {
        logError('assist_accept_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  const rejectAssistItems = (indices: number[] | null) => {
    if (!dataset?.id || !asset?.id || editLocked) return
    void run('assist-reject', async () => {
      try {
        await rejectAssist(dataset.id, asset.id, indices)
        await reloadAssist()
        if (indices == null) {
          setAssistFlags((f) => {
            const next = { ...f }
            delete next[asset.id]
            return next
          })
        }
      } catch (e) {
        logError('assist_reject_failed', e, {
          datasetId: dataset.id,
          assetId: asset.id,
        })
        appToast.error(formatError(e))
      }
    })
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement
      )
        return
      if (shortcutsOpen) return

      if (matchesAction(e, shortcutMap, 'ui.shortcuts')) {
        e.preventDefault()
        setShortcutsOpen(true)
        return
      }

      if (e.code === 'Escape' && assistSuggestion?.items?.length) {
        e.preventDefault()
        rejectAssistItems(null)
        return
      }
      if (e.code === 'Space' && assistSuggestion?.items?.length && !editLocked) {
        e.preventDefault()
        acceptAssistItems(null)
        return
      }
      // 空格留给画布平移，勿翻页
      if (e.code === 'Space') return

      if (matchesAction(e, shortcutMap, 'edit.undo')) {
        e.preventDefault()
        undoShapes()
        return
      }
      if (matchesAction(e, shortcutMap, 'edit.redo')) {
        e.preventDefault()
        redoShapes()
        return
      }
      if (matchesAction(e, shortcutMap, 'edit.copy')) {
        e.preventDefault()
        copySelected()
        return
      }
      if (matchesAction(e, shortcutMap, 'edit.paste')) {
        e.preventDefault()
        pasteClipboard()
        return
      }
      // 仅在待审操作可见时吞键；否则留给 A/D 翻图等
      if (showReviewActions && matchesAction(e, shortcutMap, 'review.approve')) {
        e.preventDefault()
        approveCurrent()
        return
      }
      if (showReviewActions && matchesAction(e, shortcutMap, 'review.reject')) {
        e.preventDefault()
        rejectCurrent()
        return
      }

      if (matchesAction(e, shortcutMap, 'nav.prev') && canGoPrevInFilter) {
        e.preventDefault()
        void go(-1)
        return
      }
      if (matchesAction(e, shortcutMap, 'nav.next') && canGoNextInFilter) {
        e.preventDefault()
        void go(1)
        return
      }
      if (matchesAction(e, shortcutMap, 'nav.nextUnlabeled')) {
        e.preventDefault()
        void goNextUnlabeled()
        return
      }
      if (editLocked) return

      if (matchesAction(e, shortcutMap, 'assist.click')) {
        e.preventDefault()
        setAssistClickMode((v) => !v)
        return
      }

      const toolTypes: AnnotationToolType[] = [
        'rect',
        'polygon',
        'mask',
        'keypoint',
        'obb',
        'classification',
      ]
      for (const tt of toolTypes) {
        if (
          matchesAction(e, shortcutMap, toolActionId(tt)) &&
          tools.some((t) => t.type === tt)
        ) {
          e.preventDefault()
          setAssistClickMode(false)
          setActiveTool(tt)
          return
        }
      }
      if (e.key >= '1' && e.key <= '9' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const cls = Number(e.key) - 1
        if (cls >= 0 && cls < classes.length) {
          const id = classes[cls].id
          if (activeTool === 'classification') {
            toggleClassification(id)
            return
          }
          const sel = selectedShapeRef.current
          if (sel != null && shapesRef.current[sel]) {
            const cur = shapesRef.current[sel]
            if (cur.type !== 'classification' && cur.classId !== id) {
              markShapes(
                shapesRef.current.map((s, i) =>
                  i === sel ? { ...s, classId: id } : s,
                ),
              )
            }
          }
          setActiveClassId(id)
        }
        return
      }
      if (matchesAction(e, shortcutMap, 'edit.delete')) {
        e.preventDefault()
        deleteSelectedShape()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    dataset,
    version,
    members,
    index,
    asset,
    editLocked,
    classes,
    markShapes,
    canGoPrevInFilter,
    canGoNextInFilter,
    filteredMemberIndices,
    undoShapes,
    redoShapes,
    copySelected,
    pasteClipboard,
    shortcutMap,
    shortcutsOpen,
    activeTool,
    showReviewActions,
  ])

  if (!versionParam && !datasetParam) {
    return (
      <>
        <div style={{ padding: '1.25rem' }}>
          <p style={{ margin: '0 0 12px' }}>
            <Link
              to={pp('/datasets')}
              className="lt-annotate-exit"
              title="退出全屏标注，返回数据集"
            >
              ← 数据集
            </Link>
          </p>
          <StateBlock
            title="未选择数据集"
            description={
              datasetOptions.length > 0
                ? '点击下方按钮在弹层中选择本项目数据集，或前往数据集页管理。'
                : '请先在数据集页创建数据集；或从版本页查看快照。'
            }
            action={
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  alignItems: 'center',
                }}
              >
                {datasetOptions.length > 0
                  ? renderDatasetTrigger('选择数据集…')
                  : null}
                <Link
                  to={
                    datasetParam
                      ? pp(`/datasets?dataset=${datasetParam}`)
                      : pp('/datasets')
                  }
                  className="lt-btn lt-btn-primary"
                >
                  前往数据集
                </Link>
              </div>
            }
          />
        </div>
        {datasetPickerModal}
        {shortcutsModal}
      </>
    )
  }

  if (loading && !asset) {
    return (
      <div style={{ padding: '1.25rem' }}>
        <p style={{ margin: '0 0 12px' }}>
          <Link
            to={
              versionParam
                ? pp('/versions')
                : datasetParam
                  ? pp(`/datasets?dataset=${datasetParam}`)
                  : pp('/datasets')
            }
            className="lt-annotate-exit"
            title="退出全屏标注"
          >
            {versionParam ? '← 版本' : '← 数据集'}
          </Link>
        </p>
        <LoadingBlock
          label={
            is('switch-dataset') || datasetParam
              ? '正在加载数据集…'
              : '加载标注台…'
          }
        />
      </div>
    )
  }

  if (loadFailed && !asset) {
    return (
      <div style={{ padding: '1.25rem' }}>
        <StateBlock
          title="加载失败"
          description="请返回数据集页重新打开，或刷新重试。"
          action={
            <Link
              to={
                datasetParam
                  ? pp(`/datasets?dataset=${datasetParam}`)
                  : pp('/datasets')
              }
              className="lt-btn lt-btn-primary"
            >
              前往数据集
            </Link>
          }
        />
      </div>
    )
  }

  if (members.length === 0) {
    const mineEmpty = !readOnly && (memberScope === 'mine' || !isOwner)
    const assigneeEmpty = !readOnly && isOwner && Boolean(assigneeFilter)
    const assigneeLabel =
      assigneeFilter === 'unassigned'
        ? '未分配'
        : projectMembers.find((m) => m.user_id === assigneeFilter)?.username ||
          '该成员'
    return (
      <>
        <div style={{ padding: '1.25rem' }}>
          <StateBlock
            title={
              readOnly
                ? '该版本没有成员'
                : assigneeEmpty
                  ? `没有「${assigneeLabel}」的图片`
                  : mineEmpty
                    ? '没有分给你的图片'
                    : '数据集没有可标注成员'
            }
            description={
              readOnly
                ? '此快照为空。'
                : assigneeEmpty
                  ? '可改选分配人，或切回「全部成员」。'
                  : mineEmpty
                    ? '请让负责人分配图片给你，或切换到「全部」查看整集。'
                    : '请先将审查保留帧或图片加入数据集；也可切换到其他数据集。'
            }
            action={
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  alignItems: 'center',
                }}
              >
                {!readOnly
                  ? renderDatasetTrigger(dataset?.name || titleName)
                  : null}
                {isOwner && !editLocked ? (
                  <button
                    type="button"
                    className="lt-btn lt-btn-primary"
                    onClick={() => {
                      if (assigneeEmpty || memberScope === 'mine') {
                        setAssigneeFilter('')
                        setMemberScope('all')
                        setParams(
                          (prev) => {
                            const n = new URLSearchParams(prev)
                            n.delete('assignee')
                            n.delete('scope')
                            return n
                          },
                          { replace: true },
                        )
                      } else {
                        setAssigneeFilter('')
                        setMemberScope('mine')
                        setParams(
                          (prev) => {
                            const n = new URLSearchParams(prev)
                            n.delete('assignee')
                            n.set('scope', 'mine')
                            return n
                          },
                          { replace: true },
                        )
                      }
                    }}
                  >
                    {assigneeEmpty || memberScope === 'mine'
                      ? '查看全部图片'
                      : '只看分给我的'}
                  </button>
                ) : null}
                <Link
                  to={
                    readOnly
                      ? version?.id
                        ? pp(`/versions/${version.id}`)
                        : '/versions'
                      : '/datasets'
                  }
                  className="lt-btn"
                >
                  返回
                </Link>
              </div>
            }
          />
        </div>
        {datasetPickerModal}
        {shortcutsModal}
      </>
    )
  }

  const nw = asset?.width || 640
  const nh = asset?.height || 480

  return (
    <>
    <div className="lt-annotate-stage">
      <header className="lt-annotate-topbar">
        <div
          className="lt-annotate-topbar-title"
          title={readOnly ? '当前版本' : '当前数据集'}
        >
          <Link
            to={
              readOnly && versionParam
                ? pp(`/versions?version=${versionParam}`)
                : datasetParam
                  ? pp(`/datasets?dataset=${datasetParam}`)
                  : pp('/datasets')
            }
            className="lt-annotate-exit"
            title={
              readOnly
                ? '退出全屏标注，返回版本'
                : '退出全屏标注，返回数据集'
            }
          >
            {readOnly ? '← 版本' : '← 数据集'}
          </Link>
          <span className="lt-ann-kicker">标注台</span>
          <span aria-hidden>/</span>
          {readOnly ? (
            <span
              style={{
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                maxWidth: 'min(360px, 40vw)',
              }}
            >
              {titleName}
            </span>
          ) : (
            renderDatasetTrigger(dataset?.name || titleName)
          )}
        </div>
        <span className="lt-badge">
          {readOnly
            ? '版本 · 只读'
            : isViewerOnly
              ? '工作区 · 只读'
              : '可编辑'}
        </span>
        <span
          className="lt-annotate-topbar-meta"
          title="当前第几张 / 本集总数；当前图分配人"
        >
          {`${membersPage * MEMBER_PAGE_SIZE + index + 1}/${Math.max(membersTotal, 1)}`}
          {members[index]?.assignee_username
            ? ` · ${members[index].assignee_username}`
            : members[index]
              ? ' · 未分配'
              : ''}
          {dirty && !editLocked ? ' · 编辑中' : ''}
        </span>
        <div className="lt-annotate-topbar-actions">
          {isOwner && !editLocked ? (
            <>
              <div
                className="lt-seg"
                role="group"
                aria-label="图片范围"
              >
                <button
                  type="button"
                  className={
                    memberScope === 'mine' && !assigneeFilter
                      ? 'lt-seg-item active'
                      : 'lt-seg-item'
                  }
                  onClick={() => {
                    setMemberFilter('all')
                    setMemberScope('mine')
                    setAssigneeFilter('')
                    setParams(
                      (prev) => {
                        const n = new URLSearchParams(prev)
                        n.set('scope', 'mine')
                        n.delete('assignee')
                        n.delete('filter')
                        return n
                      },
                      { replace: true },
                    )
                  }}
                  title="只看分给我的"
                >
                  只看我的
                </button>
                <button
                  type="button"
                  className={
                    memberScope === 'all' || assigneeFilter
                      ? 'lt-seg-item active'
                      : 'lt-seg-item'
                  }
                  onClick={() => {
                    setMemberFilter('all')
                    setMemberScope('all')
                    setParams(
                      (prev) => {
                        const n = new URLSearchParams(prev)
                        n.delete('scope')
                        n.delete('filter')
                        return n
                      },
                      { replace: true },
                    )
                  }}
                  title="查看数据集全部图片（可再按分配人筛）"
                >
                  全部
                </button>
              </div>
              {memberScope === 'all' || assigneeFilter ? (
                <label
                  className="lt-annotate-assignee-filter"
                  title="按分配人筛选当前胶片"
                >
                  <span className="lt-sr-only">分配人</span>
                  <select
                    className="lt-input"
                    value={assigneeFilter}
                    aria-label="按分配人筛选"
                    onChange={(e) => {
                      const v = e.target.value
                      setMemberFilter('all')
                      setMemberScope('all')
                      setAssigneeFilter(v)
                      setParams(
                        (prev) => {
                          const n = new URLSearchParams(prev)
                          n.delete('scope')
                          n.delete('filter')
                          if (v) n.set('assignee', v)
                          else n.delete('assignee')
                          return n
                        },
                        { replace: true },
                      )
                    }}
                  >
                    <option value="">全部成员</option>
                    <option value="unassigned">未分配</option>
                    {projectMembers.map((w) => (
                      <option key={w.user_id} value={w.user_id}>
                        {w.username}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
            </>
          ) : null}
          {readOnly ? (
            <>
              <Link
                to={
                  version?.id ? pp(`/versions/${version.id}`) : '/versions'
                }
                className="lt-btn"
              >
                版本详情
              </Link>
              {canWrite ? (
                <button
                  type="button"
                  className="lt-btn"
                  disabled={applying}
                  onClick={() => void applyVersionToWorkspace()}
                >
                  {applying ? '应用中…' : '应用到工作区'}
                </button>
              ) : null}
              <Link
                to={pp(`/annotate?dataset=${version?.dataset_id ?? ''}`)}
                className="lt-btn lt-btn-primary"
              >
                打开工作区
              </Link>
            </>
          ) : null}
          <button
            type="button"
            className="lt-btn"
            onClick={() => setShortcutsOpen(true)}
            title={`查看与修改快捷键（${formatChord(shortcutMap['ui.shortcuts'])}）`}
          >
            快捷键
          </button>
          <button
            type="button"
            className="lt-btn"
            disabled={saving || loading || !canGoPrevInFilter}
            title={`上一张（${formatChord(shortcutMap['nav.prev'])}）`}
            onClick={() => void go(-1)}
          >
            ←
          </button>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={saving || loading || !canGoNextInFilter}
            title={`下一张（${formatChord(shortcutMap['nav.next'])}；有改动时先提交本张）`}
            onClick={() => void go(1)}
          >
            →
          </button>
          {!editLocked ? (
            <>
              <button
                type="button"
                className="lt-btn"
                disabled={saving || loading || progress.unlabeled === 0}
                title={`跳到下一张尚未标注（${formatChord(shortcutMap['nav.nextUnlabeled'])}）`}
                onClick={() => void goNextUnlabeled()}
              >
                下一未标
              </button>
              <button
                type="button"
                className="lt-btn lt-btn-primary"
                disabled={saving}
                title={
                  needsPeerReview
                    ? '交审本张（待审）。切下一张有改动时也会自动交审'
                    : '提交本张（已就绪）。切下一张有改动时也会自动提交'
                }
                onClick={() =>
                  void save(
                    completeStatusForMode(dataset?.review_mode, {
                      asOwner: isOwner,
                    }),
                  )
                }
              >
                {needsPeerReview ? '交审' : '提交'}
              </button>
              {showReviewActions ? (
                <>
                  <button
                    type="button"
                    className="lt-btn lt-btn-primary"
                    disabled={saving || is('approve') || is('reject')}
                    title={`通过审核 → 已就绪（${formatChord(shortcutMap['review.approve'])}）`}
                    onClick={approveCurrent}
                  >
                    {is('approve') ? '处理中…' : '通过'}
                  </button>
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={saving || is('approve') || is('reject')}
                    title={`驳回 → 驳回待改（${formatChord(shortcutMap['review.reject'])}）`}
                    onClick={rejectCurrent}
                  >
                    {is('reject') ? '处理中…' : '驳回'}
                  </button>
                </>
              ) : null}
              {isOwner && reviewModeOn && !editLocked ? (
                <>
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={
                      saving ||
                      progress.in_review === 0 ||
                      is('approve-all') ||
                      is('reject-all')
                    }
                    title="将全部待审一次性通过为就绪"
                    onClick={() => void approveAllInReview()}
                  >
                    {is('approve-all')
                      ? '处理中…'
                      : `全部通过${progress.in_review > 0 ? ` ${progress.in_review}` : ''}`}
                  </button>
                  <button
                    type="button"
                    className="lt-btn"
                    disabled={
                      saving ||
                      progress.in_review === 0 ||
                      is('approve-all') ||
                      is('reject-all')
                    }
                    title="将全部待审驳回（可填统一原因）"
                    onClick={() => void rejectAllInReview()}
                  >
                    {is('reject-all')
                      ? '处理中…'
                      : `全部驳回${progress.in_review > 0 ? ` ${progress.in_review}` : ''}`}
                  </button>
                </>
              ) : null}
            </>
          ) : null}
        </div>
      </header>

      <div className="lt-annotate-body">
        <aside className="lt-filmstrip-wrap" aria-label="全部图片">
          <div className="lt-filmstrip-head">
            <span>图片</span>
            <span
              className="mono"
              style={{ color: 'var(--lt-fg-muted)' }}
              title={
                `已就绪 ${progress.ready}` +
                (reviewModeOn ? ` · 待审 ${progress.in_review}` : '') +
                (progress.rejected > 0
                  ? ` · 驳回待改 ${progress.rejected}`
                  : '') +
                ` · 未处理 ${progress.unlabeled}`
              }
            >
              {progress.ready}/{progress.total} 就绪
              {reviewModeOn && progress.in_review > 0
                ? ` · ${progress.in_review} 待审`
                : ''}
              {progress.rejected > 0
                ? ` · ${progress.rejected} 驳回待改`
                : ''}
            </span>
          </div>
          <div className="lt-filmstrip-toolbar">
            <label className="lt-filmstrip-filter-label">
              <select
                className="lt-select lt-filmstrip-filter-select"
                value={memberFilter}
                disabled={loading}
                aria-label="按状态筛选"
                onChange={(e) =>
                  void applyFilmStatusFilter(e.target.value as MemberFilter)
                }
              >
                <option value="all">全部 · {progress.total}</option>
                <option value="todo_annotate">
                  待处理 · {statusCounts.todo_annotate ?? progress.unlabeled}
                </option>
                <option value="none">未处理 · {progress.unlabeled}</option>
                <option value="rejected">
                  驳回待改 · {progress.rejected}
                </option>
                {reviewModeOn ? (
                  <option value="in_review">
                    待审 · {progress.in_review}
                  </option>
                ) : null}
                <option value="ready">已就绪 · {progress.ready}</option>
              </select>
            </label>
            {membersTotal > MEMBER_PAGE_SIZE ? (
              <div className="lt-filmstrip-pager">
                <button
                  type="button"
                  className="lt-btn lt-filmstrip-pager-btn"
                  disabled={loading || membersPage <= 0}
                  title="上一页"
                  aria-label="上一页"
                  onClick={() => void goMembersFilmPage(membersPage - 1)}
                >
                  ‹
                </button>
                <span
                  className="mono lt-filmstrip-pager-meta"
                  title={`共 ${membersTotal} 张 · 第 ${membersPage + 1}/${membersPageCount} 页`}
                >
                  {membersPage + 1}/{membersPageCount}
                </span>
                <button
                  type="button"
                  className="lt-btn lt-filmstrip-pager-btn"
                  disabled={
                    loading || membersPage + 1 >= membersPageCount
                  }
                  title="下一页"
                  aria-label="下一页"
                  onClick={() => void goMembersFilmPage(membersPage + 1)}
                >
                  ›
                </button>
              </div>
            ) : null}
          </div>
          <div className="lt-filmstrip" ref={stripRef}>
            {filteredMemberIndices.length === 0 ? (
              <div className="lt-filmstrip-empty">
                <div>
                  {memberFilter === 'none' || memberFilter === 'todo_annotate'
                    ? '没有未处理'
                    : memberFilter === 'rejected'
                      ? '没有驳回待改'
                      : memberFilter === 'in_review'
                        ? '没有待审'
                        : memberFilter === 'ready'
                          ? '没有已就绪'
                          : '暂无图片'}
                </div>
                {memberFilter !== 'all' ? (
                  <button
                    type="button"
                    className="lt-btn"
                    style={{ marginTop: 8 }}
                    onClick={() => void applyFilmStatusFilter('all')}
                  >
                    显示全部
                  </button>
                ) : null}
              </div>
            ) : (
              filteredMemberIndices.map((i) => {
                const m = members[i]
                const status = memberStatusAt(i)
                const pending = dirty && i === index && !editLocked
                const emptyShapes = readOnly
                  ? !(snapshotEntries[i]?.shapes?.items?.length)
                  : i === index
                    ? shapes.length === 0
                    : !(m.preview_shapes?.length)
                const mark = memberStatusLabel(status, {
                  pending,
                  emptyShapes: status === 'ready' && emptyShapes,
                })
                const markClass = memberStatusMarkClass(status, {
                  pending,
                  emptyShapes: status === 'ready' && emptyShapes,
                })
                const globalIdx = membersPage * MEMBER_PAGE_SIZE + i + 1
                return (
                  <button
                    key={m.asset_id}
                    type="button"
                    data-member-index={i}
                    className={`lt-filmstrip-item${i === index ? ' active' : ''}${status === 'none' ? ' unlabeled' : ''}`}
                    title={`${m.filename} · ${mark}（右键更多操作）`}
                    disabled={saving || applying}
                    onClick={() => void goTo(i, { scrollFilm: false })}
                    onContextMenu={(e) => {
                      if (editLocked) return
                      e.preventDefault()
                      e.stopPropagation()
                      setFilmMenu({
                        memberIndex: i,
                        x: Math.max(
                          8,
                          Math.min(e.clientX, window.innerWidth - 168),
                        ),
                        y: Math.max(
                          8,
                          Math.min(e.clientY, window.innerHeight - 220),
                        ),
                      })
                    }}
                  >
                    <AuthImage assetId={m.asset_id} alt={m.filename} />
                    <span className="lt-filmstrip-idx">{globalIdx}</span>
                    {assistFlags[m.asset_id] ? (
                      <span
                        className="lt-filmstrip-idx"
                        style={{
                          left: 'auto',
                          right: 2,
                          top: 2,
                          background: '#c2410c',
                          color: '#fff',
                        }}
                        title="有自动标注待采纳"
                      >
                        AI
                      </span>
                    ) : null}
                    <span className={`lt-filmstrip-mark ${markClass}`}>
                      {mark}
                    </span>
                  </button>
                )
              })
            )}
          </div>
        </aside>

        <div className="lt-annotate-canvas-col">
          {!editLocked && memberStatusAt(index) === 'rejected' ? (
            <div
              className="lt-annotate-reject-banner"
              role="status"
              title="驳回待改：改完后请交审"
            >
              驳回待改
              {members[index]?.reject_reason
                ? `：${members[index]?.reject_reason}`
                : '（未填写原因）'}
            </div>
          ) : null}
          {!editLocked && tools.length > 0 ? (
            <div
              className="lt-annotate-toolrail"
              role="toolbar"
              aria-label="标注工具"
            >
              {tools.map((t) => {
                const chordLabel = formatChord(shortcutMap[toolActionId(t.type)])
                return (
                  <button
                    key={t.type}
                    type="button"
                    className={`lt-annotate-tool${activeTool === t.type && !assistClickMode ? ' active' : ''}`}
                    onClick={() => {
                      setAssistClickMode(false)
                      setActiveTool(t.type)
                    }}
                    title={`${t.label} · ${t.hint}（${chordLabel}）`}
                  >
                    <span className="lt-ann-key">{chordLabel}</span>
                  </button>
                )
              })}
              <div className="lt-annotate-toolrail-sep" aria-hidden />
              <button
                type="button"
                className={`lt-annotate-tool${assistClickMode ? ' active' : ''}`}
                disabled={is('assist-click')}
                onClick={() => setAssistClickMode((v) => !v)}
                title={`智能点选：在目标上点击（${formatChord(shortcutMap['assist.click'])}）`}
              >
                <span className="lt-ann-key">
                  {formatChord(shortcutMap['assist.click'])}
                </span>
              </button>
              {activeTool === 'mask' && !assistClickMode ? (
                <div className="lt-annotate-brush-dock">
                  <button
                    type="button"
                    className={`lt-annotate-tool${brushMode === 'paint' ? ' active' : ''}`}
                    onClick={() => setBrushMode('paint')}
                    title="画笔"
                  >
                    <span className="lt-ann-key">✎</span>
                  </button>
                  <button
                    type="button"
                    className={`lt-annotate-tool${brushMode === 'erase' ? ' active' : ''}`}
                    onClick={() => setBrushMode('erase')}
                    title="橡皮"
                  >
                    <span className="lt-ann-key">⌫</span>
                  </button>
                  <input
                    className="lt-input"
                    type="range"
                    min={4}
                    max={48}
                    value={brushWidth}
                    onChange={(e) => setBrushWidth(Number(e.target.value))}
                    title={`笔刷粗细 ${brushWidth}`}
                    aria-label="笔刷粗细"
                  />
                </div>
              ) : null}
              <button
                type="button"
                className="lt-annotate-toolrail-hint"
                onClick={() => setShortcutsOpen(true)}
                title={`打开快捷键（${formatChord(shortcutMap['ui.shortcuts'])}）`}
              >
                {formatChord(shortcutMap['ui.shortcuts'])}
              </button>
            </div>
          ) : null}
          <div className="lt-annotate-canvas-main">
            <div className="lt-annotate-canvas-wrap">
              {imageUrl && asset ? (
                <AnnotatorCanvas
                  imageUrl={imageUrl}
                  naturalWidth={nw}
                  naturalHeight={nh}
                  shapes={shapes}
                  classes={classes}
                  activeClassId={activeClassId}
                  activeTool={activeTool}
                  readOnly={editLocked}
                  selectedIndex={selectedShape}
                  onSelect={setSelectedShape}
                  onChange={markShapes}
                  brushWidth={brushWidth}
                  brushMode={brushMode}
                  assistItems={(assistSuggestion?.items ?? []) as AssistItem[]}
                  assistClickMode={assistClickMode && !editLocked}
                  onAssistPoint={onAssistPoint}
                  shortcutMap={shortcutMap}
                  shortcutsUiOpen={shortcutsOpen}
                  hiddenClassIds={canvasHiddenClassIds}
                />
              ) : (
                <LoadingBlock />
              )}
            </div>
          </div>
        </div>

        <aside className="lt-annotate-side" aria-label="类别与标注">
          <div className="lt-annotate-side-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={sidePanelTab === 'annotate'}
              className={`lt-annotate-side-tab${sidePanelTab === 'annotate' ? ' active' : ''}`}
              onClick={() => setSidePanelTab('annotate')}
            >
              标注
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={sidePanelTab === 'assist'}
              className={`lt-annotate-side-tab${sidePanelTab === 'assist' ? ' active' : ''}`}
              onClick={() => setSidePanelTab('assist')}
            >
              自动标注
              {(assistSuggestion?.items?.length ?? 0) > 0 ? (
                <span className="lt-annotate-side-tab-badge">
                  {assistSuggestion!.items.length}
                </span>
              ) : null}
            </button>
          </div>
          <div className="lt-annotate-side-body">
            {sidePanelTab === 'annotate' ? (
              <>
                <div className="lt-ann-section">
                  <h3>
                    {activeTool === 'classification' ? '整图标签' : '类别'}
                  </h3>
                  {activeTool === 'classification' && !editLocked ? (
                    <p
                      style={{
                        margin: '0 0 6px',
                        fontSize: 11,
                        color: 'var(--lt-fg-subtle)',
                      }}
                    >
                      点选类别即为本图打标签；再次点击取消。已选钉在上方。
                    </p>
                  ) : null}
                  {selectedShape != null &&
                  activeTool !== 'classification' &&
                  !editLocked ? (
                    <p
                      style={{
                        margin: '0 0 6px',
                        fontSize: 11,
                        color: 'var(--lt-fg-subtle)',
                      }}
                    >
                      点类别可改选中标注的类
                    </p>
                  ) : null}
                  {classes.length === 0 ? (
                    <p
                      style={{
                        margin: 0,
                        color: 'var(--lt-fg-subtle)',
                        fontSize: 12,
                      }}
                    >
                      本集未启用类别。请到 YOLO类别 / 数据集页配置。
                    </p>
                  ) : (
                    <ClassPickerList
                      classes={classes}
                      shapes={shapes}
                      activeTool={activeTool}
                      selectedShape={selectedShape}
                      activeClassId={activeClassId}
                      editLocked={editLocked}
                      onPick={toggleClassification}
                    />
                  )}
                </div>

                {canvasClassOptions.length > 1 ? (
                  <div className="lt-ann-section" style={{ marginTop: '1rem' }}>
                    <h3>画布显示</h3>
                    <p
                      style={{
                        margin: '0 0 6px',
                        fontSize: 11,
                        color: 'var(--lt-fg-subtle)',
                      }}
                    >
                      默认全部显示。勾选类别后只显示勾选的类（不删除标注）。
                    </p>
                    <div className="lt-annotate-class-vis">
                      <button
                        type="button"
                        className={
                          canvasClassFilter.size === 0
                            ? 'lt-btn lt-annotate-class-vis-all active'
                            : 'lt-btn lt-annotate-class-vis-all'
                        }
                        onClick={showAllCanvasClasses}
                        title="显示本图全部类别标注"
                        aria-pressed={canvasClassFilter.size === 0}
                      >
                        全部显示
                      </button>
                      {canvasClassOptions.map((c) => {
                        const on = canvasClassFilter.has(c.id)
                        return (
                          <label
                            key={c.id}
                            className={
                              on
                                ? 'lt-annotate-class-vis-item'
                                : 'lt-annotate-class-vis-item off'
                            }
                            title={
                              on
                                ? `取消只看「${c.name}」`
                                : `只显示「${c.name}」`
                            }
                          >
                            <input
                              type="checkbox"
                              checked={on}
                              onChange={() => toggleCanvasClassFilter(c.id)}
                            />
                            <span
                              className="lt-annotate-class-vis-swatch"
                              style={{ background: c.color }}
                              aria-hidden
                            />
                            <span className="lt-annotate-class-vis-name">
                              {c.name}
                            </span>
                          </label>
                        )
                      })}
                    </div>
                  </div>
                ) : null}

                <div className="lt-ann-section" style={{ marginTop: '1rem' }}>
                  <h3>本图（{shapes.length}）</h3>
                  {shapes.length === 0 ? (
                    <p
                      style={{
                        margin: 0,
                        color: 'var(--lt-fg-subtle)',
                        fontSize: 12,
                      }}
                    >
                      {editLocked
                        ? readOnly
                          ? '快照中无标注'
                          : '只读不可编辑'
                        : '左侧选工具后在画布绘制'}
                    </p>
                  ) : (
                    <ul
                      style={{
                        margin: 0,
                        padding: 0,
                        listStyle: 'none',
                        fontSize: 12,
                      }}
                    >
                      {shapes.map((s, i) => {
                        const cls = classes.find((c) => c.id === s.classId)
                        const idx = classes.findIndex((c) => c.id === s.classId)
                        const on = selectedShape === i
                        const canvasHidden =
                          s.type !== 'classification' &&
                          canvasHiddenClassIds.has(s.classId)
                        return (
                          <li
                            key={i}
                            style={{
                              display: 'flex',
                              gap: 4,
                              marginBottom: 4,
                              alignItems: 'stretch',
                              opacity: canvasHidden ? 0.45 : 1,
                            }}
                          >
                            <button
                              type="button"
                              className="lt-btn"
                              title={
                                canvasHidden
                                  ? `${shapeSummary(s)}（画布未显示该类，点击可加入显示）`
                                  : shapeSummary(s)
                              }
                              style={{
                                flex: 1,
                                justifyContent: 'flex-start',
                                background: on
                                  ? 'var(--lt-accent-soft)'
                                  : undefined,
                              }}
                              onClick={() => {
                                if (canvasHidden) {
                                  setCanvasClassFilter((prev) => {
                                    const next = new Set(prev)
                                    next.add(s.classId)
                                    return next
                                  })
                                }
                                setSelectedShape(i)
                              }}
                            >
                              <span
                                style={{
                                  display: 'inline-block',
                                  width: 8,
                                  height: 8,
                                  borderRadius: 2,
                                  background: classColorCss(
                                    cls,
                                    idx >= 0 ? idx : i,
                                  ),
                                  marginRight: 6,
                                  flexShrink: 0,
                                }}
                              />
                              <span style={{ textAlign: 'left' }}>
                                {cls?.name ?? s.classId.slice(0, 8)}
                              </span>
                            </button>
                            {!editLocked ? (
                              <button
                                type="button"
                                className="lt-btn lt-btn-danger"
                                title="删除"
                                style={{ padding: '0 0.45rem' }}
                                onClick={() => {
                                  markShapes(
                                    shapesRef.current.filter((_, j) => j !== i),
                                  )
                                  if (selectedShape === i) setSelectedShape(null)
                                  else if (
                                    selectedShape != null &&
                                    selectedShape > i
                                  ) {
                                    setSelectedShape(selectedShape - 1)
                                  }
                                }}
                              >
                                ×
                              </button>
                            ) : null}
                          </li>
                        )
                      })}
                    </ul>
                  )}
                  {!editLocked ? (
                    <div className="lt-annotate-edit-row">
                      <button
                        type="button"
                        className="lt-btn"
                        onClick={undoShapes}
                        title={formatChord(shortcutMap['edit.undo'])}
                      >
                        撤销
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        onClick={redoShapes}
                        title={formatChord(shortcutMap['edit.redo'])}
                      >
                        重做
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        onClick={copySelected}
                        title={formatChord(shortcutMap['edit.copy'])}
                      >
                        复制
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        onClick={pasteClipboard}
                        title={formatChord(shortcutMap['edit.paste'])}
                      >
                        粘贴
                      </button>
                      <button
                        type="button"
                        className="lt-btn lt-btn-danger"
                        disabled={shapes.length === 0}
                        onClick={deleteSelectedShape}
                      >
                        {selectedShape != null ? '删除' : '删末'}
                      </button>
                    </div>
                  ) : null}
                </div>

                <div className="lt-annotate-side-foot">
                  {(() => {
                    const origin = deriveImageOrigin({
                      hasAnnotation: Boolean(annMeta?.updated_at) || shapes.length > 0,
                      shapes,
                    })
                    return (
                      <>
                        <div>{origin.label}</div>
                        <div>
                          标注 {formatAnnTime(annMeta?.annotated_at)}
                          {' · '}
                          通过 {formatAnnTime(annMeta?.approved_at)}
                          {' · '}
                          打回 {formatAnnTime(annMeta?.rejected_at)}
                        </div>
                      </>
                    )
                  })()}
                  {lineage?.mediaKind === 'frame' ? (
                    <>
                      帧 {lineage.frameIndex ?? '—'} · 视频{' '}
                      <span className="mono">
                        {lineage.parentVideoId?.slice(0, 8)}…
                      </span>
                    </>
                  ) : (
                    <>
                      {lineage?.mediaKind || asset?.media_kind}
                      {lineage?.origin ? ` · ${lineage.origin}` : ''}
                    </>
                  )}
                </div>
              </>
            ) : (
              <div className="lt-ann-section">
                {(assistSuggestion?.items?.length ?? 0) > 0 ? (
                  <>
                    <h3>自动标注（{assistSuggestion!.items.length}）</h3>
                    <p
                      style={{
                        margin: '0 0 6px',
                        fontSize: 11,
                        color: 'var(--lt-fg-subtle)',
                      }}
                    >
                      画布虚线为自动标注结果；Space 全接受 · Esc 全拒绝；分类全接受仅取 Top-1；类别须已在词表中，否则请先创建或拒绝
                    </p>
                    <div
                      style={{ display: 'flex', gap: 6, marginBottom: 8 }}
                    >
                      <button
                        type="button"
                        className="lt-btn lt-btn-primary"
                        disabled={editLocked || is('assist-accept')}
                        onClick={() => acceptAssistItems(null)}
                      >
                        {is('assist-accept') ? '采纳中…' : '全部接受'}
                      </button>
                      <button
                        type="button"
                        className="lt-btn"
                        disabled={editLocked || is('assist-reject')}
                        onClick={() => rejectAssistItems(null)}
                      >
                        全部拒绝
                      </button>
                    </div>
                    <ul
                      style={{
                        margin: 0,
                        padding: 0,
                        listStyle: 'none',
                        fontSize: 12,
                      }}
                    >
                      {assistSuggestion!.items.map((it, i) => (
                        <li
                          key={i}
                          style={{
                            display: 'flex',
                            gap: 4,
                            marginBottom: 4,
                            alignItems: 'center',
                          }}
                        >
                          <span style={{ flex: 1 }}>
                            #{i + 1}{' '}
                            {it.type === 'classification'
                              ? '分类'
                              : it.type === 'obb'
                                ? '旋转框'
                                : it.type}
                            {it.labelHint ? ` · ${it.labelHint}` : ''}
                            {it.score != null
                              ? ` · ${
                                  Number(it.score) >= 0.01
                                    ? Number(it.score).toFixed(2)
                                    : Number(it.score).toFixed(3)
                                }`
                              : ''}
                            {!it.classId ? ' · 待选类' : ''}
                          </span>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={editLocked || is('assist-accept')}
                            onClick={() => acceptAssistItems([i])}
                          >
                            接受
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={editLocked || is('assist-reject')}
                            onClick={() => rejectAssistItems([i])}
                          >
                            拒
                          </button>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <>
                    <h3>自动标注</h3>
                    <p
                      style={{
                        margin: '0 0 10px',
                        fontSize: 12,
                        color: 'var(--lt-fg-muted)',
                      }}
                    >
                      {editLocked
                        ? '只读模式下不可跑自动标注'
                        : '对本图检测，或左侧点选工具（S）在目标上点击。结果出现在此，不与类别列表抢视线。'}
                    </p>
                    {!editLocked ? (
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 8,
                        }}
                      >
                        <label style={{ fontSize: 12 }}>
                          检测模型
                          <select
                            value={detectModelId}
                            onChange={(e) => {
                              const id = e.target.value
                              setDetectModelId(id)
                              setStoredAssistModels(
                                { detectModelId: id || null },
                                { projectId },
                              )
                            }}
                            style={{
                              display: 'block',
                              marginTop: 4,
                              width: '100%',
                            }}
                          >
                            {detectModels.length === 0 ? (
                              <option value="">
                                请先在后台「模型管理」添加并启用
                              </option>
                            ) : (
                              detectModels.map((m) => (
                                <option key={m.id} value={m.id}>
                                  {m.display_name}
                                  {m.provider && m.provider !== 'local'
                                    ? ' · 远程'
                                    : ''}
                                  {m.is_default ? '（默认）' : ''}
                                </option>
                              ))
                            )}
                          </select>
                        </label>
                        <label style={{ fontSize: 12 }}>
                          分割模型（点选）
                          <select
                            value={segmentModelId}
                            onChange={(e) => {
                              const id = e.target.value
                              setSegmentModelId(id)
                              setStoredAssistModels(
                                { segmentModelId: id || null },
                                { projectId },
                              )
                            }}
                            style={{
                              display: 'block',
                              marginTop: 4,
                              width: '100%',
                            }}
                          >
                            {segmentModels.length === 0 ? (
                              <option value="">
                                请先在后台「模型管理」添加并启用
                              </option>
                            ) : (
                              segmentModels.map((m) => (
                                <option key={m.id} value={m.id}>
                                  {m.display_name}
                                  {m.provider && m.provider !== 'local'
                                    ? ' · 远程'
                                    : ''}
                                  {m.is_default ? '（默认）' : ''}
                                </option>
                              ))
                            )}
                          </select>
                        </label>
                        {detectIsGrounding ? (
                          <label
                            style={{
                              display: 'block',
                              marginTop: 8,
                              fontSize: 12,
                            }}
                          >
                            检测提示词（开放词汇）
                            <textarea
                              className="lt-input"
                              rows={2}
                              value={groundingPrompt}
                              onChange={(e) =>
                                setGroundingPrompt(e.target.value)
                              }
                              placeholder="如 helmet . glove；可用下方按钮填入类别名"
                              disabled={editLocked}
                              style={{
                                display: 'block',
                                width: '100%',
                                marginTop: 4,
                                resize: 'vertical',
                              }}
                            />
                            <button
                              type="button"
                              className="lt-btn"
                              style={{ marginTop: 4 }}
                              disabled={
                                editLocked || !defaultGroundingPrompt
                              }
                              title={
                                defaultGroundingPrompt
                                  ? '用当前数据集启用类别名填充'
                                  : '请先为数据集启用类别'
                              }
                              onClick={() =>
                                setGroundingPrompt(defaultGroundingPrompt)
                              }
                            >
                              用类别名填充
                            </button>
                          </label>
                        ) : null}
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className="lt-btn lt-btn-primary"
                            disabled={
                              is('assist-image') ||
                              !detectModelId ||
                              (detectIsGrounding &&
                                !groundingPrompt.trim() &&
                                !defaultGroundingPrompt)
                            }
                            title={
                              detectIsGrounding &&
                              !groundingPrompt.trim() &&
                              !defaultGroundingPrompt
                                ? '开放词汇检测需要提示词或数据集类别'
                                : undefined
                            }
                            onClick={runSuggestImage}
                          >
                            {is('assist-image') ? '自动标注中…' : '本图自动标注'}
                          </button>
                          <button
                            type="button"
                            className="lt-btn"
                            disabled={!detectModelId}
                            onClick={() => setBatchOpen(true)}
                          >
                            批量自动标注…
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
    {datasetPickerModal}
    {shortcutsModal}
    {dataset?.id && projectId ? (
      <AssistBatchModal
        open={batchOpen}
        onClose={() => setBatchOpen(false)}
        datasetId={dataset.id}
        projectId={projectId}
        classNames={classes.map((c) => c.name)}
        modelId={detectModelId}
        onModelIdChange={setDetectModelId}
        prompt={groundingPrompt}
        onPromptChange={setGroundingPrompt}
        memberFilter={{
          mine: !isOwner || memberScope === 'mine',
          assignee:
            isOwner && memberScope !== 'mine' && assigneeFilter
              ? assigneeFilter
              : undefined,
          annStatus: memberFilter === 'all' ? undefined : memberFilter,
        }}
        memberFilterSummary={
          [
            !isOwner || memberScope === 'mine'
              ? '只看我的'
              : assigneeFilter === 'unassigned'
                ? '未分配'
                : assigneeFilter
                  ? `分配人=${
                      projectMembers.find((m) => m.user_id === assigneeFilter)
                        ?.username || assigneeFilter
                    }`
                  : '全部成员',
            memberFilter !== 'all' ? `状态=${memberFilter}` : '',
            `约 ${membersTotal} 张`,
          ]
            .filter(Boolean)
            .join(' · ')
        }
        resultHint="可在缩略图上查看自动标注标记并打开「自动标注」面板采纳。"
        onSucceeded={async () => {
          const dsId = dataset.id
          const ids = members.map((m) => m.asset_id)
          if (ids.length) {
            try {
              const flags = await assistSuggestionFlags(dsId, ids)
              setAssistFlags(flags)
            } catch (err) {
              logError('assist_flags_after_batch_failed', err, {
                datasetId: dsId,
              })
            }
          }
          if (asset?.id) await reloadAssist()
        }}
      />
    ) : null}
    {filmMenu && !editLocked ? (
      <div
        className="lt-context-menu"
        style={{ left: filmMenu.x, top: filmMenu.y }}
        onContextMenu={(e) => e.preventDefault()}
        onClick={(e) => e.stopPropagation()}
      >
        {(() => {
          const mi = filmMenu.memberIndex
          const m = members[mi]
          if (!m) return null
          const st = memberStatusAt(mi)
          const empty =
            mi === index
              ? shapes.length === 0
              : !(m.preview_shapes?.length)
          const isReadyEmpty = st === 'ready' && empty
          const pendingKey = (action: string) =>
            `film:${action}:${m.asset_id}`
          const busy =
            saving ||
            is(pendingKey('ready')) ||
            is(pendingKey('rejected')) ||
            is(pendingKey('in_review')) ||
            is(`film:approve:${m.asset_id}`) ||
            is(`film:reject:${m.asset_id}`)
          return (
            <>
              <div className="lt-context-menu-label" title={m.filename}>
                {m.filename.length > 18
                  ? `${m.filename.slice(0, 16)}…`
                  : m.filename}
              </div>
              {mi !== index ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setFilmMenu(null)
                    void goTo(mi, { scrollFilm: true })
                  }}
                >
                  打开本张
                </button>
              ) : null}
              <button
                type="button"
                disabled={busy || isReadyEmpty}
                title={
                  reviewModeOn && !isOwner
                    ? '审核开启：交审空框，通过后为无目标'
                    : '就绪且无框（负样本）'
                }
                onClick={() => void onFilmMarkEmpty(mi)}
              >
                {isReadyEmpty
                  ? '已是无目标'
                  : reviewModeOn && !isOwner
                    ? '交审为空（无目标）'
                    : '标为无目标'}
              </button>
              <button
                type="button"
                disabled={busy || st === 'ready'}
                onClick={() => void onFilmComplete(mi)}
              >
                {needsPeerReview ? '交审本张' : '提交本张'}
              </button>
              {isOwner && reviewModeOn && st === 'in_review' ? (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onFilmApprove(mi)}
                  >
                    通过
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onFilmReject(mi)}
                  >
                    驳回
                  </button>
                </>
              ) : null}
            </>
          )
        })()}
      </div>
    ) : null}
    </>
  )
}

export function AnnotatePage() {
  return (
    <RequireProject>
      <AnnotateInner />
    </RequireProject>
  )
}
