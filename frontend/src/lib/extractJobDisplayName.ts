/** 抽帧任务列表/弹层展示名：优先 name，否则视频名 + 参数摘要（与后端默认名一致） */
export function extractJobDisplayName(j: {
  name?: string | null
  video_filename?: string | null
  mode: string
  stride?: number | null
  interval_ms?: number | null
}): string {
  const named = j.name?.trim()
  if (named) return named
  const base = (j.video_filename || '视频').trim() || '视频'
  let param = j.mode
  if (j.mode === 'stride_frames' && j.stride != null) {
    param = `每 ${j.stride} 帧`
  } else if (j.mode === 'interval_ms' && j.interval_ms != null) {
    param =
      j.interval_ms % 1000 === 0
        ? `每 ${j.interval_ms / 1000} 秒`
        : `每 ${j.interval_ms} ms`
  }
  return `${base} · ${param}`
}
