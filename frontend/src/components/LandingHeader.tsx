import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'

/* ============================================================
   公开页共享 Header — 官网首页 / 关于我页复用
   品牌 + 导航（首页/关于我们） + 主题切换 + 登录态按钮
   ============================================================ */

export default function LandingHeader() {
  const { token, loading } = useAuth()
  const location = useLocation()

  const navStyle = (path: string) => ({
    display: 'inline-flex', alignItems: 'center', height: 34, padding: '0 12px',
    borderRadius: 17, fontSize: 13, textDecoration: 'none',
    color: location.pathname === path ? 'var(--accent)' : 'var(--text-secondary)',
    background: location.pathname === path ? 'var(--accent-light)' : 'transparent',
    fontWeight: location.pathname === path ? 600 : 400,
    transition: 'all 0.15s',
  })

  return (
    <header className="landing-header">
      <Link to="/" className="landing-brand">
        <span style={{ fontSize: 18, fontWeight: 700, color: 'var(--text-primary)', letterSpacing: -0.3 }}>
          小元AI
        </span>
      </Link>
      <nav style={{ display: 'flex', gap: 4, marginLeft: 16 }}>
        {/* 窄屏隐藏「首页」导航 — 品牌点击已可回首页，节省空间防溢出 */}
        <Link to="/" className="landing-nav-home" style={navStyle('/')}>首页</Link>
        <Link to="/about" style={navStyle('/about')}>关于我们</Link>
        {/* API 文档（自建示例页，同标签打开；页内有 Swagger 入口） */}
        <Link to="/api-docs" className="landing-nav-docs"
          style={navStyle('/api-docs')}>API 文档</Link>
      </nav>
      <div style={{ flex: 1 }} />
      {/* 主题手动切换入口已移除（2026-11-25 用户拍板「仅 AI 自主调整」） */}
      {/* 登录态按钮：加载中渲染占位，有 token 显示"进入对话"，否则"登录" */}
      {loading ? (
        <span className="landing-auth-btn landing-auth-placeholder" />
      ) : token ? (
        <Link to="/chat" className="landing-auth-btn landing-auth-btn-primary">进入对话</Link>
      ) : (
        <Link to="/login" className="landing-auth-btn landing-auth-btn-ghost">登录</Link>
      )}

      <style>{`
        /* ============================
           公开页 Header — 共享样式
           ============================ */
        .landing-header {
          position: sticky;
          top: 0;
          z-index: 50;
          display: flex;
          align-items: center;
          gap: 12px;
          height: 56px;
          padding: 0 24px;
          background: var(--bg-primary);
          border-bottom: 1px solid var(--border);
        }
        .landing-brand {
          text-decoration: none;
          display: flex;
          align-items: center;
          gap: 8px;
          cursor: pointer;
          flex-shrink: 0;
        }

        /* 登录态按钮 */
        .landing-auth-btn {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          height: 34px;
          padding: 0 18px;
          border-radius: 17px;
          font-size: 13px;
          font-weight: 600;
          text-decoration: none;
          white-space: nowrap;
          transition: all 0.15s;
        }
        .landing-auth-btn-primary {
          background: var(--accent);
          color: #fff;
          box-shadow: 0 2px 8px rgba(25,118,210,0.25);
        }
        .landing-auth-btn-primary:hover {
          box-shadow: 0 4px 16px rgba(25,118,210,0.4);
          transform: translateY(-1px);
        }
        .landing-auth-btn-ghost {
          border: 1px solid var(--border);
          background: transparent;
          color: var(--text-primary);
        }
        .landing-auth-btn-ghost:hover {
          border-color: var(--accent);
          color: var(--accent);
        }
        /* 认证加载中的占位（避免布局抖动） */
        .landing-auth-placeholder {
          width: 74px;
          background: var(--border);
          opacity: 0.4;
          pointer-events: none;
        }
        [data-theme="dark"] .landing-auth-btn-primary {
          box-shadow: 0 2px 8px rgba(77,166,255,0.2);
        }
        [data-theme="dark"] .landing-auth-btn-primary:hover {
          box-shadow: 0 4px 16px rgba(77,166,255,0.35);
        }

        /* 手机：缩小 Header 内边距 */
        @media (max-width: 800px) {
          .landing-header { padding: 0 16px; }
        }

        /* 小屏手机：紧凑布局，防横向溢出 */
        @media (max-width: 480px) {
          .landing-header {
            gap: 8px;
            padding: 0 10px;
            height: 48px;
          }
          .landing-header nav { margin-left: 6px; }
          .landing-nav-home { display: none; }
          .landing-nav-docs { display: none; }  /* 小屏藏 API 文档链接（登录后工作台/页脚可找到） */
          .landing-brand span { font-size: 16px; }
          .landing-auth-btn {
            height: 30px;
            padding: 0 14px;
            font-size: 12px;
            border-radius: 15px;
          }
        }
      `}</style>
    </header>
  )
}
