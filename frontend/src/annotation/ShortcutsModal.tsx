import { useEffect, useMemo, useState } from 'react'
import { Modal } from '../components/Modal'
import { appToast } from '../store/toastStore'
import {
  FIXED_SHORTCUTS,
  SHORTCUT_ACTIONS,
  SHORTCUT_GROUP_LABEL,
  type ShortcutActionId,
  type ShortcutGroup,
  type ShortcutMap,
  eventToChord,
  findChordConflict,
  formatActionBinding,
  formatChord,
  resetShortcutMap,
  saveShortcutMap,
} from './shortcuts'

type Props = {
  open: boolean
  map: ShortcutMap
  onClose: () => void
  onChange: (next: ShortcutMap) => void
}

const GROUP_ORDER: ShortcutGroup[] = [
  'tool',
  'nav',
  'edit',
  'view',
  'assist',
  'ui',
]

export function ShortcutsModal({ open, map, onClose, onChange }: Props) {
  const [listeningId, setListeningId] = useState<ShortcutActionId | null>(null)

  useEffect(() => {
    if (!open) setListeningId(null)
  }, [open])

  useEffect(() => {
    if (!open || !listeningId) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        setListeningId(null)
        return
      }
      e.preventDefault()
      e.stopPropagation()
      const chord = eventToChord(e)
      if (!chord) return
      const conflict = findChordConflict(map, chord, listeningId)
      if (conflict) {
        const msg =
          conflict.type === 'reserved'
            ? `${formatChord(chord)} 为系统保留键，不能绑定`
            : `${formatChord(chord)} 已被「${conflict.label}」占用`
        appToast.error(msg)
        return
      }
      const next: ShortcutMap = { ...map, [listeningId]: chord }
      saveShortcutMap(next)
      onChange(next)
      setListeningId(null)
      appToast.success(`已设为 ${formatChord(chord)}`)
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, listeningId, map, onChange])

  const rows = useMemo(() => {
    const byGroup = new Map<
      ShortcutGroup,
      {
        kind: 'action' | 'fixed'
        id: string
        label: string
        binding: string
        remappable: boolean
        actionId?: ShortcutActionId
        hint?: string
      }[]
    >()
    for (const g of GROUP_ORDER) byGroup.set(g, [])
    for (const a of SHORTCUT_ACTIONS) {
      byGroup.get(a.group)?.push({
        kind: 'action',
        id: a.id,
        label: a.label,
        binding: formatActionBinding(map, a.id),
        remappable: a.remappable,
        actionId: a.id,
      })
    }
    for (const f of FIXED_SHORTCUTS) {
      byGroup.get(f.group)?.push({
        kind: 'fixed',
        id: f.id,
        label: f.label,
        binding: f.display,
        remappable: false,
        hint: f.hint,
      })
    }
    return GROUP_ORDER.map((g) => ({
      group: g,
      label: SHORTCUT_GROUP_LABEL[g],
      items: byGroup.get(g) ?? [],
    })).filter((s) => s.items.length > 0)
  }, [map])

  const restoreDefaults = () => {
    const next = resetShortcutMap()
    onChange(next)
    setListeningId(null)
    appToast.success('已恢复默认快捷键')
  }

  const clearOverride = (id: ShortcutActionId) => {
    const def = SHORTCUT_ACTIONS.find((a) => a.id === id)
    if (!def) return
    const next: ShortcutMap = { ...map, [id]: { ...def.defaultChord } }
    saveShortcutMap(next)
    onChange(next)
  }

  return (
    <Modal
      open={open}
      title="标注台快捷键"
      wide
      onClose={() => {
        setListeningId(null)
        onClose()
      }}
      footer={
        <>
          <button type="button" className="lt-btn" onClick={restoreDefaults}>
            恢复默认
          </button>
          <button type="button" className="lt-btn lt-btn-primary" onClick={onClose}>
            关闭
          </button>
        </>
      }
    >
      <p className="lt-annotate-shortcuts-lead">
        点击右侧键位可改绑定；Esc 取消改键。空格 / Esc / Enter / 1–9
        等为系统固定，不可占用。偏好保存在本机。
      </p>
      <div className="lt-annotate-shortcuts">
        {rows.map((section) => (
          <section key={section.group} className="lt-annotate-shortcuts-section">
            <h3 className="lt-annotate-shortcuts-h">{section.label}</h3>
            <ul className="lt-annotate-shortcuts-list">
              {section.items.map((item) => (
                <li key={item.id} className="lt-annotate-shortcuts-row">
                  <div className="lt-annotate-shortcuts-label">
                    <span>{item.label}</span>
                    {item.hint ? (
                      <span className="lt-annotate-shortcuts-hint">{item.hint}</span>
                    ) : null}
                  </div>
                  <div className="lt-annotate-shortcuts-keys">
                    {item.remappable && item.actionId ? (
                      <>
                        <button
                          type="button"
                          className={
                            listeningId === item.actionId
                              ? 'lt-annotate-shortcuts-bind listening'
                              : 'lt-annotate-shortcuts-bind'
                          }
                          onClick={() =>
                            setListeningId((cur) =>
                              cur === item.actionId ? null : item.actionId!,
                            )
                          }
                          title="点击后按下新快捷键"
                        >
                          {listeningId === item.actionId
                            ? '按下新键…'
                            : item.binding}
                        </button>
                        {!chordsEqualDefault(map, item.actionId) ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-ghost lt-annotate-shortcuts-reset"
                            onClick={() => clearOverride(item.actionId!)}
                            title="恢复该项默认"
                          >
                            默认
                          </button>
                        ) : null}
                      </>
                    ) : (
                      <kbd className="lt-annotate-shortcuts-kbd">{item.binding}</kbd>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Modal>
  )
}

function chordsEqualDefault(map: ShortcutMap, id: ShortcutActionId): boolean {
  const def = SHORTCUT_ACTIONS.find((a) => a.id === id)
  if (!def) return true
  const a = map[id]
  const b = def.defaultChord
  return (
    a.key === b.key &&
    !!a.mod === !!b.mod &&
    !!a.shift === !!b.shift &&
    !!a.alt === !!b.alt
  )
}
