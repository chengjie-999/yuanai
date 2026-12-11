/* 流式同步朗读（2026-11-26 用户拍板：「自动朗读/语音通话时生成文字的节奏
   与朗读的节奏一致同步」）——边生成边读，不等整条消息完成。

   范围（用户指令第 3 条）：本策略当前针对统筹云端小元（主对话云端直连流）；
   CC/本地桥接等执行体保持「完成后再读」的既有整段朗读。

   实现：feed(delta) 把流式增量喂入缓冲 → 按句末标点切句（或缓冲 ≥90 字
   强制切）→ 每句立即发起 TTS 流式合成（帧聚合）→ Audio 顺序队列播放。
   finish() 读剩余缓冲；stop() 打断（作废在途合成与队列，全局互斥联动）。

   T47（2026-12-07 用户报「朗读会读代码」）：feed 前剥代码围栏——围栏内
   内容不喂 TTS（跨 feed 状态机：围栏符可能被 token 拆开，尾部疑似围栏符
   扣 carry 等下一段拼接再判）。
   T47 二次反馈（同日「自动朗读没办法中断，跟气泡朗读按钮不是同步的吗」
   「朗读速度与文字生成速度一致」）：① 全局活跃态+订阅——气泡朗读按钮与
   流式朗读互为镜像，点击即打断；② pendingChars 积压计数——节奏层揭示按
   积压门控，文字出现与朗读同速；③ 缩进代码行（无围栏代码块常见形态）不读；
   ④ 尾读自然播完后活跃态复位（此前 reading 恒 true 不收敛）。 */
import { useCallback, useRef, useState } from 'react'
import { voiceTtsStream } from '../api'
import { stopOtherReadings } from '../components/chat/MessageBubble'
import { FENCE_OPEN_RE, FENCE_CLOSE_RE } from '../components/chat/helpers'

// 与 MessageBubble 的全局互斥联动（同一时刻只有一个发声源）
let globalStopStreaming: (() => void) | null = null
export function stopOtherStreamingRead() { if (globalStopStreaming) globalStopStreaming() }

// T47 二次反馈：流式朗读全局活跃态——气泡朗读按钮订阅，朗读中显示「打断」，
// 点击即打断流式朗读（与流式读启用时打断整段朗读互为镜像）
let globalStreamingActive = false
const streamingListeners = new Set<(active: boolean) => void>()
function setStreamingActive(v: boolean) {
  if (globalStreamingActive === v) return
  globalStreamingActive = v
  streamingListeners.forEach((fn) => { try { fn(v) } catch { /* 忽略 */ } })
}
export function isStreamingReadActive() { return globalStreamingActive }
export function onStreamingActiveChange(fn: (active: boolean) => void) {
  streamingListeners.add(fn)
  return () => { streamingListeners.delete(fn) }
}

const SENTENCE_END = /[。！？!?；;\n]/
const FORCE_CUT = 90

export function useStreamingRead(sender: string) {
  const [reading, setReading] = useState(false)
  const bufRef = useRef('')
  const seqRef = useRef(0)
  const queueRef = useRef<{ blob: Blob; chars: number }[]>([])
  const playingRef = useRef(false)
  const fetchingRef = useRef(0)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const readingRef = useRef(false)
  const finishingRef = useRef(false)  // finish 尾读进行中（播完自然收尾）
  // T47 二次反馈：待朗读字数（缓冲+在途合成+队列）——节奏层按此门控揭示，
  // 文字出现与朗读同速；合成失败/打断/播完即时扣减（fail-open 不死锁）
  const pendingCharsRef = useRef(0)
  const setReadingBoth = useCallback((v: boolean) => { readingRef.current = v; setReading(v) }, [])
  // T47 围栏剥离状态机：inFence=围栏内（内容不喂 TTS）；carry=尾部疑似被
  // token 拆开的围栏符（≤2 个），等下一段拼接再判，finish 时残留丢弃
  const inFenceRef = useRef(false)
  const carryRef = useRef('')

  // T47 二次反馈：缩进代码状态机（行首 ≥4 空格或 tab 的行=无围栏代码，不读；
  // 行首空白跨 feed 累积再判定——慢速揭示下缩进可能被切成多段）
  const inIndentRef = useRef(false)
  const wsRef = useRef<string | null>('')  // 行首空白累积（null=已离开行首）
  // 引用标记 [N] 状态机（2026-12-11）：句尾引用编号不读（与整段朗读同口径）；
  // 尾部疑似被 token 拆开的 [ / [1 扣 carry 等下一段拼接再判，finish 时残留丢弃
  const citeCarryRef = useRef('')

  const stop = useCallback(() => {
    seqRef.current += 1
    queueRef.current = []
    fetchingRef.current = 0
    inFenceRef.current = false
    carryRef.current = ''
    inIndentRef.current = false
    wsRef.current = ''
    citeCarryRef.current = ''
    finishingRef.current = false
    pendingCharsRef.current = 0
    setStreamingActive(false)
    globalStopStreaming = null
    if (audioRef.current) {
      try { audioRef.current.pause() } catch { /* 忽略 */ }
      audioRef.current = null
    }
    setReadingBoth(false)
  }, [setReadingBoth])

  // 尾读自然收尾判定：finish 后缓冲/在途/队列全部走完 → 活跃态复位
  // （气泡按钮回到「朗读」）。流式进行中（finishing=false）句间空档不算完
  const maybeComplete = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    if (!finishingRef.current) return
    if (playingRef.current || queueRef.current.length || fetchingRef.current > 0) return
    finishingRef.current = false
    pendingCharsRef.current = 0
    setStreamingActive(false)
    globalStopStreaming = null
    setReadingBoth(false)
  }, [setReadingBoth])

  const pump = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    if (playingRef.current) return
    if (!queueRef.current.length) return
    const { blob, chars } = queueRef.current.shift()!
    playingRef.current = true
    pendingCharsRef.current = Math.max(0, pendingCharsRef.current - chars)
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    audioRef.current = audio
    const next = () => { URL.revokeObjectURL(url); playingRef.current = false; pump(seq); maybeComplete(seq) }
    audio.onended = next
    audio.onerror = next
    const p = audio.play()
    if (p && p.catch) p.catch(() => { setTimeout(() => { audio.play().then(() => {}).catch(next) }, 120) })
  }, [maybeComplete])

  const synth = useCallback((text: string, seq: number) => {
    const frags: Blob[] = []
    fetchingRef.current += 1
    voiceTtsStream(text, sender,
      (blob) => { if (seq === seqRef.current) frags.push(blob) },
      () => {
        fetchingRef.current -= 1
        if (seq === seqRef.current && frags.length) {
          queueRef.current.push({ blob: new Blob(frags, { type: frags[0].type || 'audio/mpeg' }), chars: text.length })
          pump(seq)
        } else if (seq === seqRef.current) {
          // 合成成功但零帧：同失败处理，扣减积压（fail-open，不死锁门控）
          pendingCharsRef.current = Math.max(0, pendingCharsRef.current - text.length)
        }
        maybeComplete(seq)
      }).catch(() => {
        fetchingRef.current -= 1
        // 合成失败跳过：积压扣减（fail-open——节奏门控不会被失败的句子卡死）
        if (seq === seqRef.current) pendingCharsRef.current = Math.max(0, pendingCharsRef.current - text.length)
        maybeComplete(seq)
      })
  }, [sender, pump, maybeComplete])

  // 引用标记剥离（2026-12-11）：[N] 不读——尾部疑似被拆开的 [ / [1（前一字符
  // 非字母数字，arr[1] 类下标不扣）留 carry 等下一段；完成的 [N] 直接剔除
  const stripCiteFeed = useCallback((raw: string): string => {
    let text = citeCarryRef.current + raw
    citeCarryRef.current = ''
    const tail = text.match(/\[\d*$/)
    if (tail && tail.index !== undefined
        && (tail.index === 0 || !/[\w]/.test(text[tail.index - 1]))) {
      citeCarryRef.current = text.slice(tail.index)
      text = text.slice(0, tail.index)
    }
    return text.replace(/(?<![\w])\[\d+\]/g, '')
  }, [])

  // T47 二次反馈：缩进代码行剥离——围栏状态机的输出再过缩进状态机
  const stripIndentFeed = useCallback((raw: string): string => {
    let out = ''
    for (const c of raw) {
      const ws = wsRef.current
      if (ws !== null) {
        if (c === ' ' || c === '\t') { wsRef.current = ws + c; continue }
        wsRef.current = null
        if (ws.includes('\t') || ws.length >= 4) inIndentRef.current = true
        else if (inIndentRef.current) inIndentRef.current = false  // 缩进不足：代码块结束
        if (!inIndentRef.current) out += ws
      }
      if (c === '\n') { wsRef.current = ''; if (!inIndentRef.current) out += c; continue }
      if (!inIndentRef.current) out += c
    }
    return out
  }, [])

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
    return stripCiteFeed(stripIndentFeed(out))
  }, [stripIndentFeed, stripCiteFeed])

  const feed = useCallback((delta: string) => {
    if (!delta) return
    if (!readingRef.current) {
      // 新一轮：先重置围栏/缩进状态与缓冲（上轮末未闭合围栏不得吞掉本轮开头文字）
      seqRef.current += 1
      const seq = seqRef.current
      bufRef.current = ''
      queueRef.current = []
      inFenceRef.current = false
      carryRef.current = ''
      inIndentRef.current = false
      wsRef.current = ''
      finishingRef.current = false
      pendingCharsRef.current = 0
      setReadingBoth(true)
      setStreamingActive(true)
      // 全局互斥：打断其它气泡的整段朗读
      stopOtherReadings()
      globalStopStreaming = stop
      const speakable = stripFeed(delta)
      bufRef.current += speakable
      pendingCharsRef.current += speakable.length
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
    pendingCharsRef.current += speakable.length
    if (bufRef.current.length >= FORCE_CUT || SENTENCE_END.test(speakable)) {
      const t = bufRef.current
      bufRef.current = ''
      synth(t, seqRef.current)
    }
  }, [setReadingBoth, stop, synth, stripFeed])

  const finish = useCallback(() => {
    carryRef.current = ''  // 残留的未定围栏符不读
    inFenceRef.current = false  // 消息读完，围栏状态清空（下条消息开头文字不被吞）
    inIndentRef.current = false
    wsRef.current = ''
    citeCarryRef.current = ''  // 残留的未闭合引用标记不读
    const rest = bufRef.current.trim()
    bufRef.current = ''
    finishingRef.current = true
    if (!rest) {
      // 无剩余缓冲：直接收尾（活跃态复位，气泡按钮回到「朗读」）
      finishingRef.current = false
      pendingCharsRef.current = 0
      setStreamingActive(false)
      globalStopStreaming = null
      setReadingBoth(false)
      return
    }
    pendingCharsRef.current += rest.length
    synth(rest, seqRef.current)
  }, [synth, setReadingBoth])

  return { reading, feed, finish, stop, pendingCharsRef, activeRef: readingRef }
}
