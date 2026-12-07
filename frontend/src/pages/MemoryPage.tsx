import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { authHeaders, headers, API_BASE, safeJson } from '../api'
import { ErrorBoundary } from '../components/ErrorBoundary'

/* 智能体记忆页（T30 P1-9，2026-12-01；方案 agent-relations-2026-11 §5.4）：
   分层记忆第二层（agent 私有层）的网页管理面——按 agent 分组查看/编辑/
   删除主题；统筹可读全部索引做委派决策（云端权威，本地 Agent 缓存离线可读）。
   ?agent=orchestrator|claude|automation 深链锚定分组（执行窗口记忆入口）。 */

type AgentOverview = { agent: string; label: string; topics: number; total_bytes: number; hits: number; updated_at: string }
type TopicRow = { slug: string; summary: string; bytes: number; chars: number; hit_count: number; last_hit: string; updated_at: string }
type AgentDetail = { agent: string; label: string; index: string[]; topics: TopicRow[] }

const AGENT_ORDER = ['orchestrator', 'claude', 'automation'] as const
const AGENT_LABELS: Record<string, string> = { orchestrator: '统筹', claude: 'Claude Code', automation: '自动化' }
const AGENT_COLORS: Record<string, string> = { orchestrator: '#2563eb', claude: '#d97757', automation: '#e65100' }

const fmtBytes = (n: number): string => (n >= 1024 ? `${(n / 1024).toFixed(1)} KB` : `${n} B`)
const fmtTime = (t: string): string => (t ? t.slice(5, 16).replace('T', ' ') : '—')

/* 图标（内联 SVG，零图标库） */
const PlusIcon = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
)
const EditIcon = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" /></svg>
)
const TrashIcon = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6" /></svg>
)
const ChevronIcon = ({ open }: { open: boolean }) => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }}><path d="m9 18 6-6-6-6" /></svg>
)

export default function MemoryPage() {
  const [overview, setOverview] = useState<AgentOverview[]>([])
  const [agent, setAgent] = useState<string>(() => {
    const p = new URLSearchParams(window.location.search).get('agent') || ''
    return AGENT_ORDER.includes(p as any) ? p : 'orchestrator'
  })
  const [detail, setDetail] = useState<AgentDetail | null>(null)
  const [openSlug, setOpenSlug] = useState('')          // 展开正文的主题
  const [topicTexts, setTopicTexts] = useState<Record<string, string>>({})  // 展开时懒加载的正文
  const [editing, setEditing] = useState<string | null>(null)  // 编辑中主题（null 且 creating=true = 新建）
  const [creating, setCreating] = useState(false)
  const [draftSlug, setDraftSlug] = useState('')
  const [draftText, setDraftText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const loadOverview = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/chat/memory/agents`, { headers: authHeaders() })
      const d = await safeJson(res)
      if (Array.isArray(d?.agents)) setOverview(d.agents)
    } catch { /* 静默 */ }
  }, [])

  const loadDetail = useCallback(async (a: string) => {
    try {
      const res = await fetch(`${API_BASE}/chat/memory/${encodeURIComponent(a)}`, { headers: authHeaders() })
      if (!res.ok) return
      const d = await safeJson(res)
      if (d?.agent) setDetail(d)
    } catch { /* 静默 */ }
  }, [])

  useEffect(() => { loadOverview() }, [loadOverview])
  useEffect(() => { setDetail(null); setOpenSlug(''); setEditing(null); setCreating(false); setTopicTexts({}); loadDetail(agent) }, [agent, loadDetail])

  const toggleOpen = async (slug: string) => {
    if (openSlug === slug) { setOpenSlug(''); return }
    setOpenSlug(slug)
    if (!(slug in topicTexts)) {
      try {
        const res = await fetch(`${API_BASE}/chat/memory/${encodeURIComponent(agent)}/${encodeURIComponent(slug)}`, { headers: authHeaders() })
        if (res.ok) {
          const d = await safeJson(res)
          if (d?.text) setTopicTexts((m) => ({ ...m, [slug]: d.text }))
        }
      } catch { /* 静默 */ }
    }
  }

  const switchAgent = (a: string) => {
    setAgent(a)
    const url = new URL(window.location.href)
    url.searchParams.set('agent', a)
    window.history.replaceState({}, '', url.pathname + url.search)
  }

  const save = async () => {
    const slug = (editing || draftSlug).trim()
    const text = draftText.trim()
    if (!slug || !text) { setErr('主题名和内容都要填写'); return }
    if (slug.length > 40) { setErr('主题名最多 40 字'); return }
    if (text.length > 2000) { setErr('内容最多 2000 字'); return }
    setBusy(true); setErr('')
    try {
      const res = await fetch(`${API_BASE}/chat/memory/${encodeURIComponent(agent)}/${encodeURIComponent(slug)}`,
        { method: 'PUT', headers: headers(), body: JSON.stringify({ text }) })
      const d = await safeJson(res)
      if (!res.ok) { setErr(d?.detail || '保存失败'); return }
      setEditing(null); setCreating(false); setDraftSlug(''); setDraftText('')
      setTopicTexts((m) => { const n = { ...m }; delete n[slug]; return n })
      await loadDetail(agent); await loadOverview()
    } catch { setErr('保存失败，请重试') } finally { setBusy(false) }
  }

  const del = async (slug: string) => {
    if (!window.confirm(`删除主题「${slug}」？该智能体将不再记得这些内容。`)) return
    try {
      const res = await fetch(`${API_BASE}/chat/memory/${encodeURIComponent(agent)}/${encodeURIComponent(slug)}`,
        { method: 'DELETE', headers: authHeaders() })
      if (!res.ok) { const d = await safeJson(res); setErr(d?.detail || '删除失败'); return }
      if (openSlug === slug) setOpenSlug('')
      setTopicTexts((m) => { const n = { ...m }; delete n[slug]; return n })
      await loadDetail(agent); await loadOverview()
    } catch { setErr('删除失败，请重试') }
  }

  const startEdit = async (slug: string) => {
    setErr('')
    try {
      const res = await fetch(`${API_BASE}/chat/memory/${encodeURIComponent(agent)}/${encodeURIComponent(slug)}`, { headers: authHeaders() })
      if (!res.ok) { setErr('读取失败'); return }
      const d = await safeJson(res)
      setEditing(slug); setDraftText(d?.text || '')
    } catch { setErr('读取失败') }
  }

  const ov = overview.find((o) => o.agent === agent)

  return (
    <ErrorBoundary>
      <div style={{ background: 'var(--bg-secondary)', minHeight: '100dvh', padding: '24px 16px', display: 'flex', justifyContent: 'center' }}>
        <div style={{ maxWidth: 720, width: '100%', display: 'flex', flexDirection: 'column', gap: 14 }}>
          {/* 标题 + 分组 tabs */}
          <div>
            <div style={{ fontSize: 18, fontWeight: 700, color: 'var(--text-primary)' }}>智能体记忆</div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 3 }}>
              每个智能体一份工作记忆；统筹能读全部索引做委派决策（云端保存，本机 Agent 离线也能读缓存）
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {AGENT_ORDER.map((a) => {
              const o = overview.find((x) => x.agent === a)
              const active = agent === a
              return (
                <button key={a} onClick={() => switchAgent(a)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 6, padding: '7px 14px', borderRadius: 999,
                    border: `1px solid ${active ? AGENT_COLORS[a] : 'var(--border)'}`,
                    background: active ? 'var(--bg-primary)' : 'var(--bg-primary)',
                    color: active ? AGENT_COLORS[a] : 'var(--text-secondary)',
                    fontWeight: 600, fontSize: 13, cursor: 'pointer',
                  }}>
                  <span style={{ width: 7, height: 7, borderRadius: '50%', background: AGENT_COLORS[a], display: 'inline-block' }} />
                  {AGENT_LABELS[a]}
                  {o ? <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-muted)' }}>{o.topics} 主题</span> : null}
                </button>
              )
            })}
          </div>

          {/* 分组概览 */}
          {ov && (
            <div style={{ fontSize: 12, color: 'var(--text-muted)', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
              <span>{ov.topics} 个主题</span>
              <span>{fmtBytes(ov.total_bytes)}</span>
              <span>被引用 {ov.hits} 次</span>
              <span>最近更新 {fmtTime(ov.updated_at)}</span>
            </div>
          )}

          {/* 主题列表 */}
          <div style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' }}>
            <div style={{ display: 'flex', alignItems: 'center', padding: '12px 16px', borderBottom: '1px solid var(--border-light)' }}>
              <span style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>
                {AGENT_LABELS[agent]} 的工作记忆
              </span>
              <div style={{ flex: 1 }} />
              <button onClick={() => { setErr(''); setCreating(true); setDraftSlug(''); setDraftText('') }}
                title="新建主题" aria-label="新建主题"
                style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '5px 12px', borderRadius: 8,
                  background: 'var(--accent)', color: '#fff', border: 'none', cursor: 'pointer', fontSize: 12.5, fontWeight: 600 }}>
                <PlusIcon /> 新建主题
              </button>
            </div>

            {creating && (
              <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-secondary)' }}>
                <input value={draftSlug} onChange={(e) => setDraftSlug(e.target.value)} placeholder="主题名（如：用户偏好，最多 40 字）" maxLength={40}
                  style={{ width: '100%', boxSizing: 'border-box', padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)',
                    background: 'var(--bg-primary)', color: 'var(--text-primary)', fontSize: 13, marginBottom: 8 }} />
                <textarea value={draftText} onChange={(e) => setDraftText(e.target.value)} placeholder="这条记忆的内容（最多 2000 字）" rows={5} maxLength={2000}
                  style={{ width: '100%', boxSizing: 'border-box', padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)',
                    background: 'var(--bg-primary)', color: 'var(--text-primary)', fontSize: 13, resize: 'vertical', fontFamily: 'inherit' }} />
                <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
                  <button onClick={() => { setCreating(false); setErr('') }} style={{ padding: '5px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'none', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 12.5 }}>取消</button>
                  <button onClick={save} disabled={busy} style={{ padding: '5px 14px', borderRadius: 8, background: 'var(--accent)', color: '#fff', border: 'none', cursor: 'pointer', fontSize: 12.5, fontWeight: 600 }}>{busy ? '保存中…' : '保存'}</button>
                </div>
              </div>
            )}

            {err && <div style={{ padding: '8px 16px', fontSize: 12, color: 'var(--danger)', borderBottom: '1px solid var(--border-light)' }}>{err}</div>}

            {detail && detail.topics.length === 0 && !creating && (
              <div style={{ padding: '28px 16px', textAlign: 'center', fontSize: 13, color: 'var(--text-muted)', lineHeight: 2 }}>
                {AGENT_LABELS[agent]}还没有工作记忆。<br />
                它学到的偏好、项目约定、常用做法都可以沉淀到这里，点右上「新建主题」写第一条。
              </div>
            )}

            {detail?.topics.map((t) => {
              const isOpen = openSlug === t.slug
              const isEditing = editing === t.slug
              return (
                <div key={t.slug} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 16px', cursor: 'pointer' }}
                    onClick={() => toggleOpen(t.slug)}>
                    <ChevronIcon open={isOpen} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.slug}</div>
                      <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.summary}</div>
                    </div>
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>{t.chars} 字</span>
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }} title="被智能体引用的次数">引用 {t.hit_count}</span>
                    <button onClick={(e) => { e.stopPropagation(); startEdit(t.slug) }} title="编辑" aria-label={`编辑 ${t.slug}`}
                      style={{ border: 'none', background: 'none', color: 'var(--text-secondary)', cursor: 'pointer', padding: 4, flexShrink: 0 }}>
                      <EditIcon />
                    </button>
                    <button onClick={(e) => { e.stopPropagation(); del(t.slug) }} title="删除" aria-label={`删除 ${t.slug}`}
                      style={{ border: 'none', background: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: 4, flexShrink: 0 }}>
                      <TrashIcon />
                    </button>
                  </div>
                  {isEditing && (
                    <div style={{ padding: '8px 16px 12px', background: 'var(--bg-secondary)' }}>
                      <textarea value={draftText} onChange={(e) => setDraftText(e.target.value)} rows={5} maxLength={2000}
                        style={{ width: '100%', boxSizing: 'border-box', padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)',
                          background: 'var(--bg-primary)', color: 'var(--text-primary)', fontSize: 13, resize: 'vertical', fontFamily: 'inherit' }} />
                      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
                        <button onClick={() => { setEditing(null); setErr('') }} style={{ padding: '5px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'none', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 12.5 }}>取消</button>
                        <button onClick={save} disabled={busy} style={{ padding: '5px 14px', borderRadius: 8, background: 'var(--accent)', color: '#fff', border: 'none', cursor: 'pointer', fontSize: 12.5, fontWeight: 600 }}>{busy ? '保存中…' : '保存'}</button>
                      </div>
                    </div>
                  )}
                  {isOpen && !isEditing && (
                    <div style={{ padding: '4px 16px 12px 36px' }}>
                      <pre style={{ margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontFamily: 'inherit',
                        fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.8, maxHeight: 260, overflow: 'auto' }}>
                        {topicTexts[t.slug] || '加载中…'}
                      </pre>
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {/* 共享层入口 */}
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.8 }}>
            共享记忆（所有智能体都能读的用户偏好）在{' '}
            <Link to="/settings" style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>设置 → 我的记忆</Link>{' '}
            管理；智能体对话中会按索引自动引用这里的主题。
          </div>
        </div>
      </div>
    </ErrorBoundary>
  )
}
