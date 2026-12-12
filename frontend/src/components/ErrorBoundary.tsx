import { Component } from 'react'

/* 顶层错误边界（失败可感知纪律#9）：渲染崩溃时给出可读文案 + 整页重载
   恢复出口（清状态重渲同一棵坏树会死循环，reload 是唯一可靠恢复）。
   覆盖两处：AppLayout 内容区（登录后全部页面）与 AppInner 公开路由段
   （Landing/Login/api-docs——此前崩溃=白屏无恢复出口）。 */
export class ErrorBoundary extends Component<{ children: React.ReactNode }, { hasError: boolean; error: string }> {
  state = { hasError: false, error: '' }
  static getDerivedStateFromError(e: Error) { return { hasError: true, error: e.message } }
  render() {
    if (this.state.hasError) {
      return (
        <div role="alert" style={{ padding: 40, textAlign: 'center', color: 'var(--danger)' }}>
          <h3>页面加载异常</h3>
          <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>{this.state.error}</p>
          <button onClick={() => window.location.reload()} style={{ marginTop: 12, padding: '6px 16px', cursor: 'pointer' }}>重试</button>
        </div>
      )
    }
    return this.props.children
  }
}
