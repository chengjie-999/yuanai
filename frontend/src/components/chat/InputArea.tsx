import { useRef, useState, useEffect } from 'react'
import { downloadChat } from './helpers'
import type { ChatMessage } from '../../types'
import type { SessionInfo } from './helpers'
import { compressImage } from './imageUtils'
import { uploadDataset, fetchSlashCommands, type SlashCommandEntry } from '../../api'
import { PaperclipIcon, XIcon } from '../icons'
import TaskSettingsPopover from './TaskSettingsPopover'
import { useKeyboardScrollIntoView } from '../../hooks/useKeyboardScrollIntoView'
import { useTouchDevice } from '../../hooks/useTouchDevice'
import HoldToTalkOverlay from './HoldToTalkOverlay'
import { useHoldToTalk, type HoldToTalkBridge } from './useHoldToTalk'
import SlashCommandMenu from './SlashCommandMenu'

// T36（2026-12-04）：内置斜杠命令（桥接层固定实现，本机清单经云端 WS 补充）
const BUILTIN_SLASH_COMMANDS: SlashCommandEntry[] = [
  { name: 'help', description: '查看全部可用命令' },
  { name: 'clear', description: '开启新会话，清空本机上下文' },
]

export default function InputArea({ input, setInput, loading, handleSend, images, setImages, currentSid, sessions, messages, agentKind, onStartVoiceCall, entMode, toggleEntMode, onStop, notice, voiceBridge }: {
  input: string; setInput: (v: string | ((p: string) => string)) => void; loading: boolean; handleSend: (textOverride?: string) => void
  images: string[]; setImages: (v: string[] | ((p: string[]) => string[])) => void
  currentSid: string
  sessions: SessionInfo[]; messages: ChatMessage[]
  agentKind: 'chat' | 'claude' | 'automation' | 'feedback'
  onStartVoiceCall: () => void
  entMode: boolean; toggleEntMode: () => void
  onStop: () => void
  notice: string
  voiceBridge?: HoldToTalkBridge
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)
  // T42（2026-12-05）自动化下线：历史 automation 窗口只读——输入/发送/上传全禁
  const readOnly = agentKind === 'automation'
  // T36-C3（2026-12-04）斜杠命令浮层：claude 窗口输入 / 开头（命令名输入中，
  // 无空格）→ 显示可用命令；点选/回车填入。本机清单经云端 WS 查询
  const [slashCmds, setSlashCmds] = useState<SlashCommandEntry[]>([])
  const [slashIdx, setSlashIdx] = useState(0)
  const slashQuery = agentKind === 'claude' ? (input.trim().match(/^\/([A-Za-z0-9_-]*)$/) || [])[1] : undefined
  const slashActive = slashQuery !== undefined
  useEffect(() => {
    setSlashIdx(0)
    if (!slashActive) return
    let alive = true
    fetchSlashCommands().then((list) => {
      if (!alive) return
      // 内置优先 + 本机清单去重（本机同名命令遮蔽内置实现不了——桥接层
      // 项目命令优先，前端仅提示层，去重即可）
      const names = new Set(BUILTIN_SLASH_COMMANDS.map((c) => c.name))
      setSlashCmds([...BUILTIN_SLASH_COMMANDS, ...list.filter((c) => !names.has(c.name))])
    })
    return () => { alive = false }
  }, [slashActive])
  // 浮层打开时的键盘选择（CC 终端补全习惯）：↑↓ 移动 / Enter 选定 / Esc 关闭
  const slashFiltered = slashActive ? slashCmds.filter((c) => c.name.startsWith(slashQuery as string) && c.name !== (slashQuery as string)) : []
  const pickSlash = (name: string) => {
    setInput('/' + name + ' ')
    setSlashIdx(0)
    taRef.current?.focus()
  }
  // T5 任务设置弹层（2026-11-18）：齿轮锚点（桌面锚定定位）+ 开关
  const gearRef = useRef<HTMLButtonElement>(null)
  const [taskSettingsOpen, setTaskSettingsOpen] = useState(false)
  // 开面板前 ChatPage 发事件要求收起弹层（弹层 z 9500 > 面板 z 300，
  // 不收起会悬在面板上方遮挡——2026-11-18 用户实测）
  useEffect(() => {
    const onClose = () => setTaskSettingsOpen(false)
    window.addEventListener('yuan-close-task-settings', onClose)
    return () => window.removeEventListener('yuan-close-task-settings', onClose)
  }, [])
  // B1 修复（2026-10-26）：发送后 input 置空，textarea 的自动增高样式残留——
  // 重新输入单行才复原；输入为空时立即复位高度
  useEffect(() => {
    if (!input && taRef.current) {
      taRef.current.style.height = 'auto'
      taRef.current.style.overflowY = 'hidden'
    }
  }, [input])
  const [uploading, setUploading] = useState(false)
  // T14 P1-2（2026-11-17）→ 2026-11-19 抽成共享 hook useKeyboardScrollIntoView：
  // iOS Safari/独立 PWA 键盘弹起盖住输入框的兜底（INPUT/TEXTAREA 通吃）
  useKeyboardScrollIntoView()
  // T33-C2（2026-12-03）微信式语音输入：触屏设备（pointer:coarse）才提供；
  // 桌面键鼠习惯=打字（工具行语音通话入口保留）。桥接与 VoiceCall 弹卡同源
  const isTouch = useTouchDevice()
  const [voiceMode, setVoiceMode] = useState(false)
  // 切换即时反馈（方案 C1）：任何设置切换 → 提示条 2s 消失
  const [tip, setTip] = useState('')
  const tipTimerRef = useRef<number | null>(null)
  const flashTip = (text: string) => {
    setTip(text)
    if (tipTimerRef.current) window.clearTimeout(tipTimerRef.current)
    tipTimerRef.current = window.setTimeout(() => setTip(''), 2000)
  }
  const hold = useHoldToTalk(
    voiceBridge || { ensureSession: async () => '', onTranscript: async () => null, onSendText: () => {} },
    (text) => setInput(text),
    // 终态文案外抛：overlay 只在录音/识别中渲染，idle 的「已发送/已取消/
    // 太短/没录到/权限拒绝」此前全部不可见——失败不可感知（纪律 #9）
    (status) => flashTip(status),
  )
  const [uploadType, setUploadType] = useState<'image' | 'dataset'>('image')
  const [uploadErr, setUploadErr] = useState('')
  // B1：本地上传的数据集卡片（名称/行数/列数，可移除）
  const [uploadedDs, setUploadedDs] = useState<{ id: number; name: string; row_count: number; columns: { name: string }[] }[]>([])

  /* 统一上传管线（U1 通用体验 2026-10-25）：文件选择/Ctrl+V 粘贴/拖拽三条入口共用 */
  const handleFiles = async (files: File[]) => {
    if (!files.length) return
    setUploading(true)
    for (const f of files) {
      const ext = f.name.split('.').pop()?.toLowerCase()
      if (['csv', 'xlsx', 'xls', 'json'].includes(ext || '')) {
        // 数据集文件：上传后注入 [数据集 #id] 引用 + 显示数据卡片
        setUploadType('dataset')
        try {
          const result = await uploadDataset(f)
          setUploadedDs((p) => [...p.filter((x) => x.id !== result.id), result])
          setUploadErr('')
          setInput((p) => p + ` [数据集 #${result.id}: ${result.name}]`)
        } catch {
          setUploadErr(`数据集 ${f.name} 上传失败，请重试`)
        }
      } else {
        setUploadType('image')
        try {
          const compressed = await compressImage(f)
          setImages((p) => [...p, compressed])
        } catch {
          // HEIC（iPhone 原片）：浏览器解不了码，原样回传会撞 nginx 20m 上限
          // （P5 移动优化 2026-10-24）——给出明确提示而不是静默塞超限原图
          if (/heic|heif/i.test(f.type) || /\.(heic|heif)$/i.test(f.name)) {
            setUploadErr(`${f.name} 是 HEIC 格式，浏览器不支持——请在相册里转为 JPG 后发送`)
            continue
          }
          const reader = new FileReader()
          reader.onload = () => setImages((p) => [...p, reader.result as string])
          reader.readAsDataURL(f)
        }
      }
    }
    setUploading(false)
  }

  return (
    <div className="chat-input-area" style={{ padding: '12px 24px 20px', borderTop: '1px solid var(--border)' }}>
      <div className="chat-input-inner" style={{ maxWidth: 720, margin: '0 auto', width: '100%', boxShadow: '0 4px 24px var(--shadow-sm)' }}>
        <div style={{ border: '1px solid var(--border)', borderRadius: 14, background: 'var(--bg-input)', transition: 'box-shadow 0.2s', position: 'relative' }}
          onMouseEnter={(e) => e.currentTarget.style.boxShadow = '0 2px 16px var(--shadow-sm)'}
          onMouseLeave={(e) => e.currentTarget.style.boxShadow = 'none'}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); handleFiles(Array.from(e.dataTransfer.files || [])) }}
        >
          {/* T36（2026-12-04）斜杠命令浮层：输入框上方弹出，点选填入 */}
          {slashActive && (
            <SlashCommandMenu
              filter={slashQuery as string}
              commands={slashCmds}
              activeIndex={slashIdx % Math.max(slashFiltered.length, 1)}
              onPick={pickSlash}
              onHover={setSlashIdx}
            />
          )}
          {uploading && (
            <div style={{ fontSize: 12, color: 'var(--accent)', padding: '8px 12px 0', display: 'flex', alignItems: 'center', gap: 4 }}>
              <span style={{ display: 'inline-block', width: 12, height: 12, border: '2px solid var(--accent)', borderTopColor: 'transparent', borderRadius: '50%', animation: 'spin 0.8s linear infinite' }} />
              {uploadType === 'dataset' ? '正在上传数据集…' : '正在压缩图片…'}
            </div>
          )}
          {uploadErr && (
            <div style={{ fontSize: 12, color: 'var(--danger)', padding: '8px 12px 0' }}>{uploadErr}</div>
          )}
          {/* B1：已上传数据集卡片（名称/行数/列数，可移除） */}
          {uploadedDs.length > 0 && (
            <div style={{ display: 'flex', gap: 6, padding: '8px 12px 0', overflowX: 'auto', flexWrap: 'wrap' }}>
              {uploadedDs.map((ds) => (
                <div key={ds.id} style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '4px 8px 4px 10px',
                  borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg-primary)',
                  fontSize: 11, color: 'var(--text-secondary)', flexShrink: 0,
                }}>
                  <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{ds.name}</span>
                  <span>{ds.row_count} 行 · {ds.columns?.length || 0} 列</span>
                  <span onClick={() => setUploadedDs((p) => p.filter((x) => x.id !== ds.id))}
                    title="移除" aria-label={`移除数据集 ${ds.name}`}
                    style={{ cursor: 'pointer', color: 'var(--text-muted)', display: 'flex', padding: 2 }}>
                    <XIcon size={10} />
                  </span>
                </div>
              ))}
            </div>
          )}
          {images.length > 0 && (
            <div style={{ display: 'flex', gap: 6, padding: '8px 12px 0', overflowX: 'auto' }}>
              {images.map((img, i) => (
                <div key={i} style={{ position: 'relative', flexShrink: 0 }}>
                  <img src={img} style={{ height: 50, borderRadius: 6, border: '1px solid var(--border)' }} />
                  <span onClick={() => setImages((p) => p.filter((_, j) => j !== i))} title="移除"
                    style={{ position: 'absolute', top: -6, right: -6, width: 18, height: 18, borderRadius: '50%', background: 'var(--danger)', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer' }}>
                    <XIcon size={10} />
                  </span>
                </div>
              ))}
            </div>
          )}
          {/* 输入行：只留输入框 + 发送/停止（豆包式，功能键全部下沉工具行）；
              P1-2：loading 时输入框不锁（可继续打字），发送键变停止键。
              T33-C2（2026-12-03）：触屏+对话窗口+语音模式且无内容 → 微信式
              「按住 说话」条替换输入框（右侧键盘图标切回打字） */}
          <div style={{ display: 'flex', alignItems: 'flex-end', padding: '4px 4px 4px 16px' }}>
            {isTouch && (agentKind === 'chat' || agentKind === 'feedback') && voiceMode && !input.trim() && !loading ? (
              <>
                <button
                  onPointerDown={hold.startRecording}
                  onPointerMove={hold.handleMove}
                  onPointerUp={hold.stopRecording}
                  onPointerCancel={hold.stopRecording}
                  aria-label="按住说话"
                  style={{
                    flex: 1, border: '1px solid var(--border)', background: 'var(--bg-tertiary)',
                    borderRadius: 10, padding: '11px 0', fontSize: 14, fontWeight: 600,
                    color: 'var(--text-secondary)', cursor: 'pointer',
                    touchAction: 'none', userSelect: 'none', fontFamily: 'inherit',
                    WebkitUserSelect: 'none', WebkitTouchCallout: 'none',
                  }}
                >按住 说话</button>
                <button onClick={() => setVoiceMode(false)} className="yuan-tip" data-tip="键盘输入" aria-label="键盘输入"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '10px 8px', display: 'flex', alignItems: 'center', justifyContent: 'center', minWidth: 40, minHeight: 40 }}>
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect width="20" height="16" x="2" y="4" rx="2" />
                    <path d="M6 8h.01" /><path d="M10 8h.01" /><path d="M14 8h.01" /><path d="M18 8h.01" />
                    <path d="M6 12h.01" /><path d="M10 12h.01" /><path d="M14 12h.01" /><path d="M18 12h.01" />
                    <path d="M6 16h12" />
                  </svg>
                </button>
              </>
            ) : (
              <>
            <textarea ref={taRef} value={input} onChange={(e) => { setInput(e.target.value); const t = e.target; t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px'; t.style.overflowY = t.scrollHeight > 200 ? 'auto' : 'hidden' }}
              onKeyDown={(e) => {
                // T36-C3 浮层键盘选择（CC 终端补全习惯）：打开时 ↑↓ 移动 /
                // Enter 选定 / Esc 清空关闭——不发消息
                if (slashActive && slashFiltered.length > 0) {
                  if (e.key === 'ArrowDown') { e.preventDefault(); setSlashIdx((i) => (i + 1) % slashFiltered.length); return }
                  if (e.key === 'ArrowUp') { e.preventDefault(); setSlashIdx((i) => (i - 1 + slashFiltered.length) % slashFiltered.length); return }
                  if (e.key === 'Enter' && !e.shiftKey) {
                    if ((e.nativeEvent as KeyboardEvent).isComposing) return
                    e.preventDefault(); pickSlash(slashFiltered[slashIdx % slashFiltered.length].name); return
                  }
                  if (e.key === 'Escape') { e.preventDefault(); setInput(''); return }
                }
                // T16 批次 2（2026-11-18）：生成中 Enter = 排队自动发送
                // （handleSend 内部排队）；「停止」按钮保留显式停止。
                // T33-C2：IME 组合态回车放行（中文输入法选词回车不误发送）
                if (e.key === 'Enter' && !e.shiftKey) {
                  if ((e.nativeEvent as KeyboardEvent).isComposing || readOnly) return
                  e.preventDefault(); handleSend()
                }
              }}
              onPaste={(e) => {
                // U1：Ctrl+V 粘贴图片/截图（通用 AI 对话方案）
                const items = e.clipboardData?.items
                if (!items) return
                const files = Array.from(items)
                  .filter((i) => i.kind === 'file')
                  .map((i) => i.getAsFile())
                  .filter((f): f is File => !!f)
                if (files.length) { e.preventDefault(); handleFiles(files) }
              }}
              placeholder={entMode ? '想聊点什么？八卦、脑洞、安利都行~'
                : agentKind === 'claude' ? '向 Claude Code 下达任务…'
                : agentKind === 'automation' ? '自动化 Agent 已下线，本窗口仅可回看历史记录'
                : '输入消息...'}
              disabled={readOnly}
              rows={1}
              style={{ flex: 1, border: 'none', outline: 'none', fontSize: 16, fontFamily: 'inherit', padding: '12px 0', background: 'transparent', resize: 'none', maxHeight: 200, overflow: 'hidden', color: 'var(--text-primary)' }}
            />
            {loading ? (
              <button onClick={onStop} title="停止生成" aria-label="停止生成"
                style={{ padding: '10px 20px', fontSize: 14, fontWeight: 600, borderRadius: 10, border: '1px solid var(--danger)', background: 'transparent', color: 'var(--danger)', cursor: 'pointer' }}
              >停止</button>
            ) : !readOnly && input.trim() ? (
              <button onClick={() => handleSend()} disabled={!currentSid}
                className="btn btn-primary"
                style={{ padding: '10px 24px', fontSize: 14, fontWeight: 600, borderRadius: 10, opacity: !currentSid ? 0.5 : 1 }}
              >发送</button>
            ) : isTouch && agentKind === 'chat' ? (
              /* 微信式：空输入+触屏 → 发送位变麦克风（单击切语音模式） */
              <button onClick={() => setVoiceMode(true)} className="yuan-tip" data-tip="语音输入" aria-label="语音输入"
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '8px 10px', display: 'flex', alignItems: 'center', justifyContent: 'center', minWidth: 44, minHeight: 44 }}>
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                  <line x1="12" x2="12" y1="19" y2="22" />
                </svg>
              </button>
            ) : (
              <button disabled className="btn btn-primary"
                style={{ padding: '10px 24px', fontSize: 14, fontWeight: 600, borderRadius: 10, opacity: 0.5 }}
              >发送</button>
            )}
              </>
            )}
          </div>
          {notice && (
            <div style={{ padding: '0 16px 6px', fontSize: 12, color: 'var(--accent)' }}>{notice}</div>
          )}
          {tip && (
            <div style={{ padding: '0 16px 6px', fontSize: 12, color: 'var(--accent)' }}>{tip}</div>
          )}
          {/* 工具行：左侧动作群（图片/语音/下载），右侧工作·娱乐 + 任务设置（2026-11-14 重构） */}
          <div className="chat-tool-row" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, padding: '0 14px 10px', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
              <input ref={fileRef} type="file" accept="image/*,.csv,.xlsx,.xls,.json" multiple hidden
                onChange={(e) => {
                  if (e.target.files) handleFiles(Array.from(e.target.files))
                  e.target.value = ''
                }}
              />
              {/* @ 面板已移除（2026-11-13 多窗口 v2 用户拍板「小元里怎么还有艾特」）：
                  智能体切换走侧边栏切换器；从主对话派活由统筹自主委派（delegate 工具），
                  或切到该智能体执行窗口直接下达 */}
              <button onClick={() => fileRef.current?.click()} className="yuan-tip chat-tool-icon-btn"
                data-tip={readOnly ? '自动化已下线，窗口只读' : '上传图片或数据集'} aria-label="上传图片或数据集"
                disabled={readOnly}
                style={{ background: 'none', border: 'none', cursor: readOnly ? 'default' : 'pointer', color: 'var(--text-muted)', padding: '7px', lineHeight: 1, opacity: readOnly ? 0.35 : 0.7, transition: 'opacity 0.15s', display: 'flex', alignItems: 'center', justifyContent: 'center', minWidth: 32, minHeight: 32 }}
                onMouseEnter={(e) => { if (!readOnly) e.currentTarget.style.opacity = '1' }}
                onMouseLeave={(e) => { if (!readOnly) e.currentTarget.style.opacity = '0.7' }}
              ><PaperclipIcon size={17} /></button>
              {/* 多窗口 P2：语音仅对话窗口——执行窗口是任务下发，无语音通话 */}
              {(agentKind === 'chat' || agentKind === 'feedback') && (
              <button onClick={onStartVoiceCall} className="yuan-tip chat-tool-icon-btn" data-tip="语音通话" aria-label="语音通话"
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '7px', lineHeight: 1, opacity: 0.7, transition: 'opacity 0.15s', display: 'flex', alignItems: 'center', justifyContent: 'center', minWidth: 32, minHeight: 32 }}
                onMouseEnter={(e) => { e.currentTarget.style.opacity = '1' }}
                onMouseLeave={(e) => { e.currentTarget.style.opacity = '0.7' }}
              >
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                  strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />
                </svg>
              </button>
              )}
              <button onClick={() => {
                const s = sessions.find(s => s.session_id === currentSid)
                downloadChat(messages, `${s?.title || 'chat'}.txt`)
              }} className="yuan-tip chat-tool-download chat-tool-icon-btn" data-tip="下载聊天记录" aria-label="下载聊天记录"
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '7px', lineHeight: 1, opacity: 0.7, transition: 'opacity 0.15s', display: 'flex', alignItems: 'center', justifyContent: 'center', minWidth: 32, minHeight: 32 }}
                onMouseEnter={(e) => { e.currentTarget.style.opacity = '1' }}
                onMouseLeave={(e) => { e.currentTarget.style.opacity = '0.7' }}
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                  strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                  <polyline points="7 10 12 15 17 10" />
                  <line x1="12" y1="15" x2="12" y2="3" />
                </svg>
              </button>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                                                        {/* 工具行右侧（2026-11-14 用户拍板「都用子页面」）：只留工作/娱乐
                  两字分段 + 设置齿轮（打开设置页浮窗——模型/推理强度/执行位置/
                  数据集全部子页面化，输入区不再堆设置） */}
              {(agentKind === 'chat' || agentKind === 'feedback') && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', border: '1px solid var(--border)', borderRadius: 999, overflow: 'hidden' }}>
                  <button onClick={() => { if (entMode) { toggleEntMode(); flashTip('已切换：工作模式') } }} aria-label="工作模式"
                    style={{ border: 'none', cursor: 'pointer', padding: '4px 12px', fontSize: 12, fontWeight: 600,
                      background: entMode ? 'transparent' : 'var(--accent-light)', color: entMode ? 'var(--text-secondary)' : 'var(--accent)', transition: 'all 0.15s',
                      ...(!entMode ? { animation: 'seg-pop 0.18s cubic-bezier(0.34, 1.56, 0.64, 1)' } : null) }}>
                    工作
                  </button>
                  <button onClick={() => { if (!entMode) { toggleEntMode(); flashTip('已切换：娱乐模式（云端直达）') } }} aria-label="娱乐模式"
                    style={{ border: 'none', cursor: 'pointer', padding: '4px 12px', fontSize: 12, fontWeight: 600,
                      background: entMode ? 'var(--accent-light)' : 'transparent', color: entMode ? 'var(--accent)' : 'var(--text-secondary)', transition: 'all 0.15s',
                      ...(entMode ? { animation: 'seg-pop 0.18s cubic-bezier(0.34, 1.56, 0.64, 1)' } : null) }}>
                    娱乐
                  </button>
                </div>
                <button ref={gearRef} onClick={() => setTaskSettingsOpen((v) => !v)} aria-label="任务设置"
                  className="yuan-tip" data-tip="任务设置（模型 / 推理强度 / 执行位置 / 数据集）"
                  style={{ border: '1px solid var(--border)', borderRadius: 999, background: 'none',
                    cursor: 'pointer', padding: '4px 10px', color: 'var(--text-secondary)',
                    display: 'flex', alignItems: 'center', gap: 4 }}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                </button>
                {/* T5 E1（2026-11-18）：任务设置四合一弹层（模型/推理/位置/数据集）；
                    移动端底部抽屉；切换即提示条 + 事件同步聊天页 */}
                {taskSettingsOpen && (
                  <TaskSettingsPopover
                    anchorRef={gearRef}
                    entMode={entMode}
                    flashTip={flashTip}
                    onInsertDataset={(ref) => setInput((p) => `${p} ${ref}`)}
                    onClose={() => setTaskSettingsOpen(false)}
                  />
                )}
              </div>
              )}
              {/* 执行窗口（CC/自动化）右侧：只读「本机执行」徽标（借鉴 Cursor 每视图
                  有明确状态标识；模型由 Agent 端固定——CC 走桥接配置、自动化固定
                  豆包 pro，网页端不提供选择避免误导） */}
              {(agentKind === 'claude' || agentKind === 'automation') && (
                <span title="执行窗口固定在本机 Agent 执行（模型由 Agent 端配置）" aria-label="本机执行"
                  style={{ fontSize: 11.5, padding: '3px 10px', borderRadius: 999,
                    border: '1px solid var(--border)', color: 'var(--text-muted)',
                    display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--success)', flexShrink: 0 }} />
                  本机执行
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
      {/* 微信式按住说话浮层（T33-C2）：纯展示（pointer-events:none），
          手势全部挂在「按住 说话」条上（pointer capture 路由） */}
      {isTouch && (agentKind === 'chat' || agentKind === 'feedback') && (
        <HoldToTalkOverlay phase={hold.phase} slideZone={hold.slideZone}
          statusText={hold.statusText} elapsed={hold.elapsed} />
      )}
    </div>
  )
}
