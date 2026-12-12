import { useState, useRef, useCallback, useEffect } from 'react'

/* 查看器打开标记（T16 批次 2，2026-11-18）：查看器（图片/SVG/HTML 全屏放大）
   渲染在气泡行 DOM 内，touch 事件会冒泡到行级/块级长按计时器 → 放大后长按
   弹出与消息相同的菜单。ZoomViewer 挂载时计数 +1、卸载 -1，行级与块级
   长按计时器检查 isZoomViewerOpen()，置位时直接跳过——查看器内长按彻底不生效。 */
let _viewerOpenCount = 0
export function isZoomViewerOpen(): boolean {
  return _viewerOpenCount > 0
}

/* ============================================================
   统一查看器（2026-11-04 用户拍板「整体检查，不要再出问题」定稿）

   架构：一个外壳 ZoomViewer + 一套缩放 ZoomViewport，三种内容各自
   用与图片相同的 CSS 适配（max-width/max-height 约束、基准 1）：
   - 图片：<img> + CSS max（浏览器自动等比）
   - SVG（图表/SVG 图形）：容器定宽 90vw + svg{width:100%;height:auto}
     ——height:auto 在有 viewBox 时按比例；width:100% 有定宽容器参照
     不塌缩（塌缩条件=容器无定宽或 width/height 双 auto，均已规避）
   - HTML 渲染块：iframe + 注入脚本（独立文档，事件不冒泡宿主）
   缩放交互全部由 ZoomViewport 承担（滚轮/拖拽/双击/捏合/提示/重置/Esc）
   ============================================================ */

export function ZoomViewport({ children, onClose }: {
  children: React.ReactNode; onClose: () => void
}) {
  const [scale, setScale] = useState(1)
  const [offset, setOffset] = useState({ x: 0, y: 0 })
  const [dragging, setDragging] = useState(false)
  const lastPos = useRef({ x: 0, y: 0 })
  const lastPinchDist = useRef(0)
  const lastPinchScale = useRef(1)
  const containerRef = useRef<HTMLDivElement>(null)
  const wrapRef = useRef<HTMLDivElement | null>(null)
  const dragOffRef = useRef({ x: 0, y: 0 })

  const clampScale = (s: number) => Math.max(0.3, Math.min(s, 10))
  const atBase = () => scale <= 1.01

  // 滚轮不穿透（2026-12-12 用户实测「放大滑动滚轮外面的聊天界面滚动」）：
  // React 合成 wheel 挂在根级被动监听，stopPropagation 拦不住浏览器对冒泡链
  // 上祖先滚动容器的默认滚动——挂原生非被动监听 preventDefault 截断。
  // ★只 preventDefault 不 stopPropagation：React 合成 wheel 是根级委托，
  // 原生 stopPropagation 会把事件拦在容器、根级合成处理器永不触发 →
  // 缩放逻辑整个失效（探针实证徽章不出、transform 恒 scale(1)）。
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const onNativeWheel = (e: WheelEvent) => {
      e.preventDefault()
    }
    el.addEventListener('wheel', onNativeWheel, { passive: false })
    return () => el.removeEventListener('wheel', onNativeWheel)
  }, [])

  // 鼠标滚轮缩放（以光标位置为中心）
  const onWheel = useCallback((e: React.WheelEvent) => {
    e.stopPropagation()
    const rect = containerRef.current?.getBoundingClientRect()
    if (!rect) return
    const mx = e.clientX - rect.left - rect.width / 2
    const my = e.clientY - rect.top - rect.height / 2
    const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12
    setScale((prev) => {
      const next = clampScale(prev * factor)
      setOffset((off) => ({
        x: (off.x - mx) * (next / prev) + mx,
        y: (off.y - my) * (next / prev) + my,
      }))
      return next
    })
  }, [])

  // 鼠标拖拽平移（放大后）
  const onMouseDown = useCallback((e: React.MouseEvent) => {
    if (atBase()) return
    e.stopPropagation()
    setDragging(true)
    lastPos.current = { x: e.clientX - offset.x, y: e.clientY - offset.y }
  }, [scale, offset])

  // 拖拽丝滑（2026-12-12 用户实测卡顿）：拖拽中直写 wrapper transform——
  // 无 setState 逐帧重渲染；松手一次性提交状态（徽章/重置仍读状态）
  const onMouseMove = useCallback((e: React.MouseEvent) => {
    if (!dragging) return
    const x = e.clientX - lastPos.current.x
    const y = e.clientY - lastPos.current.y
    dragOffRef.current = { x, y }
    if (wrapRef.current) {
      wrapRef.current.style.transform = `translate(${x}px, ${y}px) scale(${scale})`
    }
  }, [dragging, scale])

  const onMouseUp = useCallback(() => {
    if (!dragging) return
    setDragging(false)
    setOffset(dragOffRef.current)
  }, [dragging])

  // 点击空白关闭（未放大时）
  const onBackdropClick = useCallback((_e: React.MouseEvent) => {
    if (atBase()) onClose()
  }, [scale, onClose])

  // 移动端触摸缩放
  const getTouchDist = (touches: React.TouchList) => {
    const dx = touches[0].clientX - touches[1].clientX
    const dy = touches[0].clientY - touches[1].clientY
    return Math.hypot(dx, dy)
  }

  const onTouchStart = useCallback((e: React.TouchEvent) => {
    if (e.touches.length === 2) {
      e.stopPropagation()
      lastPinchDist.current = getTouchDist(e.touches)
      lastPinchScale.current = scale
    } else if (e.touches.length === 1 && scale > 1) {
      lastPos.current = { x: e.touches[0].clientX - offset.x, y: e.touches[0].clientY - offset.y }
      setDragging(true)
    }
  }, [scale, offset])

  const onTouchMove = useCallback((e: React.TouchEvent) => {
    if (e.touches.length === 2) {
      e.stopPropagation()
      const dist = getTouchDist(e.touches)
      if (lastPinchDist.current > 0) {
        const ratio = dist / lastPinchDist.current
        setScale(clampScale(lastPinchScale.current * ratio))
      }
    } else if (e.touches.length === 1 && dragging) {
      setOffset({ x: e.touches[0].clientX - lastPos.current.x, y: e.touches[0].clientY - lastPos.current.y })
    }
  }, [dragging])

  const onTouchEnd = useCallback((e: React.TouchEvent) => {
    if (e.touches.length < 2) {
      lastPinchDist.current = 0
      setDragging(false)
    }
  }, [])

  // 双击切换缩放（回到 1 / 放大 2.5 倍）
  const onDoubleClick = useCallback((e: React.MouseEvent) => {
    e.stopPropagation()
    if (!atBase()) {
      setScale(1)
      setOffset({ x: 0, y: 0 })
    } else {
      setScale(2.5)
    }
  }, [scale])

  // Esc 关闭
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      ref={containerRef}
      onClick={onBackdropClick}
      onWheel={onWheel}
      onMouseMove={onMouseMove}
      onMouseUp={onMouseUp}
      onMouseLeave={onMouseUp}
      onTouchStart={onTouchStart}
      onTouchMove={onTouchMove}
      onTouchEnd={onTouchEnd}
      style={{
        // 占满宿主全屏（宿主用 column 布局 + flex:1 高度拉伸；width 100% 补
        // 交叉轴）——容器若只有内容高度，放大后上下立即撞边被裁剪
        position: 'relative', flex: 1, minHeight: 0, minWidth: 0, width: '100%',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        overflow: 'hidden', touchAction: 'none',
      }}
    >
      {/* 缩放比例提示（偏离 100% 时显示） */}
      {!atBase() && (
        <div style={{
          position: 'absolute', top: 12, left: 12, zIndex: 10,
          background: 'var(--overlay)', color: '#fff', fontSize: 12,
          padding: '4px 10px', borderRadius: 12,
        }}>
          {Math.round(scale * 100)}%
        </div>
      )}

      {/* 重置按钮 */}
      {!atBase() && (
        <button
          onClick={(e) => { e.stopPropagation(); setScale(1); setOffset({ x: 0, y: 0 }) }}
          style={{
            position: 'absolute', bottom: 16, left: '50%', transform: 'translateX(-50%)', zIndex: 10,
            background: 'rgba(255,255,255,0.15)', color: '#fff', border: '1px solid rgba(255,255,255,0.25)',
            borderRadius: 8, padding: '6px 16px', fontSize: 13, cursor: 'pointer',
          }}
          onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(255,255,255,0.3)'}
          onMouseLeave={(e) => e.currentTarget.style.background = 'rgba(255,255,255,0.15)'}
        >重置缩放</button>
      )}

      {/* 内容（transform 缩放/平移；拖拽中由 onMouseMove 直写 ref 保持丝滑） */}
      <div
        ref={wrapRef}
        onClick={(e) => e.stopPropagation()}
        onMouseDown={onMouseDown}
        onDoubleClick={onDoubleClick}
        style={{
          transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
          transition: dragging ? 'none' : 'transform 0.15s ease',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          maxWidth: '100%', maxHeight: '100%',
        }}
      >
        {children}
      </div>
    </div>
  )
}

/* 查看器外壳（图片/SVG/HTML/代码共用）：全屏弹层 + 关闭按钮 + 可选标题 +
   ZoomViewport。点击背景（未放大时）与 Esc 关闭。
   plain（2026-12-12 代码块大视图）：不包 ZoomViewport——代码查看用滚动
   而非缩放，滚轮/拖拽语义冲突；Esc 关闭由外壳自处理（ZoomViewport 版
   的 Esc 在其内部）。 */
export function ZoomViewer({ children, onClose, title, plain }: {
  children: React.ReactNode; onClose: () => void; title?: string; plain?: boolean
}) {
  const shellRef = useRef<HTMLDivElement | null>(null)
  // 挂载/卸载维护查看器打开计数（isZoomViewerOpen 供长按计时器检查）
  useEffect(() => {
    _viewerOpenCount += 1
    return () => { _viewerOpenCount -= 1 }
  }, [])
  // plain 模式：Esc 关闭（图片等非 plain 模式的 Esc 由 ZoomViewport 处理）
  useEffect(() => {
    if (!plain) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [plain, onClose])
  // plain 模式滚轮防穿透（2026-12-12 用户「放大滑动滚轮外面的聊天界面滚动」
  // 同族问题）：iframe 是独立文档，滚轮在 iframe 上走内容自然滚动（HTML 查看器
  // 拍板口径「就上下滑动吧」）不冒泡宿主；遮罩区滚轮原生 preventDefault 阻断，
  // 防滚动穿透到后面聊天列表。只 preventDefault 不 stopPropagation（同
  // ZoomViewport 注释：合成事件根级委托不能被原生 stopPropagation 杀死）。
  useEffect(() => {
    if (!plain) return
    const el = shellRef.current
    if (!el) return
    const onNativeWheel = (e: WheelEvent) => { e.preventDefault() }
    el.addEventListener('wheel', onNativeWheel, { passive: false })
    return () => el.removeEventListener('wheel', onNativeWheel)
  }, [plain])
  return (
    <div ref={shellRef} onClick={() => onClose()} style={{
      position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9999, background: 'rgba(0,0,0,0.8)',
      display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      overflow: 'hidden', touchAction: 'none',
    }}>
      <button
        onClick={(e) => { e.stopPropagation(); onClose() }}
        style={{
          position: 'absolute', top: 16, right: 16, zIndex: 10,
          width: 36, height: 36, borderRadius: '50%',
          border: 'none', background: 'rgba(255,255,255,0.15)',
          color: '#fff', fontSize: 18, cursor: 'pointer',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          transition: 'background 0.15s',
        }}
        onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(255,255,255,0.3)'}
        onMouseLeave={(e) => e.currentTarget.style.background = 'rgba(255,255,255,0.15)'}
      >✕</button>

      {title && (
        <div style={{
          position: 'absolute', top: 16, left: '50%', transform: 'translateX(-50%)', zIndex: 10,
          color: '#fff', fontSize: 13, fontWeight: 600,
          background: 'var(--overlay)', padding: '4px 14px', borderRadius: 12,
          pointerEvents: 'none',
        }}>{title}</div>
      )}

      {plain ? children : <ZoomViewport onClose={onClose}>{children}</ZoomViewport>}
    </div>
  )
}

interface Props {
  src: string
  onClose: () => void
}

/* 图片查看器：img + CSS max 适配（浏览器自动等比）——基准缩放 1 */
export default function ZoomableImage({ src, onClose }: Props) {
  return (
    <ZoomViewer onClose={onClose}>
      <img
        src={src}
        draggable={false}
        style={{
          maxWidth: '90vw',
          maxHeight: '90vh',
          borderRadius: 8,
          boxShadow: '0 8px 40px var(--overlay)',
          cursor: 'grab',
          userSelect: 'none',
          pointerEvents: 'auto',
        }}
      />
    </ZoomViewer>
  )
}
