import { trackVisit } from './api'
import { useState, useCallback, useEffect, lazy, Suspense } from 'react'
import { BrowserRouter, Routes, Route, Navigate, Link, useLocation, useNavigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import { ThemeProvider, useTheme } from './contexts/ThemeContext'
import AgentStatus from './components/AgentStatus'
import AnnouncementBar from './components/AnnouncementBar'
import ContextUsageBadge from './components/chat/ContextUsageBadge'
import { ErrorBoundary } from './components/ErrorBoundary'
import { useAutoRead, toggleAutoRead } from './hooks/useAutoRead'
import { useIsMobile } from './hooks/useIsMobile'
import { SpeakerIcon, SpeakerOffIcon } from './components/icons'

/* 路由级懒加载：公开页访客无需下载聊天/后台代码，首屏体积大减 */
const ChatPage = lazy(() => import('./components/ChatPage'))
const LoginPage = lazy(() => import('./components/LoginPage'))
const LandingPage = lazy(() => import('./components/LandingPage'))
import NotFoundPage from './components/NotFoundPage'
const AboutPage = lazy(() => import('./components/AboutPage'))
const ApiDocsPage = lazy(() => import('./pages/ApiDocsPage'))
const AgreementPage = lazy(() => import('./components/AgreementPage'))
const AdminPage = lazy(() => import('./components/AdminPage'))
const UserPage = lazy(() => import('./components/UserPage'))
const SettingsPage = lazy(() => import('./components/SettingsPage'))
const AgentPage = lazy(() => import('./components/AgentPage'))
const BillingPage = lazy(() => import('./components/BillingPage'))
const AgentAnalysisPage = lazy(() => import('./pages/AgentAnalysisPage'))
const AgentAutomationPage = lazy(() => import('./pages/AgentAutomationPage'))
const AgentKnowledgePage = lazy(() => import('./pages/AgentKnowledgePage'))
const RFMDashboard = lazy(() => import('./pages/RFMDashboard'))
const AnalysisDashboard = lazy(() => import('./pages/AnalysisDashboard'))
const DashboardBoardPage = lazy(() => import('./pages/DashboardBoardPage'))
const MedicalPage = lazy(() => import('./components/MedicalPage'))
const CollectionRecordsPage = lazy(() => import('./components/CollectionRecordsPage'))
const WorkspacePage = lazy(() => import('./components/chat/panels/WorkspacePanel'))  // T26 工作台（2026-11-23）
const PlanetPage = lazy(() => import('./pages/PlanetPage'))
const PlanPage = lazy(() => import('./pages/PlanPage'))

/* 懒加载页面统一的加载占位（保持 Header 不闪） */
function PageLoading() {
  return (
    <div style={{
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      padding: '15vh 0', color: 'var(--text-muted)', fontSize: 13, gap: 8,
    }}>
      <span style={{
        width: 14, height: 14, border: '2px solid var(--border)',
        borderTopColor: 'var(--accent)', borderRadius: '50%',
        display: 'inline-block', animation: 'spin 0.8s linear infinite',
      }} />
      加载中...
    </div>
  )
}

/* 右上角自动朗读开关（喇叭图标，豆包同款位置）：开启后 AI 回复完成自动出声 */
function AutoReadToggle() {
  const autoRead = useAutoRead()
  return (
    <button onClick={() => toggleAutoRead()} role="switch" aria-checked={autoRead}
      className="yuan-tip yuan-tip-down" data-tip={autoRead ? '自动朗读已开：AI 回复自动出声' : '自动朗读已关：点击开启'}
      aria-label={autoRead ? '关闭自动朗读' : '开启自动朗读'}
      style={{
        background: 'none', border: 'none', cursor: 'pointer', padding: 6, lineHeight: 1,
        color: autoRead ? 'var(--accent)' : 'var(--text-muted)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        opacity: autoRead ? 1 : 0.7, transition: 'all 0.15s',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.opacity = '1' }}
      onMouseLeave={(e) => { e.currentTarget.style.opacity = autoRead ? '1' : '0.7' }}
    >
      {autoRead ? <SpeakerIcon size={18} /> : <SpeakerOffIcon size={18} />}
    </button>
  )
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { token, loading } = useAuth()
  if (loading) return null
  if (!token) return <Navigate to="/login" replace />
  return <>{children}</>
}

function AdminRoute({ children }: { children: React.ReactNode }) {
  const { token, loading, isAdmin } = useAuth()
  if (loading) return null
  if (!token) return <Navigate to="/login" replace />
  if (!isAdmin) return <Navigate to="/chat" replace />
  return <>{children}</>
}

function AppLayout() {
  const { user, logout, isAdmin } = useAuth()
  const { isDark, toggle: toggleTheme } = useTheme()
  const location = useLocation()
  const navigate = useNavigate()
  const [resetKey, setResetKey] = useState(0)
  // 移动端适配（2026-11-08）：顶栏此前零适配——52px 塞 品牌+3导航+6 右侧
  // 元素手机上必溢出。移动端：导航横向滚动、隐藏低价值项（自动朗读开关/
  // 上下文徽标）、昵称只留头像
  const isMobile = useIsMobile()

  // 点击左上角品牌 → 回官网首页（聊天会话重置，回来时是全新欢迎页）
  const goHome = useCallback(() => {
    setResetKey((k) => k + 1)
    navigate('/')
  }, [navigate])

  const isActive = (path: string) => location.pathname === path || (path === '/chat/admin' && location.pathname.startsWith('/chat/admin'))

  const navLinkStyle = (path: string) => ({
    background: 'transparent', border: 'none',
    color: isActive(path) ? 'var(--text-primary)' : 'var(--text-secondary)',
    fontWeight: (isActive(path) ? 600 : 400) as any, fontSize: 14,
    padding: '0 14px', height: 52, cursor: 'pointer',
    borderBottom: isActive(path) ? '2px solid var(--text-primary)' : '2px solid transparent',
    transition: 'all 0.15s', display: 'flex', alignItems: 'center', gap: 6,
    textDecoration: 'none',
  })

  return (
    // T14 P0-1（2026-11-17）：高度走 .app-shell 双声明（100vh 先行、dvh 覆盖）——
    // 老内核（X5 等）不支持 dvh 时整条失效 → 应用壳无高度、flex 列塌陷，是手机端
    // 各类「偏移/塌陷」的根源；inline 单声明做不了 fallback
    <div className="app-shell" style={{ display: 'flex', flexDirection: 'column' }}>
      {/* 更新公告条（2026-10-31）：顶栏下方最新未读一条，弹窗宿主形态下不显示 */}
      {!window.opener && <AnnouncementBar />}
      {/* 弹窗宿主（计划面板等独立窗口）：整个顶栏藏起——完全独立形态，无品牌行无导航 */}
      {!window.opener && (
      <header className="app-header" style={{
        background: 'var(--header-bg)', borderBottom: '1px solid var(--border)',
        padding: '0 12px', display: 'flex', alignItems: 'center', height: 52, flexShrink: 0,
        gap: 8,
      }}>
        <span className="brand" onClick={goHome} style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)', letterSpacing: -0.3, cursor: 'pointer', flexShrink: 0, userSelect: 'none' }}>
          小元AI
        </span>
        <nav style={{ display: 'flex', gap: 0, overflowX: 'auto', minWidth: 0,
          scrollbarWidth: 'none', msOverflowStyle: 'none' }}>
          <Link to="/chat" style={{ ...navLinkStyle('/chat'), flexShrink: 0 }}>对话</Link>
          {/* 知识星球暂不给普通用户展示（2026-10-31 用户拍板）：导航入口仅 admin */}
          {isAdmin && (
            <Link to="/chat/planet" style={{ ...navLinkStyle('/chat/planet'), flexShrink: 0 }}>知识星球</Link>
          )}
          {isAdmin && (
            <Link to="/chat/admin" style={{ ...navLinkStyle('/chat/admin'), flexShrink: 0 }}>管理</Link>
          )}
        </nav>
        <div style={{ flex: 1 }} />
        <div style={{ display: 'flex', alignItems: 'center', gap: isMobile ? 4 : 8 }}>
          {/* 上下文用量徽标（2026-11-06）：仅主聊天页显示（ChatPage 挂载写入
              当前会话 id；独立面板/后台无会话上下文不显示）；移动端隐藏
              （2026-11-08：信息密度低价值，留宽度给导航横滚） */}
          {location.pathname === '/chat' && !isMobile && <ContextUsageBadge />}
          {/* 自动朗读开关：移动端隐藏（设置页可管，2026-11-08） */}
          {!isMobile && <AutoReadToggle />}
          <button onClick={toggleTheme} aria-label={isDark ? '切换亮色模式' : '切换暗色模式'}
            className="theme-toggle yuan-tip yuan-tip-down" data-tip={isDark ? '切换亮色模式' : '切换暗色模式'}
            style={{
              width: 44, height: 24, borderRadius: 12, border: 'none',
              background: isDark ? 'var(--bg-tertiary)' : 'var(--border)',
              cursor: 'pointer', position: 'relative', padding: 0, flexShrink: 0,
              transition: 'background 0.3s',
            }}
          >
            <span className="toggle-knob" style={{
              position: 'absolute', top: 2, left: isDark ? 22 : 2,
              width: 20, height: 20, borderRadius: '50%',
              background: isDark ? '#4da6ff' : '#ffffff',
              transition: 'left 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
            }}>
              {isDark ? (
                <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>
                </svg>
              ) : (
                <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#f59e0b" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>
                </svg>
              )}
            </span>
          </button>
          {/* 手机端也显示本地 Agent 在线状态（能力清单小屏自动隐藏） */}
          <Link to="/chat/agent" style={{ textDecoration: 'none' }}>
            <AgentStatus userId={user?.id} />
          </Link>
          <Link to="/chat/user" style={{
            fontSize: 13, color: 'var(--accent)', cursor: 'pointer', textDecoration: 'none',
            whiteSpace: 'nowrap', display: 'flex', alignItems: 'center', gap: 6,
            borderBottom: location.pathname === '/chat/user' ? '1px solid var(--accent)' : '1px solid transparent',
          }}>
            {user?.avatar ? (
              <img src={user.avatar} alt="" style={{
                width: 22, height: 22, borderRadius: '50%', objectFit: 'cover',
                border: '1px solid var(--border)',
              }} />
            ) : (
              /* R2 自动分配账号（2026-11-15 收尾）：无头像用户显示默认首字圆
                 （accent 底白字，与个人页 72px 同口径）——移动端此前什么都不显示 */
              <span style={{
                width: 22, height: 22, borderRadius: '50%', background: 'var(--accent)',
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                color: '#fff', fontSize: 12, fontWeight: 700, flexShrink: 0,
              }}>{(user?.display_name || user?.username || 'U')[0].toUpperCase()}</span>
            )}
            {/* 移动端只留头像（2026-11-08 顶栏压缩） */}
            {!isMobile && (user?.display_name || user?.username)}
          </Link>
          <Link to="/chat/settings" style={{
            fontSize: 13, color: location.pathname === '/chat/settings' ? 'var(--text-primary)' : 'var(--text-secondary)',
            cursor: 'pointer', textDecoration: 'none', whiteSpace: 'nowrap',
            fontWeight: location.pathname === '/chat/settings' ? 600 : 400,
          }}>设置</Link>
        </div>
      </header>
      )}
      <main style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        <ErrorBoundary>
          <Suspense fallback={<PageLoading />}>
          <Routes>
            <Route path="/" element={<ChatPage key={resetKey} user={user} />} />
            <Route path="/user" element={<UserPage user={user} onLogout={logout} />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/agent" element={<AgentPage userId={user?.id} />} />
            <Route path="/billing" element={<BillingPage />} />
            <Route path="/agent/analysis" element={<AgentAnalysisPage />} />
            <Route path="/agent/automation" element={<AgentAutomationPage />} />
            <Route path="/agent/knowledge" element={<AgentKnowledgePage />} />
            <Route path="/agent/rfm" element={<RFMDashboard />} />
            <Route path="/agent/dashboard/:sessionId" element={<AnalysisDashboard />} />
            <Route path="/agent/board/:key" element={<DashboardBoardPage />} />
            <Route path="/agent/medical" element={<MedicalPage />} />
            <Route path="/agent/records" element={<CollectionRecordsPage />} />
            {/* T26（2026-11-23）：工作台文件浏览器——独立路由（ChatPage resolvePanel 已同步注册浮窗形态） */}
            <Route path="/agent/workspace" element={<WorkspacePage />} />
            <Route path="/planet" element={isAdmin ? <PlanetPage /> : <Navigate to="/chat" replace />} />
            <Route path="/plan" element={<PlanPage />} />
            <Route path="/admin/*" element={
              <AdminRoute><AdminPage isAdmin={isAdmin} /></AdminRoute>
            } />
            <Route path="*" element={<NotFoundPage backTo="/chat" backText="返回对话" />} />
          </Routes>
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  )
}

/* 预取常用页面代码：页面加载完成后空闲时间提前下载，切换页面时秒开 */
function AppInner() {
  const { token, isAdmin } = useAuth()
  // 路由级访问埋点：location 变化上报（登录后页面全覆盖，用户维度分析数据源）
  const location = useLocation()
  useEffect(() => {
    trackVisit(location.pathname)
  }, [location.pathname])
  useEffect(() => {
    const timer = setTimeout(() => {
      if (token) {
        // 登录用户：预取聊天/个人/设置（admin 再预取后台）
        import('./components/ChatPage')
        import('./components/UserPage')
        import('./components/SettingsPage')
        import('./pages/PlanetPage')
        import('./pages/PlanPage')
        if (isAdmin) import('./components/AdminPage')
      } else {
        // 访客：预取关于我与登录页（首页已加载）
        import('./components/AboutPage')
        import('./components/LoginPage')
      }
    }, 1500)
    return () => clearTimeout(timer)
  }, [token, isAdmin])
  // P1-6：首次用户交互预热 Audio（播放静音解锁 autoplay）——自动朗读在
  // 非用户手势下触发，未解锁时 Audio.play 被 Chrome 拒绝导致「只读一小段」
  useEffect(() => {
    const unlock = () => {
      try {
        const a = new Audio()
        a.muted = true
        a.play().then(() => { a.pause() }).catch(() => { /* 忽略 */ })
      } catch { /* 忽略 */ }
      window.removeEventListener('pointerdown', unlock)
    }
    window.addEventListener('pointerdown', unlock)
    return () => window.removeEventListener('pointerdown', unlock)
  }, [])

  return (
    <Suspense fallback={<PageLoading />}>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/about" element={<AboutPage />} />
        <Route path="/api-docs" element={<ApiDocsPage />} />
        {/* C11 协议公开页（免登录；文本单一事实源 = docs/agreements/*.md） */}
        <Route path="/terms" element={<AgreementPage name="terms" />} />
        <Route path="/privacy" element={<AgreementPage name="privacy" />} />
        <Route path="/rules" element={<AgreementPage name="rules" />} />
        {/* SEO 预渲染的 /docs 静态页：浏览器访问时重定向到 SPA 文档页
            （静态快照仅供爬虫，避免挂载后被 NotFound 替换） */}
        <Route path="/docs" element={<Navigate to="/api-docs" replace />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/chat/*" element={<ProtectedRoute><AppLayout /></ProtectedRoute>} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <ThemeProvider>
        <AuthProvider>
          <AppInner />
        </AuthProvider>
      </ThemeProvider>
    </BrowserRouter>
  )
}
