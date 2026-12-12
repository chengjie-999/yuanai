/* 流式同步朗读（2026-11-26 用户拍板：「自动朗读/语音通话时生成文字的节奏
   与朗读的节奏一致同步」）——边生成边读，不等整条消息完成。

   范围（用户指令第 3 条）：本策略当前针对统筹云端小元（主对话云端直连流）；
   CC/本地桥接等执行体保持「完成后再读」的既有整段朗读。

   实现：feed(delta, msgIdx) 把流式增量喂入缓冲 → 按句末标点切句（或缓冲 ≥90 字
   强制切）→ 每句立即发起 TTS 流式合成（帧聚合）→ Audio 顺序队列播放。
   finish() 读剩余缓冲；stop() 打断（作废在途合成与队列，全局互斥联动）。

   T47（2026-12-07 用户报「朗读会读代码」）：feed 前剥代码围栏——围栏内
   内容不喂 TTS（跨 feed 状态机：围栏符可能被 token 拆开，尾部疑似围栏符
   扣 carry 等下一段拼接再判）。
   T47 二次反馈（同日「自动朗读没办法中断，跟气泡朗读按钮不是同步的吗」
   「朗读速度与文字生成速度一致」）：① 全局活跃态+订阅——气泡朗读按钮与
   流式朗读互为镜像，点击即打断；② pendingChars 积压计数——节奏层揭示按
   积压门控，文字出现与朗读同速；③ 缩进代码行（无围栏代码块常见形态）不读；
   ④ 尾读自然播完后活跃态复位（此前 reading 恒 true 不收敛）。
   2026-12-12 用户报「朗读和生成依旧没同步」→ 揭示随播放（字幕跟读）：
   ① 节奏层只喂不揭示——onSegmentPlay 回调在每段音频开播时触发（首段在
   合成完成时提前揭示消除 done 后空泡窗口），文字与语音同刻出现，根除
   「文字先于语音」；② 气泡下标锚定——feed 记录文本所属气泡（委托换泡
   flush 时提前喂的旧气泡文本，播放揭示仍回旧气泡，不串位）；③ onFinishAll
   收尾回调——节奏层 done 后收尾延迟到播放完成（落库内容=揭示后全量，
   防「落库空回复→刷新丢失」）；④ 打断/合成失败/新一轮时未播文本经回调
   补揭示（fail-open，文字永不丢）；⑤ 逐句串行合成（同日探针复盘）——
   大块 delta（重放 syncFeedAll 把围栏间整段文字一次喂入，400+ 字含多个
   句末）只切第一个句末、余量留缓冲，且同一时刻只一个 synth 在途（完成
   回调再切下一句）——完成序=文本序播放不乱序，揭示粒度=句（此前整块
   一段合成：400 字一堵墙揭示，字幕跟读失效）。 */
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

// 2026-12-12 揭示随播放 v2：
// - onSegmentPlay(text, msgIdx)：每段音频开播时补揭示该段文本；msgIdx=feed 时
//   锚定的气泡下标（委托换泡后旧气泡文本仍揭示回原气泡）
// - onFinishAll()：自然播完收尾回调——ChatPage 用它把 done 收尾（落库等）
//   延迟到播放完成，保证落库内容=揭示后全量（stop 打断不触发，由调用方收尾）
export function useStreamingRead(
  sender: string,
  onSegmentPlay?: (text: string, msgIdx?: number) => void,
  onFinishAll?: () => void,
) {
  const [reading, setReading] = useState(false)
  // 回调 ref 持有防旧闭包（ChatPage 传 revealRef 包装）
  const onPlayRef = useRef(onSegmentPlay)
  onPlayRef.current = onSegmentPlay
  const onFinishAllRef = useRef(onFinishAll)
  onFinishAllRef.current = onFinishAll
  // 缓冲：{text, idx}——idx=文本所属气泡下标；换气泡（委托换泡）时残句先
  // 合成，防跨气泡拼句
  const bufRef = useRef<{ text: string; idx: number }>({ text: '', idx: -1 })
  const seqRef = useRef(0)
  const queueRef = useRef<{ blob: Blob; text: string; revealed: boolean; idx: number }[]>([])
  const playingRef = useRef(false)
  const fetchingRef = useRef(0)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  // 在途合成文本（打断时与队列一起补揭示，文字不丢）
  const synthingRef = useRef<{ text: string; idx: number }[]>([])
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
    // 揭示随播放（2026-12-12）：打断时缓冲/在途合成/队列里的未揭示文本
    // 必须补揭示——「文字随播放出现」不能因打断丢字（经 onPlayRef 走
    // noFeed 揭示，不会重新喂回朗读引擎）。按时间序：缓冲 → 在途 → 队列，
    // 各段带 feed 时锚定的气泡下标，回补到原气泡
    const b = bufRef.current
    if (b.text) onPlayRef.current?.(b.text, b.idx)
    synthingRef.current.forEach((s) => onPlayRef.current?.(s.text, s.idx))
    queueRef.current.forEach((q) => { if (!q.revealed) onPlayRef.current?.(q.text, q.idx) })
    bufRef.current = { text: '', idx: -1 }
    synthingRef.current = []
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
  // （气泡按钮回到「朗读」）+ onFinishAll（节奏层 done 收尾延迟到这里）。
  // 流式进行中（finishing=false）句间空档不算完；stop 打断已复位 finishing，
  // 不会触发
  const maybeComplete = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    if (!finishingRef.current) return
    if (playingRef.current || queueRef.current.length || fetchingRef.current > 0) return
    finishingRef.current = false
    pendingCharsRef.current = 0
    setStreamingActive(false)
    globalStopStreaming = null
    setReadingBoth(false)
    const cb = onFinishAllRef.current
    try { cb?.() } catch { /* 忽略 */ }
  }, [setReadingBoth])

  const pump = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    if (playingRef.current) return
    if (!queueRef.current.length) return
    const entry = queueRef.current.shift()!
    playingRef.current = true
    pendingCharsRef.current = Math.max(0, pendingCharsRef.current - entry.text.length)
    // 揭示随播放（2026-12-12）：开播瞬间补揭示该段文本——文字与语音同刻
    //（首段可能已提前揭示消除 done 后空泡窗口，revealed 标记防重复）
    if (!entry.revealed) {
      entry.revealed = true
      onPlayRef.current?.(entry.text, entry.idx)
    }
    const url = URL.createObjectURL(entry.blob)
    const audio = new Audio(url)
    audioRef.current = audio
    const next = () => { URL.revokeObjectURL(url); playingRef.current = false; pump(seq); maybeComplete(seq) }
    audio.onended = next
    audio.onerror = next
    const p = audio.play()
    if (p && p.catch) p.catch(() => { setTimeout(() => { audio.play().then(() => {}).catch(next) }, 120) })
  }, [maybeComplete])

  const synth = useCallback((text: string, seq: number, idx: number) => {
    const frags: Blob[] = []
    const item = { text, idx }
    const drop = () => {
      const i = synthingRef.current.indexOf(item)
      if (i >= 0) synthingRef.current.splice(i, 1)
    }
    synthingRef.current.push(item)
    fetchingRef.current += 1
    voiceTtsStream(text, sender,
      (blob) => { if (seq === seqRef.current) frags.push(blob) },
      () => {
        fetchingRef.current -= 1
        drop()
        if (seq === seqRef.current && frags.length) {
          const entry = { blob: new Blob(frags, { type: frags[0].type || 'audio/mpeg' }), text, revealed: false, idx }
          // 首段提前揭示（2026-12-12）：done 后首段合成完成≈即将开播——
          // 立即揭示消除「回复完成但气泡空白」的合成等待窗口；只有队列中
          // 仅此一段（=第一段）且尚未开播时才提前（其后段落仍随播放揭示）
          // 串行合成下完成序=文本序，此段必是文本首段
          if (!playingRef.current && queueRef.current.length === 0) {
            entry.revealed = true
            onPlayRef.current?.(text, idx)
          }
          queueRef.current.push(entry)
          pump(seq)
        } else if (seq === seqRef.current) {
          // 合成成功但零帧：同失败处理，扣减积压 + 补揭示（fail-open，文字不丢）
          pendingCharsRef.current = Math.max(0, pendingCharsRef.current - text.length)
          onPlayRef.current?.(text, idx)
        }
        // 串行合成（2026-12-12）：本段完成（无论成败）再切下一句——大块
        // delta 切出的多句不并发发起，完成序=文本序，播放/揭示不乱序
        if (seq === seqRef.current) cutReadyRef.current?.(seq)
        maybeComplete(seq)
      }).catch(() => {
        fetchingRef.current -= 1
        drop()
        // 合成失败跳过：积压扣减 + 补揭示（fail-open——节奏门控不被失败句子卡死，
        // 文字也不因合成失败而缺失）
        if (seq === seqRef.current) {
          pendingCharsRef.current = Math.max(0, pendingCharsRef.current - text.length)
          onPlayRef.current?.(text, idx)
        }
        if (seq === seqRef.current) cutReadyRef.current?.(seq)
        maybeComplete(seq)
      })
  }, [sender, pump, maybeComplete])

  // 句切与串行合成调度（2026-12-12 字幕跟读粒度修复）：大块 delta（重放
  // syncFeedAll 把围栏间整段文字一次喂入，400+ 字含多个句末）只切第一个句末
  // （FORCE_CUT 兜底长句），余量留缓冲下一段——逐句合成、逐句随播放揭示；
  // 同一时刻只一个 synth 在途（完成回调里再切下一句），完成序=文本序，
  // 播放/揭示不乱序。finishing（finish 后）时最后无句末残句也整段切出
  const cutReadyRef = useRef<((seq: number) => void) | null>(null)
  const cutReady = useCallback((seq: number) => {
    if (seq !== seqRef.current) return
    let nb = bufRef.current
    while (nb.text) {
      if (synthingRef.current.length > 0) return  // 串行：在途未完成不出下一段
      let cutAt: number
      if (nb.text.length >= FORCE_CUT) {
        const m = nb.text.slice(0, FORCE_CUT).match(SENTENCE_END)
        cutAt = m && m.index != null ? m.index + 1 : FORCE_CUT
      } else {
        const m = nb.text.match(SENTENCE_END)
        if (!m || m.index == null) {
          if (!finishingRef.current) return
          cutAt = nb.text.length  // finish 尾读：无句末残句整段切出
        } else cutAt = m.index + 1
      }
      const t = nb.text.slice(0, cutAt)
      bufRef.current = { text: nb.text.slice(cutAt), idx: nb.idx }
      // 纯空白段（连续换行）不合成；积压计数随弃（不喂 TTS 的字符不占配额）
      if (t.trim()) synth(t, seq, nb.idx)
      else pendingCharsRef.current = Math.max(0, pendingCharsRef.current - t.length)
      nb = bufRef.current
    }
  }, [synth])
  cutReadyRef.current = cutReady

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

  const feed = useCallback((delta: string, msgIdx?: number) => {
    if (!delta) return
    const idx = msgIdx ?? -1
    if (!readingRef.current) {
      // 新一轮：先重置围栏/缩进状态与缓冲（上轮末未闭合围栏不得吞掉本轮开头文字）
      seqRef.current += 1
      const seq = seqRef.current
      bufRef.current = { text: '', idx }
      queueRef.current = []
      synthingRef.current = []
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
      bufRef.current = { text: speakable, idx }
      pendingCharsRef.current += speakable.length
      cutReady(seq)
      return
    }
    const speakable = stripFeed(delta)
    if (!speakable) return
    // 气泡边界切句（2026-12-12）：换气泡（委托换泡）时先把上一气泡的残句
    // 合成——防跨气泡拼句、播放揭示错位
    const b = bufRef.current
    if (b.text && b.idx !== idx) {
      synth(b.text, seqRef.current, b.idx)
      bufRef.current = { text: '', idx }
    }
    const nb = bufRef.current
    if (!nb.text) nb.idx = idx
    nb.text += speakable
    pendingCharsRef.current += speakable.length
    cutReady(seqRef.current)
  }, [setReadingBoth, stop, synth, stripFeed, cutReady])

  // 未揭示文本快照（缓冲+在途合成+未揭示队列项）——供节奏层停止/快进时补揭示；
  // 已提前揭示的首段（revealed=true）排除，防重复显示
  const drainUnplayed = useCallback(() => {
    const b = bufRef.current
    return b.text + synthingRef.current.map((s) => s.text).join('')
      + queueRef.current.filter((q) => !q.revealed).map((q) => q.text).join('')
  }, [])

  const finish = useCallback(() => {
    carryRef.current = ''  // 残留的未定围栏符不读
    inFenceRef.current = false  // 消息读完，围栏状态清空（下条消息开头文字不被吞）
    inIndentRef.current = false
    wsRef.current = ''
    citeCarryRef.current = ''  // 残留的未闭合引用标记不读
    // 串行合成（2026-12-12）：finishing 置位后 cutReady 把缓冲剩余逐句切出
    // （含最后无句末残句整段切出）——不再直接 synth(rest)：可能与在途合成
    // 并发导致完成序乱，且大块残句整段合成粒度粗、揭示成一堵墙
    finishingRef.current = true
    cutReady(seqRef.current)
    // 揭示随播放 v2：无论有无残句都走 maybeComplete——残句为空但队列还在播时
    // 等播完；全部走完才复位活跃态并触发 onFinishAll（收尾延迟到播放完成）
    maybeComplete(seqRef.current)
  }, [cutReady, maybeComplete])

  return { reading, feed, finish, stop, pendingCharsRef, activeRef: readingRef, drainUnplayed }
}
