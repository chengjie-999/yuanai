/* Portal 悬浮提示（2026-11-25）：解决 yuan-tip CSS 伪元素气泡被
   overflow:hidden 滚动容器裁剪的遮挡问题（知识星球页实测）——
   气泡经 createPortal 渲染到 body，fixed 定位跟随触发元素，
   永不裁剪。视觉与 .yuan-tip::after 同款（反相气泡明暗自适应）。 */
import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'

export default function Tooltip({ tip, children, side = 'top', wrapStyle }: {
  tip: string
  children: React.ReactElement
  side?: 'top' | 'bottom'
  // 包裹 span 的样式（chip 类按钮的 flex 定位/间距需从按钮挪到 span，否则布局失效）
  wrapStyle?: React.CSSProperties
}) {
  const wrapRef = useRef<HTMLSpanElement>(null)
  const [pos, setPos] = useState<{ x: number; y: number; show: boolean }>({ x: 0, y: 0, show: false })
  const tipRef = useRef<HTMLDivElement>(null)

  const show = () => {
    const el = wrapRef.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const tw = tipRef.current?.offsetWidth || 120
    const th = tipRef.current?.offsetHeight || 28
    const x = Math.max(8, Math.min(r.left + r.width / 2 - tw / 2, window.innerWidth - tw - 8))
    const yTop = r.top - th - 6
    const y = (side === 'bottom' || yTop < 8) ? r.bottom + 6 : yTop
    setPos({ x, y, show: true })
  }
  const hide = () => setPos((p) => ({ ...p, show: false }))

  return (
    <>
      <span ref={wrapRef} style={{ display: 'inline-flex', ...wrapStyle }}
        onMouseEnter={show} onMouseLeave={hide} onMouseDown={hide}>
        {children}
      </span>
      {pos.show && createPortal(
        <div ref={tipRef} role="tooltip"
          style={{
            position: 'fixed', left: pos.x, top: pos.y, zIndex: 9900,
            pointerEvents: 'none', maxWidth: 'min(320px, 90vw)',
            padding: '5px 10px', borderRadius: 6, fontSize: 11.5, lineHeight: 1.5,
            background: 'var(--tip-bg, #1f2937)', color: 'var(--tip-fg, #f9fafb)',
            boxShadow: '0 4px 14px rgba(0,0,0,0.18)',
          }}>
          {tip}
        </div>,
        document.body,
      )}
    </>
  )
}
