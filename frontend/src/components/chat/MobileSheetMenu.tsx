import { useState } from 'react'
import { createPortal } from 'react-dom'
import { MoreHorizontalIcon } from '../icons'

/** 移动端底部 sheet 菜单项（行级长按菜单与块级长按菜单共用同一类型） */
export interface MobileMenuItem {
  label: string
  onClick: () => void
  danger?: boolean
  disabled?: boolean
  icon?: React.ReactNode
}

/** 移动端长按底部 sheet 菜单（T14 P1-1 从 MessageBubble 抽出，2026-11-18 起
    BlockLongPress 块级菜单复用）：复用 voiceSheetIn 入场动画，
    操作项与桌面操作行一一对应。
    T37-C8（2026-12-04）：可选 moreItems 折叠组——常用项平铺，其余收进
    「⋯ 更多操作」展开行（BlockLongPress 不传=零变化）。 */
export default function MobileSheetMenu({ items, moreItems, onClose }: {
  items: MobileMenuItem[]
  moreItems?: MobileMenuItem[]
  onClose: () => void
}) {
  const [showMore, setShowMore] = useState(false)
  const renderRow = (it: MobileMenuItem) => (
    <button key={it.label} disabled={it.disabled}
      onClick={() => { it.onClick(); onClose() }}
      style={{
        // 2026-11-25 用户拍板：菜单项居中 + 图标（此前左对齐纯文字）
        display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
        width: '100%', border: 'none',
        background: 'none', cursor: it.disabled ? 'default' : 'pointer',
        padding: '14px 8px', fontSize: 15, borderBottom: '1px solid var(--border-light)',
        color: it.danger ? 'var(--danger)' : 'var(--text-primary)',
        opacity: it.disabled ? 0.4 : 1,
      }}>
      {it.icon && <span style={{ display: 'flex', flexShrink: 0, color: it.danger ? 'var(--danger)' : 'var(--text-secondary)' }}>{it.icon}</span>}
      {it.label}
    </button>
  )
  return createPortal(
    <div onClick={onClose} style={{
      position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9600,
      display: 'flex', alignItems: 'flex-end', justifyContent: 'center',
      background: 'var(--overlay)',
    }}>
      <div onClick={(e) => e.stopPropagation()} className="voice-sheet" style={{
        width: '100%', maxWidth: 560, borderRadius: '16px 16px 0 0',
        background: 'var(--bg-primary)',
        padding: '4px 12px calc(12px + var(--safe-bottom, 0px))',
        boxShadow: '0 12px 40px var(--shadow-md)',
      }}>
        {items.map(renderRow)}
        {moreItems && moreItems.length > 0 && (showMore ? (
          moreItems.map(renderRow)
        ) : (
          <button onClick={() => setShowMore(true)}
            style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
              width: '100%', border: 'none',
              background: 'none', cursor: 'pointer',
              padding: '14px 8px', fontSize: 15, borderBottom: '1px solid var(--border-light)',
              color: 'var(--text-primary)',
            }}>
            <span style={{ display: 'flex', flexShrink: 0, color: 'var(--text-secondary)' }}><MoreHorizontalIcon size={16} /></span>
            更多操作
          </button>
        ))}
        <button onClick={onClose}
          style={{
            display: 'block', width: '100%', textAlign: 'center', border: 'none',
            background: 'none', cursor: 'pointer', padding: '14px 8px', fontSize: 15,
            color: 'var(--text-muted)', marginTop: 2,
          }}>
          取消
        </button>
      </div>
    </div>,
    document.body,
  )
}
