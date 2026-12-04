import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

/** 气泡操作「⋯」折叠子面板条目 */
export interface BubbleMoreItem {
  label: string
  onClick: () => void
  icon?: React.ReactNode
  disabled?: boolean
}

/** 气泡操作「⋯」锚定子面板（T37-C8，2026-12-04）：操作行收敛为常用平铺 +
 * 三点按钮，其余操作折叠进此弹层。锚定模式复用 TaskSettingsPopover 惯例
 * （portal + getBoundingClientRect + resize 重算 + 视口边缘向上翻转 +
 * 透明遮罩点击外侧即关），条目=图标+文字单列菜单。 */
export default function BubbleMoreMenu({ anchorRef, items, onClose }: {
  anchorRef: React.RefObject<HTMLElement | null>
  items: BubbleMoreItem[]
  onClose: () => void
}) {
  const [pos, setPos] = useState({ top: 0, right: 0, maxHeight: 320 })
  const MENU_EST_H = 260
  useEffect(() => {
    const place = () => {
      const el = anchorRef.current
      if (!el) return
      const r = el.getBoundingClientRect()
      const right = Math.max(12, window.innerWidth - r.right)
      const maxHeight = Math.min(360, window.innerHeight - 16)
      // 优先向下展开；下方放不下 → 向上翻转（上边也放不下时压到 8px 起，
      // 内部滚动兜底）
      const down = r.bottom + MENU_EST_H + 8 <= window.innerHeight
      const top = down ? r.bottom + 8 : Math.max(8, r.top - MENU_EST_H - 8)
      setPos({ top, right, maxHeight })
    }
    place()
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [anchorRef])

  return createPortal(
    <>
      <div onClick={onClose} aria-hidden="true" className="bubble-more-backdrop" style={{
        position: 'fixed', top: 0, left: 0, right: 0, bottom: 0,
        zIndex: 9499, background: 'transparent',
      }} />
      <div className="bubble-more-pop" style={{
        position: 'fixed', top: pos.top, right: pos.right, zIndex: 9500,
        width: 192, borderRadius: 10, background: 'var(--bg-primary)',
        border: '1px solid var(--border)', boxShadow: '0 8px 32px var(--shadow-md)',
        padding: 6, maxHeight: pos.maxHeight, overflowY: 'auto',
      }}>
        {items.map((it) => (
          <button key={it.label} disabled={it.disabled}
            onClick={() => { it.onClick(); onClose() }}
            style={{
              display: 'flex', alignItems: 'center', gap: 10,
              width: '100%', border: 'none', background: 'none',
              cursor: it.disabled ? 'default' : 'pointer',
              padding: '8px 10px', fontSize: 13, borderRadius: 7,
              color: 'var(--text-primary)', opacity: it.disabled ? 0.4 : 1,
              textAlign: 'left', lineHeight: 1.4,
            }}
            onMouseEnter={(e) => { if (!it.disabled) e.currentTarget.style.background = 'var(--bg-tertiary)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'none' }}>
            {it.icon && <span style={{ display: 'flex', flexShrink: 0, color: 'var(--text-muted)' }}>{it.icon}</span>}
            {it.label}
          </button>
        ))}
      </div>
    </>,
    document.body,
  )
}
