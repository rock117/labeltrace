import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useActionPending } from '../hooks/useActionPending'
import { useProjectPath } from '../hooks/useProjectPath'
import { formatError } from '../hooks/useAsync'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import type { Dataset, Tag } from '../lib/types'
import { appToast } from '../store/toastStore'
import { Modal } from './Modal'

type Tags = Dataset['tags']

export function DatasetTagChips({ tags }: { tags: Tags }) {
  return tags.length ? tags.map((tag) => (
    <span key={tag.id} className="lt-badge" style={{ marginRight: 4 }}>{tag.name}</span>
  )) : <span className="lt-muted">未打标签</span>
}

export function TagChoices({ projectId, selected, onChange }: {
  projectId: string
  selected: string[]
  onChange: (ids: string[]) => void
}) {
  const pp = useProjectPath()
  const [tags, setTags] = useState<Tag[] | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api<Tag[]>(`/v1/projects/${projectId}/tags`, { signal: controller.signal })
      .then(setTags)
      .catch((err) => {
        if (controller.signal.aborted) return
        logError('dataset_tag_choices_failed', err, { projectId })
        setError(formatError(err))
      })
    return () => controller.abort()
  }, [projectId, retry])

  if (error) return (
    <span role="alert">
      标签加载失败：{error} <button className="lt-btn" onClick={() => setRetry(retry + 1)}>重试</button>
    </span>
  )
  if (!tags) return <span className="lt-muted">加载标签…</span>
  if (!tags.length) return <Link to={pp('/tags')}>项目还没有标签，前往标签页</Link>
  return tags.map(({ id, name }) => (
    <label key={id} className="lt-list-toolbar-check">
      <input
        type="checkbox"
        checked={selected.includes(id)}
        onChange={(event) => onChange(event.target.checked
          ? [...selected, id] : selected.filter((item) => item !== id))}
      />
      {name}
    </label>
  ))
}

export function DatasetTagFilter({ projectId }: { projectId: string }) {
  const [params, setParams] = useSearchParams()
  const selected = params.getAll('tag')
  const change = (ids: string[]) => {
    const next = new URLSearchParams(params)
    next.delete('tag')
    ids.forEach((id) => next.append('tag', id))
    setParams(next, { replace: true })
  }
  return (
    <div className="lt-list-toolbar" role="group" aria-label="按标签筛选">
      <span className="lt-list-toolbar-field">标签（匹配任一）</span>
      <TagChoices projectId={projectId} selected={selected} onChange={change} />
      {selected.length > 0 && (
        <button className="lt-btn" onClick={() => change([])}>清空筛选</button>
      )}
    </div>
  )
}

export function DatasetTags({ dataset, canWrite, onSaved }: {
  dataset: Dataset
  canWrite: boolean
  onSaved: (tags: Tags) => void
}) {
  const [draft, setDraft] = useState<string[] | null>(null)
  const { is, run } = useActionPending()
  const key = `tags:${dataset.id}`
  const changed = draft && (draft.length !== dataset.tags.length ||
    dataset.tags.some(({ id }) => !draft.includes(id)))
  const close = () => setDraft(null)
  const save = () => run(key, async () => {
    try {
      const tags = await api<Tag[]>(`/v1/datasets/${dataset.id}/tags`, {
        method: 'PUT',
        body: JSON.stringify({ tag_ids: draft }),
      })
      onSaved(tags.map(({ id, name }) => ({ id, name })))
      close()
      appToast.success('数据集标签已更新')
    } catch (err) {
      logError('dataset_tags_save_failed', err, { datasetId: dataset.id })
      appToast.error(formatError(err))
    }
  })
  return (
    <div className="lt-list-toolbar">
      <span className="lt-list-toolbar-field">数据集标签</span>
      <DatasetTagChips tags={dataset.tags} />
      {canWrite && (
        <button className="lt-btn" onClick={() => setDraft(dataset.tags.map((t) => t.id))}>
          编辑标签
        </button>
      )}
      {canWrite && draft && (
        <Modal
          open
          title={`编辑标签 · ${dataset.name}`}
          onClose={close}
          footer={<>
            <button className="lt-btn" onClick={close}>取消</button>
            <button
              className="lt-btn lt-btn-primary"
              disabled={!changed || is(key)}
              title={!changed ? '请先修改勾选的标签' : undefined}
              onClick={() => void save()}
            >
              {is(key) ? '保存中…' : '保存标签'}
            </button>
          </>}
        >
          <p>只保留勾选的标签。取消全部勾选可清空本数据集的标签，不影响素材。</p>
          <div className="lt-list-toolbar">
            <TagChoices projectId={dataset.project_id} selected={draft} onChange={setDraft} />
          </div>
        </Modal>
      )}
    </div>
  )
}
