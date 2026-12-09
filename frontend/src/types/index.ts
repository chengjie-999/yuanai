/** 消息类型（信封协议；META 短键 ty，落库列 type） */
export type MsgType = 'chat' | 'tool_call' | 'tool_result' | 'summary' | 'note'

export interface ChatMessage {
  role: 'user' | 'assistant' | 'system'
  content: string
  msg_id?: string  // #30 消息 id（2026-11-14）：保存幂等/同步 diff/编辑删除定位
  create_time?: string  // 消息落库时间（北京时间字符串，2026-11-18 起用于排序与时间分隔线）
  images?: string[]
  htmls?: string[]
  toolCalls?: ToolCall[]
  reasoning?: string
  reasoningTime?: number
  finalReasoning?: string  // 无后续工具调用时的收尾思考（回答前展示；META 短键 fr）
  sender?: 'orchestrator' | 'local' | 'analysis' | 'collection' | 'automation' | 'claude' | 'planet' | 'plan' | 'user'
  // 信封字段（多智能体群聊身份协议；META 短键 rp/tn/ty，与后端 message.py 对偶）
  recipient?: string        // "" = 广播；否则定向（@agent）
  turn?: number             // 1-based 轮次
  msgType?: MsgType         // 避免与 DOM/TS 的 type 概念冲突，字段名用 msgType
  pageLink?: string
  progress?: { current: number; total: number; message?: string }
  error?: string    // 流式错误（气泡错误卡 + 重试入口；META 短键 e）
  stopped?: boolean // 用户手动停止生成（META 短键 sp）
  truncated?: boolean // 回答被 max_tokens 截断（U4 继续生成；META 短键 tr）
  complianceWarning?: boolean // C6 输出侧审核命中（2026-10-29）：气泡挂警告条，人工复核中
  suggestions?: string[]      // 追问预测（2026-10-31）：AI 预测用户接下来可能问的问题（可点发送）
  // T36（2026-12-04）桥接交互面：CC 任务清单（todo 事件整组替换，只读观测）
  // + 本机终端 Agent 提问（question 事件；回复走普通消息通道 resume 续聊）
  todos?: TodoItem[]
  questions?: string[]
  // 多窗口 #16（2026-11-13）：委派任务卡摘要消息（META 短键 w/wk）——
  // 指向执行窗口会话，「去执行窗口」精确定位
  windowSession?: string
  windowKind?: 'claude' | 'automation'
  usage?: {                   // 本次消耗（2026-11-06）：后端 usage_event（done 前发）
    prompt_tokens: number
    completion_tokens: number
    cache_hit_tokens?: number
    cost?: number             // 计费价（模型定价 × 盈利系数）
    model?: string
  }
}

export interface ToolCall {
  name: string
  status: 'running' | 'done' | 'error'
  result?: string
  duration?: number   // T58（2026-12-09）：执行时长（秒）——前端 tool_start 起表、tool_end 结算
  startedAt?: number  // 流式内存态起表时间戳（tool_end 结算后剥离，不随 META 落库）
  reasoning?: string  // 本次调用前的思考片段（时序交叉渲染）
  // 工具参数（展示「它执行了什么」）：后端 tool_start 事件直接发 dict，
  // 旧链路/部分路径发 JSON 串——两种形态都兼容（2026-10-21 修复对象渲染崩溃）
  args?: string | Record<string, unknown>
}

// T36（2026-12-04）：CC 任务清单项——与后端 todo_event 同口径（dsh 复用）
export interface TodoItem {
  content: string
  status: 'pending' | 'in_progress' | 'completed'
  activeForm?: string
}



