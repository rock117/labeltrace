import { useState } from 'react'
import { assetContentUrl } from '../lib/api'

type Props = {
  assetId: string
  alt?: string
  className?: string
  /** 图片 natural 尺寸就绪（用于叠加框换算） */
  onLoadNatural?: (width: number, height: number) => void
}

/** 内网免 Token：<img> 直链 content（支持浏览器缓存）。 */
export function AuthImage({
  assetId,
  alt = '',
  className,
  onLoadNatural,
}: Props) {
  const [error, setError] = useState(false)
  if (error) {
    return (
      <div
        className={className}
        style={{
          width: '100%',
          height: '100%',
          minHeight: 120,
          background: 'var(--lt-bg-muted)',
        }}
      />
    )
  }
  return (
    <img
      src={assetContentUrl(assetId)}
      alt={alt}
      className={className}
      onError={() => setError(true)}
      onLoad={(e) => {
        const el = e.currentTarget
        onLoadNatural?.(el.naturalWidth, el.naturalHeight)
      }}
    />
  )
}
