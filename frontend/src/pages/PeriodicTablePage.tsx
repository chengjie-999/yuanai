import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { API_BASE, authHeaders } from '../api'
import Select from '../components/common/Select'
import { ArrowLeftIcon, XIcon } from '../components/icons'
import { useIsMobile } from '../hooks/useIsMobile'
import './PeriodicTable.css'

/* T43 元素周期表（2026-12-06）：SVG 周期表 + 类别/热力着色 + 详情侧栏 + 趋势曲线。
   数据一次拉全表内存缓存；详情零请求。 */

interface ElementData {
  number: number; symbol: string; name: string; name_zh: string
  category: string; category_zh: string; phase: string; phase_zh: string
  period: number; group: number | null; block: string | null
  xpos: number; ypos: number
  atomic_mass: number | null; density: number | null; melt: number | null; boil: number | null
  electronegativity: number | null; ionization_energy: number | null
  electron_affinity: number | null; atomic_radius: number | null
  electron_configuration: string | null; shells: number[] | null
  summary: string | null; discovered_by: string | null
}

interface ViewMode { key: string; label: string; unit: string; fmt: (v: number | null) => string }

const VIEW_MODES: ViewMode[] = [
  { key: 'category', label: '元素类别', unit: '', fmt: () => '' },
  { key: 'electronegativity', label: '电负性', unit: '', fmt: (v) => v == null ? '—' : String(v) },
  { key: 'atomic_radius', label: '原子半径', unit: 'pm', fmt: (v) => v == null ? '—' : `${v}` },
  { key: 'ionization_energy', label: '第一电离能', unit: 'kJ/mol', fmt: (v) => v == null ? '—' : `${Math.round(v)}` },
  { key: 'electron_affinity', label: '电子亲和能', unit: 'kJ/mol', fmt: (v) => v == null ? '—' : `${Math.round(v)}` },
  { key: 'melt', label: '熔点', unit: 'K', fmt: (v) => v == null ? '—' : `${v}` },
  { key: 'boil', label: '沸点', unit: 'K', fmt: (v) => v == null ? '—' : `${v}` },
  { key: 'density', label: '密度', unit: 'g/cm³', fmt: (v) => v == null ? '—' : `${v}` },
]

/* 类别 → CSS 变量类名（色值定义在 PeriodicTable.css 的 .pt-page 作用域） */
const CAT_CLASS: Record<string, string> = {
  'alkali metal': 'pt-alkali', 'alkaline earth metal': 'pt-alkaline', 'transition metal': 'pt-transition',
  'post-transition metal': 'pt-post', 'metalloid': 'pt-metalloid', 'nonmetal': 'pt-nonmetal',
  'diatomic nonmetal': 'pt-nonmetal', 'polyatomic nonmetal': 'pt-nonmetal', 'halogen': 'pt-halogen',
  'noble gas': 'pt-noble', 'lanthanide': 'pt-lanthanide', 'actinide': 'pt-actinide',
}
const catClass = (el: ElementData) => CAT_CLASS[el.category] || 'pt-unknown'

/* 热力着色：值归一化 → 蓝(210°)→红(0°) 色相插值；无数据显示灰态 */
function heatColor(v: number | null, min: number, max: number): string {
  if (v == null || min === max) return ''
  const t = Math.min(1, Math.max(0, (v - min) / (max - min)))
  return `hsl(${Math.round(210 - 210 * t)}, 82%, 45%)`
}

function fmtTemp(k: number | null): string {
  if (k == null) return '—'
  return `${k} K（${Math.round(k - 273.15)} ℃）`
}

function fmtSigned(v: number | null): string {
  return v == null ? '—' : String(v)
}

export default function PeriodicTablePage({ onClose, hideBack, initialSymbol }: {
  onClose?: () => void; hideBack?: boolean; initialSymbol?: string
} = {}) {
  const [els, setEls] = useState<ElementData[]>([])
  const [mode, setMode] = useState('category')
  const [selected, setSelected] = useState<ElementData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const navigate = useNavigate()
  const isMobile = useIsMobile()
  // T43-C3 深链：独立路由形态读 ?element=（浮窗形态经 ChatPage resolvePanel 传 prop）
  const [sp] = useSearchParams()
  const initial = (initialSymbol || sp.get('element') || '').trim()

  useEffect(() => {
    fetch(`${API_BASE}/elements`, { headers: authHeaders() })
      .then((res) => { if (!res.ok) throw new Error(String(res.status)); return res.json() })
      .then((d) => { setEls(d.elements); setLoading(false) })
      .catch((e) => { setError('元素数据加载失败：' + e.message); setLoading(false) })
  }, [])

  // T43-C3：带元素标识进来（对话芯片/工具卡跳转）→ 数据就绪后自动选中该元素
  useEffect(() => {
    if (!initial || !els.length) return
    const el = els.find((e) => e.symbol.toLowerCase() === initial.toLowerCase()
      || e.name.toLowerCase() === initial.toLowerCase() || e.name_zh === initial)
    if (el) { setSelected(el); setMobileOpen(isMobile) }
  }, [initial, els, isMobile])

  const modeDef = VIEW_MODES.find((m) => m.key === mode)!
  const isHeat = mode !== 'category'

  /* 热力色阶 min/max（当前模式非空值范围） */
  const range = useMemo(() => {
    const vals = els.map((e) => e[mode as keyof ElementData] as number | null).filter((v) => v != null) as number[]
    if (!vals.length) return { min: 0, max: 1 }
    return { min: Math.min(...vals), max: Math.max(...vals) }
  }, [els, mode])

  /* SVG 布局：主表 y 1-7，镧系 ypos 9 → 行 8，锕系 ypos 10 → 行 9；每格 60×62 */
  const CELL_W = 60, CELL_H = 62, ROW_H = 62
  const svgY = (ypos: number) => (ypos <= 7 ? ypos : ypos - 1) * ROW_H - ROW_H

  /* 桌面点格子=侧栏详情；移动端点格子=底部 sheet（isMobile 分流，防桌面误出 sheet） */
  const pick = (el: ElementData) => { setSelected(el); setMobileOpen(isMobile) }

  /* 详情趋势数据：同族电离能（x=周期）+ 同周期电负性（x=族） */
  const groupTrend = useMemo(() => {
    if (!selected || selected.group == null) return null
    const pts = els
      .filter((e) => e.group === selected.group && e.ionization_energy != null && e.number <= 88)
      .sort((a, b) => a.period - b.period)
      .map((e) => ({ x: e.period, label: e.name_zh, value: e.ionization_energy }))
    return pts.length >= 2 ? pts : null
  }, [els, selected])

  const periodTrend = useMemo(() => {
    if (!selected || selected.number > 88) return null
    const pts = els
      .filter((e) => e.period === selected.period && e.electronegativity != null && e.group != null)
      .sort((a, b) => (a.group! - b.group!))
      .map((e) => ({ x: e.group!, label: e.name_zh, value: e.electronegativity }))
    return pts.length >= 2 ? pts : null
  }, [els, selected])

  const detail = selected && (
    <div className="pt-detail">
      <div className="pt-detail-head">
        <div className="pt-detail-symbol" style={{ color: 'var(--text-primary)' }}>{selected.symbol}</div>
        <div>
          <div className="pt-detail-name">{selected.name_zh} · {selected.name}</div>
          <div className="pt-detail-sub">第 {selected.number} 号元素 · {selected.category_zh} · {selected.phase_zh}</div>
        </div>
        <button className="pt-detail-close" onClick={() => { setSelected(null); setMobileOpen(false) }} aria-label="关闭">
          <XIcon size={16} />
        </button>
      </div>
      <div className="pt-prop-grid">
        {([
          ['原子量', selected.atomic_mass == null ? '—' : String(selected.atomic_mass), ''],
          ['密度', selected.density == null ? '—' : `${selected.density} g/cm³`, ''],
          ['熔点', fmtTemp(selected.melt), ''],
          ['沸点', fmtTemp(selected.boil), ''],
          ['电负性', fmtSigned(selected.electronegativity), ''],
          ['第一电离能', selected.ionization_energy == null ? '—' : `${selected.ionization_energy} kJ/mol`, ''],
          ['电子亲和能', selected.electron_affinity == null ? '—' : `${selected.electron_affinity} kJ/mol`, ''],
          ['原子半径', selected.atomic_radius == null ? '—' : `${selected.atomic_radius} pm`, ''],
        ] as [string, string, string][]).map(([k, v]) => (
          <div className="pt-prop" key={k}><span className="pt-prop-k">{k}</span><span className="pt-prop-v">{v}</span></div>
        ))}
      </div>
      {selected.electron_configuration && (
        <div className="pt-config">电子构型：{selected.electron_configuration}</div>
      )}
      <div className="pt-trends">
        {groupTrend ? (
          <div className="pt-trend">
            <div className="pt-trend-title">同族第一电离能（kJ/mol）</div>
            <ResponsiveContainer width="100%" height={120}>
              <LineChart data={groupTrend} margin={{ top: 8, right: 8, bottom: 4, left: -18 }}>
                <XAxis dataKey="x" tick={{ fontSize: 10 }} label={{ value: '周期', position: 'insideBottomRight', offset: -2, fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                <Tooltip formatter={(v: any) => [`${Math.round(v)} kJ/mol`, '电离能']} labelFormatter={(x) => `第 ${x} 周期`} />
                <Line type="monotone" dataKey="value" stroke="var(--accent)" strokeWidth={2} dot={{ r: 2.5 }} />
                <ReferenceDot x={selected.period} y={selected.ionization_energy ?? undefined} r={5} fill="var(--danger)" stroke="var(--bg-primary)" strokeWidth={1.5} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : <div className="pt-trend-empty">该元素无同族趋势数据（镧系/锕系无族号）</div>}
        {periodTrend ? (
          <div className="pt-trend">
            <div className="pt-trend-title">同周期电负性</div>
            <ResponsiveContainer width="100%" height={120}>
              <LineChart data={periodTrend} margin={{ top: 8, right: 8, bottom: 4, left: -22 }}>
                <XAxis dataKey="x" tick={{ fontSize: 10 }} label={{ value: '族', position: 'insideBottomRight', offset: -2, fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                <Tooltip formatter={(v: any) => [v, '电负性']} labelFormatter={(x) => `第 ${x} 族`} />
                <Line type="monotone" dataKey="value" stroke="var(--accent)" strokeWidth={2} dot={{ r: 2.5 }} />
                <ReferenceDot x={selected.group ?? 0} y={selected.electronegativity ?? undefined} r={5} fill="var(--danger)" stroke="var(--bg-primary)" strokeWidth={1.5} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : <div className="pt-trend-empty">该元素无同周期趋势数据</div>}
      </div>
      <div className="pt-actions">
        {/* T43-C3：带着当前元素问小元——?ask= 深链由 ChatPage 初始化消费进输入框 */}
        <button className="pt-ask" onClick={() => navigate('/chat?ask=' + encodeURIComponent('介绍一下' + selected.name_zh + '（' + selected.symbol + '）'))}>问一问小元</button>
      </div>
      {selected.summary && <div className="pt-summary">{selected.summary}</div>}
    </div>
  )

  return (
    <div className="pt-page">
      <header className="pt-header">
        {hideBack ? null : onClose ? (
          <button onClick={onClose} className="pt-back"><ArrowLeftIcon size={14} /> 返回对话</button>
        ) : (
          <Link to="/chat" className="pt-back"><ArrowLeftIcon size={14} /> 返回对话</Link>
        )}
        <span className="pt-title">元素周期表</span>
        <div className="pt-spacer" />
        <Select value={mode} onChange={(m) => { setMode(m); setSelected(null); setMobileOpen(false) }}
          ariaLabel="着色模式" options={VIEW_MODES.map((m) => ({ value: m.key, label: m.label }))} />
      </header>

      {loading && <div className="pt-state">加载元素数据…</div>}
      {error && <div className="pt-error">{error}</div>}

      {!loading && !error && (
        <div className="pt-body">
          <div className="pt-table-wrap">
            <svg viewBox="0 0 1080 660" className="pt-svg" role="img" aria-label="元素周期表">
              {els.map((el) => {
                const fill = isHeat ? heatColor(el[mode as keyof ElementData] as number | null, range.min, range.max) : undefined
                const sel = selected?.number === el.number
                return (
                  <g key={el.number} className={`pt-cell${isHeat ? (fill ? ' pt-cell-heat' : ' pt-cell-null') : ` ${catClass(el)}`}`} onClick={() => pick(el)}>
                    <rect x={(el.xpos - 1) * CELL_W} y={svgY(el.ypos)} width={CELL_W - 1} height={CELL_H - 1} rx={3}
                      className={`${isHeat ? `pt-heat${fill ? '' : ' pt-null'}` : ''}${sel ? ' pt-sel' : ''}`}
                      style={fill ? { fill } : undefined} />
                    <text x={(el.xpos - 1) * CELL_W + 4} y={svgY(el.ypos) + 12} className="pt-cell-num" textAnchor="start">{el.number}</text>
                    <text x={(el.xpos - 1) * CELL_W + CELL_W / 2} y={svgY(el.ypos) + 37} className="pt-cell-symbol" textAnchor="middle">{el.symbol}</text>
                    <text x={(el.xpos - 1) * CELL_W + CELL_W / 2} y={svgY(el.ypos) + 53} className="pt-cell-name" textAnchor="middle">{el.name_zh}</text>
                  </g>
                )
              })}
              <text x={2 * CELL_W + CELL_W / 2} y={svgY(9) - 12} className="pt-lanthanide-note" textAnchor="middle">镧系</text>
              <text x={2 * CELL_W + CELL_W / 2} y={svgY(10) - 12} className="pt-lanthanide-note" textAnchor="middle">锕系</text>
            </svg>
            {isHeat ? (
              <div className="pt-legend">
                <span>{modeDef.label} 低</span>
                <div className="pt-legend-bar" />
                <span>高</span>
                <span className="pt-legend-null">· 灰 = 无数据</span>
              </div>
            ) : (
              <div className="pt-legend">
                {[['pt-alkali', '碱金属'], ['pt-alkaline', '碱土金属'], ['pt-transition', '过渡金属'], ['pt-post', '贫金属'],
                  ['pt-metalloid', '类金属'], ['pt-nonmetal', '非金属'], ['pt-halogen', '卤素'], ['pt-noble', '稀有气体'],
                  ['pt-lanthanide', '镧系'], ['pt-actinide', '锕系']].map(([cls, label]) => (
                  <span key={cls} className="pt-legend-item"><i className={cls} />{label}</span>
                ))}
              </div>
            )}
          </div>
          {selected && !mobileOpen && !isMobile && <aside className="pt-detail-side">{detail}</aside>}
        </div>
      )}

      {selected && mobileOpen && isMobile && (
        <div className="pt-sheet-mask" onClick={() => { setMobileOpen(false); setSelected(null) }}>
          <div className="pt-sheet" onClick={(e) => e.stopPropagation()}>
            {detail}
          </div>
        </div>
      )}
    </div>
  )
}
