/* 充值中心页（宿主）——充值流程在可复用组件 RechargePanel（2026-11-06 用户拍板
   「充值页面做成独立的，以后其他地方充值也可以复用」：欠费弹窗/定制服务下单
   等场景直接 <RechargePanel /> 挂载）。本页 = 账户额度卡 + 订阅卡（0039） + RechargePanel。 */
import { useState, useEffect } from 'react'
import { API_BASE, authHeaders } from '../api'
import { useIsMobile } from '../hooks/useIsMobile'
import RechargePanel from './RechargePanel'
import Modal from './Modal'

const C = {
  card: { background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' } as const,
  title: { fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', padding: '16px 20px', borderBottom: '1px solid var(--border-light)' } as const,
}

export default function BillingPage() {
  const isMobile = useIsMobile()
  const [cost, setCost] = useState<any>(null)
  const [sub, setSub] = useState<any>(null)
  const [buying, setBuying] = useState<any>(null)   // 确认购买中的档位
  const [buyMsg, setBuyMsg] = useState('')
  const [buyBusy, setBuyBusy] = useState(false)

  const loadCost = () => {
    fetch(`${API_BASE}/auth/cost`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null)).then(setCost).catch(() => {})
  }
  const loadSub = () => {
    fetch(`${API_BASE}/auth/subscriptions`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null)).then(setSub).catch(() => {})
  }
  useEffect(() => { loadCost(); loadSub() }, [])

  const doPurchase = async () => {
    if (!buying) return
    setBuyBusy(true)
    setBuyMsg('')
    try {
      const res = await fetch(`${API_BASE}/auth/subscriptions/purchase`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ plan: buying.key }),
      })
      const d = await res.json().catch(() => ({}))
      if (!res.ok) {
        setBuyMsg(res.status === 402 ? `${d.detail}——请先在本页充值` : (d.detail || '购买失败'))
        return
      }
      setBuying(null)
      setBuyMsg('订阅已生效')
      loadSub(); loadCost()
    } catch { setBuyMsg('购买失败，请重试') }
    finally { setBuyBusy(false) }
  }

  const balance = cost ? cost.paid - cost.billed_total : 0
  const owe = balance < 0
  const fmt = (v: number) => (Math.abs(v) < 0.0001 ? '¥0.00' : `${v < 0 ? '-' : ''}¥${Math.abs(v) >= 0.01 ? Math.abs(v).toFixed(2) : String(Number(Math.abs(v).toPrecision(2)))}`)
  const active = sub?.active || null

  return (
    <div style={{ height: '100%', overflowY: 'auto', background: 'var(--bg-secondary)', padding: isMobile ? '16px 12px' : '28px 20px 40px', display: 'flex' }}>
      {/* margin auto 居中：flex justifyContent:center 内容溢出时上下裁剪滚不到底 */}
      <div style={{ maxWidth: 560, width: '100%', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 16 }}>
        {/* 账户额度 */}
        <div style={C.card}>
          <div style={C.title}>账户额度</div>
          <div style={{ padding: '20px 24px', textAlign: 'center' }}>
            <div style={{ fontSize: 30, fontWeight: 800, color: owe ? 'var(--danger)' : 'var(--success)' }}>
              {cost ? fmt(balance) : '—'}
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 6 }}>
              {owe
                ? `欠费（满 ¥${cost?.arrears_limit ?? 11} 将限制聊天）——充值后立即恢复`
                : '余额充足，消费按使用量自动扣减（计费价 = 成本 × 1.8）'}
            </div>
          </div>
        </div>

        {/* 订阅（0039）：active 时脚本调用优先消耗订阅额度，超额/过期回落按次 */}
        <div style={C.card}>
          <div style={C.title}>订阅</div>
          {active && (
            <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border-light)', display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
              <span style={{ fontSize: 12, padding: '2px 10px', borderRadius: 999, color: 'var(--success)', background: 'var(--success-soft)' }}>生效中</span>
              <span style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--text-primary)' }}>{active.plan_name}</span>
              <span style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
                剩余 {active.included_calls - active.calls_used} 次调用
              </span>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                {/* T23-P1：后端已存北京墙钟——直接切片显示（toLocaleDateString
                    按浏览者本地时区解析 naive 时间，非 +8 用户会偏） */}
                {(active.expire_time || '').slice(0, 10)} 到期
              </span>
            </div>
          )}
          <div style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {(sub?.tiers || []).map((t: any) => (
              <div key={t.key} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 14px', borderRadius: 10, border: '1px solid var(--border)', background: 'var(--bg-input)' }}>
                <div style={{ flex: 1 }}>
                  <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-primary)' }}>{t.name}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 3 }}>
                    {t.included_calls} 次脚本调用 · {t.duration_days} 天
                  </div>
                </div>
                <div style={{ fontSize: 16, fontWeight: 800, color: 'var(--accent)' }}>¥{t.price}</div>
                <button onClick={() => setBuying(t)} disabled={buyBusy}
                  style={{ padding: '8px 16px', borderRadius: 8, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13, fontWeight: 600, cursor: buyBusy ? 'not-allowed' : 'pointer', opacity: buyBusy ? 0.6 : 1 }}>
                  {active ? '续费' : '购买'}
                </button>
              </div>
            ))}
            {(!sub?.tiers || sub.tiers.length === 0) && (
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)', textAlign: 'center', padding: '8px 0' }}>暂无订阅档位</div>
            )}
            {buyMsg && <div style={{ fontSize: 12.5, color: buyMsg.includes('不足') || buyMsg.includes('失败') ? 'var(--danger)' : 'var(--success)' }}>{buyMsg}</div>}
          </div>
        </div>

        {/* 可复用充值面板 */}
        <RechargePanel />
      </div>

      {/* 购买确认（金额操作先确认；余额不足引导充值） */}
      <Modal open={!!buying} title="确认订阅" onClose={() => !buyBusy && setBuying(null)} width={400}>
        {buying && (
          <div style={{ padding: '8px 4px', display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ fontSize: 13.5, color: 'var(--text-primary)' }}>
              购买「{buying.name}」——从余额扣除 <b style={{ color: 'var(--accent)' }}>¥{buying.price}</b>
              （当前余额 {cost ? fmt(balance) : '—'}）
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
              {buying.included_calls} 次脚本调用 · {buying.duration_days} 天；已有订阅则到期顺延 + 额度累加。
            </div>
            {buyMsg && <div style={{ fontSize: 12.5, color: 'var(--danger)' }}>{buyMsg}</div>}
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <button onClick={() => setBuying(null)} disabled={buyBusy}
                style={{ padding: '8px 18px', borderRadius: 8, border: '1px solid var(--border)', background: 'none', color: 'var(--text-secondary)', fontSize: 13.5, cursor: 'pointer' }}>
                取消
              </button>
              <button onClick={doPurchase} disabled={buyBusy}
                style={{ padding: '8px 22px', borderRadius: 8, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13.5, fontWeight: 600, cursor: buyBusy ? 'not-allowed' : 'pointer', opacity: buyBusy ? 0.6 : 1 }}>
                {buyBusy ? '购买中…' : '确认购买'}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
