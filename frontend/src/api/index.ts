export const API_BASE = '/api/v1'

// ---- 全局 401 自动登出（2026-10-30 #24）：改密吊销/登录被踢/冻结等 401 后
// 自动清 token 跳登录页并提示原因。fetch 全局包装零调用点改动（68+ 处直连
// fetch 全部覆盖）；auth 端点与未带 token 的请求豁免。 ----
let _authFailedHandler: ((detail: string) => void) | null = null

export function setAuthFailedHandler(fn: ((detail: string) => void) | null) {
  _authFailedHandler = fn
}

const _AUTH_PATH_SKIP = ['/api/v1/auth/']  // auth 端点自身 401（密码错误等）不触发全局登出

function _wrapFetch() {
  if ((window as any).__yuanFetchWrapped) return
  ;(window as any).__yuanFetchWrapped = true
  const _orig = window.fetch.bind(window) as (...a: any[]) => Promise<Response>
  window.fetch = async (...args: any[]) => {
    const res = await _orig(...args)
    try {
      if (res.status === 401 && _authFailedHandler && getToken()) {
        const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || '')
        // auth 端点自身的 401（密码错误等）不走全局登出
        if (!_AUTH_PATH_SKIP.some((p) => url.includes(p))) {
          let detail = '登录状态已失效，请重新登录'
          try {
            const clone = res.clone()
            const data = await clone.json()
            if (typeof data?.detail === 'string' && data.detail) detail = data.detail
          } catch { /* 非 JSON 用默认文案 */ }
          _authFailedHandler(detail)
        }
      }
    } catch { /* 包装逻辑异常不影响响应 */ }
    return res
  }
}
_wrapFetch()

// 2026-10-19 修复：存储被禁用/受限环境裸读 localStorage 抛 SecurityError——
// 模块初始化/Provider 处直接崩页；统一安全读
function _safeGet(k: string): string | null {
  try { return localStorage.getItem(k) } catch { return null }
}
function _safeGetSession(k: string): string | null {
  try { return sessionStorage.getItem(k) } catch { return null }
}

// 非 JSON 响应友好错误（2026-10-30 修复）：后端挂掉/nginx 502 时响应是 HTML，
// res.json() 直接抛 "Unexpected token '<'" 这类原始异常，用户完全看不懂。
// 统一在这里转成可读提示（JSON 则透传后端 detail，如冻结原因）。
export async function _errorDetail(res: Response): Promise<string> {
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('json')) {
    try {
      const data = await res.json()
      if (data?.detail) {
        if (typeof data.detail === 'string') {
          // T66-4（2026-12-11）：统一异常体 422 带 errors 字段级明细——
          // 优先首条具体错误（如「密码至少 8 个字符」），否则用总提示
          if (Array.isArray(data.errors) && data.errors.length
              && typeof data.errors[0]?.msg === 'string' && data.errors[0].msg) {
            return data.errors[0].msg
          }
          return data.detail
        }
        // pydantic 旧 422 结构兜底：detail 是错误对象数组，取第一条 msg
        if (Array.isArray(data.detail) && data.detail.length) {
          const first = data.detail[0]
          return typeof first?.msg === 'string' ? first.msg : JSON.stringify(data.detail)
        }
        return JSON.stringify(data.detail)
      }
    } catch { /* 解析失败走兜底 */ }
  }
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return '服务暂时不可用，请稍后重试（若持续出现，请联系管理员）'
  }
  return `请求失败（HTTP ${res.status}），请稍后重试`
}

export function getToken(): string {
  return _safeGet('token') || _safeGetSession('token') || ''
}

const MODEL_KEY = 'selectedModel'
const DEFAULT_MODEL = 'deepseek-flash'

// 退役模型 ID → 新 ID（与后端升级知识表 yuanai_core/pure/model_upgrades.py 对应）：
// 用户 localStorage 里的旧选择静默迁移，不回退到已退役模型。
// 注意：豆包 2.1 账号未开通（ModelNotOpen）暂不迁移——开通后在此登记
const RETIRED_MODEL_MAP: Record<string, string> = {
  'deepseek-v4-flash': 'deepseek-flash',
  'deepseek-chat': 'deepseek-flash',
  // 豆包 2.1 曾迁移过一轮，未开通前反向迁回 2.0（开通后删除本组并加 2.0→2.1）
  'doubao-seed-2-1-pro-260628': 'doubao-seed-2-0-pro-260215',
  'doubao-seed-2-1-lite-260915': 'doubao-seed-2-0-lite-260215',
}

export function getStoredModel(): string {
  const stored = _safeGet(MODEL_KEY)
  if (stored && RETIRED_MODEL_MAP[stored]) {
    localStorage.setItem(MODEL_KEY, RETIRED_MODEL_MAP[stored])
    return RETIRED_MODEL_MAP[stored]
  }
  return stored || DEFAULT_MODEL
}

export function setStoredModel(model: string) {
  localStorage.setItem(MODEL_KEY, model)
}

// ---- 推理强度（聊天框开关，localStorage 持久化） ----
const EFFORT_KEY = 'reasoningEffort'

export function getStoredEffort(): 'low' | 'medium' | 'high' {
  const v = _safeGet(EFFORT_KEY)
  return v === 'high' || v === 'medium' ? v : 'low'
}

export function setStoredEffort(effort: 'low' | 'medium' | 'high') {
  localStorage.setItem(EFFORT_KEY, effort)
}

// ---- 展示节奏（T37-C4，localStorage 持久化） ----
// 模式：'replay'=拿全后重放（默认，阅读速度 8 字/秒×倍速）| 'stream'=旧边到边 30 字/秒
// 倍速：0.5x–2x（TTS 产品惯例，1x=阅读速度）
const PACE_MODE_KEY = 'chatPaceMode'
const PACE_SPEED_KEY = 'chatPaceSpeed'

export function getStoredPaceMode(): 'replay' | 'stream' {
  return _safeGet(PACE_MODE_KEY) === 'stream' ? 'stream' : 'replay'
}

export function setStoredPaceMode(mode: 'replay' | 'stream') {
  localStorage.setItem(PACE_MODE_KEY, mode)
}

export function getStoredPaceSpeed(): number {
  const v = parseFloat(_safeGet(PACE_SPEED_KEY) || '')
  return v >= 0.5 && v <= 2 ? v : 1
}

export function setStoredPaceSpeed(x: number) {
  localStorage.setItem(PACE_SPEED_KEY, String(x))
}

// ---- 用户气泡位置（T47 二次反馈 2026-12-07，localStorage 持久化） ----
// 微信/豆包等行业通用形态：用户气泡靠右（默认）；设置页可改靠左
const BUBBLE_ALIGN_KEY = 'chatBubbleAlign'

export function getStoredBubbleAlign(): 'right' | 'left' {
  return _safeGet(BUBBLE_ALIGN_KEY) === 'left' ? 'left' : 'right'
}

export function setStoredBubbleAlign(align: 'right' | 'left') {
  localStorage.setItem(BUBBLE_ALIGN_KEY, align)
}

// ---- 本机账号列表（T48 账号切换 2026-12-08，Google/淘宝式：免密切换=首次登录后信任本机） ----
// 业界共识：本地只存账号标识+会话令牌，绝不存密码；退出登录=从本机移除该账号。
// 与现有 token 存储同信任级（有设备访问权者本就能用当前 token），免密门不增安全只增摩擦。
const ACCOUNTS_KEY = 'savedAccounts'
const ACCOUNTS_MAX = 5

export interface SavedAccount { username: string; user: any; token: string; lastUsed: number }

export function getSavedAccounts(): SavedAccount[] {
  try {
    const raw = localStorage.getItem(ACCOUNTS_KEY)
    if (!raw) return []
    const arr = JSON.parse(raw)
    return Array.isArray(arr) ? arr : []
  } catch { return [] }
}

// 登录成功（记住我）时写入/上浮到首位；上限 5，超出按 lastUsed 淘汰最久未用
export function upsertSavedAccount(user: any, token: string) {
  try {
    if (!user?.username || !token) return
    const list = getSavedAccounts().filter((a) => a.username !== user.username)
    list.unshift({ username: user.username, user, token, lastUsed: Date.now() })
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(list.slice(0, ACCOUNTS_MAX)))
  } catch { /* 存储受限 */ }
}

export function removeSavedAccount(username?: string) {
  try {
    if (!username) return
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(getSavedAccounts().filter((a) => a.username !== username)))
  } catch { /* 存储受限 */ }
}

// 服务端用户信息刷新（改昵称/头像）后同步切换列表里的展示字段（不动 token/排序）
export function refreshSavedAccountUser(user: any) {
  try {
    if (!user?.username) return
    const list = getSavedAccounts()
    const i = list.findIndex((a) => a.username === user.username)
    if (i >= 0) {
      list[i].user = user
      localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(list))
    }
  } catch { /* 存储受限 */ }
}

// 切换账号=登录状态整体快照替换（token+currentUser 落 localStorage）；调用方随后整页刷新
export function switchAccount(username: string): boolean {
  try {
    const acc = getSavedAccounts().find((a) => a.username === username)
    if (!acc) return false
    localStorage.setItem('token', acc.token)
    sessionStorage.removeItem('token')
    setStoredUser(acc.user)
    return true
  } catch { return false }
}

const USER_KEY = 'currentUser'

export function setStoredUser(user: any) {
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user))
  else localStorage.removeItem(USER_KEY)
}

export function getStoredUser(): any {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch { return null }
}

export function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { 'Authorization': `Bearer ${token}` } : {}
}

export function headers(): Record<string, string> {
  const h: Record<string, string> = { 'Content-Type': 'application/json' }
  const t = _safeGet('token') || _safeGetSession('token')
  if (t) h['Authorization'] = `Bearer ${t}`
  return h
}

export async function safeJson(res: Response): Promise<any> {
  const text = await res.text()
  try { return JSON.parse(text) }
  catch { return null }
}

// ---- Theme ----
export async function fetchTheme(): Promise<string> {
  try {
    const res = await fetch(`${API_BASE}/auth/theme`, { headers: authHeaders() })
    if (!res.ok) return ''
    const data = await res.json()
    return data.theme || ''
  } catch { return '' }
}

export async function saveTheme(theme: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/auth/theme`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ theme }),
    })
    return res.ok
  } catch { return false }
}

// ---- 跨端偏好（多端同步 P1，2026-11-09）：服务端为准，本地 localStorage 兜底 ----
export async function fetchUserPrefs(): Promise<Record<string, any>> {
  try {
    const res = await fetch(`${API_BASE}/auth/prefs`, { headers: authHeaders() })
    if (!res.ok) return {}
    const data = await res.json()
    return (data.prefs && typeof data.prefs === 'object' && !Array.isArray(data.prefs)) ? data.prefs : {}
  } catch { return {} }
}

export async function putUserPrefs(partial: Record<string, any>): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/auth/prefs`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ prefs: partial }),
    })
    return res.ok
  } catch { return false }
}

// ---- 长期记忆（设置页「我的记忆」卡） ----
// T6 P0（2026-11-18）：entries=带来源引用的条目（session_id/turn/created_at/
// type/source——「记忆是 AI 的工作笔记」透明化，可点回对话）
export interface MemoryEntry {
  text: string
  created_at: string
  session_id: string
  turn: number
  type: string
  source: string
}
export interface MemoryInfo {
  memory: string
  count: number
  max_items: number
  max_chars: number
  entries: MemoryEntry[]
}

export async function fetchMemory(): Promise<MemoryInfo> {
  try {
    const res = await fetch(`${API_BASE}/auth/memory`, { headers: authHeaders() })
    if (!res.ok) return { memory: '', count: 0, max_items: 100, max_chars: 2000, entries: [] }
    const data = await res.json()
    return {
      memory: data.memory || '',
      count: data.count || 0,
      max_items: data.max_items || 100,
      max_chars: data.max_chars || 2000,
      entries: Array.isArray(data.entries) ? data.entries : [],
    }
  } catch { return { memory: '', count: 0, max_items: 100, max_chars: 2000, entries: [] } }
}

export async function saveMemory(memory: string): Promise<{ ok: boolean; detail?: string; memory?: string; count?: number }> {
  try {
    const res = await fetch(`${API_BASE}/auth/memory`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ memory }),
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) return { ok: false, detail: (data as any).detail || '保存失败' }
    return { ok: true, memory: data.memory, count: data.count }
  } catch { return { ok: false, detail: '网络错误，请稍后重试' } }
}

export async function deleteMemoryLine(line: string): Promise<{ ok: boolean; detail?: string; memory?: string; count?: number }> {
  try {
    const res = await fetch(`${API_BASE}/auth/memory`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ line }),
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) return { ok: false, detail: (data as any).detail || '删除失败' }
    return { ok: true, memory: data.memory, count: data.count }
  } catch { return { ok: false, detail: '网络错误，请稍后重试' } }
}

// ---- Profile ----
export async function updateProfile(display_name: string) {
  const res = await fetch(`${API_BASE}/auth/profile`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ display_name }),
  })
  if (!res.ok) {
    const err = await res.json()
    throw new Error(err.detail || '更新失败')
  }
  return res.json()
}

// R1'（2026-11-06）：old_password 可空——邮箱注册用户首次「设置密码」无原密码
export async function changePassword(old_password: string, new_password: string) {
  const res = await fetch(`${API_BASE}/auth/password`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ old_password, new_password }),
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

// ==================== 统一上传收口（2026-11-06 用户拍板） ====================
// 全部 multipart 上传走这两个函数——绝不手动带 Content-Type（浏览器自动加
// multipart boundary；手动设置会覆盖成 JSON 导致后端 form 解析失败，已踩坑
// 两次：头像/收款码）。错误解析统一 _errorDetail；大文件用进度版（XHR）。

export async function uploadFile<T = any>(
  url: string,
  files: Record<string, File | File[]>,
  extra: Record<string, string | string[]> = {},
): Promise<T> {
  const fd = new FormData()
  for (const [k, v] of Object.entries(files)) {
    if (Array.isArray(v)) v.forEach((f) => fd.append(k, f))
    else fd.append(k, v)
  }
  for (const [k, v] of Object.entries(extra)) {
    if (Array.isArray(v)) v.forEach((x) => fd.append(k, x))
    else fd.append(k, v)
  }
  let res: Response
  try {
    res = await fetch(`${API_BASE}${url}`, { method: 'POST', headers: authHeaders(), body: fd })
  } catch {
    throw new Error('网络连接失败，请检查网络后重试')
  }
  if (!res.ok) throw new Error(await _errorDetail(res))
  try { return await res.json() } catch { return {} as T }
}

/** 带进度上传（大文件，如 Agent exe 200MB——fetch 无上传进度） */
export function uploadFileWithProgress(
  url: string,
  files: Record<string, File | File[]>,
  extra: Record<string, string | string[]> = {},
  onProgress?: (pct: number) => void,
): Promise<any> {
  return new Promise((resolve, reject) => {
    const fd = new FormData()
    for (const [k, v] of Object.entries(files)) {
      if (Array.isArray(v)) v.forEach((f) => fd.append(k, f))
      else fd.append(k, v)
    }
    for (const [k, v] of Object.entries(extra)) {
      if (Array.isArray(v)) v.forEach((x) => fd.append(k, x))
      else fd.append(k, v)
    }
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}${url}`)
    xhr.setRequestHeader('Authorization', `Bearer ${getToken()}`)
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && onProgress) onProgress(Math.round((ev.loaded / ev.total) * 100))
    }
    xhr.onload = () => {
      try {
        const data = JSON.parse(xhr.responseText)
        if (xhr.status >= 200 && xhr.status < 300) resolve(data)
        else reject(new Error(typeof data?.detail === 'string' ? data.detail : `上传失败（HTTP ${xhr.status}）`))
      } catch { reject(new Error('服务响应异常，请稍后重试')) }
    }
    xhr.onerror = () => reject(new Error('网络连接失败，请检查网络后重试'))
    xhr.send(fd)
  })
}

// 上传头像（multipart，字段名 avatar）→ 返回 { avatar }
export async function uploadAvatar(file: File): Promise<{ avatar: string }> {
  return uploadFile('/auth/avatar', { avatar: file })
}

// ---- Models ----
export async function fetchModels(): Promise<Record<string, { label: string; provider: string }>> {
  try {
    const res = await fetch(`${API_BASE}/admin/models`, { headers: authHeaders() })
    if (!res.ok) return {}
    return await res.json()
  } catch { return {} }
}

// ---- API Keys ----
export async function fetchApiKeys(): Promise<Record<string, string>> {
  try {
    const res = await fetch(`${API_BASE}/auth/apikeys`, { headers: authHeaders() })
    if (!res.ok) return {}
    const data = await res.json()
    return data.keys || {}
  } catch { return {} }
}

export async function saveApiKey(provider: string, key: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/auth/apikeys`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ provider, key }),
    })
    return res.ok
  } catch { return false }
}

export async function deleteApiKey(provider: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/auth/apikeys`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ provider, key: '' }),
    })
    return res.ok
  } catch { return false }
}

// ---- Auth ----
export async function login(username: string, password: string) {
  let res: Response
  try {
    res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    })
  } catch {
    throw new Error('网络连接失败，请检查网络后重试')
  }
  if (!res.ok) throw new Error(await _errorDetail(res))
  // 200 但响应非 JSON（极端情况：中间层返回了 HTML）同样给可读错误
  try {
    return await res.json()
  } catch {
    throw new Error('服务响应异常，请稍后重试（若持续出现，请联系管理员）')
  }
}

export async function register(username: string, password: string, displayName: string = '', agreementAccepted: boolean = false) {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password, display_name: displayName, agreement_accepted: agreementAccepted }),
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

// R1' 邮箱验证码登录（2026-11-05）：发送验证码（公开端点，60s 冷却）
export async function sendEmailCode(email: string) {
  let res: Response
  try {
    res = await fetch(`${API_BASE}/auth/email-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    })
  } catch {
    throw new Error('网络连接失败，请检查网络后重试')
  }
  if (!res.ok) throw new Error(await _errorDetail(res))
  try {
    return await res.json()
  } catch {
    throw new Error('服务响应异常，请稍后重试')
  }
}

// R1' 邮箱验证码登录（注册登录合一）：验证码正确 → 登录/自动注册 → 自动登录
export async function emailLogin(email: string, code: string, agreementAccepted: boolean = false) {
  let res: Response
  try {
    res = await fetch(`${API_BASE}/auth/email-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, code, agreement_accepted: agreementAccepted }),
    })
  } catch {
    throw new Error('网络连接失败，请检查网络后重试')
  }
  if (!res.ok) throw new Error(await _errorDetail(res))
  try {
    return await res.json()
  } catch {
    throw new Error('服务响应异常，请稍后重试（若持续出现，请联系管理员）')
  }
}

export async function checkToken(): Promise<{ valid: boolean; user?: any; detail?: string; transient?: boolean }> {
  const token = getToken()
  if (!token) return { valid: false }
  try {
    const res = await fetch(`${API_BASE}/auth/check`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ token }),
    })
    // 2026-11-14 掉登录修复：只有明确鉴权拒绝（401/403）才判失效；
    // 网络抖动/后端重启 502/限流 429/500 一律 transient——此前任何失败都
    // 判失效并清 token，频繁刷新时任何一次瞬时故障都直接踢登录
    if (res.status === 401 || res.status === 403) {
      try { const err = await res.json(); return { valid: false, detail: err.detail || '登录已过期' } }
      catch { return { valid: false, detail: '登录已过期' } }
    }
    if (!res.ok) return { valid: false, transient: true }
    return await res.json()
  } catch { return { valid: false, transient: true } }
}

// V1-4 会话分享（2026-11-06）：分享=服务端渲染静态页（含 AI 标识+举报入口）；
// 返回 {url}；取消分享即下线
export async function shareSession(session_id: string): Promise<{ url: string }> {
  const res = await fetch(`${API_BASE}/chat/share/${session_id}`, {
    method: 'POST', headers: { ...authHeaders() },
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

export async function unshareSession(session_id: string) {
  const res = await fetch(`${API_BASE}/chat/share/${session_id}`, {
    method: 'DELETE', headers: { ...authHeaders() },
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

// 单条消息分享（2026-11-29）：与 V1-4 会话分享同架构——服务端渲染静态页
// 落盘 + 公开 GET；确定性 ID（m+sha256）幂等，同消息重复分享返回同一链接
export async function shareMessage(session_id: string, msg_id: string): Promise<{ url: string }> {
  const res = await fetch(`${API_BASE}/chat/share/message/${session_id}/${encodeURIComponent(msg_id)}`, {
    method: 'POST', headers: { ...authHeaders() },
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

export async function unshareMessage(session_id: string, msg_id: string) {
  const res = await fetch(`${API_BASE}/chat/share/message/${session_id}/${encodeURIComponent(msg_id)}`, {
    method: 'DELETE', headers: { ...authHeaders() },
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

// 代码块粒度分享（2026-11-29 用户拍板「代码块应该只分享代码」）：分享消息中
// 第 index 个代码块（前后端同口径围栏计数）；确定性 ID（b+sha256）幂等
export async function shareCodeBlock(session_id: string, msg_id: string, index: number): Promise<{ url: string }> {
  const res = await fetch(`${API_BASE}/chat/share/message/${session_id}/${encodeURIComponent(msg_id)}/block/${index}`, {
    method: 'POST', headers: { ...authHeaders() },
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

// ---- Sessions ----
// 多窗口 P1（2026-11-13）：agentKind 打标（chat/claude/automation）——
// 执行窗口会话由后端按 kind 隔离（过滤/记忆折叠/分享收口）
export async function createSession(title?: string, agentKind?: string, projectId?: number): Promise<string> {
  const res = await fetch(`${API_BASE}/chat/session/new`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    // T56（2026-12-09）：CC 会话归属项目（后端校验归属/归档，防脏值）
    body: JSON.stringify({ title: title || '新对话', agent_kind: agentKind || 'chat',
      ...(projectId ? { project_id: projectId } : {}) }),
  })
  const data = await res.json()
  return data.session_id
}

// ---- 项目工作台（T56，2026-12-09）----
export interface ProjectItem {
  id: number
  name: string
  description: string
  status: string
  create_time?: string
  update_time?: string
}

export async function listProjects(): Promise<ProjectItem[]> {
  try {
    const res = await fetch(`${API_BASE}/agent/projects`, { headers: authHeaders() })
    if (!res.ok) return []
    const data = await res.json()
    return Array.isArray(data?.projects) ? data.projects : []
  } catch { return [] }
}

export async function createProject(name: string, description?: string):
  Promise<{ project: ProjectItem; duplicate: boolean; machine: { ready: boolean; path: string; detail: string } }> {
  const res = await fetch(`${API_BASE}/agent/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ name, description: description || '' }),
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

export async function switchProject(id: number): Promise<{ ok: boolean; path: string; detail: string }> {
  const res = await fetch(`${API_BASE}/agent/projects/${id}/switch`, {
    method: 'POST', headers: authHeaders(),
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  return res.json()
}

export async function listSessions(agentKind?: string): Promise<any[]> {
  try {
    // own=1：聊天侧栏只看自己的会话（admin 也不混入其他用户的主对话，避免多个置顶）
    // agent_kind：侧栏切换器按窗口过滤（空=当前窗口全量，兼容旧调用）
    const q = agentKind ? `&agent_kind=${encodeURIComponent(agentKind)}` : ''
    const res = await fetch(`${API_BASE}/chat/sessions?own=1${q}`, { headers: authHeaders() })
    // 429/5xx 时 fetch 不抛错，body 是错误对象而非数组——此前直接 res.json()
    // 把 {"detail":...} 当数组返回，ChatPage list.some / Sidebar 迭代崩溃整页
    // ErrorBoundary（E2E 实测 2026-11-28）；非 ok 一律按空列表兜底
    if (!res.ok) return []
    const data = await res.json()
    return Array.isArray(data) ? data : []
  } catch { return [] }
}

export async function ensureMainSession(): Promise<{ session_id: string; title: string; is_main: boolean } | null> {
  try {
    const res = await fetch(`${API_BASE}/chat/main-session`, { method: 'POST', headers: authHeaders() })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}

export async function deleteSession(sessionId: string) {
  try {
    await fetch(`${API_BASE}/chat/session/${sessionId}`, { method: 'DELETE', headers: authHeaders() })
  } catch (e) { console.error('API 调用失败:', e) }
}

/** 会话手动重命名（U2 通用体验 2026-10-25）；用户改名后自动标题不再覆盖 */
export async function renameSession(sessionId: string, title: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/chat/rename-session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ session_id: sessionId, title }),
    })
    return res.ok
  } catch (e) { console.error('API 调用失败:', e); return false }
}

// ---- Messages ----
// 2026-11-13 审查修复：失败返回 null（与「空会话 []」区分）——委派双写里
// loadMessages 失败若当空数组，全量替换会把执行窗口历史清空
export async function loadMessages(sessionId: string): Promise<{ role: string; content: string; images?: string[] }[] | null> {
  try {
    const res = await fetch(`${API_BASE}/chat/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ session_id: sessionId }),
    })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}

// 2026-11-13 审查修复：返回是否成功——此前静默吞错，调用方「写失败回退全量」的
// 兜底是死代码（执行日志只落主对话摘要却丢失全量的路径）
export async function saveMessages(sessionId: string, messages: { role: string; content: string; images?: string[] }[], title?: string, deletedIds?: string[]): Promise<boolean> {
  try {
    const body: any = { session_id: sessionId, messages }
    if (title) body.title = title
    // #30：显式删除列表（编辑重发截断；增量 upsert 防旧快照晚到覆盖）
    if (deletedIds && deletedIds.length) body.deleted_ids = deletedIds
    const res = await fetch(`${API_BASE}/chat/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(body),
    })
    return res.ok
  } catch (e) { console.error('API 调用失败:', e); return false }
}

// 语音识别（2026-11-14 半双工语音聊天）：multipart 上传 WAV → DeepSeek ASR
// 注意：multipart 不带 Content-Type（浏览器自动加 boundary——手动带会 400）
export async function voiceAsr(wavBlob: Blob): Promise<string> {
  const form = new FormData()
  form.append('file', wavBlob, 'voice.wav')
  const res = await fetch(`${API_BASE}/voice/asr`, {
    method: 'POST',
    headers: authHeaders(),
    body: form,
  })
  if (!res.ok) {
    const data = await safeJson(res)
    throw new Error(data?.detail || `语音识别失败（${res.status}）`)
  }
  const data = await res.json()
  return data.text || ''
}

// ---- Feedback ----
export type FeedbackState = { liked: boolean; disliked: boolean }

export async function loadFeedback(sessionId: string): Promise<Record<number, FeedbackState>> {
  try {
    const res = await fetch(`${API_BASE}/chat/feedback?session_id=${encodeURIComponent(sessionId)}`, { headers: authHeaders() })
    if (!res.ok) return {}
    const data = await res.json()
    const out: Record<number, FeedbackState> = {}
    if (data && typeof data === 'object') {
      for (const k of Object.keys(data)) {
        const v = data[k]
        out[Number(k)] = typeof v === 'object'
          ? { liked: !!v.liked, disliked: !!v.disliked }
          : { liked: !!v, disliked: false }   // 兼容旧服务端（bool 形状）
      }
    }
    return out
  } catch { return {} }
}

export async function setFeedback(sessionId: string, messageIndex: number,
  state: 'like' | 'dislike' | 'none', messageId?: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/chat/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        session_id: sessionId, message_index: messageIndex,
        ...(messageId ? { message_id: messageId } : {}),
        liked: state === 'like', disliked: state === 'dislike',
      }),
    })
    return res.ok
  } catch { return false }
}

// ---- 举报（C7 投诉举报机制，2026-10-29）----
export async function reportMessage(sessionId: string, messageIndex: number, reason: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/chat/report`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ session_id: sessionId, message_index: messageIndex, reason }),
    })
    return res.ok
  } catch { return false }
}

// ---- 申诉（C7 冻结申诉，公开端点：被冻结用户无法登录）----
export async function submitAppeal(username: string, contact: string, reason: string): Promise<string> {
  const res = await fetch(`${API_BASE}/auth/appeal`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, contact, reason }),
  })
  if (!res.ok) throw new Error(await _errorDetail(res))
  const data = await res.json().catch(() => ({}))
  return data?.message || '申诉已提交'
}

// ---- 协议接受留痕（C11：登录勾选后调用，fire-and-forget）----
export async function agreeTerms() {
  try {
    await fetch(`${API_BASE}/auth/agree`, { method: 'POST', headers: authHeaders() })
  } catch { /* 留痕失败不影响使用 */ }
}

// ---- Stats ----
export async function trackVisit(path: string) {
  try {
    await fetch(`${API_BASE}/stats/visit`, {
      method: 'POST',
      // 带登录态：后端解析 uid 关联用户（用户维度分析数据源）
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ path }),
    })
  } catch { /* 埋点失败不影响体验 */ }
}

// ---- Voice ----
export interface VoiceCreds {
  app_id: string; room_id: string; user_id: string; rtc_token: string; task_id: string
}

export async function voiceStart(chatMode?: 'work' | 'entertainment'): Promise<VoiceCreds> {
  const res = await fetch(`${API_BASE}/voice/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    // E5：娱乐模式通话人设（后端同通道换 SystemMessages）
    body: JSON.stringify({ chat_mode: chatMode || 'work' }),
  })
  if (!res.ok) {
    // 透出后端错误信息（503 未配置 / 502 RTC 调用失败）
    const data = await safeJson(res)
    throw new Error(data?.detail || `语音服务错误（${res.status}）`)
  }
  return await res.json()
}

export async function voiceEnd(roomId: string, taskId: string) {
  try {
    await fetch(`${API_BASE}/voice/end`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ room_id: roomId, task_id: taskId }),
    })
  } catch { /* 挂断尽力而为，失败不阻塞 UI */ }
}

export async function voiceMessage(sessionId: string, role: 'user' | 'assistant', content: string): Promise<string> {
  try {
    const res = await fetch(`${API_BASE}/voice/message`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ session_id: sessionId, role, content }),
    })
    if (!res.ok) { console.warn('语音转录落库失败:', res.status); return '' }
    const data = await safeJson(res)
    return data?.msg_id || ''
  } catch { /* 转录持久化尽力而为 */ return '' }
}

/** 流式 TTS（朗读）：后端边到边转发音频分片，前端边收边播（首声延迟 ≈ 首个分片合成时间） */
// 音频 mime 嗅探（2026-11-26 修复朗读跳读）：后端 TTS 流可能是 mp3 或 wav，
// 统一标 audio/mpeg 会让老内核（微信 X5 等）解码失败 → 该段 onerror 被跳过
// =「跳读/突然结束」根因。按首字节判定：RIFF=wav、0xFF/ID3=mp3。
function sniffAudioMime(bytes: Uint8Array): string {
  if (bytes.length >= 4 && bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46) {
    return 'audio/wav'
  }
  return 'audio/mpeg'
}

export async function voiceTtsStream(
  text: string,
  sender: string | undefined,
  onFragment: (blob: Blob) => void,
  onDone: () => void,
): Promise<void> {
  return _voiceStream(`${API_BASE}/voice/tts`, { text, sender }, onFragment, onDone)
}

/** 音色试听（T60 C2，管理端音色分配卡）：与朗读同一流式帧协议，仅管理员端点 */
export async function voicePreview(
  speaker: string,
  text: string,
  onFragment: (blob: Blob) => void,
  onDone: () => void,
): Promise<void> {
  return _voiceStream(`${API_BASE}/voice/preview`, { speaker, text }, onFragment, onDone)
}

/** 流式 TTS 帧消费（/voice/tts 与 /voice/preview 共用）：后端边到边转发音频分片，
前端边收边播（首声延迟 ≈ 首个分片合成时间） */
async function _voiceStream(
  url: string,
  body: Record<string, unknown>,
  onFragment: (blob: Blob) => void,
  onDone: () => void,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const data = await safeJson(res)
    throw new Error(data?.detail || `语音合成错误（${res.status}）`)
  }
  const reader = res.body?.getReader()
  if (!reader) throw new Error('浏览器不支持流式播放')
  // 帧协议（kind 1B + len 4B BE + payload）：0x01 音频 / 0x02 错误 / 0x00 结束；
  // 首字节嗅探兼容旧后端裸 mp3（0xFF sync / 0x49 ID3）
  let buf = new Uint8Array(0)
  let frameMode: boolean | null = null
  let received = 0
  let errored: string | null = null
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    if (!value || value.byteLength === 0) continue
    const merged = new Uint8Array(buf.length + value.byteLength)
    merged.set(buf, 0)
    merged.set(value, buf.length)
    buf = merged
    if (frameMode === null) {
      frameMode = buf[0] !== 0xff && buf[0] !== 0x49
    }
    if (!frameMode) {
      // 旧后端裸 mp3：整体交给播放器（每段一个 Audio 由 MessageBubble 处理）
      received += buf.byteLength
      onFragment(new Blob([buf], { type: sniffAudioMime(buf) }))
      buf = new Uint8Array(0)
      continue
    }
    // 帧解析：半帧残留跨 read 续传
    let pos = 0
    while (pos + 5 <= buf.length) {
      const kind = buf[pos]
      if (kind !== 0x00 && kind !== 0x01 && kind !== 0x02) { pos += 1; continue }
      const len = (buf[pos + 1] << 24) | (buf[pos + 2] << 16) | (buf[pos + 3] << 8) | buf[pos + 4]
      if (len > 8 * 1024 * 1024) { pos += 1; continue }
      const end = pos + 5 + len
      if (end > buf.length) break  // 半帧
      if (kind === 0x01 && len > 0) {
        received += len
        onFragment(new Blob([buf.slice(pos + 5, end)], { type: sniffAudioMime(buf.slice(pos + 5, end)) }))
      } else if (kind === 0x02) {
        try { errored = JSON.parse(new TextDecoder().decode(buf.slice(pos + 5, end))).message || '合成失败' } catch { errored = '语音合成失败' }
      }
      // kind 0x00 结束标记：继续读流（后面不应有数据，但不阻塞）
      pos = end
    }
    buf = buf.slice(pos)
  }
  if (errored) throw new Error(errored)
  if (received === 0) throw new Error('语音合成失败：未返回音频')
  onDone()
}

// ---- Stream Chat ----
export function streamChat(
  params: {
    model: string
    temperature: number
    prompt: string
    images?: string[]
    history: { role: string; content: string }[]
    system_prompt: string
    session_id?: string
    decision?: { decision_id: string; approve: boolean }
    claude?: boolean
    force_cloud?: boolean
    reasoning_effort?: 'low' | 'medium' | 'high'
    target_agent?: string
    chat_mode?: 'work' | 'entertainment'
    chat_backend?: 'auto' | 'cloud' | 'local'  // N3 执行后端三态
    project_id?: number  // T56（2026-12-09）：CC 请求所属项目（云端解析目录下发本机）
  },
  onEvent: (event: any) => void,
  onError: (error: string, controller: AbortController) => void,
  // T33-C3：done 透传 display_content——直接命令（算数/时间等）无 token 事件，
  // 前端据此补齐空白气泡
  onDone: (controller: AbortController, displayContent?: string) => void,
  browserContext: boolean = false,
  onRetry?: () => void,  // #28（2026-11-14）：SSE 自动重连——重试前回调（UI 重置占位气泡）
): AbortController {
  const controller = new AbortController()

  const url = params.claude
    ? `${API_BASE}/chat/claude-stream`
    : browserContext
      ? `${API_BASE}/chat/stream?browser_context=true`
      : `${API_BASE}/chat/stream`

  // #28：网络错误/5xx 自动重试一次（同一请求体——消息 id 已保证落库幂等，
  // 重复流经 onRetry 重置占位气泡后从头续显，不重复落库）
  const doFetch = (attempt: number): Promise<Response> =>
    fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(params),
      signal: controller.signal,
    }).catch((e) => {
      if (attempt === 0 && onRetry) { onRetry(); return doFetch(1) }
      throw e
    })

  doFetch(0)
    .then(async (response) => {
      if ((response.status >= 500 || response.status === 0) && onRetry) {
        // 5xx：先重试一次，仍失败再走错误提示
        onRetry()
        const retryResp = await doFetch(1).catch(() => null)
        if (retryResp) {
          response = retryResp
        } else {
          onError('服务暂时不可用，请稍后重试', controller)
          return
        }
      }
      if (!response.ok) {
        // 提取后端错误详情（配额 429 等业务提示直接展示给用户）
        const text = await response.text()
        let msg = text
        try {
          const data = JSON.parse(text)
          if (data?.detail) msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
        } catch { /* 非 JSON 用原文 */ }
        onError(msg, controller)
        return
      }
      const reader = response.body?.getReader()
      if (!reader) return

      const decoder = new TextDecoder()
      let buffer = ''
      let gotDone = false

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const event = JSON.parse(line.slice(6))
              if (event.type === 'done') {
                // U4 继续生成：回答被 max_tokens 截断时后端带 truncated 标志
                if (event.data?.truncated) onEvent({ type: 'truncated' })
                gotDone = true
                // T23-P1：done 回调带自己的 controller——调用方据此判定
                // 「是否仍由本流持有」，旧流的 done/error 晚到不打断新流
                onDone(controller, event.data?.display_content)
              } else {
                onEvent(event)
              }
            } catch { /* skip malformed SSE data */ }
          }
        }
      }
      // 2026-10-19 修复：服务端 EOF/断流且无 done 帧时循环直接结束，loading 永久
      // 卡住——按「异常中断」走 onError 落库（有已收内容则保存），有 done 帧则跳过
      if (!gotDone) {
        onError('响应中断：服务端提前结束（未收到完成信号）', controller)
      }
    })
    .catch((err) => {
      if (err.name !== 'AbortError') {
        onError(String(err), controller)
      }
    })

  return controller
}

// T33-C4（2026-12-03）：追问预测后置——done 后异步拉取挂气泡（旧 SSE
// suggestions 事件分支保留一个发布周期兼容混合版本）
export async function fetchFollowups(sid: string): Promise<string[]> {
  try {
    const res = await fetch(`${API_BASE}/chat/followups/${sid}`, { headers: authHeaders() })
    if (!res.ok) return []
    const data = await res.json()
    return Array.isArray(data?.items)
      ? data.items.filter((x: any) => typeof x === 'string').slice(0, 3)
      : []
  } catch { return [] }
}

// ---- Admin ----
export async function fetchWebsites(): Promise<any[]> {
  try {
    const res = await fetch(`${API_BASE}/admin/websites`, { headers: authHeaders() })
    if (!res.ok) return []
    return await res.json()
  } catch { return [] }
}

export async function addWebsite(name: string, url: string, remark: string = ''): Promise<any> {
  const res = await fetch(`${API_BASE}/admin/websites`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ name, url, remark }),
  })
  return res.json()
}

export async function deleteWebsite(id: number): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/admin/websites/${id}`, { method: 'DELETE', headers: authHeaders() })
    return res.ok
  } catch { return false }
}

export async function freezeUser(userId: number, days: number, reason: string = ''): Promise<any> {
  const res = await fetch(`${API_BASE}/admin/users/freeze`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ user_id: userId, days, reason }),
  })
  return res.json()
}

// ---- Crawl Records ----
export async function fetchCrawlRecords(page: number = 1, limit: number = 20): Promise<{ records: any[]; total: number; page: number }> {
  try {
    const res = await fetch(`${API_BASE}/spider/save/records?page=${page}&limit=${limit}`, { headers: authHeaders() })
    if (!res.ok) return { records: [], total: 0, page: 1 }
    return await res.json()
  } catch { return { records: [], total: 0, page: 1 } }
}

export async function fetchCrawlRecordDetail(id: number): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/spider/save/record/${id}`, { headers: authHeaders() })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}

export async function readCrawlRecordFile(id: number): Promise<{ type: string; content?: string; data?: string }> {
  try {
    const res = await fetch(`${API_BASE}/spider/save/record/${id}/file`, { headers: authHeaders() })
    if (!res.ok) return { type: 'error' }
    return await res.json()
  } catch { return { type: 'error' } }
}

export async function deleteCrawlRecord(id: number): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/spider/save/record/${id}`, { method: 'DELETE', headers: authHeaders() })
    return res.ok
  } catch { return false }
}

// ---- Datasets ----
export async function uploadDataset(file: File): Promise<any> {
  return uploadFile('/data/upload', { file })
}

export async function fetchDatasets(): Promise<any[]> {
  try {
    const res = await fetch(`${API_BASE}/data/datasets`, { headers: authHeaders() })
    if (!res.ok) return []
    return await res.json()
  } catch { return [] }
}

export async function fetchDatasetPreview(id: number): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/data/dataset/${id}`, { headers: authHeaders() })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}

// ---- Code Monitor ----
export async function fetchMonitorStatus(): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/monitor/status`, { headers: headers() })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}

export async function fetchMonitorChanges(limit: number = 50): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/monitor/changes?limit=${limit}`, { headers: headers() })
    if (!res.ok) return { changes: [], total: 0 }
    return await res.json()
  } catch { return { changes: [], total: 0 } }
}

export async function fetchMonitorTimeline(): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/monitor/timeline`, { headers: headers() })
    if (!res.ok) return { timeline: [] }
    return await res.json()
  } catch { return { timeline: [] } }
}

/** 每日代码变更量（git 历史现算，重启不丢） */
export async function fetchMonitorDaily(days: number = 30): Promise<any[]> {
  try {
    const res = await fetch(`${API_BASE}/monitor/daily?days=${days}`, { headers: headers() })
    if (!res.ok) return []
    return (await res.json()).daily || []
  } catch { return [] }
}

export async function fetchMonitorFileTypes(): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/monitor/file-types`, { headers: headers() })
    if (!res.ok) return { distributions: [] }
    return await res.json()
  } catch { return { distributions: [] } }
}

export async function fetchDatasetAnalysis(id: number, charts = false, force = false): Promise<any> {
  try {
    const params = new URLSearchParams()
    if (charts) params.set('charts', '1')
    if (force) params.set('force', '1')
    const qs = params.toString()
    const res = await fetch(`${API_BASE}/data/analyze/${id}${qs ? '?' + qs : ''}`, { headers: authHeaders() })
    if (!res.ok) return null
    return await res.json()
  } catch { return null }
}


/** C4 注销（2026-10-29）：密码确认后级联删除全部个人数据 */
export async function deleteAccount(password: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/auth/delete-account`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ password }),
    })
    return res.ok
  } catch { return false }
}

// ———— 用户自持自定义模型（2026-11-15，迁移 0034：最稳定最合规通道） ————

export interface CustomModelInfo {
  name: string
  base_url: string
  overseas: boolean
  has_key: boolean
}

export async function fetchCustomModels(): Promise<CustomModelInfo[]> {
  try {
    const res = await fetch(`${API_BASE}/auth/custom-models`, { headers: authHeaders() })
    if (!res.ok) return []
    const data = await safeJson(res)
    return Array.isArray(data.models) ? data.models : []
  } catch { return [] }
}

export async function saveCustomModels(
  models: { name: string; base_url: string; overseas: boolean }[],
  newKeys: Record<string, string>,
): Promise<{ ok: boolean; error?: string }> {
  try {
    const res = await fetch(`${API_BASE}/auth/custom-models`, {
      method: 'PUT',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ models, new_keys: newKeys }),
    })
    const data = await safeJson(res)
    if (!res.ok) return { ok: false, error: data?.detail || '保存失败' }
    return { ok: true }
  } catch { return { ok: false, error: '网络错误' } }
}

// ---- T26 工作台文件浏览器（2026-11-23）----
export async function workspaceCall(op: string, payload: Record<string, unknown> = {}): Promise<any> {
  try {
    const res = await fetch(`${API_BASE}/agent/workspace/call`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ op, payload }),
    })
    const data = await safeJson(res)
    if (!res.ok) throw Object.assign(new Error(data?.detail || '请求失败'), { detail: data?.detail })
    return data
  } catch (e: any) {
    throw Object.assign(new Error(e?.message || '网络错误'), { detail: e?.detail })
  }
}

// ---- T30 P1-7 Agent View 任务列表（2026-12-01）：某 agent 全部通话记录（跨会话）----
export async function agentCalls(agent: string): Promise<any[]> {
  try {
    const res = await fetch(`${API_BASE}/chat/calls/by-agent/${encodeURIComponent(agent)}`, { headers: authHeaders() })
    if (!res.ok) return []
    const data = await safeJson(res)
    return Array.isArray(data?.calls) ? data.calls : []
  } catch { return [] }
}

// ---- T36（2026-12-04）本机斜杠命令清单（输入框 / 浮层）----
// 本机 .claude/commands 只有本机知道：云端经 WS 问本机 Agent（后端 60s 缓存）。
// 离线/超时返回 []——前端兜底显示内置 /help /clear。前端 60s 缓存双保险
// （浮层每次键入不重复问）
export interface SlashCommandEntry { name: string; description: string }
let _slashCommandsCache: { ts: number; data: SlashCommandEntry[] } | null = null
export async function fetchSlashCommands(): Promise<SlashCommandEntry[]> {
  if (_slashCommandsCache && Date.now() - _slashCommandsCache.ts < 60000) {
    return _slashCommandsCache.data
  }
  let result: SlashCommandEntry[] = []
  try {
    const res = await fetch(`${API_BASE}/agent/commands`, { headers: authHeaders() })
    if (res.ok) {
      const data = await safeJson(res)
      result = Array.isArray(data?.commands) ? data.commands : []
    }
  } catch { /* 离线/超时 → [] 兜底 */ }
  _slashCommandsCache = { ts: Date.now(), data: result }
  return result
}

// ---- T37 C1（2026-12-04）CC 工作目录（cwd 条）----
// 云端经 WS 问本机 bridge（后端 60s 缓存）；离线/超时 ok=false + detail 人话。
// 查询有 30s 前端缓存；设置成功强制刷新（下一条消息起生效）
export interface AgentCwdInfo { ok: boolean; cwd: string; is_git: boolean; branch: string; detail: string }
let _cwdCache: { ts: number; data: AgentCwdInfo } | null = null
export async function fetchAgentCwd(force = false): Promise<AgentCwdInfo> {
  if (!force && _cwdCache && Date.now() - _cwdCache.ts < 30000) {
    return _cwdCache.data
  }
  let result: AgentCwdInfo = { ok: false, cwd: '', is_git: false, branch: '', detail: '未知目录' }
  try {
    const res = await fetch(`${API_BASE}/agent/cwd`, { headers: authHeaders() })
    if (res.ok) {
      const data = await safeJson(res)
      if (data && typeof data === 'object') result = { ok: !!data.ok, cwd: data.cwd || '', is_git: !!data.is_git, branch: data.branch || '', detail: data.detail || '' }
    } else if (res.status === 403) {
      result = { ok: false, cwd: '', is_git: false, branch: '', detail: '当前账号未绑定本地智能体' }
    }
  } catch { /* 离线/超时 → 兜底 */ }
  _cwdCache = { ts: Date.now(), data: result }
  return result
}

export async function setAgentCwd(path: string): Promise<AgentCwdInfo> {
  let result: AgentCwdInfo = { ok: false, cwd: '', is_git: false, branch: '', detail: '切换失败，请重试' }
  try {
    const res = await fetch(`${API_BASE}/agent/cwd`, {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    })
    const data = await safeJson(res)
    if (data && typeof data === 'object') {
      result = { ok: !!data.ok, cwd: data.cwd || '', is_git: !!data.is_git, branch: data.branch || '', detail: data.detail || (data.ok ? '' : '切换失败') }
    }
  } catch { /* 离线/超时 → 兜底 */ }
  if (result.ok) _cwdCache = { ts: Date.now(), data: result }
  return result
}
