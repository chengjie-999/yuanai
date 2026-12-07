import { useState, useEffect } from 'react'
import Select from './common/Select'
import { getStoredModel, setStoredModel, fetchModels, getStoredEffort, setStoredEffort, getStoredPaceMode, setStoredPaceMode, getStoredPaceSpeed, setStoredPaceSpeed, getStoredBubbleAlign, setStoredBubbleAlign } from '../api'
import { fetchCustomModels, saveCustomModels, type CustomModelInfo } from '../api'
import MemoryCard from './MemoryCard'
import PwaInstallCard from './PwaInstallCard'
import { useAutoRead, toggleAutoRead } from '../hooks/useAutoRead'
import { useAnswerTone, toggleAnswerTone } from '../hooks/useAnswerTone'
import { useIsMobile } from '../hooks/useIsMobile'

const C = {
  card: { background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' } as const,
  title: { fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', padding: '16px 20px', borderBottom: '1px solid var(--border-light)' } as const,
  sub: { fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 } as const,
  row: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', borderBottom: '1px solid var(--border-light)', gap: 16 } as const,
  label: { fontSize: 13, color: 'var(--text-primary)', fontWeight: 500 } as const,
  hint: { fontSize: 11, color: 'var(--text-muted)', marginTop: 2 } as const,
  input: { padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border)', fontSize: 13, outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)' } as const,
  select: { padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border)', fontSize: 13, outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)', minWidth: 180 } as const,
  btn: { padding: '8px 18px', borderRadius: 6, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13, fontWeight: 500, cursor: 'pointer' } as const,
}

// 模型分配/音色分配为全局配置（T23-P0 2026-11-22 退回 admin 专属，后台
// 「模型配置」页管理）——用户侧设置页不再展示分配卡
export default function SettingsPage() {
  const isMobile = useIsMobile()
  const [chatModel, setChatModel] = useState(getStoredModel())
  const [models, setModels] = useState<Record<string, { label: string; provider: string }>>({})
  // 自动朗读开关：默认开启，与顶部栏喇叭共用 useAutoRead 同步
  const autoRead = useAutoRead()
  // 回答完成提示音（U5，默认开启）
  const answerTone = useAnswerTone()
  // 2026-11-14 子页面化：执行位置 / 推理强度 / 数据集（写 localStorage + 事件同步聊天页）
  const [backendLocal, setBackendLocal] = useState<'auto' | 'cloud' | 'local'>(() => {
    try { const v = localStorage.getItem('chatBackend'); return v === 'cloud' || v === 'local' ? v : 'auto' } catch { return 'auto' }
  })
  const [effortLocal, setEffortLocal] = useState<'low' | 'medium' | 'high'>(getStoredEffort())
  // 展示节奏（T37-C4：拿全后重放 + 阅读速度；localStorage 持久化，聊天页挂载时读取）
  const [paceModeLocal, setPaceModeLocal] = useState<'replay' | 'stream'>(getStoredPaceMode())
  const [paceSpeedLocal, setPaceSpeedLocal] = useState<number>(getStoredPaceSpeed())
  // 用户气泡位置（T47 二次反馈 2026-12-07：默认靠右，可改靠左；事件同步聊天页）
  const [bubbleAlignLocal, setBubbleAlignLocal] = useState<'right' | 'left'>(getStoredBubbleAlign())
  const [dsList, setDsList] = useState<{ id: number; name: string; row_count: number }[]>([])
  const [dsLoading, setDsLoading] = useState(false)
  const loadDs = () => {
    setDsLoading(true)
    import('../api').then(({ fetchDatasets }) => fetchDatasets()
      .then((list: any[]) => { setDsList(Array.isArray(list) ? list : []); setDsLoading(false) })
      .catch(() => setDsLoading(false)))
  }
  useEffect(() => {
    fetchModels().then(setModels)
  }, [])
  // 自定义模型（用户自持 API Key，2026-11-15）
  const [customModels, setCustomModels] = useState<CustomModelInfo[]>([])
  const [cmName, setCmName] = useState('')
  const [cmBase, setCmBase] = useState('')
  const [cmKey, setCmKey] = useState('')
  const [cmOverseas, setCmOverseas] = useState(false)
  const [cmBusy, setCmBusy] = useState(false)
  const [cmMsg, setCmMsg] = useState('')
  useEffect(() => { fetchCustomModels().then(setCustomModels) }, [])

  const cmSave = async (next: CustomModelInfo[], newKeys: Record<string, string>) => {
    setCmBusy(true)
    setCmMsg('')
    const res = await saveCustomModels(
      next.map((m) => ({ name: m.name, base_url: m.base_url, overseas: m.overseas })),
      newKeys)
    setCmBusy(false)
    if (res.ok) {
      setCustomModels(await fetchCustomModels())
      setCmKey('')
      setCmMsg('已保存')
    } else {
      setCmMsg(res.error || '保存失败')
    }
  }

  const cmAdd = () => {
    const name = cmName.trim()
    if (!name || !/^[\w.\-]{1,64}$/.test(name)) { setCmMsg('模型名只能包含字母数字、点、横线（≤64 字符）'); return }
    if (customModels.length >= 5) { setCmMsg('最多 5 个自定义模型'); return }
    if (!cmBase.trim()) { setCmMsg('请填写 base_url（如 https://api.anthropic.com 或兼容网关地址）'); return }
    if (!cmKey.trim()) { setCmMsg('请填写 API Key'); return }
    const next = [...customModels.filter((m) => m.name !== name),
      { name, base_url: cmBase.trim().replace(/\/$/, ''), overseas: cmOverseas, has_key: true }]
    cmSave(next, { [name]: cmKey.trim() })
  }

  const cmRemove = (name: string) => {
    cmSave(customModels.filter((m) => m.name !== name), {})
  }

  const modelOptions = Object.entries(models).map(([id, v]) => ({
    value: id,
    label: id,  // 真实模型 ID（显示名无意义）
    provider: v.provider,
  }))

  return (
    <div style={{ height: '100%', overflow: 'auto', background: 'var(--bg-secondary)', padding: isMobile ? '20px 16px' : '32px 24px' }}>
      <div style={{ maxWidth: 680, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 16 }}>
        <h1 style={{ fontSize: 20, fontWeight: 700, color: 'var(--text-primary)', margin: '0 0 4px' }}>设置</h1>

        {/* ---- 模型配置 ---- */}
        <div style={C.card}>
          <div style={C.title}>模型配置</div>
          <div style={C.row}>
            <div>
              <div style={C.label}>默认对话模型</div>
              <div style={C.hint}>新对话使用的 AI 模型</div>
            </div>
            <Select
              value={chatModel}
              onChange={(v) => { setChatModel(v); setStoredModel(v) }}
              ariaLabel="默认对话模型"
              options={modelOptions.map((m) => ({ value: m.value, label: m.label }))}
              style={{ minWidth: 180 }}
            />
          </div>
        </div>

        {/* ---- 自动朗读（默认开启，与输入区「朗读」按钮共用 localStorage 键） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            自动朗读
            <span style={C.sub}>　AI 回复完成后自动出声（顶部栏喇叭图标与这里同步）</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none' }}>
            <div style={{ flex: 1 }}>
              <div style={C.label}>默认开启自动朗读</div>
              <div style={C.hint}>关闭后需手动点击气泡上的喇叭图标朗读；也可随时点击顶部栏喇叭快速开关</div>
            </div>
            <button onClick={() => toggleAutoRead()} role="switch" aria-checked={autoRead}
              aria-label={autoRead ? '关闭自动朗读' : '开启自动朗读'}
              style={{
                width: 40, height: 22, borderRadius: 11, border: 'none', cursor: 'pointer',
                position: 'relative', flexShrink: 0,
                background: autoRead ? 'var(--accent)' : 'var(--border)',
                transition: 'background 0.2s',
              }}>
              <span style={{
                position: 'absolute', top: 2, left: autoRead ? 20 : 2,
                width: 18, height: 18, borderRadius: '50%', background: '#fff',
                transition: 'left 0.2s',
              }} />
            </button>
          </div>
        </div>

        {/* ---- 展示节奏（T37-C4：拿全后重放 + 阅读速度；TTS 惯例 0.5x–2x 默认 1x） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            展示节奏
            <span style={C.sub}>　AI 回答的展示方式与速度（文字与朗读同速）</span>
          </div>
          <div style={C.row}>
            <div style={{ flex: 1 }}>
              <div style={C.label}>拿全后重放</div>
              <div style={C.hint}>默认：全部内容生成后按阅读速度逐字展示，朗读同步；关闭=边生成边展示（打字速度，首字更快）</div>
            </div>
            <button onClick={() => { const v = paceModeLocal === 'replay' ? 'stream' : 'replay'; setPaceModeLocal(v); setStoredPaceMode(v) }}
              role="switch" aria-checked={paceModeLocal === 'replay'}
              aria-label={paceModeLocal === 'replay' ? '关闭拿全后重放' : '开启拿全后重放'}
              style={{
                width: 40, height: 22, borderRadius: 11, border: 'none', cursor: 'pointer',
                position: 'relative', flexShrink: 0,
                background: paceModeLocal === 'replay' ? 'var(--accent)' : 'var(--border)',
                transition: 'background 0.2s',
              }}>
              <span style={{
                position: 'absolute', top: 2, left: paceModeLocal === 'replay' ? 20 : 2,
                width: 18, height: 18, borderRadius: '50%', background: '#fff',
                transition: 'left 0.2s',
              }} />
            </button>
          </div>
          <div style={{ ...C.row, borderBottom: 'none', opacity: paceModeLocal === 'replay' ? 1 : 0.55 }}>
            <div style={{ flex: 1 }}>
              <div style={C.label}>展示速度</div>
              <div style={C.hint}>1x=阅读速度（8 字/秒），0.5x–2x 可调</div>
            </div>
            <input type="range" min={0.5} max={2} step={0.1} value={paceSpeedLocal}
              disabled={paceModeLocal !== 'replay'} aria-label="展示速度"
              onChange={(e) => { const v = parseFloat(e.target.value); setPaceSpeedLocal(v); setStoredPaceSpeed(v) }}
              style={{ width: 150, accentColor: 'var(--accent)', cursor: paceModeLocal === 'replay' ? 'pointer' : 'default' }} />
            <span style={{ width: 44, textAlign: 'right', color: 'var(--text-secondary)', fontSize: 13 }}>{paceSpeedLocal.toFixed(1)}x</span>
          </div>
        </div>

        {/* ---- 气泡布局（T47 二次反馈 2026-12-07 用户拍板「用户气泡靠右，
             改到设置里，默认靠右」） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            气泡布局
            <span style={C.sub}>　微信/豆包式默认：用户气泡靠右；习惯左侧可改</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none', gap: 8 }}>
            {(['right', 'left'] as const).map((v) => (
              <button key={v} onClick={() => {
                setStoredBubbleAlign(v)
                setBubbleAlignLocal(v)
                window.dispatchEvent(new Event('yuan-bubble-align-changed'))
              }}
                aria-label={v === 'right' ? '用户气泡靠右' : '用户气泡靠左'}
                style={{ flex: 1, border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer',
                  padding: '6px 0', fontSize: 12.5, fontWeight: 600,
                  background: bubbleAlignLocal === v ? 'var(--accent-light)' : 'transparent',
                  color: bubbleAlignLocal === v ? 'var(--accent)' : 'var(--text-secondary)', transition: 'all 0.15s' }}>
                {v === 'right' ? '靠右（默认）' : '靠左'}
              </button>
            ))}
          </div>
        </div>

        {/* ---- 执行位置（2026-11-14 子页面化：从输入区移入） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            执行位置
            <span style={C.sub}>　自动：本机优先，离线回退云端；本机：强制本机（离线报错）</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none', gap: 8 }}>
            {(['cloud', 'auto', 'local'] as const).map((b) => (
              <button key={b} onClick={() => {
                try { localStorage.setItem('chatBackend', b) } catch { /* 忽略 */ }
                setBackendLocal(b)
                window.dispatchEvent(new Event('yuan-backend-changed'))
              }}
                aria-label={b === 'cloud' ? '云端' : b === 'auto' ? '自动' : '本机'}
                style={{ flex: 1, border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer',
                  padding: '6px 0', fontSize: 12.5, fontWeight: 600,
                  background: backendLocal === b ? 'var(--accent-light)' : 'transparent',
                  color: backendLocal === b ? 'var(--accent)' : 'var(--text-secondary)', transition: 'all 0.15s' }}>
                {b === 'cloud' ? '云端' : b === 'auto' ? '自动（推荐）' : '本机'}
              </button>
            ))}
          </div>
        </div>

        {/* ---- 推理强度（2026-11-14 子页面化；三档） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            推理强度
            <span style={C.sub}>　快答省时；深思适合复杂任务（仅 DeepSeek 系列生效）</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none', gap: 8 }}>
            {(['low', 'medium', 'high'] as const).map((v) => (
              <button key={v} onClick={() => {
                setStoredEffort(v)
                setEffortLocal(v)
                window.dispatchEvent(new Event('yuan-effort-changed'))
              }}
                aria-label={v === 'low' ? '快答' : v === 'medium' ? '均衡' : '深思'}
                style={{ flex: 1, border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer',
                  padding: '6px 0', fontSize: 12.5, fontWeight: 600,
                  background: effortLocal === v ? 'var(--accent-light)' : 'transparent',
                  color: effortLocal === v ? 'var(--accent)' : 'var(--text-secondary)', transition: 'all 0.15s' }}>
                {v === 'low' ? '快答' : v === 'medium' ? '均衡' : '深思'}
              </button>
            ))}
          </div>
        </div>

        {/* ---- 数据集（2026-11-14 子页面化：历史数据集引用复制） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            数据集
            <span style={C.sub}>　点击复制引用文本，回到对话粘贴即可使用（或直接用输入框回形针上传）</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none', flexDirection: 'column', alignItems: 'stretch', gap: 6 }}>
            {dsList.length === 0 ? (
              <button onClick={loadDs}
                style={{ border: '1px solid var(--border)', borderRadius: 8, background: 'none',
                  cursor: 'pointer', fontSize: 12.5, color: 'var(--text-secondary)', padding: '6px 0' }}>
                {dsLoading ? '加载中…' : '加载历史数据集'}
              </button>
            ) : dsList.map((ds) => (
              <button key={ds.id}
                onClick={() => {
                  const ref = ` [数据集 #${ds.id}: ${ds.name}]`
                  navigator.clipboard?.writeText(ref).catch(() => {})
                  window.alert(`已复制引用：${ref}\n\n回到对话粘贴进输入框即可。`)
                }}
                style={{ border: '1px solid var(--border-light)', borderRadius: 8, background: 'var(--bg-input)',
                  cursor: 'pointer', padding: '6px 10px', fontSize: 12.5, color: 'var(--text-primary)',
                  display: 'flex', alignItems: 'center', gap: 8, textAlign: 'left' }}>
                <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{ds.name}</span>
                <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>{ds.row_count} 行</span>
              </button>
            ))}
          </div>
        </div>

        {/* ---- 回答完成提示音（U5 通用体验 2026-10-25，默认开启） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            回答完成提示音
            <span style={C.sub}>　生成结束时响一声，切走窗口也知道答完了</span>
          </div>
          <div style={{ ...C.row, borderBottom: 'none' }}>
            <div style={{ flex: 1 }}>
              <div style={C.label}>默认开启提示音</div>
              <div style={C.hint}>仅在切走窗口/浏览其他标签时提醒；关闭后完全静音</div>
            </div>
            <button onClick={() => toggleAnswerTone()} role="switch" aria-checked={answerTone}
              aria-label={answerTone ? '关闭回答完成提示音' : '开启回答完成提示音'}
              style={{
                width: 40, height: 22, borderRadius: 11, border: 'none', cursor: 'pointer',
                position: 'relative', flexShrink: 0,
                background: answerTone ? 'var(--accent)' : 'var(--border)',
                transition: 'background 0.2s',
              }}>
              <span style={{
                position: 'absolute', top: 2, left: answerTone ? 20 : 2,
                width: 18, height: 18, borderRadius: '50%', background: '#fff',
                transition: 'left 0.2s',
              }} />
            </button>
          </div>
        </div>

        {/* ---- 我的记忆（透明可编辑的长期记忆，自加载组件） ---- */}
        <MemoryCard />

        {/* ---- vault 同步说明（只读；配置在本机 Agent 托盘） ---- */}
        <div style={C.card}>
          <div style={C.title}>
            vault 同步
            <span style={C.sub}>　Obsidian ↔ 知识星球 双向同步（本机 Agent 托盘配置）</span>
          </div>
          <div style={{ ...C.row, flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.8 }}>
              1. 本机 Agent 托盘右键 →「设置 vault 路径...」选择 Obsidian 仓库里的「知识星球」目录<br />
              2. 勾选「vault 同步」→ 重启 Agent<br />
              3. 笔记互相自动同步：vault 改动上传、网页改动落盘；双改时本地赢，云端版存为 <span style={{ fontFamily: 'monospace', fontSize: 11.5 }}>*.conflict-*.md</span>
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              同步状态见本页知识星球页右上角徽标；配置存于本机 data/agent_config.json
            </div>
          </div>
        </div>

        {/* ---- 安装到桌面（PWA，T17 2026-11-18：零资质 App 级全屏体验） ---- */}
        <PwaInstallCard />

        {/* ---- 自定义模型（用户自持 API Key，2026-11-15 最稳定最合规通道） ---- */}
        <div style={C.card}>
          <div style={C.title}>自定义模型（自备 API Key）</div>
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12, lineHeight: 1.7 }}>
            接入 Claude / GPT 等海外模型：填你自己的 API Key，费用直接与模型官方结算（平台不代付）。
            base_url 填官方端点或你信任的兼容网关；填<b>非境内端点（数据出境）</b>时请勾选确认——
            自持凭证并主动配置，视为同意《用户协议》数据出境条款。
          </div>
          {customModels.length > 0 && (
            <div style={{ marginBottom: 10 }}>
              {customModels.map((m) => (
                <div key={m.name} style={{ ...C.row, padding: '8px 0' }}>
                  <div style={{ fontSize: 13, color: 'var(--text-primary)', fontFamily: 'monospace', fontWeight: 600 }}>{m.name}</div>
                  <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'flex-end' }}>
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.base_url}</span>
                    {m.overseas && <span style={{ fontSize: 11, color: 'var(--warning)', border: '1px solid var(--warning)', borderRadius: 4, padding: '1px 5px' }}>出境</span>}
                    <button onClick={() => cmRemove(m.name)} disabled={cmBusy}
                      style={{ fontSize: 12, padding: '3px 10px', borderRadius: 6, border: '1px solid var(--danger)', background: 'none', color: 'var(--danger)', cursor: 'pointer' }}>
                      删除
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <input value={cmName} onChange={(e) => setCmName(e.target.value)} placeholder="模型名（如 claude-opus-4-8）"
                style={{ flex: 1, minWidth: 150, padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-primary)', fontSize: 12.5 }} />
              <input value={cmBase} onChange={(e) => setCmBase(e.target.value)} placeholder="base_url（https://api.anthropic.com 或兼容网关）"
                style={{ flex: 2, minWidth: 220, padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-primary)', fontSize: 12.5 }} />
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <input value={cmKey} onChange={(e) => setCmKey(e.target.value)} type="password" placeholder="API Key（加密存储，仅自己可用）"
                style={{ flex: 1, minWidth: 200, padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-primary)', fontSize: 12.5 }} />
              <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12.5, color: 'var(--text-secondary)', cursor: 'pointer', whiteSpace: 'nowrap' }}>
                <input type="checkbox" checked={cmOverseas} onChange={(e) => setCmOverseas(e.target.checked)} />
                端点非境内（确认数据出境）
              </label>
              <button onClick={cmAdd} disabled={cmBusy}
                style={{ padding: '7px 16px', borderRadius: 6, border: 'none', background: 'var(--accent)', color: '#fff', cursor: 'pointer', fontSize: 12.5, fontWeight: 600 }}>
                {cmBusy ? '保存中…' : '添加模型'}
              </button>
            </div>
            {cmMsg && <div style={{ fontSize: 12, color: cmMsg === '已保存' ? 'var(--success)' : 'var(--danger)' }}>{cmMsg}</div>}
          </div>
        </div>

        {/* ---- 关于 ---- */}
        <div style={C.card}>
          <div style={C.title}>关于</div>
          <div style={C.row}><div style={C.label}>版本</div><div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>小元AI v2.0</div></div>
          <div style={{ ...C.row, borderBottom: 'none' }}>
            <div style={C.label}>技术栈</div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'monospace' }}>FastAPI + React + LangGraph + MySQL</div>
          </div>
        </div>
      </div>
    </div>
  )
}
