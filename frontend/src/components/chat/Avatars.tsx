import { useState } from 'react'
import { AGENT_CONFIG } from '../../config/agents'

// 消息头像（T33-C1，2026-12-03）：AI 左侧 + 用户右侧（微信式）。
// UserAvatar：user.avatar 图片 → onError 回退首字圆；无值直接首字圆
//（与 App.tsx 顶栏同口径，R2 自动分配账号默认首字圆）。
// AgentAvatar：AGENT_CONFIG 身份色块 + 首字（AI 无头像图片，品牌色块表身份）。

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

export function AgentAvatar({ sender, size = 30 }: {
  sender: string
  size?: number
}) {
  const cfg = AGENT_CONFIG[sender] || AGENT_CONFIG.orchestrator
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
