/* ============================================================
   聊天模式选择器 — 输入框（InputArea）用（2026-10-22 欢迎页已移除）
   三模式下拉：云端（直连 LLM）/ 本地 Agent（本机统筹）/ Claude Code（本机桥接）
   本地 Agent 与 Claude Code 离线时选项置灰不可选。
   2026-11-22：统一换共享 Select 组件（全项目下拉风格统一）。
   ============================================================ */

import Select from '../common/Select'

export type ChatMode = 'local' | 'cloud' | 'claude'

export default function ChatModeSelector({ chatMode, setChatMode, localOnline, claudeOnline }: {
  chatMode: ChatMode
  setChatMode: (v: ChatMode) => void
  localOnline: boolean
  claudeOnline: boolean
}) {
  const options = [
    { key: 'cloud' as ChatMode, label: '云端', online: true },
    { key: 'local' as ChatMode, label: '本地 Agent', online: localOnline },
    { key: 'claude' as ChatMode, label: 'Claude Code', online: claudeOnline },
  ]

  return (
    <Select value={chatMode} onChange={(v) => setChatMode(v as ChatMode)}
      ariaLabel="聊天模式：选择由谁处理对话"
      options={options.map((o) => ({
        value: o.key, label: o.label + (o.online ? '' : '（离线）'), disabled: !o.online,
      }))}
      style={{ borderRadius: 20, fontSize: 12, fontWeight: 600, padding: '4px 12px' }} />
  )
}
