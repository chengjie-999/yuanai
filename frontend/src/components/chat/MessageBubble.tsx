import React, { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ChatMessage, ToolCall } from '../../types'
import ToolCallCard from '../ToolCallCard'
import TerminalView, { isTerminalCall } from './TerminalView'
import MarkdownContent, { CodeBlock } from '../MarkdownContent'
import { AGENT_CONFIG } from '../../config/agents'
import { useTheme } from '../../contexts/ThemeContext'
import { useIsMobile } from '../../hooks/useIsMobile'
import { voiceTtsStream } from '../../api'
import { LoadingDots, addToken, toSpeechText, splitSpeechSegments, useSecuredUrl, splitSpecialBlocks, fmtTokens, downloadBlob, downloadTs, svgToPngBlob, injectBrandFooter, copyText, downloadImage } from './helpers'
import sanitizeSvg from './svgSanitize'
import { BarChartIcon, BotIcon, ClipboardIcon, PlanetIcon, LinkIcon, CheckIcon, CopyIcon, DownloadIcon, SpeakerIcon, EditIcon, TerminalIcon } from '../icons'
import { ZoomViewer, isZoomViewerOpen } from './ZoomableImage'
import MobileSheetMenu, { type MobileMenuItem } from './MobileSheetMenu'
import BlockLongPress from './BlockLongPress'
import SourcesBlock from './SourcesBlock'

/* 统一下载（2026-11-14 收敛）：downloadBlob/downloadTs/svgToPngBlob 在 helpers.tsx
   单一实现点——HTML/SVG/PNG/聊天记录同款 Blob + a[download] 链路 */

// 气泡内图标按钮统一样式（复制/修改/点赞；用户气泡为 accent 底配白色图标）
const iconBtnStyle = (inUserBubble: boolean, active = false): React.CSSProperties => ({
  background: 'none', border: 'none', cursor: 'pointer', padding: '4px', borderRadius: 6,
  display: 'flex', alignItems: 'center', justifyContent: 'center',
  color: inUserBubble ? 'rgba(255,255,255,0.9)' : (active ? 'var(--accent)' : 'var(--text-muted)'),
  opacity: 0.65, transition: 'opacity 0.15s', minWidth: 26, minHeight: 26, lineHeight: 1,
})

const iconProps = { width: 13, height: 13, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }

// 全局朗读互斥：同一时刻只允许一个气泡出声，新朗读自动打断旧的
let globalStopReading: (() => void) | null = null
// 流式同步朗读（2026-11-26）打断入口：边生成边读时旧气泡的整段朗读立刻停
export function stopOtherReadings() { if (globalStopReading) globalStopReading() }

/* 交互图表 iframe：5 秒 sse token + 沙箱（S1.2，不落长期 JWT、不给 allow-same-origin） */
function HtmlFrame({ url, title }: { url: string; title: string }) {
  const src = useSecuredUrl(url)
  return (
    <div className="chat-html-frame" style={{
      borderRadius: 8, overflow: 'hidden', border: '1px solid var(--border)',
      background: 'var(--bg-primary)', aspectRatio: '2/1', maxHeight: 450,
    }}>
      <iframe src={src} sandbox="allow-scripts" title={title}
        style={{ width: '100%', height: '100%', border: 'none' }} />
    </div>
  )
}

/* HTML 块 srcDoc 组装（主题适配，2026-10-26）：完整文档注入 color-scheme（尊重
   文档自带配色）；片段外壳按站点明暗显式上色（iframe 不继承站点的 data-theme）。
   2026-11-17 提为模块函数——气泡长按菜单「下载 HTML」复用同一口径 */
function buildInlineHtmlSrcDoc(html: string, isDark: boolean): string {
  const isDoc = /^\s*<!DOCTYPE html/i.test(html) || /^\s*<html[\s>]/i.test(html)
  return isDoc
    ? html.replace(/(<head[^>]*>)/i, `$1<meta name="color-scheme" content="light dark">`)
    : (
      `<!DOCTYPE html><html><head><meta charset="utf-8">`
      + `<style>body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;margin:16px;line-height:1.7;`
      + (isDark
        ? `background:#0b1220;color:#e2e8f0}table{border-collapse:collapse}td,th{border:1px solid #2b3b56;padding:6px 10px}`
        : `color:#1f2937}table{border-collapse:collapse}td,th{border:1px solid #d1d5db;padding:6px 10px}`)
      + `a{color:#60a5fa}</style></head><body>${html}</body></html>`
    )
}

/* iframe 内点击/长按 → 宿主放大/块级菜单（2026-11-17 用户拍板「html 点击整体
   单击放大不要小功能」「小功能也是长按弹出操作菜单」）：iframe 独立文档事件
   不冒泡到宿主——注入脚本 postMessage 桥接；链接/按钮/表单控件除外（保留内容
   自身交互）。长按 500ms 发 __yuanMenu（块自身弹块级菜单，并吞掉随后补发的
   点击放大防菜单+放大叠加）。
   T16 批次 2 微信策略（适配而非对抗）：微信内不注入长按桥接（原生菜单单独
   出现不叠加），只保留单击放大桥接。 */
const _HTML_BASE_SCRIPT = (
  `<script>(function(){`
  + `var s=document.documentElement.style;s.webkitTouchCallout='none';s.webkitUserSelect='none';s.userSelect='none';`
  + `document.addEventListener('contextmenu',function(e){e.preventDefault()});`
  + `document.addEventListener('click',function(e){if(e.target.closest('a,button,select,textarea,input,label'))return;`
  + `try{parent.postMessage({__yuanZoom:1},'*')}catch(_){}});`
)
const _HTML_LONGPRESS_SCRIPT = (
  `var t=null;document.addEventListener('touchstart',function(e){if(e.target.closest('a,button,select,textarea,input,label'))return;`
  + `t=setTimeout(function(){try{parent.postMessage({__yuanMenu:1},'*')}catch(_){}},500)},{passive:true});`
  + `document.addEventListener('touchend',function(){if(t){clearTimeout(t);t=null}});`
  + `document.addEventListener('touchmove',function(){if(t){clearTimeout(t);t=null}});`
)
const _HTML_BRIDGE_TAIL = `})()</script>`
// iframe 长按打开菜单的时间戳（模块级：InlineHtmlFrame 的点击放大据此吞掉
// 长按松手补发的 click，防菜单与放大叠加）
let _iframeMenuOpenedAt = 0

/* 模型输出 HTML 直渲（2026-10-26）：srcDoc + 沙箱 iframe——脚本允许（图表可交互）
   但 opaque origin 无法触碰页面数据（不给 allow-same-origin，同 HtmlFrame 口径） */
function InlineHtmlFrame({ html, onShare }: { html: string; onShare?: () => void }) {
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState(false)
  const [blockMenuOpen, setBlockMenuOpen] = useState(false)
  const { isDark } = useTheme()
  const isMobile = useIsMobile()
  const isWx = /MicroMessenger/i.test(navigator.userAgent)
  const baseSrcDoc = buildInlineHtmlSrcDoc(html, isDark)
  const srcDoc = baseSrcDoc.replace('</body>',
    _HTML_BASE_SCRIPT + (isWx ? '' : _HTML_LONGPRESS_SCRIPT) + _HTML_BRIDGE_TAIL + '</body>')
  // iframe 内桥接：__yuanZoom → 打开全屏查看（长按菜单刚打开时松手补发的
  // click 吞掉，防「菜单 + 放大」叠加）；__yuanMenu → 弹块级菜单（T16 批次 2：
  // 块长按归块菜单，不再弹消息菜单；微信内不注入长按桥接故收不到）
  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (!e.data) return
      if (e.data.__yuanZoom === 1) {
        if (Date.now() - _iframeMenuOpenedAt < 800) return
        setZoom(true)
      } else if (e.data.__yuanMenu === 1) {
        _iframeMenuOpenedAt = Date.now()
        setBlockMenuOpen(true)
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])
  const copy = () => {
    void copyText(html)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  // 块级长按菜单（2026-11-29 统一）：删「放大」（块本身点击即放大）、恢复
  // 「查看/复制源码」、加「分享此消息」；BlockLongPress 与 iframe 桥接菜单
  // 复用同一数组（此前两处手写两份已漂移）
  const menuItems: MobileMenuItem[] = [
    { label: showSource ? '隐藏源码' : '查看源码', icon: <TerminalIcon size={16} />,
      onClick: () => setShowSource((s) => !s) },
    { label: '复制源码', icon: <CopyIcon size={16} />, onClick: copy },
    { label: '下载 HTML', icon: <DownloadIcon size={16} />, onClick: () => downloadBlob(
      `xiaoyuan-html-${downloadTs()}.html`,
      `<!-- 内容由 AI 生成 -->\n${injectBrandFooter(baseSrcDoc)}`, 'text/html') },
    ...(onShare ? [{ label: '分享此消息', icon: <LinkIcon size={16} />, onClick: onShare }] : []),
  ]
  return (
    <BlockLongPress ariaLabel="HTML 渲染块" menuItems={menuItems} style={{
      margin: '8px 0', borderRadius: 10, overflow: 'hidden',
      border: '1px solid var(--border)', background: 'var(--bg-primary)',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, padding: '5px 10px',
        background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)',
      }}>
        <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)' }}>HTML 渲染</span>
        <div style={{ flex: 1 }} />
        {/* 手机端小功能移入长按菜单（2026-11-17 用户拍板）；桌面保留 */}
        {!isMobile && (
          <>
          <button onClick={() => setShowSource((s) => !s)}
            style={{
              background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
              color: 'var(--text-muted)', padding: '2px 4px',
            }}>
            {showSource ? '隐藏源码' : '查看源码'}
          </button>
          <button onClick={copy} className="yuan-tip" data-tip={copied ? '已复制' : '复制源码'}
            aria-label="复制源码"
            style={{
              background: 'none', border: 'none', cursor: 'pointer', padding: 2,
              color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex',
            }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          {/* 下载（2026-11-04 用户要求）：自包含完整 HTML（含主题适配），打开即所见；
              下载版注入品牌页脚（用户拍板「下载的 html 有入口」，模型已写的跳过） */}
          <button onClick={() => downloadBlob(
            `xiaoyuan-html-${downloadTs()}.html`,
            `<!-- 内容由 AI 生成 -->\n${injectBrandFooter(baseSrcDoc)}`, 'text/html')}
            title="下载 HTML 文件（浏览器打开即所见）" aria-label="下载 HTML 文件"
            style={{
              background: 'none', border: 'none', cursor: 'pointer', padding: 2,
              color: 'var(--text-muted)', display: 'flex',
            }}>
            <DownloadIcon size={13} />
          </button>
          {/* 分享（2026-11-29 块菜单统一）：桌面块头与手机长按菜单同构 */}
          {onShare && (
            <button onClick={onShare} className="yuan-tip" data-tip="分享此消息"
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
          )}
          </>
        )}
      </div>
      {showSource && (
        <pre style={{
          margin: 0, padding: '8px 10px', fontSize: 11, maxHeight: 160, overflow: 'auto',
          borderBottom: '1px solid var(--border-light)', background: 'var(--bg-tertiary)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
        }}>{html}</pre>
      )}
      <iframe srcDoc={srcDoc} sandbox="allow-scripts allow-popups" title="HTML 渲染"
        style={{ width: '100%', height: 420, border: 'none', display: 'block', cursor: 'zoom-in' }} />
      {/* iframe 内长按桥接 → 块级菜单（非微信；点击放大吞掉由 _iframeMenuOpenedAt 负责） */}
      {blockMenuOpen && (
        <MobileSheetMenu items={menuItems} onClose={() => setBlockMenuOpen(false)} />
      )}
      {zoom && <HtmlViewer html={html} onClose={() => setZoom(false)} />}
    </BlockLongPress>
  )
}

/* 全屏查看器（2026-10-29）：HTML 渲染结果像图片一样放大查看——
   沙箱 iframe 保持 allow-scripts 隔离，不给越界新标签（blob 同源脚本 XSS 风险）。
   2026-11-03 修复「放大是空的」：iframe 改用外层 flex:1+minHeight:0 包裹、
   内部 height:100% 的可靠填充（直接 flex:1 的 iframe 高度可能塌缩），
   zIndex 提到 9999 与图片查看器一致防遮挡 */
function HtmlViewer({ html, onClose, title = 'HTML 全屏查看' }: { html: string; onClose: () => void; title?: string }) {
  // iframe 是独立文档，宿主滚轮事件不冒泡——注入内部缩放脚本（滚轮缩放 body.zoom
  // + 双击切换 + 比例气泡）；外壳复用 ZoomViewer（2026-11-04 整体重构）。
  // T16 批次 2（2026-11-18）去桥接：查看器 srcDoc 用干净 base 重建（不含
  // __yuanZoom/__yuanMenu 桥接）——查看器内点击/长按不再发桥接消息，
  // 配合 ZoomViewer 打开标记，放大后长按彻底不生效
  const { isDark } = useTheme()
  const zoomed = React.useMemo(() => buildInlineHtmlSrcDoc(html, isDark).replace(
    /<\/head>/i,
    `<script>(function(){var s=1;function tip(){var t=document.getElementById('zTip')||(function(){var d=document.createElement('div');d.id='zTip';d.style.cssText='position:fixed;top:12px;left:12px;z-index:99999;background:rgba(0,0,0,.55);color:#fff;font:12px sans-serif;padding:4px 10px;border-radius:12px;pointer-events:none';document.body.appendChild(d);return d})();t.textContent=Math.round(s*100)+'%';t.style.display='block';clearTimeout(window.__zt);window.__zt=setTimeout(function(){t.style.display='none'},1200)}document.addEventListener('wheel',function(e){if(e.ctrlKey||e.metaKey)return;e.preventDefault();s=Math.max(.3,Math.min(10,s*(e.deltaY<0?1.12:1/1.12)));document.body.style.zoom=s;tip()},{passive:false});document.addEventListener('dblclick',function(e){if(e.target.closest('a,button,select,textarea,input'))return;s=s>1.1?1:2.5;document.body.style.zoom=s;tip()},{passive:true})})()</script></head>`,
  ), [html, isDark])
  return (
    <ZoomViewer onClose={onClose} title={title}>
      <iframe srcDoc={zoomed} sandbox="allow-scripts allow-popups" title="全屏查看"
        style={{
          width: 'min(1180px, 95vw)', height: 'min(80vh, 850px)',
          border: 'none', display: 'block', background: '#fff',
          borderRadius: 8, boxShadow: '0 8px 40px var(--overlay)',
        }} />
    </ZoomViewer>
  )
}

/* SVG 全屏查看（2026-11-03 用户拍板「跟上传图片一样的缩放能力」）：
   SVG 直渲 + ZoomViewport——与图片完全同款滚轮缩放/拖拽/双击/捏合。
   不走 iframe：iframe 是独立文档，滚轮/拖拽事件不冒泡到宿主，缩放交互失效。
   安全性：innerHTML 注入的 <script> 不执行（HTML5 规范），与主视图同口径 */
function SvgZoomViewer({ svg, dark, onClose }: { svg: string; dark: boolean; onClose: () => void }) {
  // 与图片同款 CSS 适配（2026-11-04 整体重构）：容器定宽给 width="100%" 的
  // SVG 提供参照（无参照时塌缩 0 宽 = 白块根因）；svg{width:100%;height:auto}
  // ——height:auto 在有 viewBox 时按比例，无 viewBox 时保底 150 高（可见不白）。
  // 不写 width:auto（此前白块：auto 宽无参照直接塌缩）
  return (
    <ZoomViewer onClose={onClose}>
      <div className="svz-viewer" style={{
        width: 'min(90vw, 1200px)',
        background: dark ? '#0b1220' : '#ffffff',
        padding: 24, borderRadius: 8,
        boxShadow: '0 8px 40px var(--overlay)',
      }}>
        {/* scoped 类名：style 标签是全局的，裸 svg 选择器会波及页面其它 SVG */}
        <style>{`.svz-viewer svg{width:100%!important;height:auto!important;max-height:85vh!important;display:block}`}</style>
        {/* T23-P0（2026-11-22）：直渲前 sanitizeSvg 剥事件属性/伪协议/可执行元素 */}
        <div dangerouslySetInnerHTML={{ __html: sanitizeSvg(svg) }} />
      </div>
    </ZoomViewer>
  )
}

/* Mermaid 图表直渲（2026-10-26）：动态 import 按需加载，不进主包；
   主题跟随明暗切换重渲染；语法错误回退显示源码；可像图片一样放大（2026-10-29） */
function MermaidBlock({ code, onShare }: { code: string; onShare?: () => void }) {
  const [svg, setSvg] = useState('')
  const [err, setErr] = useState('')
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState(false)
  const { isDark } = useTheme()
  const isMobile = useIsMobile()
  useEffect(() => {
    let alive = true
    let disposed = false
    import('mermaid').then((mod) => {
      const m = mod.default
      m.initialize({ startOnLoad: false, theme: isDark ? 'dark' : 'default',
                     fontFamily: '-apple-system, PingFang SC, Microsoft YaHei, sans-serif' })
      m.render(`mmd-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, code)
        .then((r: { svg: string }) => { if (alive && !disposed) { setSvg(r.svg); setErr('') } })
        .catch((e: unknown) => { if (alive && !disposed) setErr(String(e)) })
        .finally(() => { disposed = true })
    }).catch(() => { if (alive) setErr('mermaid 加载失败（网络受限？）') })
    return () => { alive = false }
  }, [code, isDark])
  const copy = () => {
    void copyText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  // 块级长按菜单（2026-11-29 统一，与 HTML/SVG 块同构）：删「放大」（图表
  // 本身点击即放大）、恢复「查看/复制源码」、加「分享此消息」
  const menuItems: MobileMenuItem[] = [
    { label: showSource ? '隐藏源码' : '查看源码', icon: <TerminalIcon size={16} />,
      onClick: () => setShowSource((s) => !s) },
    { label: '复制源码', icon: <CopyIcon size={16} />, onClick: copy },
    { label: '下载 PNG', icon: <DownloadIcon size={16} />, disabled: !svg, onClick: async () => {
      const png = await svgToPngBlob(svg)
      if (png) downloadBlob(`xiaoyuan-chart-${downloadTs()}.png`, png, 'image/png')
      else window.alert('PNG 转换失败：该图表引用了外部资源，请改下 SVG 格式')
    } },
    ...(onShare ? [{ label: '分享此消息', icon: <LinkIcon size={16} />, onClick: onShare }] : []),
  ]
  return (
    <BlockLongPress ariaLabel="图表块" menuItems={menuItems} style={{
      margin: '8px 0', borderRadius: 10, overflow: 'hidden',
      border: '1px solid var(--border)', background: 'var(--bg-primary)',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, padding: '5px 10px',
        background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)',
      }}>
        <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)' }}>图表</span>
        <div style={{ flex: 1 }} />
        {/* 放大按钮移除（2026-11-17）：图表本身点击即放大；手机端小功能移入长按菜单 */}
        {!isMobile && (
          <>
          <button onClick={() => setShowSource((s) => !s)}
            style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                     color: 'var(--text-muted)', padding: '2px 4px' }}>
            {showSource ? '隐藏源码' : '查看源码'}
          </button>
          <button onClick={copy} className="yuan-tip" data-tip={copied ? '已复制' : '复制源码'}
            aria-label="复制源码"
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                     color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex' }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          {/* 下载（2026-11-14 统一）：PNG 通用（微信可发/双击可开）为主，SVG 源文件为辅。
              SVG 的 AI 标识注释放根元素之后（XML 声明前放注释部分查看器解析失败） */}
          {svg && (
            <>
              <button onClick={async () => {
                const png = await svgToPngBlob(svg)
                if (png) downloadBlob(`xiaoyuan-chart-${downloadTs()}.png`, png, 'image/png')
                else window.alert('PNG 转换失败：该图表引用了外部资源，请改下 SVG 格式')
              }}
                title="下载 PNG 图片（微信可直接发送）" aria-label="下载 PNG"
                style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                         color: 'var(--accent)', padding: '2px 4px' }}>
                PNG
              </button>
              <button onClick={() => downloadBlob(
                `xiaoyuan-chart-${downloadTs()}.svg`,
                `${svg}\n<!-- 内容由 AI 生成 -->`, 'image/svg+xml;charset=utf-8')}
                title="下载 SVG 源文件（浏览器可开；微信与部分软件不支持该格式）" aria-label="下载 SVG 图表"
                style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                         color: 'var(--text-muted)', padding: '2px 4px' }}>
                SVG
              </button>
            </>
          )}
          {/* 分享（2026-11-29 块菜单统一）：桌面块头与手机长按菜单同构 */}
          {onShare && (
            <button onClick={onShare} className="yuan-tip" data-tip="分享此消息"
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
          )}
          </>
        )}
      </div>
      {showSource && (
        <pre style={{
          margin: 0, padding: '8px 10px', fontSize: 11, maxHeight: 160, overflow: 'auto',
          borderBottom: '1px solid var(--border-light)', background: 'var(--bg-tertiary)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
        }}>{code}</pre>
      )}
      {svg ? (
        <div onClick={() => setZoom(true)} title="点击放大" aria-label="点击放大图表"
          style={{ padding: 12, overflow: 'auto', display: 'flex', justifyContent: 'center', cursor: 'zoom-in' }}
          dangerouslySetInnerHTML={{ __html: sanitizeSvg(svg) }} />
      ) : (
        <div style={{ padding: '16px 12px', fontSize: 12, color: err ? 'var(--danger)' : 'var(--text-muted)' }}>
          {err ? `图表语法错误：${err}` : '图表渲染中…'}
        </div>
      )}
      {/* SVG 直渲 + 统一缩放（2026-11-03）：与图片同款滚轮缩放/拖拽/双击/捏合 */}
      {zoom && svg && (
        <SvgZoomViewer svg={svg} dark={isDark} onClose={() => setZoom(false)} />
      )}
    </BlockLongPress>
  )
}

/* SVG 直渲（2026-10-26）：img + data URI——img 上下文不执行脚本，天然安全 */
function SvgBlock({ code, onShare }: { code: string; onShare?: () => void }) {
  const { isDark } = useTheme()
  const isMobile = useIsMobile()
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState(false)
  const uri = `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(code)))}`
  const copy = () => {
    void copyText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  // 块级长按菜单（2026-11-29 统一，与 HTML/Mermaid 块同构）：删「放大」（图形
  // 本身点击即放大）、恢复「查看/复制源码」、加「分享此消息」；下载 PNG 走高
  // 清重构版 svgToPngBlob（viewBox 分辨率矢量重栅格化）
  const menuItems: MobileMenuItem[] = [
    { label: showSource ? '隐藏源码' : '查看源码', icon: <TerminalIcon size={16} />,
      onClick: () => setShowSource((s) => !s) },
    { label: '复制源码', icon: <CopyIcon size={16} />, onClick: copy },
    { label: '下载 PNG', icon: <DownloadIcon size={16} />, onClick: async () => {
      const png = await svgToPngBlob(code)
      if (png) downloadBlob(`xiaoyuan-svg-${downloadTs()}.png`, png, 'image/png')
      else window.alert('PNG 转换失败：该图形引用了外部资源，请改下 SVG 格式')
    } },
    ...(onShare ? [{ label: '分享此消息', icon: <LinkIcon size={16} />, onClick: onShare }] : []),
  ]
  return (
    <BlockLongPress ariaLabel="SVG 图形块" menuItems={menuItems} style={{
      margin: '8px 0', borderRadius: 10, overflow: 'hidden',
      border: '1px solid var(--border)', background: 'var(--bg-primary)',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, padding: '5px 10px',
        background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)',
      }}>
        <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)' }}>SVG 图形</span>
        <div style={{ flex: 1 }} />
        {/* 手机端小功能移入长按菜单（2026-11-17 用户拍板）；图形本身点击即放大 */}
        {!isMobile && (
          <>
          <button onClick={() => setShowSource((s) => !s)}
            style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                     color: 'var(--text-muted)', padding: '2px 4px' }}>
            {showSource ? '隐藏源码' : '查看源码'}
          </button>
          <button onClick={copy} className="yuan-tip" data-tip={copied ? '已复制' : '复制源码'}
            aria-label="复制源码"
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                     color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex' }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          {/* 下载（2026-11-14 统一）：PNG 通用为主，SVG 源文件为辅（AI 标识注释放根元素后） */}
          <button onClick={async () => {
            const png = await svgToPngBlob(code)
            if (png) downloadBlob(`xiaoyuan-svg-${downloadTs()}.png`, png, 'image/png')
            else window.alert('PNG 转换失败：该图形引用了外部资源，请改下 SVG 格式')
          }}
            title="下载 PNG 图片（微信可直接发送）" aria-label="下载 PNG"
            style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                     color: 'var(--accent)', padding: '2px 4px' }}>
            PNG
          </button>
          <button onClick={() => downloadBlob(
            `xiaoyuan-svg-${downloadTs()}.svg`,
            `${code}\n<!-- 内容由 AI 生成 -->`, 'image/svg+xml;charset=utf-8')}
            title="下载 SVG 源文件（浏览器可开；微信与部分软件不支持该格式）" aria-label="下载 SVG 文件"
            style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 11,
                     color: 'var(--text-muted)', padding: '2px 4px' }}>
            SVG
          </button>
          {/* 分享（2026-11-29 块菜单统一）：桌面块头与手机长按菜单同构 */}
          {onShare && (
            <button onClick={onShare} className="yuan-tip" data-tip="分享此消息"
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
          )}
          </>
        )}
      </div>
      {showSource && (
        <pre style={{
          margin: 0, padding: '8px 10px', fontSize: 11, maxHeight: 160, overflow: 'auto',
          borderBottom: '1px solid var(--border-light)', background: 'var(--bg-tertiary)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
        }}>{code}</pre>
      )}
      <div style={{ padding: 12, display: 'flex', justifyContent: 'center', overflow: 'auto' }}>
        <img src={uri} alt="SVG 图形" style={{ maxWidth: '100%', cursor: 'zoom-in' }}
          onClick={() => setZoom(true)} title="点击放大" />
      </div>
      {/* 与图表块同口径（2026-11-03）：SVG 直渲 + 统一缩放 */}
      {zoom && (
        <SvgZoomViewer svg={code} dark={isDark} onClose={() => setZoom(false)} />
      )}
    </BlockLongPress>
  )
}

// 跨挂载的已朗读 tick（模块级单例）：MessageBubble 卸载重挂后不重读
const _lastReadTick: { current: number } = { current: 0 }

const MessageBubble = React.memo(function MessageBubbleInner({ msg, index, isLast, loading, liked, disliked, editing, user, setExpandedImage, onEditStart, onEditConfirm, onEditCancel, onFeedback, onReport, onRegenerate, onContinue, onFollowup, autoRead, autoReadTick, onOpenPanel, onSwitchWindow, ccActivity, variant, onShareMessage, onShareCodeBlock }: {
  msg: ChatMessage; index: number; isLast: boolean; loading: boolean
  liked?: boolean; disliked?: boolean; editing?: boolean
  user?: any; setExpandedImage: (v: string | null) => void
  onEditStart: (i: number) => void
  onEditConfirm: (i: number, content: string) => void
  onEditCancel: () => void
  onFeedback: (msgId: string | number, i: number, kind: 'like' | 'dislike') => void
  onReport?: (i: number) => void
  onRegenerate?: (i: number) => void
  onFollowup?: (text: string) => void
  onContinue?: () => void
  autoRead?: boolean; autoReadTick?: number
  onOpenPanel?: (link: string) => void
  // 多窗口 P3（2026-11-13）：委派任务卡「去执行窗口」——切到该智能体独立窗口；
  // #16：sid 可选（任务卡摘要消息带窗口会话引用 → 精确定位）
  onSwitchWindow?: (kind: 'chat' | 'claude' | 'automation', sid?: string) => void
  // CC 活动（任务卡执行中显示最近活动；来源 /chat/cc-activity 15s 轮询）
  ccActivity?: { latest: { message: string; detail: string; ts?: number; time: string } | null; age_s?: number } | null
  // 多窗口 P2（2026-11-13）：exec=执行窗口渲染（长任务智能体执行时间线：
  // 扁平块+全宽+操作行裁剪，无点赞点踩朗读重生成追问）；chat=气泡对话式
  variant?: 'chat' | 'exec'
  // 单条消息分享（2026-11-29）：公开链接分享整条消息；无 msg_id 的旧消息
  // 不显示入口；执行窗口/委派卡不分享（后端 400 双保险）
  onShareMessage?: (msgId: string) => void
  // 代码块粒度分享（2026-11-29 用户拍板「代码块应该只分享代码」）：index =
  // 通用围栏在消息全文中的序号（前后端同口径计数），只分享该代码块本身
  onShareCodeBlock?: (msgId: string, fenceIndex: number) => void
}) {
  const isUser = msg.role === 'user'
  const sender = !isUser ? (msg.sender || 'orchestrator') : null
  const agent = sender ? AGENT_CONFIG[sender] : null
  const isExec = variant === 'exec'
  // 委派任务卡（多窗口 P3）：主对话里 CC/自动化 的执行以任务卡呈现——
  // 状态徽章 + 去执行窗口入口；#16：摘要消息自带窗口引用（w/wk → 持久化后
  // 刷新/换端仍可精确定位执行会话）；流式期间 sender 推导（实时任务卡）
  const delegationKind = (msg.windowKind
    || (sender === 'claude' ? 'claude' : sender === 'automation' ? 'automation' : '')
    || ((msg.toolCalls || []).some((tc) => (tc.name || '').startsWith('delegate_to_claude')) ? 'claude' : '')
    || ((msg.toolCalls || []).some((tc) => (tc.name || '').startsWith('delegate_to_automation')) ? 'automation' : '')) as 'claude' | 'automation' | ''
  const isDelegation = !isExec && !!delegationKind
  // 块级分享入口（2026-11-29）：块菜单「分享此消息」= 分享整条消息（HTML/
  // Mermaid/SVG 三块共用）；无 msg_id 旧消息/执行窗口/委派卡无入口
  const blockShare = onShareMessage && msg.msg_id && !isExec && !isDelegation
    ? () => onShareMessage!(msg.msg_id!)
    : undefined
  // 代码块分享入口：普通代码块长按菜单 + 块头分享图标（只分享该块代码）
  const codeShare = onShareCodeBlock && msg.msg_id && !isExec && !isDelegation
    ? (fenceIndex: number) => onShareCodeBlock!(msg.msg_id!, fenceIndex)
    : undefined
  // 摘要消息是落库产物（不在流中）——恒显示「已完成」；实时任务卡才有执行中
  const delegationRunning = isDelegation && !msg.windowKind && loading && isLast
  const delegationFailed = isDelegation && !!msg.error
  const delegationStopped = isDelegation && !!msg.stopped
  const [copied, setCopied] = useState(false)
  const [copiedLink, setCopiedLink] = useState(false)
  const [draft, setDraft] = useState(msg.content)
  // B（2026-11-03）：折叠区改为原生不受控 <details>——流式期间不渲染折叠区
  // （走替换式实时面板），完成时挂载即默认收起，用户手动开合不受程序干扰。
  // 受控 open + onToggle 有 React 已知坑（程序移除属性时 toggle 事件回读旧值，
  // 折叠区反被撑开锁死），故彻底移除。
  // 朗读状态（AI 气泡）：获取中/播放中
  const [speaking, setSpeaking] = useState(false)
  // 移动端长按操作菜单（T14 P1-1）：桌面操作行隐藏，长按气泡弹底部 sheet
  const isMobile = useIsMobile()
  const { isDark } = useTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  // 自由复制（2026-11-25 用户诉求「以前长按可自由复制」）：长按菜单开启后
  // 本气泡文字恢复系统可选中（选词复制），再次长按可关闭恢复防误触
  const [freeSelect, setFreeSelect] = useState(false)
  const longPressTimerRef = useRef<number | null>(null)
  // 长按松手后浏览器会补发一次 click（落在菜单遮罩上）→ 吞掉这一次防「菜单即开即关」
  const suppressBackdropClickRef = useRef(false)
  const clearLongPress = () => {
    if (longPressTimerRef.current != null) {
      window.clearTimeout(longPressTimerRef.current)
      longPressTimerRef.current = null
    }
  }
  const closeMobileMenu = () => {
    if (suppressBackdropClickRef.current) {
      suppressBackdropClickRef.current = false
      return
    }
    setMenuOpen(false)
  }
  useEffect(() => () => clearLongPress(), [])
  // 注：HTML 块 iframe 内的长按桥接（__yuanMenu）由 InlineHtmlFrame 自处理
  // （T16 批次 2：块长按弹块级菜单而非消息菜单；微信内不注入长按桥接）
  const audioRef = useRef<HTMLAudioElement | null>(null)
  // 下一段预加载的音频（播完当前立即接上，消除分片接缝）
  const preloadRef = useRef<{ el: HTMLAudioElement; url: string } | null>(null)
  // 朗读序号：打断/重新朗读时递增，作废在途的合成请求
  const readSeqRef = useRef(0)
  // 进入编辑态时预填原内容
  useEffect(() => { if (editing) setDraft(msg.content) }, [editing])
  // 自动朗读：AI 回复完成后（autoReadTick 递增）触发一次；仅在最后一条且开启时
  // 已朗读 tick 跨组件生命周期持久（模块级）——useRef 随组件卸载重置，
  // 切页面切回时 autoReadTick 仍 >0 会重读整段（用户实测「切回还会读」）
  const autoReadFired = _lastReadTick
  useEffect(() => {
    if (!autoRead || !autoReadTick || autoReadTick <= autoReadFired.current) return
    if (!isLast) return
    // tick 一律在最后一条处消费（含执行窗口/委派任务卡——不读但消费）：
    // 残留 tick 不再泄漏到切回后的会话（用户实测「切窗口后乱读旧消息」根因）
    autoReadFired.current = autoReadTick
    // 多窗口 P2：执行窗口无朗读（语音仅对话窗口）；委派任务卡不自动朗读
    if (!isUser && !isExec && !isDelegation && msg.content.trim()) {
      toggleRead(true)  // 自动朗读：失败静默不弹窗
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoReadTick])

  // 统一停止朗读：暂停 + revoke blob URL + 复位（所有路径必须走这里，防泄漏）
  const stopReading = () => {
    // 2026-11-13 双音轨修复：作废在途分段循环的 seq——此前只暂停当前 Audio，
    // 另一个气泡接走朗读时，本气泡预取/在途的后续段仍会继续 pump 播放，
    // 出现两个音轨同时读（小元 + CC 各一段）
    readSeqRef.current += 1
    const audio = audioRef.current
    if (audio) {
      try { audio.pause() } catch { /* 忽略 */ }
      try { if (audio.src) URL.revokeObjectURL(audio.src) } catch { /* 忽略 */ }
    }
    const pre = preloadRef.current
    if (pre) {
      try { pre.el.pause() } catch { /* 忽略 */ }
      try { URL.revokeObjectURL(pre.url) } catch { /* 忽略 */ }
      preloadRef.current = null
    }
    audioRef.current = null
    setSpeaking(false)
    // 无条件清全局引用：globalStopReading 永远指向当前正在播的气泡，
    // 任何朗读结束（正常播完/打断/卸载）都该清（sweep 审查修复：此前按
    // 包装闭包身份比对永远不命中，残留引用会把同一气泡的下一次朗读 seq 立即作废）
    globalStopReading = null
    stopRef.current.fn = null
  }
  // 当前朗读循环的打断包装（标记 aborted，供「全失败才提示」判断）
  const stopRef = useRef<{ fn: (() => void) | null }>({ fn: null })
  // 卸载时停止朗读
  useEffect(() => () => stopReading()
    // eslint-disable-next-line react-hooks/exhaustive-deps
    , [])

  const copyContent = async () => {
    // C5 AI 标识（2026-10-29）：复制内容附显式标识（《标识办法》第 4 条
    // 下载/复制/导出须含标识）——用户消息原样，AI 消息追加声明
    const text = isUser ? msg.content : `${msg.content}

（以上内容由 AI 生成）`
    try { await navigator.clipboard.writeText(text) }
    catch {
      const ta = document.createElement('textarea')
      ta.value = text
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  // 朗读消息（豆包 TTS 分段连播）：口语化文本 → 按句分段（≤200 字/段）→
  // 串行合成 + 预取 1 段 → 每段一个 Audio 整段播放（段内不再字节切分，
  // 根除接缝咔哒；帧协议保证整帧边界）。长文不再截断。再点一次打断。
  // P1-6：单段合成失败跳过继续下一段（不再整体停）；自动朗读失败静默
  const toggleRead = async (isAuto = false) => {
    if (speaking) {
      // 作废在途合成请求；先经打断包装把旧循环标记为 aborted（全失败提示不误弹）
      stopRef.current.fn?.()
      stopRef.current.fn = null
      readSeqRef.current += 1
      stopReading()
      return
    }
    const seq = ++readSeqRef.current
    // 审查修复：区分「正常播完」与「被用户/其它气泡打断」——stopReading 已改为
    // 总是作废 seq（双音轨修复），全失败提示不能再靠 seq 判断，改显式 aborted 标记
    let aborted = false
    const wrappedStop = () => { aborted = true; stopReading() }
    stopRef.current.fn = wrappedStop
    // 全局互斥：打断其它气泡正在播放的朗读
    if (globalStopReading) globalStopReading()
    globalStopReading = wrappedStop
    setSpeaking(true)
    // 2026-11-28 手机无声修复：手机浏览器 autoplay 严格——异步合成完再 play()
    // 已离开用户手势上下文被拦截。在点按手势内立即播放静音音频解锁（iOS
    // Safari/Android Chrome 解锁后后续 Audio.play 放行）；失败静默
    try {
      const unlockCtx = new (window.AudioContext || (window as any).webkitAudioContext)()
      const unlockBuf = unlockCtx.createBuffer(1, 1, 22050)
      const unlockSrc = unlockCtx.createBufferSource()
      unlockSrc.buffer = unlockBuf
      unlockSrc.connect(unlockCtx.destination)
      unlockSrc.start(0)
      unlockSrc.stop(0.001)
      setTimeout(() => { unlockCtx.close().catch(() => {}) }, 200)
    } catch { /* 解锁失败静默——后续 play 重试兜底 */ }
    // C5 音频标识（2026-10-29）：朗读开始前播双音提示音（《标识办法》对合成音频的
    // 提示音要求；Web Audio 合成零依赖；整条消息一次，分段连播不重复；失败静默）
    try {
      const AC = window.AudioContext || (window as any).webkitAudioContext
      if (AC) {
        const ctx = new AC()
        if (ctx.state === 'suspended') ctx.resume().catch(() => {})
        const t0 = ctx.currentTime + 0.02
        const note = (freq: number, start: number, dur: number) => {
          const o = ctx.createOscillator()
          const g = ctx.createGain()
          o.type = 'sine'
          o.frequency.value = freq
          g.gain.setValueAtTime(0.0001, t0 + start)
          g.gain.exponentialRampToValueAtTime(0.12, t0 + start + 0.02)
          g.gain.exponentialRampToValueAtTime(0.0001, t0 + start + dur)
          o.connect(g)
          g.connect(ctx.destination)
          o.start(t0 + start)
          o.stop(t0 + start + dur + 0.05)
        }
        note(880, 0, 0.12)
        note(1174.66, 0.14, 0.16)
        setTimeout(() => { ctx.close().catch(() => {}) }, 600)
      }
    } catch { /* 提示音失败不影响朗读 */ }
    try {
      const speech = toSpeechText(msg.content)
      const segments = splitSpeechSegments(speech, 120)  // 2026-11-26：细分段降首声延迟
      if (!segments.length) throw new Error('没有可朗读的内容')

      // 段级队列：每段完整合成后才入队（天然抖动缓冲，不饿死）
      const queue: { blob: Blob; isLast: boolean }[] = []
      let playing = false
      let fetchingIdx = 0          // 下一个要发起的合成段
      let activeFetches = 0        // 在途合成数（预取 1 段 → ≤2）
      let allFetched = false
      let failedSegments = 0       // 合成失败段数（全失败才提示；部分失败跳过继续）

      const pump = () => {
        if (seq !== readSeqRef.current) return  // 已打断：队列作废
        if (playing) return
        if (!queue.length) {
          if (allFetched) stopReading()  // 全部段处理完：正常收尾
          return
        }
        const { blob } = queue.shift()!
        playing = true
        const url = URL.createObjectURL(blob)
        const audio = new Audio(url)
        audioRef.current = audio
        audio.onended = () => { URL.revokeObjectURL(url); playing = false; pump() }
        audio.onerror = () => { URL.revokeObjectURL(url); playing = false; pump() }
        const p = audio.play()
        if (p && p.catch) p.catch(() => {
          // 2026-11-26：播放被拦截（autoplay 预算耗尽）重试一次，仍失败才跳段
          setTimeout(() => {
            audio.play().then(() => {}).catch(() => { playing = false; pump() })
          }, 120)
        })
      }

      // 串行预取：发起下一段合成时保持 1 段预取余量（播放第 i 段时第 i+1 段已在途）；
      // retryIdx 指定时重试该段（合成失败重试，2026-11-28）
      const retried = new Set<number>()
      const fetchNext = (retryIdx?: number) => {
        if (seq !== readSeqRef.current) return
        if (fetchingIdx >= segments.length) { allFetched = true; pump(); return }
        if (activeFetches >= 2) return  // 在途 ≤2：当前播放段 + 预取段
        const i = retryIdx !== undefined ? retryIdx : fetchingIdx++
        if (retryIdx === undefined) fetchingIdx = Math.max(fetchingIdx, i + 1)
        activeFetches += 1
        let settled = false
        const done = () => { if (settled) return; settled = true; activeFetches -= 1 }
        // 2026-10-19 修复：onFragment 按 8KB 音频帧回调——此前每帧单独入队、
        // 每帧一个 Audio 播放（与「每段一个 Audio 整段播放」设计不符，帧边界
        // 接缝咔哒）；改为帧聚合，段完成（onDone）时整段入队
        const segBuf: Blob[] = []
        voiceTtsStream(
          segments[i],
          sender || undefined,
          (blob) => { if (seq === readSeqRef.current) segBuf.push(blob) },
          () => {
            done()
            if (seq === readSeqRef.current && segBuf.length) {
              queue.push({ blob: new Blob(segBuf, { type: segBuf[0].type || 'audio/mpeg' }), isLast: i === segments.length - 1 })
              pump()
            }
            fetchNext()  // 首段完成即可预取下一段
          },
        ).catch(() => {
          // 2026-11-28「没读完」修复：单段合成失败重试一次（上游偶发 429/超时
          // 不该直接跳段丢内容）；重试仍失败才跳过继续（P1-6 口径）
          if (retried.has(i)) {
            done()
            failedSegments += 1
            fetchNext()
            return
          }
          retried.add(i)
          setTimeout(() => { fetchNext(i) }, 300)
        })
      }
      fetchNext()
      // 等待全部完成（全部段处理完或 seq 作废）；60s 超时兜底强制收尾——
      // 2026-11-26 修复「点朗读不读」：异常路径（合成悬挂等）曾让此等待
      // 永不返回 → speaking 恒 true → 之后点喇叭全被判为「打断」，永不发声
      await new Promise<void>((resolve) => {
        const started = Date.now()
        const timer = setInterval(() => {
          if (seq !== readSeqRef.current) { clearInterval(timer); resolve(); return }
          if (allFetched && !queue.length && !playing && activeFetches === 0) { clearInterval(timer); resolve(); return }
          if (Date.now() - started > 60000) { clearInterval(timer); resolve(); return }
        }, 150)
      })
      if (seq !== readSeqRef.current) { stopReading(); return }
      // 全部段都失败才提示；自动朗读失败静默（P1-6）；
      // 被打断（含其它气泡接走朗读）不提示（审查修复）
      if (!aborted && failedSegments >= segments.length && !isAuto) {
        stopReading()
        alert('语音合成失败，请稍后重试')
      }
    } catch (err: any) {
      if (seq === readSeqRef.current) {
        stopReading()
        if (!isAuto) alert(err?.message || '语音合成失败，请稍后重试')
      }
    }
  }

  // 编辑态用保存/取消替换操作行；空内容的占位/工具气泡不显示操作行。
  // 2026-11-29：此前只认文本——纯图片消息既无操作行也无长按菜单；改为
  // 文本或图片任一存在即显示，文本系操作（朗读/复制/自由复制）按 hasText 守卫
  const hasText = msg.content.trim().length > 0
  const hasImages = (msg.images?.length || 0) > 0
  const showActions = !editing && (hasText || hasImages)

  // B 流式替换展示（2026-11-03 用户拍板）：生成中只显示当前进行中的一段——
  // 当前思考 / 当前工具卡，新段替换旧段；完成后全部收进折叠区
  const isStreaming = loading && isLast && msg.role === 'assistant'
  const runningCalls = isStreaming ? (msg.toolCalls || []).filter((tc) => tc.status === 'running') : []
  // 当前思考：正在累积的 reasoning → 当前执行工具的快照思考 → 首 token 前的最终思考
  const liveReasoning = !isStreaming ? '' : (
    (msg.reasoning && msg.reasoning.trim()) ? msg.reasoning
      : runningCalls.length ? (runningCalls[runningCalls.length - 1].reasoning || '')
      : (!msg.content ? (msg.finalReasoning || '') : '')
  )
  // 当前工具段：正在执行的调用（连续终端调用合并为一个面板）；
  // 工具已全部完成、回答未开始且无新思考时，保留最后一段作过渡
  const liveCalls: { kind: 'card' | 'terminal'; items: ToolCall[] }[] = (() => {
    const all = msg.toolCalls || []
    const src = runningCalls.length ? runningCalls
      : (!msg.content && !liveReasoning && all.length) ? [all[all.length - 1]]
      : []
    const segs: { kind: 'card' | 'terminal'; items: ToolCall[] }[] = []
    for (const tc of src) {
      const last = segs[segs.length - 1]
      if (isTerminalCall(tc) && last?.kind === 'terminal') last.items.push(tc)
      else if (isTerminalCall(tc)) segs.push({ kind: 'terminal', items: [tc] })
      else if (last?.kind === 'card') last.items.push(tc)
      else segs.push({ kind: 'card', items: [tc] })
    }
    return segs
  })()

  // 自由复制退出 chip（2026-11-28 二修）：浮在气泡右上角（此前在气泡下方
  // 不显眼，用户「结束只能切页面」）。自由复制模式下长按让位系统选词——
  // 点 X 恢复防误触（长按菜单回归）
  const freeSelectChip = freeSelect && (
    <button onClick={() => setFreeSelect(false)} className="yuan-tip" data-tip="恢复防误触（长按菜单回归）"
      aria-label="结束自由复制"
      style={{
        marginTop: 8, alignSelf: isUser ? 'flex-end' : 'flex-start',
        display: 'flex', alignItems: 'center', gap: 4, border: '1px solid var(--accent)',
        background: 'var(--accent-light)', color: 'var(--accent)', borderRadius: 999,
        fontSize: 12, padding: '3px 14px', cursor: 'pointer',
      }}>
      结束自由复制
    </button>
  )

  // 气泡内操作行（常显，按钮本体 0.65 → 1 hover 微反馈）；
  // 多窗口 P2：执行窗口裁剪——无朗读/点赞/点踩/举报/重新生成/继续生成，只留复制与修改
  const bubbleActions = showActions && !isMobile ? (
    <div className="msg-actions" style={{ display: 'flex', gap: 2, justifyContent: 'flex-end', marginTop: 6, marginBottom: -4 }}>
      {hasText && !isUser && !isExec && !isDelegation && (
        <button onClick={() => toggleRead()} className="yuan-tip" data-tip={speaking ? '打断朗读' : '朗读'} aria-label={speaking ? '打断朗读' : '朗读'}
          style={iconBtnStyle(false, speaking)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          {speaking ? (
            // 朗读中：跳动波形动画，点击打断
            <span className="msg-read-bars" style={{ display: 'flex', alignItems: 'flex-end', gap: 1.5, height: 13 }}>
              <i style={{ width: 2, height: 5, background: 'var(--accent)', borderRadius: 1, animation: 'msgReadBar 0.9s ease-in-out infinite' }} />
              <i style={{ width: 2, height: 11, background: 'var(--accent)', borderRadius: 1, animation: 'msgReadBar 0.9s ease-in-out 0.15s infinite' }} />
              <i style={{ width: 2, height: 8, background: 'var(--accent)', borderRadius: 1, animation: 'msgReadBar 0.9s ease-in-out 0.3s infinite' }} />
              <i style={{ width: 2, height: 12, background: 'var(--accent)', borderRadius: 1, animation: 'msgReadBar 0.9s ease-in-out 0.45s infinite' }} />
            </span>
          ) : (
            <svg {...iconProps}>
              <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
              <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
              <path d="M19.07 4.93a10 10 0 0 1 0 14.14" />
            </svg>
          )}
        </button>
      )}
      {hasText && (
      <button onClick={copyContent} className="yuan-tip" data-tip="复制" aria-label="复制"
        style={iconBtnStyle(isUser, copied)}
        onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
        onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
        {copied ? (
          <svg {...iconProps}><polyline points="20 6 9 17 4 12" /></svg>
        ) : (
          <svg {...iconProps}>
            <rect width="14" height="14" x="8" y="8" rx="2" ry="2" />
            <path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />
          </svg>
        )}
      </button>
      )}
      {/* 分享（2026-11-29 单条消息公开链接）：旧消息无 msg_id 无入口 */}
      {!isExec && !isDelegation && onShareMessage && msg.msg_id && (
        <button onClick={() => onShareMessage!(msg.msg_id!)} className="yuan-tip" data-tip="分享" aria-label="分享"
          style={iconBtnStyle(isUser)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          <LinkIcon size={13} />
        </button>
      )}
      {/* 保存图片（2026-11-29）：气泡内上传图此前无下载入口（仅 SVG 块有） */}
      {hasImages && !isExec && !isDelegation && (
        <button onClick={() => { void (msg.images || []).forEach((img, i) => { void downloadImage(addToken(img), `xiaoyuan-image-${i + 1}`) }) }}
          className="yuan-tip" data-tip={(msg.images?.length || 0) > 1 ? `保存图片（${msg.images!.length}张）` : '保存图片'} aria-label="保存图片"
          style={iconBtnStyle(isUser)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          <DownloadIcon size={13} />
        </button>
      )}
      {isUser ? (
        <button onClick={() => onEditStart(index)} disabled={loading} className="yuan-tip" data-tip="修改" aria-label="修改"
          style={iconBtnStyle(isUser)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          <svg {...iconProps}><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" /></svg>
        </button>
      ) : (isExec || isDelegation) ? null : (
        <>
        <button onClick={() => onFeedback(msg.msg_id || index, index, 'like')} disabled={loading}
          className="yuan-tip" data-tip={liked ? '取消点赞' : '点赞'} aria-label={liked ? '取消点赞' : '点赞'}
          style={iconBtnStyle(false, !!liked)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          <svg {...iconProps} fill={liked ? 'currentColor' : 'none'}>
            <path d="M7 10v12" />
            <path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2h0a3.13 3.13 0 0 1 3 3.88Z" />
          </svg>
        </button>
        <button onClick={() => onFeedback(msg.msg_id || index, index, 'dislike')} disabled={loading}
          className="yuan-tip" data-tip={disliked ? '取消点踩' : '点踩（内容不会进入记忆）'} aria-label={disliked ? '取消点踩' : '点踩'}
          style={{ ...iconBtnStyle(false, !!disliked), color: disliked ? 'var(--danger)' : undefined }}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          <svg {...iconProps} fill={disliked ? 'currentColor' : 'none'}>
            <path d="M17 14V2" />
            <path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z" />
          </svg>
        </button>
        {/* 举报（C7 投诉举报机制，2026-10-29）：落工单由管理员处理 */}
        {onReport && (
          <button onClick={() => onReport(index)} disabled={loading}
            className="yuan-tip" data-tip="举报" aria-label="举报"
            style={iconBtnStyle(false)}
            onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
            onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
            <svg {...iconProps}>
              <path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z" />
              <line x1="4" x2="4" y1="22" y2="15" />
            </svg>
          </button>
        )}
        {/* 重新生成：只替换本条气泡（2026-10-25 起不再截断其后消息） */}
        {onRegenerate && (
          <button onClick={() => onRegenerate(index)} disabled={loading}
            className="yuan-tip" data-tip="重新生成" aria-label="重新生成"
            style={iconBtnStyle(false)}
            onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
            onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
            <svg {...iconProps}><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" /><path d="M8 16H3v5" /></svg>
          </button>
        )}
        {/* U4 继续生成：回答被 max_tokens 截断（后端 finish_reason=length 标志） */}
        {msg.truncated && onContinue && (
          <button onClick={onContinue} disabled={loading}
            className="yuan-tip" data-tip="让 AI 接着写完整" aria-label="继续生成"
            style={{
              marginLeft: 6, padding: '3px 12px', borderRadius: 999,
              border: '1px solid var(--accent)', background: 'var(--accent-light)',
              color: 'var(--accent)', fontSize: 12, fontWeight: 600,
              cursor: loading ? 'default' : 'pointer', lineHeight: 1.6,
            }}>
            继续生成
          </button>
        )}
        </>
      )}
    </div>
  ) : null

  // 移动端长按菜单项（与桌面操作行一一对应；执行窗口仅复制）
  // 2026-11-25 用户拍板：菜单居中 + 图标 + 「自由复制」（恢复系统选词复制）
  const mobileMenuItems: MobileMenuItem[] = []
  if (showActions) {
    if (hasText && !isUser && !isExec && !isDelegation) {
      mobileMenuItems.push({ label: speaking ? '打断朗读' : '朗读', onClick: () => toggleRead(),
        icon: <SpeakerIcon size={16} /> })
    }
    if (hasText) mobileMenuItems.push({ label: '复制', onClick: () => { void copyContent() },
      icon: <CopyIcon size={16} /> })
    // 分享（2026-11-29 单条消息公开链接）：旧消息无 msg_id 无入口；流式期间
    // 置灰（消息未落库会 404）
    if (!isExec && !isDelegation && onShareMessage && msg.msg_id) {
      mobileMenuItems.push({ label: '分享', onClick: () => onShareMessage!(msg.msg_id!),
        icon: <LinkIcon size={16} />, disabled: loading })
    }
    // 保存图片（2026-11-29）：纯图片消息此前无任何菜单——补下载入口
    if (hasImages) {
      mobileMenuItems.push({
        label: (msg.images?.length || 0) > 1 ? `保存图片（${msg.images!.length}张）` : '保存图片',
        onClick: () => { void (msg.images || []).forEach((img, i) => { void downloadImage(addToken(img), `xiaoyuan-image-${i + 1}`) }) },
        icon: <DownloadIcon size={16} />,
      })
    }
    if (hasText) mobileMenuItems.push(freeSelect
      ? { label: '关闭自由复制', onClick: () => setFreeSelect(false),
          icon: <CheckIcon size={16} /> }
      : { label: '自由复制', onClick: () => setFreeSelect(true),
          icon: <ClipboardIcon size={16} /> })
    if (isUser) {
      mobileMenuItems.push({ label: '修改', onClick: () => onEditStart(index), disabled: loading,
        icon: <EditIcon size={16} /> })
    } else if (!isExec && !isDelegation) {
      mobileMenuItems.push({ label: liked ? '取消点赞' : '点赞', onClick: () => onFeedback(msg.msg_id || index, index, 'like'), disabled: loading })
      mobileMenuItems.push({ label: disliked ? '取消点踩' : '点踩', onClick: () => onFeedback(msg.msg_id || index, index, 'dislike'), disabled: loading })
      if (onReport) mobileMenuItems.push({ label: '举报', onClick: () => onReport(index), disabled: loading })
      if (onRegenerate) mobileMenuItems.push({ label: '重新生成', onClick: () => onRegenerate(index), disabled: loading })
      if (msg.truncated && onContinue) mobileMenuItems.push({ label: '继续生成', onClick: onContinue, disabled: loading })
    }
  }
  // 块级小功能（2026-11-17 用户拍板：HTML/SVG 块头部按钮手机端隐藏，下载移入长按菜单）
  if (!isUser && !isExec && !isDelegation && !loading && msg.content) {
    const blockSegs = splitSpecialBlocks(msg.content)
    const htmlSeg = blockSegs.find((s) => s.type === 'html')
    const svgSeg = blockSegs.find((s) => s.type === 'svg')
    if (htmlSeg) {
      mobileMenuItems.push({ label: '下载 HTML', icon: <DownloadIcon size={16} />, onClick: () => downloadBlob(
        `xiaoyuan-html-${downloadTs()}.html`,
        `<!-- 内容由 AI 生成 -->\n${injectBrandFooter(buildInlineHtmlSrcDoc(htmlSeg.value, isDark))}`,
        'text/html') })
    }
    if (svgSeg) {
      mobileMenuItems.push({ label: '下载图表 PNG', icon: <DownloadIcon size={16} />, onClick: () => {
        void svgToPngBlob(svgSeg.value).then((png) => {
          if (png) downloadBlob(`xiaoyuan-chart-${downloadTs()}.png`, png, 'image/png')
          else window.alert('PNG 转换失败：该图表引用了外部资源，请改下 SVG 格式')
        }).catch(() => {})
      } })
    }
  }

  return (
    <div className="chat-msg-row"
      onContextMenu={isMobile ? (e) => e.preventDefault() : undefined}
      onTouchStart={isMobile && mobileMenuItems.length ? (e) => {
        // 长按 500ms 弹菜单（滑动取消；松手即清除计时器）；松手补发的 click
        // 由 suppressBackdropClickRef 吞掉防「即开即关」，700ms 后放行后续点按。
        // T16 批次 2 互斥：命中块区域（data-block-area）不弹消息菜单（块长按
        // 归块级菜单）；查看器打开时长按直接跳过（放大后长按不生效）。
        // 2026-11-28：自由复制模式下长按让位系统选词（不再弹菜单打断选择）
        const t = e.target as HTMLElement
        if (freeSelect) return
        if (isZoomViewerOpen() || (t.closest && t.closest('[data-block-area]'))) return
        clearLongPress()
        longPressTimerRef.current = window.setTimeout(() => {
          suppressBackdropClickRef.current = true
          setMenuOpen(true)
          window.setTimeout(() => { suppressBackdropClickRef.current = false }, 700)
        }, 500)
        void e
      } : undefined}
      onTouchMove={isMobile ? () => clearLongPress() : undefined}
      onTouchEnd={isMobile ? () => clearLongPress() : undefined}
      style={{
      marginBottom: isExec ? 10 : 14,
      display: 'flex',
      flexDirection: 'column',
      alignItems: !isExec && isUser ? 'flex-end' : 'flex-start',
      maxWidth: '100%',
      minWidth: 0,  // 溢出修复：防止行内 flex 链把整页撑出横向滚动
    }}>
      {menuOpen && mobileMenuItems.length > 0 && (
        <MobileSheetMenu items={mobileMenuItems} onClose={closeMobileMenu} />
      )}
      {agent && !msg.windowKind && (
        <div style={{
          fontSize: 12, fontWeight: 600, marginBottom: 3, marginLeft: 2,
          color: agent.color, display: 'flex', alignItems: 'center', gap: 6,
        }}>
          <span style={{
            width: 6, height: 6, borderRadius: '50%', background: agent.color,
            display: 'inline-block', flexShrink: 0,
          }} />
          {agent.label}
          {/* C5 AI 标识（2026-10-29，《标识办法》第 4 条）：AI 气泡常显徽标 */}
          <span style={{
            fontSize: 10, fontWeight: 500, padding: '1px 6px', borderRadius: 999,
            background: 'var(--bg-tertiary)', color: 'var(--text-muted)',
            flexShrink: 0, lineHeight: 1.5,
          }}>AI 生成</span>
        </div>
      )}
      {/* 委派任务卡（多窗口 P3）：主对话里长任务智能体的执行状态徽章 +
          去执行窗口入口——排队/执行中（脉冲）/完成/失败/停止；
          #16 摘要消息（sender=orchestrator + windowKind）也补智能体身份 */}
      {isDelegation && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, marginLeft: 2, flexWrap: 'wrap' }}>
          {msg.windowKind && (
            <span style={{
              fontSize: 12, fontWeight: 600, color: AGENT_CONFIG[delegationKind].color,
              display: 'inline-flex', alignItems: 'center', gap: 6,
            }}>
              <span style={{ width: 6, height: 6, borderRadius: '50%', background: AGENT_CONFIG[delegationKind].color, display: 'inline-block', flexShrink: 0 }} />
              委派 · {AGENT_CONFIG[delegationKind].label}
            </span>
          )}
          {/* 执行中：CC 最近活动（/chat/cc-activity 15s 轮询） */}
          {delegationRunning && delegationKind === 'claude' && ccActivity?.latest && (
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              最近活动 · {ccActivity.latest.time}
            </span>
          )}
          <span style={{
            display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 600,
            padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
            background: delegationFailed ? 'var(--danger-soft)'
              : delegationRunning ? 'var(--accent-soft)'
              : delegationStopped ? 'var(--bg-tertiary)'
              : 'var(--success-soft)',
            color: delegationFailed ? 'var(--danger)'
              : delegationRunning ? 'var(--accent)'
              : delegationStopped ? 'var(--text-muted)'
              : 'var(--success)',
          }}>
            <span style={{
              width: 6, height: 6, borderRadius: '50%', flexShrink: 0,
              background: delegationFailed ? 'var(--danger)'
                : delegationRunning ? 'var(--accent)'
                : delegationStopped ? 'var(--text-muted)'
                : 'var(--success)',
              animation: delegationRunning ? 'pulse 1.2s ease-in-out infinite' : 'none',
            }} />
            {delegationFailed ? '执行失败' : delegationRunning ? '执行中' : delegationStopped ? '已停止' : '已完成'}
          </span>
          {/* 审查修复：执行中不渲染跳转按钮——点击会触发 guardBusySession 确认，
              确认即 stopStream 杀掉正在跑的委派（按钮承诺「查看」变成「中断」）；
              执行中看进度靠状态徽章+最近活动，完成后按钮出现 */}
          {onSwitchWindow && !delegationRunning && (
            <button onClick={() => onSwitchWindow(delegationKind as 'claude' | 'automation', msg.windowSession)} className="yuan-tip"
              data-tip={`切到 ${AGENT_CONFIG[delegationKind]?.label} 独立窗口查看执行过程`}
              aria-label={`去${AGENT_CONFIG[delegationKind]?.label}执行窗口`}
              style={{
                fontSize: 11, fontWeight: 600, padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
                border: `1px solid ${AGENT_CONFIG[delegationKind]?.color || 'var(--accent)'}`,
                background: 'none', cursor: 'pointer',
                color: AGENT_CONFIG[delegationKind]?.color || 'var(--accent)',
                transition: 'all 0.12s',
              }}
            >
              去执行窗口 ›
            </button>
          )}
        </div>
      )}
      {isUser && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 3, marginRight: 4, fontWeight: 500 }}>
          {user?.display_name || user?.username || '我'}
        </div>
      )}

      <div className="chat-msg-bubble" style={{
        position: 'relative',
        padding: '10px 16px',
        // 自由复制（2026-11-25 用户诉求）：长按菜单开启后本气泡文字可选中。
        // 2026-11-28 修复「不能用」：-webkit-touch-callout 必须同时放开——
        // 微信/X5 的原生选词由 touch-callout 控制，只改 user-select 无效
        userSelect: freeSelect ? 'text' : undefined,
        WebkitUserSelect: freeSelect ? 'text' : undefined,
        WebkitTouchCallout: freeSelect ? 'default' : undefined,
        borderRadius: isDelegation ? 12 : isExec ? 8 : (isUser ? '18px 18px 4px 18px' : '4px 14px 14px 14px'),
        maxWidth: (isExec || isDelegation) ? '100%' : '75%',
        minWidth: 0,  // 2026-10-26 溢出修复：flex 项默认 min-width:auto 会被
                      // 超长内容撑开——min-width:0 让气泡严守 75% 上限
        // 委派任务卡（多窗口 P3，2026-11-13）：主对话不出现 CC/自动化 聊天气泡——
        // 以带边框的卡片呈现（身份+状态+执行摘要+去执行窗口），区别于对话气泡
        // 执行窗口（P2）：扁平块全宽灰底（Linear 式左色条），无气泡圆角/阴影
        background: isDelegation ? 'var(--bg-input)' : isExec ? 'var(--bg-secondary)' : isUser ? 'var(--accent)' : 'var(--bg-tertiary)',
        color: (isExec || isDelegation) ? 'var(--text-primary)' : isUser ? '#fff' : 'var(--text-primary)',
        border: isDelegation ? '1px solid var(--border)' : undefined,
        borderLeft: agent ? `3px solid ${agent.color}`
          : isExec && isUser ? '3px solid var(--accent)' : undefined,
        boxShadow: isExec ? 'none' : (isUser
          ? '0 1px 3px rgba(88,157,246,0.2)'
          : '0 1px 2px var(--shadow-sm)'),
        whiteSpace: 'pre-wrap',
        fontSize: 14,
        lineHeight: 1.65,
        overflowWrap: 'anywhere',  // 超长无空格串（长链接/base64/长 token）硬折行
        wordBreak: 'break-word',
      }}>
        {loading && isLast && msg.role === 'assistant' && !msg.content && (!msg.toolCalls || msg.toolCalls.length === 0) ? (
          <LoadingDots />
        ) : isUser ? (
          <>
            {editing ? (
              <div style={{ minWidth: 220 }}>
                <textarea className="msg-edit-textarea" value={draft} autoFocus rows={3}
                  onChange={(e) => setDraft(e.target.value)}
                  style={{ width: '100%', boxSizing: 'border-box', background: 'var(--bg-primary)',
                    color: 'var(--text-primary)', border: '1px solid var(--border)', borderRadius: 8,
                    fontSize: 14, padding: '8px 10px', fontFamily: 'inherit', resize: 'vertical',
                    display: 'block', outline: 'none' }} />
                <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', marginTop: 8 }}>
                  <button onClick={onEditCancel} className="yuan-tip" data-tip="取消" aria-label="取消"
                    style={{ ...iconBtnStyle(true), opacity: 0.9, background: 'rgba(255,255,255,0.15)' }}
                    onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
                    onMouseLeave={(e) => e.currentTarget.style.opacity = '0.9'}>
                    <svg {...iconProps}><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
                  </button>
                  <button onClick={() => onEditConfirm(index, draft)} disabled={!draft.trim()}
                    className="yuan-tip" data-tip="保存" aria-label="保存"
                    style={{ ...iconBtnStyle(true), background: '#fff', color: 'var(--accent)', opacity: draft.trim() ? 0.95 : 0.5 }}>
                    <svg {...iconProps}><polyline points="20 6 9 17 4 12" /></svg>
                  </button>
                </div>
              </div>
            ) : (
              <>{msg.content}</>
            )}
            {msg.images && msg.images.length > 0 && (
              <div style={{ display: 'flex', gap: 8, overflowX: 'auto', marginTop: 8 }}>
                {msg.images.map((img, j) => (
                  <img key={j} src={addToken(img)} loading="lazy"
                    onClick={() => setExpandedImage(addToken(img))}
                    style={{ height: 120, borderRadius: 6, flexShrink: 0, cursor: 'pointer', border: '1px solid var(--border)' }} />
                ))}
              </div>
            )}
      {freeSelectChip}
      {bubbleActions}
          </>
        ) : (
          <>
            {msg.progress && (
              <div style={{ marginBottom: 8, padding: '6px 10px', background: 'var(--accent-light)', borderRadius: 6 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-secondary)', marginBottom: 4 }}>
                  <span>{msg.progress.message || '处理中...'}</span>
                  <span>{msg.progress.current}/{msg.progress.total}</span>
                </div>
                <div style={{ height: 4, background: 'var(--border)', borderRadius: 2, overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${Math.round((msg.progress.current / Math.max(msg.progress.total, 1)) * 100)}%`, background: 'var(--accent)', borderRadius: 2, transition: 'width 0.3s' }} />
                </div>
              </div>
            )}
            {/* B（2026-11-03 用户拍板）：流式期间思考/工具调用依次替换展示——
                只显示当前进行中的一段（新段替换旧段，不堆叠）；完成后全部收进折叠区 */}
            {isStreaming ? (
              (liveReasoning || liveCalls.length || (!msg.content && (msg.toolCalls || []).length)) ? (
                <div style={{ marginBottom: 8 }}>
                  {liveReasoning && (
                    <div style={{ marginBottom: 4 }}>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', fontStyle: 'italic', marginBottom: 4 }}>
                        思考中…
                      </div>
                      <div style={{ padding: '8px 12px', background: 'var(--bg-secondary)', borderRadius: 6, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.6, maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
                        {liveReasoning}
                      </div>
                    </div>
                  )}
                  {liveCalls.map((seg, si) => seg.kind === 'terminal' ? (
                    <TerminalView key={`live-t${si}`} calls={seg.items} defaultOpen />
                  ) : (
                    <div key={`live-c${si}`}>
                      {seg.items.map((tc, j) => (
                        <ToolCallCard key={j} call={tc} />
                      ))}
                    </div>
                  ))}
                </div>
              ) : null
            ) : (msg.reasoning || msg.finalReasoning || msg.toolCalls?.length) ? (
              <div style={{ marginBottom: 8 }}>
                {(msg.reasoning || msg.finalReasoning || msg.toolCalls?.length) ? (
                <details>
                <summary style={{ cursor: 'pointer', fontSize: 12, color: 'var(--text-secondary)', userSelect: 'none', outline: 'none' }}>
                  {msg.toolCalls?.length
                    ? `${(msg.reasoning || msg.finalReasoning) ? `思考${msg.reasoningTime ? ` (${msg.reasoningTime}s)` : ''} · ` : ''}${msg.toolCalls.length} 次工具调用`
                    : `思考过程${msg.reasoningTime ? ` (${msg.reasoningTime}s)` : ''}`}
                </summary>
                {/* 旧消息：整段思考（时序交叉改造前的历史数据） */}
                {msg.reasoning && (
                  <div style={{ marginTop: 6, padding: '8px 12px', background: 'var(--bg-secondary)', borderRadius: 6, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.6, maxHeight: 200, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
                    {msg.reasoning}
                  </div>
                )}
                {/* 时序交叉：每段思考紧跟其触发的工具调用卡；命令类工具（Bash 等）
                    合并为终端面板（P2 对话内嵌终端，2026-10-23） */}
                {(() => {
                  const segs: { kind: 'card' | 'terminal'; items: typeof msg.toolCalls }[] = []
                  for (const tc of msg.toolCalls || []) {
                    const last = segs[segs.length - 1]
                    const isT = isTerminalCall(tc)
                    if (isT && last?.kind === 'terminal') last.items!.push(tc)
                    else if (isT) segs.push({ kind: 'terminal', items: [tc] })
                    else if (last?.kind === 'card') last.items!.push(tc)
                    else segs.push({ kind: 'card', items: [tc] })
                  }
                  return segs.map((seg, si) => {
                    if (seg.kind === 'terminal') {
                      const reasonings = seg.items!.filter((tc) => tc.reasoning).map((tc) => tc.reasoning!)
                      return (
                        <div key={`t${si}`}>
                          {reasonings.map((r, ri) => (
                            <div key={ri} style={{ marginTop: 6, padding: '8px 12px', background: 'var(--bg-secondary)', borderRadius: 6, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.6, maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
                              {r}
                            </div>
                          ))}
                          <TerminalView calls={seg.items!} />
                        </div>
                      )
                    }
                    return seg.items!.map((tc, j) => (
                      <div key={`c${si}-${j}`}>
                        {tc.reasoning && (
                          <div style={{ marginTop: 6, padding: '8px 12px', background: 'var(--bg-secondary)', borderRadius: 6, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.6, maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
                            {tc.reasoning}
                          </div>
                        )}
                        <ToolCallCard call={tc} />
                      </div>
                    ))
                  })
                })()}
                {/* 最终思考：无后续工具调用时的收尾推理（回答前） */}
                {msg.finalReasoning && (
                  <div style={{ marginTop: 6, padding: '8px 12px', background: 'var(--bg-secondary)', borderRadius: 6, fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.6, maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
                    {msg.finalReasoning}
                  </div>
                )}
                </details>
                ) : null}
              </div>
            ) : null}
            {/* HTML 直渲（2026-10-26）：流式期间走纯 markdown（逐 token 正则切分有
                性能成本），完成后按段切分——```html 围栏与完整 HTML 文档进沙箱
                iframe 渲染，其余照旧 Markdown */}
            {(loading && isLast) ? (
              <MarkdownContent content={msg.content} onImageExpand={setExpandedImage} />
            ) : (
              splitSpecialBlocks(msg.content).map((seg, si) => (
                seg.type === 'html' ? (
                  <InlineHtmlFrame key={si} html={seg.value} onShare={blockShare} />
                ) : seg.type === 'mermaid' ? (
                  <MermaidBlock key={si} code={seg.value} onShare={blockShare} />
                ) : seg.type === 'svg' ? (
                  <SvgBlock key={si} code={seg.value} onShare={blockShare} />
                ) : seg.type === 'code' ? (
                  // 代码块粒度分享（2026-11-29）：普通代码围栏独立成段——长按
                  // 菜单「分享代码」只分享该块；块头分享图标同入口
                  <BlockLongPress key={si} ariaLabel="代码块"
                    menuItems={codeShare ? [{
                      label: '分享代码', icon: <LinkIcon size={16} />,
                      onClick: () => codeShare(seg.index! as number),
                    }] : []}>
                    <CodeBlock lang={seg.lang || 'code'} text={seg.text || ''}
                      onShare={codeShare ? () => codeShare(seg.index! as number) : undefined} />
                  </BlockLongPress>
                ) : (
                  <MarkdownContent key={si} content={seg.value} onImageExpand={setExpandedImage} />
                )
              ))
            )}
            {/* 流式打字光标（通用 AI 对话方案，2026-10-25）：生成中文本末尾闪烁 */}
            {loading && isLast && !!msg.content && !msg.error && (
              <span className="stream-cursor" aria-hidden="true" />
            )}
            {/* 来源网站列表（2026-11-19 用户需求「搜索的网站显示在下面」，
                借鉴豆包/Perplexity 成熟形态）：search_web 工具调用的结果
                解析出 title/url 显示在回答下方；流式期间不渲染（完成才全量） */}
            {!isUser && !loading && (
              <SourcesBlock toolCalls={(msg.toolCalls || []).map((tc) => ({
                name: tc.name, result: tc.result,
              }))} />
            )}
            {msg.error && (
              <div style={{
                marginTop: 8, padding: '8px 12px', borderRadius: 8,
                background: 'var(--bg-tertiary)', border: '1px solid var(--border)',
                fontSize: 12.5, color: 'var(--text-secondary)',
                display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
              }}>
                <span style={{ flex: 1, wordBreak: 'break-word' }}>{msg.error}</span>
                <button onClick={() => onRegenerate?.(index)}
                  title="重试" aria-label="重试"
                  style={{
                    padding: '4px 12px', borderRadius: 6, border: '1px solid var(--accent)',
                    background: 'transparent', color: 'var(--accent)', cursor: 'pointer',
                    fontSize: 12, flexShrink: 0,
                  }}>重试</button>
              </div>
            )}
            {msg.complianceWarning && (
              <div style={{
                marginTop: 8, padding: '8px 12px', borderRadius: 8,
                background: 'var(--warning-soft)', border: '1px solid var(--warning)',
                fontSize: 12.5, color: 'var(--warning)',
              }}>
                本条回复已触发内容安全审核，平台正在人工复核（《生成式AI服务管理暂行办法》第 15 条）。
              </div>
            )}
            {msg.stopped && !msg.content && (
              <div style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>已停止</div>
            )}
            {msg.stopped && msg.content && (
              <div style={{ marginTop: 6, fontSize: 11, color: 'var(--text-muted)' }}>— 已停止生成 —</div>
            )}
            {msg.pageLink && (
              <div style={{
                display: 'inline-flex', alignItems: 'stretch', marginTop: 6,
                borderRadius: 8, overflow: 'hidden', border: '1px solid var(--border)',
                maxWidth: '100%', background: 'var(--bg-input)',
              }}>
                {onOpenPanel ? (
                  // 统一入口形态（2026-10-17 用户拍板）：所有子页面链接点击
                  // 均在对话内浮窗/浮层打开（桌面浮窗可拖动缩放/移动全屏浮层）；
                  // 修饰键点击放行浏览器默认（新标签/直接访问独立路由）
                  <a href={msg.pageLink}
                    onClick={(e) => {
                      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
                      e.preventDefault()
                      e.stopPropagation()
                      onOpenPanel(msg.pageLink!)
                    }}
                    style={{
                      display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 12px',
                      background: agent?.color || 'var(--accent)',
                      color: '#fff', fontSize: 12, fontWeight: 500, textDecoration: 'none',
                      transition: 'opacity 0.15s', flexShrink: 0,
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.opacity = '0.85')}
                    onMouseLeave={(e) => (e.currentTarget.style.opacity = '1')}
                  >{msg.pageLink.includes('/agent/dashboard') || msg.pageLink.includes('/agent/board') ? <BarChartIcon size={13} /> : msg.pageLink.includes('/agent/automation') ? <BotIcon size={13} /> : msg.pageLink.includes('/planet') ? <PlanetIcon size={13} /> : <ClipboardIcon size={13} />} 打开面板</a>
                ) : (
                  <Link to={msg.pageLink}
                    onClick={(e) => e.stopPropagation()}
                    style={{
                      display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 12px',
                      background: agent?.color || 'var(--accent)',
                      color: '#fff', fontSize: 12, fontWeight: 500, textDecoration: 'none',
                      transition: 'opacity 0.15s', flexShrink: 0,
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.opacity = '0.85')}
                    onMouseLeave={(e) => (e.currentTarget.style.opacity = '1')}
                  >{msg.pageLink.includes('/agent/dashboard') || msg.pageLink.includes('/agent/board') ? <BarChartIcon size={13} /> : msg.pageLink.includes('/agent/automation') ? <BotIcon size={13} /> : msg.pageLink.includes('/planet') ? <PlanetIcon size={13} /> : <ClipboardIcon size={13} />} 打开面板</Link>
                )}
                {/* 独立页面链接明文显示（同框右侧；点击复制，可直接浏览器打开/收藏） */}
                <button onClick={(e) => {
                  e.stopPropagation()
                  navigator.clipboard.writeText(window.location.origin + msg.pageLink)
                    .then(() => setCopiedLink(true))
                    .catch(() => {})
                  setTimeout(() => setCopiedLink(false), 1500)
                }}
                  className="yuan-tip" data-tip="点击复制此链接（可直接浏览器打开）"
                  title="复制页面链接" aria-label="复制页面链接"
                  style={{
                    display: 'inline-flex', alignItems: 'center', gap: 5, padding: '5px 10px',
                    color: 'var(--text-secondary)', fontSize: 11, cursor: 'pointer', lineHeight: 1,
                    fontFamily: 'monospace', minWidth: 0, background: 'transparent', border: 'none',
                    borderLeft: '1px solid var(--border)',
                  }}>
                  {copiedLink ? <CheckIcon size={12} /> : <LinkIcon size={11} />}
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{msg.pageLink}</span>
                </button>
              </div>
            )}
            {msg.images && msg.images.length > 0 && (
              <div style={{ display: 'flex', gap: 8, overflowX: 'auto', marginTop: 8 }}>
                {msg.images.map((img, j) => (
                  <img key={j} src={addToken(img)} loading="lazy"
                    onClick={() => setExpandedImage(addToken(img))}
                    style={{ height: 120, borderRadius: 6, flexShrink: 0, cursor: 'pointer', border: '1px solid var(--border)' }} />
                ))}
              </div>
            )}
            {msg.htmls && msg.htmls.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }}>
                {msg.htmls.map((url, j) => (
                  <HtmlFrame key={j} url={url} title={`交互图表 ${j + 1}`} />
                ))}
              </div>
            )}
            {bubbleActions}
            {/* 本次消耗（2026-11-07 定稿，借鉴 Claude.ai 消息 meta 惯例）：
                气泡底部小字浅色行——顶部区域与思考折叠区抢位已否决（左上/
                同行均挤压或突兀）；思考时长仍在折叠标题；费用不对普通用户展示 */}
            {msg.usage && (msg.usage.prompt_tokens || msg.usage.completion_tokens) ? (
              <div style={{ marginTop: 4, fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.5 }}>
                消耗 {fmtTokens(msg.usage.prompt_tokens + msg.usage.completion_tokens)} tokens
                {msg.usage.cache_hit_tokens ? ` · 缓存命中 ${fmtTokens(msg.usage.cache_hit_tokens)}` : ''}
              </div>
            ) : null}
          </>
        )}
      </div>
      {/* 追问预测（2026-10-31 用户拍板）：放在聊天气泡外面——AI 预测用户接下来
          可能问的问题；普通/娱乐对话出现，coding/工具轮次不出 */}
      {!isUser && !loading && onFollowup && (msg.suggestions?.length || 0) > 0
        && !msg.toolCalls?.length && sender !== 'claude' && !isExec && !isDelegation && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
          {(msg.suggestions || []).slice(0, 3).map((s) => (
            <button key={s} onClick={() => onFollowup(s)}
              style={{
                padding: '5px 12px', borderRadius: 999, fontSize: 12.5,
                border: '1px solid var(--border)', background: 'var(--bg-input)',
                color: 'var(--text-secondary)', cursor: 'pointer',
                transition: 'all 0.15s',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--accent)'; e.currentTarget.style.color = 'var(--accent)' }}
              onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-secondary)' }}>
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
)

export default MessageBubble
