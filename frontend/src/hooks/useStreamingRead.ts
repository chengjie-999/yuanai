/* 流式同步朗读（2026-11-26 用户拍板：「自动朗读/语音通话时生成文字的节奏
   与朗读的节奏一致同步」）——边生成边读，不等整条消息完成。

   范围（用户指令第 3 条）：本策略当前针对统筹云端小元（主对话云端直连流）；
   CC/本地桥接等执行体保持「完成后再读」的既有整段朗读。

   实现：feed(delta) 把流式增量喂入缓冲 → 按句末标点切句（或缓冲 ≥90 字
   强制切）→ 每句立即发起 TTS 流式合成（帧聚合）→ Audio 顺序队列播放。
   finish() 读剩余缓冲；stop() 打断（作废在途合成与队列，全局互斥联动）。

   T47（2026-12-07 用户报「朗读会读代码」）：feed 前剥代码围栏——围栏内
   内容不喂 TTS（跨 feed 状态机：围栏符可能被 token 拆开，尾部疑似围栏符
   扣 carry 等下一段拼接再判）。 */
import { useCallback, useRef, useState } from 'react'
import { voiceTtsStream } from '../api'
import { stopOtherReadings } from '../components/chat/MessageBubble'
import { FENCE_OPEN_RE, FENCE_CLOSE_RE } from '../components/chat/helpers'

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
    inFenceRef.current = false
    carryRef.current = ''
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

  // T47 围栏剥离状态机：inFence=围栏内（内容不喂 TTS）；carry=尾部疑似被
  // token 拆开的围栏符（≤2 个），等下一段拼接再判，finish 时残留丢弃
  const inFenceRef = useRef(false)
  const carryRef = useRef('')
  const stripFeed = useCallback((raw: string): string => {
    let text = carryRef.current + raw
    carryRef.current = ''
    let out = ''
    let i = 0
    while (i < text.length) {
      const rest = text.slice(i)
      if (inFenceRef.current) {
        // 围栏内：找闭围栏行，闭前代码全部丢弃
        const cm = rest.match(FENCE_CLOSE_RE)
        if (cm && cm.index !== undefined) {
          inFenceRef.current = false
          i += cm.index + cm[0].length
          continue
        }
        // 未闭合：尾部疑似被拆开的围栏符扣下，其余丢弃
        const tail = rest.match(/(?:^|\n)[ \t]*(`{1,2}|~{1,2})$/)
        if (tail && tail.index !== undefined) {
          carryRef.current = rest.slice(tail.index + (tail.index > 0 ? 1 : 0))
        }
        break
      }
      // 围栏外：找开围栏行，开前文字保留（含换行），进围栏
      const om = rest.match(FENCE_OPEN_RE)
      if (om && om.index !== undefined) {
        out += rest.slice(0, om.index + (om.index > 0 ? 1 : 0))
        inFenceRef.current = true
        i += om.index + om[0].length
        continue
      }
      // 尾部疑似被拆开的围栏符扣下（``/`/~~/~），等下一段拼接再判
      const tail = rest.match(/(?:^|\n)[ \t]*(`{1,2}|~{1,2})$/)
      if (tail && tail.index !== undefined) {
        out += rest.slice(0, tail.index + (tail.index > 0 ? 1 : 0))
        carryRef.current = rest.slice(tail.index + (tail.index > 0 ? 1 : 0))
        break
      }
      out += rest
      break
    }
    return out
  }, [])

  const feed = useCallback((delta: string) => {
    if (!delta) return
    if (!readingRef.current) {
      // 新一轮：先重置围栏状态与缓冲（上轮末未闭合围栏不得吞掉本轮开头文字）
      seqRef.current += 1
      const seq = seqRef.current
      bufRef.current = ''
      queueRef.current = []
      inFenceRef.current = false
      carryRef.current = ''
      setReadingBoth(true)
      // 全局互斥：打断其它气泡的整段朗读
      stopOtherReadings()
      globalStopStreaming = stop
      const speakable = stripFeed(delta)
      bufRef.current += speakable
      if (bufRef.current.length >= FORCE_CUT || SENTENCE_END.test(speakable)) {
        const t = bufRef.current
        bufRef.current = ''
        synth(t, seq)
      }
      return
    }
    const speakable = stripFeed(delta)
    if (!speakable) return
    bufRef.current += speakable
    if (bufRef.current.length >= FORCE_CUT || SENTENCE_END.test(speakable)) {
      const t = bufRef.current
      bufRef.current = ''
      synth(t, seqRef.current)
    }
  }, [setReadingBoth, stop, synth, stripFeed])

  const finish = useCallback(() => {
    carryRef.current = ''  // 残留的未定围栏符不读
    inFenceRef.current = false  // 消息读完，围栏状态清空（下条消息开头文字不被吞）
    const rest = bufRef.current.trim()
    bufRef.current = ''
    if (rest) synth(rest, seqRef.current)
  }, [synth])

  return { reading, feed, finish, stop }
}
