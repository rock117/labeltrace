import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { logError } from '../lib/log'
import { formatError } from '../hooks/useAsync'
import { appToast } from '../store/toastStore'
import { LoadingBlock, StateBlock } from '../components/StateBlock'

export type ConfigSectionId =
  | 'account'
  | 'ingest'
  | 'assist'
  | 'jobs'
  | 'storage'

type ConfigField = {
  key: string
  label: string
  value: unknown
  source: string
  editable_here: boolean
  secret: boolean
  hint?: string | null
}

type ConfigSection = {
  id: ConfigSectionId
  title: string
  description: string
  fields: ConfigField[]
}

const SOURCE_LABEL: Record<string, string> = {
  database: '数据库',
  environment: '环境变量',
  default: '默认值',
}

function formatValue(value: unknown): string {
  if (value == null) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (Array.isArray(value)) {
    if (value.length === 0) return '（空列表）'
    return value.map(String).join('\n')
  }
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  return String(value)
}

type Props = {
  sectionId: ConfigSectionId
}

export function ConfigPanel({ sectionId }: Props) {
  const [section, setSection] = useState<ConfigSection | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setFailed(false)
    void api<ConfigSection>(`/v1/admin/config/${sectionId}`)
      .then((row) => {
        if (!cancelled) setSection(row)
      })
      .catch((err) => {
        logError('admin_config_section_failed', err, { sectionId })
        if (!cancelled) {
          setFailed(true)
          setSection(null)
          appToast.error(formatError(err))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [sectionId])

  if (loading && !section) return <LoadingBlock label="加载配置…" />
  if (failed || !section) {
    return (
      <StateBlock
        title="无法加载配置"
        description="请确认已用平台超管登录，或稍后重试。"
      />
    )
  }

  return (
    <div className="lt-admin-config">
      <div className="lt-page-head">
        <div>
          <h1>{section.title}</h1>
          <p>{section.description}</p>
        </div>
      </div>

      {sectionId === 'account' ? (
        <p className="lt-admin-config-note">
          「新注册需审核」仍在{' '}
          <Link to="/admin/users">用户管理</Link> 中开关；本页仅展示当前生效值。
        </p>
      ) : null}

      <div className="lt-table-wrap">
        <table className="lt-table lt-admin-config-table">
          <thead>
            <tr>
              <th>配置项</th>
              <th>当前值</th>
              <th>来源</th>
            </tr>
          </thead>
          <tbody>
            {section.fields.map((f) => (
              <tr key={f.key}>
                <td>
                  <div className="lt-admin-config-label">{f.label}</div>
                  <div className="lt-admin-config-key mono">{f.key}</div>
                  {f.hint ? (
                    <div className="lt-admin-config-hint">{f.hint}</div>
                  ) : null}
                </td>
                <td>
                  <pre
                    className={
                      f.secret
                        ? 'lt-admin-config-value secret'
                        : 'lt-admin-config-value'
                    }
                  >
                    {formatValue(f.value)}
                  </pre>
                </td>
                <td>
                  <span className="lt-admin-config-source">
                    {SOURCE_LABEL[f.source] ?? f.source}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
