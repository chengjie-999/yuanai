/* 图表/HTML/SVG 渲染块（T32，2026-12-02 从 MessageBubble.tsx 原样提取——
   候选区/星球笔记复用同一渲染口径，props 不变，行为零变化）：
   InlineHtmlFrame（```html 沙箱 iframe 直渲）/ MermaidBlock（mermaid→SVG 图）/
   SvgBlock（```svg 直渲）/ HtmlViewer + SvgZoomViewer（全屏放大）。
   buildInlineHtmlSrcDoc 导出供 MessageBubble 下载菜单复用。 */
import React, { useEffect, useState } from 'react'
import { useTheme } from '../../contexts/ThemeContext'
import { useIsMobile } from '../../hooks/useIsMobile'
import { downloadBlob, downloadTs, svgToPngBlob, injectBrandFooter, copyText, splitSpecialBlocks } from './helpers'
import sanitizeSvg from './svgSanitize'
import { LinkIcon, CheckIcon, CopyIcon, DownloadIcon, TerminalIcon, MaximizeIcon } from '../icons'
import { ZoomViewer } from './ZoomableImage'
import MobileSheetMenu, { type MobileMenuItem } from './MobileSheetMenu'
import BlockLongPress from './BlockLongPress'
// Portal 悬浮提示（2026-12-09）：块头按钮在聊天滚动区内，yuan-tip 伪元素气泡
// 贴容器上缘时被 overflow 裁剪（同 MessageBubble 悬浮遮挡批次）
import Tooltip from '../common/Tooltip'
import MarkdownContent, { CodeBlock, COLLAPSE_LINES } from '../MarkdownContent'

/* markdown + 图表/HTML 分段渲染统一口径（T32，2026-12-02）：splitSpecialBlocks
   切分后各段交给对应渲染器。MessageBubble 自行展开（需逐段挂分享菜单），
   候选区/星球笔记/编辑器预览共用本组件（无分享需求） */
export function DiagramMdContent({ content, indent, onImageExpand, wikiTitles, onWikiLink, onWikiCreate }: {
  content: string
  indent?: boolean
  onImageExpand?: (src: string) => void
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
}) {
  return (
    <>
      {splitSpecialBlocks(content).map((seg, si) =>
        seg.type === 'html' ? <InlineHtmlFrame key={si} html={seg.value} />
        : seg.type === 'mermaid' ? <MermaidBlock key={si} code={seg.value} />
        : seg.type === 'svg' ? <SvgBlock key={si} code={seg.value} />
        : seg.type === 'code' ? <CodeBlock key={si} lang={seg.lang || 'code'} text={seg.text || ''} />
        : <MarkdownContent key={si} content={seg.value} indent={indent} onImageExpand={onImageExpand}
            wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />)}
    </>
  )
}

/* HTML 块 srcDoc 组装（主题适配，2026-10-26）：完整文档注入 color-scheme（尊重
   文档自带配色）；片段外壳按站点明暗显式上色（iframe 不继承站点的 data-theme）。
   2026-11-17 提为模块函数——气泡长按菜单「下载 HTML」复用同一口径 */
export function buildInlineHtmlSrcDoc(html: string, isDark: boolean): string {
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
   但 opaque origin 无法触碰页面数据（不给 allow-same-origin） */
export function InlineHtmlFrame({ html, onShare, thumb }: {
  html: string; onShare?: () => void; thumb?: boolean
}) {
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
  // 块长按归块菜单，不再弹消息菜单；微信内不注入长按桥接故收不到）。
  // T46 修复（2026-12-07 用户报「点叉陆续显示上下文其他 HTML」）：window
  // 'message' 是广播——此前不校验 e.source，任一块的 iframe 点击会把页面里
  // 所有 HTML 块的查看器叠着打开，点叉一层层关。校验来源窗口后只有被点的
  // 那一块响应。
  const iframeRef = React.useRef<HTMLIFrameElement | null>(null)
  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (!e.data) return
      if (e.source !== iframeRef.current?.contentWindow) return  // 只认本块 iframe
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
          <Tooltip tip={copied ? '已复制' : '复制源码'}>
          <button onClick={copy}
            aria-label="复制源码"
            style={{
              background: 'none', border: 'none', cursor: 'pointer', padding: 2,
              color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex',
            }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          </Tooltip>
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
            <Tooltip tip="分享此消息">
            <button onClick={onShare}
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
            </Tooltip>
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
      {thumb ? (
        /* 气泡外缩略图（2026-12-12 用户纠正「html为啥在原位，我说的全提出来」）：
           整页渲染截取顶部 200px 预览 + 遮罩条，点击开全屏查看器——pointerEvents
           none 让预览态 iframe 不可交互，点击落在预览容器 */
        <div className="dthumb-html" data-tip="点击查看全貌"
          onClick={() => setZoom(true)}
          style={{
            position: 'relative', width: 320, maxWidth: '100%', height: 200,
            overflow: 'hidden', cursor: 'zoom-in',
          }}>
          <div style={{ pointerEvents: 'none' }}>
            <iframe ref={iframeRef} srcDoc={srcDoc} sandbox="allow-scripts allow-popups" title="HTML 渲染"
              style={{ width: '100%', height: 420, border: 'none', display: 'block' }} />
          </div>
          <div style={{
            position: 'absolute', left: 0, right: 0, bottom: 0, height: 30,
            background: 'linear-gradient(transparent, var(--overlay))',
            display: 'flex', alignItems: 'flex-end', justifyContent: 'center',
            gap: 6, paddingBottom: 6, color: '#fff', pointerEvents: 'none',
          }}>
            <MaximizeIcon size={13} />
            <span style={{ fontSize: 11 }}>HTML 渲染 · 点击查看全貌</span>
          </div>
        </div>
      ) : (
        <iframe ref={iframeRef} srcDoc={srcDoc} sandbox="allow-scripts allow-popups" title="HTML 渲染"
          style={{ width: '100%', height: 420, border: 'none', display: 'block', cursor: 'zoom-in' }} />
      )}
      {/* iframe 内长按桥接 → 块级菜单（非微信；点击放大吞掉由 _iframeMenuOpenedAt 负责） */}
      {blockMenuOpen && (
        <MobileSheetMenu items={menuItems} onClose={() => setBlockMenuOpen(false)} />
      )}
      {zoom && <HtmlViewer html={html} onClose={() => setZoom(false)} />}
    </BlockLongPress>
  )
}

/* 全屏查看器（2026-10-29）：HTML 渲染结果全屏查看——沙箱 iframe 保持
   allow-scripts 隔离，不给越界新标签（blob 同源脚本 XSS 风险）。
   2026-12-12 用户拍板「html 放大滑动滚轮上下不放大缩小了就上下滑动吧」：
   去滚轮/双击缩放注入——HTML 是文档，滚轮=iframe 内自然上下滚动（iframe
   独立文档，滚轮本就不冒泡宿主），plain 模式不再包 ZoomViewport（无缩放
   徽章/拖拽），Esc 关闭由 plain 外壳自处理。 */
function HtmlViewer({ html, onClose, title = 'HTML 全屏查看' }: { html: string; onClose: () => void; title?: string }) {
  const { isDark } = useTheme()
  // T16 批次 2（2026-11-18）去桥接：查看器 srcDoc 用干净 base 重建（不含
  // __yuanZoom/__yuanMenu 桥接）——查看器内点击/长按不再发桥接消息
  const srcDoc = React.useMemo(() => buildInlineHtmlSrcDoc(html, isDark), [html, isDark])
  return (
    <ZoomViewer onClose={onClose} title={title} plain>
      <iframe srcDoc={srcDoc} sandbox="allow-scripts allow-popups" title="全屏查看"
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
        {/* T23-P0（2026-11-22）：直渲前 sanitizeSvg 剥事件属性/伪协议/可执行元素。
            svg 为空=图表仍在渲染中（2026-12-12 渲染中点缩略图也立即开查看器，
            渲染完自动换图）——占位文案，避免「点了没反应」 */}
        {svg ? (
          <div dangerouslySetInnerHTML={{ __html: sanitizeSvg(svg) }} />
        ) : (
          <div style={{ padding: '60px 24px', textAlign: 'center', fontSize: 13,
                        color: dark ? '#64748b' : '#9ca3af' }}>图表渲染中…</div>
        )}
      </div>
    </ZoomViewer>
  )
}

/* 图块缩略图（2026-12-12 用户拍板「不是迷你条，是缩略图」）：长图
   （源码 > COLLAPSE_LINES 行）气泡内渲染为缩小预览图 + 底部遮罩条提示，
   点击全屏大视图（ZoomViewport 滚轮缩放/拖拽）；短图保持直渲（业界共识：
   小图折叠过度）。渲染完成前显示占位（渲染中点缩略图也立即开查看器占位，
   渲染完自动换图——避免「点了没反应」）。
   data-tip 同文案「点击查看全貌」，探针同选择器。 */
function DiagramThumb({ label, status, onOpen, children }: {
  label: string
  status?: { text: string; danger?: boolean }
  onOpen: () => void
  children?: React.ReactNode
}) {
  return (
    <div className="yuan-tip" data-tip="点击查看全貌"
      onClick={onOpen}
      style={{
        margin: 0, borderRadius: 8, cursor: 'zoom-in', position: 'relative',
        overflow: 'hidden', border: '1px solid var(--border)',
        background: 'var(--bg-primary)', transition: 'border-color 0.15s',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--accent)' }}
      onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)' }}>
      {children || (
        <div style={{
          padding: '30px 16px', textAlign: 'center', fontSize: 12,
          color: status?.danger ? 'var(--danger)' : 'var(--text-muted)',
        }}>
          {status ? status.text : '渲染中…'}
        </div>
      )}
      {/* 底部遮罩条：图块名 + 点击提示（pointerEvents none——点击整体开大图） */}
      <div style={{
        position: 'absolute', left: 0, right: 0, bottom: 0, height: 30,
        background: 'linear-gradient(to top, rgba(0,0,0,0.6), transparent)',
        display: 'flex', alignItems: 'flex-end', justifyContent: 'flex-end',
        padding: '0 8px 6px', pointerEvents: 'none',
      }}>
        <span style={{ fontSize: 11, color: '#fff', display: 'flex', alignItems: 'center', gap: 4 }}>
          <MaximizeIcon size={12} /> {status ? status.text : `${label} · 点击查看全貌`}
        </span>
      </div>
    </div>
  )
}

/* Mermaid 图表直渲（2026-10-26）：动态 import 按需加载，不进主包；
   主题跟随明暗切换重渲染；语法错误回退显示源码；可像图片一样放大（2026-10-29） */
export function MermaidBlock({ code, onShare }: { code: string; onShare?: () => void }) {
  const [svg, setSvg] = useState('')
  const [err, setErr] = useState('')
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState(false)
  const { isDark } = useTheme()
  const isMobile = useIsMobile()
  // 长图简略形态（2026-12-12 用户拍板「不是迷你条，是缩略图」）：气泡内渲染缩小
  // 预览图 + 底部遮罩条，点击看全屏大图（长块由 MessageBubble 层抽到气泡底部）
  const mermaidLines = code.split('\n')
  const foldable = mermaidLines.length > COLLAPSE_LINES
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
          <Tooltip tip={copied ? '已复制' : '复制源码'}>
          <button onClick={copy}
            aria-label="复制源码"
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                     color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex' }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          </Tooltip>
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
            <Tooltip tip="分享此消息">
            <button onClick={onShare}
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
            </Tooltip>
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
      {foldable ? (
        <DiagramThumb label="图表"
          status={err ? { text: '图表语法错误', danger: true } : svg ? undefined : { text: '渲染中…' }}
          onOpen={() => setZoom(true)}>
          {svg && (
            <div style={{ padding: 10, display: 'flex', justifyContent: 'center' }}>
              {/* scoped 类名：style 标签全局，限定 dthumb-svg 防波及页面其它 SVG */}
              <style>{`.dthumb-svg svg{width:100%!important;height:auto!important;max-height:200px!important;display:block}`}</style>
              <div className="dthumb-svg" style={{ width: 'min(100%, 320px)' }}
                dangerouslySetInnerHTML={{ __html: sanitizeSvg(svg) }} />
            </div>
          )}
        </DiagramThumb>
      ) : svg ? (
        <div onClick={() => setZoom(true)} title="点击放大" aria-label="点击放大图表"
          style={{ padding: 12, overflow: 'auto', display: 'flex', justifyContent: 'center', cursor: 'zoom-in' }}
          dangerouslySetInnerHTML={{ __html: sanitizeSvg(svg) }} />
      ) : (
        <div style={{ padding: '16px 12px', fontSize: 12, color: err ? 'var(--danger)' : 'var(--text-muted)' }}>
          {err ? `图表语法错误：${err}` : '图表渲染中…'}
        </div>
      )}
      {/* SVG 直渲 + 统一缩放（2026-11-03）：与图片同款滚轮缩放/拖拽/双击/捏合。
          渲染中点击缩略图也立即打开（svg 空→查看器显示渲染中占位，就绪后自动换图） */}
      {zoom && (
        <SvgZoomViewer svg={svg} dark={isDark} onClose={() => setZoom(false)} />
      )}
    </BlockLongPress>
  )
}

/* SVG 直渲（2026-10-26）：img + data URI——img 上下文不执行脚本，天然安全 */
export function SvgBlock({ code, onShare }: { code: string; onShare?: () => void }) {
  const { isDark } = useTheme()
  const isMobile = useIsMobile()
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState(false)
  const uri = `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(code)))}`
  // 长图简略形态（2026-12-12 用户拍板「不是迷你条，是缩略图」）：气泡内渲染缩小
  // 预览图 + 底部遮罩条，点击看全屏大图（长块由 MessageBubble 层抽到气泡底部）（与图表块同口径）
  const svgLines = code.split('\n')
  const foldable = svgLines.length > COLLAPSE_LINES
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
          <Tooltip tip={copied ? '已复制' : '复制源码'}>
          <button onClick={copy}
            aria-label="复制源码"
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                     color: copied ? 'var(--success)' : 'var(--text-muted)', display: 'flex' }}>
            {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          </button>
          </Tooltip>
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
            <Tooltip tip="分享此消息">
            <button onClick={onShare}
              aria-label="分享此消息"
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2,
                       color: 'var(--text-muted)', display: 'flex' }}>
              <LinkIcon size={13} />
            </button>
            </Tooltip>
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
      {foldable ? (
        <DiagramThumb label="SVG 图形" onOpen={() => setZoom(true)}>
          <div style={{ padding: 10, display: 'flex', justifyContent: 'center' }}>
            <img src={uri} alt="SVG 图形"
              style={{ maxWidth: 'min(100%, 320px)', maxHeight: 200, display: 'block' }} />
          </div>
        </DiagramThumb>
      ) : (
        <div style={{ padding: 12, display: 'flex', justifyContent: 'center', overflow: 'auto' }}>
          <img src={uri} alt="SVG 图形" style={{ maxWidth: '100%', cursor: 'zoom-in' }}
            onClick={() => setZoom(true)} title="点击放大" />
        </div>
      )}
      {/* 与图表块同口径（2026-11-03）：SVG 直渲 + 统一缩放 */}
      {zoom && (
        <SvgZoomViewer svg={code} dark={isDark} onClose={() => setZoom(false)} />
      )}
    </BlockLongPress>
  )
}
