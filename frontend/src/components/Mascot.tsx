import { useId, useState, useRef, useEffect } from 'react'
import { useTheme } from '../contexts/ThemeContext'

/** 小元AI 吉祥物球体 — 静态图标版（T65 消息头像/徽标复用）：
    渐变球 + 呼吸光点 + 环绕轨道点（SVG 内建动画 = 天然生命感）。
    渐变 id 用 useId 防多实例冲突（消息头像一屏可上百个）。
    2026-12-12 审查修复：SMIL <animate> 不受 CSS reduced-motion 控制，
    长会话数百个头像实例常驻动画（手机 CPU/滚动性能风险）——animate 关
    闭时渲染静态帧（历史消息头像），且尊重系统减少动态偏好。 */
export function MascotIcon({ size = 26, isDark, animate = true }: {
  size?: number
  isDark?: boolean
  animate?: boolean
}) {
  const { isDark: themeDark } = useTheme()
  const dark = isDark ?? themeDark
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '')
  const gradId = `mascot-grad-${dark ? 'd' : 'l'}-${uid}`
  // SMIL 动画与 CSS reduced-motion 互不相通——这里显式感知（NeuralBackground 同款）
  const [reduceMotion, setReduceMotion] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const apply = () => setReduceMotion(mq.matches)
    apply()
    mq.addEventListener?.('change', apply)
    return () => mq.removeEventListener?.('change', apply)
  }, [])
  const animated = animate && !reduceMotion
  // 动画元素条件渲染（静态帧=去掉 <animate>，渐变球本体照常）
  const A = ({ attributeName, values, dur }: { attributeName: string; values: string; dur: string }) =>
    animated ? <animate attributeName={attributeName} values={values} dur={dur} repeatCount="indefinite" /> : null
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} style={{ display: 'block' }}>
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
          {dark
            ? (<><stop offset="0%" stopColor="#93c5fd" /><stop offset="100%" stopColor="#3b82f6" /></>)
            : (<><stop offset="0%" stopColor="#60a5fa" /><stop offset="100%" stopColor="#1d4ed8" /></>)}
        </linearGradient>
      </defs>
      {dark && (<>
        {/* Stars（同色系装饰点） */}
        <circle cx="15" cy="20" r="1" fill="#93c5fd" opacity="0.35">
          <A attributeName="opacity" values="0.35;0.1;0.35" dur="3s" />
        </circle>
        <circle cx="85" cy="16" r="1.2" fill="#93c5fd" opacity="0.3">
          <A attributeName="opacity" values="0.3;0.55;0.3" dur="2.5s" />
        </circle>
        <circle cx="8" cy="62" r="0.8" fill="#93c5fd" opacity="0.25">
          <A attributeName="opacity" values="0.25;0.5;0.25" dur="3.5s" />
        </circle>
        <circle cx="92" cy="72" r="1" fill="#93c5fd" opacity="0.3">
          <A attributeName="opacity" values="0.3;0.1;0.3" dur="2.8s" />
        </circle>
      </>)}
      {/* 光晕底座 */}
      <circle cx="50" cy="50" r="44" fill={`url(#${gradId})`} opacity={dark ? 0.12 : 0.10} />
      {/* 主体 — 单一渐变球（无拟人五官） */}
      <circle cx="50" cy="52" r="32" fill={`url(#${gradId})`} />
      <circle cx="50" cy="52" r="32" fill="none" stroke="#ffffff" strokeOpacity={dark ? 0.15 : 0.18} strokeWidth="1.5" />
      {/* 中央核心 — 呼吸光点 */}
      <circle cx="50" cy="52" r="9" fill="#ffffff" opacity={dark ? 0.35 : 0.30}>
        <A attributeName="r" values="8;11;8" dur="3.2s" />
        <A attributeName="opacity" values={dark ? '0.25;0.45;0.25' : '0.20;0.40;0.20'} dur="3.2s" />
      </circle>
      {/* 环绕轨道点 */}
      {(dark ? [[14, 32], [86, 32], [22, 74], [78, 74]] : [[12, 30], [88, 30], [20, 76], [80, 76]]).map(([x, y], i) => (
        <g key={i}>
          <line x1={i < 2 ? (dark ? 28 : 26) : (dark ? 36 : 34)} y1={i < 2 ? (dark ? 42 : 40) : (dark ? 60 : 62)} x2={x} y2={y}
            stroke={dark ? '#60a5fa' : '#3b82f6'} strokeWidth="3" strokeLinecap="round" />
          <circle cx={x} cy={y} r={dark ? 4.5 : 5} fill={dark ? '#bfdbfe' : '#93c5fd'}>
            <A attributeName="opacity" values="0.45;0.85;0.45" dur={`${2.5 + i * 0.4}s`} />
          </circle>
        </g>
      ))}
    </svg>
  )
}

/** 小元AI 吉祥物 — 欢迎页和登录页共享，点击切换暗色/亮色模式 */
export default function Mascot({ size = 80 }: { size?: number }) {
  const { isDark, toggle } = useTheme()
  const [bubble, setBubble] = useState(false)
  const [switching, setSwitching] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  // 点击外部关闭气泡
  useEffect(() => {
    if (!bubble) return
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setBubble(false)
      }
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [bubble])

  const handleToggle = () => {
    setSwitching(true)
    toggle()
    setTimeout(() => {
      setSwitching(false)
      setBubble(false)
    }, 400)
  }

  return (
    <div
      ref={ref}
      onClick={() => { if (!bubble) setBubble(true) }}
      style={{
        position: 'relative', width: size, height: size,
        cursor: 'pointer',
        animation: isDark ? 'float 5s ease-in-out infinite' : 'float 3s ease-in-out infinite',
        transition: 'transform 0.2s',
        transform: switching ? 'scale(1.15)' : bubble ? 'scale(1.08)' : 'scale(1)',
        userSelect: 'none',
        WebkitTapHighlightColor: 'transparent',
      }}
      title={`点击切换到${isDark ? '亮色' : '暗色'}模式`}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setBubble(true) } }}
      aria-label={`切换主题，当前为${isDark ? '暗色' : '亮色'}模式`}
    >
      <MascotIcon size={size} />

      {/* 对话气泡 — 显示在右侧 */}
      {bubble && (
        <div style={{
          position: 'absolute', top: '50%', left: '100%',
          transform: 'translateY(-50%)',
          marginLeft: 12,
          background: isDark ? 'var(--bg-tertiary)' : '#ffffff',
          border: `1px solid var(--border)`,
          borderRadius: 12,
          padding: '12px 16px',
          boxShadow: '0 4px 20px rgba(0,0,0,0.15)',
          whiteSpace: 'nowrap',
          zIndex: 100,
          animation: 'bubble-in 0.25s cubic-bezier(0.16, 1, 0.3, 1)',
        }}>
          {/* 三角箭头 — 指向左侧吉祥物 */}
          <div style={{
            position: 'absolute', top: '50%', right: '100%',
            transform: 'translateY(-50%)',
            width: 0, height: 0,
            borderTop: '7px solid transparent',
            borderBottom: '7px solid transparent',
            borderRight: `7px solid ${isDark ? 'var(--bg-tertiary)' : '#ffffff'}`,
            filter: 'drop-shadow(-1px 0 1px rgba(0,0,0,0.08))',
          }} />
          <div style={{
            display: 'flex', alignItems: 'center', gap: 8,
            marginBottom: 10,
          }}>
            {isDark ? (
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#f59e0b" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>
              </svg>
            ) : (
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#4da6ff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>
              </svg>
            )}
            <span style={{
              fontSize: 14, fontWeight: 500,
              color: 'var(--text-primary)',
            }}>
              {isDark ? '切换到亮色模式？' : '切换到暗色模式？'}
            </span>
          </div>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'center' }}>
            <button
              onClick={(e) => { e.stopPropagation(); handleToggle() }}
              style={{
                padding: '5px 16px', borderRadius: 6,
                border: 'none', background: 'var(--accent)', color: '#fff',
                fontSize: 13, fontWeight: 500, cursor: 'pointer',
              }}
            >
              切换
            </button>
            <button
              onClick={(e) => { e.stopPropagation(); setBubble(false) }}
              style={{
                padding: '5px 16px', borderRadius: 6,
                border: '1px solid var(--border)',
                background: 'transparent', color: 'var(--text-secondary)',
                fontSize: 13, cursor: 'pointer',
              }}
            >
              取消
            </button>
          </div>
        </div>
      )}

      {/* 气泡动画 keyframe */}
      <style>{`
        @keyframes bubble-in {
          from { opacity: 0; transform: translateY(-50%) translateX(-6px) scale(0.92); }
          to   { opacity: 1; transform: translateY(-50%) translateX(0) scale(1); }
        }
      `}</style>
    </div>
  )
}
