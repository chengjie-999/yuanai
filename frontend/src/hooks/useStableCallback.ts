import { useCallback, useRef } from 'react'

/**
 * T66-2（2026-12-11）：稳定引用回调——React 18 无原生 useEvent，用「渲染期
 * ref 快照 + 空依赖 useCallback」实现：调用永远拿最新实现，引用永远不变。
 *
 * 用途：传给 React.memo 子组件（如 MessageBubble）的回调。普通函数声明每次
 * 渲染都是新引用，会 100% 打穿 memo——流式每 40ms 渲染一次，全列表气泡
 * 跟着重渲染是卡顿主因之一。
 *
 * 实现语义与 useEvent RFC 一致：ref.current 在渲染期同步更新（非 effect——
 * effect 前的事件调用会拿到旧实现）。
 */
export function useStableCallback<T extends (...args: any[]) => any>(fn: T): T {
  const ref = useRef(fn)
  ref.current = fn
  return useCallback((...args: Parameters<T>): ReturnType<T> => ref.current(...args), []) as T
}
