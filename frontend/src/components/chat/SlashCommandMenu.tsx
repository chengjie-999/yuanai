// T36-C3（2026-12-04）：斜杠命令提示浮层——claude 执行窗口输入框 `/` 开头
// 时列出可用命令（内置 /help /clear + 本机 .claude/commands 经云端 WS 查询），
// 点选/回车填入输入框（仿 CC 终端补全习惯）。web/手机同渲染。

import type { SlashCommandEntry } from '../../api'
import { TerminalIcon } from '../icons'

export default function SlashCommandMenu({ filter, commands, activeIndex, onPick, onHover }: {
  filter: string             // / 后已输入的命令名前缀
  commands: SlashCommandEntry[]
  activeIndex: number
  onPick: (name: string) => void
  onHover: (i: number) => void
}) {
  const filtered = commands.filter((c) => c.name.startsWith(filter) && c.name !== filter)
  if (!filtered.length) return null
  return (
    <div style={{
      position: 'absolute', left: 12, right: 12, bottom: 'calc(100% + 8px)',
      background: 'var(--bg-primary)', border: '1px solid var(--border)',
      borderRadius: 12, boxShadow: '0 8px 32px var(--shadow-md)',
      maxHeight: 264, overflowY: 'auto', zIndex: 40, padding: '4px 0',
    }}>
      {filtered.map((c, i) => (
        <button key={c.name}
          onMouseDown={(e) => e.preventDefault() /* 保 textarea 焦点 */}
          onClick={() => onPick(c.name)}
          onMouseEnter={() => onHover(i)}
          style={{
            width: '100%', display: 'flex', alignItems: 'center', gap: 9,
            padding: '8px 14px', border: 'none', cursor: 'pointer',
            fontFamily: 'inherit', textAlign: 'left',
            background: i === activeIndex ? 'var(--bg-secondary)' : 'transparent',
          }}>
          <TerminalIcon size={13} style={{ color: 'var(--accent)', flexShrink: 0 }} />
          <span style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--text-primary)', flexShrink: 0 }}>/{c.name}</span>
          <span style={{
            fontSize: 12, color: 'var(--text-muted)', flex: 1, minWidth: 0,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>{c.description}</span>
        </button>
      ))}
    </div>
  )
}
