import { logWarn } from './log'

/**
 * 当前项目工作区上下文（单一 JSON），按领域归属嵌套（可达 3～4 层）。
 * localStorage 只作「上次选中」提示；打开页面必须用 API 校验归属，不符则清空。
 *
 * 归属树：
 *   Project
 *   ├── library（素材库浏览面）
 *   │     └── current → Project（当前选中的素材库节点）
 *   │           └── video → Project（library_id 约束）
 *   │                 └── extractJobId → video
 *   ├── dataset → Project
 *   │     ├── assetId（标注上次成员）
 *   │     └── versionId → Dataset
 *   └── assist → Project（标注台 AI 选型）
 *         ├── detectModelId
 *         └── segmentModelId
 *
 * labeltrace.project = {
 *   id, name,
 *   library: {
 *     browseKind: 'video' | 'image',
 *     listMode: 'tree' | 'flat',
 *     current: {
 *       id, name,
 *       video: { id, name, extractJobId } | null
 *     } | null
 *   },
 *   dataset: { id, name, assetId, versionId } | null,
 *   assist: { detectModelId, segmentModelId } | null
 * }
 *
 * 非项目域：
 *   labeltrace.session = { token, user: { id, username } }
 *   labeltrace.theme              ← 设备 UI 偏好，独立
 *   labeltrace.annotateShortcuts  ← 标注台快捷键覆盖，独立（见 annotation/shortcuts.ts）
 *   labeltrace.adminNavOpen       ← 后台侧栏分组展开，独立（见 AdminShell）
 *   labeltrace.videoClassifyJog   ← 视频分类前进/后退步长（秒|帧），独立（见 VideoClassifyPage）
 */

const PROJECT_KEY = 'labeltrace.project'

const LEGACY_FLAT = {
  projectId: 'labeltrace.projectId',
  projectName: 'labeltrace.projectName',
  datasetId: 'labeltrace.datasetId',
  folderId: 'labeltrace.folderId',
  extractJobId: 'labeltrace.lastExtractJobId',
} as const

export type WorkspaceNamedRef = {
  id: string
  name: string
}

export type WorkspaceLibraryVideo = {
  id: string
  name: string
  extractJobId: string | null
}

/** 当前选中的素材库节点（含嵌套 video） */
export type WorkspaceLibraryCurrent = {
  id: string
  name: string
  video: WorkspaceLibraryVideo | null
}

export type LibraryListMode = 'tree' | 'flat'

export type WorkspaceLibrary = {
  browseKind: 'video' | 'image'
  /** 素材库目录：层级浏览 / 全部打平 */
  listMode: LibraryListMode
  current: WorkspaceLibraryCurrent | null
}

export type WorkspaceDataset = {
  id: string
  name: string
  /** 标注页上次成员；URL ?asset= 优先 */
  assetId: string | null
  /** 只读浏览版本；URL ?version= 优先 */
  versionId: string | null
}

/** 标注台 AI 辅助选型（换项目清空） */
export type WorkspaceAssist = {
  detectModelId: string | null
  segmentModelId: string | null
}

export type WorkspaceProject = {
  id: string
  name: string
  library: WorkspaceLibrary
  dataset: WorkspaceDataset | null
  assist: WorkspaceAssist | null
}

function emptyLibrary(): WorkspaceLibrary {
  return { browseKind: 'video', listMode: 'tree', current: null }
}

function asListMode(v: unknown): LibraryListMode {
  return v === 'flat' ? 'flat' : 'tree'
}

function emptyAssist(): WorkspaceAssist {
  return { detectModelId: null, segmentModelId: null }
}

function emptyProject(id: string, name: string): WorkspaceProject {
  return {
    id,
    name,
    library: emptyLibrary(),
    dataset: null,
    assist: null,
  }
}

function asLibraryVideo(v: unknown): WorkspaceLibraryVideo | null {
  if (!v || typeof v !== 'object') return null
  const o = v as { id?: unknown; name?: unknown; extractJobId?: unknown }
  if (typeof o.id !== 'string' || !o.id) return null
  return {
    id: o.id,
    name: typeof o.name === 'string' ? o.name : '',
    extractJobId:
      typeof o.extractJobId === 'string' && o.extractJobId
        ? o.extractJobId
        : null,
  }
}

function asLibraryCurrent(v: unknown): WorkspaceLibraryCurrent | null {
  if (!v || typeof v !== 'object') return null
  const o = v as { id?: unknown; name?: unknown; video?: unknown }
  if (typeof o.id !== 'string' || !o.id) return null
  return {
    id: o.id,
    name: typeof o.name === 'string' ? o.name : '',
    video: asLibraryVideo(o.video),
  }
}

function asDataset(v: unknown): WorkspaceDataset | null {
  if (!v || typeof v !== 'object') return null
  const o = v as {
    id?: unknown
    name?: unknown
    assetId?: unknown
    versionId?: unknown
  }
  if (typeof o.id !== 'string' || !o.id) return null
  return {
    id: o.id,
    name: typeof o.name === 'string' ? o.name : '',
    assetId: typeof o.assetId === 'string' && o.assetId ? o.assetId : null,
    versionId:
      typeof o.versionId === 'string' && o.versionId ? o.versionId : null,
  }
}

function asAssist(v: unknown): WorkspaceAssist | null {
  if (!v || typeof v !== 'object') return null
  const o = v as {
    detectModelId?: unknown
    segmentModelId?: unknown
  }
  return {
    detectModelId:
      typeof o.detectModelId === 'string' && o.detectModelId
        ? o.detectModelId
        : null,
    segmentModelId:
      typeof o.segmentModelId === 'string' && o.segmentModelId
        ? o.segmentModelId
        : null,
  }
}

function asBrowseKind(v: unknown): 'video' | 'image' {
  if (v === 'image') return 'image'
  // 旧版 browseKind=extract 已迁到侧栏「素材(抽帧)」，回退视频 Tab
  return 'video'
}

/**
 * 兼容：
 * - v3 library.current
 * - v2 library.folder（及 folder 与 video 并列）
 * - v1 根级 folderId / extractJobId
 */
function normalizeFromAny(raw: unknown): WorkspaceProject | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (typeof o.id !== 'string' || !o.id) return null
  const name = typeof o.name === 'string' ? o.name : ''

  let library: WorkspaceLibrary = emptyLibrary()

  if (o.library && typeof o.library === 'object') {
    const lib = o.library as Record<string, unknown>
    library.browseKind = asBrowseKind(lib.browseKind)
    library.listMode = asListMode(lib.listMode)

    const nestedCurrent =
      asLibraryCurrent(lib.current) || asLibraryCurrent(lib.folder)
    if (nestedCurrent) {
      library.current = nestedCurrent
    } else if (lib.folder && typeof lib.folder === 'object') {
      // v2：folder 与 video 并列
      const f = lib.folder as { id?: unknown; name?: unknown }
      if (typeof f.id === 'string' && f.id) {
        const video = asLibraryVideo(lib.video) || null
        library.current = {
          id: f.id,
          name: typeof f.name === 'string' ? f.name : '',
          video,
        }
      }
    }
  } else {
    const folderId = typeof o.folderId === 'string' ? o.folderId : null
    if (folderId) {
      library.current = {
        id: folderId,
        name: '',
        video: null,
      }
    }
  }

  const dataset = asDataset(o.dataset)
  const assist = asAssist(o.assist)

  return { id: o.id, name, library, dataset, assist }
}

function migrateLegacyFlat(): WorkspaceProject | null {
  const id = localStorage.getItem(LEGACY_FLAT.projectId)
  if (!id) {
    for (const k of Object.values(LEGACY_FLAT)) localStorage.removeItem(k)
    return null
  }
  const name = localStorage.getItem(LEGACY_FLAT.projectName) || ''
  const datasetId = localStorage.getItem(LEGACY_FLAT.datasetId)
  const folderId = localStorage.getItem(LEGACY_FLAT.folderId)
  const next: WorkspaceProject = {
    id,
    name,
    library: {
      browseKind: 'video',
      listMode: 'tree',
      current: folderId
        ? { id: folderId, name: '', video: null }
        : null,
    },
    dataset: datasetId
      ? { id: datasetId, name: '', assetId: null, versionId: null }
      : null,
    assist: null,
  }
  // 旧 extractJobId 无 video 无法可靠挂靠，丢弃（进素材库选视频后会重新写入）
  void localStorage.getItem(LEGACY_FLAT.extractJobId)
  localStorage.setItem(PROJECT_KEY, JSON.stringify(next))
  for (const k of Object.values(LEGACY_FLAT)) localStorage.removeItem(k)
  return next
}

export function readWorkspaceProject(): WorkspaceProject | null {
  const raw = localStorage.getItem(PROJECT_KEY)
  if (raw) {
    try {
      const normalized = normalizeFromAny(JSON.parse(raw))
      if (normalized) {
        localStorage.setItem(PROJECT_KEY, JSON.stringify(normalized))
        return normalized
      }
    } catch (err) {
      // 损坏的工作区 JSON：降级到 legacy 迁移或空
      logWarn('workspace_json_invalid', err, { key: PROJECT_KEY })
    }
  }
  return migrateLegacyFlat()
}

export function writeWorkspaceProject(p: WorkspaceProject | null): void {
  if (!p) {
    localStorage.removeItem(PROJECT_KEY)
    return
  }
  localStorage.setItem(PROJECT_KEY, JSON.stringify(p))
}

function update(mutator: (p: WorkspaceProject) => WorkspaceProject): void {
  const cur = readWorkspaceProject()
  if (!cur) return
  writeWorkspaceProject(mutator(cur))
}

function assertProject(projectId?: string | null): WorkspaceProject | null {
  const cur = readWorkspaceProject()
  if (!cur) return null
  if (projectId && cur.id !== projectId) return null
  return cur
}

export function setWorkspaceProject(
  id: string | null,
  name: string | null = null,
): void {
  if (!id) {
    writeWorkspaceProject(null)
    return
  }
  const prev = readWorkspaceProject()
  if (prev && prev.id === id) {
    writeWorkspaceProject({
      ...prev,
      name: name ?? prev.name,
    })
    return
  }
  writeWorkspaceProject(emptyProject(id, name || ''))
}

export function clearWorkspaceProject(): void {
  writeWorkspaceProject(null)
  for (const k of Object.values(LEGACY_FLAT)) localStorage.removeItem(k)
}

/* ── dataset → Project ──────────────────────────────── */

export function getStoredDataset(): WorkspaceDataset | null {
  return readWorkspaceProject()?.dataset ?? null
}

export function getStoredDatasetId(): string | null {
  return getStoredDataset()?.id ?? null
}

export function setStoredDataset(
  dataset: { id: string; name: string } | null,
  {
    projectId,
    keepChildren,
  }: { projectId?: string | null; keepChildren?: boolean } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    if (!dataset) return { ...p, dataset: null }
    const same = p.dataset?.id === dataset.id
    return {
      ...p,
      dataset: {
        id: dataset.id,
        name: dataset.name,
        assetId: same || keepChildren ? p.dataset?.assetId ?? null : null,
        versionId: same || keepChildren ? p.dataset?.versionId ?? null : null,
      },
    }
  })
}

export function getStoredDatasetAssetId(): string | null {
  return getStoredDataset()?.assetId ?? null
}

export function setStoredDatasetAssetId(
  assetId: string | null,
  {
    projectId,
    datasetId,
  }: { projectId?: string | null; datasetId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    if (!p.dataset) return p
    if (datasetId && p.dataset.id !== datasetId) return p
    return { ...p, dataset: { ...p.dataset, assetId } }
  })
}

export function getStoredDatasetVersionId(): string | null {
  return getStoredDataset()?.versionId ?? null
}

export function setStoredDatasetVersionId(
  versionId: string | null,
  {
    projectId,
    datasetId,
  }: { projectId?: string | null; datasetId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    if (!p.dataset) return p
    if (datasetId && p.dataset.id !== datasetId) return p
    return { ...p, dataset: { ...p.dataset, versionId } }
  })
}

/* ── library.current → Project ──────────────────────── */

export function getStoredLibrary(): WorkspaceLibraryCurrent | null {
  return readWorkspaceProject()?.library.current ?? null
}

export function getStoredLibraryId(): string | null {
  return getStoredLibrary()?.id ?? null
}

/** 换素材库时整棵 current 子树（含 video/extract）替换 */
export function setStoredLibrary(
  library: { id: string; name: string } | null,
  { projectId }: { projectId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    if (!library) {
      return { ...p, library: { ...p.library, current: null } }
    }
    const same = p.library.current?.id === library.id
    return {
      ...p,
      library: {
        ...p.library,
        current: {
          id: library.id,
          name: library.name,
          video: same ? p.library.current?.video ?? null : null,
        },
      },
    }
  })
}

/* ── library.current.video → current ────────────────── */

export function getStoredLibraryVideo(): WorkspaceLibraryVideo | null {
  return getStoredLibrary()?.video ?? null
}

export function getStoredExtractJobId(): string | null {
  return getStoredLibraryVideo()?.extractJobId ?? null
}

export function setStoredLibraryVideo(
  video: { id: string; name?: string; extractJobId?: string | null } | null,
  { projectId }: { projectId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    const current = p.library.current
    if (!current) return p
    if (!video) {
      return {
        ...p,
        library: {
          ...p.library,
          current: { ...current, video: null },
        },
      }
    }
    const same = current.video?.id === video.id
    return {
      ...p,
      library: {
        ...p.library,
        current: {
          ...current,
          video: {
            id: video.id,
            name: video.name ?? (same ? current.video?.name ?? '' : ''),
            extractJobId:
              video.extractJobId !== undefined
                ? video.extractJobId
                : same
                  ? current.video?.extractJobId ?? null
                  : null,
          },
        },
      },
    }
  })
}

export function setStoredExtractJobId(
  extractJobId: string | null,
  {
    projectId,
    videoId,
  }: { projectId?: string | null; videoId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    const current = p.library.current
    if (!current) return p
    const vid = current.video
    if (!vid) {
      if (!extractJobId || !videoId) return p
      return {
        ...p,
        library: {
          ...p.library,
          current: {
            ...current,
            video: { id: videoId, name: '', extractJobId },
          },
        },
      }
    }
    if (videoId && vid.id !== videoId) return p
    return {
      ...p,
      library: {
        ...p.library,
        current: {
          ...current,
          video: { ...vid, extractJobId },
        },
      },
    }
  })
}

export function getStoredBrowseKind(): 'video' | 'image' {
  return readWorkspaceProject()?.library.browseKind ?? 'video'
}

export function setStoredBrowseKind(
  browseKind: 'video' | 'image',
  { projectId }: { projectId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => ({
    ...p,
    library: { ...p.library, browseKind },
  }))
}

export function getStoredLibraryListMode(): LibraryListMode {
  return readWorkspaceProject()?.library.listMode ?? 'tree'
}

export function setStoredLibraryListMode(
  listMode: LibraryListMode,
  { projectId }: { projectId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => ({
    ...p,
    library: { ...p.library, listMode },
  }))
}

export function getStoredAssist(): WorkspaceAssist | null {
  return readWorkspaceProject()?.assist ?? null
}

export function setStoredAssistModels(
  next: { detectModelId?: string | null; segmentModelId?: string | null },
  { projectId }: { projectId?: string | null } = {},
): void {
  if (!assertProject(projectId)) return
  update((p) => {
    const cur = p.assist ?? emptyAssist()
    return {
      ...p,
      assist: {
        detectModelId:
          next.detectModelId !== undefined
            ? next.detectModelId
            : cur.detectModelId,
        segmentModelId:
          next.segmentModelId !== undefined
            ? next.segmentModelId
            : cur.segmentModelId,
      },
    }
  })
}

export function clearProjectScopedStorage(): void {
  const cur = readWorkspaceProject()
  if (!cur) {
    clearWorkspaceProject()
    return
  }
  writeWorkspaceProject({
    ...cur,
    library: emptyLibrary(),
    dataset: null,
    assist: null,
  })
}
