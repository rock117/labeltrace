import { useState } from 'react'
import { assetPosterUrl } from '../lib/api'

type Props = {
  assetId: string
  className?: string
  width?: number
  height?: number
}

/** 列表封面：直链 /poster（内网免 Token）。 */
export function AuthVideoThumb({
  assetId,
  className,
  width = 72,
  height = 48,
}: Props) {
  const [error, setError] = useState(false)
  const fill = Boolean(className?.includes('lt-media-card-thumb-fill'))

  const box = fill
    ? {
        width: '100%' as const,
        height: '100%' as const,
        objectFit: 'cover' as const,
        display: 'block' as const,
      }
    : {
        width,
        height,
        flexShrink: 0,
        borderRadius: 4,
        overflow: 'hidden' as const,
        background: 'var(--lt-bg-canvas)',
        objectFit: 'cover' as const,
      }

  if (error) {
    return (
      <div
        className={className}
        style={{
          ...box,
          display: 'grid',
          placeItems: 'center',
          fontSize: 11,
          color: 'var(--lt-fg-subtle)',
          background: 'var(--lt-bg-canvas)',
        }}
      >
        ▶
      </div>
    )
  }
  return (
    <img
      className={className}
      src={assetPosterUrl(assetId)}
      alt=""
      style={box}
      draggable={false}
      onError={() => setError(true)}
    />
  )
}
