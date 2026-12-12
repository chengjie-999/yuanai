import { useState, useRef, useEffect, useCallback, lazy, Suspense } from 'react'
import { useNavigate } from 'react-router-dom'
import { streamChat, createSession, listSessions, ensureMainSession, deleteSession, renameSession, loadMessages, saveMessages, loadFeedback, setFeedback, reportMessage, getStoredModel, getStoredEffort, setStoredEffort, getStoredPaceMode, getStoredPaceSpeed, API_BASE, getToken, authHeaders, shareSession, shareMessage, shareCodeBlock, fetchUserPrefs, putUserPrefs, agentCalls as fetchAgentCalls, fetchFollowups, fetchAgentCwd, setAgentCwd, type AgentCwdInfo, listProjects, createProject, switchProject, type ProjectItem } from '../api'
import type { ChatMessage } from '../types'
import { senderFromTool, AGENT_CONFIG, SCRIPT_LABELS } from '../config/agents'
import { encodeMsg, newMsgId, buildHistoryWithToolContext, copyText, FENCE_OPEN_RE, FENCE_CLOSE_RE, parseStoredEnvelope, loadDraft, saveDraft } from './chat/helpers'
import { setContextSid } from './chat/ContextUsageBadge'
import Modal from './Modal'
import Sidebar from './chat/Sidebar'
import ChatView from './chat/ChatView'
import AgentTaskPanel, { type AgentCallRow } from './chat/AgentTaskPanel'
import InstallBanner from './chat/InstallBanner'
import VoiceCall from './chat/VoiceCall'
import ZoomableImage from './chat/ZoomableImage'
import { useVoiceCall } from './chat/useVoiceCall'
import { useAutoRead, setAutoReadValue, wasAutoReadTouched } from '../hooks/useAutoRead'
import { useStreamingRead } from '../hooks/useStreamingRead'
import { useStableCallback } from '../hooks/useStableCallback'  // T66-2：稳定引用回调（memo 防打穿）
import { useAnswerTone, playAnswerTone } from '../hooks/useAnswerTone'
import { useTheme } from '../contexts/ThemeContext'
import { ChevronLeftIcon, ChevronRightIcon, ArrowLeftIcon, LinkIcon, ClipboardIcon, BookIcon, FolderIcon, EditIcon, CheckIcon, XIcon, LoaderIcon, PlusIcon, ChevronDownIcon } from './icons'

// 子页面懒加载（对话内浮窗/浮层宿主，统一入口形态 2026-10-17）
const PlanPageLazy = lazy(() => import('../pages/PlanPage'))
const AgentAnalysisLazy = lazy(() => import('../pages/AgentAnalysisPage'))
const AgentKnowledgeLazy = lazy(() => import('../pages/AgentKnowledgePage'))
const MedicalLazy = lazy(() => import('../components/MedicalPage'))
const RecordsLazy = lazy(() => import('../components/CollectionRecordsPage'))
const BoardLazy = lazy(() => import('../pages/DashboardBoardPage'))
const DashboardLazy = lazy(() => import('../pages/AnalysisDashboard'))
const RfmLazy = lazy(() => import('../pages/RFMDashboard'))
const PlanetLazy = lazy(() => import('../pages/PlanetPage'))
const BillingLazy = lazy(() => import('./BillingPage'))
const WorkspaceLazy = lazy(() => import('./chat/panels/WorkspacePanel'))
const SettingsLazy = lazy(() => import('./SettingsPage'))
const MemoryLazy = lazy(() => import('../pages/MemoryPage'))  // T30 P1-9 智能体记忆（2026-12-01）
const ElementsLazy = lazy(() => import('../pages/PeriodicTablePage'))  // T43 元素周期表（2026-12-06）
const EcoLazy = lazy(() => import('../pages/EcoSimPage'))  // T44 生态模拟（2026-12-06）

// 页面路径 → 懒加载组件 + 标题（浮窗/浮层标题栏与地址栏用）
function resolvePanel(path: string): { Comp: any; props: any; title: string } | null {
  if (!path) return null
  if (path.split('?')[0] === '/settings') return { Comp: SettingsLazy, props: {}, title: '对话设置' }
  if (path.split('?')[0] === '/chat/plan') return { Comp: PlanPageLazy, props: {}, title: '计划面板' }
  if (path.split('?')[0] === '/chat/memory') return { Comp: MemoryLazy, props: {}, title: '智能体记忆' }
  if (path.startsWith('/chat/agent/dashboard/')) return { Comp: DashboardLazy, props: { sessionId: path.split('/').pop() }, title: '分析大屏' }
  if (path.startsWith('/chat/agent/board/')) return { Comp: BoardLazy, props: { boardKey: path.split('/').pop() }, title: '分析看板' }
  if (path.startsWith('/chat/agent/analysis')) return { Comp: AgentAnalysisLazy, props: {}, title: '数据分析' }
  if (path.startsWith('/chat/agent/knowledge')) return { Comp: AgentKnowledgeLazy, props: {}, title: '知识库' }
  if (path.startsWith('/chat/agent/medical')) return { Comp: MedicalLazy, props: {}, title: '医学工作台' }
  if (path.startsWith('/chat/agent/records')) return { Comp: RecordsLazy, props: {}, title: '采集记录' }
  if (path.startsWith('/chat/agent/rfm')) return { Comp: RfmLazy, props: {}, title: 'RFM 大屏' }
  if (path.startsWith('/chat/planet')) return { Comp: PlanetLazy, props: {}, title: '知识星球' }
  if (path.startsWith('/chat/billing')) return { Comp: BillingLazy, props: {}, title: '充值中心' }
  if (path.startsWith('/chat/agent/workspace')) return { Comp: WorkspaceLazy, props: {}, title: '工作台' }
  // T43-C3：?element= 深链（对话芯片/工具卡跳转直达该元素详情）
  if (path.startsWith('/chat/agent/elements')) return { Comp: ElementsLazy, props: { initialSymbol: new URLSearchParams(path.split('?')[1] || '').get('element') || '' }, title: '元素周期表' }
  // T44-C3：生态模拟（?model=/?seed=/?参数 深链由页面内部 useSearchParams 读取预填）
  if (path.startsWith('/chat/agent/eco')) return { Comp: EcoLazy, props: {}, title: '生态模拟' }
  return null
}

type SessionInfo = { session_id: string; title: string; create_time: string; update_time: string; is_main?: boolean; agent_kind?: string }

/* 兼容历史消息：路由迁移后旧路径 /agent/... 顶层已不存在（会落到兜底路由跳首页），渲染时统一补 /chat 前缀 */
function normalizePageLink(p: any): string | undefined {
  if (typeof p === 'string' && p.startsWith('/agent') && !p.startsWith('/chat')) return '/chat' + p
  return p
}

/* 历史消息解析：信封读取优先级 服务端列 > \x00META\x00 短键 > 缺省（新旧数据兼容） */
function parseHistory(history: any[]): ChatMessage[] {
  return history.map((m: any) => {
    let sender: any = undefined
    let toolCalls: any = undefined
    let reasoning: string | undefined
    let finalReasoning: string | undefined
    let pageLink: string | undefined
    let recipient: string | undefined = undefined
    let turn: number | undefined = undefined
    let msgType: any = undefined
    let error: string | undefined
    let stopped: boolean | undefined
    let htmls: string[] | undefined
    let truncated: boolean | undefined
    let windowSession: string | undefined
    let windowKind: any = undefined
    // T64（2026-12-11）：信封剥离共用 helpers.parseStoredEnvelope
    //（后台用户对话查看同款——此前后台直渲原始 content 显示乱码）
    let content = m.content || ''
    const stored = parseStoredEnvelope(content)
    content = stored.content
    {
      const meta = stored.meta
      sender = meta.s; toolCalls = meta.t; reasoning = meta.r
      finalReasoning = meta.fr
      pageLink = normalizePageLink(meta.p)
      recipient = meta.rp; turn = meta.tn; msgType = meta.ty
      if (meta.e) error = meta.e
      if (meta.sp) stopped = true
      if (meta.h) htmls = meta.h
      if (meta.tr) truncated = true
      // 多窗口 #16：委派任务卡摘要 → 执行窗口会话引用
      if (meta.w) windowSession = meta.w
      if (meta.wk) windowKind = meta.wk
    }
    // 服务端列（迁移 0014 后）优先于 META 短键
    if (m.sender) sender = m.sender
    if (m.recipient) recipient = m.recipient
    if (m.turn) turn = m.turn
    if (m.type) msgType = m.type
    return { role: m.role, content, images: m.images, sender, toolCalls,
             reasoning, finalReasoning, pageLink, recipient, turn, msgType, error, stopped, htmls, truncated,
             windowSession, windowKind, msg_id: m.msg_id || undefined,
             create_time: m.create_time || undefined }
  })
}

export default function ChatPage() {
  // T46（2026-12-07）：页内链接统一 SPA 导航——整页刷新会杀掉在途流式请求
  // （后端已解耦兜底，但 SPA 切换零损失更彻底）
  const navigate = useNavigate()
  const [sessions, setSessions] = useState<SessionInfo[]>([])
  const [currentSid, setCurrentSid] = useState<string>('')
  // 上下文用量徽标（2026-11-06）：当前会话 id 写入模块级 store → 顶栏徽标
  // 跟随会话切换刷新
  useEffect(() => { setContextSid(currentSid) }, [currentSid])
  // 挂载失败兜底（2026-10-22 欢迎页移除后：加载中不再闪欢迎页，接口异常给重试框）
  const [initFailed, setInitFailed] = useState(false)
  // sweep 审查修复：历史加载失败态（区别于空会话）——阻断发送防全量替换清历史
  const [loadFailed, setLoadFailed] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  // T64（2026-12-11）：输入框草稿 per-session——input 内容所属会话（草稿键）。
  // 切换瞬间 setCurrentSid 先生效、input 还是旧会话内容，效应若按 currentSid
  // 落盘会把旧会话内容写进新会话草稿——故以 owner ref 对齐，只在两者一致时保存
  const inputOwnerSidRef = useRef('')
  useEffect(() => {
    if (currentSid && inputOwnerSidRef.current === currentSid) saveDraft(currentSid, input)
  }, [input, currentSid])
  const [loading, setLoading] = useState(false)
  const [model, setModel] = useState(getStoredModel)
  // 模型/推理强度选择已子页面化（2026-11-14）：状态仅供发送链路读取，
  // 设置页写 localStorage 后由挂载/事件同步
  useEffect(() => {
    const onModelChanged = () => {
      try {
        const v = localStorage.getItem('selectedModel')
        if (v) setModel(v)
      } catch { /* 忽略 */ }
    }
    window.addEventListener('yuan-model-changed', onModelChanged)
    return () => window.removeEventListener('yuan-model-changed', onModelChanged)
  }, [])
  const [sidebarOpen, setSidebarOpen] = useState(() => typeof window !== 'undefined' && window.innerWidth > 768)
  const [isMobile, setIsMobile] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 768)
  // 微信内置浏览器提示（2026-10-29）：其 SSE 流式兼容差导致长回复截断——
  // 提示一次（localStorage 记录），引导用系统浏览器打开
  const [wxTip, setWxTip] = useState(() => {
    try {
      const isWx = /MicroMessenger/i.test(navigator.userAgent)
      return isWx && localStorage.getItem('wxTipSeen') !== '1'
    } catch { return false }
  })
  const dismissWxTip = () => {
    try { localStorage.setItem('wxTipSeen', '1') } catch { /* 忽略 */ }
    setWxTip(false)
  }
  const [images, setImages] = useState<string[]>([])
  const [expandedImage, setExpandedImage] = useState<string | null>(null)
  // 聊天模式（内部自动切换，不再暴露下拉框——微信式群聊由 @指定接管）：
  // local=本地统筹 Agent（默认）→ 本地离线时自动落 cloud；claude 模式已并入 @Claude Code
  const [chatMode, setChatMode] = useState<'local' | 'cloud' | 'claude'>('local')
  // 娱乐模式（E1）：work 现状 / entertainment 纯云端陪伴式对话——localStorage 持久化；
  // 开启时强制云端（chat_mode=entertainment 后端跳过 Agent 桥接），@指定与聊天模式不可用
  const [entMode, setEntMode] = useState(() => {
    try { return localStorage.getItem('entertainmentMode') === '1' } catch { return false }
  })
  // N3 云端/本地三态（2026-11-06）：auto=本机优先离线回退 / cloud=强制云端 / local=强制本机
  const [chatBackend, setChatBackendState] = useState<'auto' | 'cloud' | 'local'>(() => {
    try { const v = localStorage.getItem('chatBackend'); return v === 'cloud' || v === 'local' ? v : 'auto' } catch { return 'auto' }
  })
  const chatBackendRef = useRef<'auto' | 'cloud' | 'local'>('auto')
  chatBackendRef.current = chatBackend
  const setChatBackend = (v: 'auto' | 'cloud' | 'local') => {
    setChatBackendState(v)
    try { localStorage.setItem('chatBackend', v) } catch { /* 忽略 */ }
  }
  // 设置页（子页面）切执行位置后同步状态（2026-11-14 子页面化）
  useEffect(() => {
    const onBackendChanged = () => {
      try {
        const v = localStorage.getItem('chatBackend')
        if (v === 'cloud' || v === 'local' || v === 'auto') setChatBackendState(v)
      } catch { /* 忽略 */ }
    }
    window.addEventListener('yuan-backend-changed', onBackendChanged)
    return () => window.removeEventListener('yuan-backend-changed', onBackendChanged)
  }, [])
  const prevChatModeRef = useRef<'local' | 'cloud' | 'claude'>('local')
  const toggleEntMode = async () => {
    const next = !entMode
    // 审查修复：切娱乐模式前先退出执行窗口——用户取消切换则整个不进入
    // （此前先置 entMode 再切窗，guard 取消后切换器已隐藏、困在执行窗口）
    if (next && (agentKindRef.current === 'claude' || agentKindRef.current === 'automation')) {
      const ok = await handleSwitchKind('chat')
      if (!ok) return
    }
    setEntMode(next)
    try { localStorage.setItem('entertainmentMode', next ? '1' : '0') } catch { /* 忽略 */ }
    if (next) {
      prevChatModeRef.current = chatMode
      setChatMode('cloud')
      setTargetAgent('')  // 娱乐模式不委派，清掉残留定向
    } else {
      setChatMode(prevChatModeRef.current || 'local')
    }
  }
  // 多智能体窗口 P1（2026-11-13）：当前窗口类型——chat=对话窗口（小元），
  // claude/automation=执行窗口（独立上下文+会话，受统筹监控领导）；
  // feedback（T53 2026-12-09）=问题反馈窗口，对话语义与 chat 相同（云端流）
  const [agentKind, setAgentKind] = useState<'chat' | 'claude' | 'automation' | 'feedback'>('chat')
  const agentKindRef = useRef<'chat' | 'claude' | 'automation' | 'feedback'>('chat')
  agentKindRef.current = agentKind
  // T30 P1-7（2026-12-01）：Agent View——该 agent 全部通话任务（agent_calls
  // 跨会话，15s 轮询）；attach 过滤=窗口只显示该通话的指令块+执行卡
  const [agentCalls, setAgentCalls] = useState<AgentCallRow[]>([])
  const [taskPanelOpen, setTaskPanelOpen] = useState(false)
  const [filterTaskId, setFilterTaskId] = useState('')
  const [filterGoal, setFilterGoal] = useState('')
  // T59-C2 候选区轻提示（T6-P1 落输入区上方，2026-12-10 拍板 D2 改气泡下轻提示
  // 「要不要存成笔记？」）：本会话 pending 候选数 >0 时最后一条气泡下方小字条
  const [noteHint, setNoteHint] = useState(0)
  // 轻提示轮询序列号：新发送/切会话 +1，旧轮询命中即作废（防串会话展示）
  const hintPollSeqRef = useRef(0)
  // T3 任务卡双流（2026-11-21）：本轮流中委派实时状态（task_event 驱动）——
  // 指示条按智能体分组展示「CC/自动化 执行中」；T30 P0-5：携带 task_id/阶段/
  // 进度（指示条显示阶段与百分比）
  type LiveCall = { task_id: string; status: string; phase: string; progress: { current?: number; total?: number; percent?: number } | null }
  const [liveDelegates, setLiveDelegates] = useState<Record<string, LiveCall>>({})
  // T30 P0-5（2026-11-30）：终态 task_event 暂存 → 流结束统一追加摘要卡
  //（排在最终回答之后；msg_id="n"+task_id 与服务端注入同 id，保存天然幂等）
  const pendingCallNotesRef = useRef<any[]>([])

  // T59-C2：进入/切换会话时查一次本会话 pending 候选数（上次对话生成的候选
  // 在此刻已就绪，直接亮气泡下轻提示）；执行窗口不查（候选只在对话窗口生成）
  useEffect(() => {
    hintPollSeqRef.current += 1
    if (!currentSid || agentKind !== 'chat') { setNoteHint(0); return }
    setNoteHint(0)
    let alive = true
    fetch(`${API_BASE}/planet/candidates?status=pending&session_id=${currentSid}`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (alive) setNoteHint(d?.items?.length || 0) })
      .catch(() => {})
    return () => { alive = false }
  }, [currentSid, agentKind])
  // 每窗口记住最后打开的会话：切换回来落回原会话（localStorage 持久化）
  const [lastSidByKind, setLastSidByKind] = useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem('agentLastSid') || '{}') } catch { return {} }
  })
  const lastSidByKindRef = useRef(lastSidByKind)
  lastSidByKindRef.current = lastSidByKind
  const saveLastSid = (kind: string, sid: string) => {
    setLastSidByKind((prev) => {
      const next = { ...prev, [kind]: sid }
      try { localStorage.setItem('agentLastSid', JSON.stringify(next)) } catch { /* 存储受限，仅本次会话 */ }
      return next
    })
  }
  // @指定智能体（群聊式定向委派；空 = 统筹自行路由；发送后自动复位）
  const [targetAgent, setTargetAgent] = useState('')
  const targetAgentRef = useRef('')
  targetAgentRef.current = targetAgent
  // 长任务小窗：sessionId → 固定定向智能体（该会话内消息持久定向，不占主对话）
  const [dmTargets, setDmTargets] = useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem('dmTargets') || '{}') } catch { return {} }
  })
  const dmTargetsRef = useRef(dmTargets)
  dmTargetsRef.current = dmTargets
  // 重新生成只替换本条气泡：其后消息暂存，流结束后按原序回挂（2026-10-25 修复——
  // 此前截断其后所有消息 = 静默数据丢失）
  const pendingAfterRef = useRef<{ sid: string; index: number; after: ChatMessage[] } | null>(null)
  // #30：编辑重发截断的被删消息 id（发送落库时显式删除——替代全量替换的隐式截断）
  const pendingDeletedIdsRef = useRef<string[]>([])
  const saveDmTarget = (sid: string, target: string) => {
    setDmTargets((prev) => {
      const next = target ? { ...prev, [sid]: target } : { ...prev }
      try { localStorage.setItem("dmTargets", JSON.stringify(next)) } catch { /* 存储受限，仅本次会话 */ }
      return next
    })
  }
  // 推理强度：localStorage 持久化（设置页子页面写），仅对 DeepSeek 系列生效
  const [effort, setEffortState] = useState<'low' | 'medium' | 'high'>(getStoredEffort())
  // 设置页切推理强度后同步状态（2026-11-14 子页面化）
  useEffect(() => {
    const onEffortChanged = () => {
      try {
        const v = localStorage.getItem('reasoningEffort')
        if (v === 'low' || v === 'medium' || v === 'high') setEffortState(v)
      } catch { /* 忽略 */ }
    }
    window.addEventListener('yuan-effort-changed', onEffortChanged)
    return () => window.removeEventListener('yuan-effort-changed', onEffortChanged)
  }, [])
  const [localOnline, setLocalOnline] = useState(false)
  const [claudeOnline, setClaudeOnline] = useState(false)
  // T57（2026-12-09）：有没有本地设备（在线+离线绑定均算）——侧栏提示分流用
  const [hasLocalDevice, setHasLocalDevice] = useState(false)
  // T30 P1-6（2026-11-30）：本地 agent 动态清单（/agent/status 用户侧注册表）
  // + 统筹待审批红点计数——侧栏智能体清单数据源（能力声明/在线/红点）
  const [localAgents, setLocalAgents] = useState<any[]>([])
  const [pendingApprovalCount, setPendingApprovalCount] = useState(0)
  const [statusKnown, setStatusKnown] = useState(false)
  // P3-5 执行观测面进对话（2026-11-09）：电脑执行状态 15s 轮询——
  // 愿景「手机看电脑在干什么」的对话内闭环（执行中/卡死/空闲 + 最近活动）
  const [ccActivity, setCcActivity] = useState<{ online: boolean; agent_name: string; latest: { message: string; detail: string; ts?: number; time: string } | null; age_s?: number } | null>(null)
  // 多窗口 P3：CC 执行中判定（活动心跳 <60s 且处于工具/思考态）——
  // 「后台执行中」指示条按智能体分组展示
  const ccBusy = claudeOnline && ccActivity?.age_s != null && ccActivity.age_s < 60
    && /工具调用|思考中|等待审批/.test(ccActivity?.latest?.message || '')
  // T37 C1（2026-12-04）：CC 工作目录（cwd 条）——进入 CC 窗口拉取（30s 前端
  // 缓存），SSE cwd 事件每轮会话刷新；切换编辑态（桌面行内 / 手机弹层共用）
  const [ccCwd, setCcCwd] = useState<AgentCwdInfo | null>(null)
  const [cwdEditing, setCwdEditing] = useState(false)
  const [cwdInput, setCwdInput] = useState('')
  const [cwdBusy, setCwdBusy] = useState(false)
  // T56（2026-12-09）：项目工作台——CC 窗口项目选择（当前项目 chip + 下拉 +
  // 新建弹层；CC 会话按当前项目过滤）。currentProjectId 默认取最近项目；
  // 打开属于其他项目的会话时自动跟随
  const [projects, setProjects] = useState<ProjectItem[]>([])
  const [currentProjectId, setCurrentProjectId] = useState<number | null>(null)
  const currentProjectIdRef = useRef<number | null>(null)
  currentProjectIdRef.current = currentProjectId
  const [projectMenuOpen, setProjectMenuOpen] = useState(false)
  const [projectCreateOpen, setProjectCreateOpen] = useState(false)
  const [newProjectName, setNewProjectName] = useState('')
  const [projectBusy, setProjectBusy] = useState(false)
  const currentProject = projects.find((p) => p.id === currentProjectId && p.status === 'active') || null
  const activeProjects = projects.filter((p) => p.status === 'active')
  const handleSelectProject = async (p: ProjectItem) => {
    setProjectMenuOpen(false)
    if (p.id === currentProjectIdRef.current) return
    setProjectBusy(true)
    try {
      // 本机目录切换（WS）：Agent 离线时报错，本地选择仍生效——
      // 发消息时由云端解析目录 + 本机 ensure_project 兜底
      try {
        const r = await switchProject(p.id)
        if (r.ok) fetchAgentCwd().then((info) => setCcCwd(info))  // cwd 条跟随刷新
      } catch (e: any) {
        window.alert(`已选项目「${p.name}」，但本机目录切换未生效：${e.message || e}。本机 Agent 上线后发送消息时自动完成。`)
      }
      setCurrentProjectId(p.id)
    } finally {
      setProjectBusy(false)
    }
  }
  const handleCreateProject = async () => {
    const name = newProjectName.trim()
    if (!name || projectBusy) return
    setProjectBusy(true)
    try {
      const { project, duplicate, machine } = await createProject(name)
      setProjects((prev) => [project, ...prev.filter((x) => x.id !== project.id)])
      setProjectCreateOpen(false)
      setNewProjectName('')
      if (duplicate) {
        window.alert(`项目「${project.name}」已存在，已为你选中。`)
      } else if (!machine.ready) {
        window.alert(`项目「${project.name}」已创建。本机 Agent 离线——首次在此项目发消息时自动创建文件夹。`)
      } else {
        window.alert(`项目「${project.name}」已创建，文件夹就绪：${machine.path}`)
      }
      // 自动切换：本机在线则 WS 切换；离线仅本地选中（消息时兜底）
      try { await switchProject(project.id) } catch { /* 离线由消息兜底 */ }
      fetchAgentCwd().then((info) => setCcCwd(info))
      setCurrentProjectId(project.id)
    } catch (e: any) {
      window.alert(e.message || '创建失败，请重试')
    } finally {
      setProjectBusy(false)
    }
  }
  useEffect(() => {
    if (agentKind !== 'claude') return
    let alive = true
    fetchAgentCwd().then((info) => { if (alive) setCcCwd(info) })
    return () => { alive = false }
  }, [agentKind])
  const handleCwdSet = async () => {
    const path = cwdInput.trim()
    if (!path) return
    setCwdBusy(true)
    try {
      const info = await setAgentCwd(path)
      setCcCwd(info)
      if (info.ok) setCwdEditing(false)
      else setCwdInput(info.detail || '切换失败')
    } finally {
      setCwdBusy(false)
    }
  }
  useEffect(() => {
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/chat/cc-activity`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        })
        if (!res.ok) return
        setCcActivity(await res.json())
      } catch { /* 静默：观测面降级不影响对话 */ }
    }
    poll()
    const t = setInterval(poll, 15000)
    return () => clearInterval(t)
  }, [])
  // 多端同步 P0-1（2026-11-09）：当前会话增量轮询——对端设备发的新消息
  // 15s（+ 窗口聚焦/切回立即一次）尾部合入；有进行中 SSE 流时跳过（不打断
  // 本地流式态）；只追加不缩减（对端编辑/重发等缩量场景等手动切会话刷新，
  // 避免误删本端未落库的瞬时气泡如小窗问候语）
  const pollMsgSigRef = useRef<{ sid: string; count: number; tail: string } | null>(null)
  const syncPoll = useCallback(async () => {
    const sid = sidRef.current
    if (!sid || streamRef.current) return  // 流式进行中不合并
    try {
      const history = await loadMessages(sid)
      // T23-P1：await 后复核——期间用户可能切会话（sid 变了，合入串会话）
      // 或新流已开（合入打断流式态）
      if (sidRef.current !== sid || streamRef.current) return
      if (!history) return  // 加载失败（网络/500）：本轮跳过，下轮再试
      const tailMsg = history[history.length - 1]
      const sig = { sid, count: history.length, tail: String(tailMsg?.content || '') }
      const prev = pollMsgSigRef.current
      const local = messagesRef.current
      if (prev && prev.sid === sid && prev.count === sig.count && prev.tail === sig.tail) {
        return  // 指纹一致：无新增
      }
      pollMsgSigRef.current = sig
      if (history.length > local.length) {
        // 对端追加：按 msg_id 全量去重合入（2026-11-18 修复「整段对话重复 12 遍」：
        // 此前按条数切片 history.slice(local.length)——库里一旦存在重复副本，
        // 全部副本被当新消息合入本地，下一轮保存又整段重插，副本指数放大）；
        // 旧数据无 id 时退回按「角色+内容」去重（内容级误杀概率低，可接受）
        const localIds = new Set(local.map((m) => m.msg_id).filter(Boolean))
        const localSig = new Set(local.map((m) => `${m.role}|${(m.content || '').slice(0, 200)}`))
        const fresh = parseHistory(history).filter((m) =>
          m.msg_id ? !localIds.has(m.msg_id)
            : !localSig.has(`${m.role}|${(m.content || '').slice(0, 200)}`))
        if (fresh.length) {
          setMessages([...local, ...fresh])
          setAutoReadTick((t) => t + 1)  // 自动朗读联动（新消息到达即播）
        }
      }
    } catch { /* 静默：同步失败下轮再试 */ }
  }, [])
  useEffect(() => {
    const onFocus = () => { syncPoll() }
    const onVis = () => { if (!document.hidden) syncPoll() }
    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVis)
    const t = setInterval(syncPoll, 15000)
    return () => {
      clearInterval(t)
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [syncPoll])
  // Claude Code 桥接待审批命令
  const [pendingApproval, setPendingApproval] = useState<{ decision_id: string; tool_name: string; command: string; claude: boolean } | null>(null)
  // 消息点赞（下标 → 已赞）与修改编辑态（消息下标，null = 非编辑态）
  // #30：反馈键=msg_id（字符串）或下标回退——统一 string 键
const [feedback, setFeedbackState] = useState<Record<string, { liked: boolean; disliked: boolean }>>({})
  // 自动朗读（默认开启，与顶部栏喇叭/设置页开关共享 useAutoRead 同步）
  const autoRead = useAutoRead()
  const autoReadRef = useRef(autoRead)
  autoReadRef.current = autoRead
  // 流式同步朗读（2026-11-26）：主对话云端小元边生成边读
  // 揭示随播放（2026-12-12 用户报「朗读和生成依旧没同步」）：每段音频开播时
  // 补揭示该段文本到 feed 时锚定的气泡（noFeed——文字只进显示不进朗读引擎，
  // 防重新喂读循环；msgIdx——委托换泡后旧气泡文本仍回旧气泡不串位）
  const streamingRead = useStreamingRead('orchestrator', useCallback((text: string, msgIdx?: number) => {
    revealRef.current?.(text, true, msgIdx)
  }, []),
  // 自然播完收尾：done 收尾（落库/loading 复位）延迟到播放完成——落库内容
  // =揭示后全量，防「落库空回复→刷新丢失」；stop 打断不触发（调用方收尾）
  useCallback(() => {
    const p = paceRef.current
    const fin = p.finish
    if (!fin) return
    p.finish = null
    p.replay = false
    p.revealed = false
    p.closing = false
    fin()
  }, []))
  // 多端同步 P1（2026-11-09）：偏好上云——挂载拉服务端覆盖本地，之后变更回写。
  // prefsReadyRef 防默认值在服务端偏好到达前把服务端冲掉
  const prefsReadyRef = useRef(false)
  useEffect(() => {
    (async () => {
      const prefs = await fetchUserPrefs()
      if (prefs.entertainmentMode === '0' || prefs.entertainmentMode === '1') {
        setEntMode(prefs.entertainmentMode === '1')
        try { localStorage.setItem('entertainmentMode', prefs.entertainmentMode) } catch { /* 忽略 */ }
      }
      if (prefs.chatBackend === 'auto' || prefs.chatBackend === 'cloud' || prefs.chatBackend === 'local') {
        setChatBackend(prefs.chatBackend)
      }
      if (prefs.autoRead === '0' || prefs.autoRead === '1') {
        // 2026-11-25 修复「不持久化」竞态：用户已手动切换过 → 不覆盖
        //（此前 fetch 慢于用户操作时，服务端旧值把用户刚开的开关冲掉）
        if (!wasAutoReadTouched()) setAutoReadValue(prefs.autoRead === '1')
      }
      // @ 粘性定向已退役（多窗口 v2，2026-11-13）：只回填执行窗口定向映射
      const server = prefs.dmTargets
      if (server && typeof server === 'object' && !Array.isArray(server)) {
        setDmTargets((prev) => {
          const next = { ...prev, ...server }  // 服务端条目覆盖本地同名会话
          try { localStorage.setItem('dmTargets', JSON.stringify(next)) } catch { /* 忽略 */ }
          return next
        })
      }
      prefsReadyRef.current = true
    })()
    // 仅挂载执行一次
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  // 变更回写（fire-and-forget；prefsReady 之后才写）
  useEffect(() => { if (prefsReadyRef.current) putUserPrefs({ entertainmentMode: entMode ? '1' : '0' }) }, [entMode])
  useEffect(() => { if (prefsReadyRef.current) putUserPrefs({ chatBackend }) }, [chatBackend])
  useEffect(() => { if (prefsReadyRef.current) putUserPrefs({ autoRead: autoRead ? '1' : '0' }) }, [autoRead])
  useEffect(() => { if (prefsReadyRef.current) putUserPrefs({ dmTargets }) }, [dmTargets])
  // 回答完成提示音（U5，默认开启，设置页可关）
  const answerTone = useAnswerTone()
  // 模型自主界面联动（2026-10-22）：set_theme 工具 → 后端 theme_event → 主题切换
  const { setTheme: applyTheme } = useTheme()
  const [autoReadTick, setAutoReadTick] = useState(0)
  const feedbackPendingRef = useRef<Set<string>>(new Set())
  const [editingIndex, setEditingIndex] = useState<number | null>(null)
  // 发送计数：每次发送/修改重发 +1，ChatView 据此无条件滚底并恢复跟随
  const [sendTick, setSendTick] = useState(0)
  const messagesRef = useRef(messages)
  messagesRef.current = messages
  const sidRef = useRef(currentSid)
  sidRef.current = currentSid
  const loadingRef = useRef(loading)
  loadingRef.current = loading
  // U5 回答完成提示音：生成结束（loading 翻转）且有实际回答内容时响一声
  const prevLoadingRef = useRef(loading)
  useEffect(() => {
    const wasLoading = prevLoadingRef.current
    prevLoadingRef.current = loading
    if (!wasLoading || loading || !answerTone) return
    const last = messagesRef.current[messagesRef.current.length - 1]
    if (last && last.role === 'assistant' && last.content) playAnswerTone()
  }, [loading, answerTone])
  // 在途流（P1-1 停止生成/会话切换守卫）：sid + AbortController
  const streamRef = useRef<{ sid: string; controller: AbortController } | null>(null)
  // 生成中消息排队（T16 批次 2，2026-11-18）：loading 时 Enter 排队而非停止
  // （「停止」按钮保留显式停止）；队列上限 5 条，流完成/停止后链式自动发送，
  // 切会话清空（openSession 统一清，防串会话）；drain 防重入守卫。
  // voiceMsgId 透传：语音转录已落库的 msg_id 必须复用（单一写路径契约——
  // 排队时重新生成 id 会把转录二次落库）
  const pendingSendQueueRef = useRef<{ text: string; images?: string[]; voiceMsgId?: string }[]>([])
  const queueDrainingRef = useRef(false)
  // 思考时长计时起点（2026-11-06）：发送时刻 → 首个回答 token 的间隔 =
  // 模型思考+工具执行时长，消息脚注展示（Claude Code 风格）
  const thinkingStartRef = useRef(0)
  // 会话加载序号（2026-10-19）：快速切换会话时丢弃迟到响应
  const loadSeqRef = useRef(0)
  // 轻提示（handleSend 静默 return 反馈，2s 自动消失）
  const [notice, setNotice] = useState('')
  const noticeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const flashNotice = (text: string) => {
    setNotice(text)
    if (noticeTimerRef.current) clearTimeout(noticeTimerRef.current)
    noticeTimerRef.current = setTimeout(() => setNotice(''), 2000)
  }
  // ---- T33-C3 流式节奏层（2026-12-03）+ T37-C4 节奏 v2（2026-12-04）----
  // 根因：全链路已是逐 token 流式，但前端渲染粒度=网络到达粒度（几十 token
  // 一坨刷出）+ React 合批——「一大段一大段、生成像倒豆子」的观感来源。
  // 节奏队列把 token 先收进缓冲按速揭示；T37-C4 用户拍板改「拿全后重放」：
  // done 前 token 只进缓冲不揭示（首字延迟=完整生成时间，用户拍板接受的
  // 代价），done/stop/error 后按阅读速度逐字揭示（默认 8 字/秒，0.5x–2x
  // 可调，设置页本地持久化）；旧「边到边 30 字/秒」保留可选项。T47 围栏
  // 感知：代码围栏（```/~~~）整块即时揭示——只减速文字、不减速代码。
  // 揭示回调 revealRef 每轮流式专用（makeStreamHandlers 里设置，闭包持有该轮
  // currentSender/朗读条件），揭示同时同步 messagesRef（done 收尾同任务内读得到）。
  const paceRef = useRef({ buf: '', raf: null as number | null, timer: null as ReturnType<typeof setTimeout> | null, last: 0, acc: 0, revealed: false, replay: false, closing: false, finish: null as (() => void) | null, fence: false, hadToken: false })
  const revealRef = useRef<((text: string, noFeed?: boolean, msgIdx?: number) => void) | null>(null)
  // 本流是否为 CC/定向窗口流（makeStreamHandlers 闭包量 ref 化）——朗读同步
  // 条件与 revealRef 的 feed 条件必须同口径
  const noOrchResetRef = useRef(false)
  // 引擎函数被在途流的 onEvent 闭包持有（send 时渲染的实例）——模式/速度
  // 走 ref（设置页与聊天页不同路由，改完回聊天页重挂载即生效）
  const paceModeRef = useRef<'replay' | 'stream'>(getStoredPaceMode())
  const paceSpeedRef = useRef<number>(paceModeRef.current === 'stream' ? 30 : 8 * getStoredPaceSpeed())
  // 停止重放期间揭示不喂朗读（保持 2026-11-26 拍板「停止打断流式朗读」）
  const paceSilentRef = useRef(false)

  const paceReset = () => {
    const p = paceRef.current
    if (p.raf != null) { cancelAnimationFrame(p.raf); p.raf = null }
    if (p.timer != null) { clearTimeout(p.timer); p.timer = null }
    p.buf = ''
    p.acc = 0
    p.revealed = false
    p.replay = false
    p.closing = false
    p.finish = null
    p.fence = false
    // 本轮流是否已收到 token 事件——done 的 display_content 兜底入队
    // 只允许在「全程无 token」的流里生效（否则同步路径把兜底内容与
    // 缓冲中的 token 拼成双份，2026-12-12 用户报「气泡内容重复两遍」）
    p.hadToken = false
    paceSilentRef.current = false
  }

  // 重放揭示完的收尾：消费 finish（done/error/stop 的收尾体），清 closing 让位下一轮
  const paceSettle = () => {
    const p = paceRef.current
    if (!p.finish) return
    const fin = p.finish
    p.finish = null
    p.replay = false
    p.revealed = false
    p.closing = false
    fin()
  }

  // T47（2026-12-07 用户报「写代码时不用减慢」）：围栏感知揭示——围栏内/围栏
  // 开头时整块即时揭示（文字按阅读速度、代码不减速），闭围栏行=只有围栏符与
  // 空白（"```python" 这类代码示例行不算闭合，与渲染口径一致）。返回 true=
  // 本 tick 已消费内容，调用方按自身节奏重排下一 tick；false=下一步是文字
  const paceFenceReveal = (p: typeof paceRef.current): boolean => {
    if (p.fence) {
      // 围栏内：找闭围栏行，闭前代码连同闭合行一次即时揭示
      const cm = p.buf.match(FENCE_CLOSE_RE)
      if (cm && cm.index != null) {
        const chunk = p.buf.slice(0, cm.index + cm[0].length)
        p.buf = p.buf.slice(cm.index + cm[0].length)
        p.fence = false
        revealRef.current?.(chunk)
        return true
      }
      // 未闭合：已到内容全为代码——即时全部揭示（replay=畸形围栏终态；
      // stream=代码随到随显，后续 token 到达再触发 tick 继续即时揭示）
      const chunk = p.buf
      p.buf = ''
      revealRef.current?.(chunk)
      return true
    }
    // 围栏开头：开围栏行+代码+闭合行一次即时揭示（stream 下闭合未到时先
    // 揭示已到部分，fence 保持，后续 token 走上一分支）
    const om = p.buf.match(FENCE_OPEN_RE)
    if (om && om.index === 0) {
      p.fence = true
      const body = p.buf.slice(om[0].length)
      const cm = body.match(FENCE_CLOSE_RE)
      if (cm && cm.index != null) {
        const chunk = p.buf.slice(0, om[0].length + cm.index + cm[0].length)
        p.buf = p.buf.slice(om[0].length + cm.index + cm[0].length)
        p.fence = false
        revealRef.current?.(chunk)
        return true
      }
      const chunk = p.buf
      p.buf = ''
      revealRef.current?.(chunk)
      return true
    }
    return false
  }

  // 朗读同步路径判定（2026-12-12 用户报「朗读和生成依旧没同步」→ 揭示随播放）：
  // 与 revealRef 的 feed 条件同口径（autoRead + 主对话统筹 + 云端 + 非静默）——
  // 条件成立时节奏层对文字只喂不揭示，揭示由朗读引擎播放回调驱动（文字随语音出现）
  const syncReadOn = () => autoReadRef.current && agentKindRef.current === 'chat'
    && !noOrchResetRef.current && chatBackendRef.current !== 'local' && !paceSilentRef.current

  // 同步路径：剩余缓冲全部喂朗读引擎（feed 内部按句切段 + FORCE_CUT 90 字），
  // 围栏块即时揭示（代码不减速，T47）；feed 段不跨越围栏符（按围栏起点切）。
  // feed 带当前末气泡下标锚定（播放揭示回原气泡；换泡 flush 已先行喂走旧文本）
  const syncFeedAll = () => {
    const p = paceRef.current
    const idx = messagesRef.current.length - 1
    while (p.buf) {
      if (paceFenceReveal(p)) continue
      const om = p.buf.match(FENCE_OPEN_RE)
      if (om && om.index != null && om.index > 0) {
        streamingRead.feed(p.buf.slice(0, om.index), idx)
        p.buf = p.buf.slice(om.index)
        continue
      }
      streamingRead.feed(p.buf, idx)
      p.buf = ''
    }
  }

  const paceTick = () => {
    const p = paceRef.current
    p.raf = null
    const now = performance.now()
    const elapsed = now - p.last
    p.last = now
    if (!p.buf) return
    // 揭示随播放（2026-12-12）：同步路径文字只喂 TTS 不揭示（围栏仍即时揭示）
    if (syncReadOn()) { syncFeedAll(); return }
    // T47：围栏内/围栏开头——代码整块即时揭示
    if (paceFenceReveal(p)) {
      if (p.buf) p.raf = requestAnimationFrame(paceTick)
      return
    }
    // T47 二次反馈（2026-12-07 用户要求「朗读的速度与文字生成的速度一致」）：
    // 流式自动朗读进行中且待朗读积压超过阈值 → 揭示让位等 TTS 消费（文字
    // 出现与朗读同速；围栏分支在前——代码不喂 TTS 无需等待）；
    // last 归零防积压期间攒下的 elapsed 一次补块爆发
    if (streamingRead.activeRef.current && streamingRead.pendingCharsRef.current > 30) {
      p.last = performance.now()
      p.raf = requestAnimationFrame(paceTick)
      return
    }
    // 时间比例 30 字/秒：40ms tick ≈1 字；掉帧/后台节流按实耗自动补块
    const n = Math.max(1, Math.floor(30 * elapsed / 1000))
    // T47：步长切到围栏起点为止——防把围栏符打散（下一 tick 走围栏分支）
    const om = p.buf.match(FENCE_OPEN_RE)
    const step = om && om.index != null && om.index > 0 ? Math.min(n, om.index) : n
    const chunk = p.buf.slice(0, step)
    p.buf = p.buf.slice(step)
    revealRef.current?.(chunk)
    if (p.buf) p.raf = requestAnimationFrame(paceTick)
  }

  // T37-C4 重放 tick（setTimeout 40ms，后台标签节流也走到终点）：acc 累积
  // 时间比例，慢速下帧间隔不足一字时挂起等攒够（8 字/秒=每 125ms 一字）；
  // T47：围栏内/围栏开头代码整块即时揭示（重放同样不减速代码）
  const paceReplayTick = () => {
    const p = paceRef.current
    p.timer = null
    const now = performance.now()
    p.acc += now - p.last
    p.last = now
    if (!p.buf) { paceSettle(); return }
    // 揭示随播放（2026-12-12）：同步路径文字只喂 TTS 不揭示（围栏仍即时揭示）；
    // 收尾（p.finish）延迟到播放完成——onFinishAll 消费，落库内容=揭示后全量
    if (syncReadOn()) { syncFeedAll(); streamingRead.finish(); return }
    if (paceFenceReveal(p)) {
      if (p.buf) { p.timer = setTimeout(paceReplayTick, 40); return }
      paceSettle()
      return
    }
    // T47 二次反馈：同速门控（同 paceTick；acc 清零防等待期间攒下的步长一次爆发）
    if (streamingRead.activeRef.current && streamingRead.pendingCharsRef.current > 30) {
      p.acc = 0
      p.last = performance.now()
      p.timer = setTimeout(paceReplayTick, 40)
      return
    }
    const step = Math.floor(p.acc * paceSpeedRef.current / 1000)
    if (step < 1) { p.timer = setTimeout(paceReplayTick, 40); return }
    p.acc -= (step * 1000) / paceSpeedRef.current
    // T47：步长切到围栏起点为止——防把围栏符打散（下一 tick 走围栏分支）
    const om = p.buf.match(FENCE_OPEN_RE)
    const cut = om && om.index != null && om.index > 0 ? Math.min(step, om.index) : step
    const chunk = p.buf.slice(0, cut)
    p.buf = p.buf.slice(cut)
    revealRef.current?.(chunk)
    if (p.buf) { p.timer = setTimeout(paceReplayTick, 40); return }
    paceSettle()
  }

  const paceEnqueue = (delta: string) => {
    if (!delta) return
    const p = paceRef.current
    if (paceModeRef.current === 'replay') {
      // T37-C4 拿全后重放：done/stop/error 前 token 只进缓冲不揭示
      p.buf += delta
      return
    }
    if (!p.revealed) {
      p.buf += delta
      // 揭示随播放（2026-12-12）：同步路径首块不立即揭示——揭示由播放回调
      // 驱动（文字随语音出现）；tick 的 syncFeedAll 同样处理围栏即时揭示
      if (syncReadOn()) {
        p.last = performance.now()
        if (p.buf && p.raf == null) p.raf = requestAnimationFrame(paceTick)
        return
      }
      // T47：开头即代码围栏——整块即时揭示（首块语义不变，只是代码不减速）
      if (paceFenceReveal(p)) {
        p.revealed = true
        p.last = performance.now()
        if (p.buf && p.raf == null) p.raf = requestAnimationFrame(paceTick)
        return
      }
      // 首块立即揭示（首字快速显示），余量入队按节奏走
      const n = Math.min(p.buf.length, 8)
      revealRef.current?.(p.buf.slice(0, n))
      p.buf = p.buf.slice(n)
      p.revealed = true
      p.last = performance.now()
      if (p.buf && p.raf == null) p.raf = requestAnimationFrame(paceTick)
      return
    }
    p.buf += delta
    if (p.raf == null) p.raf = requestAnimationFrame(paceTick)
  }

  // 立即揭示全部积压：stop 快进、非 token 事件前（保持流序——
  // 工具开泡/事件挂载必须发生在对应 token 之后）
  const paceFlushNow = () => {
    const p = paceRef.current
    if (p.raf != null) { cancelAnimationFrame(p.raf); p.raf = null }
    if (p.timer != null) { clearTimeout(p.timer); p.timer = null }
    if (p.buf) {
      // 揭示随播放（2026-12-12）：同步路径 flush 只喂不揭示——文本随播放
      // 出现、且带当前末气泡下标锚定（委托换泡事件前 flush，旧气泡文本
      // 播放揭示仍回旧气泡，不串位）
      if (syncReadOn()) {
        const rest = p.buf
        p.buf = ''
        if (rest) streamingRead.feed(rest, messagesRef.current.length - 1)
        return
      }
      const rest = p.buf
      p.buf = ''
      revealRef.current?.(rest)
    }
  }

  // done/stop/error 收尾：replay 模式=按阅读速度重放剩余缓冲后收尾（首字
  // 延迟=完整生成时间）；stream 模式=有界尾速 flush（积压 ≤120 字直接揭示，
  // 否则 ≤3s 内揭示完——loading 结束/排队出队不超 3s）
  const paceFinish = (finalize: () => void) => {
    const p = paceRef.current
    if (p.raf != null) { cancelAnimationFrame(p.raf); p.raf = null }
    if (p.timer != null) { clearTimeout(p.timer); p.timer = null }
    const len = p.buf.length
    if (!len) {
      // 揭示随播放（2026-12-12）：同步路径收尾延迟到播放完成——onFinishAll
      // 消费 p.finish（closing 保持 true 防 done/error 双收尾，由消费方复位）
      if (syncReadOn()) { p.revealed = false; p.finish = finalize; streamingRead.finish(); return }
      p.revealed = false; p.closing = false; finalize(); return
    }
    if (paceModeRef.current === 'replay') {
      p.finish = finalize
      p.replay = true
      p.acc = 0
      p.last = performance.now()
      p.timer = setTimeout(paceReplayTick, 40)
      return
    }
    if (len <= 120) {
      if (syncReadOn()) {
        // 同步路径：剩余全部喂 TTS，收尾延迟到播放完成（onFinishAll 消费）
        syncFeedAll()
        p.revealed = false
        p.finish = finalize
        streamingRead.finish()
        return
      }
      const rest = p.buf
      p.buf = ''
      revealRef.current?.(rest)
      p.revealed = false
      p.closing = false
      finalize()
      return
    }
    const perTick = Math.max(2, Math.ceil(len * 40 / 3000))
    const finishTick = () => {
      const q = paceRef.current
      q.timer = null
      if (!q.buf) { q.revealed = false; q.closing = false; finalize(); return }
      // 揭示随播放（2026-12-12）：同步路径剩余全部喂 TTS，揭示由播放驱动；
      // 收尾延迟到播放完成（onFinishAll 消费 q.finish）
      if (syncReadOn()) {
        syncFeedAll()
        q.revealed = false
        q.finish = finalize
        streamingRead.finish()
        return
      }
      // T47：尾速 flush 同样不减速代码（围栏块即时揭示）
      if (paceFenceReveal(q)) { q.timer = setTimeout(finishTick, 40); return }
      // T47 二次反馈：同速门控（尾速 flush 同样等 TTS 消费）
      if (streamingRead.activeRef.current && streamingRead.pendingCharsRef.current > 30) {
        q.timer = setTimeout(finishTick, 40)
        return
      }
      // 步长切到围栏起点为止——防把围栏符打散
      const om = q.buf.match(FENCE_OPEN_RE)
      const cut = om && om.index != null && om.index > 0 ? Math.min(perTick, om.index) : perTick
      const chunk = q.buf.slice(0, cut)
      q.buf = q.buf.slice(cut)
      revealRef.current?.(chunk)
      q.timer = setTimeout(finishTick, 40)
    }
    p.timer = setTimeout(finishTick, 40)
  }
  // 卸载兜底：清节奏引擎（pending rAF/timer 引用的闭包作废）
  useEffect(() => () => paceReset(), [])
  // 停止生成：abort → 补「已停止」标记 → 立即落库（abort 后 onDone/onError 不触发）
  const stopStream = () => {
    const s = streamRef.current
    if (!s) return
    const p = paceRef.current
    // 停止=打断流式朗读（2026-11-26 拍板）：先静默——后续 flush 揭示不再喂
    // 朗读引擎（揭示随播放改造后 stop() 内部补揭示走 noFeed，双保险不重读）
    paceSilentRef.current = true
    if (p.finish) {
      // T37-C4 重放中停止=快进：立即揭示剩余缓冲后跑正常收尾（不标 stopped、
      // 内容不丢；收尾体重校验 streamRef，此处不置 null）
      try { s.controller.abort() } catch { /* 忽略 */ }
      // 揭示随播放（2026-12-12）：在途未播文本由 stop() 内部补揭示（noFeed），
      // 不再随停止丢失
      try { streamingRead.stop() } catch { /* 忽略 */ }
      paceFlushNow()
      const fin = p.finish
      paceReset()
      fin?.()
      return
    }
    setLiveDelegates({})  // T3：停止生成清委派实时状态
    try { s.controller.abort() } catch { /* 忽略 */ }
    // 2026-11-26：停止生成同时打断流式同步朗读（边生成边读的在途音频）
    try { streamingRead.stop() } catch { /* 忽略 */ }
    // T33-C3：停止时揭示已收内容（abort 后 onDone/onError 不触发，不揭示会
    // 丢掉节奏队列里已到未显的尾段）+ 清节奏引擎供下一轮
    const finishStopped = () => {
      paceReset()
      streamRef.current = null
      // 2026-10-19 修复：此前 setMessages 后用 messagesRef 落库——ref 仍是旧快照，
      // stopped 标记从未持久化。先算好数组同时用于渲染与保存。
      const stoppedMsgs = (() => {
        const last = [...messagesRef.current]
        const i = last.length - 1
        if (i >= 0) last[i] = { ...last[i], stopped: true }
        return last
      })()
      setMessages(stoppedMsgs)
      setLoading(false)
      // T16 批次 2：停止生成后 AI 空闲 → 排队消息自动发送（显式停止不阻塞队列；
      // 切换场景已由 guardBusySession 清队列，此处空转）
      drainPendingQueue()
      // 立即保存已生成内容（encodeMsg 会带上 stopped 短键）；
      // 审查修复：与 onDone 同口径走委派双写（停止后执行日志同样落执行窗口）；
      // T30 P0-5：已终态通话的摘要卡补挂（在飞通话的 cancelled 摘要卡由服务端
      // 注入，15s syncPoll 追平）
      const pendingNotes = pendingCallNotesRef.current
      pendingCallNotesRef.current = []
      const finalMsgs = flushVoiceTranscripts([...stoppedMsgs, ...buildCallNotes(pendingNotes)])
      void (async () => {
        const { decoded, split } = await persistSession(finalMsgs, s.sid, undefined, pendingNotes)
        if (split && sidRef.current === s.sid) {
          const cur = messagesRef.current
          const tailSame = cur.length === finalMsgs.length
            && cur.every((m, i) => m === finalMsgs[i])
          if (tailSame) {
            messagesRef.current = decoded
            setMessages(decoded)
            setFeedbackState((p) => remapFeedback(p, cur, decoded))
          }
        }
        refreshSessions()
        window.dispatchEvent(new Event('yuan-ctx-refresh'))  // 上下文用量徽标即时刷新
      })()
    }
    if (paceModeRef.current === 'replay') {
      // T37-C4：停止=拿已到缓冲内容按阅读速度揭示完再收尾（不丢内容）；
      // 揭示不喂朗读（保持「停止打断流式朗读」约定），streamRef 暂不置 null
      // 让重放期间按停止仍走快进收尾
      paceSilentRef.current = true
      p.closing = true
      paceFinish(finishStopped)
      return
    }
    paceFlushNow()
    finishStopped()
  }
  // 会话切换/新建/删除守卫：流式进行中先停并保存
  const guardBusySession = (): boolean => {
    // T37-C4：收尾重放中（loading 仍真、streamRef 由本流持有到收尾）同样算忙——
    // 先快进收尾再切，防重放揭示挂进新会话气泡
    if ((!loading || !streamRef.current) && !paceRef.current.finish) return true
    if (!window.confirm('回复仍在生成，切换将停止并保存已生成内容，继续？')) return false
    // T16 批次 2：切换场景排队消息不带到新会话——先清队列再停止
    // （stopStream 的 drain 自然空转；显式停止按钮不走此守卫，队列保留）
    pendingSendQueueRef.current = []
    if (streamRef.current) {
      stopStream()
    } else if (paceRef.current.finish) {
      // 兜底：重放中 streamRef 已被让位——快进揭示完再切
      const p = paceRef.current
      // 揭示随播放（2026-12-12）：在途未播文本补揭示后停读，再快进剩余缓冲
      paceSilentRef.current = true
      try { streamingRead.stop() } catch { /* 忽略 */ }
      paceFlushNow()
      const fin = p.finish
      paceReset()
      fin?.()
    }
    return true
  }
  // 播放中关自动朗读（2026-12-12 揭示随播放配套）：快进——未播文本即时补揭示
  // （文字追上语音，符合「关朗读=停止出声」预期）；已完成但收尾延迟中的回复
  // 立即收尾落库，生成中的回复按原节奏引擎继续揭示（已静默不再喂 TTS）
  const prevAutoReadRef = useRef(autoRead)
  useEffect(() => {
    if (prevAutoReadRef.current && !autoRead) {
      if (streamingRead.activeRef.current || paceRef.current.finish) {
        paceSilentRef.current = true
        try { streamingRead.stop() } catch { /* 忽略 */ }
        paceFlushNow()
        if (paceRef.current.finish) {
          const fin = paceRef.current.finish
          paceReset()
          fin?.()
        }
      }
    }
    prevAutoReadRef.current = autoRead
  }, [autoRead])

  // 子页面浮窗/浮层宿主（统一入口形态 2026-10-17）：用户手动开/关，AI 不自动开关
  // 形态：桌面=对话内可拖动+可缩放浮窗 / 移动=对话内全屏浮层（都不离开对话）
  const [panel, setPanel] = useState<{ path: string; title: string } | null>(null)
  const handleOpenPanel = useCallback((link: string) => {
    // 面板浮窗 z 300 低于任务设置弹层 z 9500——开面板前先关弹层，
    // 防弹层悬在面板上方遮挡（2026-11-18 用户实测）
    window.dispatchEvent(new Event('yuan-close-task-settings'))
    const resolved = resolvePanel(link)
    setPanel({ path: link, title: resolved?.title || '面板' })
  }, [])
  // 桌面浮窗位置/尺寸（可拖动 + 右下角可随意放大缩小；null = 默认）
  const [planPos, setPlanPos] = useState<{ x: number; y: number } | null>(null)
  const [planSize, setPlanSize] = useState<{ w: number; h: number } | null>(null)
  const planDragRef = useRef<{ startX: number; startY: number; baseX: number; baseY: number } | null>(null)
  const planResizeRef = useRef<{ startX: number; startY: number; baseW: number; baseH: number } | null>(null)

  // 后台执行中的计划（指示条数据源；15s 轮询，有 queued/running 才显示）
  const [activePlans, setActivePlans] = useState<{ id: number; title: string; status: string; progress: number; done_steps: number; total_steps: number }[]>([])
  useEffect(() => {
    const poll = async () => {
      try {
        const { listPlans } = await import('../api/plan')
        const all = await listPlans()
        setActivePlans(all.filter((p) => p.status === 'queued' || p.status === 'running')
          .slice(0, 3).map((p) => ({ id: p.id, title: p.title, status: p.status,
                                     progress: p.progress, done_steps: p.done_steps, total_steps: p.total_steps })))
      } catch { /* 静默 */ }
    }
    poll()
    const t = setInterval(poll, 15000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    const onResize = () => {
      const mobile = window.innerWidth <= 768
      setIsMobile(mobile)
      if (mobile) setSidebarOpen(false)
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // 轮询 Agent 在线状态（本地统筹 + Claude 桥接），供模式选择器置灰/点亮；
  // T30 P1-6：改读用户侧 /agent/status 注册表驱动侧栏动态清单 + 统筹待审批
  // 红点（/chat/approvals/pending，同一 10s 轮询口径）
  useEffect(() => {
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/agent/status`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        })
        if (!res.ok) return
        const data = await res.json()
        if (Array.isArray(data)) {
          setLocalAgents(data)
          // T57（2026-12-09）：/agent/status 现含「已绑定但离线」设备条目
          //（online=false）——在线判定必须带 a.online，否则离线设备会把本地
          // 误判为在线；hasLocalDevice=有没有本地（在线+离线绑定均算），
          // 侧栏悬浮提示据此分流（有本地→引导启动，不推安装包）
          const hasLocal = data.some((a: any) => a.online && !(a.capabilities || []).includes('claude_code'))
          const hasBridge = data.some((a: any) => a.online && (a.capabilities || []).includes('claude_code'))
          setLocalOnline(hasLocal)
          setHasLocalDevice(data.length > 0)
          // 本机 Agent 是二合一进程（统筹 + Claude 分支），在线即可用 ⌘ 模式；
          // 独立桥接进程在线时同样点亮
          setClaudeOnline(hasBridge || hasLocal)
          setStatusKnown(true)
        }
      } catch { /* 忽略轮询失败，保持上次状态 */ }
      try {
        const res = await fetch(`${API_BASE}/chat/approvals/pending`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        })
        if (res.ok) {
          const d = await res.json()
          setPendingApprovalCount(typeof d?.count === 'number' ? d.count : 0)
        }
      } catch { /* 忽略轮询失败，保持上次状态 */ }
    }
    poll()
    const interval = setInterval(poll, 10000)
    return () => clearInterval(interval)
  }, [])

  // T30 P1-7（2026-12-01）：执行窗口 Agent View 任务列表轮询（15s 口径与
  // syncPoll 同节奏；执行内容由服务端直写会话，本列表跨端/刷新追平）
  useEffect(() => {
    if (agentKind === 'chat' || agentKind === 'feedback') {
      setAgentCalls([]); setTaskPanelOpen(false); setFilterTaskId(''); setFilterGoal('')
      return
    }
    let alive = true
    const poll = async () => {
      const list = await fetchAgentCalls(agentKind)
      if (alive) setAgentCalls(list)
    }
    poll()
    const t = setInterval(poll, 15000)
    return () => { alive = false; clearInterval(t) }
  }, [agentKind])

  // 当前模式对应的 Agent 掉线时自动回落到云端（首次轮询完成前不判定）
  useEffect(() => {
    if (!statusKnown) return
    if (chatMode === 'local' && !localOnline) setChatMode('cloud')
  }, [chatMode, localOnline, claudeOnline, statusKnown])

  const refreshSessions = useCallback(async () => {
    // 多窗口 P1：只拉当前窗口的会话列表——chat 也显式过滤（审查修复：
    // 空参数后端语义是「不过滤」，执行窗口会话会混进主对话侧栏）。
    // sweep 审查修复：迟到响应守卫——窗口已切换后，旧窗口的列表不得落地
    const kind = agentKindRef.current
    const list = await listSessions(kind)
    if (agentKindRef.current === kind) setSessions(list)
    return list
  }, [])

  // 会话切换/挂载后滚到最新消息：历史是异步加载的（loadMessages await 后 setMessages），
  // 只靠 ChatView 的 currentSid 变化判定会在历史到达前滚旧内容——这里在历史渲染后
  // 用 rAF 补一次强制滚底（时序缺口修复，配合 ChatView 的 sessionChanged 滚动）
  const scrollToLatest = () => {
    requestAnimationFrame(() => {
      const el = document.querySelector('.chat-main')
      if (el) el.scrollTop = el.scrollHeight
    })
  }

  // 挂载时确保置顶主对话存在（豆包式：每用户一条，取/建幂等）并直接落主对话——
  // 登录即进主对话，欢迎页仅在接口异常时作兜底。
  // T6 P0（2026-11-18）：/chat?sid=xxx 深链（记忆卡「查看对话」）——主对话
  // 初始化完成后按顺序打开来源会话（串行防竞态），并消费掉 query 参数
  useEffect(() => {
    const init = async () => {
      try {
        const main = await ensureMainSession()
        await refreshSessions()
        const params = new URLSearchParams(window.location.search)
        // T43-C3：/chat?ask=xxx 深链（元素页「问一问」）——预填输入框不自动发送，
        // 用户确认后自己回车；消费参数后继续正常初始化
        const deepAsk = params.get('ask')
        if (deepAsk) {
          const url = new URL(window.location.href)
          url.searchParams.delete('ask')
          window.history.replaceState({}, '', url.pathname + url.search)
          setInput(decodeURIComponent(deepAsk))
        }
        const deepSid = params.get('sid') || ''
        if (deepSid && deepSid !== main?.session_id && !sidRef.current) {
          const url = new URL(window.location.href)
          url.searchParams.delete('sid')
          window.history.replaceState({}, '', url.pathname + url.search)
          await openSession(deepSid)
          return
        }
        // T30 P1-8（2026-12-01）：/chat?kind=claude 深链——关系图
        // 点击节点直达该 agent 会话窗口（切换成功即消费参数，回落主对话）
        // T42（2026-12-05）自动化下线：kind=automation 不再切换（无新窗口入口）
        const deepKind = params.get('kind')
        if (deepKind === 'claude') {
          const url = new URL(window.location.href)
          url.searchParams.delete('kind')
          window.history.replaceState({}, '', url.pathname + url.search)
          if (await handleSwitchKind(deepKind)) return
        }
        if (main && !sidRef.current) {
          setCurrentSid(main.session_id)
          // T64：主对话草稿恢复（deepAsk 深链预填优先——用户显式输入覆盖旧草稿）
          inputOwnerSidRef.current = main.session_id
          if (!deepAsk) setInput(loadDraft(main.session_id))
          const historyResp = await loadMessages(main.session_id)
          if (historyResp == null) { setLoadFailed(true); return }  // 同上：失败态阻断发送
          setLoadFailed(false)
          setMessages(historyResp.length === 0
            ? []  // 空对话不再塞问候语（2026-10-31 用户拍板）：显示主页 logo 吉祥物 + 推荐问题
            : parseHistory(historyResp))
          scrollToLatest()
        }
      } catch {
        setInitFailed(true)  // 接口异常：重试框（不再闪欢迎页）
      }
    }
    init()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshSessions])

  // 语音聊天状态机（会话锚定/转录队列/保存快照 flush，独立 hook）
  const {
    voiceCallOpen, setVoiceCallOpen,
    ensureVoiceSession, startVoiceCall,
    handleVoiceTranscript, flushVoiceTranscripts,
  } = useVoiceCall({
    sidRef, messagesRef, loadingRef,
    setMessages, setCurrentSid,
    // 多窗口 P1：refreshSessions 返回会话列表供切换器用；voice hook 只关心刷新副作用
    refreshSessions: () => refreshSessions().then(() => undefined),
  })

  // 麦克风权限必须在点击手势内同步申请：Chrome 的用户激活（约 5s）过期后
  // getUserMedia 会被静默拒绝（NotAllowedError），连询问框都不弹。
  // 先申请拿权限即释放，SDK 进房后重新采集时权限已在，不会再弹框。
  // 单点实现：输入区/欢迎页两个话筒按钮共用，不再各自拷贝。
  const startVoiceCallWithPermission = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((t) => t.stop())
      startVoiceCall()
    } catch {
      alert('麦克风权限被拒绝：请点击浏览器地址栏左侧图标，将麦克风设为「允许」后重试')
    }
  }

  const handleNewSession = async () => {
    if (!guardBusySession()) return
    // T64：新建会话前先把当前输入存为旧会话草稿（新会话是全新现场，从空输入开始）
    if (inputOwnerSidRef.current) saveDraft(inputOwnerSidRef.current, input)
    // 新建当前窗口的会话并立即打开（登录已直接落主对话，新对话按钮=另开一个会话）
    const kind = agentKindRef.current
    const isExec = kind === 'claude' || kind === 'automation'
    const cfg = isExec ? AGENT_CONFIG[kind] : AGENT_CONFIG.orchestrator
    const sid = await createSession(
      isExec ? cfg.label : (kind === 'feedback' ? '问题反馈' : undefined),
      isExec || kind === 'feedback' ? kind : undefined)
    if (isExec) {
      saveDmTarget(sid, kind)
      setTargetAgent(kind)
    }
    saveLastSid(kind, sid)
    setCurrentSid(sid)
    setMessages(isExec ? [{ role: 'assistant', content: `已打开「${cfg.label}」独立窗口：本窗口内的消息都将直接交给${cfg.label}处理，执行过程与结果不占用主对话历史。`, sender: kind as any, toolCalls: [] }] : [])
    inputOwnerSidRef.current = sid
    setInput('')
    setImages([])
    setFeedbackState({})
    setEditingIndex(null)
    refreshSessions()
  }

  // 打开一个会话（切换器/会话列表/新建共用）：加载消息与点赞态
  const openSession = async (sid: string) => {
    // T64（2026-12-11）：切会话前把输入框内容存为旧会话草稿（per-session，
    // 业界 ChatGPT/豆包口径）——此前切换/刷新直接丢内容或串到别的会话
    if (inputOwnerSidRef.current && inputOwnerSidRef.current !== sid) {
      saveDraft(inputOwnerSidRef.current, input)
    }
    // T16 批次 2：切会话清空排队队列（防串会话——排队消息发进新会话）
    pendingSendQueueRef.current = []
    setCurrentSid(sid)
    // 2026-10-19 修复①：切换会话清掉上一会话的审批卡——残留时点「同意」会把
    // 决议发给新会话（错会话审批）
    setPendingApproval(null)
    // 旧小窗会话（@私聊）：恢复持久定向；无定向的会话清空 stale 定向（审查修复：
    // 此前打开无 dm 的会话不清 targetAgent，前一个窗口的定向静默泄漏到主对话）
    const dm = dmTargetsRef.current[sid]
    setTargetAgent(dm || '')
    // 2026-10-19 修复②：请求序号守卫——快速 A→B 切换时先发的 loadMessages(A)/
    // loadFeedback(A) 可后到并覆盖 B 的消息与点赞态；两请求并行（审查效率修复）
    const seq = ++loadSeqRef.current
    const [historyResp, feedbackData] = await Promise.all([loadMessages(sid), loadFeedback(sid)])
    if (seq !== loadSeqRef.current) return  // 已切到别的会话：丢弃迟到响应
    // sweep 审查修复：加载失败与「空会话」必须区分——按空会话展示会让用户
    // 直接发送，/chat/save 全量替换把既有历史清空；失败态阻断发送
    if (historyResp == null) { setLoadFailed(true); return }
    setLoadFailed(false)
    const history = historyResp
    setFeedbackState(feedbackData)
    setEditingIndex(null)
    setMessages(history.length === 0
      ? []  // 空对话显示吉祥物 logo（2026-10-31）
      : parseHistory(history))
    // T64：恢复本会话草稿（刷新/切回都有；图片附件不跨会话保留——业界惯例
    // 附件只在当前编辑现场有效，且 dataURL 落 localStorage 会打爆配额）
    inputOwnerSidRef.current = sid
    setInput(loadDraft(sid))
    setImages([])
    // 多端同步：以刚加载的历史为指纹基线，首个轮询周期直接比对增量
    pollMsgSigRef.current = {
      sid, count: history.length,
      tail: String(history[history.length - 1]?.content || ''),
    }
    scrollToLatest()  // 历史异步加载完成后补滚（时序缺口）
    if (isMobile) setSidebarOpen(false)  // P2：移动端选中会话后收起侧栏
  }

  const handleSelectSession = async (sid: string) => {
    if (sid === currentSid) return
    if (!guardBusySession()) return
    saveLastSid(agentKindRef.current, sid)
    await openSession(sid)
  }

  // 切换智能体窗口（侧边栏切换器 / 任务卡「去执行窗口」）：会话列表换成该智能体的；
  // 优先回到该窗口上次打开的会话；任务卡跳转传 sidOverride 精确定位执行会话；
  // 该智能体还没有会话则自动新建（豆包式点智能体即有对话）。
  // 返回是否切换成功（toggleEntMode 需要——guard 取消时防「半切换」）
  const switchSeqRef = useRef(0)
  const handleSwitchKind = useStableCallback(async (kind: 'chat' | 'claude' | 'automation' | 'feedback', sidOverride?: string): Promise<boolean> => {
    if (kind === agentKindRef.current && !sidOverride) return true
    // sweep 审查修复：娱乐模式不进入执行窗口——切换器/模式菜单在娱乐下隐藏，
    // 进窗后无出口（历史任务卡/指示条 chip 仍可触发），困住用户
    if (entMode && (kind === 'claude' || kind === 'automation')) return false
    if (!guardBusySession()) return false
    // 审查修复①：全链序号守卫——快速连点不同智能体时，先发出的 listSessions
    // 迟到不得覆盖新窗口的列表/会话
    const seq = ++switchSeqRef.current
    setAgentKind(kind)
    setTargetAgent('')  // 切窗清定向（openSession 按 dmTargets 恢复）
    // T30 P1-7：切窗口重置通话 attach 过滤（过滤状态跟随窗口，不回 chat 不残留）
    setFilterTaskId(''); setFilterGoal('')
    // T56（2026-12-09）：进入 CC 窗口拉取项目列表，确定当前项目
    // （保持已选；未选/已归档则默认最近项目）
    if (kind === 'claude') {
      const ps = await listProjects()
      if (seq !== switchSeqRef.current) return false
      setProjects(ps)
      const active = ps.filter((p) => p.status === 'active')
      const cur = currentProjectIdRef.current
      const nextCur = cur && active.some((p) => p.id === cur) ? cur : (active[0]?.id ?? null)
      currentProjectIdRef.current = nextCur
      setCurrentProjectId(nextCur)
    }
    const rawList = await listSessions(kind)  // 显式 kind 过滤（chat 窗口不混入执行会话）
    if (seq !== switchSeqRef.current) return false
    // T56：CC 会话按当前项目过滤（无项目的历史会话仍可见，不误伤旧数据）
    const list = (kind === 'claude' && currentProjectIdRef.current)
      ? rawList.filter((s: any) => s.project_id === currentProjectIdRef.current || s.project_id == null)
      : rawList
    setSessions(list)
    let sid = ''
    if (sidOverride && list.some((s) => s.session_id === sidOverride)) sid = sidOverride
    if (!sid) sid = lastSidByKindRef.current[kind]
    if (!sid || !list.some((s) => s.session_id === sid)) sid = list[0]?.session_id || ''
    // T56：打开属于其他项目的会话 → 当前项目自动跟随该会话的项目
    const chosen = list.find((s) => s.session_id === sid)
    if (chosen && (chosen as any).project_id && (chosen as any).project_id !== currentProjectIdRef.current) {
      currentProjectIdRef.current = (chosen as any).project_id
      setCurrentProjectId((chosen as any).project_id)
    }
    let created = false
    if (!sid) {
      // 审查修复②：AGENT_CONFIG 无 'chat'/'feedback' 键（chat 会话列表为空
      // 几乎不可能——主对话是锚点，但断网时 listSessions 静默返回 []，防御）
      const isExec = kind === 'claude' || kind === 'automation'
      const cfg = isExec ? AGENT_CONFIG[kind] : AGENT_CONFIG.orchestrator
      // T56：CC 新建会话归属当前项目
      sid = await createSession(kind === 'feedback' ? '问题反馈' : cfg.label, kind,
        kind === 'claude' ? (currentProjectIdRef.current ?? undefined) : undefined)
      if (seq !== switchSeqRef.current) return false
      if (isExec) saveDmTarget(sid, kind)
      created = true
      await refreshSessions()  // 重拉列表（补 agent_kind/真实时间；seq 守卫在上方）
      if (seq !== switchSeqRef.current) return false
    }
    saveLastSid(kind, sid)
    await openSession(sid)
    if (seq !== switchSeqRef.current) return false
    if (kind === 'claude' || kind === 'automation') setTargetAgent(kind)  // 执行窗口固定定向该智能体
    if (created && (kind === 'claude' || kind === 'automation')) {
      const cfg = AGENT_CONFIG[kind]
      setMessages([{ role: 'assistant', content: `已打开「${cfg.label}」独立窗口：本窗口内的消息都将直接交给${cfg.label}处理，执行过程与结果不占用主对话历史。`, sender: kind as any, toolCalls: [] }])
    } else if (created && kind === 'feedback') {
      // T53：反馈窗口首次进入的引导气泡——告知消息会被管理员看到并可回复
      setMessages([{ role: 'assistant', content: '这里是问题反馈窗口：你发的内容会被管理员看到并回复。使用过程中遇到问题、建议或不满，都可以在这里说。', sender: 'orchestrator', toolCalls: [] }])
    }
    return true
  })

  // U2 会话重命名（2026-10-25）：prompt 输入新标题 → 后端归属校验更新 →
  // 刷新列表；改名后 /chat/save 的自动标题不会覆盖（_is_auto_title 不命中）
  // 会话昵称：首轮对话结束后 AI 自动生成（/chat/save fire-and-forget；
  // 2026-11-06 用户拍板去掉侧栏手动星光按钮）

  // V1-4 分享（2026-11-06）：生成公开链接并复制；已分享则重新生成（幂等覆盖）
  const handleShareSession = async (sid: string) => {
    try {
      const { url } = await shareSession(sid)
      const full = window.location.origin + url
      void copyText(full)  // 2026-11-29：切统一复制（微信/HTTP 无 clipboard 权限有兜底）
      window.alert(`分享链接已生成并复制：
${full}

任何访客均可查看（含 AI 生成标识）。取消分享可再次点击分享按钮。`)
    } catch (e: any) {
      window.alert(e.message || '分享失败，请重试')
    }
  }

  // 单条消息分享（2026-11-29）：与会话分享同架构，生成公开链接并复制；
  // 确定性 ID 幂等——同一条消息重复分享返回同一链接
  const handleShareMessage = useStableCallback(async (msgId: string) => {
    try {
      const { url } = await shareMessage(currentSid, msgId)
      const full = window.location.origin + url
      void copyText(full)
      window.alert(`分享链接已生成并复制：
${full}

任何访客均可查看该条消息（含 AI 生成标识）。`)
    } catch (e: any) {
      window.alert(e.message || '分享失败，请重试')
    }
  })

  // 代码块粒度分享（2026-11-29 用户拍板「代码块应该只分享代码」）：
  // 分享页只含该代码块本身，标题「代码分享」
  const handleShareCodeBlock = useStableCallback(async (msgId: string, fenceIndex: number) => {
    try {
      const { url } = await shareCodeBlock(currentSid, msgId, fenceIndex)
      const full = window.location.origin + url
      void copyText(full)
      window.alert(`代码分享链接已生成并复制：
${full}

任何访客均可查看该代码块（含 AI 生成标识）。`)
    } catch (e: any) {
      window.alert(e.message || '分享失败，请重试')
    }
  })

  const handleRenameSession = async (sid: string, oldTitle: string) => {
    const title = window.prompt('新标题', oldTitle)
    if (!title || !title.trim() || title.trim() === oldTitle) return
    const ok = await renameSession(sid, title.trim())
    if (ok) refreshSessions()
    else window.alert('重命名失败，请重试')
  }

  // ---- 回收站（2026-10-30 软删除）：列表/恢复/彻底删除 ----
  const [trashOpen, setTrashOpen] = useState(false)
  const [trashList, setTrashList] = useState<any[]>([])
  const [trashBusy, setTrashBusy] = useState(false)

  const loadTrash = async () => {
    try {
      const res = await fetch(`${API_BASE}/chat/trash`, { headers: authHeaders() })
      if (res.ok) setTrashList(await res.json())
    } catch { /* 忽略 */ }
  }
  const openTrash = () => { setTrashOpen(true); loadTrash() }
  const handleRestoreSession = async (sid: string) => {
    setTrashBusy(true)
    await fetch(`${API_BASE}/chat/trash/${sid}/restore`, { method: 'POST', headers: authHeaders() })
    setTrashBusy(false)
    refreshSessions()
    loadTrash()
  }
  const handlePurgeSession = async (sid: string) => {
    if (!window.confirm('彻底删除该会话？历史消息将无法恢复。')) return
    setTrashBusy(true)
    await fetch(`${API_BASE}/chat/trash/${sid}`, { method: 'DELETE', headers: authHeaders() })
    setTrashBusy(false)
    refreshSessions()
    loadTrash()
  }

  // 主对话降级为普通对话（2026-10-30）：不清数据——自动新建空主对话并切过去
  const handleDemoteMain = async (sid: string) => {
    if (!window.confirm('将主对话转为普通对话？全部历史会保留在本对话中，并自动新建一条空主对话。')) return
    pendingSendQueueRef.current = []  // T16 批次 2：会话变更清排队
    if (loading && streamRef.current && sidRef.current === sid) stopStream()
    try {
      const res = await fetch(`${API_BASE}/chat/demote-main`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ session_id: sid }),
      })
      const data = await res.json()
      if (!res.ok || !data.new_session_id) { flashNotice(data?.detail || '操作失败'); return }
      refreshSessions()
      setCurrentSid(data.new_session_id)
      setMessages([])
      flashNotice('已转为普通对话，新主对话已创建')
    } catch { flashNotice('操作失败，请重试') }
  }

  const handleDeleteSession = async (e: React.MouseEvent, sid: string) => {
    e.stopPropagation()
    const title = sessions.find((s) => s.session_id === sid)?.title || '该会话'
    if (!window.confirm(`删除会话「${title}」？该操作不可恢复。`)) return
    pendingSendQueueRef.current = []  // T16 批次 2：会话变更清排队
    if (loading && streamRef.current && sidRef.current === sid) stopStream()
    await deleteSession(sid)
    flashNotice('已移入回收站（可在侧栏回收站恢复）')
    if (currentSid === sid) { setCurrentSid(''); setMessages([]) }
    // 清理小窗定向映射孤儿（删除会话后 localStorage 里残留的 dmTargets 键）
    setDmTargets((prev) => {
      if (!(sid in prev)) return prev
      const next = { ...prev }
      delete next[sid]
      try { localStorage.setItem("dmTargets", JSON.stringify(next)) } catch { /* 存储受限，仅本次会话 */ }
      return next
    })
    refreshSessions()
  }

  // 助手设定（2026-10-17）：后台设定中心可覆盖聊天提示词（chat_system_prompt
  // + capability_note）。T23-P2（2026-11-22）：前端 SYSTEM_PROMPT_BASE 死代码
  // 已删——C8 起后端固定 system_prompt 服务端拼装（前端传什么都被忽略），
  // 单一事实源=后台 chat_system_prompt；拉取失败传空串，后端用服务端默认
  const [sysPrompt, setSysPrompt] = useState('')
  useEffect(() => {
    fetch(`${API_BASE}/chat/system-prompt`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d?.system_prompt) return
        let p = d.system_prompt
        if (d.capability_note) p += '\n\n' + d.capability_note
        setSysPrompt(p)
      })
      .catch(() => {})
  }, [])

  const makeStreamHandlers = (noOrchestratorReset = false) => {
    // 本地 Agent 模式气泡显示「小元AI · 本机」，云端模式显示「小元AI」，Claude 模式显示 Claude Code
    // 朗读同步路径判定用 ref 化副本（syncReadOn 与 revealRef 的 feed 条件同口径）
    noOrchResetRef.current = noOrchestratorReset
    // noOrchestratorReset：claude 流/定向小窗里没有统筹参与，工具结束不得复位成统筹气泡
    //（否则 Claude 工具后 token 落进新开的统筹气泡 → CC 与小元交替、最终答案归小元）
    let currentSender = chatMode === 'cloud' ? 'orchestrator' : 'local'
    const onEvent = (event: any) => {
      // 旁路守卫（P1-1）：流式期间会话已切换/停止 → 丢弃迟到事件，防跨会话写入
      const s = streamRef.current
      if (!s || s.sid !== sidRef.current) return
      // T33-C3 保流序：非 token 事件（工具开泡/事件挂载）前先揭示节奏积压——
      // 事件语义锚定「最后一条消息」，积压未揭示会把事件挂错气泡
      // T37-C4：replay 模式只在「开新泡/换泡」事件前即时揭示（usage/任务卡/
      // 建议等挂载类事件只改末条气泡，提前 flush 会把「拿全后重放」打成边到边）
      if (event.type !== 'token') {
        if (paceModeRef.current === 'stream') {
          paceFlushNow()
        } else if (event.type === 'tool_start') {
          const evSender = event.data?.sender || ''
          if (senderFromTool(event.data?.name)
              || (evSender && evSender !== 'orchestrator' && evSender !== 'local')) {
            paceFlushNow()
          }
        } else if (event.type === 'tool_end') {
          const evSender = event.data?.sender || ''
          const isDel = !!senderFromTool(event.data?.name)
            || (evSender && evSender !== 'orchestrator' && evSender !== 'local')
          if (isDel && !noOrchestratorReset) paceFlushNow()
        }
      }
      if (event.type === 'backend_event') {
        // N3：模型/用户命令切换执行后端 → 分段开关跟随
        const b = event.data?.backend
        if (b === 'auto' || b === 'cloud' || b === 'local') setChatBackend(b)
      } else if (event.type === 'auto_read_event') {
        // 2026-11-25：AI 自主控制自动朗读（set_auto_read 工具）——前端联动
        // 开关状态 + 提示条（设置页/顶栏喇叭同步 useAutoRead）
        const ar = event.data?.enabled
        if (typeof ar === 'boolean') {
          setAutoReadValue(ar)
          flashNotice(ar ? '已开启自动朗读（回答完成后自动读）' : '已关闭自动朗读')
        }
      } else if (event.type === 'effort_event') {
        // T10（2026-11-22 收尾）：模型自主调 set_reasoning_effort → 推理强度
        // 前端联动（分段开关/滑块跟随 + localStorage 持久化）
        const e = event.data?.effort
        if (e === 'low' || e === 'medium' || e === 'high') {
          setEffortState(e)
          setStoredEffort(e)
          flashNotice(['推理强度已切为快答', '推理强度已切为均衡', '推理强度已切为深思'][['low', 'medium', 'high'].indexOf(e)])
        }
      } else if (event.type === 'mode_event') {
        // 模式自主路由（2026-10-22）：后端模型判定切换娱乐/工作 → 分段开关跟随
        const m = event.data?.mode
        if (m === 'entertainment' || m === 'work') {
          const next = m === 'entertainment'
          setEntMode(next)
          try { localStorage.setItem('entertainmentMode', next ? '1' : '0') } catch { /* 忽略 */ }
          if (next) {
            prevChatModeRef.current = chatMode
            setChatMode('cloud')
            setTargetAgent('')
          } else {
            setChatMode(prevChatModeRef.current || 'local')
          }
        }
        return
      }
      if (event.type === 'theme_event') {
        // set_theme 工具 → 模型自主切换明暗主题（ThemeContext 负责 DOM/localStorage/服务端）
        const t = event.data?.theme
        if (t === 'dark' || t === 'light') applyTheme(t)
        return
      }
      if (event.type === 'compliance_warning') {
        // C6 输出侧审核（2026-10-29）：回复命中内容审核 → 气泡挂常驻警告条（人工复核中）
        setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) last[i] = { ...last[i], complianceWarning: true }; return last })
        return
      }
      if (event.type === 'task_event') {
        // T3 任务卡双流（2026-11-21）：云端委派起止事件 → 实时委派状态——
        // 指示条按智能体分组（CC/自动化 执行中）；T30 P0-5：working 带阶段/
        // 进度进指示条，终态（done/failed/cancelled）暂存摘要卡流结束统一追加
        const d = event.data || {}
        const agent = (d.agent === 'claude' || d.agent === 'automation') ? d.agent : null
        if (agent) {
          if (d.status === 'done' || d.status === 'failed' || d.status === 'cancelled' || d.status === 'stopped') {
            pendingCallNotesRef.current.push({ ...d, agent })
            setLiveDelegates((p) => { const next = { ...p }; delete next[agent]; return next })
          } else {
            setLiveDelegates((p) => ({ ...p, [agent]: {
              task_id: String(d.task_id || ''), status: String(d.status || 'working'),
              phase: String(d.phase || ''), progress: d.progress || null,
            } }))
          }
        }
        return
      }
      if (event.type === 'suggestions') {
        // 追问预测（2026-10-31）：AI 预测用户接下来可能问的问题 → 挂气泡下可点追问
        const items = (event.data?.items || []).filter((x: any) => typeof x === 'string').slice(0, 3)
        if (items.length) {
          setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) last[i] = { ...last[i], suggestions: items }; return last })
        }
        return
      }
      if (event.type === 'usage_event') {
        // 本次 token 消耗（2026-11-06）：后端 done 前发——挂当前气泡脚注
        //（思考时长 · 消耗 N tokens · ≈¥成本）；桥接路径无此事件则不显示
        const u = event.data || {}
        if (u.prompt_tokens || u.completion_tokens) {
          setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) last[i] = { ...last[i], usage: { prompt_tokens: u.prompt_tokens || 0, completion_tokens: u.completion_tokens || 0, cache_hit_tokens: u.cache_hit_tokens || 0, cost: u.cost, model: u.model } }; return last })
        }
        return
      }
      if (event.type === 'token') {
        // T33-C3：token 进节奏队列（揭示走 revealRef 回调，见下）
        const delta = String(event.data || '')
        if (delta) paceRef.current.hadToken = true
        paceEnqueue(delta)
      } else if (event.type === 'reasoning') {
        setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) last[i] = { ...last[i], reasoning: (last[i].reasoning || '') + event.data }; return last })
      } else if (event.type === 'tool_start') {
        // 信封协议：工具名推断（planet/委托/计划）优先，后端事件 sender 兜底；
        // 统筹自身的工具不开新气泡（toolCalls 挂当前气泡）。
        // 注意：LangGraph v2 事件流对同一次工具调用可能发两轮 start/end——
        // 同一 Agent 连续工具调用必须复用气泡，否则一串空泡（曾出现 5 泡 2 空）
        const evSender = event.data.sender || ''
        const ns = senderFromTool(event.data.name)
          || ((evSender && evSender !== 'orchestrator' && evSender !== 'local') ? evSender : '')
        if (ns) {
          currentSender = ns
          // T42（2026-12-05）自动化下线：automation 不再产生委派流，不再映射面板链接
          const link = ns === 'planet' ? '/chat/planet' : ns === 'plan' ? '/chat/plan' : undefined
          setMessages((prev) => {
            const last = prev[prev.length - 1]
            // 时序交叉：累积思考快照进本次调用卡，原气泡 reasoning 复位重计
            const take = last?.reasoning || ''
            // T58（2026-12-09）：startedAt 起表——tool_end 结算执行时长（结算后剥离，不落库）
            const newCall = { name: event.data.name, status: 'running' as const, startedAt: Date.now(), ...(take ? { reasoning: take } : {}), ...(event.data.args ? { args: event.data.args } : {}) }
            if (last && last.role === 'assistant' && last.sender === ns && !last.content) {
              // 同一 Agent 连续工具调用/重复事件 → 复用气泡
              const calls = [...(last.toolCalls || [])]
              if (!calls.some((c) => c.name === event.data.name && c.status === 'running')) {
                calls.push(newCall)
              }
              return [...prev.slice(0, -1), { ...last, toolCalls: calls, reasoning: '', pageLink: link || last.pageLink }]
            }
            return [...prev.slice(0, -1), ...(last ? [{ ...last, reasoning: '' }] : []),
              { role: 'assistant' as const, content: '', sender: ns as any, pageLink: link, toolCalls: [newCall] }]
          })
        }
        else {
          // 统筹自身工具（含计划工具）：工具卡挂当前气泡；计划工具同时挂
          // 「打开面板」链接（计划工具不独立成泡后，这是 /chat/plan 的入口）
          const isPlanTool = event.data.name === 'create_plan'
            || event.data.name === 'execute_plan' || event.data.name === 'get_plan_status'
          // T43-C3：元素查询工具 → 「打开面板」直达该元素详情（无参数则回周期表首页）
          const isElementTool = event.data.name === 'get_element_data'
          const elArg = isElementTool && (event.data.args as any)?.symbol_or_name
            ? String((event.data.args as any).symbol_or_name) : ''
          // T44-C3：生态模拟工具 → 「打开面板」直达模拟页
          const isEcoTool = event.data.name === 'run_ecosim'
          setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) { const calls = last[i].toolCalls || []; const take = last[i].reasoning || ''; calls.push({ name: event.data.name, status: 'running', startedAt: Date.now(), ...(take ? { reasoning: take } : {}), ...(event.data.args ? { args: event.data.args } : {}) }); last[i] = { ...last[i], toolCalls: [...calls], reasoning: '', pageLink: isPlanTool ? '/chat/plan' : isElementTool ? `/chat/agent/elements?element=${encodeURIComponent(elArg)}` : isEcoTool ? '/chat/agent/eco' : last[i].pageLink } }; return last })
        }
      } else if (event.type === 'dashboard') {
        // 分析大屏数据就绪：给最近的统筹气泡挂「打开面板」（融合后脚本工具
        // 在统筹气泡内执行，不再有 analysis 气泡；兼容历史 analysis 气泡兜底）
        const dsid = event.data?.session_id || sidRef.current
        // A 看板缓存：dashboard_html 存在 → 打开自包含看板轻量页；否则通用大屏
        const boardKey = event.data?.dashboard_html
          ? String(event.data.dashboard_html).split('/').pop() : ''
        setMessages((prev) => {
          const last = [...prev]
          for (let i = last.length - 1; i >= 0; i--) {
            const s = last[i].sender
            if (s === 'orchestrator' || s === 'local' || s === 'analysis') {
              last[i] = { ...last[i], pageLink: boardKey ? '/chat/agent/board/' + boardKey : '/chat/agent/dashboard/' + dsid }
              break
            }
          }
          return last
        })
      } else if (event.type === 'tool_end') {
        const del_name = event.data.name || ''
        // 子 Agent/知识星球工具结束 → 复位统筹并另起气泡；统筹自身工具不另起。
        // 重复 tool_end 事件（LangGraph 双发）会叠空泡——已有空占位泡时不叠加
        const evSender = event.data.sender || ''
        const isDel = !!senderFromTool(del_name)
          || (evSender !== '' && evSender !== 'orchestrator' && evSender !== 'local')
        setMessages(function (prev) {
          const last = prev.slice()
          const i = last.length - 1
          if (i >= 0) {
            // 2026-11-17 修复：按工具名整组覆盖 → 只更新第一条「运行中」的同名调用——
            // CC 一轮 16 次 Bash 时，每次 tool_end 把全部 Bash 结果都覆盖成同一个值
            // （库里 16 条结果全是最后一条清理命令的输出）；SDK loop 顺序执行，
            // 任意时刻至多一条同名调用在运行中，first-running 匹配即精确对应
            const calls = (last[i].toolCalls || []).slice()
            let hit = false
            for (let k = 0; k < calls.length; k++) {
              const c = calls[k]
              if (!hit && c.name === del_name && c.status === 'running') {
                hit = true
                // T58（2026-12-09）：结算执行时长（秒，1 位小数）并剥离 startedAt——起表
                // 时间戳是流式内存态，不随 META 落库
                const { startedAt, ...rest } = c as any
                const dur = typeof startedAt === 'number' && startedAt > 0
                  ? Math.max(0, Math.round((Date.now() - startedAt) / 100) / 10) : undefined
                calls[k] = { ...rest, status: event.data.is_error ? 'error' : 'done', result: event.data.output || '', ...(dur != null ? { duration: dur } : {}), ...(event.data.args ? { args: event.data.args } : {}) }
              }
            }
            last[i] = { ...last[i], toolCalls: calls }
          }
          return last
        })
        if (isDel && !noOrchestratorReset) {
          currentSender = 'orchestrator'
          setMessages((prev) => {
            const last = prev[prev.length - 1]
            if (last && last.role === 'assistant' && last.sender === 'orchestrator'
                && !last.content && !(last.toolCalls?.length)) {
              return prev  // 已有空的统筹占位泡（上一轮 tool_end 建过）→ 不叠加
            }
            return [...prev, { role: 'assistant' as const, content: '', sender: 'orchestrator', toolCalls: [] }]
          })
        }
      } else if (event.type === 'image') {
        setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) { last[i].images = [...(last[i].images || []), event.data] }; return last })
      } else if (event.type === 'html') {
        setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0) { last[i].htmls = [...(last[i].htmls || []), event.data.url] }; return last })
      } else if (event.type === 'progress') {
        setMessages((prev) => { const last = [...prev]; const i = last.length - 1; if (i >= 0 && last[i].role === 'assistant') last[i] = { ...last[i], progress: event.data }; return last })
      } else if (event.type === 'agent') {
        // Claude 桥接声明身份：后续 token 归属该 Agent 气泡（复用尾部空占位气泡，不新增）
        const ns = event.data.sender
        if (ns && AGENT_CONFIG[ns]) {
          currentSender = ns
          setMessages((prev) => {
            const last = prev[prev.length - 1]
            if (last && last.role === 'assistant' && !last.content && !(last.toolCalls?.length)) {
              return [...prev.slice(0, -1), { ...last, sender: ns as any }]
            }
            return [...prev, { role: 'assistant' as const, content: '', sender: ns as any, toolCalls: [] }]
          })
        }
      } else if (event.type === 'approval') {
        // source=cloud → 云端直连审批（决议回 /chat/stream）；否则 Claude 桥接审批
        // （决议回 /chat/claude-stream，沿用既有链路）
        setPendingApproval({ decision_id: event.data.decision_id, tool_name: event.data.tool_name, command: event.data.command, claude: event.data.source !== 'cloud' })
      } else if (event.type === 'todo') {
        // T36（2026-12-04）：CC TodoWrite 每次携带完整新清单——整组替换挂
        // 当前气泡（TodoWrite 通常在 token 之前，挂空占位泡/当前生成中气泡）。
        // 2026-12-04 修复：同块事件批次内 messagesRef 与 state 需同步写——
        // 此前只 setMessages(updater) 不写 ref，随后 done 收尾从陈旧 ref
        // 重建数组把 todos 抹掉（E2E 假桥接秒回事件全在同一 chunk 必现）
        const todos = Array.isArray(event.data?.todos) ? event.data.todos.slice(0, 51) : []
        if (!todos.length) return
        const ns = event.data?.sender || currentSender
        const nextTodos = (() => {
          const prev = [...messagesRef.current]
          const last = prev[prev.length - 1]
          if (last && last.role === 'assistant' && !last.content && !(last.toolCalls?.length)) {
            return [...prev.slice(0, -1), { ...last, sender: (last.sender || ns) as any, todos }]
          }
          if (last && last.role === 'assistant' && !last.content) {
            return [...prev.slice(0, -1), { ...last, todos }]
          }
          return [...prev, { role: 'assistant' as const, content: '', sender: ns as any, todos, toolCalls: [] }]
        })()
        messagesRef.current = nextTodos
        setMessages(nextTodos)
      } else if (event.type === 'question') {
        // T36（2026-12-04）：本机终端 Agent 提问（done 前发出）——挂当前
        // 气泡问题卡；回复走普通消息通道（后端 resume 续聊带回答继续）
        // （ref 同步写理由同 todo 分支）
        const q = typeof event.data?.question === 'string' ? event.data.question.trim() : ''
        if (!q) return
        const nextQ = (() => {
          const last = [...messagesRef.current]
          const i = last.length - 1
          if (i >= 0 && last[i].role === 'assistant') {
            last[i] = { ...last[i], questions: [...(last[i].questions || []), q].slice(0, 5) }
          } else {
            last.push({ role: 'assistant' as const, content: '', sender: currentSender as any, questions: [q], toolCalls: [] })
          }
          return last
        })()
        messagesRef.current = nextQ
        setMessages(nextQ)
      } else if (event.type === 'cwd') {
        // T37 C1（2026-12-04）：bridge 每轮会话开头上报当前工作目录——
        // cwd 条实时刷新（切换目录后下一条消息即带新值）
        const d = event.data
        if (d && typeof d.cwd === 'string') {
          setCcCwd({ ok: true, cwd: d.cwd, is_git: !!d.is_git, branch: d.branch || '', detail: '' })
        }
      } else if (event.type === 'truncated') {
        // U4 继续生成（2026-10-25）：回答撞 max_tokens 被截断——标记气泡显示「继续生成」
        setMessages((prev) => {
          const last = [...prev]
          const i = last.length - 1
          if (i >= 0) last[i] = { ...last[i], truncated: true }
          return last
        })
      } else if (event.type === 'error') {
        // 展示真实错误信息（截断），便于排查；error 标记进消息（可落库、气泡显示错误卡）；
        // 2026-10-26 截断续写：已有部分回答时挂「继续生成」按钮而不是错误卡
        const errMsg = typeof event.data === 'string' && event.data ? event.data.slice(0, 300) : '请求失败，请重试'
        setMessages((prev) => {
          const last = [...prev]
          const i = last.length - 1
          if (i >= 0) {
            const hasPartial = !!last[i].content && last[i].role === 'assistant'
            last[i] = { ...last[i], content: last[i].content || `请求失败: ${errMsg}`,
                        error: hasPartial ? undefined : `请求失败: ${errMsg}`,
                        ...(hasPartial ? { truncated: true } : {}) }
          }
          return last
        })
        setLoading(false)
      }
    }
    // T33-C3 节奏层揭示回调（本轮流式专用）：把一段文本一次性揭示到最后一条
    // 消息。首块自带原 firstToken 语义（时序交叉渲染：累积思考快照为最终思考/
    // 思考时长结算/sender 落定），后续块纯追加；messagesRef 同步更新（done
    // 收尾与揭示同任务执行，等 render 再同步会读到缺尾段的旧快照）。
    revealRef.current = (text: string, noFeed = false, msgIdx?: number) => {
      const last = [...messagesRef.current]
      // 揭示随播放（2026-12-12）：播放回调带 feed 时锚定的气泡下标——委托
      // 换泡后旧气泡文本仍揭示回原气泡，不串位；缺省仍揭示到最后一条
      const i = msgIdx != null && msgIdx >= 0 && msgIdx < last.length ? msgIdx : last.length - 1
      const next = (() => {
        if (i < 0) return last
        const firstToken = !last[i].content && !last[i].finalReasoning
        const reasoningTime = firstToken && last[i].reasoningTime === undefined && thinkingStartRef.current
          ? Math.max(1, Math.round((Date.now() - thinkingStartRef.current) / 1000)) : undefined
        last[i] = {
          ...last[i],
          content: last[i].content + text,
          sender: (last[i].sender || currentSender) as any,
          ...(reasoningTime ? { reasoningTime } : {}),
          ...(firstToken && last[i].reasoning ? { finalReasoning: last[i].reasoning, reasoning: '' } : {}),
        }
        return last
      })()
      messagesRef.current = next
      // T66-2 回退（2026-12-12）：startTransition 版有「快照覆盖竞态」——
      // transition 排队期间用户发消息（紧急更新）先 commit，随后 pending
      // transition 用不含用户消息的旧快照覆盖 state → 用户气泡消失（用户
      // 实机反馈）。transition 只适合派生状态，不适合「整体快照替换」。
      // 渲染减负收益由 msg_id key + useStableCallback（memo 真正生效）承担。
      setMessages(next)
      // 流式同步朗读（2026-11-26 用户拍板）：主对话云端小元开启自动朗读时
      // 边生成边读——feed 揭示块而非网络块，视觉与朗读同步；CC/执行窗口/
      // 本地模式保持完成后再读
      if (autoReadRef.current && agentKindRef.current === 'chat' && !noOrchestratorReset
          && chatBackendRef.current !== 'local' && text && !paceSilentRef.current && !noFeed) {
        streamingRead.feed(text, i)
      }
    }
    const onError = (msg?: string, ctrl?: AbortController) => {
      const errText = msg || '网络异常，请检查连接'
      // T23-P1：controller 双重校验——旧流的 error 晚到（停止生成后或新流已开）
      // 不得打断新流；只认「仍由本流持有」的收尾
      const s = streamRef.current
      if (!s || (ctrl && s.controller !== ctrl)) return
      // T37-C4：replay 模式断流先按阅读速度揭示已收内容再挂错误态（不丢内容）；
      // closing 防 done/error 双发重复收尾（收尾期间 streamRef 仍由本流持有，
      // 重放中按停止=快进走正常收尾）
      const p = paceRef.current
      if (p.closing) return
      p.closing = true
      paceFinish(() => {
        paceReset()
        streamRef.current = null
        // 2026-10-19 修复：与 stopStream 同病——setMessages 后读 messagesRef 是旧
        // 快照，error 文案从未持久化；先算好数组再渲染+保存
        const errMsgs = (() => {
          const last = [...messagesRef.current]
          const i = last.length - 1
          if (i >= 0) {
            // 2026-10-26 截断续写：流中断但已有部分回答 → 标 truncated，
            // 气泡出现「继续生成」按钮，用户一键接着写（不再只挂错误卡）
            const hasPartial = !!last[i].content && last[i].role === 'assistant'
            last[i] = { ...last[i], content: last[i].content || errText,
                        error: hasPartial ? undefined : errText,
                        ...(hasPartial ? { truncated: true } : {}) }
          }
          return last
        })()
        // 重新生成失败同样回挂其后消息（数据不丢）
        const restored = s ? restoreAfterRegenerate(errMsgs, s.sid) : errMsgs
        setMessages(restored)
        setLoading(false)
        // P1-1：断流也落库（此前 onError 不保存，刷新后部分输出丢失）；
        // 审查修复：与 onDone 同口径走委派双写（否则执行日志落主对话、失败态丢摘要）
        if (s) {
          // T30 P0-5：断流同样补通话摘要卡（终态 task_event 已到暂存区）
          const pendingNotes = pendingCallNotesRef.current
          pendingCallNotesRef.current = []
          const finalMsgs = flushVoiceTranscripts([...restored, ...buildCallNotes(pendingNotes)])
          void (async () => {
            const { decoded, split } = await persistSession(finalMsgs, s.sid, undefined, pendingNotes)
            if (split && sidRef.current === s.sid) {
              const cur = messagesRef.current
              const tailSame = cur.length === finalMsgs.length
                && cur.every((m, i) => m === finalMsgs[i])
              if (tailSame) {
                messagesRef.current = decoded
                setMessages(decoded)
                setFeedbackState((p) => remapFeedback(p, cur, decoded))
              }
            }
            refreshSessions()
            window.dispatchEvent(new Event('yuan-ctx-refresh'))
          })()
        }
      })
    }
    return { onEvent, onError }
  }

  // 多窗口 #16（2026-11-13）：委派块双写——主对话里统筹委派 CC/自动化 的执行段
  // 从主对话落库中剥出，全量落执行窗口会话（切过去可回看完整执行日志）；
  // 主对话只落一条任务卡摘要（带 w/wk 窗口引用），60 条截断不被执行日志吃掉。
  // 任何一步失败都退回全量落主对话（不丢数据）。
  // 返回剥除后的主对话消息（decoded）：调用方用它替换 UI 状态——状态与落库一致，
  // 下一轮保存不会再命中历史委派块（审查修复：此前内存保留 CC 气泡导致每轮重复拆分）。
  // T30 P0-5（2026-11-30）：终态通话 → 主对话摘要卡（与服务端 write_call_note
  // 同构同 id——msg_id="n"+task_id 保存幂等；正文=摘要 + 执行窗口引用 +
  // 通话时长 + 产物计数；失败/中断挂错误与停止标记）。流结束统一追加在
  // 最终回答之后，刷新/换端读服务端注入的同 id 行，不重复
  const buildCallNotes = (notes: any[]): ChatMessage[] => notes.map((d) => {
    const label = AGENT_CONFIG[d.agent as 'claude' | 'automation']?.label || d.agent
    const summary = String(d.summary || '').trim() || '（无文本输出，详见执行窗口）'
    const arts = d.artifacts || {}
    const nArt = (arts.images || []).length + (arts.dashboard ? 1 : 0) + (arts.htmls || []).length
    const extra: string[] = []
    if (d.duration_seconds) extra.push(`通话 ${Math.round(Number(d.duration_seconds))} 秒`)
    if (nArt) extra.push(`产物 ${nArt} 件`)
    const foot = extra.length ? `${label} 窗口（${extra.join(' · ')}）` : `${label} 窗口`
    return {
      role: 'assistant', sender: 'orchestrator', msgType: 'note',
      content: `${summary}\n\n— 完整执行过程与结果见 ${foot}`,
      windowSession: String(d.win_sid || ''), windowKind: d.agent,
      msg_id: d.task_id ? 'n' + d.task_id : undefined,
      ...(d.status === 'failed' ? { error: String(d.error || '') || '执行失败' } : {}),
      ...(d.status === 'cancelled' || d.status === 'stopped' ? { stopped: true } : {}),
    } as any
  })

  const persistSession = async (finalMsgs: ChatMessage[], sid: string, title?: string, callNotes?: any[]) => {
    // #30：编辑重发截断的显式删除列表（handleEditMessage 收集，发送即消费）
    const deletedIds = pendingDeletedIdsRef.current.splice(0)
    if (agentKindRef.current === 'claude' || agentKindRef.current === 'automation') {
      const ok = await saveMessages(sid, finalMsgs.map(encodeMsg), title, deletedIds)
      return { decoded: finalMsgs, split: false, ok }
    }
    // 委派段按发送者分组（审查修复：一轮同时委派 CC+自动化 → 各自落各自窗口）
    const groups: Record<string, ChatMessage[]> = {}
    for (const m of finalMsgs) {
      if (m.role === 'assistant' && (m.sender === 'claude' || m.sender === 'automation')) {
        (groups[m.sender] = groups[m.sender] || []).push(m)
      }
    }
    const kinds = Object.keys(groups) as ('claude' | 'automation')[]
    if (!kinds.length) {
      const ok = await saveMessages(sid, finalMsgs.map(encodeMsg), title, deletedIds)
      return { decoded: finalMsgs, split: false, ok }
    }
    const removed = new Set<ChatMessage>()
    const summaries: ChatMessage[] = []
    let windowAllOk = true
    for (const winKind of kinds) {
      const dlgt = groups[winKind]
      dlgt.forEach((m) => removed.add(m))
      let winSid = ''
      try {
        // 执行窗口会话：上次会话 + 列表校验（sweep 审查修复：已软删的会话
        // loadMessages 返回 200 [] 而非失败，不校验会把日志写进回收站会话）；
        // 无则自动新建并补持久定向（审查修复：此前漏 saveDmTarget，
        // 第二条消息起定向丢失被统筹接管）
        const list = await listSessions(winKind)
        winSid = lastSidByKindRef.current[winKind] || ''
        if (!winSid || !list.some((s) => s.session_id === winSid)) winSid = list[0]?.session_id || ''
        if (!winSid) {
          winSid = await createSession(AGENT_CONFIG[winKind].label, winKind)
          saveDmTarget(winSid, winKind)
        }
        saveLastSid(winKind, winSid)
        // 窗口历史 append（saveMessages 是全量替换语义 → 读旧 + 拼新 = 天然幂等）；
        // 读失败（null）不得当空数组——否则全量替换把窗口历史清空（审查修复）
        const winRows = await loadMessages(winSid)
        if (winRows == null) { windowAllOk = false; break }
        const winMsgs = [...winRows]
        // 指令块：本轮用户原话副本（窗口尾部不是同一指令时追加）
        const userMsg = [...finalMsgs].reverse().find((m) => m.role === 'user')
        const lastRow = winMsgs[winMsgs.length - 1]
        if (userMsg && (lastRow?.role !== 'user' || lastRow.content !== encodeMsg({ ...userMsg }).content)) {
          winMsgs.push(encodeMsg({ ...userMsg, sender: undefined, recipient: undefined }))
        }
        for (const d of dlgt) winMsgs.push(encodeMsg(d))
        // 审查修复：await 且失败可感知（saveMessages 此前吞错，兜底是死代码）
        const ok = await saveMessages(winSid, winMsgs)
        if (!ok) windowAllOk = false
      } catch {
        windowAllOk = false
      }
      // 摘要卡（透传失败/停止状态——审查修复：失败态不得在刷新后丢失）。
      // T30 P0-5：该通话已由服务端注入摘要卡（同 id 已追加进 finalMsgs）时
      // 不再重复生成（异常路径回退：执行事件未被分流、前端仍需双写窗口日志，
      // 但服务端记账链已写过摘要卡）
      if (!(callNotes || []).some((n) => n.agent === winKind)) {
        const lastD = dlgt[dlgt.length - 1]
        const raw = (lastD.content?.trim() || (lastD.toolCalls || []).slice(-1)[0]?.result?.trim() || '')
        const summary = raw.length > 300 ? raw.slice(0, 300) + '…' : (raw || '（无文本输出，详见执行窗口）')
        summaries.push({
          role: 'assistant', sender: 'orchestrator', msgType: 'note',
          content: `${summary}\n\n— 完整执行过程与结果见 ${AGENT_CONFIG[winKind].label} 窗口`,
          windowSession: winSid, windowKind: winKind,
          ...(lastD.error ? { error: lastD.error } : {}),
          ...(lastD.stopped ? { stopped: true } : {}),
        } as any)
      }
    }
    // 主对话：窗口写全成功 → 剥除委派段 + 摘要；否则全量兜底（不丢数据）
    const decoded = windowAllOk
      ? [...finalMsgs.filter((m) => !removed.has(m)), ...summaries]
      : finalMsgs
    const ok = await saveMessages(sid, decoded.map(encodeMsg), title, deletedIds)
    return { decoded, split: true, ok }
  }

  // 剥离委派段后下标整体前移——feedback 按 message_index 定位，必须同步重映射
  // （审查修复：否则点赞挂到错误气泡；#30 消息 id 落地后按 id 定位可退役）
  const remapFeedback = (prev: Record<number, any>, oldMsgs: ChatMessage[], newMsgs: ChatMessage[]) => {
    const seen = new Map<ChatMessage, number>()
    oldMsgs.forEach((m, i) => { if (!seen.has(m)) seen.set(m, i) })
    const map = new Map<number, number>()
    newMsgs.forEach((m, ni) => { const oi = seen.get(m); if (oi !== undefined) map.set(oi, ni) })
    const next: Record<number, any> = {}
    for (const [k, v] of Object.entries(prev)) {
      const nk = map.get(Number(k))
      if (nk !== undefined) next[nk] = v
    }
    return next
  }

  // 排队消息链式出队（T16 批次 2，2026-11-18）：AI 空闲（流完成/停止生成）时
  // 自动发送下一条。守卫：无在途流 + drain 防重入 + 会话未切换（切会话已清队列）
  const drainPendingQueue = () => {
    if (queueDrainingRef.current || streamRef.current) return
    const q = pendingSendQueueRef.current
    if (!q.length) return
    if (!sidRef.current) { q.length = 0; return }
    queueDrainingRef.current = true
    const item = q.shift()!
    const prevMsgs = [...messagesRef.current, {
      role: 'user' as const, content: item.text, images: item.images,
      // voiceMsgId 复用（语音转录已落库 id）；普通消息新生成 id
      msg_id: item.voiceMsgId || newMsgId(),
    }]
    messagesRef.current = prevMsgs
    setMessages(prevMsgs)
    setSendTick((t) => t + 1)
    queueDrainingRef.current = false
    sendMessages(prevMsgs, item.text, item.images)
  }

  // 通用发送链路：msgs 为发送时的完整消息数组（不含新的 assistant 占位气泡），
  // 普通发送与「修改后截断重发」共用；sid 在发送时捕获，防止流式期间切换会话写错库。
  // 注意：Claude 桥接模式按 cloud session_id 续接 claude 会话（无法回退），
  // 修改重发等同「继续对话」，模型仍记得修改前的上下文。
  const sendMessages = (msgs: ChatMessage[], prompt: string, sentImages?: string[], title?: string) => {
    const sid = sidRef.current
    // T33-C3：新流开跑前清节奏引擎（上轮残留积压/timer 作废；revealRef 由
    // 本轮 makeStreamHandlers 覆盖）
    paceReset()
    setLoading(true)
    // 普通消息自动撤销未决审批（桥接侧会 deny pending 后正常处理）
    setPendingApproval(null)
    // 执行窗口会话（dmTargets）持久定向；主对话走统筹自行路由——
    // @ 面板与粘性定向已退役（多窗口 v2，2026-11-13）。审查修复：执行窗口按
    // 窗口类型兜底定向——自动建窗的会话可能暂无 dmTargets 映射（刚写入 state
    // 未更新 ref 的窗口期），且不再有「单次定向复位」清掉窗口固定定向
    // 娱乐模式（E1）：不委派——忽略窗口定向，纯云端小元AI 回答
    const dmTarget = entMode ? '' : (dmTargetsRef.current[sid] || '')
    const kindTarget = entMode ? '' : ((agentKindRef.current === 'claude' || agentKindRef.current === 'automation') ? agentKindRef.current : '')
    const target = dmTarget || kindTarget || (entMode ? '' : targetAgentRef.current)
    const isClaude = !entMode && (target === 'claude' || chatMode === 'claude')
    // 防重复发送（2026-11-18）：msgs 末条即本轮 prompt，后端还会把 prompt
    // 单独追加为末条 user——同文时从历史剥掉，否则模型把最新问题看两遍
    // （分享会话实测模型自报「本条出现 2 次」）；prompt 的信封（recipient 定向
    // target / turn 计数）由后端按 target 字段构造，此处剥掉不丢信息
    const last = msgs[msgs.length - 1]
    const histMsgs = last && last.role === 'user' && last.content === prompt
      ? msgs.slice(0, -1) : msgs
    const history = buildHistoryWithToolContext(histMsgs)
    const placeholderSender = entMode ? 'orchestrator'
      : target && AGENT_CONFIG[target]
        ? target
        : chatMode === 'cloud' ? 'orchestrator' : 'local'
    setMessages([...msgs, { role: 'assistant', content: '', sender: placeholderSender as any, toolCalls: [], msg_id: newMsgId() }])
    thinkingStartRef.current = Date.now()  // 思考时长起点（首个回答 token 结算）

    const { onEvent, onError } = makeStreamHandlers(isClaude || (!entMode && !!dmTarget))
    const controller = streamChat(
      { model, temperature: 0.7, prompt, images: sentImages, history, system_prompt: sysPrompt,
        session_id: sid, claude: isClaude,
        // sweep 审查修复：force_cloud 优先级高于 chat_backend——离线时 chatMode 自动
        // 落 cloud 会把执行窗口请求推去云端兜底（role_hint 冒充执行体），
        // 执行窗口必须关掉 force_cloud 才能真正强制本机
        force_cloud: !isClaude && (chatMode === 'cloud' || entMode) && (agentKindRef.current === 'chat' || agentKindRef.current === 'feedback'),
        reasoning_effort: effort, target_agent: target || undefined, chat_mode: entMode ? 'entertainment' : 'work',
        // 审查修复：执行窗口强制本机（local 语义=离线报错不回退）——用户在主对话
        // 把执行位置设为云端后，执行窗口发送不得被云端兜底冒充智能体
        chat_backend: entMode ? 'cloud' : ((agentKindRef.current === 'claude' || agentKindRef.current === 'automation') ? 'local' : chatBackend),
        // T56：CC 请求带上所属项目（云端解析目录下发本机，机器侧幂等就绪）
        project_id: isClaude ? (currentProjectIdRef.current ?? undefined) : undefined },
      onEvent, onError,
      (ctrl: AbortController, displayContent?: string) => {
        const s = streamRef.current
        // T23-P1：controller + sid 双重校验——旧流的 done 晚到（停止生成后或
        // 新流已开）不打断新流；只认「仍由本流持有」的收尾
        if (!s || s.controller !== ctrl) return
        // T37-C4：onError 已接管收尾（重放揭示中）时让位，防双收尾
        const p = paceRef.current
        if (p.closing) return
        p.closing = true
        // T33-C3 display_content 兜底（直接命令无 token 事件）+ 揭示随播放：
        // 同步路径先把兜底内容入节奏管线（喂 TTS → 播放揭示 → 延迟收尾），
        // 落库内容=揭示后全量；finalize 内的兜底揭示按同步路径跳过（内容
        // 经播放揭示后已非空）
        // 重复修复（2026-12-12 用户报「气泡内容重复两遍」）：replay/同步路径
        // 下 token 尚在缓冲（或已喂 TTS）未揭示，lastMsg.content 仍为空——
        // 仅凭 !content 判定会把兜底内容二次入队拼成双份；hadToken 守卫
        // 只在「全程无 token 事件」的流里放行兜底（直接命令才走这里）
        if (typeof displayContent === 'string' && displayContent.trim()
          && syncReadOn() && !paceRef.current.hadToken) {
          const lastMsg = messagesRef.current[messagesRef.current.length - 1]
          if (lastMsg && lastMsg.role === 'assistant' && !lastMsg.content && !lastMsg.finalReasoning) {
            paceEnqueue(displayContent)
          }
        }
        // T33-C3 有界尾速 flush（stream 模式 ≤120 字立即、大积压 ≤3s）+
        // T37-C4 拿全后重放（replay 模式按阅读速度）：揭示完再收尾——
        // 收尾读 messagesRef 才能拿到完整内容；揭示期间用户可能按停止/开新流，
        // finalize 内重校验守卫让路
        paceFinish(() => {
        const s2 = streamRef.current
        if (!s2 || s2.controller !== ctrl) { p.closing = false; return }
        streamRef.current = null
        // 会话切换守卫兜底：流结束时 sid 已变（异常路径）→ 不写库、不处理
        if (s2.sid !== sid) { setLoading(false); return }
        // done.display_content 兜底（T33-C3）：直接命令（算数/时间等）后端无
        // token 事件——累积内容为空时用 done 带的完整结果补齐（走揭示回调，
        // 朗读与视觉同源）；正常流式已有内容则不覆盖
        if (typeof displayContent === 'string' && displayContent.trim()) {
          const lastMsg = messagesRef.current[messagesRef.current.length - 1]
          if (lastMsg && lastMsg.role === 'assistant' && !lastMsg.content && !lastMsg.finalReasoning) {
            revealRef.current?.(displayContent)
          }
        }
        setLoading(false)
        setLiveDelegates({})  // T3：流结束清委派实时状态（task_event 未发 done 的兜底）
        // 2026-11-26 流式同步朗读：主对话云端小元边生成边读——流结束读剩余缓冲；
        // 流式已在读时不触发整段朗读（避免双读）；其余场景（本地/CC/未开自动朗读）
        // 保持 tick 整段读机制
        if (autoRead && agentKindRef.current === 'chat' && !isClaude && chatBackend !== 'local') {
          streamingRead.finish()
        } else if (autoRead) {
          setAutoReadTick((t) => t + 1)  // 触发最后一条 AI 气泡自动朗读
        }
        // 重新生成回挂：其后消息接回后再落库（全量替换，顺序错了就是数据丢失）
        const restored = restoreAfterRegenerate(messagesRef.current, sid)
        messagesRef.current = restored
        setMessages(restored)
        // T30 P0-5：终态通话摘要卡统一追加在最终回答之后（与服务端注入
        // 同 id，保存幂等——主对话只留进度/时长/摘要，执行细节在窗口）
        const pendingNotes = pendingCallNotesRef.current
        pendingCallNotesRef.current = []
        const finalMsgs = flushVoiceTranscripts([...restored, ...buildCallNotes(pendingNotes)])
        // 多窗口 #16：委派块双写（执行日志 → 执行窗口会话，主对话只落任务卡摘要）；
        // 审查修复：保存后把 UI 状态换成剥除后的版本（状态与落库一致，
        // 下一轮不会重复拆分历史委派块；feedback 下标同步重映射）
        void (async () => {
          const { decoded, split } = await persistSession(finalMsgs, sid, title, pendingNotes)
          // sweep 审查修复：替换 UI 前校验尾部同一性——persist 的 await 期间
          // 用户可能已发出下一条消息（或 syncPoll 合入对端消息），此时整组替换
          // 会把新消息抹掉；尾部不匹配则放弃替换（状态保留，库里已是摘要版）
          if (split && sidRef.current === sid) {
            const cur = messagesRef.current
            const tailSame = cur.length === finalMsgs.length
              && cur.every((m, i) => m === finalMsgs[i])
            if (tailSame) {
              messagesRef.current = decoded
              setMessages(decoded)
              setFeedbackState((p) => remapFeedback(p, cur, decoded))
            }
          }
          // 会话日期更新（2026-10-19 修复）：等 /chat/save 落库提交后再刷新列表——
          // 此前未 await，列表查询先于保存提交返回旧 update_time，旧对话日期永不更新
          refreshSessions()
          window.dispatchEvent(new Event('yuan-ctx-refresh'))  // 上下文用量徽标即时刷新
          // T33-C4：追问预测后置——落库/解码替换完成后再异步拉取挂气泡
          // （避免与 tailSame 替换竞态；旧后端 SSE suggestions 分支仍兼容，
          // 同值覆盖无副作用）
          void fetchFollowups(sid).then((items) => {
            if (!items.length || sidRef.current !== sid) return
            setMessages((prev) => {
              const next = [...prev]
              for (let i = next.length - 1; i >= 0; i--) {
                if (next[i].role === 'assistant') { next[i] = { ...next[i], suggestions: items }; break }
              }
              return next
            })
          })
          // T59-C2 气泡下轻提示：/chat/save 后候选 worker 异步生成（LLM 数秒~十几秒，
          // 旧单次 6s 查询常扑空）——改为每 4s 轮询至多 8 次（32s），命中即亮
          // 「要不要存成笔记？」；序列号作废机制：期间新发送/切会话则旧轮询失效
          const pollSeq = ++hintPollSeqRef.current
          const pollNoteHint = (tries: number) => {
            if (tries <= 0 || hintPollSeqRef.current !== pollSeq || sidRef.current !== sid) return
            window.setTimeout(() => {
              if (hintPollSeqRef.current !== pollSeq || sidRef.current !== sid) return
              fetch(`${API_BASE}/planet/candidates?status=pending&session_id=${sid}`, { headers: authHeaders() })
                .then((r) => (r.ok ? r.json() : null))
                .then((d) => {
                  if (hintPollSeqRef.current !== pollSeq || sidRef.current !== sid) return
                  if (d?.items?.length) { setNoteHint(d.items.length); return }
                  pollNoteHint(tries - 1)
                })
                .catch(() => { if (hintPollSeqRef.current === pollSeq) pollNoteHint(tries - 1) })
            }, 4000)
          }
          pollNoteHint(8)
        })()
        // T23-P1：drain 移到最后——排队消息发送会 setLoading(true) 开新流，
        // 此前 drain 在 setLoading(false) 之前执行，新流的 loading 被本函数
        // 末尾的 setLoading(false) 覆盖（生成中可再发消息的竞态根因）
        drainPendingQueue()
        })  // paceFinish 收尾结束（done 有界尾速 flush 之后）
      },
      false,
      // #28（2026-11-14）：SSE 自动重连——重试前重置占位气泡（新流从头续显，
      // 旧 token/工具卡清掉防重复；落库因消息 id 幂等不受影响）
      () => {
        // T33-C3：重连从头续显——旧节奏积压作废（revealRef 保留，同流复用）
        paceReset()
        setMessages((prev) => {
          const next = [...prev]
          const last = next[next.length - 1]
          if (last && last.role === 'assistant') {
            next[next.length - 1] = { ...last, content: '', toolCalls: [], reasoning: '', finalReasoning: '' }
          }
          messagesRef.current = next
          return next
        })
      },
    )
    streamRef.current = { sid, controller }
  }

  const handleSend = useStableCallback((textOverride?: string, voiceMsgId?: string) => {
    const text = (textOverride ?? input).trim()
    if (!currentSid) { flashNotice('请先选择或创建一个会话'); return }
    // sweep 审查修复：历史加载失败时禁止发送——/chat/save 全量替换会清空既有历史
    if (loadFailed) { flashNotice('历史加载失败：直接发送会覆盖本会话历史，请刷新页面重试'); return }
    if (!text) return
    // T59-C2：新消息发出 → 旧「要不要存成笔记？」轻提示熄灭（归属上一轮回复），
    // 序列号 +1 作废仍在跑的轮询（本轮回复完成后再重新轮询亮起）
    hintPollSeqRef.current += 1
    setNoteHint(0)
    // T30 P1-7：attach 通话过滤中发直聊 → 自动退出该通话视图（新消息无
    // task_id，留在过滤态会让用户以为消息丢了）
    if (agentKindRef.current !== 'chat' && filterTaskId) { setFilterTaskId(''); setFilterGoal('') }
    const sentImages = images.length > 0 ? [...images] : undefined
    // T16 批次 2（2026-11-18）：生成中 Enter = 排队自动发送（原行为=阻断提示）；
    // 「停止」按钮保留显式停止。队列上限 5 条，流完成/停止后链式出队
    if (loading) {
      const q = pendingSendQueueRef.current
      if (q.length >= 5) { flashNotice('排队已满（最多 5 条），请先等 AI 回答完'); return }
      q.push({ text, images: sentImages, voiceMsgId })
      setImages([]); setInput('')
      flashNotice(`消息已排队（第 ${q.length} 条），AI 回答完后自动发送`)
      return
    }
    // voiceMsgId：语音发送复用转录落库的 msg_id（单一写路径——save upsert 幂等、
    // 轮询去重生效；2026-11-16 修复「语音消息显示两遍」根因）；
    // 普通消息创建即赋 id（2026-11-18 修复「整段对话重复 12 遍」：保存时才补 id
    // 在 X5 等环境每次生成新 id，历史全量重插）
    const prevMsgs = [...messages, {
      role: 'user' as const, content: text, images: sentImages,
      msg_id: voiceMsgId || newMsgId(),
    }]
    setMessages(prevMsgs)
    setSendTick((t) => t + 1)
    setImages([]); setInput('')
    sendMessages(prevMsgs, text, sentImages)
  })

  // T66-2（2026-12-11）：「继续生成」回调稳定化——原 inline arrow 每次渲染
  // 新引用打穿 MessageBubble memo（onContinue 传给每个气泡）
  const continueSend = useStableCallback(() => handleSend('继续'))

  // 修改用户消息：替换内容 → 截断其后所有消息 → 重新发送
  const handleEditMessage = useStableCallback((index: number, newContent: string) => {
    if (loading || !newContent.trim() || !currentSid) return
    // 2026-10-25 数据保护：修改会截断其后所有消息（语义必然）——有后续消息时
    // 两步确认已上移到气泡内保存按钮（2026-12-12：window.confirm 在微信内置
    // 浏览器经常不弹/静默取消，手机端保存「没反应」；确认态在 MessageBubble
    // 内武装，本函数直接执行截断重发）
    const base = [...messages]
    base[index] = { ...base[index], content: newContent.trim() }
    const truncated = base.slice(0, index + 1)
    // #30：被截断消息的 id 进显式删除列表（落库时按 id 删，不再依赖全量替换）
    const dropped = messages.slice(index + 1)
    pendingDeletedIdsRef.current = dropped.map((m) => m.msg_id).filter((x): x is string => !!x)
    setMessages(truncated)
    // 2026-10-19 修复：与重新生成同规则——截断其后消息的点赞/点踩态一并清理，
    // 否则孤儿点赞挂到随后新建的助手消息上
    setFeedbackState((p) => {
      const next = { ...p }
      // #30：被截断消息的反馈键（msg_id 或下标）一并清理
      const dropKeys = new Set(dropped.map((m) => (m.msg_id || String(messages.indexOf(m)))).filter(Boolean))
      Object.keys(next).forEach((k) => { if (dropKeys.has(k) || Number(k) > index) delete next[k] })
      return next
    })
    setSendTick((t) => t + 1)
    setEditingIndex(null)
    sendMessages(truncated, newContent.trim(), base[index].images)
  })

  // 重新生成（AI 气泡，点踩后）：只替换本条气泡——其后的对话保留（2026-10-25
  // 修复：此前截断其后所有消息 = 静默数据丢失）；重发它前面的最后一条用户消息
  // （复用修改重发的 SSE 链路；Claude 桥接模式同修改重发一样是续接语义，
  // 无法真正回退）
  const handleRegenerate = useStableCallback((index: number) => {
    if (loading || !currentSid) return
    const ai = messages[index]
    if (!ai || ai.role !== 'assistant') return
    let ui = -1
    for (let i = index - 1; i >= 0; i--) {
      if (messages[i].role === 'user') { ui = i; break }
    }
    if (ui < 0) return  // 前面没有用户消息 → 无从重发
    const userMsg = messages[ui]
    const after = messages.slice(index + 1)
    pendingAfterRef.current = after.length ? { sid: currentSid, index, after } : null
    // #30 修复（2026-11-26）：「重新生成」此前不收集被替换消息的删除清单——
    // 旧 AI 回答（有 msg_id）残留库中，刷新后旧新回答混排（展示内容错乱/
    // 不完整的直接原因）。本条旧回答进显式删除列表，其后消息回挂保留。
    const replaced = messages.slice(index, index + 1)
    pendingDeletedIdsRef.current = replaced.map((m) => m.msg_id).filter((x): x is string => !!x)
    setMessages(messages.slice(0, index))
    // 只清理本条反馈态；其后消息的反馈保留（回挂后按 shift 重映射）
    setFeedbackState((p) => {
      const next = { ...p }
      delete next[index]
      return next
    })
    setEditingIndex(null)
    setSendTick((t) => t + 1)
    sendMessages(messages.slice(0, index), String(userMsg.content || ''), (userMsg as any).images)
  })

  // 重新生成回挂（2026-10-25）：流结束后把暂存的其后消息按原序接回，
  // 并重映射反馈下标（新回答气泡数与原来不同时整体平移）
  const restoreAfterRegenerate = (base: ChatMessage[], sid: string): ChatMessage[] => {
    const pa = pendingAfterRef.current
    if (!pa || pa.sid !== sid) return base
    pendingAfterRef.current = null
    const restored = [...base, ...pa.after]
    const shift = base.length - pa.index - 1
    if (shift !== 0) {
      setFeedbackState((p) => {
        const next: typeof p = {}
        Object.entries(p).forEach(([k, v]) => {
          const n = Number(k)
          next[n > pa.index ? n + shift : n] = v
        })
        return next
      })
    }
    return restored
  }

  // 点赞/点踩 三态互斥：乐观更新 + 失败回滚 + pending 防并发（流式期间禁止索引操作）
  // #30（2026-11-14）：反馈按消息 id 定位（msg_id 作键，消息增删不错位）；
  // 旧数据无 id 时回落下标键
  const handleFeedback = useStableCallback(async (msgId: string | number, index: number, kind: 'like' | 'dislike') => {
    const key = typeof msgId === 'string' && msgId ? msgId : String(index)
    if (loading || feedbackPendingRef.current.has(key) || !currentSid) return
    const cur = feedback[key] || { liked: false, disliked: false }
    const next = kind === 'like'
      ? { liked: !cur.liked, disliked: false }
      : { liked: false, disliked: !cur.disliked }
    const state = next.liked ? 'like' : next.disliked ? 'dislike' : 'none'
    feedbackPendingRef.current.add(key)
    setFeedbackState((p) => ({ ...p, [key]: next }))
    const ok = await setFeedback(currentSid, index, state, typeof msgId === 'string' ? msgId : undefined)
    if (!ok) setFeedbackState((p) => ({ ...p, [key]: cur }))
    feedbackPendingRef.current.delete(key)
  })

  // ---- 举报（C7 投诉举报机制，2026-10-29）：AI 气泡举报按钮 → 弹窗选原因 → 落工单 ----
  const REPORT_REASONS = ['违法违规内容', '虚假信息', '有害内容', '侵犯个人权益', '其他']
  const [reportIndex, setReportIndex] = useState<number | null>(null)
  const [reportReason, setReportReason] = useState('')
  const [reportDetail, setReportDetail] = useState('')
  const [reportDone, setReportDone] = useState(false)
  const [reportSubmitting, setReportSubmitting] = useState(false)
  const [reportError, setReportError] = useState('')

  const handleReport = useStableCallback((index: number) => {
    if (loading || !currentSid) return
    setReportIndex(index)
    setReportReason('')
    setReportDetail('')
    setReportDone(false)
    setReportError('')
  })

  const submitReport = async () => {
    if (!reportReason || reportIndex === null || !currentSid || reportSubmitting) return
    setReportSubmitting(true)
    setReportError('')
    const reason = reportDetail.trim() ? `${reportReason}：${reportDetail.trim()}` : reportReason
    const ok = await reportMessage(currentSid, reportIndex, reason)
    setReportSubmitting(false)
    if (ok) setReportDone(true)
    else setReportError('提交失败，请稍后重试')
  }

  // 审批决议：Claude 桥接审批走 claude-stream；云端直连审批（V1-2 gate）走 /stream
  const handleDecision = (approve: boolean) => {
    const pa = pendingApproval
    setPendingApproval(null)
    if (!pa || !currentSid) return
    streamChat(
      { model, temperature: 0.7, prompt: '', history: [], system_prompt: sysPrompt,
        session_id: currentSid, decision: { decision_id: pa.decision_id, approve }, claude: pa.claude },
      () => {}, () => {},
      () => { setLoading(false) },
    )
  }

  // T30 P1-6（2026-11-30）：侧栏智能体清单——统筹置顶固定行由 Sidebar 内置，
  // 本地 agent 两行从 /agent/status 用户注册表动态派生：在线 + 能力声明悬浮提示
  // 能力名 → 中文标签：script_* 走 SCRIPT_LABELS，历史三能力名兜底，未知原样
  const CAP_EXTRA: Record<string, string> = { claude_code: 'Claude Code 桥接', analysis: '数据分析', collection: '数据采集', automation: '浏览器自动化' }
  const capLabel = (c: string): string => CAP_EXTRA[c] || SCRIPT_LABELS[c] || c
  const capTip = (caps: string[], exclude?: string): string =>
    (caps || []).filter((c) => c !== exclude).map(capLabel).slice(0, 6).join('、')
  const claudeDevs = localAgents.filter((a) => (a.capabilities || []).includes('claude_code'))
  const autoDevs = localAgents.filter((a) => (a.capabilities || []).some((c: string) => c !== 'claude_code'))
  // T42（2026-12-05）自动化下线：侧栏执行窗口只露 CC——automation 不再有
  // 新窗口入口；历史 automation 会话仍可按会话列表打开（只读，见 InputArea）
  const windowAgentRows: { key: 'claude'; label: string; fullLabel: string; color: string; online: boolean; tip: string }[] = [
    { key: 'claude', label: 'CC', fullLabel: 'Claude Code 独立窗口', color: '#d97757',
      online: claudeOnline,
      tip: claudeDevs.slice(0, 3).map((a) => `${a.agent_name}：${capTip(a.capabilities)}`).join('；') },
  ]

  // T30 P1-7（2026-12-01）：执行窗口身份卡——本窗口 agent 的能力声明
  //（多设备取并集，最多 4 枚 chip）+ 在线设备名
  const kindDevs = agentKind === 'claude' ? claudeDevs : autoDevs
  const kindCaps = Array.from(new Set(
    kindDevs.flatMap((a) => a.capabilities || [])
      .filter((c) => agentKind === 'claude' || c !== 'claude_code'),
  )).slice(0, 4)
  const kindDevTip = kindDevs.slice(0, 2).map((a) => a.agent_name).join('、')
    + (kindDevs.length > 2 ? ` 等 ${kindDevs.length} 台` : '')
  // attach 通话过滤：窗口只显示该通话的指令块（i+task_id）与执行卡（d+task_id）
  const displayMessages = ((agentKind === 'claude' || agentKind === 'automation') && filterTaskId)
    ? messages.filter((m) => m.msg_id === 'i' + filterTaskId || m.msg_id === 'd' + filterTaskId)
    : messages

  // T30 P1-7：执行窗口布局（身份卡 + 通话过滤横幅 + 消息流 + 任务列表面板）
  // 与 chat 窗口共用同一 ChatView（messages 已是过滤后口径）
  const chatViewEl = <ChatView
        messages={displayMessages} loading={loading}
        agentKind={agentKind}
        setExpandedImage={setExpandedImage}
        input={input} setInput={setInput} handleSend={handleSend}
        images={images} setImages={setImages}
        currentSid={currentSid}
        sessions={sessions}
        dmTarget={dmTargets[currentSid] || ''}
        ccActivity={ccActivity}
        claudeOnline={claudeOnline}
        autoRead={autoRead}
        autoReadTick={autoReadTick}
        pendingApproval={pendingApproval} handleDecision={handleDecision}
        likes={feedback} editingIndex={editingIndex} setEditingIndex={setEditingIndex}
        onEditMessage={handleEditMessage} onFeedback={handleFeedback} onReport={handleReport}
        onRegenerate={handleRegenerate} onContinue={continueSend}
        onStartVoiceCall={startVoiceCallWithPermission}
        // T33-C2：微信式按住说话与 VoiceCall 弹卡同一桥接（落库/发送链路同源）
        voiceBridge={{
          ensureSession: ensureVoiceSession,
          onTranscript: handleVoiceTranscript,
          onSendText: (text, msgId) => { setInput(''); handleSend(text, msgId) },
        }}
        entMode={entMode} toggleEntMode={toggleEntMode}
        onStop={stopStream} notice={notice}
        onSuggest={handleSend}
        sendTick={sendTick}
        onOpenPanel={handleOpenPanel}
        onSwitchWindow={handleSwitchKind}
        onShareMessage={handleShareMessage}
        onShareCodeBlock={handleShareCodeBlock}
        noteHint={noteHint}
        onNoteHintClick={() => handleOpenPanel('/chat/planet')}
      />
  // attach：进入该通话（面板高亮 + 窗口只显示此任务日志）；手机先收面板露出日志
  const handleAttachCall = (taskId: string, goal: string) => {
    setFilterTaskId(taskId); setFilterGoal(goal)
    if (isMobile) setTaskPanelOpen(false)
  }
  const handleClearCallFilter = () => { setFilterTaskId(''); setFilterGoal('') }

  return (
    <>
    <style>{`
      @media (max-width: 768px) {
        /* T33-C1（2026-12-03）：手机消息区 4px→8px 边距；T47 气泡全宽
           （列内铺满，与业界 AI 消息形态一致） */
        .chat-main { padding: 12px 8px !important; }
        /* 回到底部按钮：手机放大触控目标（36 → 44px，接近触控标准） */
        .yuan-jump-bottom { width: 44px !important; height: 44px !important; bottom: 12px !important; }
        .chat-welcome { padding: 3vh 8px 24px !important; }
        .chat-welcome h1 { font-size: 20px !important; }
        .chat-input-area { padding: 6px 6px 10px !important; }
        .chat-input-inner { max-width: 100% !important; }
        .chat-input-area textarea { font-size: 16px !important; }
        /* 推荐问题横滑一行（手机不换行堆叠） */
        .chat-suggest-row { flex-wrap: nowrap !important; overflow-x: auto !important; padding-bottom: 4px; scrollbar-width: none; }
        .chat-suggest-row::-webkit-scrollbar { display: none; }
      }
      @media (max-width: 480px) {
        .chat-msg-bubble { font-size: 13px !important; padding: 8px 12px !important; }
        .chat-welcome h1 { font-size: 18px !important; }
        .chat-input-area textarea { font-size: 16px !important; }
        .chat-tool-row { flex-wrap: wrap !important; gap: 6px !important; padding: 0 10px 8px !important; }
        /* 小屏藏低频按钮：下载聊天记录（桌面端悬浮提示按钮） */
        .chat-tool-download { display: none !important; }
        .msg-edit-textarea { font-size: 16px !important; }
      }
      /* 气泡内操作行常显（图标本身 0.65 → 1 hover 微反馈） */
      .msg-actions { opacity: 1; }
      /* 朗读中波形动画 */
      @keyframes msgReadBar {
        0%, 100% { transform: scaleY(0.45); opacity: 0.55; }
        50% { transform: scaleY(1.15); opacity: 1; }
      }
    `}</style>
    <div style={{ height: '100%', display: 'flex', position: 'relative' }}>
      <Sidebar sessions={sessions} currentSid={currentSid} sidebarOpen={sidebarOpen} isMobile={isMobile}
        agents={windowAgentRows} orchestratorBadge={pendingApprovalCount} hasLocalDevice={hasLocalDevice}
        activeKind={agentKind} onSwitchKind={handleSwitchKind} showSwitcher={!entMode}
        onNewSession={handleNewSession} onSelect={handleSelectSession} onDelete={handleDeleteSession} onRename={handleRenameSession} onDemoteMain={handleDemoteMain} onOpenTrash={openTrash} onShare={handleShareSession} />

      {sidebarOpen && <div className="mobile-sidebar-backdrop" onClick={() => setSidebarOpen(false)} />}

      <div onClick={() => setSidebarOpen(!sidebarOpen)} className="yuan-tip yuan-tip-down" data-tip={sidebarOpen ? '收起侧栏' : '展开侧栏'} aria-label={sidebarOpen ? '收起侧栏' : '展开侧栏'}
        style={{
          position: 'absolute', left: isMobile ? 0 : (sidebarOpen ? 258 : 0), top: 64, zIndex: 10,
          padding: '12px 4px', borderRadius: '0 8px 8px 0',
          background: 'var(--bg-primary)', cursor: 'pointer', color: 'var(--text-secondary)',
          border: '1px solid var(--border)',
          borderLeft: (!isMobile && sidebarOpen) ? 'none' : '1px solid var(--border)',
          boxShadow: (!isMobile && sidebarOpen) ? '1px 1px 4px var(--shadow-sm)' : '0 1px 3px var(--shadow-sm)',
          lineHeight: 1, transition: 'left 0.2s', display: 'flex', alignItems: 'center',
        }}
      >{sidebarOpen ? <ChevronLeftIcon size={12} /> : <ChevronRightIcon size={12} />}</div>

      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        {/* 后台执行中指示条（多窗口 P3 升级：按智能体分组——计划队列 + CC 执行；
            只显示不动手，点击切到对应执行面） */}
        {(activePlans.length > 0 || (ccBusy && agentKind === 'chat')
          || (Object.keys(liveDelegates).length > 0 && agentKind === 'chat')) && (
          <div style={{
            margin: '8px 16px 0', display: 'flex', alignItems: 'center', gap: 8,
            padding: '6px 12px', borderRadius: 8,
            background: 'var(--bg-primary)', border: '1px solid var(--border)',
            fontSize: 12, color: 'var(--text-secondary)',
            boxShadow: '0 1px 3px var(--shadow-sm)',
          }}>
            <span style={{
              width: 7, height: 7, borderRadius: '50%', background: 'var(--warning)', flexShrink: 0,
              animation: 'pulse 1.2s ease-in-out infinite',
            }} />
            <span style={{ fontWeight: 600, color: 'var(--text-primary)', whiteSpace: 'nowrap' }}>
              后台执行中
            </span>
            {activePlans.length > 0 && (
              <span onClick={() => handleOpenPanel('/chat/plan')} className="yuan-tip" data-tip="打开计划面板"
                aria-label="打开计划面板"
                style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap', borderRadius: 999, padding: '1px 9px', border: '1px solid var(--border)', lineHeight: 1.7 }}>
                计划 {activePlans.length}
              </span>
            )}
            {ccBusy && agentKind === 'chat' && (
              <span onClick={() => handleSwitchKind('claude')} className="yuan-tip" data-tip="切到 Claude Code 执行窗口"
                aria-label="切到 Claude Code 执行窗口"
                style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap', borderRadius: 999, padding: '1px 9px', border: `1px solid ${AGENT_CONFIG.claude.color}`, color: AGENT_CONFIG.claude.color, lineHeight: 1.7 }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: AGENT_CONFIG.claude.color, animation: 'pulse 1.2s ease-in-out infinite' }} />
                CC 执行中
              </span>
            )}
            {agentKind === 'chat' && Object.entries(liveDelegates).map(([agent, c]) => (
              <span key={agent} onClick={() => handleSwitchKind(agent as any)} className="yuan-tip"
                data-tip={`切到 ${AGENT_CONFIG[agent as 'claude' | 'automation']?.label || agent} 执行窗口`}
                aria-label="切到执行窗口"
                style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap', borderRadius: 999, padding: '1px 9px', border: `1px solid ${AGENT_CONFIG[agent as 'claude' | 'automation']?.color || 'var(--border)'}`, color: AGENT_CONFIG[agent as 'claude' | 'automation']?.color || 'var(--text-secondary)', lineHeight: 1.7 }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: AGENT_CONFIG[agent as 'claude' | 'automation']?.color || 'var(--text-secondary)', animation: 'pulse 1.2s ease-in-out infinite' }} />
                {AGENT_CONFIG[agent as 'claude' | 'automation']?.label || agent} 执行中
                {c.phase ? ` · ${c.phase}` : ''}{c.progress?.percent ? ` ${c.progress.percent}%` : ''}
              </span>
            ))}
            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>
              {activePlans.length > 0
                ? activePlans.map((p) => `「${p.title}」${p.done_steps}/${p.total_steps}`).join(' · ')
                : (ccActivity?.latest?.message || '')}
            </span>
          </div>
        )}
        {/* T59-C2（2026-12-10 拍板 D2）：候选轻提示已从输入区上方迁至气泡下
            （ChatView 内最后一条气泡正下方小字条「要不要存成笔记？」） */}
        {!currentSid ? (
          initFailed ? (
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
              <div style={{ fontSize: 14, color: 'var(--text-secondary)' }}>会话加载失败，请检查网络后重试</div>
              <button onClick={() => { setInitFailed(false); window.location.reload() }}
                style={{ padding: '6px 20px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-primary)', color: 'var(--text-primary)', fontSize: 13, cursor: 'pointer' }}>
                重新加载
              </button>
            </div>
          ) : (
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
              正在进入对话…
            </div>
          )
        ) : (
          <>
          {wxTip && (
        <div style={{
          margin: '8px 12px 0', padding: '8px 12px', borderRadius: 8,
          background: 'var(--warning-soft)', border: '1px solid var(--warning)',
          fontSize: 12.5, color: 'var(--text-primary)', display: 'flex',
          alignItems: 'center', gap: 8, flexShrink: 0,
        }}>
          <span style={{ flex: 1, lineHeight: 1.6 }}>
            微信内置浏览器对长回复的流式支持不佳，可能出现截断——建议点右上角「···」用系统浏览器打开本页
            （打开后分享 →「添加到主屏幕」，像 App 一样全屏使用）。
          </span>
          <button onClick={dismissWxTip} aria-label="知道了"
            style={{ background: 'none', border: 'none', cursor: 'pointer',
                     color: 'var(--text-muted)', fontSize: 12, flexShrink: 0, padding: '2px 6px' }}>
            知道了
          </button>
        </div>
      )}
      {/* PWA 安装横幅（T17，2026-11-18）：Chrome/Edge 捕获到安装事件且未拒绝过时提示；
          拒绝后记档不再烦（设置页「安装到桌面」卡随时可再装） */}
      <InstallBanner />
      {/* 执行窗口（多窗口 P1，2026-11-13 + T30 P1-7，2026-12-01）：Agent 会话视图——
          身份卡（在线/能力声明/设备）+ Agent View 式任务列表面板 + 直聊输入框；
          attach 进入某通话=窗口只显示该任务日志（过滤横幅可退出） */}
      {agentKind === 'claude' || agentKind === 'automation' ? (
        <div style={{ flex: 1, display: 'flex', minHeight: 0, position: 'relative' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
            <div style={{
              margin: '8px 16px 0', padding: '6px 12px', borderRadius: 8,
              background: 'var(--bg-primary)', border: '1px solid var(--border)',
              display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: 'var(--text-secondary)',
              boxShadow: '0 1px 3px var(--shadow-sm)', flexShrink: 0,
            }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: AGENT_CONFIG[agentKind].color, flexShrink: 0 }} />
              <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{AGENT_CONFIG[agentKind].label}</span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                <span style={{
                  width: 6, height: 6, borderRadius: '50%', flexShrink: 0,
                  background: (agentKind === 'claude' ? claudeOnline : localOnline) ? 'var(--success)' : 'var(--text-muted)',
                }} />
                {(agentKind === 'claude' ? claudeOnline : localOnline) ? '在线' : '离线'}
              </span>
              {/* 能力声明 chips（在线设备的并集；离线为空时给出离线提示） */}
              {kindCaps.length > 0 ? kindCaps.map((c) => (
                <span key={c} style={{
                  flexShrink: 0, fontSize: 10.5, color: 'var(--text-secondary)',
                  background: 'var(--bg-input)', borderRadius: 999, padding: '1px 8px',
                  border: '1px solid var(--border)', whiteSpace: 'nowrap',
                }}>{capLabel(c)}</span>
              )) : (
                <span style={{ flexShrink: 0, fontSize: 11, color: 'var(--text-muted)' }}>
                  {agentKind === 'claude' ? 'Claude Code 桥接' : '数据分析 · 采集 · 自动化'}
                </span>
              )}
              <span className="yuan-tip" data-tip={`在线设备：${kindDevTip || '无（Agent 未运行）'}`}
                style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: 'var(--text-muted)' }}>
                {agentKind === 'claude' && ccActivity?.latest
                  ? `最近活动 · ${ccActivity.latest.time}`
                  : '独立上下文 · 执行过程不占用主对话'}
              </span>
              {/* T37 C1（2026-12-04）：手机端工作目录入口（桌面端细条在身份卡下方；
                  手机窄屏不常驻路径条——折叠为窗口头图标+悬浮提示，点击弹层切换） */}
              {agentKind === 'claude' && isMobile && (
                <button onClick={() => { setCwdInput(ccCwd?.ok ? ccCwd.cwd : ''); setCwdEditing(true) }}
                  className="yuan-tip" data-tip={`工作目录：${ccCwd?.ok ? ccCwd.cwd : (ccCwd?.detail || '未知')}`}
                  aria-label="工作目录"
                  style={{
                    flexShrink: 0, cursor: 'pointer', fontSize: 11.5,
                    display: 'inline-flex', alignItems: 'center', gap: 4,
                    padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
                    border: '1px solid var(--border)', color: 'var(--text-secondary)',
                    background: 'var(--bg-input)', whiteSpace: 'nowrap',
                  }}>
                  <FolderIcon size={11} />
                </button>
              )}
              {/* T30 P1-9（2026-12-01）：工作记忆入口——网页记忆页锚定本 agent 分组（P1-7 挂账补挂） */}
              <a href={`/chat/memory?agent=${agentKind}`} className="yuan-tip" data-tip="工作记忆——本智能体的主题笔记（可编辑）"
                aria-label="工作记忆"
                onClick={(e) => { e.preventDefault(); navigate(`/chat/memory?agent=${agentKind}`) }}
                style={{
                  flexShrink: 0, cursor: 'pointer', fontSize: 11.5,
                  display: 'inline-flex', alignItems: 'center', gap: 4,
                  padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
                  border: '1px solid var(--border)', color: 'var(--text-secondary)',
                  background: 'var(--bg-input)', whiteSpace: 'nowrap', textDecoration: 'none',
                }}>
                <BookIcon size={11} /> 记忆
              </a>
              {/* T56（2026-12-09）：项目工作台——当前项目 chip + 下拉
                  （切换项目 / 新建项目；CC 会话与请求按项目归属） */}
              {agentKind === 'claude' && (
                <div style={{ position: 'relative', flexShrink: 0 }}>
                  <button onClick={() => setProjectMenuOpen((v) => !v)}
                    className="yuan-tip" data-tip="项目工作台——切换或新建项目"
                    aria-label="项目工作台"
                    style={{
                      flexShrink: 0, cursor: 'pointer', fontSize: 11.5,
                      display: 'inline-flex', alignItems: 'center', gap: 4,
                      padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
                      border: `1px solid ${currentProject ? AGENT_CONFIG.claude.color : 'var(--border)'}`,
                      color: currentProject ? 'var(--text-primary)' : 'var(--text-secondary)',
                      background: 'var(--bg-input)', whiteSpace: 'nowrap', maxWidth: 180,
                    }}>
                    <FolderIcon size={11} style={{ flexShrink: 0, color: AGENT_CONFIG.claude.color }} />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {currentProject ? currentProject.name : '全部项目'}
                    </span>
                    <ChevronDownIcon size={10} style={{ flexShrink: 0 }} />
                  </button>
                  {projectMenuOpen && (
                    <div style={{
                      position: 'absolute', top: 'calc(100% + 4px)', right: 0, zIndex: 60,
                      minWidth: 208, background: 'var(--bg-primary)',
                      border: '1px solid var(--border)', borderRadius: 10,
                      boxShadow: '0 8px 24px var(--shadow-md)', padding: 4,
                    }}>
                      {activeProjects.map((p) => (
                        <button key={p.id} onClick={() => handleSelectProject(p)}
                          disabled={projectBusy}
                          style={{
                            width: '100%', display: 'flex', alignItems: 'center', gap: 8,
                            padding: '7px 10px', borderRadius: 8, cursor: 'pointer',
                            background: p.id === currentProjectId ? 'var(--accent-soft)' : 'none',
                            border: 'none', fontSize: 12.5, color: 'var(--text-primary)', textAlign: 'left',
                          }}>
                          <FolderIcon size={12} style={{ flexShrink: 0, color: 'var(--text-muted)' }} />
                          <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}</span>
                          {p.id === currentProjectId && <CheckIcon size={12} style={{ flexShrink: 0, color: 'var(--accent)' }} />}
                        </button>
                      ))}
                      {activeProjects.length === 0 && (
                        <div style={{ padding: '8px 10px', fontSize: 12, color: 'var(--text-muted)' }}>
                          还没有项目——新建一个，开始你的项目工作台
                        </div>
                      )}
                      <div style={{ height: 1, margin: '4px 6px', background: 'var(--border)' }} />
                      <button onClick={() => { setProjectMenuOpen(false); setProjectCreateOpen(true) }}
                        style={{
                          width: '100%', display: 'flex', alignItems: 'center', gap: 8,
                          padding: '7px 10px', borderRadius: 8, cursor: 'pointer',
                          background: 'none', border: 'none', fontSize: 12.5, color: 'var(--accent)', textAlign: 'left',
                        }}>
                        <PlusIcon size={12} /> 新建项目
                      </button>
                    </div>
                  )}
                </div>
              )}
              {/* Agent View 任务列表开关（一行一个通话任务） */}
              <button onClick={() => setTaskPanelOpen((v) => !v)}
                className="yuan-tip" data-tip="通话任务列表——一行一个任务，点击进入该通话日志"
                aria-label="通话任务列表"
                style={{
                  flexShrink: 0, cursor: 'pointer', fontSize: 11.5,
                  display: 'inline-flex', alignItems: 'center', gap: 4,
                  padding: '2px 9px', borderRadius: 999, lineHeight: 1.6,
                  border: `1px solid ${taskPanelOpen ? AGENT_CONFIG[agentKind].color : 'var(--border)'}`,
                  color: taskPanelOpen ? AGENT_CONFIG[agentKind].color : 'var(--text-secondary)',
                  background: 'var(--bg-input)', whiteSpace: 'nowrap',
                }}>
                <ClipboardIcon size={11} /> 任务 {agentCalls.length}
              </button>
            </div>
            {/* T37 C1（2026-12-04）：CC 工作目录条（Cursor 式细条：路径+分支徽章+
                切换入口，行内编辑；手机端不显示此条——入口折叠在身份卡行图标） */}
            {agentKind === 'claude' && !isMobile && (
              <div style={{
                margin: '6px 16px 0', padding: '4px 10px', borderRadius: 8,
                background: 'var(--bg-primary)', border: '1px solid var(--border)',
                display: 'flex', alignItems: 'center', gap: 8, fontSize: 11.5,
                color: 'var(--text-secondary)', flexShrink: 0, minHeight: 24,
              }}>
                <FolderIcon size={12} style={{ flexShrink: 0, color: AGENT_CONFIG.claude.color }} />
                {cwdEditing ? (
                  <>
                    <input value={cwdInput}
                      onChange={(e) => setCwdInput(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter') handleCwdSet(); if (e.key === 'Escape') setCwdEditing(false) }}
                      placeholder="输入工作目录绝对路径"
                      autoFocus
                      style={{
                        flex: 1, minWidth: 0, background: 'var(--bg-input)',
                        border: '1px solid var(--border)', borderRadius: 6,
                        padding: '3px 8px', fontSize: 11.5, color: 'var(--text-primary)',
                        outline: 'none',
                      }} />
                    <button onClick={handleCwdSet} disabled={cwdBusy} className="yuan-tip"
                      data-tip="确认切换（下一条消息起生效）" aria-label="确认切换目录"
                      style={{ flexShrink: 0, cursor: 'pointer', background: 'none', border: 'none', color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', padding: 2 }}>
                      {cwdBusy ? <LoaderIcon size={12} /> : <CheckIcon size={13} />}
                    </button>
                    <button onClick={() => setCwdEditing(false)} className="yuan-tip" data-tip="取消"
                      aria-label="取消"
                      style={{ flexShrink: 0, cursor: 'pointer', background: 'none', border: 'none', color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', padding: 2 }}>
                      <XIcon size={13} />
                    </button>
                  </>
                ) : (
                  <>
                    <span className="yuan-tip" data-tip={ccCwd?.ok ? ccCwd.cwd : (ccCwd?.detail || '未知目录')}
                      style={{
                        flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap', fontFamily: 'ui-monospace, Consolas, monospace',
                        color: ccCwd?.ok ? 'var(--text-primary)' : 'var(--text-muted)',
                      }}>
                      {ccCwd?.ok ? ccCwd.cwd : (ccCwd?.detail || '未知目录')}
                    </span>
                    {ccCwd?.ok && ccCwd.is_git && (
                      <span className="yuan-tip" data-tip="当前 git 分支"
                        style={{
                          flexShrink: 0, fontSize: 10.5, color: 'var(--text-muted)',
                          background: 'var(--bg-input)', borderRadius: 999, padding: '0 8px',
                          border: '1px solid var(--border)', whiteSpace: 'nowrap',
                        }}>
                        {ccCwd.branch || 'git'}
                      </span>
                    )}
                    <button onClick={() => { setCwdInput(ccCwd?.ok ? ccCwd.cwd : ''); setCwdEditing(true) }}
                      className="yuan-tip" data-tip="切换工作目录（下一条消息起生效）"
                      aria-label="切换工作目录"
                      style={{
                        flexShrink: 0, cursor: 'pointer', fontSize: 11,
                        display: 'inline-flex', alignItems: 'center', gap: 4,
                        padding: '2px 8px', borderRadius: 999, lineHeight: 1.6,
                        border: '1px solid var(--border)', color: 'var(--text-secondary)',
                        background: 'var(--bg-input)', whiteSpace: 'nowrap',
                      }}>
                      <EditIcon size={10} /> 切换
                    </button>
                  </>
                )}
              </div>
            )}
            {/* attach 通话过滤横幅：正在查看某次通话——返回完整时间线 */}
            {filterTaskId && (
              <div style={{
                margin: '6px 16px 0', padding: '5px 12px', borderRadius: 8,
                background: 'var(--accent-soft)', border: '1px solid var(--accent)',
                display: 'flex', alignItems: 'center', gap: 8, fontSize: 12,
                color: 'var(--text-primary)', flexShrink: 0,
              }}>
                <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  正在查看通话：{filterGoal || filterTaskId.slice(0, 12)}
                </span>
                <span onClick={handleClearCallFilter} className="yuan-tip" data-tip="显示全部执行日志"
                  aria-label="返回完整时间线"
                  style={{ cursor: 'pointer', flexShrink: 0, fontSize: 11.5, color: 'var(--accent)', whiteSpace: 'nowrap', padding: '1px 9px', borderRadius: 999, border: '1px solid var(--accent)' }}>
                  返回完整时间线
                </span>
              </div>
            )}
            {chatViewEl}
          </div>
          {taskPanelOpen && !isMobile && (
            <AgentTaskPanel calls={agentCalls} filterTaskId={filterTaskId}
              onAttach={handleAttachCall} onClearFilter={handleClearCallFilter}
              onClose={() => setTaskPanelOpen(false)} />
          )}
          {taskPanelOpen && isMobile && (
            <div style={{
              position: 'absolute', top: 0, right: 0, bottom: 0, zIndex: 20,
              display: 'flex', boxShadow: '-4px 0 12px var(--shadow-sm)',
            }}>
              <AgentTaskPanel calls={agentCalls} filterTaskId={filterTaskId}
                onAttach={handleAttachCall} onClearFilter={handleClearCallFilter}
                onClose={() => setTaskPanelOpen(false)} />
            </div>
          )}
        </div>
      ) : (
        chatViewEl
      )}
      </>
        )}
      </div>

      {/* 回收站弹窗（2026-10-30）：软删除会话列表——恢复/彻底删除 */}
      {trashOpen && (
        <Modal open title="回收站" onClose={() => setTrashOpen(false)}>
          <div style={{ minWidth: 400 }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>
              已删除的对话保留在此可恢复；超过保留期将自动彻底清理。
            </div>
            <div style={{ maxHeight: 300, overflowY: 'auto', border: '1px solid var(--border-light)', borderRadius: 8 }}>
              {trashList.length === 0 ? (
                <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>回收站为空</div>
              ) : (
                trashList.map((t) => (
                  <div key={t.session_id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px', borderBottom: '1px solid var(--border-light)' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 13, color: 'var(--text-primary)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.title || '未命名'}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>删除于 {t.deleted_at?.slice(0, 16)}</div>
                    </div>
                    <button onClick={() => handleRestoreSession(t.session_id)} disabled={trashBusy}
                      style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid var(--accent)', background: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: 12 }}>
                      恢复
                    </button>
                    <button onClick={() => handlePurgeSession(t.session_id)} disabled={trashBusy}
                      style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid var(--danger)', background: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: 12 }}>
                      彻底删除
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </Modal>
      )}

      {/* T37 C1（2026-12-04）：手机端切换工作目录弹层（身份卡行目录图标触发；
          桌面端为 cwd 条行内编辑，不弹此窗） */}
      {cwdEditing && isMobile && (
        <Modal open title="切换工作目录" onClose={() => setCwdEditing(false)}>
          <div style={{ minWidth: 280, maxWidth: '76vw' }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>当前目录</div>
            <div style={{
              fontSize: 12, color: 'var(--text-secondary)', fontFamily: 'ui-monospace, Consolas, monospace',
              background: 'var(--bg-input)', borderRadius: 6, padding: '6px 10px',
              marginBottom: 12, wordBreak: 'break-all',
            }}>
              {ccCwd?.ok ? ccCwd.cwd : (ccCwd?.detail || '未知目录')}
            </div>
            <input value={cwdInput}
              onChange={(e) => setCwdInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleCwdSet() }}
              placeholder="输入新目录绝对路径"
              style={{
                width: '100%', boxSizing: 'border-box', background: 'var(--bg-input)',
                border: '1px solid var(--border)', borderRadius: 6, padding: '8px 10px',
                fontSize: 13, color: 'var(--text-primary)', outline: 'none', marginBottom: 6,
              }} />
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 12 }}>
              切换后下一条消息起生效；系统目录/主目录/盘符根不可用
            </div>
            <button onClick={handleCwdSet} disabled={cwdBusy}
              style={{
                width: '100%', background: 'var(--accent)', color: '#fff', border: 'none',
                borderRadius: 6, padding: '9px 0', cursor: 'pointer', fontSize: 13.5,
                fontWeight: 600, opacity: cwdBusy ? 0.6 : 1,
              }}>
              {cwdBusy ? '切换中…' : '确认切换'}
            </button>
          </div>
        </Modal>
      )}

      {/* T56（2026-12-09）：新建项目弹层——名称输入 → 云端创建 → 本机初始化 →
          自动切换+提示（项目=统一工作台下的一个文件夹） */}
      {projectCreateOpen && (
        <Modal open title="新建项目" onClose={() => { if (!projectBusy) setProjectCreateOpen(false) }}>
          <div style={{ minWidth: 280, maxWidth: '76vw' }}>
            <input value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleCreateProject() }}
              placeholder="项目名称（如：官网改版）"
              autoFocus
              style={{
                width: '100%', boxSizing: 'border-box', background: 'var(--bg-input)',
                border: '1px solid var(--border)', borderRadius: 6, padding: '8px 10px',
                fontSize: 13, color: 'var(--text-primary)', outline: 'none', marginBottom: 6,
              }} />
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 12 }}>
              创建后在工作台自动生成同名文件夹，CC 对话在该项目中工作
            </div>
            <button onClick={handleCreateProject}
              disabled={projectBusy || !newProjectName.trim()}
              style={{
                width: '100%', background: 'var(--accent)', color: '#fff', border: 'none',
                borderRadius: 6, padding: '9px 0', cursor: 'pointer', fontSize: 13.5,
                fontWeight: 600, opacity: (projectBusy || !newProjectName.trim()) ? 0.6 : 1,
              }}>
              {projectBusy ? '创建中…' : '创建项目'}
            </button>
          </div>
        </Modal>
      )}

      {/* C7 举报弹窗（2026-10-29）：原因 chip 单选 + 补充说明（选填） */}
      {reportIndex !== null && (
        <Modal open title="举报消息"
          onClose={() => { if (!reportSubmitting) setReportIndex(null) }}>
          {reportDone ? (
            <div style={{ minWidth: 340 }}>
              <div style={{ fontSize: 14, color: 'var(--text-primary)', marginBottom: 12 }}>举报已提交，我们会尽快核实处理。</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 16 }}>感谢你对内容安全的监督（《生成式AI服务管理暂行办法》第 15 条）。</div>
              <button onClick={() => setReportIndex(null)} className="yuan-tip" data-tip="关闭" aria-label="关闭"
                style={{ background: 'var(--accent)', color: '#fff', border: 'none', borderRadius: 6, padding: '7px 20px', cursor: 'pointer', fontSize: 13 }}>
                关闭
              </button>
            </div>
          ) : (
            <div style={{ minWidth: 340 }}>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>请选择举报原因</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
                {REPORT_REASONS.map((r) => (
                  <button key={r} onClick={() => setReportReason(r)}
                    style={{
                      padding: '5px 12px', borderRadius: 999, fontSize: 12, cursor: 'pointer',
                      border: reportReason === r ? '1px solid var(--accent)' : '1px solid var(--border)',
                      background: reportReason === r ? 'var(--accent-light)' : 'var(--bg-input)',
                      color: reportReason === r ? 'var(--accent)' : 'var(--text-secondary)',
                      transition: 'all 0.15s',
                    }}>{r}</button>
                ))}
              </div>
              <textarea value={reportDetail} onChange={(e) => setReportDetail(e.target.value.slice(0, 300))}
                placeholder="补充说明（选填）"
                rows={3}
                style={{ width: '100%', boxSizing: 'border-box', padding: '8px 12px', borderRadius: 6,
                  border: '1px solid var(--border)', fontSize: 13, outline: 'none', resize: 'vertical',
                  background: 'var(--bg-input)', color: 'var(--text-primary)' }} />
              {reportError && <div style={{ fontSize: 12, color: 'var(--danger)', marginTop: 8 }}>{reportError}</div>}
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 16 }}>
                <button onClick={() => setReportIndex(null)} disabled={reportSubmitting}
                  style={{ background: 'none', border: '1px solid var(--border)', borderRadius: 6, padding: '7px 16px', cursor: 'pointer', fontSize: 13, color: 'var(--text-primary)' }}>
                  取消
                </button>
                <button onClick={submitReport} disabled={!reportReason || reportSubmitting}
                  style={{ background: 'var(--accent)', color: '#fff', border: 'none', borderRadius: 6, padding: '7px 16px', cursor: reportReason && !reportSubmitting ? 'pointer' : 'default', fontSize: 13, fontWeight: 500, opacity: !reportReason || reportSubmitting ? 0.55 : 1 }}>
                  {reportSubmitting ? '提交中...' : '提交举报'}
                </button>
              </div>
            </div>
          )}
        </Modal>
      )}

      {voiceCallOpen && (
        <VoiceCall
          onClose={() => setVoiceCallOpen(false)}
          ensureSession={ensureVoiceSession}
          onTranscript={handleVoiceTranscript}
          onSendText={(text, msgId) => { setInput(''); handleSend(text, msgId) }}
        />
      )}

      {expandedImage && (
        <ZoomableImage src={expandedImage} onClose={() => setExpandedImage(null)} />
      )}

      {/* 子页面面板：桌面=可拖动+可放大缩小浮窗 / 移动=全屏浮层（均不离开对话） */}
      {panel && !isMobile && (() => {
        const resolved = resolvePanel(panel.path)
        if (!resolved) return null
        const pos = planPos || { x: window.innerWidth - 740 - 16, y: 72 }
        const size = planSize || { w: 740, h: 560 }
        const w = Math.max(480, Math.min(size.w, window.innerWidth - 16))
        const h = Math.max(360, Math.min(size.h, window.innerHeight - 80))
        const { Comp, props } = resolved
        return (
          <>
          {/* 点击浮窗外侧关闭（2026-11-14 用户反馈：此前必须点「返回对话」）——
              透明遮罩在浮窗下层，点击即关；不影响浮窗内拖拽/交互 */}
          <div onClick={() => setPanel(null)} aria-hidden="true"
            style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 299, background: 'transparent' }} />
          <div style={{
            position: 'fixed', zIndex: 300,
            left: Math.max(8, Math.min(pos.x, window.innerWidth - 200)),
            top: Math.max(56, Math.min(pos.y, window.innerHeight - 120)),
            width: w, height: h,
            background: 'var(--bg-secondary)', borderRadius: 12,
            boxShadow: '0 12px 48px rgba(0,0,0,0.28)', border: '1px solid var(--border)',
            display: 'flex', flexDirection: 'column', overflow: 'hidden',
          }}>
            <div
              onPointerDown={(e) => {
                // 关闭按钮不启动拖动（PointerCapture 会吞掉按钮 click）
                if ((e.target as HTMLElement).closest('button')) return
                e.preventDefault()
                const base = planPos || { x: window.innerWidth - 740 - 16, y: 72 }
                planDragRef.current = { startX: e.clientX, startY: e.clientY, baseX: base.x, baseY: base.y }
                ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => {
                const d = planDragRef.current
                if (!d) return
                setPlanPos({ x: d.baseX + e.clientX - d.startX, y: d.baseY + e.clientY - d.startY })
              }}
              onPointerUp={() => { planDragRef.current = null }}
              style={{
                padding: '8px 12px', background: 'var(--header-bg)', borderBottom: '1px solid var(--border)',
                display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
                cursor: 'grab', userSelect: 'none', touchAction: 'none',
              }}>
              <button onClick={() => setPanel(null)}
                title="返回对话" aria-label="返回对话"
                style={{
                  fontSize: 12, color: 'var(--text-secondary)', textDecoration: 'none',
                  padding: '4px 10px', borderRadius: 6, border: '1px solid var(--border)',
                  display: 'flex', alignItems: 'center', gap: 4, lineHeight: 1,
                  background: 'transparent', cursor: 'pointer', flexShrink: 0,
                }}><ArrowLeftIcon size={12} /> 返回对话</button>
              {/* 浏览器式地址栏：链接地址明文显示，点击复制 */}
              <button onClick={() => {
                const url = window.location.origin + panel.path
                navigator.clipboard.writeText(url).then(() => flashNotice('链接已复制，可直接在浏览器打开')).catch(() => {})
              }}
                title="点击复制此链接（可直接在浏览器打开）" aria-label="复制页面链接"
                style={{
                  flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 6,
                  padding: '4px 10px', borderRadius: 999, background: 'var(--bg-input)',
                  border: '1px solid var(--border)', cursor: 'pointer', fontSize: 11,
                  fontFamily: 'monospace', color: 'var(--text-secondary)',
                  overflow: 'hidden', whiteSpace: 'nowrap',
                }}>
                <LinkIcon size={11} style={{ flexShrink: 0 }} />
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{window.location.origin}{panel.path}</span>
              </button>
            </div>
            <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
              <Suspense fallback={<div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)', fontSize: 13 }}>加载中…</div>}>
                <Comp {...props} onClose={() => setPanel(null)} hideBack />
              </Suspense>
            </div>
            {/* 右下角缩放把手：拖动随意放大缩小（最小 480x360，最大到视口边缘） */}
            <div
              onPointerDown={(e) => {
                e.preventDefault()
                e.stopPropagation()
                const base = planSize || { w: 740, h: 560 }
                planResizeRef.current = { startX: e.clientX, startY: e.clientY, baseW: base.w, baseH: base.h }
                ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => {
                const d = planResizeRef.current
                if (!d) return
                setPlanSize({ w: d.baseW + e.clientX - d.startX, h: d.baseH + e.clientY - d.startY })
              }}
              onPointerUp={() => { planResizeRef.current = null }}
              title="拖动调整大小" aria-label="拖动调整大小"
              style={{
                position: 'absolute', right: 0, bottom: 0, width: 22, height: 22,
                cursor: 'nwse-resize', touchAction: 'none', zIndex: 2,
                display: 'flex', alignItems: 'flex-end', justifyContent: 'flex-end',
                padding: '0 3px 3px 0', color: 'var(--text-muted)',
              }}>
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                <path d="M10 2 L2 10 M10 6 L6 10 M10 10 L10 10" />
              </svg>
            </div>
          </div>
          </>
        )
      })()}
      {panel && isMobile && (() => {
        const resolved = resolvePanel(panel.path)
        if (!resolved) return null
        const { Comp, props } = resolved
        return (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 300,
          background: 'var(--bg-secondary)', display: 'flex', flexDirection: 'column',
        }}>
          <div style={{
            padding: '8px 12px', background: 'var(--header-bg)', borderBottom: '1px solid var(--border)',
            display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
          }}>
            <button onClick={() => setPanel(null)}
              title="返回对话" aria-label="返回对话"
              style={{
                fontSize: 12, color: 'var(--text-secondary)', textDecoration: 'none',
                padding: '4px 10px', borderRadius: 6, border: '1px solid var(--border)',
                display: 'flex', alignItems: 'center', gap: 4, lineHeight: 1,
                background: 'transparent', cursor: 'pointer',
              }}><ArrowLeftIcon size={12} /> 返回对话</button>
            {/* 浏览器式地址栏：显示独立页面链接，点击复制 */}
            <button onClick={() => {
              const url = window.location.origin + panel.path
              navigator.clipboard.writeText(url).then(() => flashNotice('链接已复制，可直接在浏览器打开')).catch(() => {})
            }}
              title="点击复制此链接（可直接在浏览器打开）" aria-label="复制页面链接"
              style={{
                flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 6,
                padding: '4px 10px', borderRadius: 999, background: 'var(--bg-input)',
                border: '1px solid var(--border)', cursor: 'pointer', fontSize: 11,
                fontFamily: 'monospace', color: 'var(--text-secondary)',
                overflow: 'hidden', whiteSpace: 'nowrap',
              }}>
              <LinkIcon size={11} style={{ flexShrink: 0 }} />
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{window.location.origin}{panel.path}</span>
            </button>
          </div>
          <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
            <Suspense fallback={<div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)', fontSize: 13 }}>加载中…</div>}>
              <Comp {...props} onClose={() => setPanel(null)} hideBack />
            </Suspense>
          </div>
        </div>
        )
      })()}
    </div>
    </>
  )
}
