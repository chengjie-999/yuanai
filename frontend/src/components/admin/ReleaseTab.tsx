/* 版本发布页（T28 灰度发布，2026-11-28）——管理员先行验收后放量。
   状态卡：stable（全体用户）/ next（待验收）+ 发布历史；
   按钮：验收通过放量 / 退回旧版（confirm 防误触）。 */
import { useEffect, useState } from 'react'
import { Card, API_BASE, headers, safeJson } from './shared'

type ReleaseState = {
  stable: string
  next: string
  pending_review: boolean
  history: { action: string; version: string; username: string; time: string }[]
}

export default function ReleaseTab({ onReleased }: { onReleased?: () => void }) {
  const [st, setSt] = useState<ReleaseState | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')

  const load = async () => {
    try {
      const res = await fetch(`${API_BASE}/admin/release`, { headers: headers() })
      const data = await safeJson(res)
      if (res.ok) setSt(data)
      else setMsg(data?.detail || '读取失败')
    } catch { setMsg('网络错误') }
  }
  useEffect(() => { load() }, [])

  const act = async (action: 'promote' | 'rollback') => {
    setBusy(true); setMsg('')
    try {
      const res = await fetch(`${API_BASE}/admin/release/${action}`, { method: 'POST', headers: headers() })
      const data = await safeJson(res)
      if (res.ok) { setMsg(data?.message || '操作成功'); await load(); onReleased?.() }
      else setMsg(data?.detail || '操作失败')
    } catch { setMsg('网络错误') } finally { setBusy(false) }
  }

  const promote = () => {
    if (window.confirm(`确认放量版本 ${st?.next} 给全体用户？（当前用户版本 ${st?.stable}）`)) act('promote')
  }
  const rollback = () => {
    if (window.confirm(`确认退回旧版 ${st?.stable}？（回滚到放量前备份）`)) act('rollback')
  }

  const badge = (t: string, color: string) => (
    <span style={{ fontSize: 11, padding: '2px 10px', borderRadius: 999, color, background: `${color}1a`, border: `1px solid ${color}`, flexShrink: 0 }}>
      {t}
    </span>
  )

  return (
    <div>
      <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--text-primary)', marginBottom: 12 }}>版本发布</div>
      {msg && <div style={{ marginBottom: 10, fontSize: 12.5, color: msg.includes('失败') ? 'var(--danger)' : 'var(--success)' }}>{msg}</div>}
      {!st && !msg && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--text-muted)' }}>加载中…</div></Card>}
      {st && (
        <>
          <Card>
            <div style={{ padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 200 }}>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>全体用户当前版本</div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)', marginTop: 2 }}>
                    {st.stable} {badge('stable', 'var(--success)')}
                  </div>
                </div>
                <div style={{ flex: 1, minWidth: 200 }}>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>待验收新版本</div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: st.pending_review ? 'var(--warning)' : 'var(--text-primary)', marginTop: 2 }}>
                    {st.next} {st.pending_review ? badge('待验收', 'var(--warning)') : badge('已一致', 'var(--text-muted)')}
                  </div>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <button onClick={promote} disabled={busy || !st.pending_review}
                  style={{ padding: '8px 20px', borderRadius: 8, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13, fontWeight: 600, cursor: st.pending_review && !busy ? 'pointer' : 'not-allowed', opacity: st.pending_review && !busy ? 1 : 0.5 }}>
                  验收通过 · 放量全体用户
                </button>
                <button onClick={rollback} disabled={busy}
                  style={{ padding: '8px 20px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-secondary)', fontSize: 13, fontWeight: 600, cursor: busy ? 'not-allowed' : 'pointer' }}>
                  退回旧版
                </button>
              </div>
            </div>
          </Card>
          <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-primary)', margin: '16px 0 10px' }}>发布历史</div>
          <Card>
            {(st.history || []).length === 0
              ? <div style={{ padding: 20, fontSize: 13, color: 'var(--text-muted)' }}>暂无记录</div>
              : (st.history || []).map((h, i) => (
                <div key={i} style={{ display: 'flex', gap: 12, alignItems: 'center', padding: '10px 16px', borderBottom: i === st.history.length - 1 ? 'none' : '1px solid var(--border-light)' }}>
                  <span style={{ fontSize: 12, fontWeight: 600, color: h.action === 'promote' ? 'var(--success)' : 'var(--warning)', width: 56, flexShrink: 0 }}>
                    {h.action === 'promote' ? '放量' : '回滚'}
                  </span>
                  <span style={{ fontSize: 12.5, color: 'var(--text-primary)', flex: 1 }}>{h.version}</span>
                  <span style={{ fontSize: 11.5, color: 'var(--text-muted)', flexShrink: 0 }}>{h.username} · {h.time}</span>
                </div>
              ))}
          </Card>
        </>
      )}
    </div>
  )
}
