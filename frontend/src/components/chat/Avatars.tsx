import { useState } from 'react'
import { AGENT_CONFIG } from '../../config/agents'
import { MascotIcon } from '../Mascot'

// 消息头像（T33-C1，2026-12-03）：AI 左侧 + 用户右侧（微信式）。
// T65（2026-12-11）：小元身份（orchestrator/local/cloud_fallback）头像改
// 用吉祥物图标（用户拍板「小元有自己的图标，不要用首字」）——球体自带
// 呼吸动画；其余智能体（CC/历史分析采集等）保留首字圆。
// UserAvatar：user.avatar 图片 → onError 回退首字圆；无值直接首字圆
//（与 App.tsx 顶栏同口径，R2 自动分配账号默认首字圆）。
// AgentAvatar：小元=吉祥物球；其他=AGENT_CONFIG 身份色块 + 首字。

export function UserAvatar({ avatar, name, size = 30 }: {
  avatar?: string
  name?: string
  size?: number
}) {
  const [broken, setBroken] = useState(false)
  const initial = (name || 'U')[0].toUpperCase()
  if (avatar && !broken) {
    return (
      <img src={avatar} alt="" onError={() => setBroken(true)}
        style={{
          width: size, height: size, borderRadius: '50%', objectFit: 'cover',
          border: '1px solid var(--border)', flexShrink: 0,
        }} />
    )
  }
  return (
    <span style={{
      width: size, height: size, borderRadius: '50%', background: 'var(--accent)',
      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
      color: '#fff', fontSize: Math.round(size / 2), fontWeight: 700, flexShrink: 0,
    }}>{initial}</span>
  )
}

export function AgentAvatar({ sender, size = 30, thinking = false, animate = true }: {
  sender: string
  size?: number
  // T65：生成中光环脉冲（avatarGlow keyframes 见 index.css）
  thinking?: boolean
  // 2026-12-12：SMIL 动画开关——历史消息头像渲染静态帧（长会话数百实例）
  animate?: boolean
}) {
  const cfg = AGENT_CONFIG[sender] || AGENT_CONFIG.orchestrator
  // 小元身份（含本地/云端兜底同一形象）→ 吉祥物球体图标
  if (sender === 'orchestrator' || sender === 'local' || sender === 'cloud_fallback') {
    return (
      <span className={thinking ? 'avatar-thinking' : undefined} style={{
        width: size, height: size, borderRadius: '50%', overflow: 'hidden',
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        background: cfg.bg, flexShrink: 0, border: '1px solid var(--border)',
      }}>
        <MascotIcon size={size} animate={animate} />
      </span>
    )
  }
  return (
    <span style={{
      width: size, height: size, borderRadius: '50%',
      background: cfg.color, color: '#fff',
      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
      fontSize: Math.round(size / 2), fontWeight: 700, flexShrink: 0,
      border: '1px solid var(--border)',
    }}>{cfg.label[0]}</span>
  )
}
