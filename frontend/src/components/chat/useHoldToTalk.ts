import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { voiceAsr } from '../../api'
import { encodeWav16k } from './voiceUtils'

/* 微信式按住说话（T33-C2，2026-12-03 用户拍板「上滑两档」）：
   按住说话 → 原地松手=识别后直接发送；上滑一点（60-120px）=转文字进输入框
   可编辑；滑到顶（>120px）=取消；<1s 或 ASR 空文本=取消不发送。
   录音/ASR 链路从 VoiceCall.tsx 纯搬移（encodeWav16k → voiceUtils.ts、
   MediaRecorder 生命周期 → 本 hook）；VoiceCall 弹卡保留并存（电话入口）。 */

export type HoldSlideZone = 'send' | 'transcribe' | 'cancel'
export type HoldTalkPhase = 'idle' | 'recording' | 'recognizing'

export interface HoldToTalkBridge {
  ensureSession: () => Promise<string>
  onTranscript: (role: 'user' | 'assistant', content: string) => Promise<string | null>
  onSendText: (text: string, msgId: string) => void
}

export function useHoldToTalk(bridge: HoldToTalkBridge, onTranscribeToInput: (text: string) => void) {
  const [phase, setPhase] = useState<HoldTalkPhase>('idle')
  const [slideZone, setSlideZone] = useState<HoldSlideZone>('send')
  const [statusText, setStatusText] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const recordingRef = useRef(false)
  const startYRef = useRef(0)
  const startTimeRef = useRef(0)
  // onstop 回调闭包读到的 state 是录音开始时的值——档位必须走 ref 同步
  const slideZoneRef = useRef<HoldSlideZone>('send')
  const elapsedTimerRef = useRef<number | null>(null)

  const startRecording = useCallback(async (e: ReactPointerEvent<HTMLElement>) => {
    // 守卫：识别中/录音中不可重按——重按会重置 chunksRef，两段录音数据串扰
    if (recordingRef.current || phase !== 'idle') return
    try {
      // 指针捕获：按住期间事件全部路由到按钮——上滑出按钮不丢 pointerup/move
      try { e.currentTarget.setPointerCapture(e.pointerId) } catch { /* 捕获失败不影响录音 */ }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const recorder = new MediaRecorder(stream)
      chunksRef.current = []
      recorder.ondataavailable = (e) => { if (e.data.size) chunksRef.current.push(e.data) }
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        void handleRecordingStop()
      }
      recorderRef.current = recorder
      recordingRef.current = true
      startYRef.current = e.clientY
      startTimeRef.current = Date.now()
      recorder.start()
      slideZoneRef.current = 'send'
      setSlideZone('send')
      setPhase('recording')
      setStatusText('松开发送 · 上滑转文字 · 滑到顶取消')
      elapsedTimerRef.current = window.setInterval(() => {
        setElapsed(Math.floor((Date.now() - startTimeRef.current) / 1000))
      }, 250)
    } catch {
      setStatusText('麦克风权限被拒绝：请在浏览器地址栏允许麦克风后重试')
    }
  }, [phase])

  // 上滑档位判定（微信两档）：起点在按住条上，pointer capture 后 move 事件仍到按钮
  const handleMove = useCallback((e: ReactPointerEvent) => {
    if (phase !== 'recording') return
    const dy = startYRef.current - e.clientY
    const zone: HoldSlideZone = dy > 120 ? 'cancel' : dy > 60 ? 'transcribe' : 'send'
    slideZoneRef.current = zone
    setSlideZone(zone)
  }, [phase])

  const stopRecording = useCallback(() => {
    if (!recordingRef.current) return
    recordingRef.current = false
    if (elapsedTimerRef.current) { window.clearInterval(elapsedTimerRef.current); elapsedTimerRef.current = null }
    recorderRef.current?.stop()
    recorderRef.current = null
  }, [])

  // 录音结束 → 按档位分发（cancel 丢弃 / transcribe 进输入框 / send 走落库发送链）
  const handleRecordingStop = async () => {
    const zone = slideZoneRef.current
    const duration = Date.now() - startTimeRef.current
    const chunks = chunksRef.current
    setElapsed(0)
    if (zone === 'cancel' || duration < 1000) {
      setPhase('idle')
      setStatusText(zone === 'cancel' ? '已取消' : '说话时间太短')
      return
    }
    if (!chunks.length) { setPhase('idle'); setStatusText('没有录到声音，请重试'); return }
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
        setPhase('idle'); setStatusText('没有识别到内容，请再试一次'); return
      }
      if (zone === 'transcribe') {
        setPhase('idle')
        onTranscribeToInput(text)
        setStatusText('已转成文字，可编辑后发送')
        return
      }
      await bridge.ensureSession()
      // 转录落库拿 msg_id（不追加 UI——发送链路追加唯一一条用户气泡带同 id）
      const r = await bridge.onTranscript('user', text)
      if (r === null) { setPhase('idle'); setStatusText('已保存到通话会话'); return }
      if (r === 'queued') { setPhase('idle'); setStatusText('AI 正在回答，你说的话会在回答后显示'); return }
      bridge.onSendText(text, r)             // 走正常发送链路 → AI 回答 → 自动朗读
      setPhase('idle')
      setStatusText('已发送')
    } catch (e: any) {
      setPhase('idle')
      setStatusText(e?.message || '语音识别失败，请重试')
    }
  }

  // 卸载兜底：组件销毁时录音中 → 停录音释放麦克风（此前会一直录下去）
  useEffect(() => () => {
    if (elapsedTimerRef.current) window.clearInterval(elapsedTimerRef.current)
    if (recordingRef.current) stopRecording()
  }, [stopRecording])

  return { phase, slideZone, statusText, elapsed, startRecording, handleMove, stopRecording }
}
