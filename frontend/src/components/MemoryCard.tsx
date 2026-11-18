import { useState, useEffect } from 'react'
import { fetchMemory, saveMemory, deleteMemoryLine, listSessions, type MemoryEntry } from '../api'
import { EditIcon, TrashIcon } from './icons'
import Modal from './Modal'

/* 设置页「我的记忆」卡 — 透明可编辑的长期记忆（每行一条事实，随时可改可删）。
   T6 P0（2026-11-18 知识星球大融合愿景）：条目带来源行（来源类型/时间/
   会话标题）——「记忆是 AI 的工作笔记」透明化；有会话来源的可点回对话
   （/chat?sid= 深链，ChatPage 挂载时打开对应会话） */

const C = {
  card: { background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' } as const,
  title: { fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', padding: '16px 20px', borderBottom: '1px solid var(--border-light)' } as const,
  sub: { fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 } as const,
  row: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', borderBottom: '1px solid var(--border-light)', gap: 16 } as const,
  hint: { fontSize: 11, color: 'var(--text-muted)', marginTop: 2 } as const,
  btn: { padding: '6px 14px', borderRadius: 6, border: '1px solid var(--border)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 12.5, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 5 } as const,
  btnPrimary: { padding: '8px 18px', borderRadius: 6, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13, fontWeight: 500, cursor: 'pointer' } as const,
}

// 来源类型 → 中文标签（facts.jsonl v3 source 字段）
const SOURCE_LABELS: Record<string, string> = {
  fold: '对话整理', edit: '手动编辑', legacy: '早期数据',
  auto_organize: '自动整理', memory_tool: '对话中记录', agent: '本机 Agent',
}

export default function MemoryCard() {
  const [memory, setMemory] = useState('')
  const [count, setCount] = useState(0)
  const [maxItems, setMaxItems] = useState(100)
  const [maxChars, setMaxChars] = useState(2000)
  const [entries, setEntries] = useState<MemoryEntry[]>([])
  const [sessionTitles, setSessionTitles] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [msg, setMsg] = useState('')
  const [msgErr, setMsgErr] = useState(false)
  const [saving, setSaving] = useState(false)

  const refresh = () => {
    fetchMemory().then(d => {
      setMemory(d.memory)
      setCount(d.count)
      setMaxItems(d.max_items)
      setMaxChars(d.max_chars)
      setEntries(d.entries || [])
    })
  }

  useEffect(() => { refresh() }, [])
  // T6 P0：会话标题映射（来源行显示 + 可点回对话的标题工具提示）
  useEffect(() => {
    listSessions().then((list: any[]) => {
      const map: Record<string, string> = {}
      for (const s of Array.isArray(list) ? list : []) {
        if (s?.session_id) map[s.session_id] = s.title || '对话'
      }
      setSessionTitles(map)
    }).catch(() => {})
  }, [])

  const entryOf = (text: string): MemoryEntry | undefined =>
    entries.find((e) => e.text === text)

  const sourceLine = (text: string) => {
    const e = entryOf(text)
    if (!e) return null
    const label = SOURCE_LABELS[e.source] || (e.source || '来源未知')
    const date = (e.created_at || '').slice(0, 10)
    const title = e.session_id ? (sessionTitles[e.session_id] || '对话') : ''
    return (
      <span style={{ fontSize: 10.5, color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        {label}{date && ` · ${date}`}
        {e.session_id && (
          <a href={`/chat?sid=${e.session_id}`} title={title || '查看来源对话'}
            style={{ color: 'var(--accent)', textDecoration: 'none', fontSize: 10.5 }}
            onClick={(ev) => ev.stopPropagation()}>
            查看对话
          </a>
        )}
        {e.turn > 0 && ` · 第 ${e.turn} 轮`}
      </span>
    )
  }

  const openEdit = () => {
    setDraft(memory)
    setMsg('')
    setMsgErr(false)
    setEditing(true)
  }

  const doSave = async (text: string) => {
    setSaving(true)
    setMsgErr(false)
    setMsg('')
    const r = await saveMemory(text)
    setSaving(false)
    if (!r.ok) {
      setMsgErr(true)
      setMsg(r.detail || '保存失败')
      return false
    }
    // 以服务端归一化后的文本刷新（透明：所见即所存）
    setMemory(r.memory ?? text)
    setCount(r.count ?? 0)
    setEditing(false)
    return true
  }

  const doClear = () => {
    if (window.confirm('确定清空全部记忆吗？小元将忘记所有关于你的信息。')) {
      doSave('')
    }
  }

  // 单条删除：文本定位（后端精确匹配 → 唯一子串匹配，多条命中不误删）
  const doDeleteLine = async (line: string) => {
    if (!window.confirm(`删除这条记忆？\n「${line}」`)) return
    setMsg('')
    setMsgErr(false)
    const r = await deleteMemoryLine(line)
    if (!r.ok) {
      alert(r.detail || '删除失败，请稍后重试')
      return
    }
    setMemory(r.memory ?? '')
    setCount(r.count ?? 0)
  }

  const lines = memory ? memory.split('\n').filter(l => l.trim()) : []

  const editPanel = (
    <Modal open={editing} mode="right" title="编辑我的记忆"
      onClose={() => !saving && setEditing(false)}
      footer={<>
        <button onClick={() => !saving && setEditing(false)}
          style={{ padding: '10px 24px', borderRadius: 6, border: '1px solid var(--border)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 14, cursor: 'pointer' }}>取消</button>
        <button onClick={() => doSave(draft)} disabled={saving}
          style={{ ...C.btnPrimary, fontSize: 14, padding: '10px 24px', opacity: saving ? 0.6 : 1 }}>保存</button>
      </>}>
      <textarea value={draft} onChange={e => setDraft(e.target.value)}
        style={{ width: '100%', minHeight: 320, boxSizing: 'border-box', padding: '12px 14px', borderRadius: 8, border: '1px solid var(--border)', fontSize: 13.5, lineHeight: 1.7, outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)', resize: 'vertical', fontFamily: 'inherit' }}
        placeholder={'每行一条事实，例如：\n用户是数据分析师，常用 pandas\n用户怕辣，不吃香菜\n在做一个关于跨境电商的项目'} />
      <div style={C.hint}>
        删除某一行 = 让小元忘记这条；共 {draft ? draft.split('\n').filter(l => l.trim()).length : 0} 条 · {draft.length}/{maxChars} 字（上限 {maxItems} 条 / {maxChars} 字）
      </div>
      {msg && (
        <div style={{ fontSize: 13, color: msgErr ? 'var(--danger)' : 'var(--success)', marginTop: 12, padding: '8px 12px', borderRadius: 6, background: msgErr ? 'rgba(244,71,71,0.08)' : 'rgba(106,153,85,0.08)' }}>{msg}</div>
      )}
    </Modal>
  )

  return (
    <div style={C.card}>
      <div style={C.title}>
        我的记忆
        <span style={C.sub}>　小元在对话中记住的关于你的信息（每行一条，随时可改可删）</span>
      </div>
      {lines.length === 0 ? (
        <div style={{ padding: '28px 20px', textAlign: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
          还没有记忆。在对话里说「记住……」，小元就会记在这里
        </div>
      ) : (
        <div style={{ padding: '12px 20px 4px' }}>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 8 }}>
            共 {count} 条 · {memory.length}/{maxChars} 字
          </div>
          <ul style={{ margin: 0, padding: 0, fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.9, listStyle: 'none' }}>
            {lines.map((l, i) => (
              <li key={i} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '5px 0', borderBottom: '1px solid var(--border-light)' }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--hover-bg)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={l}>{l}</div>
                  {sourceLine(l)}
                </div>
                <button onClick={() => doDeleteLine(l)} className="yuan-tip" data-tip="删除这条记忆" aria-label="删除这条记忆"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '3px 5px', lineHeight: 1, opacity: 0.6, transition: 'opacity 0.15s', display: 'flex', alignItems: 'center', flexShrink: 0 }}
                  onMouseEnter={(e) => { e.currentTarget.style.opacity = '1'; e.currentTarget.style.color = 'var(--danger)' }}
                  onMouseLeave={(e) => { e.currentTarget.style.opacity = '0.6'; e.currentTarget.style.color = 'var(--text-muted)' }}
                ><TrashIcon size={12} /></button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div style={{ ...C.row, borderBottom: 'none', paddingTop: lines.length === 0 ? 12 : 10 }}>
        <div style={C.hint}>AI 自动整理的事实也会写到这里</div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={openEdit} style={C.btn} className="yuan-tip" data-tip="修改或删除记忆" aria-label="编辑记忆">
            <EditIcon size={13} /> 编辑
          </button>
          {lines.length > 0 && (
            <button onClick={doClear} style={{ ...C.btn, color: 'var(--danger)', borderColor: 'transparent' }} className="yuan-tip" data-tip="清空全部记忆" aria-label="清空记忆">
              <TrashIcon size={13} /> 清空
            </button>
          )}
        </div>
      </div>
      {editPanel}
    </div>
  )
}
