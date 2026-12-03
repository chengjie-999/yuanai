/** 浏览器录音 → 16kHz 16 位 PCM WAV（DeepSeek ASR 要求；OfflineAudioContext 重采样）。
 *  T33-C2（2026-12-03）从 VoiceCall.tsx 纯搬移——VoiceCall 弹卡与微信式按住
 *  说话共用同一实现点。 */
export async function encodeWav16k(audioBuffer: AudioBuffer): Promise<Blob> {
  const rate = 16000
  const offline = new OfflineAudioContext(1, Math.ceil(audioBuffer.duration * rate), rate)
  const src = offline.createBufferSource()
  src.buffer = audioBuffer
  src.connect(offline.destination)
  src.start()
  const rendered = await offline.startRendering()
  const samples = rendered.getChannelData(0)
  const buf = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buf)
  const wstr = (off: number, s: string) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)) }
  wstr(0, 'RIFF'); view.setUint32(4, 36 + samples.length * 2, true); wstr(8, 'WAVE')
  wstr(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true)
  view.setUint16(22, 1, true); view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
  wstr(36, 'data'); view.setUint32(40, samples.length * 2, true)
  let off = 44
  for (const s of samples) {
    view.setInt16(off, Math.max(-1, Math.min(1, s)) * 0x7fff, true)
    off += 2
  }
  return new Blob([buf], { type: 'audio/wav' })
}
