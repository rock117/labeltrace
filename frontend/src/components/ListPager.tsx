type Props = {
  page: number
  pageCount: number
  total: number
  pending?: boolean
  onPrev: () => void
  onNext: () => void
  /** 额外说明，如「已选 n（可跨页）」 */
  extra?: string
  unit?: string
}

/** 统一的上一页/下一页条；页码 0-based。 */
export function ListPager({
  page,
  pageCount,
  total,
  pending = false,
  onPrev,
  onNext,
  extra,
  unit = '条',
}: Props) {
  if (total <= 0) return null
  return (
    <div
      style={{
        display: 'flex',
        gap: 8,
        flexWrap: 'wrap',
        alignItems: 'center',
        marginBottom: '0.75rem',
      }}
    >
      <span
        className="mono"
        style={{ fontSize: 12, color: 'var(--lt-fg-subtle)' }}
      >
        共 {total} {unit} · 第 {page + 1}/{Math.max(1, pageCount)} 页
        {extra ? ` · ${extra}` : ''}
      </span>
      <span style={{ flex: 1 }} />
      <button
        type="button"
        className="lt-btn"
        disabled={pending || page <= 0}
        onClick={onPrev}
      >
        上一页
      </button>
      <button
        type="button"
        className="lt-btn"
        disabled={pending || page + 1 >= pageCount}
        onClick={onNext}
      >
        下一页
      </button>
    </div>
  )
}
