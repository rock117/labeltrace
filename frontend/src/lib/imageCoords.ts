/** 标注台：屏幕像素 ↔ 原图像素（与文档「标注坐标与 YOLO 导出」一致）。 */

export type Pan = { x: number; y: number }

/** 屏幕坐标 → 原图像素。viewScale = fitScale × zoom；pan 为拖视图偏移。 */
export function screenToImage(
  screenX: number,
  screenY: number,
  pan: Pan,
  viewScale: number,
): [number, number] {
  if (viewScale === 0) return [0, 0]
  return [(screenX - pan.x) / viewScale, (screenY - pan.y) / viewScale]
}

/** 原图像素 → 屏幕坐标（绘制时）。 */
export function imageToScreen(
  imageX: number,
  imageY: number,
  pan: Pan,
  viewScale: number,
): [number, number] {
  return [imageX * viewScale + pan.x, imageY * viewScale + pan.y]
}
