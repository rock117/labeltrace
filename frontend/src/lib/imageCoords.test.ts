import { describe, expect, it } from 'vitest'
import { imageToScreen, screenToImage } from './imageCoords'

describe('screen ↔ image coords', () => {
  it('viewScale=0.5, pan=0：文档例屏幕点 ↔ 原图像素', () => {
    const pan = { x: 0, y: 0 }
    const viewScale = 0.5
    // 原图 [480,270] ↔ 屏幕 [240,135]
    expect(screenToImage(240, 135, pan, viewScale)).toEqual([480, 270])
    expect(imageToScreen(480, 270, pan, viewScale)).toEqual([240, 135])
    expect(screenToImage(480, 405, pan, viewScale)).toEqual([960, 810])
    expect(imageToScreen(960, 810, pan, viewScale)).toEqual([480, 405])
  })

  it('带 pan：先减偏移再除 scale', () => {
    const pan = { x: 100, y: 50 }
    const viewScale = 0.5
    // 屏幕 (340,185) → 减去 pan → (240,135) → /0.5 → (480,270)
    expect(screenToImage(340, 185, pan, viewScale)).toEqual([480, 270])
    expect(imageToScreen(480, 270, pan, viewScale)).toEqual([340, 185])
  })

  it('roundtrip：任意 pan/scale 往返一致', () => {
    const pan = { x: 37, y: -12 }
    const viewScale = 1.25
    const img: [number, number] = [480, 270]
    const scr = imageToScreen(img[0], img[1], pan, viewScale)
    const back = screenToImage(scr[0], scr[1], pan, viewScale)
    expect(back[0]).toBeCloseTo(img[0], 10)
    expect(back[1]).toBeCloseTo(img[1], 10)
  })
})
