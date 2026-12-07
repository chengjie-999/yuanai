/* 对话沉淀候选区（T6-P1，2026-11-21；设计 plans/planet-candidates-2026-11.md）
   AI 写回提案制：对话后 AI 生成的候选笔记进这里，人一键采纳（晋升星球笔记）/
   拒绝（保留可反悔）/回滚（已采纳 → 删笔记回候选）。AI 生成内容挂 C5 徽标。 */
import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { API_BASE, authHeaders } from '../../api'
import { SparklesIcon } from '../icons'
import { DiagramMdContent } from '../chat/DiagramBlocks'

type Cand = {
  id: number
  session_id: string
  title: string
  summary: string
  source_refs: string
  suggest_planet: string
  status: string
  create_time: string
}

export default function CandidatePanel({ onChanged, wikiTitles, onWikiLink, onWikiCreate }: {
  onChanged?: () => void
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
}) {
  const [tab, setTab] = useState<'pending' | 'done'>('pending')
  // T46（2026-12-07）：SPA 导航——整页刷新会杀掉聊天页在途流式请求
  const navigate = useNavigate()
  const [pending, setPending] = useState<Cand[]>([])
  const [done, setDone] = useState<Cand[]>([])
  const [busyId, setBusyId] = useState<number | null>(null)
  const [msg, setMsg] = useState('')

  const load = useCallback(() => {
    fetch(`${API_BASE}/planet/candidates?status=pending`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setPending(d?.items || [])).catch(() => {})
    Promise.all([
      fetch(`${API_BASE}/planet/candidates?status=accepted`, { headers: authHeaders() })
        .then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch(`${API_BASE}/planet/candidates?status=rejected`, { headers: authHeaders() })
        .then((r) => (r.ok ? r.json() : null)).catch(() => null),
    ]).then(([a, b]) => setDone([...(a?.items || []), ...(b?.items || [])]))
  }, [])
  useEffect(() => { load() }, [load])

  const act = async (id: number, action: 'accept' | 'reject' | 'rollback') => {
    setBusyId(id)
    setMsg('')
    try {
      const res = await fetch(`${API_BASE}/planet/candidates/${id}/${action}`, {
        method: 'POST', headers: authHeaders(),
      })
      const d = await res.json().catch(() => ({}))
      if (!res.ok) { setMsg(d.detail || '操作失败'); return }
      setMsg(action === 'accept' ? '已采纳——晋升为星球笔记' : action === 'reject' ? '已拒绝（可在已处理中恢复）' : '已回滚——笔记已删除，候选回到待确认')
      load()
      if (action === 'accept' || action === 'rollback') onChanged?.()
    } catch { setMsg('操作失败') }
    finally { setBusyId(null) }
  }

  const viewSources = (c: Cand) => {
    // 深链回来源对话（ChatPage 挂载后消费 sid；source_refs 留作未来精确滚动）
    window.open(`/chat?sid=${c.session_id}`, '_blank')
  }

  const badge = (t: 'AI 生成' | '已采纳' | '已拒绝') => (
    <span style={{
      fontSize: 10, padding: '1px 7px', borderRadius: 999, flexShrink: 0,
      color: t === 'AI 生成' ? 'var(--accent)' : t === '已采纳' ? 'var(--success)' : 'var(--text-muted)',
      border: `1px solid ${t === 'AI 生成' ? 'var(--accent)' : t === '已采纳' ? 'var(--success)' : 'var(--border)'}`,
      background: 'var(--bg-primary)',
    }}>{t}</span>
  )

  const card: React.CSSProperties = {
    background: 'var(--bg-primary)', borderRadius: 12,
    border: '1px solid var(--border)', overflow: 'hidden',
  }

  // 完整内容展开（2026-11-25 用户诉求「看不到完整内容」）：摘要默认两行截断，
  // 点「显示完整内容」展开全文，再点收起
  const [expandedIds, setExpandedIds] = useState<Set<number>>(new Set())
  const toggleExpand = (id: number) => setExpandedIds((prev) => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  })

  const renderItem = (c: Cand) => (
    <div key={c.id} style={{ padding: '12px 16px', borderBottom: '1px solid var(--border-light)' }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <span style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--text-primary)', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {c.title}
        </span>
        {badge('AI 生成')}
        {c.status === 'accepted' && badge('已采纳')}
        {c.status === 'rejected' && badge('已拒绝')}
      </div>
      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 6, lineHeight: 1.7,
        maxHeight: expandedIds.has(c.id) ? undefined : 60,
        overflow: expandedIds.has(c.id) ? 'visible' : 'hidden' }}>
        {/* T32（2026-12-02）：分段渲染——markdown 排版 + mermaid/svg 图表直渲，
            md 符号不再裸露（此前纯文本渲染是「全是符号」的根因） */}
        <SummaryContent summary={c.summary} wikiTitles={wikiTitles}
          onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
      </div>
      {c.summary && c.summary.length > 80 && (
        <button onClick={() => toggleExpand(c.id)}
          style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '2px 0',
                   fontSize: 11, color: 'var(--accent)' }}>
          {expandedIds.has(c.id) ? '收起' : '显示完整内容'}
        </button>
      )}
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 8 }}>
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>建议归属：{c.suggest_planet || '收件箱'}</span>
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{c.create_time}</span>
        <div style={{ flex: 1 }} />
        <button onClick={() => viewSources(c)} disabled={busyId === c.id}
          title="回到来源对话" className="yuan-tip" data-tip="回到来源对话"
          style={{ ...btn, background: 'none', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}>
          查看来源
        </button>
        {c.status === 'pending' && (
          <>
            <button onClick={() => act(c.id, 'reject')} disabled={busyId === c.id}
              style={{ ...btn, background: 'none', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}>
              拒绝
            </button>
            <button onClick={() => act(c.id, 'accept')} disabled={busyId === c.id}
              style={{ ...btn, background: 'var(--accent)', color: '#fff', border: 'none' }}>
              采纳
            </button>
          </>
        )}
        {c.status === 'rejected' && (
          <button onClick={() => act(c.id, 'accept')} disabled={busyId === c.id}
            style={{ ...btn, background: 'var(--accent)', color: '#fff', border: 'none' }}>
            重新采纳
          </button>
        )}
        {c.status === 'accepted' && (
          <button onClick={() => { if (window.confirm('回滚将删除已晋升的星球笔记，候选回到待确认。确定？')) act(c.id, 'rollback') }}
            disabled={busyId === c.id}
            style={{ ...btn, background: 'none', color: 'var(--danger)', border: '1px solid var(--danger)' }}>
            回滚
          </button>
        )}
      </div>
    </div>
  )

  return (
    <div style={card}>
      <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border-light)', display: 'flex', gap: 10, alignItems: 'center' }}>
        <SparklesIcon size={15} style={{ color: 'var(--accent)' }} />
        <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-primary)' }}>对话沉淀候选区</span>
        {pending.length > 0 && (
          <span style={{ fontSize: 11, padding: '1px 8px', borderRadius: 999, color: '#fff', background: 'var(--accent)' }}>{pending.length}</span>
        )}
        <div style={{ flex: 1 }} />
        <button onClick={() => setTab('pending')}
          style={{ ...tabBtn, color: tab === 'pending' ? 'var(--accent)' : 'var(--text-secondary)', borderBottom: tab === 'pending' ? '2px solid var(--accent)' : '2px solid transparent' }}>
          待确认{pending.length > 0 ? ` (${pending.length})` : ''}
        </button>
        <button onClick={() => setTab('done')}
          style={{ ...tabBtn, color: tab === 'done' ? 'var(--accent)' : 'var(--text-secondary)', borderBottom: tab === 'done' ? '2px solid var(--accent)' : '2px solid transparent' }}>
          已处理
        </button>
      </div>
      {msg && <div style={{ padding: '8px 16px', fontSize: 12, color: msg.includes('失败') ? 'var(--danger)' : 'var(--success)', borderBottom: '1px solid var(--border-light)', display: 'flex', alignItems: 'center', gap: 10 }}>
        <span style={{ flex: 1 }}>{msg}</span>
        {msg.includes('已采纳') && (
          <button onClick={() => { navigate('/chat/planet') }}
            style={{ background: 'var(--accent)', color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer', padding: '3px 12px', fontSize: 11.5, fontWeight: 600, flexShrink: 0 }}>
            去知识星球查看
          </button>
        )}
      </div>}
      <div style={{ maxHeight: 340, overflowY: 'auto' }}>
        {tab === 'pending'
          ? (pending.length === 0
            ? <Empty text="暂无待确认候选——对话结束后 AI 会在这里提出笔记建议" />
            : pending.map(renderItem))
          : (done.length === 0
            ? <Empty text="暂无已处理候选" />
            : done.map(renderItem))}
      </div>
    </div>
  )
}

const btn: React.CSSProperties = {
  padding: '5px 12px', borderRadius: 6, fontSize: 12, cursor: 'pointer', flexShrink: 0,
}
const tabBtn: React.CSSProperties = {
  background: 'none', border: 'none', cursor: 'pointer', fontSize: 12.5, padding: '4px 2px',
}
function Empty({ text }: { text: string }) {
  return <div style={{ padding: '22px 16px', textAlign: 'center', fontSize: 12, color: 'var(--text-muted)' }}>{text}</div>
}

/* 候选正文分段渲染（T32，2026-12-02）：DiagramMdContent 统一口径——markdown
   排版 + mermaid/svg 图表直渲 + html 沙箱渲染，md 符号不再裸露；
   T37-C5：候选里的 [[wiki 链接]] 同样可跳转 */
function SummaryContent({ summary, wikiTitles, onWikiLink, onWikiCreate }: {
  summary: string
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
}) {
  return <DiagramMdContent content={summary} wikiTitles={wikiTitles}
    onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
}
