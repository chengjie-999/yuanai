/* 用户对话管理（T53 2026-12-09）：管理员查看全站用户对话——
分类 Tab（全部/反馈/普通）→ 会话列表 → 点击查看完整对话 + 回复。
回复以 admin 身份写入会话尾部，用户侧与 AI 对话同形态可见（复用既有聊天链路）。
业界对照：Intercom/客服后台工单列表同款形态。 */
import { useState, useEffect, useMemo } from 'react'
import { Spinner, Empty, ErrorMsg, Card, badge, headers, API_BASE } from './shared'
import Modal from '../Modal'
import { DiagramMdContent } from '../chat/DiagramBlocks'
import { parseStoredEnvelope } from '../chat/helpers'

type Row = {
  session_id: string; title: string; agent_kind: string
  user_id: number; username: string; display_name: string
  msg_count: number; update_time: string
}

type Msg = { id: number; role: string; sender: string; content: string; create_time: string }

const KIND_LABEL: Record<string, string> = { feedback: '反馈', chat: '普通' }
const KIND_COLOR: Record<string, string> = { feedback: 'var(--warning)', chat: 'var(--text-muted)' }

export default function UserChatsTab() {
  // T54（2026-12-09）加 violation=违规会话（含 AI 自动审核工单）
  const [kind, setKind] = useState<'all' | 'feedback' | 'chat' | 'violation'>('all')
  const [rows, setRows] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [open, setOpen] = useState<null | { sid: string; title: string; username: string }>(null)
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [msgsLoading, setMsgsLoading] = useState(false)
  const [reply, setReply] = useState('')
  const [replyBusy, setReplyBusy] = useState(false)

  useEffect(() => {
    setLoading(true); setError('')
    fetch(`${API_BASE}/admin/chat/sessions?kind=${kind}`, { headers: headers() })
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return r.json()
      })
      .then((d) => setRows(d))
      .catch((e) => setError(`对话列表加载失败: ${e.message}`))
      .finally(() => setLoading(false))
  }, [kind, reload])

  const counts = useMemo(() => ({
    all: rows.length,
    feedback: rows.filter((r) => r.agent_kind === 'feedback').length,
    chat: rows.filter((r) => r.agent_kind === 'chat').length,
    // 违规数只在违规视图内有效（行本身仍是 chat/feedback 会话）
    violation: kind === 'violation' ? rows.length : 0,
  }), [rows, kind])

  // 点开会话：拉完整消息（管理员点击查看完整对话内容）
  const openDetail = async (r: Row) => {
    setOpen({ sid: r.session_id, title: r.title, username: r.display_name || r.username })
    setMsgs([]); setReply(''); setMsgsLoading(true)
    try {
      const res = await fetch(`${API_BASE}/admin/chat/sessions/${r.session_id}`, { headers: headers() })
      if (res.ok) setMsgs(await res.json())
      else setMsgs([])
    } catch { setMsgs([]) }
    setMsgsLoading(false)
  }

  const sendReply = async () => {
    const content = reply.trim()
    if (!open || !content) return
    setReplyBusy(true)
    try {
      const res = await fetch(`${API_BASE}/admin/chat/sessions/${open.sid}/reply`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...headers() },
        body: JSON.stringify({ content }),
      })
      if (!res.ok) throw new Error()
      setReply('')
      // 刷新当前会话消息（回复已在库里）+ 列表浮顶
      const ms = await fetch(`${API_BASE}/admin/chat/sessions/${open.sid}`, { headers: headers() })
      if (ms.ok) setMsgs(await ms.json())
      setReload((n) => n + 1)
    } catch { /* 失败保持输入内容，用户可重试 */ }
    setReplyBusy(false)
  }

  return (
    <div>
      {/* 分类 Tab：全部/反馈/普通/违规（badge 计数；违规=T54 含 AI 自动审核工单） */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        {([['all', '全部'], ['feedback', '反馈'], ['chat', '普通'], ['violation', '违规']] as const).map(([k, label]) => (
          <button key={k} onClick={() => setKind(k)}
            style={{
              padding: '5px 16px', borderRadius: 16, fontSize: 12.5, cursor: 'pointer',
              border: `1px solid ${kind === k ? 'var(--accent)' : 'var(--border)'}`,
              background: kind === k ? 'var(--accent)' : 'var(--bg-primary)',
              color: kind === k ? '#fff' : 'var(--text-secondary)', fontWeight: 600,
            }}>
            {label} {counts[k]}
          </button>
        ))}
      </div>

      {error && <ErrorMsg msg={error} onRetry={() => setReload((n) => n + 1)} />}
      {loading ? <Spinner /> : (
        <Card>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead><tr style={{ background: 'var(--bg-tertiary)' }}>
              {['用户', '会话标题', '类型', '消息数', '最后活跃', '操作'].map((h) => (
                <th key={h} style={{ padding: '10px 14px', textAlign: 'left', fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600, borderBottom: '2px solid var(--border)' }}>{h}</th>
              ))}
            </tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={6}><Empty msg="暂无对话记录" /></td></tr>}
              {rows.map((r) => (
                <tr key={r.session_id} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '10px 14px', color: 'var(--text-primary)', fontWeight: 600 }}>
                    {r.display_name || r.username}
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 }}>{r.username}</div>
                  </td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-secondary)', fontSize: 12.5, maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {r.title}
                  </td>
                  <td style={{ padding: '10px 14px' }}>
                    {kind === 'violation'
                      ? badge('违规', 'var(--danger)')
                      : badge(KIND_LABEL[r.agent_kind] || r.agent_kind, KIND_COLOR[r.agent_kind] || 'var(--text-muted)')}
                  </td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-muted)', fontSize: 12 }}>{r.msg_count}</td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-muted)', fontSize: 12 }}>{r.update_time}</td>
                  <td style={{ padding: '10px 14px' }}>
                    <button onClick={() => openDetail(r)}
                      style={{ fontSize: 12, padding: '4px 10px', color: 'var(--accent)', border: '1px solid var(--accent)', background: 'none', borderRadius: 4, cursor: 'pointer' }}>
                      查看
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {/* 完整对话查看 + 回复（聊天形态复用 DiagramMdContent 渲染 markdown） */}
      {open && (
        <Modal open title={`对话 — ${open.username}（${open.title}）`} onClose={() => setOpen(null)} width={720}>
          <div style={{ minWidth: 420 }}>
            <div style={{ maxHeight: 420, overflowY: 'auto', border: '1px solid var(--border-light)', borderRadius: 8, padding: '10px 12px', background: 'var(--bg-secondary)' }}>
              {msgsLoading ? <Spinner /> : msgs.length === 0 ? (
                <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>暂无消息</div>
              ) : msgs.map((m) => (
                <div key={m.id} style={{
                  margin: '6px 0', display: 'flex', flexDirection: 'column',
                  alignItems: m.role === 'user' ? 'flex-end' : 'flex-start',
                }}>
                  <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginBottom: 2 }}>
                    {m.role === 'user' ? '用户' : m.sender === 'admin' ? '管理员回复' : 'AI'} · {m.create_time}
                  </div>
                  <div style={{
                    maxWidth: '86%', padding: '8px 12px', borderRadius: 10, fontSize: 13, lineHeight: 1.65,
                    color: 'var(--text-primary)',
                    background: m.role === 'user' ? 'var(--accent-soft)' : 'var(--bg-primary)',
                    border: '1px solid var(--border-light)',
                    wordBreak: 'break-word',
                  }}>
                    {/* T64（2026-12-11）：与主对话同款信封剥离——落库 content 带
                        \x00META\x00{json}\x00 前缀，此前直渲显示乱码；复用
                        helpers.parseStoredEnvelope（ChatPage 解析同一函数） */}
                    <DiagramMdContent content={parseStoredEnvelope(m.content).content} />
                  </div>
                </div>
              ))}
            </div>
            {/* 管理员回复框 */}
            <div style={{ display: 'flex', gap: 8, marginTop: 12, alignItems: 'flex-start' }}>
              <textarea value={reply} onChange={(e) => setReply(e.target.value)} maxLength={4000}
                placeholder="回复用户（将显示在该用户的对话中）"
                style={{
                  flex: 1, minHeight: 60, resize: 'vertical', padding: '8px 10px',
                  borderRadius: 8, border: '1px solid var(--border)', fontSize: 13,
                  outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)',
                }} />
              <button onClick={sendReply} disabled={replyBusy || !reply.trim()}
                style={{
                  padding: '8px 18px', borderRadius: 8, border: 'none', background: 'var(--accent)',
                  color: '#fff', cursor: replyBusy || !reply.trim() ? 'default' : 'pointer',
                  fontSize: 13, fontWeight: 600,
                  opacity: replyBusy || !reply.trim() ? 0.55 : 1, whiteSpace: 'nowrap',
                }}>
                回复
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
