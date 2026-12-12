import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ChatMessage, ToolCall } from '../../types'
import ToolCallCard from '../ToolCallCard'
import TerminalView, { isTerminalCall } from './TerminalView'
import MarkdownContent, { CodeBlock, COLLAPSE_LINES } from '../MarkdownContent'
import { AGENT_CONFIG } from '../../config/agents'
import { useTheme } from '../../contexts/ThemeContext'
import { useIsMobile } from '../../hooks/useIsMobile'
import { voiceTtsStream, getStoredBubbleAlign } from '../../api'
// 流式自动朗读全局互斥（T47 二次反馈 2026-12-07）：气泡朗读按钮与自动朗读
// 互为镜像——朗读中按钮显示「打断」点击即断；流式读启用时同样打断整段朗读。
// 与 useStreamingRead 相互引用（函数声明提升 + 仅运行时调用，无循环初始化问题）
import { stopOtherStreamingRead, isStreamingReadActive, onStreamingActiveChange } from '../../hooks/useStreamingRead'
import { LoadingDots, addToken, toSpeechText, splitSpeechSegments, useSecuredUrl, splitSpecialBlocks, fmtTokens, downloadBlob, downloadTs, svgToPngBlob, injectBrandFooter, downloadImage, copyText, type ContentSegment } from './helpers'
import { BarChartIcon, BotIcon, ClipboardIcon, PlanetIcon, LinkIcon, CheckIcon, CopyIcon, DownloadIcon, SpeakerIcon, EditIcon, FlagIcon, MoreHorizontalIcon } from '../icons'
import { isZoomViewerOpen } from './ZoomableImage'
import MobileSheetMenu, { type MobileMenuItem } from './MobileSheetMenu'
// Portal 悬浮提示（2026-12-09）：聊天滚动区 yuan-tip 伪元素气泡贴容器上缘时被
// overflow 裁剪（用户报「悬浮遮挡」）——统一换 body 层 portal 气泡，永不裁剪
import Tooltip from '../common/Tooltip'
import BubbleMoreMenu, { type BubbleMoreItem } from './BubbleMoreMenu'
import BlockLongPress from './BlockLongPress'
import SourcesBlock from './SourcesBlock'
// 图表/HTML/SVG 渲染块（T32，2026-12-02 提取至 DiagramBlocks.tsx——候选区/
// 星球笔记复用同一渲染口径；buildInlineHtmlSrcDoc 供下载菜单复用）
import { InlineHtmlFrame, MermaidBlock, SvgBlock, buildInlineHtmlSrcDoc } from './DiagramBlocks'
// 消息头像（T33-C1，2026-12-03）：AI 左 + 用户右（微信式）
import { AgentAvatar } from './Avatars'
// T36（2026-12-04）桥接交互面：CC 任务清单卡 + 本机终端 Agent 提问卡
import TodoListCard from './TodoListCard'
import QuestionCard from './QuestionCard'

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

// 跨挂载的已朗读 tick（模块级单例）：MessageBubble 卸载重挂后不重读
const _lastReadTick: { current: number } = { current: 0 }

// T36（2026-12-04）：问题卡与正文分离——CC 约定输出的【提问】行已由后端
// 提取渲染成 QuestionCard，正文渲染/复制/朗读都剥掉标记行避免重复
const stripQuestionMarkers = (content: string): string =>
  content.replace(/【提问】[^\n]*\n?/g, '').trimEnd()

const MessageBubble = React.memo(function MessageBubbleInner({ msg, index, isLast, loading, liked, disliked, editing, afterCount, setExpandedImage, onEditStart, onEditConfirm, onEditCancel, onFeedback, onReport, onRegenerate, onContinue, onFollowup, autoRead, autoReadTick, onOpenPanel, onSwitchWindow, ccActivity, variant, onShareMessage, onShareCodeBlock }: {
  msg: ChatMessage; index: number; isLast: boolean; loading: boolean
  liked?: boolean; disliked?: boolean; editing?: boolean
  setExpandedImage: (v: string | null) => void
  onEditStart: (i: number) => void
  onEditConfirm: (i: number, content: string) => void
  afterCount: number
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
  onSwitchWindow?: (kind: 'chat' | 'claude' | 'automation' | 'feedback', sid?: string) => void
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
  // T36（2026-12-04）：有问题卡时正文剥【提问】行（渲染/复制/朗读共用干净文本）
  const cleanContent = useMemo(
    () => ((msg.questions?.length || 0) > 0 ? stripQuestionMarkers(msg.content) : msg.content),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [msg.content, msg.questions?.length],
  )
  // 长块抽底（2026-12-12 用户拍板「代码块渲染到气泡下面」+「是气泡外的底部」）：
  // 正文文字照常从上到下；>15 行的代码/图表段抽到气泡外下方（保序），组件内部
  // 走缩略图/迷你条形态；短块与 HTML 渲染块保持原位。流式期间返回 null（纯
  // markdown 渲染，逐 token 正则切分有性能成本——沿用既有口径）。
  const contentSegs = useMemo(() => {
    if (loading && isLast) return null
    const segs = splitSpecialBlocks(cleanContent)
    const main: typeof segs = []
    const tail: typeof segs = []
    segs.forEach((seg) => {
      const raw = seg.type === 'code' ? (seg.text || '') : (seg.value || '')
      const long = (seg.type === 'mermaid' || seg.type === 'svg' || seg.type === 'code')
        && raw.split('\n').length > COLLAPSE_LINES
      ;(long ? tail : main).push(seg)
    })
    return { main, tail }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cleanContent, loading, isLast])
  const renderSeg = (seg: ContentSegment, si: number) =>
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
      <MarkdownContent key={si} content={seg.value} onImageExpand={setExpandedImage}
        citeMode={hasWebSources} />
    )
  // 引用标记 [N] → 上标（2026-12-11）：仅消息含 search_web 工具调用时启用，
  // 防普通消息里 arr[1] 类下标被误转（与下方 SourcesBlock 渲染同门槛）
  const hasWebSources = (msg.toolCalls || []).some((tc) => (tc.name || '').startsWith('search_web'))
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
  // Mermaid/SVG 三块共用）；无 msg_id 旧消息/委派卡无入口
  // T65 二次修正（2026-12-12 用户纠正「通用功能合并给 CC」）：执行窗口放开分享
  const blockShare = onShareMessage && msg.msg_id && !isDelegation
    ? () => onShareMessage!(msg.msg_id!)
    : undefined
  // 代码块分享入口：普通代码块长按菜单 + 块头分享图标（只分享该块代码）
  const codeShare = onShareCodeBlock && msg.msg_id && !isDelegation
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
  // T47 二次反馈（2026-12-07 用户报「自动朗读没办法中断，跟气泡的朗读按钮
  // 不是同步的吗」）：订阅流式自动朗读全局活跃态——正在被读的最后一条 AI
  // 气泡朗读按钮镜像为「打断朗读」，点击即打断（与流式读打断整段朗读互成镜像）
  const [streamingReading, setStreamingReading] = useState(false)
  useEffect(() => onStreamingActiveChange(setStreamingReading), [])
  // T47 二次反馈（2026-12-07 用户拍板「用户气泡靠右，改到设置里，默认靠右」）：
  // 位置偏好由设置页写入 localStorage 并经事件同步（已挂载气泡即时生效）
  const [bubbleAlign, setBubbleAlign] = useState<'right' | 'left'>(getStoredBubbleAlign)
  useEffect(() => {
    const sync = () => setBubbleAlign(getStoredBubbleAlign())
    window.addEventListener('yuan-bubble-align-changed', sync)
    return () => window.removeEventListener('yuan-bubble-align-changed', sync)
  }, [])
  // T47 二次反馈：朗读按钮状态 = 本气泡整段朗读 || 流式自动朗读进行中
  //（仅最后一条 AI 气泡镜像；执行窗口/委派卡本无朗读按钮不受影响）
  const readActive = speaking || (streamingReading && isLast && !isUser && !isExec && !isDelegation)
  // 移动端长按操作菜单（T14 P1-1）：桌面操作行隐藏，长按气泡弹底部 sheet
  const isMobile = useIsMobile()
  const { isDark } = useTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  // 自由复制（2026-11-25 用户诉求「以前长按可自由复制」）：长按菜单开启后
  // 本气泡文字恢复系统可选中（选词复制），再次长按可关闭恢复防误触
  const [freeSelect, setFreeSelect] = useState(false)
  // T46（2026-12-07 用户报「自由复制只能选择没有复制」）：系统选词工具条在
  // 部分浏览器/微信 X5 不出现或没有复制项——监听本气泡内选区，出现时浮
  // 「复制所选」chip 补复制入口（点按复制，1.5s 已复制反馈）
  const bubbleRef = useRef<HTMLDivElement | null>(null)
  const [selText, setSelText] = useState('')
  const [selCopied, setSelCopied] = useState(false)
  useEffect(() => {
    if (!freeSelect) { setSelText(''); return }
    const update = () => {
      const sel = window.getSelection()
      if (!sel || sel.rangeCount === 0) { setSelText(''); return }
      const text = sel.toString().trim()
      const node = sel.anchorNode
      const inBubble = !!node && !!bubbleRef.current && bubbleRef.current.contains(node)
      setSelText(inBubble ? text : '')
    }
    document.addEventListener('selectionchange', update)
    document.addEventListener('touchend', update)
    document.addEventListener('mouseup', update)
    return () => {
      document.removeEventListener('selectionchange', update)
      document.removeEventListener('touchend', update)
      document.removeEventListener('mouseup', update)
    }
  }, [freeSelect])
  // T37-C8（2026-12-04）：桌面「⋯」折叠子面板——锚定按钮 + 开合状态
  const moreBtnRef = useRef<HTMLButtonElement | null>(null)
  const [moreOpen, setMoreOpen] = useState(false)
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
  // 进入编辑态时预填原内容；退出时复位两步确认武装态
  useEffect(() => { if (editing) { setDraft(msg.content); setConfirmArmed(false) } }, [editing])
  const [confirmArmed, setConfirmArmed] = useState(false)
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
    const text = isUser ? msg.content : `${cleanContent}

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
    // T47 二次反馈：流式自动朗读进行中——被读的气泡按钮已镜像为「打断」
    //（点击到这里即打断，不再另开整段朗读）；其余气泡点击朗读先断流式读
    // 再继续整段读（双向互斥）
    if (!isAuto && isStreamingReadActive()) {
      stopOtherStreamingRead()
      if (isLast && !isUser && !isExec && !isDelegation) return
    }
    const seq = ++readSeqRef.current
    // 审查修复：区分「正常播完」与「被用户/其它气泡打断」——stopReading 已改为
    // 总是作废 seq（双音轨修复），全失败提示不能再靠 seq 判断，改显式 aborted 标记
    let aborted = false
    const wrappedStop = () => { aborted = true; stopReading() }
    stopRef.current.fn = wrappedStop
    // 全局互斥：打断其它气泡正在播放的朗读（含流式自动朗读——双向镜像）
    if (globalStopReading) globalStopReading()
    stopOtherStreamingRead()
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
      // T36 口径：朗读用剥掉【提问】标记行的干净文本（与渲染/复制一致）；
      // T47：toSpeechText 内部再剥代码围栏（朗读代码一点意义没有）
      const speech = toSpeechText(cleanContent)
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
  // T58（2026-12-09）：折叠头总用时——已完成调用的时长求和（执行中不参与；
  // 历史数据/旧链路无 duration 字段则维持原文案不显示）
  const toolTotal = (msg.toolCalls || []).reduce((acc, tc) => acc + (typeof tc.duration === 'number' ? tc.duration : 0), 0)
  const toolTotalText = (msg.toolCalls || []).some((tc) => typeof tc.duration === 'number')
    ? (toolTotal >= 60
      ? `${Math.floor(toolTotal / 60)}m${Math.round(toolTotal % 60)}s`
      : `${Math.round(toolTotal * 10) / 10}s`) : ''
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
    <Tooltip tip="恢复防误触（长按菜单回归）"
      wrapStyle={{ marginTop: 8, alignSelf: isUser ? (bubbleAlign === 'left' ? 'flex-start' : 'flex-end') : 'flex-start' }}>
      <button onClick={() => setFreeSelect(false)}
        aria-label="结束自由复制"
        style={{
          display: 'flex', alignItems: 'center', gap: 4, border: '1px solid var(--accent)',
          background: 'var(--accent-light)', color: 'var(--accent)', borderRadius: 999,
          fontSize: 12, padding: '3px 14px', cursor: 'pointer',
        }}>
        结束自由复制
      </button>
    </Tooltip>
  )

  // 自由复制选区复制 chip（T46）：与结束 chip 同款形态——选中本气泡文字时
  // 浮现（系统工具条缺复制项的浏览器兜底），点按复制所选
  const selectionCopyChip = freeSelect && selText && (
    <Tooltip tip="复制选中的文字"
      wrapStyle={{ marginTop: 8, alignSelf: isUser ? (bubbleAlign === 'left' ? 'flex-start' : 'flex-end') : 'flex-start' }}>
      <button onClick={() => {
        void copyText(selText)
        setSelCopied(true)
        setTimeout(() => setSelCopied(false), 1500)
      }}
        aria-label="复制所选"
        style={{
          display: 'flex', alignItems: 'center', gap: 4, border: '1px solid var(--accent)',
          background: selCopied ? 'var(--accent)' : 'var(--accent-light)',
          color: selCopied ? '#fff' : 'var(--accent)', borderRadius: 999,
          fontSize: 12, padding: '3px 14px', cursor: 'pointer',
        }}>
        {selCopied ? <CheckIcon size={12} /> : <CopyIcon size={12} />}
        {selCopied ? '已复制' : '复制所选'}
      </button>
    </Tooltip>
  )

  // 气泡内操作行（常显，按钮本体 0.65 → 1 hover 微反馈）；
  // T65 二次修正（2026-12-12 用户纠正「通用功能合并给 CC」）：执行窗口与对话
  // 窗口同套操作——分享/重新生成/继续生成全部放开；仅流式同步朗读保留差异
  //（exec 输出模式不同）与委派卡不适用项
  // T37-C8（2026-12-04 用户指令「图标有点多了，保留5个常用的，多余的折叠」）：
  // 常用平铺=朗读/复制/点赞/点踩/重新生成；其余（分享/保存图片/修改/举报/
  // 继续生成）折叠进「⋯」锚定子面板（BubbleMoreMenu）
  const bubbleMoreItems: BubbleMoreItem[] = []
  if (showActions) {
    if (!isDelegation && onShareMessage && msg.msg_id) {
      bubbleMoreItems.push({
        label: '分享', onClick: () => onShareMessage!(msg.msg_id!),
        icon: <LinkIcon size={15} />,
      })
    }
    // T64（2026-12-11）：执行窗口（CC/自动化）放开通用功能——保存图片/举报
    // 与对话窗口同套代码；继续生成仍限对话窗口（CC 端不支持云端截断续写）
    if (hasImages && !isDelegation) {
      bubbleMoreItems.push({
        label: (msg.images?.length || 0) > 1 ? `保存图片（${msg.images!.length}张）` : '保存图片',
        onClick: () => { void (msg.images || []).forEach((img, i) => { void downloadImage(addToken(img), `xiaoyuan-image-${i + 1}`) }) },
        icon: <DownloadIcon size={15} />,
      })
    }
    if (isUser) {
      bubbleMoreItems.push({ label: '修改', onClick: () => onEditStart(index), disabled: loading, icon: <EditIcon size={15} /> })
    } else if (!isDelegation) {
      if (onReport) {
        bubbleMoreItems.push({ label: '举报', onClick: () => onReport(index), disabled: loading, icon: <FlagIcon size={15} /> })
      }
      // T65 二次修正（2026-12-12）：CC 窗口放开「继续生成」——截断续写走桥接
      //（SessionStore 带上下文），与对话窗口同套代码
      if (msg.truncated && onContinue) {
        bubbleMoreItems.push({
          label: '继续生成', onClick: onContinue, disabled: loading,
          icon: <svg {...iconProps} width={15} height={15}><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /></svg>,
        })
      }
    }
  }
  // 常用平铺是否存在（纯图片消息等两者皆无时折叠项直接平铺，免「⋯」两步）
  const flatExists = hasText || (!isUser && !isExec && !isDelegation)
  // 操作行可见性（2026-12-12 用户拍板「功能图标只出现在最新消息里」+
  // 「AI 生成时先不要显示」）：最新消息完成态常显；历史气泡 hover 才显示；
  // AI 生成中一律不显示（内容还在变，操作无意义且占视觉）。移动端无操作行
  //（长按菜单），不受影响。纯 UI 渲染层——不参与消息内容/模型上下文。
  const [hovered, setHovered] = useState(false)
  const actionsVisible = !isStreaming && (isLast || hovered)
  const bubbleActions = showActions && !isMobile && actionsVisible ? (
    <div className="msg-actions" style={{ display: 'flex', gap: 2, justifyContent: 'flex-end', marginTop: 6, marginBottom: -4 }}>
      {hasText && !isUser && !isDelegation && (
        <Tooltip tip={readActive ? '打断朗读' : '朗读'}>
        <button onClick={() => toggleRead()} aria-label={readActive ? '打断朗读' : '朗读'}
          style={iconBtnStyle(false, readActive)}
          onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
          onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
          {readActive ? (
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
        </Tooltip>
      )}
      {hasText && (
      <Tooltip tip="复制">
      <button onClick={copyContent} aria-label="复制"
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
      </Tooltip>
      )}
      {flatExists ? (
        <>
          {!isUser && !isDelegation && (
            <>
            <Tooltip tip={liked ? '取消点赞' : '点赞'}>
            <button onClick={() => onFeedback(msg.msg_id || index, index, 'like')} disabled={loading}
              aria-label={liked ? '取消点赞' : '点赞'}
              style={iconBtnStyle(false, !!liked)}
              onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
              onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
              <svg {...iconProps} fill={liked ? 'currentColor' : 'none'}>
                <path d="M7 10v12" />
                <path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2h0a3.13 3.13 0 0 1 3 3.88Z" />
              </svg>
            </button>
            </Tooltip>
            <Tooltip tip={disliked ? '取消点踩' : '点踩（内容不会进入记忆）'}>
            <button onClick={() => onFeedback(msg.msg_id || index, index, 'dislike')} disabled={loading}
              aria-label={disliked ? '取消点踩' : '点踩'}
              style={{ ...iconBtnStyle(false, !!disliked), color: disliked ? 'var(--danger)' : undefined }}
              onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
              onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
              <svg {...iconProps} fill={disliked ? 'currentColor' : 'none'}>
                <path d="M17 14V2" />
                <path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z" />
              </svg>
            </button>
            </Tooltip>
            {/* 重新生成：只替换本条气泡（2026-10-25 起不再截断其后消息）；
                T65 二次修正（2026-12-12）：CC 窗口放开——重发上一条用户消息
                走桥接，与对话窗口同套代码 */}
            {onRegenerate && (
              <Tooltip tip="重新生成">
              <button onClick={() => onRegenerate(index)} disabled={loading}
                aria-label="重新生成"
                style={iconBtnStyle(false)}
                onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
                onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
                <svg {...iconProps}><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" /><path d="M8 16H3v5" /></svg>
              </button>
              </Tooltip>
            )}
            </>
          )}
          {/* T37-C8 折叠组入口：分享/保存图片/修改/举报/继续生成 在子面板 */}
          {bubbleMoreItems.length > 0 && (
            <Tooltip tip="更多操作">
            <button ref={moreBtnRef} onClick={() => setMoreOpen((v) => !v)}
              aria-label="更多操作"
              style={iconBtnStyle(isUser)}
              onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
              onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
              <MoreHorizontalIcon size={13} />
            </button>
            </Tooltip>
          )}
        </>
      ) : (
        // 纯图片消息等无常用平铺入口：折叠项直接平铺（免「⋯」两步）
        bubbleMoreItems.map((it) => (
          <Tooltip key={it.label} tip={it.label}>
          <button onClick={it.onClick} disabled={it.disabled}
            aria-label={it.label}
            style={iconBtnStyle(isUser)}
            onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
            onMouseLeave={(e) => e.currentTarget.style.opacity = '0.65'}>
            {it.icon}
          </button>
          </Tooltip>
        ))
      )}
      {moreOpen && bubbleMoreItems.length > 0 && (
        <BubbleMoreMenu anchorRef={moreBtnRef} items={bubbleMoreItems} onClose={() => setMoreOpen(false)} />
      )}
    </div>
  ) : null

  // 移动端长按菜单（T37-C8 收敛，双端同构）：常用平铺=朗读/复制/自由复制/
  // 点赞/点踩；其余（分享/保存图片/修改/举报/重新生成/继续生成/下载 HTML/
  // 下载图表 PNG）折叠进「⋯ 更多操作」展开组（MobileSheetMenu moreItems）。
  // 2026-11-25 用户拍板：菜单居中 + 图标 + 「自由复制」（恢复系统选词复制）；
  // 自由复制保留在常用区（核心入口不藏二级）
  const mobileMenuItems: MobileMenuItem[] = []
  const mobileMoreItems: MobileMenuItem[] = []
  if (showActions) {
    if (hasText && !isUser && !isDelegation) {
      mobileMenuItems.push({ label: readActive ? '打断朗读' : '朗读', onClick: () => toggleRead(),
        icon: <SpeakerIcon size={16} /> })
    }
    if (hasText) mobileMenuItems.push({ label: '复制', onClick: () => { void copyContent() },
      icon: <CopyIcon size={16} /> })
    if (hasText) mobileMenuItems.push(freeSelect
      ? { label: '关闭自由复制', onClick: () => setFreeSelect(false),
          icon: <CheckIcon size={16} /> }
      : { label: '自由复制', onClick: () => setFreeSelect(true),
          icon: <ClipboardIcon size={16} /> })
    if (isUser) {
      mobileMoreItems.push({ label: '修改', onClick: () => onEditStart(index), disabled: loading,
        icon: <EditIcon size={16} /> })
    } else if (!isDelegation) {
      mobileMenuItems.push({ label: liked ? '取消点赞' : '点赞', onClick: () => onFeedback(msg.msg_id || index, index, 'like'), disabled: loading })
      mobileMenuItems.push({ label: disliked ? '取消点踩' : '点踩', onClick: () => onFeedback(msg.msg_id || index, index, 'dislike'), disabled: loading })
      if (onReport) mobileMoreItems.push({ label: '举报', onClick: () => onReport(index), disabled: loading })
      // T65 二次修正（2026-12-12）：CC 窗口放开重新生成/继续生成
      if (onRegenerate) mobileMoreItems.push({ label: '重新生成', onClick: () => onRegenerate(index), disabled: loading })
      if (msg.truncated && onContinue) mobileMoreItems.push({ label: '继续生成', onClick: onContinue, disabled: loading })
    }
    // 分享（2026-11-29 单条消息公开链接）：旧消息无 msg_id 无入口；流式期间
    // 置灰（消息未落库会 404）。T65 二次修正（2026-12-12）：CC 窗口放开
    if (!isDelegation && onShareMessage && msg.msg_id) {
      mobileMoreItems.push({ label: '分享', onClick: () => onShareMessage!(msg.msg_id!),
        icon: <LinkIcon size={16} />, disabled: loading })
    }
    // 保存图片（2026-11-29）：纯图片消息此前无任何菜单——补下载入口
    if (hasImages) {
      mobileMoreItems.push({
        label: (msg.images?.length || 0) > 1 ? `保存图片（${msg.images!.length}张）` : '保存图片',
        onClick: () => { void (msg.images || []).forEach((img, i) => { void downloadImage(addToken(img), `xiaoyuan-image-${i + 1}`) }) },
        icon: <DownloadIcon size={16} />,
      })
    }
  }
  // 块级小功能（2026-11-17 用户拍板：HTML/SVG 块头部按钮手机端隐藏，下载移入长按菜单）
  // T65 二次修正（2026-12-12）：CC 窗口放开——CC 输出 HTML/SVG 同样可下载
  if (!isUser && !isDelegation && !loading && msg.content) {
    const blockSegs = splitSpecialBlocks(msg.content)
    const htmlSeg = blockSegs.find((s) => s.type === 'html')
    const svgSeg = blockSegs.find((s) => s.type === 'svg')
    if (htmlSeg) {
      mobileMoreItems.push({ label: '下载 HTML', icon: <DownloadIcon size={16} />, onClick: () => downloadBlob(
        `xiaoyuan-html-${downloadTs()}.html`,
        `<!-- 内容由 AI 生成 -->\n${injectBrandFooter(buildInlineHtmlSrcDoc(htmlSeg.value, isDark))}`,
        'text/html') })
    }
    if (svgSeg) {
      mobileMoreItems.push({ label: '下载图表 PNG', icon: <DownloadIcon size={16} />, onClick: () => {
        void svgToPngBlob(svgSeg.value).then((png) => {
          if (png) downloadBlob(`xiaoyuan-chart-${downloadTs()}.png`, png, 'image/png')
          else window.alert('PNG 转换失败：该图表引用了外部资源，请改下 SVG 格式')
        }).catch(() => {})
      } })
    }
  }
  // 常用平铺为空（纯图片消息等）：折叠项直接并入平铺，免「⋯ 更多操作」两步
  if (!mobileMenuItems.length && mobileMoreItems.length) {
    mobileMenuItems.push(...mobileMoreItems)
    mobileMoreItems.length = 0
  }

  // T33-C1（2026-12-03）：微信式头像——常规 AI/用户气泡横向行布局（头像+
  // 内容列）；exec 执行窗口/委派任务卡保持原纵向全宽（身份在窗口顶部身份卡/
  // 卡头，无需头像）。T33-C6（2026-12-03 用户验收否决桌面头像）：微信式
  // T65（2026-12-11 用户拍板）：AI 头像不再放气泡左侧——上移到气泡上方
  // 身份行（「跟现在的小元一样」）：AI 行纵向（身份行在上、气泡在下），
  // 头像本体换吉祥物图标（见 Avatars.tsx）；生成中头像带光环脉冲（生命感动效）。
  // T65 二次修正（2026-12-12 用户纠正「用户头像和名字在气泡上面」）→ 同日
  // 实机打回（2026-12-12 用户「我就发两个字怎么显示成两行」）：自己消息署名
  // 一行+气泡一行，短消息视觉两行——微信/豆包/ChatGPT 惯例自己的消息不署名
  //（身份行只留给 AI——多智能体需区分说话人）。用户行回到纯气泡靠右。
  // T65 动效：本气泡正在生成（流式或首答 loading）→ 身份行头像光环
  const thinking = !isUser && (isStreaming || (loading && isLast))
  return (
    <div className="chat-msg-row"
      onContextMenu={isMobile ? (e) => e.preventDefault() : undefined}
      onTouchStart={isMobile && (mobileMenuItems.length || mobileMoreItems.length) ? (e) => {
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
      // T65 二次修正（2026-12-12）：用户行与 AI 同构——全部纵向（身份行在上、
      // 气泡在下）；此前用户行横向微信式（头像侧置右缘）为理解偏差
      flexDirection: 'column',
      // T47 v2（2026-12-07 用户追加「太短的也不要全铺」）：列随内容自适应——
      // 短消息紧凑不铺满，长消息撑到消息列上限。★对齐必须作用在外层列：
      // 外层 alignItems 决定内列「收缩到内容宽度」后摆在左缘还是右缘——
      // 若写死 flex-start，内列恰好只有气泡宽，内层 alignItems 全是空操作
      //（T47 二次反馈 2026-12-07 用户实测「靠左靠右点了没反应」的真凶）。
      alignItems: isUser ? (bubbleAlign === 'left' ? 'flex-start' : 'flex-end') : 'flex-start',
      maxWidth: '100%',
      minWidth: 0,  // 溢出修复：防止行内 flex 链把整页撑出横向滚动
    }}>
      {menuOpen && (mobileMenuItems.length > 0 || mobileMoreItems.length > 0) && (
        <MobileSheetMenu items={mobileMenuItems} moreItems={mobileMoreItems} onClose={closeMobileMenu} />
      )}
      <div style={{
        display: 'flex',
        flexDirection: 'column',
        // 2026-12-12 宽度塌陷修复（用户实机报「5 个字显示 5 行/大小不一」）：
        // 列此前收缩到气泡 max-content，气泡 maxWidth:66.67% 百分比对该宽度
        // 循环解析——短消息按比例压扁，overflow-wrap:anywhere 又把下限压到
        // 单字 → 每字一行。width:'100%' 定宽后百分比对消息列（定宽）解析：
        // 短消息仍 fit-content 紧凑，长消息封顶 2/3
        width: '100%',
        // T47 v2：气泡按内容自适应（短消息不铺满），用户侧按位置设置（默认靠右）、AI 侧靠左
        alignItems: !isExec && isUser ? (bubbleAlign === 'left' ? 'flex-start' : 'flex-end') : 'flex-start',
        // 2026-12-12 打回去身份行：用户气泡无身份行，无需让出头像位
        maxWidth: '100%',
        minWidth: 0,
      }}>
      {/* 用户消息不署名（2026-12-12 实机打回「发两个字显示成两行」——身份行
          占一行；自己消息署名业界惯例无：微信/豆包/ChatGPT 均不署名，身份行
          只留给 AI 多智能体区分说话人） */}
      {agent && !msg.windowKind && (
        <div style={{
          fontSize: 12, fontWeight: 600, marginBottom: 4, marginLeft: 2,
          color: agent.color, display: 'flex', alignItems: 'center', gap: 8,
        }}>
          {/* T65：AI 头像上置身份行（小元=吉祥物图标，自带呼吸动画；
              生成中带光环脉冲）——移动端与桌面同构。
              2026-12-12 审查：仅最后一条消息动效（SMIL animate 实例数
              与消息数线性增长，长会话数百个动画同时跑；且不响应
              prefers-reduced-motion）——isLast 单条开动画 */}
          {!isUser && <AgentAvatar sender={msg.sender || 'orchestrator'} size={26} thinking={thinking} animate={isLast} />}
          <span style={{
            width: 6, height: 6, borderRadius: '50%', background: agent.color,
            display: 'inline-block', flexShrink: 0,
            animation: thinking ? 'thinkPulse 1.2s ease-in-out infinite' : undefined,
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
            <Tooltip tip={`切到 ${AGENT_CONFIG[delegationKind]?.label} 独立窗口查看执行过程`}>
            <button onClick={() => onSwitchWindow(delegationKind as 'claude' | 'automation', msg.windowSession)}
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
            </Tooltip>
          )}
        </div>
      )}
      {/* 用户消息不署名：无身份行（2026-12-12 实机打回，见上方身份行注释） */}

      <div ref={bubbleRef} className={'chat-msg-bubble' + (isLast ? ' bubble-in' : '')}
        onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
        style={{
        position: 'relative',
        padding: '10px 16px',
        // 自由复制（2026-11-25 用户诉求）：长按菜单开启后本气泡文字可选中。
        // 2026-11-28 修复「不能用」：-webkit-touch-callout 必须同时放开——
        // 微信/X5 的原生选词由 touch-callout 控制，只改 user-select 无效
        userSelect: freeSelect ? 'text' : undefined,
        WebkitUserSelect: freeSelect ? 'text' : undefined,
        WebkitTouchCallout: freeSelect ? 'default' : undefined,
        borderRadius: isDelegation ? 12 : isExec ? 8 : (isUser ? '18px 18px 4px 18px' : '4px 14px 14px 14px'),
        // T47（2026-12-07 用户报「气泡横向没有占满，用户的更窄到没边」+
        // 追加「太短的也不要全铺」）：65% 人工上限废除——短消息依旧紧凑、
        // 长消息自然撑到消息列上限；exec/委派本就不变。
        // T65（2026-12-11 用户拍板「两个气泡有差异」）：AI 最大铺满消息列、
        // 用户最大三分之二（ChatGPT 78% 与微信 60% 之间的业界口径）
        maxWidth: isUser && !isExec && !isDelegation ? '66.67%' : '100%',
        minWidth: 0,  // 2026-10-26 溢出修复：flex 项默认 min-width:auto 会被
                      // 超长内容撑开——min-width:0 让气泡严守上限
        // 委派任务卡（多窗口 P3，2026-11-13）：主对话不出现 CC/自动化 聊天气泡——
        // 以带边框的卡片呈现（身份+状态+执行摘要+去执行窗口），区别于对话气泡
        // 执行窗口（P2）：扁平块全宽灰底（Linear 式左色条），无气泡圆角/阴影
        // T37-C6（2026-12-04）：AI 常规气泡改走 --bubble-ai-bg（slate-200 加深一档
        // 独立变量，深浅两套）——页面底对比更清晰；exec/委派/用户气泡不变
        background: isDelegation ? 'var(--bg-input)' : isExec ? 'var(--bg-secondary)' : isUser ? 'var(--accent)' : 'var(--bubble-ai-bg)',
        color: (isExec || isDelegation) ? 'var(--text-primary)' : isUser ? '#fff' : 'var(--text-primary)',
        // T33-C1：AI 常规气泡加 1px 边框强化边界（底色与页面底对比弱）；
        // 左 3px 身份色条由 borderLeft 叠加覆盖。T33-C6：边框/色条只保留
        // 移动端（桌面靠底色+圆角定边界，回归通用 AI 聊天形态）；exec 执行
        // 窗口的 Linear 式左色条桌面移动端都保留（窗口设计不动）
        border: isDelegation || (isMobile && !isUser && !isExec) ? '1px solid var(--border)' : undefined,
        borderLeft: agent && (isExec || isMobile) ? `3px solid ${agent.color}`
          : isExec && isUser ? '3px solid var(--accent)' : undefined,
        boxShadow: isExec ? 'none' : (isUser
          ? '0 1px 3px rgba(88,157,246,0.2)'
          : '0 1px 2px var(--shadow-sm)'),
        // 2026-12-12 修复 AI 回复松散：气泡容器禁设 pre-wrap——ReactMarkdown 块间
        // 的 \n 文本节点在 pre-wrap 下渲染成 23px 空行盒（块距从 8px 膨胀到 31px）；
        // 白色空格折叠后块间距回到 p 的 margin 控制。用户纯文本换行由内容 span 保
        // pre-wrap（见 isUser 分支）；错误文案同理（msg.error 处）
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
                  onChange={(e) => { setDraft(e.target.value); setConfirmArmed(false) }}
                  style={{ width: '100%', boxSizing: 'border-box', background: 'var(--bg-primary)',
                    color: 'var(--text-primary)', border: '1px solid var(--border)', borderRadius: 8,
                    fontSize: 14, padding: '8px 10px', fontFamily: 'inherit', resize: 'vertical',
                    display: 'block', outline: 'none' }} />
                <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', marginTop: 8, alignItems: 'center' }}>
                  <Tooltip tip="取消">
                  <button onClick={onEditCancel} aria-label="取消"
                    style={{ ...iconBtnStyle(true), opacity: 0.9, background: 'rgba(255,255,255,0.15)' }}
                    onMouseEnter={(e) => e.currentTarget.style.opacity = '1'}
                    onMouseLeave={(e) => e.currentTarget.style.opacity = '0.9'}>
                    <svg {...iconProps}><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
                  </button>
                  </Tooltip>
                  <Tooltip tip={confirmArmed ? `再点一次：清空其后 ${afterCount} 条并重新生成` : '保存'}>
                  {/* 两步确认（2026-12-12）：替换 window.confirm——微信内置浏览器
                       confirm 经常不弹/静默取消，手机端保存「没反应」；有截断
                       （其后还有消息）时第一点只武装确认态，再点才真保存 */}
                  <button onClick={() => {
                      if (afterCount > 0 && !confirmArmed) { setConfirmArmed(true); return }
                      onEditConfirm(index, draft)
                    }} disabled={!draft.trim()}
                    aria-label="保存"
                    style={{ ...iconBtnStyle(true), background: '#fff',
                      color: confirmArmed ? 'var(--danger)' : 'var(--accent)',
                      fontWeight: confirmArmed ? 600 : 400,
                      opacity: draft.trim() ? 0.95 : 0.5 }}>
                    {confirmArmed ? (
                      <svg {...iconProps}><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
                    ) : (
                      <svg {...iconProps}><polyline points="20 6 9 17 4 12" /></svg>
                    )}
                  </button>
                  </Tooltip>
                  {confirmArmed && (
                    <span style={{ fontSize: 11, color: 'var(--danger)', marginRight: 2 }}>
                      将清空其后 {afterCount} 条
                    </span>
                  )}
                </div>
              </div>
            ) : (
              <span style={{ whiteSpace: 'pre-wrap' }}>{msg.content}</span>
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
      {selectionCopyChip}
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
                      {/* T65 动效：思考中 + 三点跳动（thinkPulse 见 index.css） */}
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', fontStyle: 'italic', marginBottom: 4, display: 'flex', alignItems: 'center' }}>
                        思考中
                        {[0, 1, 2].map((i) => (
                          <span key={i} className="think-dot" style={{ animationDelay: `${i * 0.15}s` }} />
                        ))}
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
                    ? `${(msg.reasoning || msg.finalReasoning) ? `思考${msg.reasoningTime ? ` (${msg.reasoningTime}s)` : ''} · ` : ''}${msg.toolCalls.length} 次工具调用${toolTotalText ? ` · 总用时 ${toolTotalText}` : ''}`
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
            {!contentSegs ? (
              <MarkdownContent content={cleanContent} onImageExpand={setExpandedImage}
                citeMode={hasWebSources} />
            ) : (
              contentSegs.main.map((seg, si) => renderSeg(seg, si))
            )}
            {/* 流式打字光标（通用 AI 对话方案，2026-10-25）：生成中文本末尾闪烁 */}
            {loading && isLast && !!msg.content && !msg.error && (
              <span className="stream-cursor" aria-hidden="true" />
            )}
            {/* T36（2026-12-04）本机终端 Agent 提问卡：CC 约定输出【提问】行
                已从正文剥离，问题卡紧跟回答展示；回复走普通消息通道续聊 */}
            {!isUser && !isDelegation && (msg.questions?.length || 0) > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {(msg.questions || []).map((q, qi) => (
                  <QuestionCard key={qi} question={q} />
                ))}
              </div>
            )}
            {/* T36（2026-12-04）CC 任务清单卡：TodoWrite 每轮整组替换，只读
                观测（勾选/进行中由 CC 自己推进）。2026-12-04 修复：原 !isExec
                门挡住 CC 独立窗口（exec 形态）——todos 只由 CC 发出，窗口本身
                恰恰是清单的主战场；与提问卡同门槛（automation 不发 todo 无影响） */}
            {!isUser && !isDelegation && (msg.todos?.length || 0) > 0 && (
              <TodoListCard todos={msg.todos || []} />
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
                <span style={{ flex: 1, wordBreak: 'break-word', whiteSpace: 'pre-wrap' }}>{msg.error}</span>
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
                  title="点击复制此链接（可直接浏览器打开）" aria-label="复制页面链接"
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
            {freeSelectChip}
            {selectionCopyChip}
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
      {/* 气泡外底部块区（2026-12-12 用户拍板「是气泡外的底部」+「先横向排，
          满了再纵向」）：长代码/图表块（>15 行）的缩略图/迷你条挂在气泡下方，
          横向排满换行（flexWrap）；正文照常在气泡内从上到下 */}
      {contentSegs && contentSegs.tail.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 6 }}>
          {contentSegs.tail.map((seg, si) => renderSeg(seg, si))}
        </div>
      )}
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
    </div>
  )
}
)

export default MessageBubble
