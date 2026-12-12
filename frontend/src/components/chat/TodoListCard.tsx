// T36-C3（2026-12-04）：CC 任务清单卡——TodoWrite 每次携带完整新清单，
// 前端整组替换渲染（只读观测：CC 在任务进行中主动登记/勾选，用户不需要在
// 卡片上操作）。web/手机同一组件（T33 气泡体系内嵌卡）。
// 形状与后端 todo_event 同口径（dsh 桥接复用）：{content, status, activeForm}

import type { JSX } from 'react'  // React 19 移除全局 JSX 命名空间（T67-A1）
import type { TodoItem } from '../../types'
import { CheckIcon, CircleIcon, ClipboardIcon, LoaderIcon } from '../icons'

const STATUS_ICON: Record<TodoItem['status'], JSX.Element> = {
  pending: <CircleIcon size={13} />,
  in_progress: <LoaderIcon size={13} style={{ animation: 'spin 1s linear infinite' }} />,
  completed: <CheckIcon size={13} />,
}

export default function TodoListCard({ todos }: { todos: TodoItem[] }) {
  const done = todos.filter((t) => t.status === 'completed').length
  const running = todos.find((t) => t.status === 'in_progress')
  return (
    <div className="todo-card" style={{
      marginTop: 8, border: '1px solid var(--border)', borderRadius: 10,
      background: 'var(--bg-input)', overflow: 'hidden', maxWidth: 420,
    }}>
      {/* 头行：清单名 + 进度计数 + 正在执行的任务 */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 7, padding: '7px 12px',
        borderBottom: '1px solid var(--border)', fontSize: 12,
        color: 'var(--text-secondary)',
      }}>
        <ClipboardIcon size={13} style={{ color: 'var(--accent)' }} />
        <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>任务清单</span>
        <span style={{ fontVariantNumeric: 'tabular-nums' }}>{done}/{todos.length}</span>
        {running && (
          <span style={{
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
            color: 'var(--accent)', flex: 1, textAlign: 'right',
          }}>
            {running.activeForm || running.content}
          </span>
        )}
      </div>
      {/* 清单项：最多 51 条（50 上限 + 截断提示项），超出滚动 */}
      <div style={{ maxHeight: 240, overflowY: 'auto', padding: '4px 0' }}>
        {todos.map((t, i) => (
          <div key={i} className="todo-item"
            style={{
              display: 'flex', alignItems: 'flex-start', gap: 8,
              padding: '5px 12px', fontSize: 12.5, lineHeight: 1.5,
              color: t.status === 'completed' ? 'var(--text-muted)' : 'var(--text-primary)',
              ...(t.status === 'in_progress' ? { background: 'var(--accent-soft, var(--bg-secondary))' } : {}),
            }}>
            <span style={{
              marginTop: 2, flexShrink: 0, display: 'inline-flex',
              color: t.status === 'completed' ? 'var(--text-muted)'
                : t.status === 'in_progress' ? 'var(--accent)' : 'var(--text-secondary)',
            }}>
              {STATUS_ICON[t.status]}
            </span>
            <span style={{
              flex: 1, minWidth: 0, wordBreak: 'break-word',
              ...(t.status === 'completed' ? { textDecoration: 'line-through' } : {}),
            }}>
              {t.content}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
