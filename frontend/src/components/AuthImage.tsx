import { useState } from 'react'
import { assetContentUrl } from '../lib/api'

type Props = {
  assetId: string
  alt?: string
  className?: string
}

/** 内网免 Token：<img> 直链 content（支持浏览器缓存）。 */
export function AuthImage({ assetId, alt = '', className }: Props) {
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
    />
  )
}
