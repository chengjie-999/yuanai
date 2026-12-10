import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ToolCall } from '../types'
import { SCRIPT_LABELS } from '../config/agents'
import MarkdownContent from './MarkdownContent'
import ZoomableImage from './chat/ZoomableImage'
import { ChevronDownIcon, ChevronUpIcon } from './icons'

/* T58（2026-12-09）：执行时长展示——<60s 秒制 1 位小数、≥60s 分秒（业界 Manus/Kimi 口径） */
function fmtDuration(d: number): string {
  const v = Math.max(0, d)
  if (v < 60) return `${Math.round(v * 10) / 10}s`
  return `${Math.floor(v / 60)}m${Math.round(v % 60)}s`
}

function AnimatedDot() {
  return (
    <span style={{ display: 'inline-flex', gap: 2, marginLeft: 4 }}>
      <span style={{ width: 4, height: 4, borderRadius: '50%', background: 'var(--text-muted)', animation: 'pulse 1s ease-in-out infinite' }} />
      <span style={{ width: 4, height: 4, borderRadius: '50%', background: 'var(--text-muted)', animation: 'pulse 1s ease-in-out 0.2s infinite' }} />
      <span style={{ width: 4, height: 4, borderRadius: '50%', background: 'var(--text-muted)', animation: 'pulse 1s ease-in-out 0.4s infinite' }} />
    </span>
  )
}

const statusConfig = {
  running: { label: '执行中', dotColor: 'var(--warning)' },
  done: { label: '完成', dotColor: 'var(--success)' },
  error: { label: '失败', dotColor: 'var(--danger)' },
}

const AGENT_LABELS: Record<string, { label: string; color: string }> = {
  delegate_to_automation_agent: { label: '自动化 Agent', color: '#d29922' },
  delegate_to_claude_agent: { label: 'Claude Code', color: '#d97757' },
  list_datasets: { label: '列出数据集', color: '#bc8cff' },
  get_element_data: { label: '元素数据', color: '#bc8cff' },
  run_ecosim: { label: '生态模拟', color: '#16a34a' },
  preview_dataset: { label: '预览数据', color: '#bc8cff' },
  analyze_dataset: { label: '分析数据', color: '#bc8cff' },
  fetch_url: { label: '抓取网页', color: '#3fb950' },
  parse_html: { label: '解析 HTML', color: '#3fb950' },
  search_web: { label: '联网搜索', color: '#58a6ff' },
  create_plan: { label: '制定计划', color: '#0b7285' },
  execute_plan: { label: '执行计划', color: '#0b7285' },
  get_plan_status: { label: '查询计划', color: '#0b7285' },
  search_pubmed: { label: 'PubMed 检索', color: '#00897b' },
  get_species_info: { label: '物种导航', color: '#00897b' },
  assess_drug_feasibility: { label: '药物可行性', color: '#00897b' },
  search_clinical_trials: { label: '临床试验检索', color: '#00897b' },
  get_article_detail: { label: '文献详情', color: '#00897b' },
  create_note: { label: '生成笔记', color: '#a371f7' },
  update_note: { label: '修改笔记', color: '#a371f7' },
  get_note_content: { label: '读取笔记', color: '#a371f7' },
}

function toolLabel(name: string): { label: string; color: string } | null {
  const hit = AGENT_LABELS[name]
  if (hit) return hit
  const script = SCRIPT_LABELS[name]
  if (script) return { label: script, color: '#bc8cff' }
  return null
}

/* 参数展示：bash 命令/文件路径直接显示原文，其他 JSON 原样（schemas 已截断 500）。
   兼容两种形态：字符串（旧链路）与对象（后端 tool_start 直接发 dict，如 search_web 的
   {query, max_results}）——对象原样渲染会触发 React "Objects are not valid as a
   React child" 崩溃（2026-10-21 修复） */
function fmtArgs(args: unknown): string {
  const text = typeof args === 'string' ? args : JSON.stringify(args)
  if (typeof text !== 'string') return ''
  try {
    const o = JSON.parse(text)
    if (o && typeof o === 'object' && typeof o.command === 'string' && Object.keys(o).length <= 2) {
      return o.command
    }
    if (o && typeof o === 'object' && typeof o.file_path === 'string' && Object.keys(o).length <= 2) {
      return o.file_path
    }
    return text
  } catch { return text }
}

/* T44-C3：run_ecosim 结果 → 紧凑结论卡（终值/峰值/灭绝 + 模拟页引导），
   替代原始 JSON 直出；解析失败回退默认 markdown 渲染 */
function parseEco(raw: string): any | null {
  try {
    const o = JSON.parse(raw)
    if (o && typeof o === 'object' && (o.model === 'lv' || o.model === 'wolf-sheep') && o.summary) return o
  } catch { /* 非 JSON 结果走默认渲染 */ }
  return null
}

function EcoSummary({ body }: { body: any }) {
  const s = body.summary || {}
  const abm = body.model === 'wolf-sheep'
  const items: [string, string][] = abm ? [
    ['狼', `${s.final_wolves}（峰值 ${s.peak_wolves}）`],
    ['羊', `${s.final_sheep}（峰值 ${s.peak_sheep}）`],
    ['草', `${Math.round((Number(s.final_grass) || 0) * 100)}%`],
  ] : [
    ['猎物', `${s.final_prey}（峰值 ${s.peak_prey}）`],
    ['捕食者', `${s.final_predator}（峰值 ${s.peak_predator}）`],
  ]
  return (
    <div style={{ padding: '6px 12px 10px', borderTop: '1px solid var(--border-light)', fontSize: 12, lineHeight: 1.7 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        {items.map(([k, v]) => (
          <span key={k} style={{
            display: 'inline-flex', alignItems: 'center', gap: 5,
            background: 'var(--bg-input)', border: '1px solid var(--border-light)',
            borderRadius: 6, padding: '1px 8px',
          }}>
            <span style={{ color: 'var(--text-muted)' }}>{k}</span>
            <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>{v}</span>
          </span>
        ))}
      </div>
      {Array.isArray(s.extinctions) && s.extinctions.length > 0 && (
        <div style={{ marginTop: 5, color: 'var(--danger)' }}>已灭绝：{s.extinctions.join('、')}</div>
      )}
      <div style={{ marginTop: 5, color: 'var(--text-muted)', fontSize: 11.5 }}>
        {body.note || '完整动画与数据集请在模拟页查看'}
      </div>
    </div>
  )
}

/* T59-C1/C4（2026-12-10）：笔记工具结果 → 紧凑卡（标题 + 查看笔记跳转），
   替代原始 JSON 直出；解析失败回退默认 markdown 渲染 */
function parseNote(raw: string): any | null {
  try {
    const o = JSON.parse(raw)
    if (o && typeof o === 'object' && o.ok === true && typeof o.title === 'string') return o
  } catch { /* 非 JSON 结果走默认渲染 */ }
  return null
}

function NoteSummary({ call, body }: { call: ToolCall; body: any }) {
  const isRead = call.name === 'get_note_content'
  const action = isRead ? '已读取' : call.name === 'update_note' ? '已更新' : '已保存'
  const chars = typeof body.content === 'string' ? body.content.length : 0
  return (
    <div style={{ padding: '8px 12px 10px', borderTop: '1px solid var(--border-light)', fontSize: 12, lineHeight: 1.7 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>「{body.title}」</span>
        <span style={{ color: 'var(--text-muted)' }}>
          {isRead ? `${action}（${chars} 字）` : action}
        </span>
        {!isRead && (
          <Link to="/chat/planet" style={{ color: 'var(--accent)', textDecoration: 'none', fontWeight: 500 }}>
            查看笔记 →
          </Link>
        )}
      </div>
      {!isRead && body.message && (
        <div style={{ marginTop: 4, color: 'var(--text-muted)', fontSize: 11.5 }}>{body.message}</div>
      )}
    </div>
  )
}

function ToolCallCard({ call }: { call: ToolCall }) {
  const cfg = statusConfig[call.status] || statusConfig.done
  const agent = toolLabel(call.name)
  const displayName = agent ? agent.label : call.name
  // A1 精简（2026-11-03 用户拍板）：参数等专业细节默认隐藏，点击头部才展开；
  // 有参数即视为可展开（不再只看结果长度）
  const [expanded, setExpanded] = useState(false)
  // 结果区图片点击放大（统一 ZoomableImage，2026-10-21 清洁2）
  const [zoomSrc, setZoomSrc] = useState<string | null>(null)
  // T58（2026-12-09）：执行中实时计时（每秒刷新，Manus 同款执行中显示已用时长）；
  // 结算（done/error）后由 call.duration 一次性渲染，不再走计时器
  const running = call.status === 'running' && typeof call.startedAt === 'number'
  const [now, setNow] = useState<number | null>(() => (running ? Date.now() : null))
  useEffect(() => {
    if (!running) return
    setNow(Date.now())
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [running])
  const raw = call.result || ''
  const showBody = call.status === 'done' && !!raw
  const noteBody = (call.name === 'create_note' || call.name === 'update_note' || call.name === 'get_note_content') && showBody
    ? parseNote(raw) : null
  // 笔记工具走专用卡：参数区（正文 JSON）不展开、结果区不重复渲染正文
  const expandable = !noteBody && (!!call.args || (showBody && raw.length > 160))
  const preview = showBody && !expanded && raw.length > 160 ? raw.slice(0, 160).trim() + '…' : raw

  return (
    <>
    <div style={{
      marginTop: 8, marginBottom: 4, borderRadius: 10,
      border: agent ? `1px solid ${agent.color}44` : '1px solid var(--border)',
      overflow: 'hidden', fontSize: 13, background: 'var(--bg-tertiary)',
    }}>
      {/* 头部：状态点 + 中文标签 + 状态（有参数/长结果可点击展开） */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8,
        padding: '7px 12px',
        background: call.status === 'running' ? 'var(--accent-light)' : 'transparent',
        cursor: expandable ? 'pointer' : 'default',
      }} onClick={expandable ? () => setExpanded((e) => !e) : undefined}>
        <span style={{
          width: 8, height: 8, borderRadius: '50%', background: cfg.dotColor,
          flexShrink: 0,
        }} />
        <span style={{ fontWeight: 600, color: agent ? agent.color : 'var(--text-primary)', fontSize: 13, flex: 1 }}>
          {displayName}
        </span>
        <span style={{ fontSize: 12, color: cfg.dotColor, fontWeight: 500, flexShrink: 0 }}>
          {call.status === 'running' ? (
            <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              {cfg.label}<AnimatedDot />
            </span>
          ) : cfg.label}
        </span>
        {/* T58（2026-12-09）：执行中=实时已用时长；结算=单步耗时（Manus 单步 01:07 同款） */}
        {running && now != null && (
          <span style={{ fontSize: 11.5, color: 'var(--text-muted)', flexShrink: 0 }}>
            {fmtDuration((now - (call.startedAt as number)) / 1000)}
          </span>
        )}
        {!running && typeof call.duration === 'number' && (
          <span style={{ fontSize: 11.5, color: 'var(--text-muted)', flexShrink: 0 }}>
            {fmtDuration(call.duration)}
          </span>
        )}
        {expandable && (
          <span style={{ display: 'flex', color: 'var(--text-muted)', flexShrink: 0 }}>
            {expanded ? <ChevronUpIcon size={13} /> : <ChevronDownIcon size={13} />}
          </span>
        )}
      </div>
      {/* 参数区（专业细节）：仅展开时显示——bash 命令/文件路径/JSON 原文 */}
      {expanded && call.args && (
        <div style={{
          padding: '6px 12px', borderTop: '1px solid var(--border-light)',
          fontFamily: 'monospace', fontSize: 11.5, color: 'var(--text-muted)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all', lineHeight: 1.5,
          maxHeight: 80, overflow: 'auto',
        }}>
          {fmtArgs(call.args)}
        </div>
      )}
      {/* 结果区：markdown 渲染（搜索结果链接可点击、表格/列表正常排版），
          收起时只预览 160 字，展开完整（内部滚动）；生态模拟工具走专用结论卡 */}
      {showBody && (call.name === 'run_ecosim' && parseEco(raw) ? (
        <EcoSummary body={parseEco(raw)} />
      ) : noteBody ? (
        <NoteSummary call={call} body={noteBody} />
      ) : (
        <div style={{
          padding: '6px 12px 10px', borderTop: '1px solid var(--border-light)',
          color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.6,
          maxHeight: expanded ? 240 : 64, overflow: expanded ? 'auto' : 'hidden',
        }}>
          <MarkdownContent content={preview} onImageExpand={setZoomSrc} />
        </div>
      ))}
      {call.status === 'error' && (
        <div style={{
          padding: '8px 12px', borderTop: '1px solid var(--border-light)',
          color: 'var(--danger)', fontSize: 12, lineHeight: 1.6,
        }}>
          {call.result}
        </div>
      )}
    </div>
    {zoomSrc && <ZoomableImage src={zoomSrc} onClose={() => setZoomSrc(null)} />}
    </>
  )
}

export default ToolCallCard
