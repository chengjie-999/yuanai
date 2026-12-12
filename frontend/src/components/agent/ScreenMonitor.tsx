import { useCallback, useEffect, useRef, useState } from 'react'
import type { JSX } from 'react'  // React 19 移除全局 JSX 命名空间（T67-A1）
import { API_BASE, authHeaders, safeJson } from '../../api'

/* T41 屏幕监控卡（2026-12-05）：截取绑定设备所在电脑当前屏幕，回显到
   Agent 页。形态=会议直播式（用户拍板）：点开进全屏沉浸视图，深色背景、
   底部控制条、手机可全屏横屏（Fullscreen API）。
   权限：登录 + 设备绑定双守卫（T55 下载全开后无设备绑定者后端仍 403）；
   响应单次即焚不落库。 */

type MonitorInfo = { index: number; width: number; height: number }
type ShotResult = {
  ok: boolean
  image?: string
  width?: number
  height?: number
  monitors?: MonitorInfo[]
  detail?: string
}

const _fmtTime = () => new Date().toLocaleTimeString('zh-CN', { hour12: false })

/* 全屏直播视图：深色沉浸 + 顶部状态条 + 底部控制条（会议直播惯例） */
function ScreenLiveView({
  shot, monitor, monitors, deviceName, busy, err,
  onMonitor, onCapture, onClose,
}: {
  shot: ShotResult | null
  monitor: number
  monitors: MonitorInfo[]
  deviceName?: string
  busy: boolean
  err: string
  onMonitor: (m: number) => void
  onCapture: () => void
  onClose: () => void
}) {
  const [intervalSec, setIntervalSec] = useState(0)
  const [fs, setFs] = useState(false)
  const captureRef = useRef(onCapture)
  captureRef.current = onCapture
  const rootRef = useRef<HTMLDivElement>(null)

  // 自动刷新（D1 拍板：手动 + 可选自动刷新——轮询截图复用同一通道，直播观感）
  useEffect(() => {
    if (intervalSec <= 0) return
    const t = setInterval(() => captureRef.current(), intervalSec * 1000)
    return () => clearInterval(t)
  }, [intervalSec])

  // Esc 退出（桌面键鼠惯例）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // 全屏状态跟踪（Fullscreen API 事件）
  useEffect(() => {
    const onFs = () => setFs(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', onFs)
    return () => document.removeEventListener('fullscreenchange', onFs)
  }, [])

  const toggleFs = () => {
    try {
      if (document.fullscreenElement) document.exitFullscreen()
      else rootRef.current?.requestFullscreen?.()
    } catch { /* iOS Safari 不支持，忽略——视图本身已全屏覆盖 */ }
  }

  const btn = (onClick: () => void, title: string, icon: JSX.Element, disabled?: boolean) => (
    <button onClick={onClick} disabled={disabled} title={title} aria-label={title}
      style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: 38, height: 38,
        borderRadius: 8, background: disabled ? 'rgba(255,255,255,0.06)' : 'rgba(255,255,255,0.1)',
        border: 'none', cursor: disabled ? 'default' : 'pointer', color: disabled ? 'rgba(255,255,255,0.3)' : '#e5e7eb',
        opacity: disabled ? 0.5 : 1 }}>
      {icon}
    </button>
  )
  const selectStyle: React.CSSProperties = {
    background: 'rgba(255,255,255,0.1)', color: '#e5e7eb', border: '1px solid rgba(255,255,255,0.15)',
    borderRadius: 6, padding: '6px 10px', fontSize: 12.5, outline: 'none', maxWidth: 150,
  }

  return (
    <div ref={rootRef} style={{ position: 'fixed', inset: 0, zIndex: 3000, background: '#0a0e14',
      display: 'flex', flexDirection: 'column' }}>
      {/* 顶部状态条：设备名 / 截图时间 / 分辨率 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px',
        borderBottom: '1px solid rgba(255,255,255,0.08)' }}>
        <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#22c55e', flexShrink: 0 }} />
        <span style={{ color: '#e5e7eb', fontSize: 13, fontWeight: 600 }}>屏幕监控</span>
        {deviceName && <span style={{ color: 'rgba(255,255,255,0.5)', fontSize: 12 }}>{deviceName}</span>}
        <div style={{ flex: 1 }} />
        {shot?.ok && (
          <span style={{ color: 'rgba(255,255,255,0.5)', fontSize: 12 }}>
            {_fmtTime()} · {shot.width}×{shot.height}
          </span>
        )}
        {btn(onClose, '退出直播', (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M18 6 6 18M6 6l12 12"/>
          </svg>
        ))}
      </div>

      {/* 截图居中等比（按容器自适应） */}
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center',
        overflow: 'hidden', padding: 8 }}>
        {busy && !shot?.ok && <span style={{ color: 'rgba(255,255,255,0.6)', fontSize: 14 }}>正在截取屏幕…</span>}
        {!busy && err && <span style={{ color: '#f87171', fontSize: 14, padding: '0 24px', textAlign: 'center' }}>{err}</span>}
        {shot?.ok && shot.image && (
          <img src={shot.image} alt="本机屏幕"
            style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain',
              borderRadius: 6, boxShadow: '0 0 40px rgba(0,0,0,0.6)' }} />
        )}
        {busy && shot?.ok && (
          <div style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%,-50%)',
            color: 'rgba(255,255,255,0.7)', fontSize: 12 }}>刷新中…</div>
        )}
      </div>

      {/* 底部控制条：显示器切换 / 自动刷新间隔 / 重新截图 / 全屏 */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
        padding: '10px 14px', borderTop: '1px solid rgba(255,255,255,0.08)', flexWrap: 'wrap' }}>
        {monitors.length > 1 && (
          <select value={monitor} onChange={(e) => onMonitor(Number(e.target.value))}
            title="显示器" aria-label="选择显示器" style={selectStyle}>
            {monitors.map((m) => (
              <option key={m.index} value={m.index}>
                {m.index === 0 ? `全部显示器 ${m.width}×${m.height}` : `显示器${m.index} ${m.width}×${m.height}`}
              </option>
            ))}
          </select>
        )}
        <select value={intervalSec} onChange={(e) => setIntervalSec(Number(e.target.value))}
          title="自动刷新间隔" aria-label="自动刷新间隔" style={selectStyle}>
          <option value={0}>自动刷新：关</option>
          <option value={5}>每 5 秒</option>
          <option value={10}>每 10 秒</option>
          <option value={30}>每 30 秒</option>
        </select>
        {btn(onCapture, '重新截图', (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"/>
          </svg>
        ), busy)}
        {btn(toggleFs, fs ? '退出全屏' : '全屏', (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            {fs
              ? <path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/>
              : <path d="M3 8V4h4m10 0h4v4M3 16v4h4m10 0h4v-4"/>}
          </svg>
        ))}
      </div>
    </div>
  )
}

/* 屏幕监控卡（AgentPage 嵌入）：显示器下拉 + 立即截图 + 缩略图回显，
   点击缩略图进全屏直播视图 */
export default function ScreenMonitorCard({ deviceName }: { deviceName?: string }) {
  const [shot, setShot] = useState<ShotResult | null>(null)
  const [monitor, setMonitor] = useState(0)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [live, setLive] = useState(false)

  const capture = useCallback(async (m: number) => {
    if (busy) return
    setBusy(true)
    setErr('')
    try {
      const res = await fetch(`${API_BASE}/agent/screenshot`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ monitor: m }),
      })
      const d = await safeJson(res)
      if (res.ok && d?.ok) { setShot(d); return }
      setErr(d?.detail || `截图失败（HTTP ${res.status}）`)
    } catch {
      setErr('网络异常，请稍后重试')
    } finally {
      setBusy(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const monitors = shot?.monitors || [{ index: 0, width: 0, height: 0 }]

  return (
    <div style={{ background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' }}>
      <div style={{ display: 'flex', alignItems: 'center', padding: '14px 20px', borderBottom: '1px solid var(--border-light)' }}>
        <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>
          屏幕监控 <span style={{ fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 }}>— 截取本机当前屏幕</span>
        </div>
        <div style={{ flex: 1 }} />
        <button onClick={() => capture(monitor)} disabled={busy} title="立即截图" aria-label="立即截图"
          style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '6px 14px', borderRadius: 8,
            background: 'var(--accent)', color: '#fff', border: 'none', cursor: busy ? 'default' : 'pointer',
            fontSize: 12.5, fontWeight: 600, opacity: busy ? 0.6 : 1 }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
            <circle cx="12" cy="13" r="4"/>
          </svg>
          {busy ? '截取中…' : '立即截图'}
        </button>
      </div>
      <div style={{ padding: '14px 20px' }}>
        {err && (
          <div style={{ fontSize: 12.5, color: 'var(--danger)', padding: '10px 12px',
            background: 'var(--bg-secondary)', borderRadius: 8, marginBottom: 10 }}>
            {err}
          </div>
        )}
        {shot?.ok && shot.image ? (
          <>
            <img src={shot.image} alt="本机屏幕截图" onClick={() => setLive(true)}
              title="点开全屏直播视图" aria-label="点开全屏直播视图"
              style={{ width: '100%', borderRadius: 8, border: '1px solid var(--border)',
                cursor: 'pointer', display: 'block' }} />
            <div style={{ marginTop: 8, fontSize: 11.5, color: 'var(--text-muted)' }}>
              {_fmtTime()} · {shot.width}×{shot.height} · 点击图片进入全屏直播视图
            </div>
          </>
        ) : (
          <div style={{ textAlign: 'center', padding: '22px 0', fontSize: 12.5, color: 'var(--text-muted)' }}>
            点「立即截图」查看本机屏幕——截图仅本次回显，不保存
          </div>
        )}
      </div>

      {live && (
        <ScreenLiveView
          shot={shot} monitor={monitor} monitors={monitors} deviceName={deviceName}
          busy={busy} err={err}
          onMonitor={setMonitor}
          onCapture={() => capture(monitor)}
          onClose={() => setLive(false)}
        />
      )}
    </div>
  )
}
