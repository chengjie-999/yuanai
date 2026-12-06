import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { API_BASE, authHeaders, uploadDataset } from '../api'
import Select from '../components/common/Select'
import { ArrowLeftIcon, LeafIcon, PauseIcon, PlayIcon } from '../components/icons'
import { useIsMobile } from '../hooks/useIsMobile'
import './EcoSimPage.css'

/* T44 生态模拟页（2026-12-06）：参数面板 → 云端受控端点 /simulation/run →
   空间动画回放（SVG 字符网格）+ 种群时序图 + LV 相图 + 数据集落库 + 问一问深链。
   数据流：对话预览工具 run_ecosim 限 200 步免费；本页完整实验走计费端点。 */

type ModelKey = 'lv' | 'wolf-sheep'

/* 参数白名单镜像（与 yuanai_core/pure/ecosim.py 的 SPECS 同步——前端只做输入
   提示，后端 validate_params 才是权威校验，超范围回人话错误） */
interface ParamDef { key: string; label: string; lo: number; hi: number; step: string; def: number }

const LV_PARAMS: ParamDef[] = [
  { key: 'alpha', label: '猎物增长率', lo: 0, hi: 5, step: '0.1', def: 1 },
  { key: 'beta', label: '捕食率', lo: 0, hi: 1, step: '0.05', def: 0.1 },
  { key: 'delta', label: '转化率', lo: 0, hi: 1, step: '0.05', def: 0.1 },
  { key: 'gamma', label: '捕食者死亡率', lo: 0, hi: 5, step: '0.1', def: 0.5 },
  { key: 'prey0', label: '初始猎物', lo: 1, hi: 10000, step: '1', def: 40 },
  { key: 'predator0', label: '初始捕食者', lo: 1, hi: 10000, step: '1', def: 9 },
  { key: 'duration', label: '模拟时长', lo: 1, hi: 100, step: '1', def: 30 },
  { key: 'steps', label: '输出点数', lo: 10, hi: 500, step: '1', def: 400 },
]

const ABM_PARAMS: ParamDef[] = [
  { key: 'grid', label: '网格边长', lo: 10, hi: 40, step: '1', def: 32 },
  { key: 'wolves0', label: '初始狼数', lo: 0, hi: 500, step: '1', def: 20 },
  { key: 'sheep0', label: '初始羊数', lo: 0, hi: 2000, step: '1', def: 100 },
  { key: 'wolf_gain', label: '狼获能', lo: 1, hi: 100, step: '1', def: 30 },
  { key: 'sheep_gain', label: '羊获能', lo: 0.5, hi: 50, step: '0.5', def: 4 },
  { key: 'wolf_reproduce', label: '狼繁殖率', lo: 0, hi: 0.5, step: '0.01', def: 0.05 },
  { key: 'sheep_reproduce', label: '羊繁殖率', lo: 0, hi: 0.5, step: '0.01', def: 0.04 },
  { key: 'grass_regrow_time', label: '草再生步数', lo: 1, hi: 100, step: '1', def: 30 },
  { key: 'max_steps', label: '模拟步数', lo: 10, hi: 500, step: '1', def: 400 },
]

const modelDefs = (m: ModelKey) => (m === 'lv' ? LV_PARAMS : ABM_PARAMS)

function defParams(m: ModelKey): Record<string, string> {
  const out: Record<string, string> = {}
  modelDefs(m).forEach((p) => { out[p.key] = String(p.def) })
  return out
}

interface Frame { step: number; grid: string[] }

interface SimResult {
  model: ModelKey
  params: Record<string, number>
  seed: number
  series: Array<Record<string, number>>
  frames?: Frame[]
  summary: Record<string, any>
}

const MODEL_NAME: Record<ModelKey, string> = {
  'lv': 'Lotka-Volterra 捕食者-猎物模型',
  'wolf-sheep': '狼羊草空间模拟',
}

export default function EcoSimPage({ onClose, hideBack }: {
  onClose?: () => void; hideBack?: boolean
} = {}) {
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const isMobile = useIsMobile()
  // T44-C3 深链预填：?model=/?seed=/?wolves0=… 白名单参数直接进面板
  // （对话工具卡「打开面板」直达；浮窗形态 ChatPage resolvePanel 传 props {}）
  const [model, setModel] = useState<ModelKey>(() => (sp.get('model') === 'lv' ? 'lv' : 'wolf-sheep'))
  const [params, setParams] = useState<Record<string, string>>(() => {
    const m: ModelKey = sp.get('model') === 'lv' ? 'lv' : 'wolf-sheep'
    const out = defParams(m)
    modelDefs(m).forEach((p) => { const v = sp.get(p.key); if (v !== null) out[p.key] = v })
    return out
  })
  const [seed, setSeed] = useState(sp.get('seed') || '1')
  const [result, setResult] = useState<SimResult | null>(null)
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)
  const [frameIdx, setFrameIdx] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploaded, setUploaded] = useState<{ id: number; name: string } | null>(null)
  const [uploadErr, setUploadErr] = useState('')

  const frames = result?.frames || []

  const switchModel = (m: string) => {
    setModel(m as ModelKey); setParams(defParams(m as ModelKey))
    setResult(null); setError(''); setUploaded(null); setUploadErr('')
  }

  const run = async () => {
    if (running) return
    setRunning(true); setError(''); setResult(null); setUploaded(null); setUploadErr('')
    const body: Record<string, number> = {}
    for (const p of modelDefs(model)) {
      const raw = (params[p.key] || '').trim()
      if (raw === '') { body[p.key] = p.def; continue }
      const v = Number(raw)
      if (!Number.isFinite(v)) { setError(`参数「${p.label}」不是数字`); setRunning(false); return }
      body[p.key] = v
    }
    const sd = Number((seed || '').trim())
    if (!Number.isInteger(sd) || sd < 0) { setError('随机种子须为非负整数'); setRunning(false); return }
    try {
      const res = await fetch(`${API_BASE}/simulation/run`, {
        method: 'POST',
        headers: { ...authHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, params: body, seed: sd }),
      })
      if (!res.ok) {
        // 400=参数错误（不扣费）/ 402=免费额度用完——后端 detail 已是人话，直接显示
        let msg = `请求失败（${res.status}）`
        try {
          const d = await res.json()
          if (d?.detail) msg = typeof d.detail === 'string' ? d.detail : msg
        } catch { /* 非 JSON 响应兜底用状态码文案 */ }
        setError(msg)
        return
      }
      const data = await res.json() as SimResult
      setResult(data); setFrameIdx(0); setPlaying(false)
    } catch {
      setError('网络异常，请稍后再试')
    } finally {
      setRunning(false)
    }
  }

  /* 动画播放：约 4.5 帧/秒，到尾帧自动停 */
  useEffect(() => {
    if (!playing || !frames.length) return
    const t = setInterval(() => {
      setFrameIdx((i) => {
        if (i + 1 >= frames.length) { setPlaying(false); return i }
        return i + 1
      })
    }, 220)
    return () => clearInterval(t)
  }, [playing, frames])

  const togglePlay = () => {
    if (playing) { setPlaying(false); return }
    if (frameIdx >= frames.length - 1) setFrameIdx(0)
    setPlaying(true)
  }

  /* 当前帧格子（只渲染非空格子；. = 空地） */
  const frame = frames[frameIdx]
  const cells = useMemo(() => {
    if (!frame) return null
    const out: { x: number; y: number; c: string }[] = []
    frame.grid.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) {
        const c = row[x]
        if (c !== '.') out.push({ x, y, c })
      }
    })
    return out
  }, [frame])

  /* LV 相图：散点降采样到 ≤120 点（400 点全画会糊成一团） */
  const phasePts = useMemo(() => {
    if (!result || result.model !== 'lv') return []
    const s = result.series
    const step = Math.max(1, Math.ceil(s.length / 120))
    return s.filter((_, i) => i % step === 0).map((p) => ({ x: p.prey, y: p.predator }))
  }, [result])

  /* 数据集落库：series → CSV（BOM 防 Excel 乱码）→ 前端上传单点 uploadDataset */
  const saveDataset = async () => {
    if (!result || uploading) return
    setUploading(true); setUploadErr('')
    try {
      const head = result.model === 'lv' ? 't,prey,predator' : 'step,wolves,sheep,grass'
      const rows = result.series.map((p) => result.model === 'lv'
        ? [p.t, p.prey, p.predator].join(',')
        : [p.step, p.wolves, p.sheep, p.grass].join(','))
      const csv = '﻿' + head + '\n' + rows.join('\n')
      const name = `ecosim_${result.model}_seed${result.seed}.csv`
      const file = new File([csv], name, { type: 'text/csv' })
      const up = await uploadDataset(file)
      setUploaded({ id: Number(up?.id), name: up?.name || name })
    } catch {
      setUploadErr('保存失败，请稍后再试')
    } finally {
      setUploading(false)
    }
  }

  /* 问一问深链（同 T43：?ask= 由 ChatPage 初始化消费进输入框） */
  const ask = () => {
    if (!result) return
    const s = result.summary
    const digest = result.model === 'lv'
      ? `猎物终值 ${s.final_prey}、峰值 ${s.peak_prey}；捕食者终值 ${s.final_predator}、峰值 ${s.peak_predator}`
      : `狼终值 ${s.final_wolves}、峰值 ${s.peak_wolves}；羊终值 ${s.final_sheep}、峰值 ${s.peak_sheep}${s.extinctions?.length ? `；已灭绝：${s.extinctions.join('、')}` : ''}`
    navigate('/chat?ask=' + encodeURIComponent(
      `解读我的${MODEL_NAME[result.model]}结果（seed ${result.seed}）：${digest}`))
  }

  /* 结论卡 chips（无结果时 s 为空对象占位，chips 本身由 result 三元守卫） */
  const s: Record<string, any> = result ? result.summary : {}
  const chips: [string, string][] = result ? (result.model === 'lv' ? [
    ['猎物终值', String(s.final_prey)],
    ['捕食者终值', String(s.final_predator)],
    ['猎物峰值', String(s.peak_prey)],
    ['捕食者峰值', String(s.peak_predator)],
    ['守恒量误差', `${(Number(s.conservation_error) * 100).toFixed(3)}%`],
  ] : [
    ['狼终值', String(s.final_wolves)],
    ['羊终值', String(s.final_sheep)],
    ['草占比', `${Math.round(Number(s.final_grass) * 100)}%`],
    ['狼峰值', String(s.peak_wolves)],
    ['羊峰值', String(s.peak_sheep)],
  ]) : []

  return (
    <div className="eco-page">
      <header className="eco-header">
        {hideBack ? null : onClose ? (
          <button onClick={onClose} className="eco-back"><ArrowLeftIcon size={14} /> 返回对话</button>
        ) : (
          <Link to="/chat" className="eco-back"><ArrowLeftIcon size={14} /> 返回对话</Link>
        )}
        <span className="eco-title"><LeafIcon size={16} /> 生态模拟</span>
        <div className="eco-spacer" />
      </header>

      <div className="eco-body">
        <aside className="eco-panel">
          <div className="eco-panel-row">
            <span className="eco-panel-k">模型</span>
            <Select value={model} onChange={switchModel} ariaLabel="选择模型"
              options={[
                { value: 'wolf-sheep', label: '狼羊草空间模拟' },
                { value: 'lv', label: 'Lotka-Volterra 方程' },
              ]} />
          </div>
          <div className="eco-params">
            {modelDefs(model).map((p) => (
              <label className="eco-param" key={p.key}>
                <span className="eco-param-k">{p.label}</span>
                <input type="number" className="eco-param-input" min={p.lo} max={p.hi} step={p.step}
                  value={params[p.key]} title={p.key}
                  onChange={(e) => setParams((prev) => ({ ...prev, [p.key]: e.target.value }))} />
              </label>
            ))}
            <label className="eco-param">
              <span className="eco-param-k">随机种子</span>
              <input type="number" className="eco-param-input" min={0} max={2147483647} step="1"
                value={seed} title="seed"
                onChange={(e) => setSeed(e.target.value)} />
            </label>
          </div>
          <button className="eco-run" onClick={run} disabled={running}>
            {running ? '模拟中…' : '开始模拟'}
          </button>
          <div className="eco-panel-hint">云端运行 · 免费额度用完按用量计费</div>
        </aside>

        <div className="eco-main">
          {error && <div className="eco-error">{error}</div>}
          {running && <div className="eco-state">模拟运行中…（云端计算，几秒内出结果）</div>}
          {!result && !error && !running && (
            <div className="eco-empty">
              <LeafIcon size={30} />
              <div>选择模型、调整参数，点击「开始模拟」——云端跑完整实验，结果可回放动画、看曲线、存为数据集继续分析</div>
            </div>
          )}

          {result && (
            <div className="eco-results">
              <div className="eco-result-head">
                <span className="eco-result-model">{MODEL_NAME[result.model]}</span>
                <span className="eco-result-meta">seed {result.seed} · {result.series.length} 个观测点</span>
              </div>
              <div className="eco-chips">
                {chips.map(([k, v]) => (
                  <div className="eco-chip" key={k}><span className="eco-chip-k">{k}</span><span className="eco-chip-v">{v}</span></div>
                ))}
                {result.model === 'wolf-sheep' && (s.extinctions?.length
                  ? <div className="eco-chip eco-chip-bad"><span className="eco-chip-k">灭绝</span><span className="eco-chip-v">{s.extinctions.join('、')}</span></div>
                  : <div className="eco-chip eco-chip-good"><span className="eco-chip-k">灭绝</span><span className="eco-chip-v">无</span></div>)}
              </div>

              {result.model === 'wolf-sheep' && frame && (
                <div className="eco-card">
                  <div className="eco-card-title">空间动画（每格一步：狼吃羊、羊吃草）</div>
                  <div className="eco-anim">
                    <svg viewBox={`0 0 ${frame.grid.length} ${frame.grid.length}`} className="eco-grid"
                      role="img" aria-label="狼羊草空间模拟动画">
                      <rect width={frame.grid.length} height={frame.grid.length} fill="var(--eco-grid-bg)" />
                      {cells?.map((c, i) => (
                        <rect key={i} x={c.x} y={c.y} width={0.92} height={0.92}
                          fill={c.c === 'g' ? 'var(--eco-grass)' : c.c === 's' ? 'var(--eco-sheep)' : 'var(--eco-wolf)'} />
                      ))}
                    </svg>
                    <div className="eco-anim-ctl">
                      <button className="eco-anim-btn" onClick={togglePlay} aria-label={playing ? '暂停' : '播放'}>
                        {playing ? <PauseIcon size={14} /> : <PlayIcon size={14} />}
                      </button>
                      <input type="range" className="eco-scrub" min={0} max={frames.length - 1} value={frameIdx}
                        aria-label="动画进度"
                        onChange={(e) => { setFrameIdx(Number(e.target.value)); setPlaying(false) }} />
                      <span className="eco-anim-step">第 {frame.step} 步</span>
                    </div>
                    <div className="eco-legend">
                      <span className="eco-legend-item"><i className="eco-lg-grass" />草</span>
                      <span className="eco-legend-item"><i className="eco-lg-sheep" />羊</span>
                      <span className="eco-legend-item"><i className="eco-lg-wolf" />狼</span>
                    </div>
                  </div>
                </div>
              )}

              <div className="eco-card">
                <div className="eco-card-title">{result.model === 'lv' ? '种群数量变化' : '种群与草地占比变化（草为右轴）'}</div>
                <ResponsiveContainer width="100%" height={isMobile ? 200 : 260}>
                  {result.model === 'lv' ? (
                    <LineChart data={result.series} margin={{ top: 6, right: 10, bottom: 0, left: -10 }}>
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                      <XAxis dataKey="t" tick={{ fontSize: 10 }} />
                      <YAxis tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="prey" name="猎物" stroke="var(--eco-prey)" strokeWidth={1.6} dot={false} isAnimationActive={false} />
                      <Line type="monotone" dataKey="predator" name="捕食者" stroke="var(--eco-predator)" strokeWidth={1.6} dot={false} isAnimationActive={false} />
                    </LineChart>
                  ) : (
                    <LineChart data={result.series} margin={{ top: 6, right: -14, bottom: 0, left: -10 }}>
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                      <XAxis dataKey="step" tick={{ fontSize: 10 }} />
                      <YAxis yAxisId="pop" tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                      <YAxis yAxisId="grass" orientation="right" tick={{ fontSize: 10 }} domain={[0, 1]} />
                      <Tooltip formatter={(v: any, n: any) => [n === '草（右轴）' ? Number(v).toFixed(3) : v, n]} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line yAxisId="pop" type="monotone" dataKey="wolves" name="狼" stroke="var(--eco-wolf)" strokeWidth={1.6} dot={false} isAnimationActive={false} />
                      <Line yAxisId="pop" type="monotone" dataKey="sheep" name="羊" stroke="var(--eco-sheep)" strokeWidth={1.6} dot={false} isAnimationActive={false} />
                      <Line yAxisId="grass" type="monotone" dataKey="grass" name="草（右轴）" stroke="var(--eco-grass)" strokeWidth={1.2} dot={false} isAnimationActive={false} />
                    </LineChart>
                  )}
                </ResponsiveContainer>
              </div>

              {result.model === 'lv' && (
                <div className="eco-card">
                  <div className="eco-card-title">相图（猎物数量 × 捕食者数量，闭合环 = 周期振荡）</div>
                  <ResponsiveContainer width="100%" height={isMobile ? 200 : 260}>
                    <ScatterChart margin={{ top: 6, right: 10, bottom: 0, left: -10 }}>
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                      <XAxis dataKey="x" type="number" name="猎物" tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                      <YAxis dataKey="y" type="number" name="捕食者" tick={{ fontSize: 10 }} domain={['auto', 'auto']} />
                      <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                      <Scatter data={phasePts} fill="var(--accent)" isAnimationActive={false} />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
              )}

              <div className="eco-actions">
                <button className="eco-save" onClick={saveDataset} disabled={uploading}>
                  {uploading ? '保存中…' : '存为数据集'}
                </button>
                <button className="eco-ask" onClick={ask}>问一问小元</button>
              </div>
              {uploaded && (
                <div className="eco-saved">已存入数据集「{uploaded.name}」（id {uploaded.id}）——数据分析里可直接继续分析</div>
              )}
              {uploadErr && <div className="eco-error-inline">{uploadErr}</div>}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
