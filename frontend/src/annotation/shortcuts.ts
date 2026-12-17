/**
 * 标注台快捷键：动作表 + 设备级覆盖（labeltrace.annotateShortcuts）。
 * 与 theme 同属设备偏好，不进 project / session。
 */

import { logWarn } from '../lib/log'
import type { AnnotationToolType } from './toolRegistry'

/** 可配置 / 展示用的动作 id */
export type ShortcutActionId =
  | 'tool.rect'
  | 'tool.polygon'
  | 'tool.mask'
  | 'tool.keypoint'
  | 'tool.obb'
  | 'tool.classification'
  | 'assist.click'
  | 'nav.prev'
  | 'nav.next'
  | 'nav.nextUnlabeled'
  | 'edit.undo'
  | 'edit.redo'
  | 'edit.copy'
  | 'edit.paste'
  | 'edit.delete'
  | 'review.approve'
  | 'review.reject'
  | 'view.fit'
  | 'ui.shortcuts'

export type ShortcutGroup =
  | 'tool'
  | 'nav'
  | 'edit'
  | 'view'
  | 'assist'
  | 'review'
  | 'ui'

/** 一条键位：mod = Ctrl（Win/Linux）或 ⌘（mac） */
export type ShortcutChord = {
  key: string
  mod?: boolean
  shift?: boolean
  alt?: boolean
}

export type ShortcutActionDef = {
  id: ShortcutActionId
  label: string
  group: ShortcutGroup
  remappable: boolean
  defaultChord: ShortcutChord
  /** 不可单独改写的额外命中（如方向键、Backspace） */
  fixedAliases?: ShortcutChord[]
}

/** 系统固定键（不可改，仅展示） */
export type FixedShortcutDef = {
  id: string
  label: string
  group: ShortcutGroup
  display: string
  hint?: string
}

const STORAGE_KEY = 'labeltrace.annotateShortcuts'

export const SHORTCUT_ACTIONS: ShortcutActionDef[] = [
  {
    id: 'tool.rect',
    label: '检测框',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'b' },
  },
  {
    id: 'tool.polygon',
    label: '多边形',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'p' },
  },
  {
    id: 'tool.mask',
    label: '笔刷',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'w' },
  },
  {
    id: 'tool.keypoint',
    label: '关键点',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'k' },
  },
  {
    id: 'tool.obb',
    label: '旋转框',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'o' },
  },
  {
    id: 'tool.classification',
    label: '分类',
    group: 'tool',
    remappable: true,
    defaultChord: { key: 'c' },
  },
  {
    id: 'assist.click',
    label: '智能点选',
    group: 'assist',
    remappable: true,
    defaultChord: { key: 's' },
  },
  {
    id: 'nav.prev',
    label: '上一张',
    group: 'nav',
    remappable: true,
    defaultChord: { key: 'a' },
    fixedAliases: [{ key: 'ArrowLeft' }],
  },
  {
    id: 'nav.next',
    label: '下一张',
    group: 'nav',
    remappable: true,
    defaultChord: { key: 'd' },
    fixedAliases: [{ key: 'ArrowRight' }],
  },
  {
    id: 'nav.nextUnlabeled',
    label: '下一张未标注',
    group: 'nav',
    remappable: true,
    defaultChord: { key: 'n' },
  },
  {
    id: 'edit.undo',
    label: '撤销',
    group: 'edit',
    remappable: true,
    defaultChord: { key: 'z', mod: true },
  },
  {
    id: 'edit.redo',
    label: '重做',
    group: 'edit',
    remappable: true,
    defaultChord: { key: 'y', mod: true },
    fixedAliases: [{ key: 'z', mod: true, shift: true }],
  },
  {
    id: 'edit.copy',
    label: '复制选中',
    group: 'edit',
    remappable: true,
    defaultChord: { key: 'c', mod: true },
  },
  {
    id: 'edit.paste',
    label: '粘贴',
    group: 'edit',
    remappable: true,
    defaultChord: { key: 'v', mod: true },
  },
  {
    id: 'edit.delete',
    label: '删除选中',
    group: 'edit',
    remappable: true,
    defaultChord: { key: 'Delete' },
    fixedAliases: [{ key: 'Backspace' }],
  },
  {
    id: 'review.approve',
    label: '通过待审',
    group: 'review',
    remappable: true,
    // 勿占 A/D（上一张/下一张）
    defaultChord: { key: 'a', shift: true },
  },
  {
    id: 'review.reject',
    label: '驳回待审',
    group: 'review',
    remappable: true,
    defaultChord: { key: 'r', shift: true },
  },
  {
    id: 'view.fit',
    label: '复位视图',
    group: 'view',
    remappable: true,
    defaultChord: { key: '0' },
  },
  {
    id: 'ui.shortcuts',
    label: '打开快捷键',
    group: 'ui',
    remappable: true,
    defaultChord: { key: '?' },
  },
]

export const FIXED_SHORTCUTS: FixedShortcutDef[] = [
  {
    id: 'fixed.pan',
    label: '平移画布',
    group: 'view',
    display: 'Space / 中键拖动',
    hint: '有自动标注待采纳时 Space = 全接受',
  },
  {
    id: 'fixed.cancel',
    label: '取消绘制 / 取消选中',
    group: 'view',
    display: 'Esc',
    hint: '有自动标注待采纳时 Esc = 全拒绝',
  },
  {
    id: 'fixed.finish',
    label: '闭合多边形 / 确认 OBB',
    group: 'tool',
    display: 'Enter',
  },
  {
    id: 'fixed.class',
    label: '选择类别 1–9',
    group: 'tool',
    display: '1–9',
    hint: '有选中几何时同时改其类别',
  },
  {
    id: 'fixed.zoom',
    label: '缩放（相对指针）',
    group: 'view',
    display: 'Ctrl/⌘ + 滚轮',
  },
  {
    id: 'fixed.obbAngle',
    label: '微调 OBB 角度',
    group: 'tool',
    display: 'Shift + 滚轮',
  },
]

export const SHORTCUT_GROUP_LABEL: Record<ShortcutGroup, string> = {
  tool: '工具',
  nav: '翻图',
  edit: '编辑',
  view: '视图',
  assist: 'AI 辅助',
  review: '审核',
  ui: '界面',
}

const ACTION_BY_ID = new Map(SHORTCUT_ACTIONS.map((a) => [a.id, a]))

const TOOL_ACTION: Record<AnnotationToolType, ShortcutActionId> = {
  rect: 'tool.rect',
  polygon: 'tool.polygon',
  mask: 'tool.mask',
  keypoint: 'tool.keypoint',
  obb: 'tool.obb',
  classification: 'tool.classification',
}

export function toolActionId(type: AnnotationToolType): ShortcutActionId {
  return TOOL_ACTION[type]
}

function normalizeKey(key: string): string {
  if (key === ' ') return 'Space'
  if (key.length === 1) return key.toLowerCase()
  return key
}

export function chordKey(c: ShortcutChord): string {
  const parts: string[] = []
  if (c.mod) parts.push('mod')
  if (c.shift) parts.push('shift')
  if (c.alt) parts.push('alt')
  parts.push(normalizeKey(c.key))
  return parts.join('+')
}

export function chordsEqual(a: ShortcutChord, b: ShortcutChord): boolean {
  return chordKey(a) === chordKey(b)
}

export function formatChord(c: ShortcutChord): string {
  const isMac =
    typeof navigator !== 'undefined' &&
    /Mac|iPhone|iPad/.test(navigator.platform)
  const parts: string[] = []
  if (c.mod) parts.push(isMac ? '⌘' : 'Ctrl')
  if (c.alt) parts.push(isMac ? '⌥' : 'Alt')
  if (c.shift) parts.push('Shift')
  const k = normalizeKey(c.key)
  const pretty =
    k === 'ArrowLeft'
      ? '←'
      : k === 'ArrowRight'
        ? '→'
        : k === 'ArrowUp'
          ? '↑'
          : k === 'ArrowDown'
            ? '↓'
            : k === 'Delete'
              ? 'Del'
              : k === 'Backspace'
                ? 'Backspace'
                : k === 'Escape'
                  ? 'Esc'
                  : k === ' '
                    ? 'Space'
                    : k.length === 1
                      ? k.toUpperCase()
                      : k
  parts.push(pretty)
  return parts.join('+')
}

export function eventToChord(e: KeyboardEvent): ShortcutChord | null {
  if (e.key === 'Shift' || e.key === 'Control' || e.key === 'Meta' || e.key === 'Alt') {
    return null
  }
  const key = e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toLowerCase() : e.key
  // ? 在部分键盘是 Shift+/，e.key 仍为 '?'
  return {
    key,
    mod: e.ctrlKey || e.metaKey || undefined,
    shift: e.shiftKey && key !== '?' ? true : undefined,
    alt: e.altKey || undefined,
  }
}

function chordMatchesEvent(c: ShortcutChord, e: KeyboardEvent): boolean {
  const mod = e.ctrlKey || e.metaKey
  if (!!c.mod !== mod) return false
  if (!!c.alt !== e.altKey) return false
  const want = normalizeKey(c.key)
  const got = e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toLowerCase() : e.key
  // '?' 绑定：允许 Shift+/（e.key==='?'）
  if (want === '?') {
    if (got !== '?' && !(e.code === 'Slash' && e.shiftKey)) return false
    // Shift 已用于出 '?'，不要求 chord.shift
    return true
  }
  if (!!c.shift !== e.shiftKey) return false
  if (got === want) return true
  // Digit0 / Numpad0 等
  if (want === '0' && (e.code === 'Digit0' || e.code === 'Numpad0') && !mod) {
    return true
  }
  return false
}

export type ShortcutMap = Record<ShortcutActionId, ShortcutChord>

export function defaultShortcutMap(): ShortcutMap {
  const map = {} as ShortcutMap
  for (const a of SHORTCUT_ACTIONS) {
    map[a.id] = { ...a.defaultChord }
  }
  return map
}

function parseChord(raw: unknown): ShortcutChord | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (typeof o.key !== 'string' || !o.key) return null
  const chord: ShortcutChord = { key: o.key }
  if (o.mod === true) chord.mod = true
  if (o.shift === true) chord.shift = true
  if (o.alt === true) chord.alt = true
  return chord
}

export function loadShortcutMap(): ShortcutMap {
  const base = defaultShortcutMap()
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return base
    const parsed = JSON.parse(raw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return base
    for (const a of SHORTCUT_ACTIONS) {
      if (!a.remappable) continue
      const c = parseChord(parsed[a.id])
      if (c) base[a.id] = c
    }
  } catch (err) {
    logWarn('annotate_shortcuts_load_failed', err)
  }
  return base
}

export function saveShortcutMap(map: ShortcutMap): void {
  const overrides: Record<string, ShortcutChord> = {}
  for (const a of SHORTCUT_ACTIONS) {
    if (!a.remappable) continue
    const cur = map[a.id]
    if (!chordsEqual(cur, a.defaultChord)) {
      overrides[a.id] = { ...cur }
    }
  }
  if (Object.keys(overrides).length === 0) {
    localStorage.removeItem(STORAGE_KEY)
  } else {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(overrides))
  }
}

export function resetShortcutMap(): ShortcutMap {
  localStorage.removeItem(STORAGE_KEY)
  return defaultShortcutMap()
}

export function effectiveChords(
  map: ShortcutMap,
  id: ShortcutActionId,
): ShortcutChord[] {
  const def = ACTION_BY_ID.get(id)
  if (!def) return [map[id]]
  return [map[id], ...(def.fixedAliases ?? [])]
}

export function matchesAction(
  e: KeyboardEvent,
  map: ShortcutMap,
  id: ShortcutActionId,
): boolean {
  return effectiveChords(map, id).some((c) => chordMatchesEvent(c, e))
}

/** 固定系统键：不可占用为可改绑定 */
const RESERVED_CHORD_KEYS = new Set([
  chordKey({ key: 'Space' }),
  chordKey({ key: 'Escape' }),
  chordKey({ key: 'Enter' }),
  chordKey({ key: 'NumpadEnter' }),
  ...['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((k) =>
    chordKey({ key: k }),
  ),
])

export type ChordConflict =
  | { type: 'reserved'; display: string }
  | { type: 'action'; actionId: ShortcutActionId; label: string }

export function findChordConflict(
  map: ShortcutMap,
  chord: ShortcutChord,
  exceptId: ShortcutActionId,
): ChordConflict | null {
  const k = chordKey(chord)
  if (RESERVED_CHORD_KEYS.has(k)) {
    return { type: 'reserved', display: formatChord(chord) }
  }
  for (const a of SHORTCUT_ACTIONS) {
    if (a.id === exceptId) continue
    for (const c of effectiveChords(map, a.id)) {
      if (chordsEqual(c, chord)) {
        return { type: 'action', actionId: a.id, label: a.label }
      }
    }
  }
  return null
}

export function actionDef(id: ShortcutActionId): ShortcutActionDef | undefined {
  return ACTION_BY_ID.get(id)
}

export function formatActionBinding(
  map: ShortcutMap,
  id: ShortcutActionId,
): string {
  const def = ACTION_BY_ID.get(id)
  const primary = formatChord(map[id])
  if (!def?.fixedAliases?.length) return primary
  const extras = def.fixedAliases.map(formatChord).join(' / ')
  return `${primary}（另 ${extras}）`
}
