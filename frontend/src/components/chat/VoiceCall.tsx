import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useIsMobile } from '../../hooks/useIsMobile'
import { useHoldToTalk, type HoldToTalkBridge } from './useHoldToTalk'

/* ============================================================
   语音聊天卡（2026-11-14 半双工重写，DeepSeek 替代火山 RTC）
   用户拍板「语音通话基本残废，直接用 deepseek」：
   按住说话录音 → 松开 → DeepSeek ASR 转文字 → 落库+发送 →
   AI 回答流式 → 自动朗读（DeepSeek TTS 链路）。
   砍掉：RTC SDK/波形/计时/机器人状态协议。
   2026-12-12 #36：录音/ASR/发送全链合并进 useHoldToTalk
   （审查重复代码 top1）——本组件只剩通话卡外壳（zones:false
   无滑动档位，按住即说恒发送）。
   ============================================================ */

type RecState = 'idle' | 'recording' | 'recognizing'

export default function VoiceCall({ onClose, ensureSession, onTranscript, onSendText }: {
  onClose: () => void
  ensureSession: () => Promise<string>
  onTranscript: (role: 'user' | 'assistant', content: string) => Promise<string | null>
  onSendText: (text: string, msgId: string) => void
}) {
  const bridge: HoldToTalkBridge = { ensureSession, onTranscript, onSendText }
  const hold = useHoldToTalk(bridge, () => {}, undefined, {
    zones: false,               // 通话卡无滑动档位：按住即说、松开即发
    recordingHint: '正在录音，松开结束…',
  })
  const state: RecState = hold.phase
  // 展示文案：录音/识别中走 hook 状态；idle 显示上次终态（发送成功换完整提示）
  const statusText = hold.phase === 'idle'
    ? (hold.statusText === '已发送' ? '已发送，等待回答…（可按住继续说）'
      : (hold.statusText || '按住说话，松开发送'))
    : hold.statusText

  // 打开时锁定背景滚动：移动端 WebView 背景滚动会带动视觉视口变化，是 fixed
  // 弹层「偏移/跳动」的常见诱因之一
  useEffect(() => {
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = prev }
  }, [])
  // 底部 sheet 下滑关闭（仅移动端）：记录按下起点，上滑收起。
  // 录音/识别中不下滑关闭（按住说话的手指下移会误关卡片；hook 卸载兜底停录音）
  const touchStartYRef = useRef<number | null>(null)

  // Portal 挂 body（2026-11-16 用户实测「手机语音页面是偏的」）：安卓微信
  // X5 内核/部分 WebView 的 fixed 定位相对滚动容器偏移——脱离组件树后全屏居中。
  // 2026-11-16 二次加固（用户反馈仍偏移）：
  // - 显式 top/left/right/bottom 替代 inset 简写（老内核不支持简写则整个定位失效）
  // - 去掉 overlay 的 env() 安全区 padding（支持 env 的设备上上下不等值会把卡片
  //   挤出真实中心——iPhone 上偏下的偏移源）；居中卡片本身不贴边，无需安全区
  // - maxHeight 用 100vh 兜底（X5 不支持 dvh 时整条声明失效、小屏卡片不滚动）
  // T14 P0-5（D1 拍板）：移动端改底部 sheet（贴拇指、不遮挡聊天、点遮罩/下滑
  // 关闭）；桌面端保持居中卡片
  const isMobile = useIsMobile()
  return createPortal(
    <div onClick={isMobile ? onClose : undefined} style={{
      position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9500,
      display: 'flex', alignItems: isMobile ? 'flex-end' : 'center',
      justifyContent: 'center',
      background: 'var(--overlay)',
    }}>
      <div onClick={(e) => e.stopPropagation()}
        onTouchStart={isMobile ? (e) => { touchStartYRef.current = e.touches[0].clientY } : undefined}
        onTouchEnd={isMobile ? (e) => {
          const dy = (e.changedTouches[0].clientY - (touchStartYRef.current ?? e.changedTouches[0].clientY))
          touchStartYRef.current = null
          // 录音/识别中不下滑关闭（按住说话的手指下移会误关卡片丢录音；松手后由
          // hook 卸载兜底停录音）
          if (dy > 80 && hold.phase === 'idle') onClose()
        } : undefined}
        className={isMobile ? 'voice-sheet' : undefined}
        style={{
        boxSizing: 'border-box',
        width: isMobile ? '100%' : 'min(360px, 92vw)',
        borderRadius: isMobile ? '16px 16px 0 0' : 16,
        padding: isMobile ? '20px 24px calc(20px + var(--safe-bottom, 0px))' : '20px 24px',
        maxHeight: isMobile ? '72vh' : 'calc(100vh - 80px)',
        overflowY: 'auto',
        background: 'var(--bg-primary)', border: '1px solid var(--border)',
        borderBottom: isMobile ? 'none' : '1px solid var(--border)',
        boxShadow: '0 12px 40px var(--shadow-md)', display: 'flex',
        flexDirection: 'column', alignItems: 'center', gap: 12,
      }}>
        <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>语音聊天</div>
        <div style={{ fontSize: 12, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.7 }}>
          按住说话，松开发送——你的话会转成文字发给小元，回答自动语音朗读
        </div>

        {/* 按住说话大按钮 */}
        <button
          onPointerDown={hold.startRecording}
          onPointerUp={hold.stopRecording}
          onPointerCancel={hold.stopRecording}
          onPointerLeave={hold.stopRecording}
          aria-label="按住说话"
          style={{
            width: 96, height: 96, borderRadius: '50%', border: 'none', cursor: 'pointer',
            background: state === 'recording'
              ? 'var(--danger)'
              : state === 'recognizing' ? 'var(--bg-tertiary)' : 'var(--accent)',
            color: state === 'recognizing' ? 'var(--text-muted)' : '#fff',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            transition: 'transform 0.12s', touchAction: 'none', userSelect: 'none',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.transform = 'scale(1.05)' }}
          onMouseLeave={(e) => { e.currentTarget.style.transform = 'scale(1)' }}
        >
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
            <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
            <line x1="12" x2="12" y1="19" y2="22" />
          </svg>
        </button>

        <div style={{ fontSize: 13, color: state === 'recording' ? 'var(--danger)' : 'var(--text-secondary)' }}>
          {statusText}
        </div>

        {hold.lastText && (
          <div style={{
            fontSize: 12.5, color: 'var(--text-primary)', background: 'var(--bg-secondary)',
            borderRadius: 8, padding: '6px 10px', maxWidth: '100%', wordBreak: 'break-word',
            maxHeight: 72, overflowY: 'auto',
          }}>{hold.lastText}</div>
        )}

        <button onClick={onClose} aria-label="关闭语音聊天"
          className="yuan-tip" data-tip="关闭"
          style={{
            background: 'none', border: '1px solid var(--border)', cursor: 'pointer',
            color: 'var(--text-secondary)', fontSize: 12.5, borderRadius: 8, padding: '5px 18px',
          }}>
          关闭
        </button>
      </div>
    </div>,
    document.body,
  )
}
