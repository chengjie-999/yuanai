import React, { useState, useEffect, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Link } from 'react-router-dom'
import { getToken } from '../api'
import { CopyIcon, CheckIcon, DownloadIcon, BarChartIcon, LinkIcon, PlusIcon, CodeIcon, MaximizeIcon } from './icons'
import { ZoomViewer } from './chat/ZoomableImage'

/* 递归提取代码块文本（react-markdown 的 children 可能是 string/数组/元素） */
function codeText(children: ReactNode): string {
  if (typeof children === 'string') return children
  if (Array.isArray(children)) return children.map(codeText).join('')
  if (children && typeof children === 'object' && 'props' in (children as any)) {
    return codeText((children as any).props.children)
  }
  return ''
}

/* 代码块：语言标签 + 一键复制 + 下载（通用 AI 对话方案，2026-10-25/26）——
   不再让用户整段手选复制；长代码默认折叠前 12 行 */
const LANG_EXT: Record<string, string> = {
  python: 'py', py: 'py', javascript: 'js', js: 'js', typescript: 'ts', ts: 'ts',
  bash: 'sh', sh: 'sh', shell: 'sh', json: 'json', html: 'html', css: 'css',
  sql: 'sql', java: 'java', go: 'go', rust: 'rs', c: 'c', cpp: 'cpp',
  yaml: 'yml', yml: 'yml', markdown: 'md', md: 'md', xml: 'xml', svg: 'svg',
  csv: 'csv', txt: 'txt', text: 'txt', ini: 'ini', toml: 'toml', dockerfile: 'Dockerfile',
}
export const COLLAPSE_LINES = 15

/* 任务清单项：可点击勾选（本地视觉态——不改写消息原文，刷新恢复） */
function TaskItem({ initial, children }: { initial: boolean; children: ReactNode }) {
  const [done, setDone] = useState(initial)
  return (
    <span style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
      <span onClick={() => setDone((d) => !d)}
        style={{
          width: 15, height: 15, borderRadius: 4, marginTop: 3, flexShrink: 0,
          border: `1.5px solid ${done ? 'var(--success)' : 'var(--text-muted)'}`,
          background: done ? 'var(--success)' : 'transparent',
          cursor: 'pointer', display: 'inline-flex', alignItems: 'center',
          justifyContent: 'center', transition: 'all 0.15s',
        }}>
        {done && (
          <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="#fff"
            strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
            <polyline points="20 6 9 17 4 12" />
          </svg>
        )}
      </span>
      <span style={{
        textDecoration: done ? 'line-through' : undefined,
        color: done ? 'var(--text-muted)' : undefined, flex: 1,
      }}>{children}</span>
    </span>
  )
}

/* ==================== wiki 链接（T37-C5，2026-12-04） ====================
   Obsidian 惯例：[[笔记名]] / [[笔记名|别名]] → 站内跳转；无同名笔记=
   普通文本 + 「创建」提示（点击在收件箱创建同名笔记）。仅在传入回调的
   星球上下文启用（聊天气泡不传=保持纯文本） */

const _WIKI_RE = /\[\[([^\]\n|]+)(?:\|([^\]\n]+))?\]\]/g

/* 预处理：wiki 语法 → markdown 内链 [别名|名](wiki:名)——fence 掩码防代码块
   内误替换；别名走 markdown 常规渲染，a 组件按 wiki: 前缀拦截成芯片 */
function wikiTransform(content: string): string {
  const fences: string[] = []
  const masked = content.replace(/```[\s\S]*?```/g, (m) => {
    fences.push(m)
    return `\x00F${fences.length - 1}\x00`
  })
  const out = masked.replace(_WIKI_RE, (_m, name: string, alias: string) =>
    `[${alias || name}](wiki:${encodeURIComponent(name)})`)
  return out.replace(/\x00F(\d+)\x00/g, (_m, i) => fences[Number(i)])
}

/* ==================== 引用标记 [N] → 上标（2026-12-11 用户反馈） ====================
   网络搜索回答里的引用编号 [N]（web_search 引用规范，对应回答下方来源列表
   序号）渲染为上标（豆包/ChatGPT/Perplexity 同款形态）。仅当消息含 search_web
   工具调用时启用（citeMode，防普通消息里 arr[1] 类下标被误转——与 wiki 链接
   「回调存在才启用」同口径）；fence + 行内代码掩码防误转。 */

const _CITE_RE = /(?<![\w])\[(\d+)\]/g

function citeTransform(content: string): string {
  const masks: string[] = []
  const masked = content
    .replace(/```[\s\S]*?```/g, (m) => { masks.push(m); return `\x00C${masks.length - 1}\x00` })
    .replace(/`[^`]*`/g, (m) => { masks.push(m); return `\x00C${masks.length - 1}\x00` })
  const out = masked.replace(_CITE_RE, (_m, n: string) => `[${n}](cite:${n})`)
  return out.replace(/\x00C(\d+)\x00/g, (_m, i) => masks[Number(i)])
}

function WikiLinkChip({ name, label, exists, onWikiLink, onWikiCreate }: {
  name: string; label?: string; exists: boolean
  onWikiLink?: (name: string) => void; onWikiCreate?: (name: string) => void
}) {
  const text = label || name
  if (exists) {
    return (
      <button onClick={() => onWikiLink?.(name)} className="yuan-tip"
        data-tip={`打开笔记「${name}」`} aria-label={`打开笔记「${name}」`}
        style={{ display: 'inline-flex', alignItems: 'center', gap: 3, background: 'none',
                 border: 'none', padding: '0 1px', margin: '0 1px', cursor: 'pointer',
                 color: 'var(--accent)', fontSize: 'inherit', lineHeight: 'inherit',
                 textDecoration: 'underline', textUnderlineOffset: 3, textDecorationStyle: 'dotted' }}>
        <LinkIcon size={13} style={{ flexShrink: 0 }} />
        {text}
      </button>
    )
  }
  return (
    <>
      <span style={{ color: 'var(--text-secondary)' }}>{text}</span>
      <button onClick={() => onWikiCreate?.(name)} className="yuan-tip"
        data-tip={`暂无此笔记，点击创建「${name}」`} aria-label={`创建笔记「${name}」`}
        style={{ display: 'inline-flex', alignItems: 'center', gap: 2, margin: '0 2px',
                 background: 'var(--accent-light)', color: 'var(--accent)', border: 'none',
                 borderRadius: 999, fontSize: 11, padding: '0 8px', cursor: 'pointer', lineHeight: '18px' }}>
        <PlusIcon size={11} /> 创建
      </button>
    </>
  )
}

/* 表格单元格内联渲染（表格不经过 markdown 解析，直接按链接语法切分） */
function WikiInline({ text, wikiTitles, onWikiLink, onWikiCreate }: {
  text: string; wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void; onWikiCreate?: (name: string) => void
}) {
  if (!onWikiLink && !onWikiCreate) return <>{text}</>
  const parts = text.split(/\[([^\]]*)\]\(wiki:([^)]+)\)/)
  if (parts.length === 1) return <>{text}</>
  const out: ReactNode[] = []
  for (let i = 0; i < parts.length; i += 3) {
    if (parts[i]) out.push(<span key={i}>{parts[i]}</span>)
    if (i + 2 < parts.length) {
      const name = decodeURIComponent(parts[i + 2])
      const exists = !wikiTitles || wikiTitles.has(name)
      out.push(<WikiLinkChip key={i + 1} name={name} label={parts[i + 1] || name}
        exists={exists} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />)
    }
  }
  return <>{out}</>
}

/* 代码块（导出供 MessageBubble 代码段直渲复用——代码块粒度分享 2026-11-29，
   onShare=分享代码入口，仅该块本身而非整条消息） */
export function CodeBlock({ lang, text, onShare }: { lang: string; text: string; onShare?: () => void }) {
  const [copied, setCopied] = useState(false)
  const [showChart, setShowChart] = useState(false)
  // 2026-12-12 代码块缩小版（用户拍板「缩小版+点击放大看全貌」）：长代码
  // 折叠形态从「前 12 行+行内展开」改为「迷你条 + 点击全屏大视图」——迷你条
  // 一行高不占版面，复制/下载/分享图标条上直接可用；行内展开移除（看全貌
  // 入口=大视图，复用 ZoomViewer plain 外壳，滚动而非缩放）
  const [viewerOpen, setViewerOpen] = useState(false)
  const lines = text.split('\n')
  const foldable = lines.length > COLLAPSE_LINES
  // CSV 代码块：图表化（2026-10-26，与表格同款面板）
  const csv = lang.toLowerCase() === 'csv'
    ? (() => {
        const rows = lines.map((l) => l.split(',').map((c) => c.trim())).filter((r) => r.some((c) => c))
        return { headers: rows[0] || [], rows: rows.slice(1) }
      })()
    : null
  const copy = () => {
    navigator.clipboard?.writeText(text).catch(() => { /* 剪贴板不可用静默 */ })
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  const download = () => {
    const ext = LANG_EXT[lang.toLowerCase()] || 'txt'
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `snippet.${ext}`
    a.click()
    URL.revokeObjectURL(url)
  }
  // 图标操作组（迷你条与全量头部共用）：stop 隔离点击（迷你条整条点击=开大视图）
  const iconBtn: React.CSSProperties = { background: 'none', border: 'none', cursor: 'pointer',
    padding: 4, color: 'var(--text-muted)', display: 'flex', lineHeight: 1 }
  const actionIcons = (stop: (e: React.MouseEvent) => void) => (
    <>
      {csv && hasNumericColumn(csv.headers, csv.rows) && (
        <button className="yuan-tip" data-tip={showChart ? '收起图表' : '图表化'}
          aria-label={showChart ? '收起图表' : '图表化'}
          onClick={(e) => { stop(e); setShowChart((s) => !s) }} style={iconBtn}>
          <BarChartIcon size={13} />
        </button>
      )}
      {onShare && (
        <button className="yuan-tip" data-tip="分享代码" aria-label="分享代码"
          onClick={(e) => { stop(e); onShare() }} style={iconBtn}>
          <LinkIcon size={13} />
        </button>
      )}
      <button className="yuan-tip" data-tip="下载文件" aria-label="下载文件"
        onClick={(e) => { stop(e); download() }} style={iconBtn}>
        <DownloadIcon size={13} />
      </button>
      <button className="yuan-tip" data-tip={copied ? '已复制' : '复制代码'}
        aria-label="复制代码"
        onClick={(e) => { stop(e); copy() }}
        style={{ ...iconBtn, color: copied ? 'var(--success)' : 'var(--text-muted)', transition: 'color 0.15s' }}>
        {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
      </button>
    </>
  )

  // 长代码：迷你条（点击弹全屏大视图）
  if (foldable) {
    const stop = (e: React.MouseEvent) => e.stopPropagation()
    return (
      <>
        <div className="yuan-tip" data-tip="点击查看全貌"
          onClick={() => setViewerOpen(true)}
          style={{
            display: 'flex', alignItems: 'center', gap: 8, margin: '6px 0',
            padding: '7px 8px 7px 12px', borderRadius: 8, cursor: 'pointer',
            border: '1px solid var(--border)', background: 'var(--bg-tertiary)',
            minHeight: 36, transition: 'border-color 0.15s',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--accent)' }}
          onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)' }}>
          <CodeIcon size={14} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
          <span style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'monospace', flexShrink: 0 }}>{lang}</span>
          <span style={{ fontSize: 11.5, color: 'var(--text-secondary)', flexShrink: 0 }}>{lines.length} 行</span>
          <span style={{ flex: 1 }} />
          <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
            {actionIcons(stop)}
            <span style={{ color: 'var(--text-muted)', display: 'flex', lineHeight: 1, padding: 4 }}>
              <MaximizeIcon size={13} />
            </span>
          </span>
        </div>
        {csv && hasNumericColumn(csv.headers, csv.rows) && showChart && (
          <div style={{ padding: '0 4px', marginTop: -2 }}>
            <React.Suspense fallback={<div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '8px 0' }}>图表加载中…</div>}>
              <ChartPanel headers={csv.headers} rows={csv.rows} />
            </React.Suspense>
          </div>
        )}
        {viewerOpen && (
          <ZoomViewer plain onClose={() => setViewerOpen(false)} title={lang || '代码'}>
            <div onClick={(e) => e.stopPropagation()} style={{
              width: 'min(92vw, 1100px)', height: 'min(84vh, 860px)', display: 'flex',
              flexDirection: 'column', borderRadius: 10, overflow: 'hidden',
              background: 'var(--bg-secondary)', border: '1px solid var(--border)',
            }}>
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                padding: '6px 8px 6px 14px', background: 'var(--bg-tertiary)',
                borderBottom: '1px solid var(--border)',
              }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <CodeIcon size={14} style={{ color: 'var(--text-muted)' }} />
                  <span style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'monospace' }}>{lang}</span>
                  <span style={{ fontSize: 11.5, color: 'var(--text-secondary)' }}>{lines.length} 行</span>
                </span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                  {actionIcons((e) => e.stopPropagation())}
                </span>
              </div>
              <pre style={{
                flex: 1, margin: 0, padding: 14, overflow: 'auto',
                fontSize: 13, fontFamily: 'monospace', lineHeight: 1.6,
                color: 'var(--text-primary)',
              }}>
                <code>{text}</code>
              </pre>
            </div>
          </ZoomViewer>
        )}
      </>
    )
  }

  // 短代码：保持全量直显（业界共识——短代码折叠过度）
  return (
    <div style={{
      margin: '6px 0', borderRadius: 8, overflow: 'hidden',
      border: '1px solid var(--border)', background: 'var(--bg-tertiary)',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '4px 6px 4px 12px', background: 'var(--bg-secondary)',
        borderBottom: '1px solid var(--border-light)',
      }}>
        <span style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'monospace' }}>{lang}</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          {actionIcons((e) => e.stopPropagation())}
        </span>
      </div>
      <pre style={{
        margin: 0, padding: 12, overflow: 'auto', fontSize: 13,
        fontFamily: 'monospace', lineHeight: 1.55,
      }}>
        <code>{text}</code>
      </pre>
      {csv && hasNumericColumn(csv.headers, csv.rows) && (
        <>
          <div style={{
            borderTop: '1px solid var(--border-light)', background: 'var(--bg-secondary)',
            padding: '2px 10px',
          }}>
            <button onClick={() => setShowChart((s) => !s)}
              style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                       color: 'var(--accent)', padding: '2px 4px', display: 'flex',
                       alignItems: 'center', gap: 3 }}>
              <BarChartIcon size={12} />
              {showChart ? '收起图表' : '图表化'}
            </button>
          </div>
          {showChart && (
            <div style={{ padding: '0 10px' }}>
              <React.Suspense fallback={<div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '8px 0' }}>图表加载中…</div>}>
                <ChartPanel headers={csv.headers} rows={csv.rows} />
              </React.Suspense>
            </div>
          )}
        </>
      )}
    </div>
  )
}

/* 知识星球资产图片无法带 Authorization 头 → 拼 ?token=（其它路径原样） */
function withAssetToken(src?: string): string | undefined {
  if (!src) return src
  // C3（2026-10-29）：知识库图片同样改鉴权，与星球资产同口径拼 ?token=
  if ((src.startsWith('/api/v1/planet/asset/') || src.startsWith('/api/v1/knowledge/img'))
      && !src.includes('token=')) {
    return `${src}${src.includes('?') ? '&' : '?'}token=${getToken()}`
  }
  return src
}

/* 表格段（2026-10-26 图表化）：markdown 表格提前提取，渲染为「表格 + 图表化按钮」；
   recharts 经 lazy 按需加载，不进主包 */
const ChartPanel = React.lazy(() => import('./chat/TableChart'))


/* 数值列判定（2026-10-31 用户拍板）：整列（剔除千分位/百分比/货币符后）
   全部可解析为数值才算数值列——无数值列的表格不显示「图表化」 */
function hasNumericColumn(headers: string[], rows: string[][]): boolean {
  return headers.some((_, j) => {
    const vals = rows.map((r) => String(r[j] ?? '').trim()).filter(Boolean)
    if (vals.length === 0) return false
    return vals.every((v) => !Number.isNaN(Number(v.replace(/[,%¥$，%￥]/g, ''))))
  })
}

function TableBlock({ block, wikiTitles, onWikiLink, onWikiCreate }: {
  block: string; wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void; onWikiCreate?: (name: string) => void
}) {
  const [showChart, setShowChart] = useState(false)
  const lines = block.trim().split('\n').map((l) => l.trim()).filter((l) => l.includes('|'))
  const split = (l: string) => l.replace(/^\||\|$/g, '').split('|').map((c) => c.trim())
  const all = lines.map(split)
  const headers = all[0] || []
  // 第二行是 |---|---| 分隔行，跳过
  const rows = all.slice(2).filter((r) => r.some((c) => c !== ''))
  return (
    <div style={{ overflow: 'auto', margin: '6px 0' }}>
      <table style={{ borderCollapse: 'collapse', width: '100%', fontSize: 13, marginBottom: 0 }}>
        <thead>
          <tr>{headers.map((h, i) => (
            <th key={i} style={{ border: '1px solid var(--border)', padding: '6px 10px', background: 'var(--bg-secondary)' }}>{h}</th>
          ))}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{headers.map((_, j) => (
              <td key={j} style={{ border: '1px solid var(--border)', padding: '6px 10px' }}>
                <WikiInline text={r[j] ?? ''} wikiTitles={wikiTitles}
                  onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
              </td>
            ))}</tr>
          ))}
        </tbody>
      </table>
      {hasNumericColumn(headers, rows) && (
        <div style={{ display: 'flex', alignItems: 'center', padding: '2px 0 6px' }}>
          <button onClick={() => setShowChart((s) => !s)}
            style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                     color: 'var(--accent)', padding: '2px 4px', display: 'flex', alignItems: 'center', gap: 3 }}>
            <BarChartIcon size={12} />
            {showChart ? '收起图表' : '图表化'}
          </button>
        </div>
      )}
      {showChart && (
        <React.Suspense fallback={<div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '8px 0' }}>图表加载中…</div>}>
          <ChartPanel headers={headers} rows={rows} />
        </React.Suspense>
      )}
    </div>
  )
}

/* 切分内容：fence 代码块掩码 → markdown 表格提取（fence 内的伪表格不受影响） */
function splitTables(content: string): { md: string; table: string }[] {
  const fences: string[] = []
  const masked = content.replace(/```[\s\S]*?```/g, (m) => {
    fences.push(m)
    return `\x00F${fences.length - 1}\x00`
  })
  const segs: { md: string; table: string }[] = []
  const parts = masked.split(/(\|[^\n]*\|[\r\n]+\|[-\s:|]+\|[\r\n]+(?:\|[^\n]*\|[\r\n]+)*)/)
  for (const p of parts) {
    if (/^\|[^\n]*\|/.test(p)) {
      segs.push({ md: '', table: p })
    } else if (p) {
      const restored = p.replace(/\x00F(\d+)\x00/g, (_, i) => fences[Number(i)])
      segs.push({ md: restored, table: '' })
    }
  }
  return segs.filter((s) => s.md || s.table)
}

function MarkdownContentInner({ content, indent, onImageExpand, wikiTitles, onWikiLink, onWikiCreate, citeMode }: {
  content: string; indent?: boolean; onImageExpand?: (src: string) => void
  wikiTitles?: Set<string>; onWikiLink?: (name: string) => void; onWikiCreate?: (name: string) => void
  citeMode?: boolean
}) {
  if (!content) return null
  // 引用标记 [N] → cite: 内链（仅消息含 search_web 来源时启用）
  const src0 = citeMode ? citeTransform(content) : content
  // T37-C5：wiki 上下文（星球笔记等）先做 [[链接]] → markdown 内链转换
  const src = (onWikiLink || onWikiCreate) ? wikiTransform(src0) : src0
  const segments = splitTables(src)
  if (segments.length > 1 || (segments.length === 1 && segments[0].table)) {
    return (
      <>
        {segments.map((seg, si) => seg.table ? (
          <TableBlock key={si} block={seg.table} wikiTitles={wikiTitles}
            onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
        ) : (
          <MarkdownContentInnerPlain key={si} content={seg.md}
            indent={indent} onImageExpand={onImageExpand}
            wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
        ))}
      </>
    )
  }
  return (
    <MarkdownContentInnerPlain content={src} indent={indent} onImageExpand={onImageExpand}
      wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
  )
}

/* LaTeX 公式（2026-10-26）：$…$ 行内 / $$…$$ 块级 / \(…\) \[…\]——
   katex 与插件按需动态加载（含公式的消息才付加载成本，主包零膨胀）；
   模块级缓存一次加载全局复用 */
let _mathPlugins: { remark: any[]; rehype: any[] } | null = null
let _mathLoading: Promise<void> | null = null

function _ensureMath(): Promise<void> {
  if (_mathPlugins) return Promise.resolve()
  if (!_mathLoading) {
    _mathLoading = Promise.all([
      import('remark-math'), import('rehype-katex'), import('katex/dist/katex.min.css'),
    ]).then(([rm, rk]) => {
      _mathPlugins = { remark: [rm.default], rehype: [rk.default] }
    }).catch((e) => {
      _mathLoading = null  // 失败允许重试
      throw e
    })
  }
  return _mathLoading
}

const _HAS_MATH_RE = /(?:\$\$|\\\(|\\\[|\$[^$\n]+\$)/

function MarkdownContentInnerPlain({ content, indent, onImageExpand, wikiTitles, onWikiLink, onWikiCreate }: {
  content: string; indent?: boolean; onImageExpand?: (src: string) => void
  wikiTitles?: Set<string>; onWikiLink?: (name: string) => void; onWikiCreate?: (name: string) => void
}) {
  const hasMath = _HAS_MATH_RE.test(content)
  const [mathReady, setMathReady] = useState(false)
  useEffect(() => {
    if (!hasMath || mathReady) return
    let alive = true
    _ensureMath().then(() => { if (alive) setMathReady(true) }).catch(() => {})
    return () => { alive = false }
  }, [hasMath, mathReady])
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, ...(mathReady && _mathPlugins ? _mathPlugins.remark : [])]}
      rehypePlugins={mathReady && _mathPlugins ? _mathPlugins.rehype : undefined}
      components={{
        a: ({ href, children }) => {
          // T37-C5：wiki 内链（wiki:名）拦截为站内跳转芯片
          if (href && href.startsWith('wiki:')) {
            const name = decodeURIComponent(href.slice(5))
            const exists = !wikiTitles || wikiTitles.has(name)
            const label = (typeof children === 'string' && children) ? children : name
            return <WikiLinkChip name={name} label={label} exists={exists}
              onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
          }
          // T43-C3：元素内链（element:符号，如 [锂](element:Li)）→
          // 周期表详情直达芯片（站内 SPA 跳转，样式与 wiki 芯片同族）
          if (href && href.startsWith('element:')) {
            const sym = decodeURIComponent(href.slice(8))
            return (
              <Link to={`/chat/agent/elements?element=${encodeURIComponent(sym)}`}
                title={`元素周期表 · ${sym}`}
                style={{
                  display: 'inline-flex', alignItems: 'baseline', gap: 4,
                  padding: '0 8px', borderRadius: 999, textDecoration: 'none',
                  background: 'var(--accent-light)', color: 'var(--accent)', fontSize: '0.92em',
                }}>
                <span>{children}</span><span style={{ fontSize: '0.85em', opacity: 0.75 }}>{sym}</span>
              </Link>
            )
          }
          // 引用标记 [N]（cite:N 内链）→ 上标（2026-12-11 用户反馈：
          // 搜索回答句尾引用编号渲染为上标，对应下方来源列表序号）
          if (href && href.startsWith('cite:')) {
            return (
              <sup style={{
                fontSize: '0.7em', fontWeight: 600, color: 'var(--accent)',
                lineHeight: 1, marginLeft: 1,
              }}>[{children}]</sup>
            )
          }
          return (
            <a href={href} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)' }}>
              {children}
            </a>
          )
        },
        img: ({ src, alt }) => (
          <img src={withAssetToken(src)} alt={alt || ''} loading="lazy"
            onClick={onImageExpand && src ? () => onImageExpand(withAssetToken(src) || '') : undefined}
            style={{
              maxWidth: '100%', borderRadius: 8, margin: '6px 0', border: '1px solid var(--border)',
              ...(onImageExpand ? { cursor: 'zoom-in' } : {}),
            }} />
        ),
        h1: ({ children }) => <h1 style={{ fontSize: 22, fontWeight: 700, margin: '18px 0 8px', color: 'var(--text-primary)' }}>{children}</h1>,
        h2: ({ children }) => <h2 style={{ fontSize: 18, fontWeight: 700, margin: '16px 0 6px', color: 'var(--text-primary)' }}>{children}</h2>,
        h3: ({ children }) => <h3 style={{ fontSize: 15, fontWeight: 600, margin: '12px 0 4px', color: 'var(--text-primary)' }}>{children}</h3>,
        // 2026-12-12 松散修复配套：气泡容器 white-space 折叠后，段落内单个换行
        // （LLM 常见无列表符分行输出）会塌成空格——p/li 作用域恢复 pre-wrap，
        // 块间空隙仍由 margin 控制（容器级空行盒已随 MessageBubble 修复消失）
        p: ({ children }) => <p style={{ margin: '4px 0', lineHeight: 1.7, whiteSpace: 'pre-wrap', textIndent: indent ? '2em' : undefined }}>{children}</p>,
        code: ({ className, children, ...props }) => {
          const isInline = !className
          if (isInline) {
            return <code style={{ background: 'var(--bg-tertiary)', padding: '1px 4px', borderRadius: 3, fontSize: '0.9em', color: 'var(--text-primary)' }} {...props}>{children}</code>
          }
          const lang = (className || '').replace('language-', '') || 'code'
          return <CodeBlock lang={lang} text={codeText(children)} />
        },
        table: ({ children }) => (
          <div style={{ overflow: 'auto' }}>
            <table style={{ borderCollapse: 'collapse', width: '100%', fontSize: 13 }}>{children}</table>
          </div>
        ),
        th: ({ children }) => <th style={{ border: '1px solid var(--border)', padding: '6px 10px', background: 'var(--bg-secondary)' }}>{children}</th>,
        td: ({ children }) => <td style={{ border: '1px solid var(--border)', padding: '6px 10px' }}>{children}</td>,
        ul: ({ children }) => <ul style={{ paddingLeft: 24, margin: '4px 0' }}>{children}</ul>,
        ol: ({ children }) => <ol style={{ paddingLeft: 24, margin: '4px 0' }}>{children}</ol>,
        li: ({ children, className }) => {
          // 任务清单（- [ ]）：可点击勾选（2026-10-26；本地视觉态，不落库）
          const arr = Array.isArray(children) ? children : [children]
          const isTask = typeof className === 'string' && className.includes('task-list-item')
          if (isTask) {
            const inputChild = arr.find((c) => React.isValidElement(c) && (c as any).type === 'input')
            const initial = !!((inputChild as any)?.props?.checked)
            const rest = arr.filter((c) => !(React.isValidElement(c) && (c as any).type === 'input'))
            return (
              <li style={{ listStyle: 'none', marginBottom: 2, whiteSpace: 'pre-wrap' }}>
                <TaskItem initial={initial}>{rest}</TaskItem>
              </li>
            )
          }
          return <li style={{ marginBottom: 2, whiteSpace: 'pre-wrap' }}>{children}</li>
        },
      }}
    >
      {content}
    </ReactMarkdown>
  )
}

export default React.memo(MarkdownContentInner)
