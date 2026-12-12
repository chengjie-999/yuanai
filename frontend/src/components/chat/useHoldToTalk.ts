import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { voiceAsr } from '../../api'
import { encodeWav16k } from './voiceUtils'

/* 微信式按住说话（T33-C2，2026-12-03 用户拍板「上滑两档」；2026-12-12 #36
   重做为用户原始规格「点一下=键盘输入、长按=语音输入、侧滑可编辑」的唯一
   录音/ASR/发送实现——VoiceCall 弹卡与输入区按住条共用本 hook（审查重复
   代码 top1 合并））：
   按住说话 → 原地松手=识别后直接发送；上滑一点（60-120px）=转文字进输入框
   可编辑；滑到顶（>120px）=取消；<minDurationMs 或 ASR 空文本=取消不发送。
   zones:false = 无滑动档位（通话卡形态：按住即说恒发送）。 */

export type HoldSlideZone = 'send' | 'transcribe' | 'cancel'
export type HoldTalkPhase = 'idle' | 'recording' | 'recognizing'

export interface HoldToTalkBridge {
  ensureSession: () => Promise<string>
  onTranscript: (role: 'user' | 'assistant', content: string) => Promise<string | null>
  onSendText: (text: string, msgId: string) => void
}

export interface HoldToTalkOptions {
  /** 滑动档位开关，默认 true；false=无转文字/取消档，恒发送（通话卡形态） */
  zones?: boolean
  /** 最短有效录音时长（只算真实录到的音频），默认 1000ms */
  minDurationMs?: number
  /** 录音中提示文案（浮层/卡片展示），默认微信式三档提示 */
  recordingHint?: string
}

export function useHoldToTalk(bridge: HoldToTalkBridge, onTranscribeToInput: (text: string) => void, onIdleStatus?: (text: string) => void, options?: HoldToTalkOptions) {
  const { zones = true, minDurationMs = 1000, recordingHint = '松开发送 · 上滑转文字 · 滑到顶取消' } = options || {}
  const [phase, setPhase] = useState<HoldTalkPhase>('idle')
  const [lastText, setLastText] = useState('')
  const [slideZone, setSlideZone] = useState<HoldSlideZone>('send')
  const [statusText, setStatusText] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const recordingRef = useRef(false)
  const startYRef = useRef(0)
  // 按下时刻（浮层计时从按下一刻起算——麦克风就绪前就有反馈）
  const startTimeRef = useRef(0)
  // 真实录音起点（时长阈值只算真正录到的音频——getUserMedia 慢时
  // 用户说完了才开录，按按下时刻算会把短句误判「太短」静默丢弃）
  const recStartRef = useRef(0)
  // 按下意图：松手早于麦克风就绪（getUserMedia 首次授权可数秒）时，
  // recordingRef 还是 false，stopRecording 空转 → 授权回来后孤儿录音
  // 永不停、麦克风常亮、重按全被守卫挡。intent 翻 false 即作废本次
  const pressIntentRef = useRef(false)
  // onstop 回调闭包读到的 state 是录音开始时的值——档位必须走 ref 同步
  const slideZoneRef = useRef<HoldSlideZone>('send')
  const elapsedTimerRef = useRef<number | null>(null)

  // 终态统一出口：overlay 只在非 idle 渲染——所有结束文案（已发送/已取消/
  // 太短/没录到/识别失败/权限拒绝）必须经 onIdleStatus 外抛给输入区提示条，
  // 否则失败完全不可感知（纪律 #9）
  const finish = useCallback((status: string) => {
    if (elapsedTimerRef.current) { window.clearInterval(elapsedTimerRef.current); elapsedTimerRef.current = null }
    setElapsed(0)
    setPhase('idle')
    setStatusText(status)
    onIdleStatus?.(status)
  }, [onIdleStatus])

  const startRecording = useCallback(async (e: ReactPointerEvent<HTMLElement>) => {
    // 守卫：识别中/录音中不可重按——重按会重置 chunksRef，两段录音数据串扰
    if (recordingRef.current || phase !== 'idle') return
    pressIntentRef.current = true
    // 指针捕获：按住期间事件全部路由到按钮——上滑出按钮不丢 pointerup/move。
    // 长按定时器触发时 React 合成事件的 currentTarget 已置空（事件分发完毕），
    // 捕获由调用方在真实元素上先行完成，这里空安全兜底
    try { (e.currentTarget as HTMLElement | null)?.setPointerCapture?.(e.pointerId) } catch { /* 捕获失败不影响录音 */ }
    // 立即进入录音态：浮层/计时从按下即开始（此前等 getUserMedia 数百毫秒
    // 无任何反馈，用户以为没按住）
    startYRef.current = e.clientY
    startTimeRef.current = Date.now()
    slideZoneRef.current = 'send'
    setSlideZone('send')
    setPhase('recording')
    setStatusText(recordingHint)
    elapsedTimerRef.current = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - startTimeRef.current) / 1000))
    }, 250)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      // 麦克风就绪前已松手：丢弃本次（不落孤儿录音）
      if (!pressIntentRef.current) {
        stream.getTracks().forEach((t) => t.stop())
        finish('已取消')
        return
      }
      const recorder = new MediaRecorder(stream)
      chunksRef.current = []
      recorder.ondataavailable = (e) => { if (e.data.size) chunksRef.current.push(e.data) }
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        void handleRecordingStop()
      }
      recorderRef.current = recorder
      recordingRef.current = true
      try {
        recorder.start()
        recStartRef.current = Date.now()
      } catch {
        recorderRef.current = null
        recordingRef.current = false
        stream.getTracks().forEach((t) => t.stop())
        finish('录音启动失败，请重试')
      }
    } catch {
      finish('麦克风权限被拒绝：请在浏览器地址栏允许麦克风后重试')
    }
  }, [phase, finish])

  // 上滑档位判定（微信两档）：起点在按住条上，pointer capture 后 move 事件仍到按钮
  const handleMove = useCallback((e: ReactPointerEvent) => {
    if (phase !== 'recording' || !zones) return
    const dy = startYRef.current - e.clientY
    const zone: HoldSlideZone = dy > 120 ? 'cancel' : dy > 60 ? 'transcribe' : 'send'
    slideZoneRef.current = zone
    setSlideZone(zone)
  }, [phase, zones])

  const stopRecording = useCallback(() => {
    pressIntentRef.current = false
    if (!recordingRef.current) return
    recordingRef.current = false
    recorderRef.current?.stop()
    recorderRef.current = null
  }, [])

  // 手势被浏览器打断（pointercancel/通知弹窗等）：一律取消，绝不误发送
  const cancelHold = useCallback(() => {
    pressIntentRef.current = false
    if (!recordingRef.current) return
    slideZoneRef.current = 'cancel'
    stopRecording()
  }, [stopRecording])

  // 录音结束 → 按档位分发（cancel 丢弃 / transcribe 进输入框 / send 走落库发送链）
  const handleRecordingStop = async () => {
    const zone = zones ? slideZoneRef.current : 'send'
    // 时长阈值只算真实录到的音频（recStartRef），麦克风就绪延迟不计入——
    // 否则「按一下说句短的」会被 getUserMedia 耗时吃掉误判太短
    const duration = recStartRef.current ? Date.now() - recStartRef.current : 0
    recStartRef.current = 0
    const chunks = chunksRef.current
    if (zone === 'cancel' || duration < minDurationMs) {
      finish(zone === 'cancel' ? '已取消' : '说话时间太短')
      return
    }
    if (!chunks.length) { finish('没有录到声音，请重试'); return }
    setPhase('recognizing')
    setStatusText('识别中…')
    try {
      const blob = new Blob(chunks, { type: chunks[0].type || 'audio/webm' })
      const arrayBuf = await blob.arrayBuffer()
      const actx = new AudioContext()
      let audioBuffer: AudioBuffer
      try {
        audioBuffer = await actx.decodeAudioData(arrayBuf)
      } finally {
        void actx.close().catch(() => {})  // 成功/失败都释放 AudioContext
      }
      const wav = await encodeWav16k(audioBuffer)
      const text = await voiceAsr(wav)
      if (!text.trim()) {
        finish('没有识别到内容，请再试一次'); return
      }
      setLastText(text)
      if (zone === 'transcribe') {
        onTranscribeToInput(text)
        finish('已转成文字，可编辑后发送')
        return
      }
      await bridge.ensureSession()
      // 转录落库拿 msg_id（不追加 UI——发送链路追加唯一一条用户气泡带同 id）
      const r = await bridge.onTranscript('user', text)
      if (r === null) { finish('已保存到当前会话'); return }
      if (r === 'queued') { finish('AI 正在回答，你说的话会在回答后显示'); return }
      bridge.onSendText(text, r)             // 走正常发送链路 → AI 回答 → 自动朗读
      finish('已发送')
    } catch (e: any) {
      finish(e?.message || '语音识别失败，请重试')
    }
  }

  // 卸载兜底：组件销毁时录音中 → 停录音释放麦克风（此前会一直录下去）
  useEffect(() => () => {
    if (elapsedTimerRef.current) window.clearInterval(elapsedTimerRef.current)
    pressIntentRef.current = false
    if (recordingRef.current) stopRecording()
  }, [stopRecording])

  return { phase, slideZone, statusText, elapsed, lastText, startRecording, handleMove, stopRecording, cancelHold }
}
