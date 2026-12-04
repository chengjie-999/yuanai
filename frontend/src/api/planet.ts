/* 知识星球 API — 星球/导图/笔记/导入任务/检索 */
import { API_BASE, getToken, authHeaders, uploadFile } from './index'


async function req<T = any>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...authHeaders(), ...(init?.headers || {}) } })
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* ignore */ }
    throw new Error(detail)
  }
  return await res.json()
}

/* ---- 星球 ---- */
export function listPlanets() { return req('/planet/list').then((d: any) => d.planets || []) }
export function createPlanet(name: string, description = '') {
  return req('/planet/', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, description }) })
}
export function updatePlanet(pid: number, patch: { name?: string; description?: string; sort_order?: number }) {
  return req(`/planet/${pid}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) })
}
export function deletePlanet(pid: number) { return req(`/planet/${pid}`, { method: 'DELETE' }) }

/* ---- 导图 ---- */
export function listMaps(pid: number) { return req(`/planet/${pid}/maps`).then((d: any) => d.maps || []) }
export function getMap(mid: number) { return req(`/planet/maps/${mid}`).then((d: any) => d.map) }
export function getMapTree(mid: number) { return req(`/planet/maps/${mid}/tree`) }
export async function getMapOutline(mid: number): Promise<string> {
  // 后端返回 markdown 文本（非 JSON），不能用 req 的 res.json()
  const res = await fetch(`${API_BASE}/planet/maps/${mid}/outline`, { headers: authHeaders() })
  if (!res.ok) throw new Error('大纲加载失败')
  return await res.text()
}
export function deleteMap(mid: number) { return req(`/planet/maps/${mid}`, { method: 'DELETE' }) }

/** 批量导入：files 与相对路径平行对齐（webkitdirectory 文件夹） */
export function importMaps(pid: number, files: File[], paths: string[]) {
  return uploadFile(`/planet/${pid}/import`, { files }, { paths })
}

export function convertMap(mid: number) { return req(`/planet/maps/${mid}/convert`, { method: 'POST' }) }

/* ---- 笔记 ---- */
export function listNotes(pid?: number, mid?: number) {
  const q = new URLSearchParams()
  if (pid) q.set('pid', String(pid))
  if (mid) q.set('mid', String(mid))
  return req(`/planet/notes?${q}`).then((d: any) => d.notes || [])
}
export function getNote(nid: number) { return req(`/planet/notes/${nid}`).then((d: any) => d.note) }
/* T37-C5 wiki 链接：按标题精确查找本人笔记（跳转/创建判定） */
export function lookupNote(title: string) {
  return req(`/planet/notes/lookup?title=${encodeURIComponent(title)}`).then((d: any) => d.note)
}
/* T37-C5 反向链接：正文含 [[本笔记标题]] 的其他笔记 */
export function noteBacklinks(nid: number) {
  return req(`/planet/notes/${nid}/backlinks`).then((d: any) => d.backlinks || [])
}
export function saveNote(nid: number, content: string, title = '') {
  return req(`/planet/notes/${nid}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content, title }) })
}
export function createNote(planetId: number, content: string, title = '') {
  return req('/planet/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ planet_id: planetId, content, title }) })
}
export function deleteNote(nid: number) { return req(`/planet/notes/${nid}`, { method: 'DELETE' }) }
// 复审徽章（知识星球 P2，2026-11-21）：人确认/撤销「已验证」
export function verifyNote(nid: number, verified: boolean) {
  return req(`/planet/notes/${nid}/verify`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ verified }) })
}

/* ---- 任务与检索 ---- */
export function getJob(jid: number) { return req(`/planet/jobs/${jid}`) }
export function searchPlanet(q: string, pid = 0, topK = 5) {
  return req(`/planet/search?q=${encodeURIComponent(q)}${pid ? `&pid=${pid}` : ''}&top_k=${topK}`).then((d: any) => d.results || [])
}

/* 图片资产 URL（<img> 无法带 header，走 ?token=） */
export function planetAssetUrl(pid: number, mid: number, name: string): string {
  return `${API_BASE}/planet/asset/${pid}/${mid}/${encodeURIComponent(name)}?token=${getToken()}`
}

/* 导图原始文件基础 URL（token 由 useSecuredUrl 换 5 秒 sse token，S1.2 不落长期 JWT） */
export function mapOriginUrl(mid: number): string {
  return `${API_BASE}/planet/maps/${mid}/origin`
}
