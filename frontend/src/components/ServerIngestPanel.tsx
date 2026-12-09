import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { ListPager } from './ListPager'
import { appToast } from '../store/toastStore'

export type IngestRun = {
  id: string
  project_id: string
  dataset_id: string | null
  job_id: string | null
  media_root: string | null
  yolo_root: string | null
  profile: string | null
  status: string
  stats: Record<string, unknown>
  error_message: string | null
  created_by: string
  created_at: string
}

type IngestsPage = {
  items: IngestRun[]
  total: number
  limit: number
  offset: number
}

const INGEST_PAGE_SIZE = 40

function statusLabel(s: string): string {
  if (s === 'pending') return '排队中'
  if (s === 'running') return '进行中'
  if (s === 'succeeded') return '已完成'
  if (s === 'failed') return '失败'
  return s
}

function statsLine(stats: Record<string, unknown>): string {
  const bits: string[] = []
  const n = (k: string) =>
    typeof stats[k] === 'number' ? (stats[k] as number) : null
  const processed = n('processed')
  const total = n('total')
  if (processed != null && total != null) bits.push(`进度 ${processed}/${total}`)
  const linked = n('linked')
  const reused = n('reused')
  const annotated = n('annotated')
  const members = n('membersAdded')
  if (linked) bits.push(`新链 ${linked}`)
  if (reused) bits.push(`复用 ${reused}`)
  if (annotated) bits.push(`标注 ${annotated}`)
  if (members) bits.push(`成员 ${members}`)
  return bits.join(' · ')
}

/**
 * library：只加载素材库（素材根）
 * dataset：只加载 YOLO 进数据集
 * embedded：无外层 panel/标题（嵌入弹层等）
 */
export function ServerIngestPanel({
  projectId,
  mode = 'library',
  defaultDatasetId,
  onSucceeded,
  embedded = false,
}: {
  projectId: string
  mode?: 'library' | 'dataset'
  defaultDatasetId?: string | null
  /** 某次加载从进行中变为成功时回调（用于刷新素材库/数据集列表） */
  onSucceeded?: (run: IngestRun) => void
  embedded?: boolean
}) {
  const { isOwner } = useProjectRoles(projectId)
  const { is, run } = useActionPending()
  const [mediaRoot, setMediaRoot] = useState('')
  const [yoloRoot, setYoloRoot] = useState('')
  const [datasetName, setDatasetName] = useState('')
  const [datasetId, setDatasetId] = useState(defaultDatasetId || '')
  const [target, setTarget] = useState<'new' | 'current'>(
    defaultDatasetId ? 'current' : 'new',
  )
  /** 空=未选；YOLO 加载必选，避免默认 detect 误解析其它任务类型 */
  const [profile, setProfile] = useState<
    '' | 'detect' | 'segment' | 'obb' | 'pose' | 'classify'
  >('')
  const [runs, setRuns] = useState<IngestRun[]>([])
  const [runsTotal, setRunsTotal] = useState(0)
  const [runsPage, setRunsPage] = useState(0)
  const statusByIdRef = useRef<Record<string, string>>({})
  const onSucceededRef = useRef(onSucceeded)
  onSucceededRef.current = onSucceeded
  const isLibrary = mode === 'library'
  const runsPageCount = Math.max(1, Math.ceil(runsTotal / INGEST_PAGE_SIZE))

  useEffect(() => {
    setDatasetId(defaultDatasetId || '')
    if (defaultDatasetId) setTarget('current')
  }, [defaultDatasetId])

  const reload = useCallback(
    async (pageIndex = 0) => {
      try {
        const offset = pageIndex * INGEST_PAGE_SIZE
        const page = await api<IngestsPage>(
          `/v1/projects/${projectId}/ingests?limit=${INGEST_PAGE_SIZE}&offset=${offset}`,
        )
        setRuns(page.items)
        setRunsTotal(page.total)
        setRunsPage(pageIndex)
      } catch (e) {
        appToast.error(formatError(e))
      }
    },
    [projectId],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  useEffect(() => {
    const busy = runs.some((r) => r.status === 'pending' || r.status === 'running')
    if (!busy) return
    const t = window.setInterval(() => void reload(runsPage), 1500)
    return () => window.clearInterval(t)
  }, [runs, reload, runsPage])

  useEffect(() => {
    const prev = statusByIdRef.current
    for (const r of runs) {
      const before = prev[r.id]
      if (
        before &&
        (before === 'pending' || before === 'running') &&
        r.status === 'succeeded'
      ) {
        onSucceededRef.current?.(r)
      }
    }
    statusByIdRef.current = Object.fromEntries(runs.map((r) => [r.id, r.status]))
  }, [runs])

  const canSubmit = isLibrary
    ? Boolean(mediaRoot.trim())
    : Boolean(yoloRoot.trim()) &&
      Boolean(profile) &&
      (target === 'current'
        ? Boolean(datasetId.trim())
        : Boolean(datasetName.trim()))

  const start = async () => {
    await run('ingest', async () => {
      try {
        const body: Record<string, unknown> = {}
        if (isLibrary) {
          body.media_root = mediaRoot.trim()
        } else {
          if (!profile) {
            appToast.error('请先选择任务类型')
            return
          }
          body.yolo_root = yoloRoot.trim()
          if (target === 'current') {
            if (!datasetId.trim()) {
              appToast.error('请先打开一个数据集，或改为新建')
              return
            }
            body.dataset_id = datasetId.trim()
          } else if (datasetName.trim()) {
            body.dataset_name = datasetName.trim()
          } else {
            appToast.error('请填写新建数据集名')
            return
          }
          body.profile = profile
        }
        const row = await api<IngestRun>(`/v1/projects/${projectId}/ingests`, {
          method: 'POST',
          body: JSON.stringify(body),
        })
        appToast.info('已提交服务器加载任务')
        await reload(0)
        if (row.status === 'succeeded') {
          onSucceededRef.current?.(row)
        }
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (!isOwner) return null

  const body = (
    <>
      {!embedded ? (
        <h2 style={{ margin: '0 0 0.35rem', fontSize: '0.95rem' }}>
          {isLibrary ? '从服务器加载到素材库' : '从服务器加载 YOLO 数据集'}
        </h2>
      ) : null}
      <p
        style={{
          margin: embedded ? '0 0 0.75rem' : '0 0 0.75rem',
          fontSize: 13,
          color: 'var(--lt-fg-muted)',
        }}
      >
        {isLibrary
          ? '填写 API 能访问的素材根目录（不上传）。源目录只读；同盘硬链接进库。更新后用同一路径再跑一次。关闭页面后再打开仍可看进度。'
          : '填写含 data.yaml 的 YOLO 根目录，写入数据集工作区标注。源目录只读。关页后再开仍可看进度。须先选任务类型（与 label 格式一致）；任一行解析失败会中止整次加载。'}
      </p>
      {isLibrary ? (
        <div
          style={{
            display: 'flex',
            gap: 8,
            flexWrap: 'wrap',
            alignItems: 'center',
          }}
        >
          <input
            className="lt-input"
            placeholder="素材根目录，如 /data/ingest/media"
            value={mediaRoot}
            onChange={(e) => setMediaRoot(e.target.value)}
            style={{ minWidth: 280, flex: 1 }}
          />
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={is('ingest') || !canSubmit}
            onClick={() => void start()}
          >
            {is('ingest') ? '提交中…' : '开始加载 / 更新'}
          </button>
        </div>
      ) : (
        <div style={{ display: 'grid', gap: 10 }}>
          <label
            style={{
              display: 'flex',
              gap: 8,
              alignItems: 'center',
              fontSize: 13,
              color: 'var(--lt-fg-muted)',
              whiteSpace: 'nowrap',
            }}
          >
            任务类型
            <select
              className="lt-input"
              value={profile}
              disabled={is('ingest')}
              aria-label="YOLO 加载任务类型"
              onChange={(e) =>
                setProfile(
                  e.target.value as
                    | ''
                    | 'detect'
                    | 'segment'
                    | 'obb'
                    | 'pose'
                    | 'classify',
                )
              }
              style={{ width: 160 }}
            >
              <option value="">请选择…</option>
              <option value="detect">检测框</option>
              <option value="segment">多边形分割</option>
              <option value="obb">旋转框</option>
              <option value="pose">关键点</option>
              <option value="classify">整图分类</option>
            </select>
          </label>
          <input
            className="lt-input"
            placeholder="YOLO 根目录（含 data.yaml）"
            value={yoloRoot}
            onChange={(e) => setYoloRoot(e.target.value)}
            style={{ width: '100%' }}
          />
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
                name="ingest-target"
                checked={target === 'new'}
                disabled={is('ingest')}
                onChange={() => setTarget('new')}
              />
              新建数据集
            </label>
            <label
              style={{
                display: 'inline-flex',
                gap: 6,
                alignItems: 'center',
                opacity: datasetId ? 1 : 0.5,
              }}
              title={datasetId ? undefined : '请先打开一个数据集'}
            >
              <input
                type="radio"
                name="ingest-target"
                checked={target === 'current'}
                disabled={is('ingest') || !datasetId}
                onChange={() => setTarget('current')}
              />
              加载到当前数据集（可非空，追加/更新）
            </label>
          </div>
          <div
            style={{
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              alignItems: 'center',
            }}
          >
            {target === 'new' ? (
              <input
                className="lt-input"
                placeholder="新建数据集名"
                value={datasetName}
                onChange={(e) => setDatasetName(e.target.value)}
                style={{ flex: '1 1 180px', minWidth: 140, maxWidth: 280 }}
              />
            ) : null}
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={is('ingest') || !canSubmit}
              onClick={() => void start()}
            >
              {is('ingest')
                ? '提交中…'
                : target === 'current'
                  ? '开始加载 / 更新'
                  : '开始加载'}
            </button>
          </div>
        </div>
      )}
      {runsTotal > 0 ? (
        <div style={{ marginTop: '0.85rem' }}>
          <ListPager
            page={runsPage}
            pageCount={runsPageCount}
            total={runsTotal}
            unit="条"
            onPrev={() => void reload(runsPage - 1)}
            onNext={() => void reload(runsPage + 1)}
          />
          <ul
            style={{
              listStyle: 'none',
              margin: 0,
              padding: 0,
              display: 'grid',
              gap: 8,
            }}
          >
            {runs.map((r) => (
              <li
                key={r.id}
                style={{
                  border: '1px solid var(--lt-border)',
                  borderRadius: 'var(--lt-radius)',
                  padding: '0.55rem 0.7rem',
                  fontSize: 13,
                }}
              >
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <span className="lt-badge">{statusLabel(r.status)}</span>
                  <span className="lt-muted">
                    {new Date(r.created_at).toLocaleString()}
                  </span>
                </div>
                <div style={{ marginTop: 4, color: 'var(--lt-fg-muted)' }}>
                  {r.media_root ? `素材 ${r.media_root}` : ''}
                  {r.media_root && r.yolo_root ? ' · ' : ''}
                  {r.yolo_root ? `YOLO ${r.yolo_root}` : ''}
                  {r.profile ? ` · 任务类型 ${r.profile}` : ''}
                </div>
                {statsLine(r.stats) ? (
                  <div style={{ marginTop: 2 }}>{statsLine(r.stats)}</div>
                ) : null}
                {r.error_message ? (
                  <div
                    style={{
                      marginTop: 4,
                      color: 'var(--lt-danger, #b42318)',
                    }}
                  >
                    {r.error_message}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p
          style={{
            margin: '0.75rem 0 0',
            fontSize: 12,
            color: 'var(--lt-fg-subtle)',
          }}
        >
          还没有加载任务。路径须在服务器 INGEST_ALLOW_ROOTS 白名单内，并与
          BLOB_LOCAL_ROOT 同一文件系统。
        </p>
      )}
    </>
  )

  if (embedded) return <div>{body}</div>

  return (
    <div className="lt-panel" style={{ padding: '1rem', marginBottom: '1rem' }}>
      {body}
    </div>
  )
}
