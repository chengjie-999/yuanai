import { useState } from 'react'
import { ChevronDownIcon, ChevronRightIcon, ClipboardIcon, XIcon } from '../icons'

// T30 P1-7（2026-12-01）：Agent View 式任务列表——对齐 Claude Code Agent View：
// 一行一个通话任务（执行中/已完成/失败 + 时长），attach 进入该通话完整日志
// （窗口只显示该任务的指令块+执行卡），peek 展开看最近一轮摘要（不离开列表）。
// 数据源：GET /chat/calls/by-agent/{agent}（agent_calls 表，跨会话 15s 轮询）。

export interface AgentCallRow {
  task_id: string
  from_agent: string
  to_agent: string
  goal: string
  status: string
  summary: string | null
  artifacts_json: string | null
  error: string
  phase: string
  progress: number
  duration_seconds: number | null
  created_at: string
  started_at: string
  finished_at: string
}

const STATUS_CFG: Record<string, { label: string; color: string; pulse?: boolean }> = {
  queued: { label: '排队中', color: 'var(--warning)' },
  working: { label: '执行中', color: 'var(--accent)', pulse: true },
  done: { label: '已完成', color: 'var(--success)' },
  failed: { label: '失败', color: 'var(--danger)' },
  cancelled: { label: '已取消', color: 'var(--text-muted)' },
}

export function fmtCallDuration(s?: number | null): string {
  if (s === null || s === undefined) return ''
  const n = Math.round(Number(s))
  if (n < 60) return `${n} 秒`
  return `${Math.floor(n / 60)} 分 ${n % 60} 秒`
}

// created_at 是北京时间 "YYYY-MM-DD HH:MM:SS"——列表只显示 "MM-DD HH:MM"
function fmtShortTime(t: string): string {
  if (!t || t.length < 16) return ''
  return t.slice(5, 16)
}

function artifactCount(c: AgentCallRow): number {
  if (!c.artifacts_json) return 0
  try {
    const a = JSON.parse(c.artifacts_json)
    return (a.images || []).length + (a.dashboard ? 1 : 0) + (a.htmls || []).length
  } catch { return 0 }
}

export default function AgentTaskPanel({ calls, filterTaskId, onAttach, onClearFilter, onClose }: {
  calls: AgentCallRow[]
  filterTaskId: string
  onAttach: (taskId: string, goal: string) => void
  onClearFilter: () => void
  onClose: () => void
}) {
  // peek 最近一轮：行尾箭头展开该通话的摘要/失败原因（不 attach 即可看）
  const [peekId, setPeekId] = useState('')
  const workingN = calls.filter((c) => c.status === 'working').length
  return (
    <div style={{
      width: 320, maxWidth: '86vw', flexShrink: 0, minHeight: 0,
      borderLeft: '1px solid var(--border)', background: 'var(--bg-primary)',
      display: 'flex', flexDirection: 'column',
    }}>
      {/* 面板头：任务清单 + 执行中计数 + 退出通话过滤 + 收起 */}
      <div style={{
        padding: '10px 12px', borderBottom: '1px solid var(--border)',
        display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
        fontSize: 12, color: 'var(--text-secondary)',
      }}>
        <ClipboardIcon size={13} />
        <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>通话任务</span>
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{calls.length}</span>
        {workingN > 0 && (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: 'var(--accent)', whiteSpace: 'nowrap' }}>
            <span style={{ width: 5, height: 5, borderRadius: '50%', background: 'var(--accent)', animation: 'pulse 1.2s ease-in-out infinite' }} />
            {workingN} 执行中
          </span>
        )}
        {filterTaskId && (
          <span onClick={onClearFilter} className="yuan-tip" data-tip="返回完整时间线"
            aria-label="返回完整时间线"
            style={{ cursor: 'pointer', marginLeft: 'auto', fontSize: 11, color: 'var(--accent)', whiteSpace: 'nowrap', padding: '1px 8px', borderRadius: 999, border: '1px solid var(--accent)' }}>
            退出通话
          </span>
        )}
        <button onClick={onClose} aria-label="收起任务列表" title="收起任务列表"
          style={{ marginLeft: filterTaskId ? 0 : 'auto', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', display: 'flex', padding: 2 }}
          onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--text-secondary)' }}
          onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
        ><XIcon size={13} /></button>
      </div>
      {calls.length === 0 ? (
        <div style={{ padding: '24px 16px', textAlign: 'center', fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.8 }}>
          还没有通话记录<br />在主对话让统筹委派任务后，这里按任务逐行列出来
        </div>
      ) : (
        <div style={{ flex: 1, overflowY: 'auto', padding: '6px 8px' }}>
          {calls.map((c) => {
            const st = STATUS_CFG[c.status] || { label: c.status || '未知', color: 'var(--text-muted)' }
            const attached = filterTaskId === c.task_id
            const peeked = peekId === c.task_id
            const nArt = artifactCount(c)
            return (
              <div key={c.task_id} onClick={() => onAttach(c.task_id, c.goal)} className="yuan-tip"
                data-tip={attached ? undefined : '进入该通话——窗口只显示此任务的执行日志'}
                style={{
                  padding: '8px 10px', borderRadius: 8, cursor: 'pointer',
                  marginBottom: 4,
                  border: `1px solid ${attached ? 'var(--accent)' : 'transparent'}`,
                  background: attached ? 'var(--accent-soft)' : (peeked ? 'var(--hover-bg)' : 'transparent'),
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <span style={{
                    width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
                    background: st.color,
                    ...(st.pulse ? { animation: 'pulse 1.2s ease-in-out infinite' } : {}),
                  }} />
                  <span style={{
                    flex: 1, minWidth: 0, fontSize: 12, color: 'var(--text-primary)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                    fontWeight: attached ? 600 : 400,
                  }}>{c.goal || '（无标题）'}</span>
                  <span style={{ flexShrink: 0, fontSize: 10.5, color: st.color, whiteSpace: 'nowrap' }}>{st.label}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, fontSize: 11, color: 'var(--text-muted)' }}>
                  {c.status === 'working' ? (
                    <span style={{ color: 'var(--accent)', whiteSpace: 'nowrap' }}>
                      {c.phase ? `${c.phase} · ` : ''}{c.progress || 0}%
                    </span>
                  ) : (
                    <span style={{ whiteSpace: 'nowrap' }}>{fmtCallDuration(c.duration_seconds)}</span>
                  )}
                  <span style={{ whiteSpace: 'nowrap' }}>{fmtShortTime(c.created_at)}</span>
                  {nArt > 0 && <span style={{ whiteSpace: 'nowrap' }}>产物 {nArt}</span>}
                  <span
                    onClick={(e) => { e.stopPropagation(); setPeekId(peeked ? '' : c.task_id) }}
                    className="yuan-tip" data-tip={peeked ? '收起摘要' : '看最近一轮摘要'}
                    aria-label={peeked ? '收起摘要' : '看最近一轮摘要'}
                    style={{
                      marginLeft: 'auto', flexShrink: 0, cursor: 'pointer',
                      color: 'var(--text-secondary)', display: 'flex', alignItems: 'center',
                      padding: '1px',
                    }}
                  >{peeked ? <ChevronDownIcon size={12} /> : <ChevronRightIcon size={12} />}</span>
                </div>
                {peeked && (
                  <div style={{
                    marginTop: 6, padding: '8px 10px', borderRadius: 6,
                    background: 'var(--bg-input)', fontSize: 11.5,
                    color: 'var(--text-secondary)', lineHeight: 1.6,
                    wordBreak: 'break-word',
                  }}>
                    {c.status === 'failed' && c.error ? (
                      <div style={{ color: 'var(--danger)' }}>失败原因：{c.error}</div>
                    ) : c.summary ? (
                      <div style={{
                        display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical',
                        overflow: 'hidden',
                      }}>{c.summary.slice(0, 300)}</div>
                    ) : (
                      <div>（无文本输出）</div>
                    )}
                    {nArt > 0 && <div style={{ marginTop: 4 }}>产物 {nArt} 件 · 进入通话查看完整结果</div>}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
