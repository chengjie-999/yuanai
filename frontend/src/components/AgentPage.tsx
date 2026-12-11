import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { API_BASE, headers, safeJson, authHeaders, getToken } from '../api'
import { SUB_AGENTS } from '../config/agents'
import { ErrorBoundary } from './ErrorBoundary'
import ScreenMonitorCard from './agent/ScreenMonitor'

/* 我的用量卡（2026-10-30）：用户本人 API 成本展示——只展示计费价
   （真实成本为平台内部口径，普通用户不显示）。
   金额格式：常规两位小数；<0.01 的小金额保留两位有效数字（不显示成 ¥0.00）。
   加载失败静默不显示（成本展示非关键路径）。 */
type UsageData = {
  billed_month: number; billed_total: number
  paid: number; outstanding: number
  arrears_limit: number
  month_calls: number; total_calls: number
}

// 金额格式化（2026-10-30 用户拍板）：≥0.01 两位小数；更小的保留两位有效数字
const fmtCost = (v: number): string => {
  if (!v || v <= 0) return '0.00'
  if (v >= 0.01) return v.toFixed(2)
  return String(Number(v.toPrecision(2)))
}

// 带符号金额（显示金额余额口径）：负=欠费，正=余额；浮点尘埃按零
const fmtCostSigned = (v: number): string =>
  Math.abs(v) < 0.0001 ? '¥0.00' : (v < 0 ? `-¥${fmtCost(-v)}` : `¥${fmtCost(v)}`)

function MyUsageCard() {
  const [data, setData] = useState<UsageData | null>(null)

  useEffect(() => {
    fetch(`${API_BASE}/auth/cost`, { headers: authHeaders() })
      .then((r) => { if (!r.ok) throw new Error(); return r.json() })
      .then(setData)
      .catch(() => { /* 静默 */ })
  }, [])

  if (!data) return null
  const stat = (label: string, value: string, sub: string, color?: string) => (
    <div style={{ flex: 1, textAlign: 'center', padding: '4px 8px' }}>
      <div style={{ fontSize: 20, fontWeight: 700, color: color || 'var(--accent)', lineHeight: 1.3 }}>{value}</div>
      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{label}</div>
      <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginTop: 2 }}>{sub}</div>
    </div>
  )
  const owe = data.paid - data.billed_total < 0
  return (
    <div style={_C.card}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={_C.title}>我的用量 <span style={_C.sub}>— 本人 API 成本（近 30 天）</span></div>
        <Link to="/chat/billing" style={{ padding: '5px 14px', marginRight: 14, borderRadius: 999,
          background: 'var(--accent)', color: '#fff', fontSize: 12.5, fontWeight: 600, textDecoration: 'none' }}>
          充值
        </Link>
      </div>
      <div style={{ display: 'flex', padding: '16px 12px' }}>
        {/* 2026-10-30 口径（与用户管理同款）：显示金额 = 收款 − 系数成本，
            欠费红/余额绿 */}
        {stat('本月应计', `¥${fmtCost(data.billed_month)}`, '')}
        {stat('累计应计', `¥${fmtCost(data.billed_total)}`, '')}
        {stat('累计已收', `¥${fmtCost(data.paid)}`, '')}
        {stat('显示金额', `${fmtCostSigned(data.paid - data.billed_total)}`,
          owe ? `负=欠费（满 ¥${data.arrears_limit || 20} 限制使用）` : '正=余额',
          owe ? 'var(--danger)' : 'var(--success)')}
        {stat('本月调用', `${data.month_calls} 次`, `累计 ${data.total_calls} 次`)}
      </div>
    </div>
  )
}





/* 本地 Agent 下载卡（2026-10-30，自设置页迁入 /chat/agent）：版本列表 + 自服务安装码 +
   使用指南（图形/终端两套入口）；管理员管理版本在后台「Agent 管理」。 */
const _C = {
  card: { background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' } as const,
  title: { fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', padding: '16px 20px', borderBottom: '1px solid var(--border-light)' } as const,
  sub: { fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 } as const,
}

/* 本地 Agent 下载卡（2026-10-30）：普通用户下载入口——全部版本可下（默认标记）、
   自服务安装码（生成即预绑定，安装后自动归属本账号）；管理员管理版本在后台上传。 */
function AgentDownloadCard() {
  const [data, setData] = useState<{ default_version: string; versions: any[] } | null>(null)
  const [code, setCode] = useState<{ code: string; bound: boolean; message: string; machine_name?: string; device_count?: number; max_devices?: number; machine_names?: string[] } | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [copied, setCopied] = useState(false)
  const [histOpen, setHistOpen] = useState(false)  // 历史版本折叠（2026-11-28 用户拍板）

  /* 带码下载链接（2026-11-06）：浏览器原生下载才有进度条——<a href> 导航带不上
     Authorization header，token 走 query（中间件 download-exe 白名单，
     与聊天图片 ?token= 同款先例）；fetch+blob 方案无进度反馈已弃用 */
  const withCodeHref = code?.code ? `/api/v1/agent/download-exe?code=${encodeURIComponent(code.code)}&token=${encodeURIComponent(getToken())}` : ''

  const loadData = () => {
    fetch(`${API_BASE}/agent/downloads`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then(setData)
      .catch(() => {})
  }
  const loadCode = () => {
    fetch(`${API_BASE}/agent/my-code`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then(setCode)
      .catch(() => {})
  }
  useEffect(() => {
    loadData()
    loadCode()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const resetCode = async () => {
    if (busy) return
    setBusy(true); setMsg('')
    const res = await fetch(`${API_BASE}/agent/my-code`, { method: 'POST', headers: authHeaders() })
    const d = await res.json().catch(() => ({}))
    setBusy(false)
    if (res.ok && d.code) { setCode({ code: d.code, bound: false, message: d.message }); setMsg('') }
    else setMsg(d.detail || '重置失败')
  }

  const copyCode = async () => {
    if (!code?.code) return
    try { await navigator.clipboard.writeText(code.code) } catch { /* 忽略 */ }
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <div style={_C.card}>
      <div style={_C.title}>本地 Agent 下载 <span style={_C.sub}>— 下载后在本机运行，数据在本机计算</span></div>
      <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border-light)' }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 10 }}>
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600 }}>版本列表（默认版本优先推荐）</div>
          <div style={{ flex: 1 }} />
          <button onClick={() => { loadData(); loadCode() }} title="刷新" aria-label="刷新"
            style={{ fontSize: 12, padding: '3px 10px', borderRadius: 6, border: '1px solid var(--border)', background: 'none', color: 'var(--text-secondary)', cursor: 'pointer' }}>
            刷新
          </button>
        </div>
        {/* 默认版本醒目下载入口（2026-10-30 用户反馈：无版本时也要有明确入口）；
            T2（2026-11-06）：有自服务安装码时走带码下载——文件名内嵌安装码，
            首启零输码零弹窗静默注册；无码保持原静态下载 */}
        {data && data.default_version ? (() => {
          const d = data.versions.find((v) => v.version === data.default_version)
          const withCode = !!code?.code && !code.bound
          return d ? (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
              {/* 浏览器原生下载（2026-11-06）：<a href> 直链 → 浏览器下载管理器
                  接管（原生进度条/断点续传/不占页面内存）；带码时 token 走 query */}
              <a href={withCode ? withCodeHref : `/downloads/versions/${d.filename}`} style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
                padding: '10px 18px', borderRadius: 8, background: 'var(--accent)', color: '#fff',
                textDecoration: 'none', fontSize: 13.5, fontWeight: 600, marginBottom: 6,
              }}>
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>
                </svg>
                下载默认版本 v{d.version}（{(d.size / 1024 / 1024).toFixed(0)}MB）
              </a>
              {withCode && (
                <div style={{ fontSize: 11.5, color: 'var(--success)', marginBottom: 8 }}>
                  已绑定你的账号：双击安装后自动注册，不用输入任何码
                </div>
              )}
            </div>
          ) : null
        })() : null}
        {!data || data.versions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '14px 0', fontSize: 12, color: 'var(--text-muted)' }}>
            暂无可用版本——请点右上「刷新」重试，或联系管理员在后台「Agent 管理」发布版本
          </div>
        ) : (() => {
          // 历史版本折叠（2026-11-28 用户拍板）：默认版本常驻，其余收进折叠区
          const hist = data.versions.filter((v) => v.version !== data.default_version)
          const row = (v: any) => (
            <div key={v.version} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 0', borderBottom: '1px solid var(--border-light)', fontSize: 12.5 }}>
              <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>v{v.version}</span>
              {v.version === data.default_version && (
                <span style={{ fontSize: 11, color: '#fff', background: 'var(--accent)', padding: '1px 8px', borderRadius: 999 }}>默认</span>
              )}
              <span style={{ color: 'var(--text-muted)', flex: 1 }}>{(v.size / 1024 / 1024).toFixed(0)}MB · {v.uploaded_at?.slice(0, 10)}</span>
              {v.note && <span style={{ color: 'var(--text-muted)', maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={v.note}>{v.note}</span>}
              <a href={(code?.code && !code.bound && v.version === data.default_version)
                ? withCodeHref
                : `/downloads/versions/${v.filename}`}
                style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>下载</a>
            </div>
          )
          return (
            <>
              {row(data.versions.find((v) => v.version === data.default_version) || data.versions[0])}
              {hist.length > 0 && (
                <>
                  <button onClick={() => setHistOpen(!histOpen)} aria-label={histOpen ? '收起历史版本' : '展开历史版本'}
                    style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 8, padding: '4px 6px', background: 'none', border: 'none', cursor: 'pointer', fontSize: 12, color: 'var(--text-secondary)' }}>
                    <svg width={12} height={12} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"
                      style={{ transform: histOpen ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }}>
                      <path d="m9 18 6-6-6-6"/>
                    </svg>
                    历史版本（{hist.length}）
                  </button>
                  {histOpen && hist.map(row)}
                </>
              )}
            </>
          )
        })()}
      </div>
      <div style={{ padding: '16px 20px' }}>
        {code?.bound ? (
          <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
            本账号已绑定 {code.device_count || '多'} 台设备（上限 {code.max_devices || 10} 台：
            {code.machine_names?.join('、') || ''}）——换新电脑请先在后台解绑旧设备。
            <button onClick={resetCode} disabled={busy}
              style={{ marginLeft: 8, padding: '4px 12px', borderRadius: 6, border: '1px solid var(--accent)', background: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: 12 }}>
              {busy ? '生成中...' : '重置安装码'}
            </button>
          </div>
        ) : code?.code ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
              旧版安装码{code.device_count ? `（本账号已绑定 ${code.device_count} 台设备，新码用于另一台电脑）` : ''}
            </span>
            <code style={{ fontFamily: 'monospace', fontSize: 14, fontWeight: 700, color: 'var(--accent)', background: 'var(--bg-secondary)', padding: '6px 12px', borderRadius: 6 }}>{code.code}</code>
            <button onClick={copyCode} title="复制" aria-label="复制"
              style={{ padding: '5px 12px', borderRadius: 6, border: '1px solid var(--border)', background: 'none', cursor: 'pointer', fontSize: 12, color: 'var(--text-primary)' }}>
              {copied ? '已复制' : '复制'}
            </button>
            <button onClick={resetCode} disabled={busy}
              style={{ padding: '5px 12px', borderRadius: 6, border: '1px solid var(--accent)', background: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: 12 }}>
              {busy ? '生成中...' : '重新生成'}
            </button>
          </div>
        ) : (
          <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>安装码加载中...</div>
        )}
        {msg && <div style={{ fontSize: 12, color: 'var(--danger)', marginTop: 6 }}>{msg}</div>}
        {/* 终端使用说明书入口（2026-11-15 用户拍板：普通用户在此直达文档） */}
        <div style={{ marginTop: 10, fontSize: 12.5, color: 'var(--text-secondary)' }}>
          装好之后怎么用？看{' '}
          <Link to="/api-docs?d=doc-terminal-guide" style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>
            本地终端使用说明书
          </Link>（终端、托盘、CC 三种入口，三步上手）
        </div>
        {/* 进阶终端入口（2026-11-15）：CC 终端与 dsh（DeepSeek Harness）
            都能通过 MCP 调用本机的小元AI 智能体 */}
        <div style={{ marginTop: 4, fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.7 }}>
          进阶玩法：装了 <b>Claude Code</b> 或 <b>dsh（DeepSeek Harness）</b> 终端的用户，
          可把小元AI 本地智能体接进自己的终端。接入指引见{' '}
          <Link to="/api-docs?d=doc-terminal-guide" style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>
            说明书「CC 终端 / dsh」两节
          </Link>。
        </div>
        {/* 使用指南（2026-11-28 用户拍板简化：图形一条线 + 终端压缩为三命令） */}
        <div style={{ marginTop: 10, padding: '10px 12px', background: 'var(--bg-secondary)', borderRadius: 8, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.9 }}>
          <b style={{ color: 'var(--text-primary)' }}>使用指南</b>
          <div>① 点上方「下载默认版本」→ 双击运行 → 一路「下一步」→ 右下角出现「小元AI」图标即成功（自动注册，不用输码；下载后勿改安装包文件名）</div>
          <div style={{ color: 'var(--warning)' }}>如提示「Windows 已保护你的电脑」：更多信息 → 仍要运行（软件未签名的正常提示）</div>
          <div>② 终端（开发者）：<span style={{ fontFamily: 'monospace', fontSize: 11.5, color: 'var(--text-primary)' }}>yuan --install &lt;安装码&gt;（注册）· yuan --tray（托盘常驻）· yuan --update（更新）</span></div>
        </div>
      </div>
    </div>
  )
}


/* 设备绑定卡（T61-C3 2026-12-10）：已绑定设备清单 + 解绑 + 添加设备入口
   （/device 输码配对，方向与安装码相反——码从本地长出来）。 */
function DeviceBindCard() {
  const [devices, setDevices] = useState<{ device_id: number; machine_name: string; last_seen: string }[] | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [msg, setMsg] = useState('')

  const load = () => {
    fetch(`${API_BASE}/agent/pair/devices`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setDevices(d?.devices ?? null))
      .catch(() => {})
  }
  useEffect(() => { load() }, [])

  const unbind = async (id: number) => {
    if (busy !== null || !window.confirm('解绑后本机 Agent 将停止云端功能，需要重新配对才能使用。确定解绑？')) return
    setBusy(id); setMsg('')
    try {
      const res = await fetch(`${API_BASE}/agent/pair/unbind`, {
        method: 'POST', headers: authHeaders(),
        body: JSON.stringify({ device_id: id }),
      })
      const d = await res.json().catch(() => ({}))
      if (res.ok && d.ok) { load(); setMsg('已解绑') }
      else setMsg(d.detail || '解绑失败')
    } catch { setMsg('网络异常，请稍后重试') }
    finally { setBusy(null) }
  }

  return (
    <div style={_C.card}>
      <div style={_C.title}>我的设备 <span style={_C.sub}>— 本机 Agent 绑定管理</span></div>
      <div style={{ padding: '14px 20px' }}>
        {devices === null ? (
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>加载中...</div>
        ) : devices.length === 0 ? (
          <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.8 }}>
            还没有绑定设备——在本机启动小元AI Agent，把面板显示的 6 位配对码输入到{' '}
            <Link to="/device" style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>cjyuanai.cn/device</Link>{' '}
            即可绑定
          </div>
        ) : (
          devices.map((d) => (
            <div key={d.device_id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 0', borderBottom: '1px solid var(--border-light)' }}>
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ flexShrink: 0 }}>
                <rect x="4" y="2" width="16" height="20" rx="2" />
                <line x1="12" y1="18" x2="12.01" y2="18" />
              </svg>
              <span style={{ fontSize: 13, color: 'var(--text-primary)', flex: 1 }}>{d.machine_name}</span>
              <button onClick={() => unbind(d.device_id)} disabled={busy !== null}
                style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid var(--border)', background: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: 12 }}>
                {busy === d.device_id ? '解绑中...' : '解绑'}
              </button>
            </div>
          ))
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 10 }}>
          <Link to="/device" style={{ padding: '7px 16px', borderRadius: 999, background: 'var(--accent)', color: '#fff', textDecoration: 'none', fontSize: 12.5, fontWeight: 600 }}>
            添加设备
          </Link>
          {msg && <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{msg}</span>}
        </div>
      </div>
    </div>
  )
}


/* 智能体关系卡（T30 P1-8，2026-12-01）：星型通话制关系图——云端统筹居中，
   本地 agent 环绕，连线=委派关系（线上标通话次数/总时长/最近通话），执行中
   节点脉冲环；点击节点直达该 agent 会话窗口（/chat?kind= 深链）。
   数据源：/chat/calls/stats（agent_calls 按 to_agent 聚合）+ /agent/status
   （在线状态，与侧栏清单同口径）——15s 轮询。 */
type AgentRelStat = { agent: string; count: number; total_seconds: number; last_at: string; working: number }

const fmtRelDur = (s: number): string => {
  if (!s || s <= 0) return ''
  if (s < 60) return `${s} 秒`
  const m = Math.floor(s / 60)
  if (s < 3600) return `${m} 分 ${s % 60} 秒`
  return `${Math.floor(s / 3600)} 小时 ${Math.floor((s % 3600) / 60)} 分`
}

function RelationCard() {
  const [stats, setStats] = useState<AgentRelStat[] | null>(null)
  // T42（2026-12-05）自动化下线：关系图只留 CC 节点
  const [online, setOnline] = useState<{ claude: boolean }>({ claude: false })

  useEffect(() => {
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/chat/calls/stats`, { headers: authHeaders() })
        if (res.ok) {
          const d = await safeJson(res)
          if (Array.isArray(d?.agents)) setStats(d.agents)
        }
      } catch { /* 静默 */ }
      try {
        const res = await fetch(`${API_BASE}/agent/status`, { headers: authHeaders() })
        const data = await safeJson(res)
        if (Array.isArray(data)) {
          setOnline({ claude: data.length > 0 })
        }
      } catch { /* 静默 */ }
    }
    poll()
    const interval = setInterval(poll, 15000)
    return () => clearInterval(interval)
  }, [])

  if (!stats) return null
  const byKind = (k: string) => stats.find((s) => s.agent === k) || { agent: k, count: 0, total_seconds: 0, last_at: '', working: 0 }
  // 节点坐标（viewBox 420×240）：统筹居中，CC 居上
  const CX = 210, CY = 132
  const nodes = [
    { key: 'claude', label: 'CC · Claude Code', short: 'CC', color: '#d97757', x: 210, y: 66 },
  ] as const
  const edgeLabel = (k: 'claude') => {
    const s = byKind(k)
    if (s.count <= 0) return '尚无通话'
    const parts = [`${s.count} 次`, fmtRelDur(s.total_seconds)]
    if (s.last_at) parts.push(`最近 ${s.last_at.slice(5, 16)}`)
    return parts.join(' · ')
  }
  return (
    <div style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' }}>
      <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border-light)', fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>
        智能体关系 <span style={_C.sub}>— 云端统筹委派本地智能体执行 · 点击节点进入该会话</span>
      </div>
      <div style={{ padding: '8px 10px 14px' }}>
        <svg viewBox="0 0 420 240" style={{ width: '100%', height: 'auto', display: 'block' }}>
          {/* 委派连线：统筹 → 本地 agent（箭头指向本地） */}
          {nodes.map((n) => {
            const ang = Math.atan2(n.y - CY, n.x - CX)
            const sx = CX + 32 * Math.cos(ang), sy = CY + 32 * Math.sin(ang)
            const ex = n.x - 30 * Math.cos(ang), ey = n.y - 30 * Math.sin(ang)
            return (
              <g key={n.key}>
                <line x1={sx} y1={sy} x2={ex} y2={ey} stroke="var(--border)" strokeWidth="1.5" strokeDasharray="4 3" />
                <polygon
                  points={`${n.x - 26 * Math.cos(ang)},${n.y - 26 * Math.sin(ang)} ${n.x - 36 * Math.cos(ang) + 6 * Math.sin(ang)},${n.y - 36 * Math.sin(ang) - 6 * Math.cos(ang)} ${n.x - 36 * Math.cos(ang) - 6 * Math.sin(ang)},${n.y - 36 * Math.sin(ang) + 6 * Math.cos(ang)}`}
                  fill="var(--text-muted)" />
                <text x={(CX + n.x) / 2} y={(CY + n.y) / 2 - 10} textAnchor="middle" fontSize="10.5"
                  fill="var(--text-secondary)" style={{ paintOrder: 'stroke', stroke: 'var(--bg-primary)', strokeWidth: 3 }}>
                  {edgeLabel(n.key)}
                </text>
              </g>
            )
          })}
          {/* 本地 agent 节点（点击进会话；执行中脉冲环） */}
          {nodes.map((n) => {
            const s = byKind(n.key)
            return (
              <Link key={n.key} to={`/chat?kind=${n.key}`} title={`进入 ${n.label} 会话`} style={{ display: 'block' }}>
                <g style={{ cursor: 'pointer' }}>
                  {s.working > 0 && (
                    <circle cx={n.x} cy={n.y} r={34} fill="none" stroke={n.color} strokeWidth="2"
                      style={{ animation: 'pulse 1.2s ease-in-out infinite' }} />
                  )}
                  <circle cx={n.x} cy={n.y} r={26} fill={online[n.key] ? n.color : 'var(--bg-secondary)'}
                    stroke={n.color} strokeWidth="2" />
                  <text x={n.x} y={n.y + 4} textAnchor="middle" fontSize="11" fontWeight={700}
                    fill={online[n.key] ? '#fff' : n.color}>{n.short}</text>
                  <circle cx={n.x + 19} cy={n.y - 19} r={4}
                    fill={online[n.key] ? 'var(--success)' : 'var(--text-muted)'} />
                  <text x={n.x} y={n.y + 44} textAnchor="middle" fontSize="11.5" fontWeight={600} fill="var(--text-primary)">
                    {n.label}
                  </text>
                  <text x={n.x} y={n.y + 58} textAnchor="middle" fontSize="10" fill="var(--text-muted)">
                    {online[n.key] ? (s.working > 0 ? `执行中 ${s.working} 项` : '在线') : '离线'}
                  </text>
                </g>
              </Link>
            )
          })}
          {/* 云端统筹（恒在线，点击回主对话） */}
          <Link to="/chat" title="回到主对话">
            <g style={{ cursor: 'pointer' }}>
              <circle cx={CX} cy={CY} r={30} fill="#2563eb" />
              <text x={CX} y={CY + 4} textAnchor="middle" fontSize="12" fontWeight={700} fill="#fff">统筹</text>
              <circle cx={CX + 23} cy={CY - 23} r={4} fill="var(--success)" />
              <text x={CX} y={CY + 50} textAnchor="middle" fontSize="11.5" fontWeight={600} fill="var(--text-primary)">
                统筹 · 小元AI
              </text>
              <text x={CX} y={CY + 64} textAnchor="middle" fontSize="10" fill="var(--text-muted)">云端 · 恒在线</text>
            </g>
          </Link>
        </svg>
      </div>
    </div>
  )
}


export default function AgentPage({ userId }: { userId?: number }) {
  const [agents, setAgents] = useState<any[]>([])

  const load = async () => {
    try {
      const res = await fetch(`${API_BASE}/admin/agent-status`, { headers: headers() })
      const data = await safeJson(res)
      if (Array.isArray(data)) setAgents(data)
    } catch {}
  }

  useEffect(() => {
    load()
    const interval = setInterval(load, 10000)
    return () => clearInterval(interval)
  }, [])

  // 后端已按用户过滤（旧模式 agent_id==user_id + 设备一对一绑定），前端不再
  // 用 agent_id==userId 二次过滤——设备模式 agent_id 是设备号，曾把在线 Agent
  // 滤成空导致页面显示离线/待连接。取法同 AgentStatus：优先匹配，否则取第一个。
  const matched = agents.find((a: any) => String(a.agent_id) === String(userId))
  const myAgents = userId ? (matched ? [matched] : agents.slice(0, 1)) : agents.slice(0, 1)
  const mainOnline = myAgents.length > 0 && myAgents[0].online
  const mainAgent = myAgents[0]

  return (
    <ErrorBoundary>
    <div style={{ background: 'var(--bg-secondary)', padding: '40px', display: 'flex', justifyContent: 'center' }}>
      <div style={{ maxWidth: 560, width: '100%', display: 'flex', flexDirection: 'column', gap: 20 }}>

        {/* 我的用量（2026-10-30 用户拍板：与 Agent 写一起）：应计/已收/显示金额/调用 */}
        <MyUsageCard />

        {/* 下载与安装（2026-10-30 自设置页迁入）：版本列表 + 安装码 + 使用指南 */}
        <AgentDownloadCard />

        {/* 我的设备（T61-C3 2026-12-10）：绑定列表 + 解绑 + /device 输码入口 */}
        <DeviceBindCard />

        {/* 运行状态 */}
        <div style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', padding: '20px 24px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{
              width: 12, height: 12, borderRadius: '50%',
              background: mainOnline ? 'var(--success)' : 'var(--text-muted)',
              display: 'inline-block',
              boxShadow: mainOnline ? '0 0 8px rgba(76,175,80,0.4)' : undefined,
            }} />
            <span style={{ fontWeight: 600, fontSize: 16, color: mainOnline ? 'var(--text-primary)' : 'var(--text-secondary)' }}>
              {mainOnline ? '本地Agent 运行中' : '本地Agent 离线'}
            </span>
            <div style={{ flex: 1 }} />
            <button onClick={load} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 13, color: 'var(--accent)' }}>刷新</button>
          </div>
          {mainOnline && mainAgent && (
            <div style={{ marginTop: 12, fontSize: 13, color: 'var(--text-secondary)', display: 'flex', gap: 16 }}>
              <span>{mainAgent.agent_name}</span>
              <span style={{ color: 'var(--text-muted)' }}>|</span>
              <span style={{ fontFamily: 'monospace' }}>ID: {mainAgent.agent_id}</span>
              <span style={{ color: 'var(--text-muted)' }}>|</span>
              <span>心跳: {mainAgent.last_heartbeat}</span>
            </div>
          )}
          {!mainOnline && (
            <div style={{ marginTop: 12, fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.8 }}>
              <p style={{ margin: 0 }}>请在本机启动 小元AI Agent 客户端，启动后将自动连接云端。</p>
              <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>如未安装，请在本页顶部「本地 Agent 下载」自取安装包与安装码。</p>
            </div>
          )}
        </div>

        {/* 屏幕监控（T41 2026-12-05）：截取绑定设备当前屏幕——会议直播式
            全屏视图；Agent 在线时可见（离线截不了） */}
        {mainOnline && (
          <ScreenMonitorCard deviceName={mainAgent?.agent_name} />
        )}

        {/* 智能体关系（T30 P1-8）：星型通话制关系图——统筹居中、本地环绕 */}
        <RelationCard />

        {/* 能力矩阵 */}
        <div style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' }}>
          <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', fontWeight: 600, fontSize: 14, color: 'var(--text-primary)', background: 'var(--bg-secondary)' }}>
            能力矩阵
          </div>
          {SUB_AGENTS.map((sa) => (
            <div key={sa.key} style={{
              display: 'flex', alignItems: 'center', gap: 12, padding: '14px 24px',
              borderBottom: '1px solid var(--border-light)',
            }}>
              <span style={{
                width: 8, height: 8, borderRadius: '50%', background: mainOnline ? sa.color : 'var(--text-muted)',
                display: 'inline-block', flexShrink: 0,
              }} />
              <div>
                <div style={{ fontWeight: 600, fontSize: 13, color: sa.color }}>{sa.label}</div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 1 }}>{sa.desc}</div>
              </div>
              <div style={{ flex: 1 }} />
              <span style={{ fontSize: 11, color: mainOnline ? 'var(--success)' : 'var(--text-secondary)' }}>
                {mainOnline ? '就绪' : '待连接'}
              </span>
            </div>
          ))}
        </div>

        {/* 活动记录 */}
        {myAgents.map((a, i) => {
          const acts = a.activities || []
          if (acts.length === 0) return null
          return (
            <div key={i} style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', padding: '16px 24px' }}>
              <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)', marginBottom: 8 }}>活动记录</div>
              <div style={{ maxHeight: 200, overflow: 'auto' }}>
                {acts.map((act: any, j: number) => (
                  <div key={j} style={{
                    padding: '6px 0', borderBottom: j < acts.length - 1 ? '1px solid var(--border-light)' : 'none',
                    display: 'flex', gap: 8, alignItems: 'flex-start',
                  }}>
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', minWidth: 48, flexShrink: 0 }}>{act.time}</span>
                    <span style={{ fontSize: 13, color: 'var(--text-primary)' }}>{act.message}</span>
                    {act.detail && <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{act.detail}</span>}
                  </div>
                ))}
              </div>
            </div>
          )
        })}
      </div>
    </div>
    </ErrorBoundary>
  )
}
