import type { ReactNode } from 'react'
import { useEffect } from 'react'
import { CloseIcon } from './CloseIcon'

type Props = {
  open: boolean
  title: string
  children: ReactNode
  onClose: () => void
  /** 底部操作区 */
  footer?: ReactNode
  /** 更宽的弹层（表单 + 历史列表） */
  wide?: boolean
  /** 抽帧等工作台用的超宽弹层 */
  xl?: boolean
}

export function Modal({
  open,
  title,
  children,
  onClose,
  footer,
  wide,
  xl,
}: Props) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="lt-modal-root" role="presentation">
      <button
        type="button"
        className="lt-modal-backdrop"
        aria-label="关闭"
        onClick={onClose}
      />
      <div
        className={
          xl
            ? 'lt-modal lt-modal-xl'
            : wide
              ? 'lt-modal lt-modal-wide'
              : 'lt-modal'
        }
        role="dialog"
        aria-modal="true"
        aria-labelledby="lt-modal-title"
      >
        <div className="lt-modal-head">
          <h2 id="lt-modal-title" title={title}>
            {title}
          </h2>
          <button
            type="button"
            className="lt-modal-close"
            aria-label="关闭"
            title="关闭"
            onClick={onClose}
          >
            <CloseIcon />
          </button>
        </div>
        <div className="lt-modal-body">{children}</div>
        {footer ? <div className="lt-modal-foot">{footer}</div> : null}
      </div>
    </div>
  )
}
