export type Project = { id: string; name: string }

export type Library = {
  id: string
  project_id: string
  parent_id: string | null
  name: string
  path: string
  created_at?: string | null
  created_by?: string | null
  created_by_username?: string | null
  /** 该素材库内直接存放的库可见视频 / 图片数 */
  video_count?: number
  image_count?: number
  /** 直接子素材库数量 */
  child_count?: number
}

/** GET /projects/{id}/libraries?flat=true 分页 */
export type LibrariesPage = {
  items: Library[]
  total: number
  limit: number
  offset: number
}

export type Asset = {
  id: string
  project_id: string
  media_kind: 'image' | 'video' | 'frame'
  library_id: string | null
  /** 列表接口：当前浏览的素材库（挂载）；可与 library_id 主归属不同 */
  mounted_library_id?: string | null
  library_visible: boolean
  origin: string
  content_hash: string
  storage_backend: string
  storage_key: string
  filename: string
  /** 相对入库根或导入包内路径；上传/抽帧通常为空 */
  source_path?: string | null
  /** 服务端硬链接入库时的源文件绝对路径 */
  source_abspath?: string | null
  mime: string | null
  width: number | null
  height: number | null
  duration_ms: number | null
  fps: number | null
  /** 视频总帧数（容器声明或时长×帧率估算）；历史可空 */
  frame_count?: number | null
  /** 对象字节数；历史可空 */
  size_bytes?: number | null
  parent_video_id: string | null
  frame_index: number | null
  extract_job_id: string | null
  /** 素材库列表：该视频是否已有成功抽帧任务 */
  extracted?: boolean
}

export type AssetsPage = {
  items: Asset[]
  total: number
  limit: number
  offset: number
}

export type ExtractJob = {
  id: string
  project_id: string
  video_asset_id: string
  job_id: string | null
  /** 显示名；空则 UI 回退视频名+参数 */
  name?: string | null
  mode: string
  stride: number | null
  interval_ms: number | null
  options: Record<string, unknown>
  status: string
  stats: Record<string, unknown>
  error_message: string | null
  created_by: string
}

/** 视频分类时间段（同一时段可多标签；采样后加入数据集为 frame） */
export type VideoClassifySegment = {
  id: string
  dataset_id: string
  video_asset_id: string
  /** 与 class_ids[0] 同步，兼容旧读法 */
  class_id: string
  /** 本段全部整图类，至少 1 个 */
  class_ids?: string[]
  start_ms: number
  end_ms: number
  /** 段内每隔 N 帧取 1 帧；1=逐帧；无上限 */
  frame_stride: number
  status: 'draft' | 'sampling' | 'ready' | 'failed' | string
  stats: Record<string, unknown>
  error_message: string | null
  job_id: string | null
  created_by: string
  created_at?: string | null
}

export type VideoClassifySampleEstimate = {
  dataset_id: string
  video_asset_id: string
  fps: number | null
  draft_count: number
  estimable: boolean
  estimated_total: number | null
  items: Array<{
    segment_id: string
    status: string
    start_ms: number
    end_ms: number
    frame_stride: number
    estimated_frames: number | null
  }>
}

export type VideoClassifySampleDraftsOut = {
  enqueued: number
  skipped_ready: number
  skipped_sampling: number
  items: VideoClassifySegment[]
}

/** 项目级抽帧任务（批量加入数据集 / 抽帧素材页筛选） */
export type ProjectExtractJob = {
  id: string
  project_id: string
  video_asset_id: string
  video_filename: string | null
  /** 显示名；空则 UI 回退视频名+参数 */
  name?: string | null
  mode: string
  stride: number | null
  interval_ms: number | null
  status: string
  stats: Record<string, unknown>
  remaining_frame_count: number
  in_dataset_count: number | null
  created_by: string
  created_at: string | null
}

export type ProjectExtractJobsPage = {
  items: ProjectExtractJob[]
  total: number
  limit: number
  offset: number
}

/** 项目级抽帧结果（侧栏「素材(抽帧)」） */
export type ProjectExtractFrame = {
  asset_id: string
  filename: string
  created_at: string | null
  library_id: string | null
  library_name: string | null
  extract_job_id: string
  extract_job_name: string | null
  extract_job_mode: string
  extract_job_stride: number | null
  extract_job_interval_ms: number | null
  video_asset_id: string
  video_filename: string | null
  frame_index: number | null
  time_ms: number | null
}

export type ProjectExtractFramesPage = {
  items: ProjectExtractFrame[]
  total: number
  limit: number
  offset: number
}

export type FrameCandidate = {
  id: string
  frame_index: number | null
  time_ms: number
  time_label: string
  filename: string
  extract_job_id: string | null
  parent_video_id: string | null
}

export type FrameCandidatesPage = {
  items: FrameCandidate[]
  total: number
  limit: number
  offset: number
}

export type ProjectClass = {
  id: string
  project_id: string
  name: string
  color?: string | null
  created_by?: string | null
  created_by_username?: string | null
  created_at?: string | null
}

export type Tag = {
  id: string
  project_id: string
  name: string
  created_by?: string | null
  created_by_username?: string | null
  created_at?: string | null
  /** 库可见素材挂载数 */
  asset_count?: number
  /** 未删除数据集挂载数 */
  dataset_count?: number
  /** 未删除模型挂载数 */
  model_count?: number
}

/** 项目级素材搜索 / 按标签筛选返回的库可见素材摘要 */
export type TaggedAsset = {
  id: string
  filename: string
  media_kind: 'image' | 'video' | string
  library_id: string | null
  library_name?: string | null
  tags?: { id: string; name: string }[]
  created_by?: string | null
  created_by_username?: string | null
  created_at?: string | null
}

export type DatasetClass = {
  id: string
  name: string
  idx: number
  color?: string | null
}

export type Dataset = {
  id: string
  project_id: string
  name: string
  tags: Pick<Tag, 'id' | 'name'>[]
  classes: DatasetClass[]
  enabled_annotation_types: string[]
  created_at?: string | null
  created_by?: string | null
  created_by_username?: string | null
  /** 成员张数 */
  member_count?: number
  /** 就绪（ready）张数；submitted_count 为兼容别名 */
  ready_count?: number
  submitted_count?: number
  /** off | on；默认 off */
  review_mode?: 'off' | 'on' | string
}

/** PUT /datasets/{id}/classes：最终启用态 + 因仍被标注引用而未停用的类别 */
export type DatasetClassesPutResult = Dataset & {
  skipped_disable_class_ids?: string[]
  skipped_disable_names?: string[]
  skippedDisableClassIds?: string[]
  skippedDisableNames?: string[]
}

/** 成员缩略图叠加用轻量几何 */
export type DatasetPreviewShape = {
  type: string
  classId?: string
  class_id?: string
  className?: string | null
  class_name?: string | null
  color?: string | null
  bbox?: number[] | null
}

export type DatasetClassCount = {
  classId?: string
  class_id?: string
  name: string
  color?: string | null
  count: number
}

export type DatasetAsset = {
  asset_id: string
  split: string
  media_kind: string
  filename: string
  /** 工作区标注状态；无记录则为 null/undefined */
  annotation_status?:
    | 'in_review'
    | 'rejected'
    | 'ready'
    | 'submitted'
    | 'draft'
    | null
  /** 驳回待改（status=rejected） */
  annotation_rejected?: boolean
  /** 驳回原因（可空） */
  reject_reason?: string | null
  assignee_user_id?: string | null
  assignee_username?: string | null
  /** 当前有未处理自动标注结果 */
  has_assist_suggestion?: boolean
  /** 当前工作区几何含 origin=assist */
  has_assist_shapes?: boolean
  /** 当前 assist 几何上的模型显示名 */
  assist_model_name?: string | null
  /** 本页叠加预览（服务端从标注抽取） */
  preview_shapes?: DatasetPreviewShape[]
}

export type DatasetMemberStatusCounts = {
  all: number
  none: number
  /** @deprecated 恒 0 */
  draft?: number
  in_review?: number
  rejected?: number
  ready?: number
  /** 兼容旧字段，等于 ready */
  submitted: number
  /** 就绪且无 shapes */
  ready_empty?: number
  todo_annotate?: number
  has_assist_suggestion?: number
  has_assist_shapes?: number
}

export type DatasetAssetsPage = {
  items: DatasetAsset[]
  total: number
  limit: number
  offset: number
  status_counts: DatasetMemberStatusCounts
  /** 可见成员上的类别实例计数（count>0）；按 count 降序 */
  class_counts?: DatasetClassCount[]
}

export type TaggedAssetsPage = {
  items: TaggedAsset[]
  total: number
  limit: number
  offset: number
}

import type { AnnotationShapesPayload as AnnotationShapes } from './annotationShapes'

export type ProjectMember = {
  user_id: string
  username: string
  roles: Array<'owner' | 'annotator' | 'viewer' | string>
}

export type MemberSource =
  | {
      kind: 'extract'
      extractJobId: string
      videoId: string | null
      videoName: string | null
      mode: string | null
      stride: number | null
      intervalMs: number | null
      frameCount: number
      /** 源视频 fps；缺则无法用时间换算帧号 */
      videoFps?: number | null
      frameIndexMin?: number | null
      frameIndexMax?: number | null
      timeMsMin?: number | null
      timeMsMax?: number | null
    }
  | { kind: 'upload'; imageCount: number }
  | { kind: 'ingest'; imageCount: number }
  | {
      kind: 'import'
      importId: string | null
      packageName?: string | null
      imageCount: number
    }

export type {
  AnnotationShape,
  AnnotationShapesPayload as AnnotationShapes,
  ClassificationShape,
  KeypointShape,
  MaskShape,
  ObbShape,
  PolygonShape,
  RectShape,
} from './annotationShapes'

export type Annotation = {
  dataset_id: string
  asset_id: string
  shapes: AnnotationShapes
  status: string
  rejected_at?: string | null
  rejected_by?: string | null
  reject_reason?: string | null
  annotated_at?: string | null
  annotated_by?: string | null
  approved_at?: string | null
  approved_by?: string | null
  updated_by: string
  updated_at: string | null
}

export type ProjectTodoKind = 'annotate_mine' | 'reject_mine' | 'review'
export type ProjectTodoFromKind = 'assign' | 'reject' | 'submit'

export type ProjectTodo = {
  kind: ProjectTodoKind
  summary: string
  count: number
  dataset_id: string
  dataset_name: string
  /** 项目内相对路径，如 annotate?dataset=…&scope=mine */
  href: string
  /** 进入当前待办态的最近时间；可空 */
  arrived_at?: string | null
  /** assign=指派 / reject=驳回 / submit=交审 */
  from_kind?: ProjectTodoFromKind | null
  from_user_id?: string | null
  from_username?: string | null
}

export type ProjectTodosPage = {
  items: ProjectTodo[]
  total: number
  limit: number
  offset: number
}

export type VersionClass = { id: string; name: string }

export type Version = {
  id: string
  dataset_id: string
  dataset_name?: string | null
  name: string
  parent_id: string | null
  classes: VersionClass[]
  enabled_annotation_types: unknown[]
  member_sources: unknown[]
  change_summary: {
    added?: number
    removed?: number
    changedAnnotations?: number
    split?: {
      mode?: 'random' | 'preserve' | string
      seed?: number | null
      ratios?: { train?: number; val?: number; test?: number }
      counts?: { train?: number; val?: number; test?: number }
    }
  } | null
  created_by: string
  created_by_username?: string | null
  note: string | null
  created_at: string
  entry_count: number
}

export type VersionsPage = {
  items: Version[]
  total: number
  limit: number
  offset: number
}

export type VersionManifestEntry = {
  assetId: string
  contentHash?: string
  split: string
  mediaKind: string
  filename: string
  shapes: AnnotationShapes
  annotationStatus?: string
  parentVideoId?: string | null
  frameIndex?: number | null
  annotatedAt?: string | null
  annotatedBy?: string | null
  approvedAt?: string | null
  approvedBy?: string | null
  rejectedAt?: string | null
  rejectedBy?: string | null
  rejectReason?: string | null
}

export type VersionManifest = {
  entries: VersionManifestEntry[]
  total?: number
  limit?: number
  offset?: number
  status_counts?: DatasetMemberStatusCounts
}

export type AssetLineage = {
  assetId: string
  origin: string
  importId: string | null
  path: string | null
  filename: string
  mediaKind: string
  libraryVisible: boolean
  tags: { id: string; name: string }[]
  datasets: {
    datasetId: string
    name: string
    split: string
    annotationUpdatedBy: string | null
    annotationUpdatedAt: string | null
  }[]
  versions: { versionId: string; name: string; datasetId: string }[]
  parentVideoId?: string | null
  frameIndex?: number | null
  extractJobId?: string | null
}

export type MlModelFile = {
  id: string
  kind: string
  filename: string
  size_bytes: number
}

export type MlModel = {
  id: string
  project_id: string
  name: string
  source: 'import' | 'training' | string
  status: string
  framework: string
  format: string
  version_id: string | null
  training_run_id: string | null
  classes: { id?: string; name?: string }[]
  metrics: Record<string, unknown> | null
  notes: string | null
  desc: string | null
  created_by: string
  created_at: string
  files: MlModelFile[]
  tags: { id: string; name: string }[]
}

export type MlModelsPage = {
  items: MlModel[]
  total: number
  limit: number
  offset: number
}

export type TrainingRun = {
  id: string
  project_id: string
  version_id: string
  dataset_id: string
  executor: string
  status: string
  config: Record<string, unknown>
  progress: Record<string, unknown> | null
  metrics: Record<string, unknown> | null
  error_message: string | null
  job_id: string | null
  created_by: string
  created_at: string
  finished_at: string | null
  model_id?: string | null
}

export type TrainingRunsPage = {
  items: TrainingRun[]
  total: number
  limit: number
  offset: number
}

export type InferClassCount = {
  name: string
  count: number
  images?: number
  avgScore?: number | null
  minScore?: number | null
  maxScore?: number | null
  tp?: number
  fp?: number
  fn?: number
  precision?: number | null
  recall?: number | null
  f1?: number | null
}

export type InferEvalSummary = {
  source?: string
  iou?: number
  imagesWithGt?: number
  tp?: number
  fp?: number
  fn?: number
  precision?: number | null
  recall?: number | null
  f1?: number | null
}

export type InferResultSummary = {
  processed?: number
  skipped?: number
  boxCount?: number
  imagesWithBoxes?: number
  emptyImages?: number
  avgScore?: number | null
  byClass?: InferClassCount[]
  eval?: InferEvalSummary | null
}

export type InferenceRun = {
  id: string
  project_id: string
  model_id: string
  name: string
  executor: string
  input_kind: 'library' | 'dataset' | 'assets' | string
  input_ref: Record<string, unknown>
  config: Record<string, unknown>
  status: string
  progress: Record<string, unknown> | null
  error_message: string | null
  result_summary: InferResultSummary | null
  job_id: string | null
  created_by: string
  created_at: string
  finished_at: string | null
}

export type InferenceRunsPage = {
  items: InferenceRun[]
  total: number
  limit: number
  offset: number
}

export type PredictionItem = {
  id: string
  asset_id: string
  shapes: Record<string, unknown>[]
}

export type PredictionsPage = {
  items: PredictionItem[]
  total: number
  limit: number
  offset: number
}

export type ProjectJob = {
  id: string
  job_type: string
  /** 显示名；缺省时前端回退类型中文名 */
  name?: string | null
  status: string
  progress: number | null
  error_message: string | null
  project_id: string | null
  project_name?: string | null
  created_by: string | null
  created_by_username?: string | null
  cancel_requested: boolean
  /** running 时协作暂停；收尾后 status=paused */
  pause_requested?: boolean
  attempt: number
  created_at: string
  started_at: string | null
  finished_at: string | null
  updated_at: string
  /** 工作区 API 返回；超管台可不返回 */
  can_manage?: boolean
  result?: Record<string, unknown> | null
  /** 详情接口返回；列表可为 null */
  payload?: Record<string, unknown> | null
}

export type ProjectJobsPage = {
  items: ProjectJob[]
  total: number
  limit: number
  offset: number
}
