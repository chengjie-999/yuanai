import { Fragment, useRef, useEffect, useState } from 'react'
import type { ChatMessage } from '../../types'
import type { SessionInfo } from './helpers'
import { timeDividerLabel } from './helpers'
import { SUGGESTIONS, ENT_SUGGESTIONS, AGENT_CONFIG } from '../../config/agents'
import { ArrowDownIcon, SparklesIcon } from '../icons'
import Mascot from '../Mascot'
import MessageBubble from './MessageBubble'
import InputArea from './InputArea'
import type { HoldToTalkBridge } from './useHoldToTalk'
import ApprovalCard from './ApprovalCard'

export default function ChatView({ messages, loading, setExpandedImage, agentKind, input, setInput, handleSend, images, setImages, currentSid, sessions, dmTarget, ccActivity, claudeOnline, autoRead, autoReadTick, pendingApproval, handleDecision, likes, editingIndex, setEditingIndex, onEditMessage, onFeedback, onReport, onRegenerate, onContinue, onStartVoiceCall, voiceBridge, entMode, toggleEntMode, onStop, notice, onSuggest, sendTick, onOpenPanel, onSwitchWindow, onShareMessage, onShareCodeBlock, noteHint, onNoteHintClick }: {
  messages: ChatMessage[]; loading: boolean
  agentKind: 'chat' | 'claude' | 'automation' | 'feedback'
  // 多窗口 #16：sid 可选——任务卡「去执行窗口」精确定位到执行会话
  onSwitchWindow: (kind: 'chat' | 'claude' | 'automation' | 'feedback', sid?: string) => void
  setExpandedImage: (v: string | null) => void
  input: string; setInput: (v: string | ((p: string) => string)) => void; handleSend: (textOverride?: string) => void
  images: string[]; setImages: (v: string[] | ((p: string[]) => string[])) => void
  currentSid: string
  sessions: SessionInfo[]
  dmTarget: string
  ccActivity: { online: boolean; agent_name: string; latest: { message: string; detail: string; ts?: number; time: string } | null; age_s?: number } | null
  claudeOnline: boolean
  autoRead: boolean; autoReadTick: number
  pendingApproval: { decision_id: string; tool_name: string; command: string; claude: boolean } | null
  handleDecision: (approve: boolean) => void
  likes: Record<string, { liked: boolean; disliked: boolean }>
  editingIndex: number | null
  setEditingIndex: (v: number | null) => void
  onEditMessage: (index: number, content: string) => void
  onFeedback: (msgId: string | number, index: number, kind: 'like' | 'dislike') => void
  onReport: (index: number) => void
  onRegenerate: (index: number) => void
  onContinue: () => void
  onStartVoiceCall: () => void
  voiceBridge?: HoldToTalkBridge
  entMode: boolean
  toggleEntMode: () => void
  onStop: () => void
  notice: string
  onSuggest: (text: string) => void
  sendTick: number
  onOpenPanel: (link: string) => void
  // 单条消息分享（2026-11-29）：透传 MessageBubble（公开链接，同会话分享架构）
  onShareMessage?: (msgId: string) => void
  // 代码块粒度分享（2026-11-29）：只分享该代码块本身
  onShareCodeBlock?: (msgId: string, fenceIndex: number) => void
  // T59-C2（2026-12-10 拍板 D2）：候选笔记气泡下轻提示——本会话 pending 候选
  // 数 >0 时最后一条气泡正下方小字条「要不要存成笔记？」
  noteHint: number
  onNoteHintClick: () => void
}) {
  const chatEndRef = useRef<HTMLDivElement>(null)
  const lastSidRef = useRef(currentSid)
  const lastSendTickRef = useRef(sendTick)
  // 是否贴底（滚动监听实时维护）：贴底才跟随最新消息；上滑阅读时暂停跟随
  const nearBottomRef = useRef(true)
  // T33-C3（2026-12-03）：滚动策略改「贴底跟随 + 用户主动上滑 >40px 才冻结」
  //（旧「钉顶冻结」：最后一条消息顶部滚出视口即钉住——尾部屏外聚成大段，
  // 正是「AI 一大段输出」观感的一半来源）。upAccRef 累计用户上滑距离
  // （scrollTop 减小=上滑；程序化跟随只会增大 scrollTop，不会误判）；
  // 滚回贴底区（120px 阈值）自动恢复跟随。
  const upAccRef = useRef(0)
  const lastScrollTopRef = useRef(0)
  // 40ms tick 限频：跟随滚动用 rAF 合帧（揭示 25-50 字/秒，逐块滚动抖动）
  const scrollRafRef = useRef<number | null>(null)
  const lastScrollAtRef = useRef(0)
  const [showJump, setShowJump] = useState(false)
  // 会话是否「没内容」（2026-10-31 用户拍板：新对话与其他空情况统一显示吉祥物）
  const isEmpty = !messages.some((m) =>
    (m.content && m.content.trim()) || m.error || m.images?.length || m.toolCalls?.length)

  const jumpToBottom = () => {
    const container = chatEndRef.current?.closest('.chat-main') as HTMLElement | null
    if (!container) return
    container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' })
    nearBottomRef.current = true
    upAccRef.current = 0
    setShowJump(false)
  }

  useEffect(() => {
    const container = chatEndRef.current?.closest('.chat-main') as HTMLElement | null
    if (!container) return
    const onScroll = () => {
      const st = container.scrollTop
      const near = container.scrollHeight - st - container.clientHeight < 120
      if (st < lastScrollTopRef.current) {
        // 向上滚动（远离底部）：累计用户上滑距离——程序化跟随只会向下，
        // 键盘/滚动条/触屏上滑都能被覆盖
        upAccRef.current += lastScrollTopRef.current - st
      } else {
        // 向下（回到底部方向）：清上滑累计（不到 40px 的试探不冻结）
        upAccRef.current = 0
      }
      lastScrollTopRef.current = st
      if (near) {
        // 回到贴底区（120px 阈值）：恢复跟随
        if (!nearBottomRef.current) setShowJump(false)
        nearBottomRef.current = true
        upAccRef.current = 0
      } else if (upAccRef.current > 40) {
        // 用户主动上滑 >40px 才冻结（贴底阈值外的自然冻结）
        nearBottomRef.current = false
      }
      setShowJump(!nearBottomRef.current)
    }
    container.addEventListener('scroll', onScroll, { passive: true })
    onScroll()
    return () => {
      container.removeEventListener('scroll', onScroll)
      if (scrollRafRef.current != null) cancelAnimationFrame(scrollRafRef.current)
    }
  }, [])

  useEffect(() => {
    // 进入/切换会话（含登录落主对话）、发送/修改重发：无条件直达最新消息并
    // 恢复跟随——用户习惯，不看当前位置判定（刚进入时 scrollTop=0 会被误判）
    const sessionChanged = lastSidRef.current !== currentSid
    lastSidRef.current = currentSid
    const justSent = lastSendTickRef.current !== sendTick
    lastSendTickRef.current = sendTick
    const el = chatEndRef.current
    if (!el) return
    const container = el.closest('.chat-main') as HTMLElement | null
    if (!container) { el.scrollIntoView({ behavior: 'auto' }); return }
    if (sessionChanged || justSent) {
      if (scrollRafRef.current != null) { cancelAnimationFrame(scrollRafRef.current); scrollRafRef.current = null }
      container.scrollTop = container.scrollHeight
      lastScrollTopRef.current = container.scrollTop
      nearBottomRef.current = true
      upAccRef.current = 0
      setShowJump(false)
      return
    }
    // T33-C3 贴底跟随：贴底才跟随，直接设 scrollTop（无平滑动画）防逐块抖动；
    // 用户主动上滑 >40px 冻结，滚回贴底区自动恢复，点「回到底部」按钮即时恢复。
    if (!nearBottomRef.current) return
    const now = performance.now()
    if (now - lastScrollAtRef.current < 40) {
      // 40ms 限频窗口内：合帧到下一个 rAF 一次性滚到最新
      if (scrollRafRef.current == null) {
        scrollRafRef.current = requestAnimationFrame(() => {
          scrollRafRef.current = null
          container.scrollTop = container.scrollHeight
          lastScrollTopRef.current = container.scrollTop
        })
      }
      return
    }
    lastScrollAtRef.current = now
    container.scrollTop = container.scrollHeight
    lastScrollTopRef.current = container.scrollTop
  }, [messages, pendingApproval, loading, currentSid, sendTick])

  return (
    <>
      <div className="chat-main" style={{
        flex: 1, overflowY: 'auto', overflowX: 'hidden',  // 溢出修复：整页不再横向滚动
        padding: '32px 16px 16px',
        display: 'flex', flexDirection: 'column', alignItems: 'center',
        background: 'var(--bg-primary)',
      }}>
        <div style={{ maxWidth: 720, width: '100%' }}>
          {/* P1-3（2026-11-09）：CC 私聊窗桥接状态徽标——在线=棕「Claude Code 本机」/
              离线=灰「Claude Code · 云端模式」（T57 2026-12-09 改文案：云端才是核心，
              不再用「离线/兜底」贬义标注），让用户一眼知道对面是不是本机 CC */}
          {dmTarget === 'claude' && (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, marginBottom: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'center', gap: 6, flexWrap: 'wrap' }}>
                <span style={{
                  fontSize: 12, padding: '4px 12px', borderRadius: 999,
                  background: claudeOnline
                    ? `color-mix(in srgb, ${AGENT_CONFIG.claude.color} 12%, transparent)`
                    : 'var(--bg-tertiary)',
                  color: claudeOnline ? AGENT_CONFIG.claude.color : 'var(--text-muted)',
                  border: `1px solid ${claudeOnline
                    ? `color-mix(in srgb, ${AGENT_CONFIG.claude.color} 35%, transparent)`
                    : 'var(--border-light)'}`,
                }}>
                  {claudeOnline ? 'Claude Code 本机' : 'Claude Code · 云端模式'}
                </span>
                {/* P3-5 执行观测面：电脑执行状态 + 最近活动（/chat/cc-activity 15s 轮询） */}
                {claudeOnline && ccActivity?.latest?.message && (
                  <span style={{
                    fontSize: 12, padding: '4px 12px', borderRadius: 999,
                    background: 'var(--bg-tertiary)', color: 'var(--text-secondary)',
                    border: '1px solid var(--border-light)',
                  }}>
                    {ccActivity.latest.message}
                    {ccActivity.age_s != null ? ` · ${Math.floor(ccActivity.age_s / 60)} 分钟前` : ''}
                  </span>
                )}
              </div>
              {/* CC 长时间无活动主动提示（愿景：手机看电脑在干什么——卡死无感知的根治） */}
              {claudeOnline && ccActivity?.age_s != null && ccActivity.age_s > 300
                && /工具调用|思考中|等待审批|出错/.test(ccActivity.latest?.message || '') && (
                <div style={{ fontSize: 12, color: 'var(--warning)' }}>
                  电脑上 Claude Code 已 {Math.floor(ccActivity.age_s / 60)} 分钟无活动，可能已无响应——可停止生成后重试
                </div>
              )}
            </div>
          )}
          {messages.map((msg, i) => {
            const divider = timeDividerLabel(i > 0 ? messages[i - 1] : undefined, msg)
            return (
            <Fragment key={msg.msg_id != null ? String(msg.msg_id) : `${currentSid}-${i}`}>
              {/* T66-2（2026-12-11）：key 从下标改 msg_id——身份稳定，消息
                  插入/删除/编辑时其他气泡不重挂载（下标 key 会让 React 全量
                  重建）；无 id 的旧消息回落下标 key */}
              {divider && (
                <div style={{
                  textAlign: 'center', fontSize: 11, color: 'var(--text-muted)',
                  margin: '10px 0 2px', userSelect: 'none',
                }}>{divider}</div>
              )}
              <MessageBubble msg={msg} index={i} isLast={i === messages.length - 1}
              afterCount={messages.length - 1 - i}
              loading={loading}
              variant={(agentKind === 'claude' || agentKind === 'automation') ? 'exec' : 'chat'}
              liked={!!likes[(msg.msg_id as string) || String(i)]?.liked} disliked={!!likes[(msg.msg_id as string) || String(i)]?.disliked} editing={editingIndex === i}
              autoRead={autoRead} autoReadTick={autoReadTick}
              setExpandedImage={setExpandedImage}
              onEditStart={setEditingIndex}
              onEditConfirm={onEditMessage}
              onEditCancel={() => setEditingIndex(null)}
              onFeedback={onFeedback}
              onReport={onReport}
              onRegenerate={onRegenerate}
              onFollowup={onSuggest}
              onContinue={onContinue}
              onOpenPanel={onOpenPanel}
              onSwitchWindow={onSwitchWindow}
              ccActivity={ccActivity}
              onShareMessage={onShareMessage}
              onShareCodeBlock={onShareCodeBlock} />
            </Fragment>
            )
          })}
          {/* T59-C2（2026-12-10 拍板 D2）：候选笔记气泡下轻提示——最后一条气泡正下方
              小字条「要不要存成笔记？」，非侵入（业界 Kimi 无弹窗口径）；点击进候选区确认 */}
          {noteHint > 0 && !isEmpty && (
            <div style={{ display: 'flex', justifyContent: 'flex-start', margin: '10px 0 2px' }}>
              <button onClick={onNoteHintClick} className="yuan-tip"
                data-tip="AI 已生成候选笔记，点击查看并确认" aria-label="查看候选笔记"
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6,
                  padding: '5px 12px', borderRadius: 999, cursor: 'pointer',
                  background: 'var(--bg-secondary)', border: '1px solid var(--border-light)',
                  fontSize: 12, color: 'var(--text-secondary)',
                }}>
                <SparklesIcon size={13} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                <span>要不要存成笔记？</span>
                <span style={{ color: 'var(--accent)' }}>已备好 {noteHint} 条候选</span>
              </button>
            </div>
          )}
          {/* 空对话推荐问题（豆包式：欢迎页已退场，登录直接落主对话，此处承接快捷入口）；
              E5：娱乐模式换娱乐话题卡。
              2026-10-31 用户拍板：新对话及其他所有没内容的情况（降级后空对话/
              出错后/停止后空泡）都显示吉祥物 + 推荐问题 */}
          {isEmpty && !loading && (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: '100%', marginTop: 6 }}>
              {/* 空对话吉祥物：只显示主页 logo 形象，不加问候语（2026-10-31 用户拍板）；
                  执行窗口（多窗口 P2）：换成任务下达引导，不显示聊天推荐 */}
              <Mascot size={72} />
              <div style={{ height: 12 }} />
              {(agentKind === 'claude' || agentKind === 'automation') && (
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.8 }}>
                  向 {AGENT_CONFIG[agentKind].label} 下达任务，执行过程与结果在本窗口按时间线展示<br />
                  （本窗口消息不进入主对话与长期记忆）
                </div>
              )}
              {/* T26（2026-11-23）：CC 窗口「工作台」入口——看本机智能体文件/代码监控/成品 */}
              {agentKind === 'claude' && (
                <button onClick={() => onOpenPanel('/chat/agent/workspace')}
                  style={{ marginTop: 10, padding: '6px 18px', borderRadius: 999, border: '1px solid var(--border)',
                           background: 'var(--bg-input)', color: 'var(--text-primary)', cursor: 'pointer',
                           fontSize: 12.5, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
                  <svg width={13} height={13} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
                  </svg>
                  打开工作台
                </button>
              )}
            </div>
          )}
          {isEmpty && !loading && (agentKind === 'chat' || agentKind === 'feedback') && (
            <div className="chat-suggest-row" style={{
              display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4,
            }}>
              {(entMode ? ENT_SUGGESTIONS : SUGGESTIONS).slice(0, 5).map((s) => (
                <button key={s.text} onClick={() => onSuggest(s.text)}
                  style={{
                    padding: '5px 10px', borderRadius: 999, border: '1px solid var(--border)',
                    background: 'var(--bg-input)', cursor: 'pointer', fontSize: 12, color: 'var(--text-secondary)',
                    transition: 'all 0.15s', whiteSpace: 'nowrap',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--accent)'; e.currentTarget.style.color = 'var(--accent)' }}
                  onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-secondary)' }}
                >{s.text}</button>
              ))}
            </div>
          )}
          <div ref={chatEndRef} />
          {pendingApproval && (
            <div style={{ display: 'flex', justifyContent: 'flex-start', maxWidth: 720, width: '100%' }}>
              <ApprovalCard
                decisionId={pendingApproval.decision_id}
                toolName={pendingApproval.tool_name}
                command={pendingApproval.command}
                onDecision={handleDecision}
              />
            </div>
          )}
        </div>

        {/* 回到底部：上滑阅读时浮出（sticky 钉在可视区底部），点击滚回最新并恢复跟随 */}
        <button
          className="yuan-jump-bottom yuan-tip"
          onClick={jumpToBottom}
          aria-label="回到底部"
          data-tip="回到底部"
          style={{
            position: 'sticky', bottom: 16, alignSelf: 'center', marginTop: -44,
            width: 36, height: 36, borderRadius: '50%', zIndex: 5,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: 'var(--bg-input)', border: '1px solid var(--border)',
            boxShadow: '0 2px 12px rgba(0, 0, 0, 0.14)', cursor: 'pointer',
            color: 'var(--text-secondary)',
            opacity: showJump ? 1 : 0,
            transform: showJump ? 'translateY(0)' : 'translateY(8px)',
            pointerEvents: showJump ? 'auto' : 'none',
            transition: 'opacity 0.2s, transform 0.2s',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--accent)'; e.currentTarget.style.borderColor = 'var(--accent)' }}
          onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-secondary)'; e.currentTarget.style.borderColor = 'var(--border)' }}
        >
          <ArrowDownIcon size={18} />
        </button>
      </div>

      <InputArea input={input} setInput={setInput} loading={loading}
        handleSend={handleSend} images={images} setImages={setImages}
        currentSid={currentSid}
        sessions={sessions} messages={messages}
        agentKind={agentKind}
        onStartVoiceCall={onStartVoiceCall}
        voiceBridge={voiceBridge}
        entMode={entMode} toggleEntMode={toggleEntMode}
        onStop={onStop} notice={notice} />
    </>
  )
}
