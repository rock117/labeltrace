import { useEffect, useRef, useState } from 'react'
import { assetContentUrl } from '../lib/api'
import { logWarn } from '../lib/log'

type Props = {
  assetId: string
  className?: string
  maxHeight?: number
  /** 仅播放器（灯箱）；默认附带截帧辅助 */
  playerOnly?: boolean
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '0:00'
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

/** 内网免 Token：<video src> 直链，后端 Range 支持边下边播/拖进度。 */
export function AuthVideo({
  assetId,
  className,
  maxHeight = 360,
  playerOnly = false,
}: Props) {
  const url = assetContentUrl(assetId)
  const videoRef = useRef<HTMLVideoElement>(null)
  const [frameUrl, setFrameUrl] = useState<string | null>(null)
  const [t, setT] = useState(0)
  const [paused, setPaused] = useState(true)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState(false)

  useEffect(() => {
    setFrameUrl(null)
    setT(0)
    setPaused(true)
    setReady(false)
    setError(false)
  }, [url])

  const grabFrame = () => {
    const video = videoRef.current
    if (!video || video.readyState < 2) return
    try {
      const canvas = document.createElement('canvas')
      canvas.width = video.videoWidth || 320
      canvas.height = video.videoHeight || 180
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.drawImage(video, 0, 0)
      setFrameUrl(canvas.toDataURL('image/jpeg', 0.85))
      setT(video.currentTime)
    } catch (err) {
      // canvas 跨域/未就绪等：截帧失败可降级，不打断播放
      logWarn('auth_video_grab_frame_failed', err, { assetId })
    }
  }

  if (error) {
    return (
      <div
        className={className}
        style={{
          background: 'var(--lt-bg-muted)',
          width: playerOnly ? '100%' : undefined,
          height: playerOnly ? '100%' : undefined,
          minHeight: 160,
          display: 'grid',
          placeItems: 'center',
          color: 'var(--lt-danger)',
          fontSize: 13,
          borderRadius: 'var(--lt-radius)',
        }}
      >
        视频加载失败
      </div>
    )
  }

  const togglePlay = () => {
    const video = videoRef.current
    if (!video) return
    if (video.paused) void video.play()
    else video.pause()
  }

  const videoEl = (
    <video
      ref={videoRef}
      key={assetId}
      src={url}
      controls
      playsInline
      preload="metadata"
      onLoadedData={() => setReady(true)}
      onError={() => {
        logWarn('auth_video_load_failed', undefined, { assetId })
        setError(true)
      }}
      onPlay={() => setPaused(false)}
      onPause={() => setPaused(true)}
      onSeeked={playerOnly ? undefined : grabFrame}
      onClick={
        playerOnly
          ? (e) => {
              if (e.target === videoRef.current) togglePlay()
            }
          : undefined
      }
      style={
        playerOnly
          ? undefined
          : {
              display: 'block',
              width: '100%',
              maxWidth: '100%',
              height: 'auto',
              maxHeight,
              objectFit: 'contain',
              background: '#000',
              borderRadius: 'var(--lt-radius)',
            }
      }
    />
  )

  if (playerOnly) {
    return (
      <div className={className}>
        <div className="lt-lightbox-video-inner">
          {videoEl}
          {!ready ? (
            <div className="lt-lightbox-video-loading">加载视频中…</div>
          ) : null}
          {ready && paused ? (
            <button
              type="button"
              className="lt-lightbox-play"
              aria-label="播放"
              onClick={togglePlay}
            >
              ▶
            </button>
          ) : null}
        </div>
      </div>
    )
  }

  return (
    <div
      className={className}
      style={{
        display: 'grid',
        gap: 8,
        minWidth: 0,
        maxWidth: '100%',
        overflow: 'hidden',
      }}
    >
      {videoEl}
      <div
        style={{
          display: 'flex',
          gap: 10,
          alignItems: 'flex-start',
          flexWrap: 'wrap',
          minWidth: 0,
        }}
      >
        <button type="button" className="lt-btn" onClick={grabFrame}>
          截取当前画面
        </button>
        <span
          style={{
            fontSize: 12,
            color: 'var(--lt-fg-muted)',
            paddingTop: 6,
            minWidth: 0,
            flex: '1 1 120px',
          }}
        >
          拖动进度条查看某一时刻
          {frameUrl ? ` · ${formatTime(t)}` : ''}
        </span>
      </div>
      {frameUrl ? (
        <div style={{ minWidth: 0, maxWidth: '100%', overflow: 'hidden' }}>
          <div
            style={{
              fontSize: 12,
              color: 'var(--lt-fg-muted)',
              marginBottom: 4,
            }}
          >
            当前画面（{formatTime(t)}）
          </div>
          <img
            src={frameUrl}
            alt={`frame@${formatTime(t)}`}
            style={{
              display: 'block',
              width: '100%',
              maxWidth: '100%',
              maxHeight: 160,
              objectFit: 'contain',
              background: '#000',
              borderRadius: 'var(--lt-radius)',
              border: '1px solid var(--lt-border)',
            }}
          />
        </div>
      ) : null}
    </div>
  )
}
