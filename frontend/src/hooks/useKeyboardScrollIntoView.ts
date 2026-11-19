import { useEffect } from 'react'

/** 键盘弹起时把聚焦的输入框滚进可视区（2026-11-19 从 InputArea 抽出复用）：
 * iOS Safari/独立 PWA 键盘会盖住页面底部——监听到视口高度骤减（>15% = 键盘
 * 弹出）且焦点在输入类元素上时 scrollIntoView 兜底（安卓键盘压缩视口走默认
 * 行为即可）。用户实测「个人页昵称/密码输入被键盘遮挡」同源，凡是页内表单
 * 页（UserPage/SettingsPage 等）一律挂此 hook。 */
export function useKeyboardScrollIntoView() {
  useEffect(() => {
    const vv = window.visualViewport
    if (!vv) return
    const onResize = () => {
      if (window.innerWidth > 768) return
      if (vv.height < window.innerHeight * 0.85) {
        const el = document.activeElement as HTMLElement | null
        if (el && (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT')) {
          requestAnimationFrame(() => {
            el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
          })
        }
      }
    }
    vv.addEventListener('resize', onResize)
    return () => vv.removeEventListener('resize', onResize)
  }, [])
}
