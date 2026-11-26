/* 流式同步朗读（2026-11-26 用户拍板：「自动朗读/语音通话时生成文字的节奏
   与朗读的节奏一致同步」）——边生成边读，不等整条消息完成。

   范围（用户指令第 3 条）：本策略当前针对统筹云端小元（主对话云端直连流）；
   CC/本地桥接等执行体保持「完成后再读」的既有整段朗读。

   实现：feed(delta) 把流式增量喂入缓冲 → 按句末标点切句（或缓冲 ≥90 字
   强制切）→ 每句立即发起 TTS 流式合成（帧聚合）→ Audio 顺序队列播放。
   finish() 读剩余缓冲；stop() 打断（作废在途合成与队列，全局互斥联动）。 */
import { useCallback, useRef, useState } from 'react'
import { voiceTtsStream } from '../api'
import { stopOtherReadings } from '../components/chat/MessageBubble'

// 与 MessageBubble 的全局互斥联动（同一时刻只有一个发声源）
let globalStopStreaming: (() => void) | null = null
export function stopOtherStreamingRead() { if (globalStopStreaming) globalStopStreaming() }

const SENTENCE_END = /[。！？!?；;\n]/
const FORCE_CUT = 90

export function useStreamingRead(sender: string) {
  const [reading, setReading] = useState(false)
  const bufRef = useRef('')
  const seqRef = useRef(0)
  const queueRef = useRef<{ blob: Blob }[]>([])
  const playingRef = useRef(false)
  const fetchingRef = useRef(0)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const readingRef = useRef(false)
  const setReadingBoth = useCallback((v: boolean) => { readingRef.current = v; setReading(v) }, [])

  const stop = useCallback(() => {
    seqRef.current += 1
    queueRef.current = []
    fetchingRef.current = 0
    if (audioRef.current) {
      try { audioRef.current.pause() } catch { /* 忽略 */ }
      audioRef.current = null
    }
    setReadingBoth(false)
  }, [setReadingBoth])

  const pump = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    if (playingRef.current) return
    if (!queueRef.current.length) return
    const { blob } = queueRef.current.shift()!
    playingRef.current = true
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    audioRef.current = audio
    const next = () => { URL.revokeObjectURL(url); playingRef.current = false; pump(seq) }
    audio.onended = next
    audio.onerror = next
    const p = audio.play()
    if (p && p.catch) p.catch(() => { setTimeout(() => { audio.play().then(() => {}).catch(next) }, 120) })
  }, [])

  const synth = useCallback((text: string, seq: number) => {
    const frags: Blob[] = []
    fetchingRef.current += 1
    voiceTtsStream(text, sender,
      (blob) => { if (seq === seqRef.current) frags.push(blob) },
      () => {
        fetchingRef.current -= 1
        if (seq === seqRef.current && frags.length) {
          queueRef.current.push({ blob: new Blob(frags, { type: frags[0].type || 'audio/mpeg' }) })
          pump(seq)
        }
      }).catch(() => { fetchingRef.current -= 1 })
  }, [sender, pump])

  const feed = useCallback((delta: string) => {
    if (!delta) return
    if (!readingRef.current) {
      seqRef.current += 1
      const seq = seqRef.current
      bufRef.current = ''
      queueRef.current = []
      setReadingBoth(true)
      // 全局互斥：打断其它气泡的整段朗读
      stopOtherReadings()
      globalStopStreaming = stop
      bufRef.current += delta
      if (bufRef.current.length >= FORCE_CUT || SENTENCE_END.test(delta)) {
        const t = bufRef.current
        bufRef.current = ''
        synth(t, seq)
      }
      return
    }
    bufRef.current += delta
    if (bufRef.current.length >= FORCE_CUT || SENTENCE_END.test(delta)) {
      const t = bufRef.current
      bufRef.current = ''
      synth(t, seqRef.current)
    }
  }, [setReadingBoth, stop, synth])

  const finish = useCallback(() => {
    const rest = bufRef.current.trim()
    bufRef.current = ''
    if (rest) synth(rest, seqRef.current)
  }, [synth])

  return { reading, feed, finish, stop }
}
