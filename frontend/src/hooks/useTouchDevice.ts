import { useEffect, useState } from 'react'

// 触屏设备检测（T33-C1，2026-12-03）：pointer:coarse 优先 + touch 事件兜底。
// 与 useIsMobile（宽度断点语义）互补：触屏=交互能力（长按/滑动），宽度=布局断点。
// 全站此前仅 index.css:507 一处 @media(hover:none)，JS 层无触屏检测。
export function useTouchDevice(): boolean {
  const [isTouch, setIsTouch] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false
    return detect()
  })
  useEffect(() => {
    // 触屏能力一般不随会话变化；监听 matchMedia 变更兜底（如设备模式切换）
    const mq = window.matchMedia?.('(pointer: coarse)')
    if (!mq) return
    const onChange = () => setIsTouch(detect())
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  return isTouch
}

function detect(): boolean {
  if (window.matchMedia?.('(pointer: coarse)').matches) return true
  return 'ontouchstart' in window || navigator.maxTouchPoints > 0
}
