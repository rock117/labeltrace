import { logWarn } from '../lib/log'
import { appToast } from '../store/toastStore'

/** 展示服务器硬链接入库的源目录，便于到机器上核对。 */
export function ServerSourceRoots({
  paths,
  label = '服务器源目录',
}: {
  paths: string[]
  label?: string
}) {
  if (paths.length === 0) return null

  const copy = async (path: string) => {
    try {
      await navigator.clipboard.writeText(path)
      appToast.success('已复制路径')
    } catch (err) {
      logWarn('clipboard_copy_failed', err, { path })
      appToast.error('复制失败')
    }
  }

  return (
    <div
      className="lt-panel"
      style={{
        padding: '0.55rem 0.75rem',
        marginBottom: '0.75rem',
        fontSize: 12,
      }}
    >
      <div
        style={{
          color: 'var(--lt-fg-muted)',
          marginBottom: 6,
          fontWeight: 600,
        }}
      >
        {label}
      </div>
      <div style={{ display: 'grid', gap: 6 }}>
        {paths.map((p) => (
          <div
            key={p}
            style={{
              display: 'flex',
              gap: 8,
              alignItems: 'flex-start',
              justifyContent: 'space-between',
            }}
          >
            <code
              className="mono"
              style={{
                wordBreak: 'break-all',
                flex: 1,
                minWidth: 0,
                color: 'var(--lt-fg)',
              }}
              title="服务器上的绝对路径（只读源，产品内删除不会删它）"
            >
              {p}
            </code>
            <button
              type="button"
              className="lt-btn"
              style={{ flexShrink: 0, fontSize: 12, padding: '0.2rem 0.5rem' }}
              onClick={() => void copy(p)}
            >
              复制
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
