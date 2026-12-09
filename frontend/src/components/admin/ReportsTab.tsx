import { useState, useEffect } from 'react'
import { Spinner, Empty, ErrorMsg, Card, btnPrimary, inputStyle, headers, API_BASE, badge } from './shared'
import Modal from '../Modal'
import { DiagramMdContent } from '../chat/DiagramBlocks'

/* 举报工单（C7 投诉举报机制，2026-10-29）：用户气泡举报 → 管理员处理闭环。
   T54（2026-12-09）内容安全扩展：AI 自动审核工单（来源/等级/命中词/自动冻结）+
   误报关单一键解除 + 审核标准文档（仓库 docs/moderation-standards.md 渲染，
   单事实源纪律）。 */
export default function ReportsTab() {
  const [reports, setReports] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')          // ''=全部 pending/handled
  const [handleId, setHandleId] = useState<number | null>(null)
  const [note, setNote] = useState('')
  // 完整内容展开（2026-11-25 用户诉求「看不到完整内容」）：举报原因/内容预览
  // 表格截断显示，点「完整」在本行下方展开全文
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  // 审核标准文档（T54）：点开拉取仓库文档渲染
  const [standardsOpen, setStandardsOpen] = useState(false)
  const [standards, setStandards] = useState('')
  const [standardsLoading, setStandardsLoading] = useState(false)

  const load = () => {
    setError('')
    setLoading(true)
    const q = status ? `?status=${status}` : ''
    fetch(`${API_BASE}/admin/reports${q}`, { headers: headers() })
      .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json() })
      .then((d) => { if (Array.isArray(d)) setReports(d) })
      .catch((e) => setError(`加载举报工单失败: ${e.message}`))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [status])

  const openStandards = () => {
    setStandardsOpen(true); setStandards(''); setStandardsLoading(true)
    fetch(`${API_BASE}/admin/moderation/standards`, { headers: headers() })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d) => setStandards(d.content || ''))
      .catch((e) => setStandards(`审核标准文档加载失败: ${e.message}`))
      .finally(() => setStandardsLoading(false))
  }

  const submitHandle = async () => {
    if (handleId === null || submitting) return
    setSubmitting(true)
    const res = await fetch(`${API_BASE}/admin/reports/${handleId}/handle`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...headers() },
      body: JSON.stringify({ note }),
    })
    setSubmitting(false)
    if (res.ok) { setHandleId(null); setNote(''); load() }
  }

  // T54 误报关单：一键关单 + 该单触发的自动冻结一并解除
  const submitFalsePositive = async (r: any) => {
    if (submitting) return
    if (!window.confirm(`确认该自动审核工单 #${r.id} 为误报？将关闭工单并解除其触发的自动冻结。`)) return
    setSubmitting(true)
    const res = await fetch(`${API_BASE}/admin/reports/${r.id}/false-positive`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...headers() },
      body: JSON.stringify({ note: '' }),
    })
    setSubmitting(false)
    if (res.ok) load()
  }

  // T54 加重冻结：管理员手动覆盖（复用既有 /admin/users/freeze；0 天=解冻也走该端点）
  const submitEscalate = async (r: any) => {
    if (submitting) return
    const days = window.prompt('加重冻结天数（覆盖当前冻结；填 0 = 立即解冻）：', '7')
    if (days === null) return
    const n = Number(days)
    if (!Number.isInteger(n) || n < 0) { window.alert('请输入 0 或正整数天数'); return }
    setSubmitting(true)
    const res = await fetch(`${API_BASE}/admin/users/freeze`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...headers() },
      body: JSON.stringify({ user_id: r.user_id, days: n, reason: n > 0 ? `管理员复核工单 #${r.id} 后加重冻结` : '' }),
    })
    setSubmitting(false)
    if (!res.ok) { window.alert('操作失败，请重试'); return }
    if (n > 0) { const d = await res.json().catch(() => null); window.alert(d?.message || '已加重冻结') }
    load()
  }

  const SOURCE_LABEL: Record<string, string> = { auto_mod: 'AI 自动', auto: '输出审核', user: '用户举报' }
  const SOURCE_COLOR: Record<string, string> = { auto_mod: 'var(--accent)', auto: 'var(--text-muted)', user: 'var(--text-secondary)' }
  const LEVEL_LABEL: Record<number, string> = { 1: '低', 2: '中', 3: '高', 4: '极高' }
  const LEVEL_COLOR: Record<number, string> = { 1: 'var(--text-muted)', 2: 'var(--warning)', 3: 'var(--accent)', 4: 'var(--danger)' }

  const filterChips = [
    { key: '', label: '全部' },
    { key: 'pending', label: '待处理' },
    { key: 'handled', label: '已处理' },
  ]

  return (
    <>
      {error && <ErrorMsg msg={error} onRetry={load} />}
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        {filterChips.map((c) => (
          <button key={c.key} onClick={() => setStatus(c.key)}
            style={{
              padding: '5px 14px', borderRadius: 999, fontSize: 12, cursor: 'pointer',
              border: status === c.key ? '1px solid var(--accent)' : '1px solid var(--border)',
              background: status === c.key ? 'var(--accent-light)' : 'var(--bg-input)',
              color: status === c.key ? 'var(--accent)' : 'var(--text-secondary)',
              transition: 'all 0.15s',
            }}>{c.label}</button>
        ))}
        {/* T54 审核标准文档入口：AI 起草 + 管理员修订（仓库文档单事实源） */}
        <button onClick={openStandards}
          style={{
            marginLeft: 'auto', padding: '5px 14px', borderRadius: 999, fontSize: 12, cursor: 'pointer',
            border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-secondary)',
          }}>
          审核标准
        </button>
      </div>
      {loading ? <Spinner /> : (
        <Card>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead><tr style={{ background: 'var(--bg-tertiary)' }}>
              {['ID', '用户', '来源', '等级', '命中词', '举报原因', '内容预览', '状态', '冻结', '提交时间', '操作'].map((h) => (
                <th key={h} style={{ padding: '10px 14px', textAlign: 'left', fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600, borderBottom: '2px solid var(--border)' }}>{h}</th>
              ))}
            </tr></thead>
            <tbody>
              {reports.length === 0 && <tr><td colSpan={11}><Empty msg="暂无举报工单" /></td></tr>}
              {reports.map((r) => (
                <tr key={r.id} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '10px 14px', color: 'var(--text-muted)', fontSize: 12 }}>{r.id}</td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-primary)' }}>#{r.user_id}</td>
                  <td style={{ padding: '10px 14px' }}>
                    {badge(SOURCE_LABEL[r.source] || r.source, SOURCE_COLOR[r.source] || 'var(--text-muted)')}
                  </td>
                  <td style={{ padding: '10px 14px' }}>
                    {r.level > 0 ? badge(`${LEVEL_LABEL[r.level] || r.level}`, LEVEL_COLOR[r.level] || 'var(--text-muted)') : '—'}
                  </td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-secondary)', maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.hits}>{r.hits || '—'}</td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-primary)', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.reason}>
                    {r.reason}
                    {r.reason && r.reason.length > 12 && (
                      <button onClick={() => setExpandedId(expandedId === r.id ? null : r.id)}
                        style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, marginLeft: 4, fontSize: 11, color: 'var(--accent)' }}>
                        {expandedId === r.id ? '收起' : '完整'}
                      </button>
                    )}
                  </td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-secondary)', maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.content_preview}>{r.content_preview}</td>
                  <td style={{ padding: '10px 14px' }}>
                    {r.status === 'handled' ? badge('已处理', 'var(--success)') : badge('待处理', 'var(--warning)')}
                  </td>
                  <td style={{ padding: '10px 14px' }}>
                    {r.auto_freeze_days > 0 ? badge(`冻 ${r.auto_freeze_days} 天`, 'var(--danger)') : '—'}
                  </td>
                  <td style={{ padding: '10px 14px', color: 'var(--text-muted)', fontSize: 12 }}>{r.created_at?.slice(0, 16)}</td>
                  <td style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>
                    {r.status !== 'handled' && (
                      <button onClick={() => { setHandleId(r.id); setNote('') }} title="处理" aria-label="处理" style={btnPrimary}>处理</button>
                    )}
                    {/* T54：AI 自动审核工单专属——误报关单（含解冻）/ 加重冻结 */}
                    {r.source === 'auto_mod' && r.status !== 'handled' && (
                      <button onClick={() => submitFalsePositive(r)} disabled={submitting}
                        style={{ ...btnPrimary, marginLeft: 6, background: 'var(--bg-input)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}>
                        误报
                      </button>
                    )}
                    {r.source === 'auto_mod' && (
                      <button onClick={() => submitEscalate(r)} disabled={submitting}
                        style={{ ...btnPrimary, marginLeft: 6, background: 'none', color: 'var(--danger)', border: '1px solid var(--danger)' }}>
                        冻结
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {expandedId !== null && (() => {
                const r = reports.find((x) => x.id === expandedId)
                if (!r) return null
                return (
                  <tr style={{ background: 'var(--bg-secondary)' }}>
                    <td colSpan={11} style={{ padding: '12px 16px' }}>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6, fontWeight: 600 }}>举报原因（完整）</div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-primary)', lineHeight: 1.7, marginBottom: 10, whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{r.reason}</div>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6, fontWeight: 600 }}>内容预览（完整）</div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-primary)', lineHeight: 1.7, whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{r.content_preview || '（无内容）'}</div>
                      {r.handler_note && (
                        <>
                          <div style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '10px 0 6px', fontWeight: 600 }}>处理备注</div>
                          <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{r.handler_note}</div>
                        </>
                      )}
                    </td>
                  </tr>
                )
              })()}
            </tbody>
          </table>
        </Card>
      )}

      {handleId !== null && (
        <Modal open title={`处理举报 #${handleId}`} onClose={() => { if (!submitting) setHandleId(null) }}>
          <div style={{ minWidth: 340 }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>处理备注（留档）</div>
            <textarea value={note} onChange={(e) => setNote(e.target.value.slice(0, 500))}
              placeholder="如：已下架违规内容 / 已核实为误报"
              rows={3}
              style={{ ...inputStyle, width: '100%', resize: 'vertical' }} />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 16 }}>
              <button onClick={() => setHandleId(null)} disabled={submitting}
                style={{ background: 'none', border: '1px solid var(--border)', borderRadius: 6, padding: '7px 16px', cursor: 'pointer', fontSize: 13, color: 'var(--text-primary)' }}>
                取消
              </button>
              <button onClick={submitHandle} disabled={submitting}
                style={{ ...btnPrimary, opacity: submitting ? 0.55 : 1, cursor: submitting ? 'default' : 'pointer' }}>
                {submitting ? '处理中...' : '确认处理'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* T54 审核标准文档（AI 起草 + 管理员修订，仓库 docs/moderation-standards.md 单事实源） */}
      {standardsOpen && (
        <Modal open title="内容审核标准" onClose={() => setStandardsOpen(false)} width={760}>
          <div style={{ maxHeight: '65vh', overflowY: 'auto', padding: '4px 8px' }}>
            {standardsLoading ? <Spinner /> : <DiagramMdContent content={standards} />}
          </div>
        </Modal>
      )}
    </>
  )
}
