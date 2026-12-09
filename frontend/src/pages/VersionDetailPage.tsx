import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type { TrainingRun, Version } from '../lib/types'
import {
  EXPORT_PROFILE_LABEL,
  runYoloExport,
  type ExportProfile,
} from '../lib/versionExport'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { useAppStore } from '../store/appStore'
import { appConfirm } from '../store/dialogStore'
import { appToast } from '../store/toastStore'
import { setStoredDataset } from '../lib/workspaceStorage'

function formatCreatedAt(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function formatSourceLine(raw: unknown): string | null {
  if (!raw || typeof raw !== 'object') return null
  const s = raw as Record<string, unknown>
  const kind = String(s.kind || '')
  if (kind === 'extract') {
    const n = Number(s.frameCount ?? 0)
    const video = typeof s.videoName === 'string' ? s.videoName : '视频'
    return `抽帧 · ${video}（${n} 张）`
  }
  if (kind === 'upload') {
    return `上传图片（${Number(s.imageCount ?? 0)} 张）`
  }
  if (kind === 'ingest') {
    return `服务器导入（${Number(s.imageCount ?? 0)} 张）`
  }
  if (kind === 'import') {
    const pkg = typeof s.packageName === 'string' ? s.packageName : 'YOLO 包'
    return `YOLO 导入 · ${pkg}（${Number(s.imageCount ?? 0)} 张）`
  }
  return null
}

function VersionDetailInner() {
  const pp = useProjectPath()
  const { versionId } = useParams<{ versionId: string }>()
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const { canWrite, isOwner } = useProjectRoles(projectId)
  const [version, setVersion] = useState<Version | null>(null)
  const [loading, setLoading] = useState(true)
  const [exportProfile, setExportProfile] = useState<ExportProfile>('detect')
  const [exporting, setExporting] = useState(false)
  const { is, run } = useActionPending()

  const reload = useCallback(async () => {
    if (!versionId) return
    setLoading(true)
    try {
      const ver = await api<Version>(`/v1/versions/${versionId}`)
      setVersion(ver)
      if (ver.dataset_id) {
        setStoredDataset(
          {
            id: ver.dataset_id,
            name: ver.dataset_name || '',
          },
          { projectId },
        )
      }
    } catch (e) {
      appToast.error(formatError(e))
      setVersion(null)
    } finally {
      setLoading(false)
    }
  }, [versionId, projectId])

  useEffect(() => {
    void reload()
  }, [reload])

  const exportYolo = async () => {
    if (!version) return
    const profile = exportProfile
    const profileName = EXPORT_PROFILE_LABEL[profile]
    setExporting(true)
    appToast.info(`正在导出 ${version.name}（${profileName}）…`, {
      id: 'export',
      duration: 0,
    })
    try {
      const n = await runYoloExport(version.id, profile, (msg) => {
        appToast.info(
          `正在导出 ${version.name}（${profileName}）… ${msg}`,
          { id: 'export', duration: 0 },
        )
      })
      appToast.success(
        `已下载 YOLO ${profileName} 包${n != null ? `（${n} 张）` : ''} · ${version.name}`,
        { id: 'export' },
      )
    } catch (e) {
      appToast.error(formatError(e), { id: 'export' })
    } finally {
      setExporting(false)
    }
  }

  const applyToWorkspace = async () => {
    if (!version) return
    const ok = await appConfirm({
      title: '应用到工作区',
      description:
        `将版本「${version.name}」合并到数据集「${version.dataset_name || ''}」的当前工作区？\n` +
        `· 同图：覆盖工作区标注（变为草稿）\n` +
        `· 快照多出的图：加入工作区\n` +
        `· 工作区多出的图：保留\n` +
        `不会修改该版本快照本身。`,
      confirmLabel: '应用',
    })
    if (!ok) return
    await run('apply', async () => {
      try {
        const r = await api<{
          added: number
          overwritten: number
          skipped: number
          dataset_id: string
        }>(`/v1/versions/${version.id}/apply-to-workspace`, {
          method: 'POST',
        })
        appToast.success(
          `已应用到工作区：新增 ${r.added} · 覆盖 ${r.overwritten}` +
            (r.skipped ? ` · 跳过 ${r.skipped}` : ''),
        )
        setStoredDataset(
          {
            id: r.dataset_id,
            name: version.dataset_name || '',
          },
          { projectId },
        )
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (loading && !version) return <LoadingBlock />

  if (!version) {
    return (
      <StateBlock
        title="版本不存在"
        description="该版本可能已删除，或不属于当前项目。"
        action={
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            onClick={() => navigate(pp('/versions'))}
          >
            返回版本列表
          </button>
        }
      />
    )
  }

  const split = version.change_summary?.split
  const ratios = split?.ratios
  const counts = split?.counts
  const fmtRatio = (n: number | undefined) =>
    n == null ? '—' : `${Math.round(n * 100)}%`
  const sourceLines = (version.member_sources || [])
    .map(formatSourceLine)
    .filter((x): x is string => Boolean(x))

  const listHref = version.dataset_id
    ? pp(`/versions?dataset=${version.dataset_id}`)
    : '/versions'

  const splitSummary =
    counts != null
      ? `训练 ${counts.train ?? 0} · 验证 ${counts.val ?? 0} · 测试 ${counts.test ?? 0}`
      : `${version.entry_count} 张图`

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <nav
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 4,
              alignItems: 'center',
              marginBottom: 8,
            }}
          >
            <Link to={listHref} className="lt-btn lt-btn-ghost">
              版本列表
            </Link>
            <span className="lt-muted">/</span>
            <span style={{ fontWeight: 600 }}>{version.name}</span>
          </nav>
          <h1 style={{ margin: 0 }}>{version.name}</h1>
          <p style={{ margin: '0.35rem 0 0' }}>
            {version.dataset_name || '数据集'} · 只读快照 · {splitSummary}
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
          <Link
            to={pp(`/annotate?version=${version.id}`)}
            className="lt-btn lt-btn-primary"
          >
            查看快照
          </Link>
          <Link
            to={pp(`/annotate?dataset=${version.dataset_id}`)}
            className="lt-btn"
          >
            打开工作区
          </Link>
        </div>
      </div>

      <section
        className="lt-panel"
        style={{ padding: '1rem', marginBottom: '1rem' }}
      >
        <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
          版本信息
        </h2>
        <dl
          style={{
            display: 'grid',
            gridTemplateColumns: 'auto 1fr',
            gap: '0.45rem 1.25rem',
            margin: 0,
            fontSize: 14,
          }}
        >
          <dt style={{ color: 'var(--lt-fg-muted)' }}>发版时间</dt>
          <dd style={{ margin: 0 }}>{formatCreatedAt(version.created_at)}</dd>
          <dt style={{ color: 'var(--lt-fg-muted)' }}>发版人</dt>
          <dd style={{ margin: 0 }}>
            {version.created_by_username || version.created_by || '—'}
          </dd>
          <dt style={{ color: 'var(--lt-fg-muted)' }}>数据集</dt>
          <dd style={{ margin: 0 }}>
            <Link to={pp("/datasets")}>
              {version.dataset_name || version.dataset_id}
            </Link>
          </dd>
          <dt style={{ color: 'var(--lt-fg-muted)' }}>备注</dt>
          <dd style={{ margin: 0 }}>{version.note || '—'}</dd>
          <dt style={{ color: 'var(--lt-fg-muted)' }}>相对上一版</dt>
          <dd style={{ margin: 0 }}>
            {version.change_summary ? (
              <>
                +{version.change_summary.added ?? 0} 图 · −
                {version.change_summary.removed ?? 0} 图 · ~
                {version.change_summary.changedAnnotations ?? 0} 改标
              </>
            ) : (
              '首版'
            )}
          </dd>
          {(ratios || counts || split?.seed != null || split?.mode) && (
            <>
              <dt style={{ color: 'var(--lt-fg-muted)' }}>划分</dt>
              <dd style={{ margin: 0 }}>
                {split?.mode === 'preserve' ? '保留工作区 · ' : ''}
                {ratios
                  ? `train ${fmtRatio(ratios.train)} / val ${fmtRatio(ratios.val)} / test ${fmtRatio(ratios.test)}`
                  : ''}
                {counts
                  ? ` · ${counts.train ?? 0}/${counts.val ?? 0}/${counts.test ?? 0} 张`
                  : ''}
                {split?.mode === 'preserve'
                  ? ''
                  : ` · seed ${split?.seed ?? '—'}`}
              </dd>
            </>
          )}
          {version.classes.length > 0 ? (
            <>
              <dt style={{ color: 'var(--lt-fg-muted)' }}>类别</dt>
              <dd style={{ margin: 0 }}>
                {version.classes.map((c, i) => `${i} ${c.name}`).join(' · ')}
              </dd>
            </>
          ) : null}
          {sourceLines.length > 0 ? (
            <>
              <dt style={{ color: 'var(--lt-fg-muted)' }}>图片来源</dt>
              <dd style={{ margin: 0 }}>
                {sourceLines.join('；')}
              </dd>
            </>
          ) : null}
        </dl>
      </section>

      {isOwner ? (
        <section
          className="lt-panel"
          style={{ padding: '1rem', marginBottom: '1rem' }}
        >
          <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
            训练
          </h2>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={is('train')}
            onClick={() =>
              void run('train', async () => {
                if (!versionId) return
                try {
                  const tr = await api<TrainingRun>(
                    `/v1/versions/${versionId}/training-runs`,
                    {
                      method: 'POST',
                      body: JSON.stringify({ epochs: 3 }),
                    },
                  )
                  appToast.success(
                    `已开始 mock 训练（${tr.status}），完成后见「模型」`,
                  )
                  navigate(pp('/models'))
                } catch (e) {
                  appToast.error(formatError(e))
                }
              })
            }
          >
            {is('train') ? '提交中…' : '用此版本训练（mock）'}
          </button>
          <p
            style={{
              margin: '0.65rem 0 0',
              fontSize: 13,
              color: 'var(--lt-fg-subtle)',
            }}
          >
            P0 为 mock 执行器：假指标与假权重，成功后自动登记到模型库。
          </p>
        </section>
      ) : null}

      <section className="lt-panel" style={{ padding: '1rem' }}>
        <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.95rem' }}>
          导出与回滚
        </h2>
        <div
          style={{
            display: 'flex',
            gap: 8,
            flexWrap: 'wrap',
            alignItems: 'center',
          }}
        >
          <span
            style={{
              fontSize: 13,
              color: 'var(--lt-fg-muted)',
              whiteSpace: 'nowrap',
              flexShrink: 0,
            }}
          >
            导出任务类型
          </span>
          <select
            className="lt-select"
            value={exportProfile}
            onChange={(e) =>
              setExportProfile(e.target.value as ExportProfile)
            }
            style={{ minWidth: 120 }}
            aria-label="导出任务类型"
          >
            <option value="detect">检测框</option>
            <option value="segment">多边形分割</option>
            <option value="obb">旋转框</option>
            <option value="pose">关键点</option>
            <option value="classify">整图分类</option>
          </select>
          <button
            type="button"
            className="lt-btn lt-btn-primary"
            disabled={exporting}
            onClick={() => void exportYolo()}
          >
            {exporting
              ? '导出中…'
              : `导出 YOLO（${EXPORT_PROFILE_LABEL[exportProfile]}）`}
          </button>
        </div>
        <p
          style={{
            margin: '0.65rem 0 0',
            fontSize: 13,
            color: 'var(--lt-fg-subtle)',
          }}
        >
          一次只导出一种任务类型；笔刷 mask 暂不支持 YOLO 导出。导出不会改工作区。
        </p>

        {canWrite ? (
          <div
            style={{
              marginTop: '1rem',
              paddingTop: '0.85rem',
              borderTop: '1px solid var(--lt-border)',
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              alignItems: 'center',
            }}
          >
            <button
              type="button"
              className="lt-btn"
              disabled={is('apply')}
              onClick={() => void applyToWorkspace()}
            >
              {is('apply') ? '应用中…' : '应用到工作区'}
            </button>
            <span style={{ fontSize: 13, color: 'var(--lt-fg-subtle)' }}>
              把本版合并回当前工作区（覆盖同图标注）；不会改这个版本本身。
            </span>
          </div>
        ) : null}
      </section>
    </div>
  )
}

export function VersionDetailPage() {
  return (
    <RequireProject>
      <VersionDetailInner />
    </RequireProject>
  )
}
