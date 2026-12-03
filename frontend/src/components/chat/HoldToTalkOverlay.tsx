import { createPortal } from 'react-dom'
import type { HoldSlideZone, HoldTalkPhase } from './useHoldToTalk'

/* 微信式按住说话浮层（T33-C2，2026-12-03）：全屏半透明纯展示层——
   手势事件全部挂在输入区「按住 说话」条上（pointer capture），本浮层
   pointer-events:none 不拦截任何事件。上滑两档视觉提示：
   中部「转文字」区 / 顶部「取消」区，滑入高亮；原地=发送。 */

const ZONES: { zone: HoldSlideZone; label: string; hint: string }[] = [
  { zone: 'send', label: '', hint: '松开发送' },
  { zone: 'transcribe', label: '转文字', hint: '松开转文字' },
  { zone: 'cancel', label: '取消', hint: '松开取消' },
]

const BARS = [0.35, 0.55, 0.8, 1, 0.7, 0.45, 0.6] // 波形柱动画延迟序列（h 值仅用于 key 索引）

export default function HoldToTalkOverlay({ phase, slideZone, statusText, elapsed }: {
  phase: HoldTalkPhase
  slideZone: HoldSlideZone
  statusText: string
  elapsed: number
}) {
  if (phase === 'idle') return null
  const zoneInfo = ZONES.find((z) => z.zone === slideZone) || ZONES[0]
  const buttonColor = slideZone === 'cancel' ? 'var(--danger)' : slideZone === 'transcribe' ? '#e65100' : 'var(--accent)'
  return createPortal(
    <div style={{
      position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9600,
      background: 'rgba(0,0,0,0.45)', pointerEvents: 'none',
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'flex-end', paddingBottom: 'calc(96px + var(--safe-bottom, 0px))',
    }}>
      {/* 上滑档位提示区（从下往上：发送按钮 → 转文字 → 取消） */}
      <div style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10,
        marginBottom: 18, padding: '10px 18px', borderRadius: 12,
        background: 'rgba(0,0,0,0.35)', color: '#fff',
      }}>
        {slideZone === 'transcribe' ? (
          <span style={{ fontSize: 13, fontWeight: 600, color: '#ffb74d' }}>
            {/* 转文字档：图标 + 文案 */}
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ verticalAlign: -2, marginRight: 5 }}>
              <path d="M4 7V4h16v3" /><path d="M9 20h6" /><path d="M12 4v16" />
            </svg>
            松开转文字（进输入框编辑）
          </span>
        ) : slideZone === 'cancel' ? (
          <span style={{ fontSize: 13, fontWeight: 600, color: '#ef5350' }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ verticalAlign: -2, marginRight: 5 }}>
              <circle cx="12" cy="12" r="10" /><path d="m15 9-6 6" /><path d="m9 9 6 6" />
            </svg>
            松开取消
          </span>
        ) : (
          <span style={{ fontSize: 13, opacity: 0.85 }}>{statusText}</span>
        )}
        {phase === 'recording' && (
          <span style={{ fontSize: 11, opacity: 0.75, fontVariantNumeric: 'tabular-nums' }}>
            {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, '0')}
          </span>
        )}
      </div>
      {/* 录音中波形（CSS 循环动画，零依赖；真实音量 AnalyserNode 挂账） */}
      {phase === 'recording' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, height: 36, marginBottom: 16 }}>
          {BARS.map((_, i) => (
            <span key={i} className="hold-wave-bar" style={{
              width: 4, height: 36, borderRadius: 2, background: '#fff',
              transformOrigin: 'center',
              animation: `holdWave 0.9s ease-in-out ${i * 0.09}s infinite`,
            }} />
          ))}
        </div>
      )}
      {/* 大圆按钮指示（视觉跟随档位变色；实际按住的是输入区按住说话条） */}
      <div style={{
        width: 96, height: 96, borderRadius: '50%', border: '2px solid rgba(255,255,255,0.6)',
        background: phase === 'recognizing' ? 'var(--bg-tertiary)' : buttonColor,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        color: phase === 'recognizing' ? 'var(--text-muted)' : '#fff',
      }}>
        {phase === 'recognizing' ? (
          <span className="hold-spinner" style={{
            width: 30, height: 30, borderRadius: '50%',
            border: '3px solid var(--border)', borderTopColor: 'var(--accent)',
            animation: 'holdSpin 0.8s linear infinite',
          }} />
        ) : (
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
            <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
            <line x1="12" x2="12" y1="19" y2="22" />
          </svg>
        )}
      </div>
      <span style={{ marginTop: 14, fontSize: 13, color: '#fff', opacity: 0.9 }}>
        {phase === 'recognizing' ? statusText : zoneInfo.hint}
      </span>
      <style>{`
        @keyframes holdWave {
          0%, 100% { transform: scaleY(0.35); opacity: 0.55; }
          50% { transform: scaleY(1); opacity: 1; }
        }
        @keyframes holdSpin { to { transform: rotate(360deg); } }
      `}</style>
    </div>,
    document.body,
  )
}
