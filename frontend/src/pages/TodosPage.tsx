import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import type {
  ProjectTodo,
  ProjectTodoKind,
  ProjectTodosPage,
} from '../lib/types'
import { useAppStore } from '../store/appStore'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'
import { RequireProject } from '../components/RequireProject'
import { ListPager } from '../components/ListPager'
import { projectPath } from '../lib/projectRoutes'
import { logError } from '../lib/log'

const PAGE = 40

const KIND_LABEL: Record<ProjectTodoKind, string> = {
  annotate_mine: '待我标注',
  reject_mine: '驳回待改',
  review: '待我审核',
}

const FROM_KIND_LABEL: Record<string, string> = {
  assign: '指派',
  reject: '驳回',
  submit: '交审',
}

function formatWhen(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

function formatFrom(it: ProjectTodo): string {
  if (!it.from_username) return '—'
  const act = it.from_kind ? FROM_KIND_LABEL[it.from_kind] || '' : ''
  return act ? `${it.from_username}（${act}）` : it.from_username
}

function TodosInner() {
  const projectId = useAppStore((s) => s.projectId)!
  const navigate = useNavigate()
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<ProjectTodo[]>([])
  const [loading, setLoading] = useState(true)
  const [kindFilter, setKindFilter] = useState<'' | ProjectTodoKind>('')

  const pageCount = Math.max(1, Math.ceil(total / PAGE))

  const reload = useCallback(
    async (pageIndex = 0) => {
      setLoading(true)
      try {
        const qs = new URLSearchParams({
          limit: String(PAGE),
          offset: String(pageIndex * PAGE),
        })
        if (kindFilter) qs.set('kind', kindFilter)
        const data = await api<ProjectTodosPage>(
          `/v1/projects/${projectId}/todos?${qs.toString()}`,
        )
        setItems(data.items)
        setTotal(data.total)
        setPage(pageIndex)
      } catch (e) {
        logError('project_todos_failed', e)
        appToast.error(formatError(e))
        setItems([])
        setTotal(0)
      } finally {
        setLoading(false)
      }
    },
    [projectId, kindFilter],
  )

  useEffect(() => {
    void reload(0)
  }, [reload])

  const openTodo = (it: ProjectTodo) => {
    navigate(projectPath(projectId, `/${it.href}`))
  }

  return (
    <div>
      <div className="lt-page-head">
        <div>
          <h1>待办</h1>
          <p>
            需要你处理的标注、审核与驳回（不含侧栏底部的后台抽帧/导入任务）。点一行进入标注台对应队列。
          </p>
        </div>
      </div>

      <section className="lt-panel" style={{ padding: '0.85rem' }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.65rem',
            alignItems: 'center',
            marginBottom: '0.75rem',
          }}
        >
          <label>
            类型{' '}
            <select
              value={kindFilter}
              onChange={(e) =>
                setKindFilter(e.target.value as '' | ProjectTodoKind)
              }
              aria-label="按待办类型筛选"
            >
              <option value="">全部</option>
              <option value="annotate_mine">待我标注</option>
              <option value="reject_mine">驳回待改</option>
              <option value="review">待我审核</option>
            </select>
          </label>
        </div>

        {loading ? (
          <LoadingBlock label="加载待办…" />
        ) : items.length === 0 ? (
          <StateBlock
            title="没有待办"
            description="当前没有需要你处理的标注或审核。可去数据集分配图片，或打开标注台继续工作。"
            action={
              <Link
                to={projectPath(projectId, '/datasets')}
                className="lt-btn lt-btn-primary"
              >
                打开数据集
              </Link>
            }
          />
        ) : (
          <>
            {pageCount > 1 ? (
              <ListPager
                page={page}
                pageCount={pageCount}
                total={total}
                unit="项"
                onPrev={() => void reload(page - 1)}
                onNext={() => void reload(page + 1)}
              />
            ) : null}
            <div className="lt-table-wrap">
              <table className="lt-table">
                <thead>
                  <tr>
                    <th>类型</th>
                    <th>数据集</th>
                    <th>说明</th>
                    <th>数量</th>
                    <th title="进入当前待办态的最近时间">到达时间</th>
                    <th title="指派人 / 驳回人 / 交审人（取最近一条）">来自</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((it) => {
                    const to = projectPath(projectId, `/${it.href}`)
                    return (
                      <tr
                        key={`${it.kind}:${it.dataset_id}`}
                        className="lt-todo-table-row"
                        style={{ cursor: 'pointer' }}
                        onClick={() => openTodo(it)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            openTodo(it)
                          }
                        }}
                        tabIndex={0}
                        title="打开标注台"
                      >
                        <td>{KIND_LABEL[it.kind]}</td>
                        <td>{it.dataset_name}</td>
                        <td>{it.summary}</td>
                        <td className="mono">{it.count}</td>
                        <td className="mono" title={it.arrived_at || undefined}>
                          {formatWhen(it.arrived_at)}
                        </td>
                        <td
                          title={
                            it.from_username
                              ? `${FROM_KIND_LABEL[it.from_kind || ''] || '来源'}：${it.from_username}`
                              : undefined
                          }
                        >
                          {formatFrom(it)}
                        </td>
                        <td onClick={(e) => e.stopPropagation()}>
                          <Link to={to} className="lt-btn">
                            打开
                          </Link>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            {pageCount > 1 ? (
              <ListPager
                page={page}
                pageCount={pageCount}
                total={total}
                unit="项"
                onPrev={() => void reload(page - 1)}
                onNext={() => void reload(page + 1)}
              />
            ) : null}
          </>
        )}
      </section>
    </div>
  )
}

export function TodosPage() {
  return (
    <RequireProject>
      <TodosInner />
    </RequireProject>
  )
}
