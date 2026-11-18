import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { fetchModels, fetchDatasets, getStoredModel, setStoredModel, getStoredEffort, setStoredEffort } from '../../api'
import ReasoningSelector from './ReasoningSelector'
import { useIsMobile } from '../../hooks/useIsMobile'

/** 任务设置四合一弹层（T5 E1，2026-11-18）：模型（简称）+ 推理强度 +
 * 执行位置 + 数据集引用。桌面=齿轮旁锚定小弹层；移动=底部抽屉（复用
 * voiceSheetIn 入场）。任何切换 → 提示条反馈 + 事件同步聊天页
 * （yuan-model-changed / yuan-effort-changed / yuan-backend-changed）。
 * 娱乐模式=强制云端 → 执行位置置灰（E2）。数据集「引用」注入输入框
 * `[数据集 #id: 名称]`（与上传注入同格式，E3 入口弱化）。
 */
export default function TaskSettingsPopover({ anchorRef, entMode, flashTip, onInsertDataset, onClose }: {
  anchorRef: React.RefObject<HTMLElement | null>
  entMode: boolean
  flashTip: (text: string) => void
  onInsertDataset: (ref: string) => void
  onClose: () => void
}) {
  const isMobile = useIsMobile()
  const [models, setModels] = useState<Record<string, { label: string; provider: string }>>({})
  const [model, setModel] = useState(getStoredModel())
  const [effort, setEffort] = useState<'low' | 'medium' | 'high'>(getStoredEffort())
  const [backend, setBackend] = useState<'auto' | 'cloud' | 'local'>(() => {
    try { const v = localStorage.getItem('chatBackend'); return v === 'cloud' || v === 'local' ? v : 'auto' } catch { return 'auto' }
  })
  const [dsList, setDsList] = useState<{ id: number; name: string; row_count: number }[]>([])
  const [pos, setPos] = useState({ top: 0, right: 0, maxHeight: 400 })
  useEffect(() => {
    fetchModels().then(setModels)
    fetchDatasets().then((list: any[]) => setDsList(Array.isArray(list) ? list : [])).catch(() => {})
  }, [])
  // 桌面锚定（resize/滚动重算；isMobile 走底部抽屉不锚定）。
  // 视口边缘翻转（2026-11-18 用户实测指出）：输入区钉在页面底部——齿轮
  // 下方空间不足时弹层会整个掉出视口，必须改为向上展开
  const POPOVER_EST_H = 340
  useEffect(() => {
    if (isMobile) return
    const place = () => {
      const el = anchorRef.current
      if (!el) return
      const r = el.getBoundingClientRect()
      const right = Math.max(12, window.innerWidth - r.right)
      const maxHeight = Math.min(460, window.innerHeight - 16)
      // 优先向下（符合常规预期）；下方放不下 → 向上展开（上边也放不下时
      // 压到 8px 起，内部滚动兜底）
      const down = r.bottom + POPOVER_EST_H + 8 <= window.innerHeight
      const top = down ? r.bottom + 8 : Math.max(8, r.top - POPOVER_EST_H - 8)
      setPos({ top, right, maxHeight })
    }
    place()
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [isMobile, anchorRef])

  const changeModel = (v: string) => {
    setStoredModel(v); setModel(v)
    const label = models[v]?.label || v
    flashTip(`已切换模型：${label}`)
    window.dispatchEvent(new Event('yuan-model-changed'))
  }
  const changeEffort = (v: 'low' | 'medium' | 'high') => {
    setStoredEffort(v); setEffort(v)
    flashTip(`已切换：${v === 'low' ? '快答' : v === 'medium' ? '标准' : '深思'}`)
    window.dispatchEvent(new Event('yuan-effort-changed'))
  }
  const changeBackend = (v: 'auto' | 'cloud' | 'local') => {
    try { localStorage.setItem('chatBackend', v) } catch { /* 忽略 */ }
    setBackend(v)
    flashTip(`已切换：${v === 'auto' ? '自动（推荐）' : v === 'cloud' ? '云端执行' : '本机执行'}`)
    window.dispatchEvent(new Event('yuan-backend-changed'))
  }
  const insertDs = (ds: { id: number; name: string }) => {
    onInsertDataset(`[数据集 #${ds.id}: ${ds.name}]`)
    flashTip(`已引用数据集「${ds.name}」`)
    onClose()
  }

  const row: React.CSSProperties = { display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: '10px 0', borderBottom: '1px solid var(--border-light)' }
  const label: React.CSSProperties = { fontSize: 12.5, color: 'var(--text-primary)', fontWeight: 500, whiteSpace: 'nowrap' }
  const hint: React.CSSProperties = { fontSize: 10.5, color: 'var(--text-muted)', marginTop: 2 }
  const segBtn = (active: boolean): React.CSSProperties => ({
    border: 'none', cursor: 'pointer', padding: '4px 10px', fontSize: 11.5, fontWeight: 600,
    background: active ? 'var(--accent-light)' : 'transparent',
    color: active ? 'var(--accent)' : 'var(--text-secondary)', borderRadius: 999, transition: 'all 0.15s',
  })

  const body = (
    <div style={isMobile ? {
      width: '100%', maxWidth: 560, borderRadius: '16px 16px 0 0',
      background: 'var(--bg-primary)', padding: '14px 16px calc(14px + var(--safe-bottom, 0px))',
      boxShadow: '0 12px 40px var(--shadow-md)',
    } : {
      width: 300, borderRadius: 12, background: 'var(--bg-primary)',
      border: '1px solid var(--border)', boxShadow: '0 8px 32px var(--shadow-md)',
      padding: '12px 14px', position: 'fixed', top: pos.top, right: pos.right, zIndex: 9500,
      maxHeight: pos.maxHeight, overflowY: 'auto',  // 空间不足时内部滚动兜底
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 2 }}>
        <span style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--text-primary)' }}>任务设置</span>
        <button onClick={onClose} aria-label="关闭"
          style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', fontSize: 13, padding: '2px 4px' }}>
          关闭
        </button>
      </div>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>
        一般不用管——直接说需求即可，平台会自动路由
      </div>

      <div style={{ ...row, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>模型</div>
          <div style={hint}>{models[model]?.label || model}</div>
        </div>
        <select value={model} onChange={(e) => changeModel(e.target.value)}
          style={{ padding: '5px 8px', borderRadius: 6, border: '1px solid var(--border)', fontSize: 12.5, outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)', maxWidth: 170 }}>
          {Object.entries(models).map(([id, v]) => (
            <option key={id} value={id}>{v.label}</option>
          ))}
        </select>
      </div>

      <div style={{ ...row, flexDirection: 'column', alignItems: 'stretch', gap: 6 }}>
        <div style={label}>推理强度</div>
        <ReasoningSelector effort={effort} setEffort={changeEffort} />
      </div>

      <div style={{ ...row, flexDirection: 'column', alignItems: 'stretch', gap: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={label}>执行位置</div>
          {entMode && <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>娱乐模式强制云端</span>}
        </div>
        <div style={{ display: 'flex', gap: 4, opacity: entMode ? 0.45 : 1, pointerEvents: entMode ? 'none' : 'auto' }}>
          <button onClick={() => changeBackend('auto')} style={segBtn(backend === 'auto')}>自动</button>
          <button onClick={() => changeBackend('cloud')} style={segBtn(backend === 'cloud')}>云端</button>
          <button onClick={() => changeBackend('local')} style={segBtn(backend === 'local')}>本机</button>
        </div>
      </div>

      <div style={{ ...row, flexDirection: 'column', alignItems: 'stretch', gap: 6, borderBottom: 'none' }}>
        <div style={label}>数据集引用</div>
        {dsList.length === 0 ? (
          <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
            暂无数据集——用输入区回形针上传（csv/xlsx），或到「数据集」页管理
          </div>
        ) : (
          <div style={{ maxHeight: 132, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 4 }}>
            {dsList.slice(0, 30).map((ds) => (
              <button key={ds.id} onClick={() => insertDs(ds)}
                style={{ textAlign: 'left', border: '1px solid var(--border-light)', borderRadius: 6,
                  background: 'var(--bg-input)', cursor: 'pointer', padding: '6px 10px',
                  fontSize: 12, color: 'var(--text-primary)', display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{ds.name}</span>
                <span style={{ color: 'var(--text-muted)', fontSize: 10.5, flexShrink: 0 }}>{ds.row_count} 行 · 引用</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )

  if (isMobile) {
    // 底部抽屉：遮罩点击关闭（sheet 本体 stopPropagation）
    return createPortal(
      <div onClick={onClose} style={{
        position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9500,
        display: 'flex', alignItems: 'flex-end', justifyContent: 'center',
        background: 'rgba(15,23,42,0.4)',
      }}>
        <div onClick={(e) => e.stopPropagation()} className="voice-sheet">{body}</div>
      </div>,
      document.body,
    )
  }
  // 桌面：透明遮罩（弹层下层）点击外侧即关——同面板浮窗的外侧关闭模式。
  // 此前弹层无遮罩：zIndex 9500 悬在面板浮窗（z 300）上方，点开面板后
  // 弹层遮挡内容且点别处关不掉（2026-11-18 用户实测）
  return createPortal(
    <>
      <div onClick={onClose} aria-hidden="true" style={{
        position: 'fixed', top: 0, left: 0, right: 0, bottom: 0,
        zIndex: 9499, background: 'transparent',
      }} />
      {body}
    </>,
    document.body,
  )
}
