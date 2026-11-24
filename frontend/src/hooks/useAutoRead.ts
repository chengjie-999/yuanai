import { useSyncExternalStore } from 'react'

/* ============================================================
   自动朗读开关（跨组件同步）— 顶部栏喇叭 / 设置页开关 / 聊天页
   共享同一 localStorage 键 'autoRead'：默认开启，仅显式存 '0' 为关
   ============================================================ */

const KEY = 'autoRead'
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

export function getAutoRead(): boolean {
  try { return localStorage.getItem(KEY) !== '0' } catch { return true }  // 存储受限默认开启
}

// 用户手动切换标记（2026-11-25 修复「不持久化」竞态）：挂载后用户在服务端
// 偏好到达前手动切换 → fetch 回填不得覆盖用户刚做的操作
let _userTouched = false

export function wasAutoReadTouched(): boolean {
  return _userTouched
}

/** 切换开关并广播；返回切换后的值 */
export function toggleAutoRead(): boolean {
  const next = !getAutoRead()
  try { localStorage.setItem(KEY, next ? '1' : '0') } catch { /* 不落盘仅本次会话 */ }
  _userTouched = true
  emit()
  return next
}

/** 直接设值并广播（多端同步 P1：服务端偏好回填用，非切换语义） */
export function setAutoReadValue(v: boolean) {
  try { localStorage.setItem(KEY, v ? '1' : '0') } catch { /* 不落盘仅本次会话 */ }
  emit()
}

/** 订阅式读取：任意一处切换，顶部栏/设置页/聊天页实时同步 */
export function useAutoRead(): boolean {
  return useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => { listeners.delete(cb) } },
    getAutoRead,
  )
}
