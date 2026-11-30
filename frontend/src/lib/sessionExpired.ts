import { appAlert } from '../store/dialogStore'
import { useToastStore } from '../store/toastStore'

/** 并发 401 只弹一次；确认后再清会话并跳登录。 */
let handling: Promise<void> | null = null

export function notifySessionExpired(): void {
  if (handling) return
  if (typeof window !== 'undefined' && window.location.pathname.startsWith('/login')) {
    return
  }
  // 会话失效只保留确认框，清掉并行请求已弹出的错误 toast
  useToastStore.getState().clear()
  handling = (async () => {
    await appAlert({
      title: '登录已失效',
      description: '请重新登录后再继续操作。',
      confirmLabel: '去登录',
    })
    const { useAppStore } = await import('../store/appStore')
    useAppStore.getState().logout()
    if (!window.location.pathname.startsWith('/login')) {
      window.location.assign('/login')
    }
  })().finally(() => {
    handling = null
  })
}
