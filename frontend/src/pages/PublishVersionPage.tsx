import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useProjectPath } from '../hooks/useProjectPath'
import { api } from '../lib/api'
import type { Dataset, Version, VersionsPage } from '../lib/types'
import { formatError } from '../hooks/useAsync'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectRoles } from '../hooks/useProjectRoles'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { useAppStore } from '../store/appStore'
import { appToast } from '../store/toastStore'
import { setStoredDataset } from '../lib/workspaceStorage'

function PublishVersionInner() {
  const pp = useProjectPath()
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const { isOwner } = useProjectRoles(projectId)
  const [params, setParams] = useSearchParams()
  const { is, run } = useActionPending()

  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [loading, setLoading] = useState(true)
  const [publishDatasetId, setPublishDatasetId] = useState('')
  const [parentVersion, setParentVersion] = useState<Version | null>(null)
  const [parentLoading, setParentLoading] = useState(false)
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [splitMode, setSplitMode] = useState<'random' | 'preserve'>('random')
  const [splitTrain, setSplitTrain] = useState(0.7)
  const [splitVal, setSplitVal] = useState(0.2)
  const [splitTest, setSplitTest] = useState(0.1)
  const [splitSeed, setSplitSeed] = useState(42)

  const publishDataset = useMemo(
    () => datasets.find((d) => d.id === publishDatasetId) ?? null,
    [datasets, publishDatasetId],
  )

  const splitSum =
    Math.round((splitTrain + splitVal + splitTest) * 1000) / 1000
  const splitOk = Math.abs(splitSum - 1) < 0.001

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const list = await api<Dataset[]>(`/v1/projects/${projectId}/datasets`)
        if (cancelled) return
        setDatasets(list)
        const fromUrl = params.get('dataset') || ''
        const initial =
          (fromUrl && list.some((d) => d.id === fromUrl) ? fromUrl : '') ||
          list[0]?.id ||
          ''
        setPublishDatasetId(initial)
      } catch (e) {
        if (!cancelled) {
          appToast.error(formatError(e))
          setDatasets([])
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, params])

  useEffect(() => {
    if (!publishDatasetId) {
      setParentVersion(null)
      return
    }
    let cancelled = false
    setParentLoading(true)
    void api<VersionsPage>(
      `/v1/datasets/${publishDatasetId}/versions?limit=1&offset=0`,
    )
      .then((page) => {
        if (!cancelled) setParentVersion(page.items[0] ?? null)
      })
      .catch((e) => {
        if (!cancelled) {
          setParentVersion(null)
          appToast.error(formatError(e))
        }
      })
      .finally(() => {
        if (!cancelled) setParentLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [publishDatasetId])

  const publish = async () => {
    if (!publishDatasetId || !name.trim()) return
    if (splitMode === 'random' && !splitOk) return
    await run('publish', async () => {
      try {
        const parent = parentVersion?.id ?? null
        const ver = await api<Version>(
          `/v1/datasets/${publishDatasetId}/versions`,
          {
            method: 'POST',
            body: JSON.stringify({
              name: name.trim(),
              note: note.trim() || null,
              parent_id: parent,
              split_mode: splitMode,
              split_train: splitTrain,
              split_val: splitVal,
              split_test: splitTest,
              split_seed: splitSeed,
            }),
          },
        )
        const dsName = publishDataset?.name || ''
        setStoredDataset(
          { id: publishDatasetId, name: dsName },
          { projectId },
        )
        const counts = ver.change_summary?.split?.counts
        appToast.success(
          splitMode === 'preserve'
            ? `已发版 ${ver.name}（保留工作区划分` +
                (counts
                  ? ` ${counts.train ?? 0}/${counts.val ?? 0}/${counts.test ?? 0}`
                  : '') +
                `）`
            : `已发版 ${ver.name}（${ver.entry_count} 条）· 按 ${splitTrain}/${splitVal}/${splitTest} 随机划分`,
        )
        navigate(pp(`/versions?dataset=${publishDatasetId}`))
      } catch (e) {
        appToast.error(formatError(e))
      }
    })
  }

  if (loading) return <LoadingBlock label="加载数据集…" />

  if (!isOwner) {
    return (
      <StateBlock
        title="仅负责人可发版"
        description="标注员与只读成员可在版本列表浏览并导出。"
        action={
          <Link to={pp("/versions")} className="lt-btn lt-btn-primary">
            返回版本列表
          </Link>
        }
      />
    )
  }

  if (datasets.length === 0) {
    return (
      <StateBlock
        title="尚无数据集"
        description="先创建数据集并完成标注，再来发版。"
        action={
          <Link to={pp("/datasets")} className="lt-btn lt-btn-primary">
            前往数据集
          </Link>
        }
      />
    )
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>发布版本</h1>
          <p>
            将所选数据集当前工作区冻结为只读版本。浏览已发版本请用{' '}
            <Link to={pp("/versions")}>版本列表</Link>。
          </p>
        </div>
      </div>

      <div className="lt-panel" style={{ padding: '1rem' }}>
        <div style={{ display: 'grid', gap: 14 }}>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>数据集</span>
            <select
              className="lt-select"
              value={publishDatasetId}
              onChange={(e) => {
                const id = e.target.value
                setPublishDatasetId(id)
                if (id) setParams({ dataset: id }, { replace: true })
                else setParams({}, { replace: true })
              }}
              aria-label="选择要发版的数据集"
              disabled={is('publish')}
            >
              <option value="" disabled>
                选择数据集…
              </option>
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>版本名</span>
            <input
              className="lt-input"
              placeholder="如 v1"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={is('publish')}
              autoFocus
            />
          </label>
          <label style={{ display: 'grid', gap: 6, fontSize: 13 }}>
            <span style={{ color: 'var(--lt-fg-muted)' }}>备注（可选）</span>
            <input
              className="lt-input"
              placeholder="本次发版说明"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              disabled={is('publish')}
            />
          </label>
          <fieldset style={{ margin: 0, border: 'none', padding: 0 }}>
            <legend
              style={{
                fontSize: 13,
                color: 'var(--lt-fg-muted)',
                marginBottom: 6,
              }}
            >
              划分方式
            </legend>
            <div style={{ display: 'grid', gap: 6 }}>
              <label
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'flex-start',
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="splitMode"
                  checked={splitMode === 'random'}
                  onChange={() => setSplitMode('random')}
                  disabled={is('publish')}
                  style={{ marginTop: 3 }}
                />
                <span>
                  <strong>按比例随机划分</strong>
                  <span style={{ color: 'var(--lt-fg-subtle)' }}>
                    （手建标注主路径）
                  </span>
                </span>
              </label>
              <label
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'flex-start',
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="splitMode"
                  checked={splitMode === 'preserve'}
                  onChange={() => setSplitMode('preserve')}
                  disabled={is('publish')}
                  style={{ marginTop: 3 }}
                />
                <span>
                  <strong>保留工作区已有划分</strong>
                  <span style={{ color: 'var(--lt-fg-subtle)' }}>
                    （YOLO 导入 / 服务器加载的 train·val·test）
                  </span>
                </span>
              </label>
            </div>
          </fieldset>
          {splitMode === 'random' ? (
            <div>
              <div
                style={{
                  fontSize: 13,
                  color: 'var(--lt-fg-muted)',
                  marginBottom: 6,
                }}
              >
                划分比例（之和须为 1）
              </div>
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  alignItems: 'center',
                }}
              >
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  train
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitTrain}
                    onChange={(e) => setSplitTrain(Number(e.target.value))}
                    disabled={is('publish')}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  val
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitVal}
                    onChange={(e) => setSplitVal(Number(e.target.value))}
                    disabled={is('publish')}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  test
                  <input
                    className="lt-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={splitTest}
                    onChange={(e) => setSplitTest(Number(e.target.value))}
                    disabled={is('publish')}
                    style={{ width: 72, marginLeft: 6 }}
                  />
                </label>
                <label style={{ fontSize: 13, color: 'var(--lt-fg-muted)' }}>
                  seed
                  <input
                    className="lt-input"
                    type="number"
                    value={splitSeed}
                    onChange={(e) => setSplitSeed(Number(e.target.value))}
                    disabled={is('publish')}
                    style={{ width: 80, marginLeft: 6 }}
                  />
                </label>
              </div>
            </div>
          ) : (
            <p
              style={{
                margin: 0,
                fontSize: 13,
                color: 'var(--lt-fg-subtle)',
              }}
            >
              将冻结当前工作区每张图的 train/val/test。若仍有未划分成员，发版会失败。
            </p>
          )}
          <p
            style={{
              margin: 0,
              fontSize: 13,
              color: 'var(--lt-fg-subtle)',
            }}
          >
            父版本：
            {parentLoading
              ? '加载中…'
              : (parentVersion?.name ?? '（首版无父）')}
            {splitMode === 'random'
              ? ` · 比例之和 ${splitSum}${!splitOk ? '（请调整为 1）' : ''}`
              : ' · 保留已有划分'}
            {' · '}
            成员未全部就绪会被拒绝
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={
                is('publish') ||
                !publishDatasetId ||
                !name.trim() ||
                (splitMode === 'random' && !splitOk)
              }
              onClick={() => void publish()}
            >
              {is('publish') ? '发版中…' : '发布'}
            </button>
            <Link to={pp("/versions")} className="lt-btn">
              取消
            </Link>
          </div>
        </div>
      </div>
    </div>
  )
}

export function PublishVersionPage() {
  return (
    <RequireProject>
      <PublishVersionInner />
    </RequireProject>
  )
}
