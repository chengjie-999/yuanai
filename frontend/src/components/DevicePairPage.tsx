import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { API_BASE, authHeaders } from '../api'

/* T61-C3 设备码配对页（2026-12-10）：cjyuanai.cn/device——用户在已登录
   网站输入本地 Agent 显示的 6 位配对码，云端绑定该设备到本账号
   （RFC 8628 Device Flow 同款，GitHub CLI 业界共识；方向与安装码相反：
   码从本地长出来，网站只输入一次）。未登录先引导登录。 */
export default function DevicePairPage() {
  const { token } = useAuth()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [ok, setOk] = useState(false)
  const [device, setDevice] = useState<{ device_id: number; machine_name: string } | null>(null)

  const onCode = (v: string) => {
    setMsg('')
    setCode(v.replace(/\D/g, '').slice(0, 6))
  }

  const confirm = async () => {
    if (busy || code.length !== 6) return
    setBusy(true); setMsg('')
    try {
      const res = await fetch(`${API_BASE}/agent/pair/confirm`, {
        method: 'POST', headers: authHeaders(),
        body: JSON.stringify({ code }),
      })
      const d = await res.json().catch(() => ({}))
      if (res.ok && d.ok) {
        setOk(true)
        setDevice({ device_id: d.device_id, machine_name: d.machine_name || '' })
      } else {
        setMsg(d.detail || '配对失败，请检查配对码是否已过期')
      }
    } catch {
      setMsg('网络异常，请稍后重试')
    } finally {
      setBusy(false)
    }
  }

  const page = (
    <div style={{ minHeight: '100vh', background: 'var(--bg-secondary)', padding: '40px 16px', display: 'flex', justifyContent: 'center', alignItems: 'flex-start' }}>
      <div style={{ maxWidth: 420, width: '100%', background: 'var(--bg-primary)', borderRadius: 16, border: '1px solid var(--border)', padding: '36px 32px', marginTop: '6vh' }}>
        <div style={{ fontSize: 19, fontWeight: 700, color: 'var(--text-primary)', textAlign: 'center' }}>绑定本机智能体</div>
        <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', textAlign: 'center', marginTop: 6, lineHeight: 1.7 }}>
          {ok ? null : <>在本机「小元AI Agent」面板里找到 <b>6 位配对码</b>，输入后本机即可为你的账号工作</>}
        </div>

        {!ok ? (
          <>
            <input
              value={code}
              onChange={(e) => onCode(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') confirm() }}
              placeholder="000000"
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              style={{
                width: '100%', marginTop: 22, padding: '14px 10px',
                fontSize: 30, fontWeight: 700, letterSpacing: 14, textAlign: 'center',
                fontFamily: 'monospace', color: 'var(--text-primary)',
                background: 'var(--bg-input)', border: '1px solid var(--border)',
                borderRadius: 10, outline: 'none', boxSizing: 'border-box',
              }}
            />
            <button onClick={confirm} disabled={busy || code.length !== 6}
              style={{
                width: '100%', marginTop: 16, padding: '12px 0', borderRadius: 10,
                background: 'var(--accent)', color: '#fff', border: 'none', cursor: 'pointer',
                fontSize: 15, fontWeight: 600, opacity: (busy || code.length !== 6) ? 0.55 : 1,
              }}>
              {busy ? '绑定中…' : '绑定'}
            </button>
            {msg && <div style={{ marginTop: 12, fontSize: 12.5, color: 'var(--danger)', textAlign: 'center' }}>{msg}</div>}
            <div style={{ marginTop: 18, fontSize: 11.5, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.8 }}>
              配对码 15 分钟内有效 · 输错 5 次自动作废<br />
              找不到码？打开本机托盘图标 → 设置面板 → 账号配对
            </div>
          </>
        ) : (
          <div style={{ textAlign: 'center', marginTop: 24 }}>
            <svg width="46" height="46" viewBox="0 0 24 24" fill="none" stroke="var(--success)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ display: 'inline-block' }}>
              <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
              <polyline points="22 4 12 14.01 9 11.01" />
            </svg>
            <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', marginTop: 10 }}>
              已绑定{device?.machine_name ? `：${device.machine_name}` : ''}
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 6, lineHeight: 1.7 }}>
              本机 Agent 会自动开始运行，稍后即可在对话里委派它执行任务
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 18 }}>
              <Link to="/chat" style={{ padding: '9px 22px', borderRadius: 999, background: 'var(--accent)', color: '#fff', textDecoration: 'none', fontSize: 13.5, fontWeight: 600 }}>
                回到对话
              </Link>
              <Link to="/agent" style={{ padding: '9px 22px', borderRadius: 999, border: '1px solid var(--border)', color: 'var(--text-secondary)', textDecoration: 'none', fontSize: 13.5 }}>
                查看设备
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  )

  if (!token) {
    return (
      <div style={{ minHeight: '100vh', background: 'var(--bg-secondary)', padding: '40px 16px', display: 'flex', justifyContent: 'center', alignItems: 'flex-start' }}>
        <div style={{ maxWidth: 420, width: '100%', background: 'var(--bg-primary)', borderRadius: 16, border: '1px solid var(--border)', padding: '36px 32px', marginTop: '12vh', textAlign: 'center' }}>
          <div style={{ fontSize: 19, fontWeight: 700, color: 'var(--text-primary)' }}>绑定本机智能体</div>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 10, lineHeight: 1.8 }}>
            需要先登录小元AI 账号，配对码会绑定到你的账号
          </div>
          <Link to="/login" style={{
            display: 'inline-block', marginTop: 18, padding: '10px 34px', borderRadius: 999,
            background: 'var(--accent)', color: '#fff', textDecoration: 'none', fontSize: 14, fontWeight: 600,
          }}>
            登录 / 注册
          </Link>
        </div>
      </div>
    )
  }
  return page
}
