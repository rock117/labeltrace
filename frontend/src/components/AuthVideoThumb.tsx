import { useState } from 'react'
import { assetContentUrl, assetPosterUrl } from '../lib/api'

type Props = {
  assetId: string
  /** video 用旁路封面；image/frame 用原图 content */
  mediaKind?: 'video' | 'image' | 'frame' | string
  className?: string
  width?: number
  height?: number
}

/** 列表缩略图：视频走 /poster，图片/帧走 /content（内网免 Token）。 */
export function AuthVideoThumb({
  assetId,
  mediaKind = 'video',
  className,
  width = 72,
  height = 48,
}: Props) {
  const [error, setError] = useState(false)
  const fill = Boolean(className?.includes('lt-media-card-thumb-fill'))
  const isVideo = mediaKind === 'video'
  const src = isVideo ? assetPosterUrl(assetId) : assetContentUrl(assetId)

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
        title={isVideo ? '封面加载失败' : '预览加载失败'}
      >
        {isVideo ? '▶' : '图'}
      </div>
    )
  }
  return (
    <img
      className={className}
      src={src}
      alt=""
      style={box}
      draggable={false}
      onError={() => setError(true)}
    />
  )
}
