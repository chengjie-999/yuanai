/* 统一下拉选择框（2026-11-22 用户拍板「全项目 UI 风格统一」）——
   替代原生 <select>（手机端系统滚轮界面与产品风格脱节、各处样式各异）。

   形态：触发按钮（bg-input + border + 圆角 6 + 内联 SVG 箭头）+ 面板
   （锚定下方展开，空间不足自动向上翻转——老内核纪律第 8 条；maxHeight
   内滚；外点/Esc 关闭；选中项 accent 勾）。桌面/移动同一形态。 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

function ChevronDownIcon({ size = 12 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="m6 9 6 6 6-6" />
    </svg>
  )
}

function CheckIcon({ size = 12 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M20 6 9 17l-5-5" />
    </svg>
  )
}

export interface SelectOption {
  value: string
  label: string
  disabled?: boolean
}

export default function Select({ value, options, onChange, style, ariaLabel, disabled }: {
  value: string
  options: SelectOption[]
  onChange: (v: string) => void
  style?: React.CSSProperties
  ariaLabel?: string
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState({ top: 0, left: 0, width: 0, up: false })
  const btnRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  const place = useCallback(() => {
    const el = btnRef.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const panelH = Math.min(260, options.length * 36 + 12)
    const down = r.bottom + panelH + 6 <= window.innerHeight
    setPos({ top: down ? r.bottom + 4 : Math.max(8, r.top - panelH - 4),
             left: r.left, width: r.width, up: !down })
  }, [options.length])

  useEffect(() => {
    if (!open) return
    place()
    const onDoc = (e: MouseEvent) => {
      const t = e.target as Node
      if (btnRef.current?.contains(t)) return
      if (panelRef.current && !panelRef.current.contains(t)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    const onScroll = () => setOpen(false)  // 页面滚动时收起（面板不跟滚）
    document.addEventListener('mousedown', onDoc)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', place)
    window.addEventListener('scroll', onScroll, true)
    return () => {
      document.removeEventListener('mousedown', onDoc)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [open, place])

  const current = options.find((o) => o.value === value)
  const btn: React.CSSProperties = {
    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6,
    padding: '6px 10px', borderRadius: 6, fontSize: 12.5,
    border: '1px solid var(--border)', background: 'var(--bg-input)',
    color: 'var(--text-primary)', cursor: disabled ? 'not-allowed' : 'pointer',
    opacity: disabled ? 0.55 : 1, minWidth: 110, transition: 'border-color 0.15s',
    ...style,
  }

  return (
    <>
      <button ref={btnRef} type="button" aria-label={ariaLabel} aria-expanded={open}
        disabled={disabled} onClick={() => { if (!disabled) { setOpen((o) => !o) } }}
        style={btn}>
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {current?.label ?? value ?? '请选择'}
        </span>
        <span style={{ color: 'var(--text-muted)', display: 'flex', flexShrink: 0,
                       transform: open ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }}>
          <ChevronDownIcon />
        </span>
      </button>
      {open && createPortal(
        <div ref={panelRef} role="listbox" aria-label={ariaLabel}
          style={{
            position: 'fixed', zIndex: 9600,
            top: pos.up ? undefined : pos.top, bottom: pos.up ? undefined : undefined,
            ...(pos.up ? { bottom: window.innerHeight - pos.top } : {}),
            left: pos.left, width: Math.max(pos.width, 150),
            background: 'var(--bg-input)', border: '1px solid var(--border)',
            borderRadius: 10, boxShadow: '0 8px 32px var(--shadow-md)',
            maxHeight: 260, overflowY: 'auto', padding: '5px',
          }}>
          {options.map((o) => {
            const active = o.value === value
            return (
              <button key={o.value} type="button" role="option" aria-selected={active}
                disabled={o.disabled}
                onClick={() => { onChange(o.value); setOpen(false) }}
                style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  width: '100%', textAlign: 'left', border: 'none', cursor: o.disabled ? 'not-allowed' : 'pointer',
                  borderRadius: 6, padding: '7px 10px', fontSize: 12.5,
                  background: active ? 'var(--accent-light)' : 'transparent',
                  color: active ? 'var(--accent)' : o.disabled ? 'var(--text-muted)' : 'var(--text-primary)',
                  fontWeight: active ? 600 : 400, opacity: o.disabled ? 0.55 : 1,
                }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{o.label}</span>
                {active && <span style={{ display: 'flex', flexShrink: 0 }}><CheckIcon /></span>}
              </button>
            )
          })}
        </div>,
        document.body,
      )}
    </>
  )
}
