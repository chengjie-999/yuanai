import { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { trackVisit } from '../api'
import NeuralBackground from './NeuralBackground'
import { SUB_AGENTS } from '../config/agents'
import { ICP_BEIAN_NUMBER, POLICE_BEIAN_NUMBER, ICP_BEIAN_URL, POLICE_BEIAN_URL } from '../config/site'
import { usePageMeta } from '../hooks/usePageMeta'
import Mascot from './Mascot'
import LandingHeader from './LandingHeader'
import { ArrowDownIcon } from './icons'

/* ============================================================
   小元AI 官网首页 — 公开页面（免登录）
   区块：Header / Hero / 多智能体能力 / 特性展示 / CTA / Footer
   零外部依赖：内联样式 + CSS 变量 + 内联 SVG 图标
   ============================================================ */

/* 特性卡静态内容（图标为 lucide 风格 stroke 路径） */
const FEATURES = [
  {
    icon: 'M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5',
    title: '对话即执行',
    desc: '对话为统一入口：分析/采集/医学脚本工具一次调用直出结果，无需层层委派。',
  },
  {
    icon: 'M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11',
    title: '计划闭环',
    desc: '手机定计划、电脑执行：拆解成步骤队列，本机 Agent 自动跑完并回报结果。',
  },
  {
    icon: 'M18 20V10M12 20V4M6 20v-6',
    title: '数据分析与可视化',
    desc: '数据集管理、统计分析、图表生成，结果直达交互式 3D 分析大屏。',
  },
  {
    icon: 'M21 12a9 9 0 1 1-9-9M12 2v6m0 0l-2-2m2 2l2-2',
    title: '网页数据采集',
    desc: '网页爬取、数据抓取、内容提取，采集结果自动沉淀为可用数据集。',
  },
  {
    icon: 'M4 4h16v16H4zM9 9h6v6H9zM9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2',
    title: '自动化任务执行',
    desc: '浏览器控制、题目审核、截图监控，重复性工作交给 Agent 自动完成。',
  },
  {
    icon: 'M10 2v7.5L4.5 18a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14 9.5V2M8.5 2h7M7 16h10',
    title: '生命科学分析',
    desc: '基因表达分布分析、火山图、PubMed 文献检索、药物可行性评估。',
  },
  {
    icon: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z',
    title: '知识库检索',
    desc: '向量知识库秒级语义检索，让 Agent 基于你的文档给出有据可依的回答。',
  },
  {
    icon: 'M4 17l6-6-6-6M12 19h8',
    title: 'Claude Code 桥接',
    desc: '云端对话直连本机 Claude Code，代码编写、终端命令、Git 操作一步到位。',
  },
]

/* 功能入口 — 指向已实现的独立功能页（登录后直达）或下载直链 */
const ENTRIES: { icon: string; title: string; desc: string; to?: string; href?: string }[] = [
  {
    icon: 'M18 20V10M12 20V4M6 20v-6',
    title: '数据分析工作台',
    desc: '数据集上传、一键统计分析、图表生成',
    to: '/chat/agent/analysis',
  },
  {
    icon: 'M21.21 15.89A10 10 0 1 1 8 2.83M22 12A10 10 0 0 0 12 2v10z',
    title: 'RFM 客户分群大屏',
    desc: '交互式 3D 客户价值分群散点',
    to: '/chat/agent/rfm',
  },
  {
    icon: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z',
    title: '知识库检索',
    desc: '文档知识库语义检索与查询',
    to: '/chat/agent/knowledge',
  },
  {
    icon: 'M10 2v7.5L4.5 18a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14 9.5V2M8.5 2h7M7 16h10',
    title: '生命科学工作台',
    desc: 'PubMed 文献检索 · 物种导航 · 药物可行性',
    to: '/chat/agent/medical',
  },
  {
    icon: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    title: '元素周期表',
    desc: '118 元素交互探索 · 性质热力图 · 趋势曲线',
    to: '/chat/agent/elements',
  },
  {
    icon: 'M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10ZM2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12',
    title: '生态模拟',
    desc: '狼羊草空间模拟 · 捕食者-猎物方程 · 数据集落库',
    to: '/chat/agent/eco',
  },
  {
    icon: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M16 13H8M16 17H8M10 9H8',
    title: '采集记录',
    desc: '网页采集结果保存记录与内容预览',
    to: '/chat/agent/records',
  },
  {
    icon: 'M3 4h18v12H3zM3 20h18M7 8h.01M7 12h.01M7 16h.01',
    title: 'Agent 运行状态',
    desc: '本机 Agent 在线状态与模型配置',
    to: '/chat/agent',
  },
  {
    icon: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
    title: '定制服务',
    desc: '内容审核 · 数据分析 · 生物信息 · 量化——专业交付，微信详谈',
    to: '/chat/billing',
  },
  {
    icon: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
    title: '下载本机 Agent',
    desc: 'Windows 安装包 · 双击即用 · 托盘常驻',
    href: '/downloads/yuanai-agent.exe',
  },
]

export default function LandingPage() {
  const { isAdmin, token, loading } = useAuth()
  const navigate = useNavigate()
  const [visible, setVisible] = useState(false)
  // SEO（2026-10-26）：首页专属 title / description / og / canonical
  usePageMeta({
    title: '小元AI — 云边协同 · 多智能体协作平台',
    description: '小元AI 是多智能体 AI 助手平台：数据分析、网页数据采集、浏览器自动化、知识库检索、计划任务执行一站式完成；手机定计划、电脑执行，本机 Agent 云端联动。',
    ogUrl: 'https://cjyuanai.cn/',
    canonical: 'https://cjyuanai.cn/',
  })

  // 手机端直达聊天（产品决策）：移动 UA/窄屏不看首页——已登录落 /chat（主对话），
  // 未登录去 /login；桌面端保留官网首页。auth 加载完成前不判定。
  useEffect(() => {
    const isMobile = window.innerWidth <= 768
      || /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)
    if (isMobile && !loading) {
      navigate(token ? '/chat' : '/login', { replace: true })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading])

  // 入场淡入动画（同 LoginPage 惯例）
  useEffect(() => {
    requestAnimationFrame(() => setVisible(true))
    trackVisit(window.location.pathname)  // 访问埋点
  }, [])

  return (
    <div className={`landing-page ${visible ? 'visible' : ''}`}>
      {/* ============ Header（sticky，共享组件） ============ */}
      <LandingHeader />

      {/* ============ Hero 区 ============ */}
      <section className="landing-hero">
        <div className="landing-orb orb-1" />
        <div className="landing-orb orb-2" />
        <div className="landing-orb orb-3" />
        {/* 2026-11-22 高级感升级：mesh 光斑 + 星尘粒子（纯 CSS，营销页豁免区） */}
        <div className="landing-orb orb-4" />
        <div className="landing-dust" aria-hidden="true">
          {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
            <span key={i} className="dust-dot" style={{
              left: `${8 + i * 12}%`, bottom: `${6 + ((i * 7) % 34)}%`,
              animationDelay: `${-i * 2.1}s`, animationDuration: `${7 + (i % 4) * 2}s`,
            }} />
          ))}
        </div>
        <div className="landing-neural"><NeuralBackground /></div>
        <div className="landing-hero-content">
          <div className="landing-hero-mascot">
            <Mascot size={128} />
          </div>
          <h1 className="landing-hero-title">小元AI</h1>
          <p className="landing-hero-desc">云边协同 · 对话即执行</p>
          <span className="landing-hero-badge">
            <span className="landing-hero-badge-dot" /> AI 智能体平台 · 云边协同
          </span>
          <div className="landing-hero-actions">
            <Link to="/chat" className="landing-cta landing-cta-primary">进入对话</Link>
            <a href="#agents" className="landing-cta landing-cta-ghost" style={{ gap: 8 }}>了解能力 <ArrowDownIcon size={15} /></a>
          </div>
        </div>
      </section>

      {/* ============ 统计条 ============ */}
      <section className="landing-stats">
        {[
          { num: '80+', label: '内置工具' },
          { num: '9', label: '分析脚本一问直调' },
          { num: '3', label: '多智能体协作' },
          { num: '24/7', label: '本机 Agent 待命执行' },
        ].map((s) => (
          <div key={s.label} className="landing-stat">
            <span className="landing-stat-num">{s.num}</span>
            <span className="landing-stat-label">{s.label}</span>
          </div>
        ))}
      </section>

      {/* ============ 能力矩阵 ============ */}
      <section className="landing-section" id="agents">
        <h2 className="landing-section-title">一支 Agent 团队，一个对话入口</h2>
        <p className="landing-section-desc">
          统筹内置数据分析、数据采集、生命科学脚本工具，一问即调；复杂自动化任务才交给自主 Agent —— 少一层委派，少一层出错
        </p>
        <div className="landing-agent-grid">
          {SUB_AGENTS.map((agent, i) => (
            <div key={agent.key} className="landing-agent-card"
              style={{ animationDelay: `${i * 0.08}s`, ['--agent-glow' as any]: `${agent.color}22` }}>
              <span className="landing-agent-dot" style={{ background: agent.color }} />
              <h3 style={{ fontSize: 15, fontWeight: 700, margin: '0 0 6px', color: 'var(--text-primary)' }}>
                {agent.label}
              </h3>
              <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: 0, lineHeight: 1.6 }}>
                {agent.desc}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* ============ 特性展示 ============ */}
      <section className="landing-section" id="features">
        <h2 className="landing-section-title">核心能力</h2>
        <p className="landing-section-desc">从对话到执行，覆盖数据分析、数据采集与自动化全链路</p>
        <div className="landing-feature-grid">
          {FEATURES.map((feat, i) => (
            <div key={feat.title} className="landing-feature-card" style={{ animationDelay: `${i * 0.06}s` }}>
              <span className="landing-feature-icon">
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d={feat.icon}/>
                </svg>
              </span>
              <h3 style={{ fontSize: 15, fontWeight: 700, margin: '0 0 6px', color: 'var(--text-primary)' }}>
                {feat.title}
              </h3>
              <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: 0, lineHeight: 1.6 }}>
                {feat.desc}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* ============ 功能入口（登录后直达各功能面板） ============ */}
      <section className="landing-section" id="apps">
        <h2 className="landing-section-title">功能入口</h2>
        <p className="landing-section-desc">登录后直达各功能面板 —— 分析大屏、知识库、自动化等</p>
        <div className="landing-entry-grid">
          {ENTRIES.map((entry, i) => {
            const inner = (
              <>
                <span className="landing-feature-icon">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d={entry.icon}/>
                  </svg>
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <h3 style={{ fontSize: 15, fontWeight: 700, margin: '0 0 4px', color: 'var(--text-primary)' }}>
                    {entry.title}
                  </h3>
                  <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: 0, lineHeight: 1.5 }}>
                    {entry.desc}
                  </p>
                </div>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="landing-entry-arrow">
                  <path d="M5 12h14M12 5l7 7-7 7"/>
                </svg>
              </>
            )
            /* 站内页面用 Link；下载等外链用 <a> */
            return entry.href ? (
              <a key={entry.title} href={entry.href} className="landing-entry-card" style={{ animationDelay: `${i * 0.06}s` }}>
                {inner}
              </a>
            ) : (
              <Link key={entry.title} to={entry.to!} className="landing-entry-card" style={{ animationDelay: `${i * 0.06}s` }}>
                {inner}
              </Link>
            )
          })}
        </div>
      </section>

      {/* ============ CTA 区 ============ */}
      <section className="landing-section landing-cta-band-wrap">
        <div className="landing-cta-band">
          <h2 style={{ fontSize: 24, fontWeight: 800, margin: '0 0 10px', color: '#fff' }}>
            手机定计划，电脑执行
          </h2>
          <p style={{ fontSize: 14, opacity: 0.85, margin: '0 0 24px', color: '#fff' }}>
            一个对话入口：分析、采集、医学脚本一问直调，复杂任务拆成计划自动跑完
          </p>
          <Link to="/chat" className="landing-cta landing-cta-light">立即开始</Link>
        </div>
      </section>

      {/* ============ Footer ============ */}
      <footer className="landing-footer">
        {/* 品牌回链（2026-11-29 与分享页模板统一：品牌文字点回项目首页） */}
        <Link to="/" style={{ fontWeight: 700, color: 'var(--text-primary)', textDecoration: 'none' }}>小元AI</Link>
        <span style={{ color: 'var(--text-secondary)' }}>云边协同 · 对话即执行</span>
        <Link to="/about" style={{ fontSize: 12, color: 'var(--text-muted)', textDecoration: 'none' }}>关于我们</Link>
        <Link to="/api-docs" style={{ fontSize: 12, color: 'var(--text-muted)', textDecoration: 'none' }}>API 文档</Link>
        {/* ICP 备案号展示（管局明文要求：页面底部中央 + 链接工信部备案系统；
            公安备案号完成后同排展示，链接公安备案平台） */}
        {ICP_BEIAN_NUMBER && (
          <a href={ICP_BEIAN_URL} target="_blank" rel="noreferrer"
            style={{ fontSize: 12, color: 'var(--text-muted)', textDecoration: 'none' }}>
            {ICP_BEIAN_NUMBER}
          </a>
        )}
        {POLICE_BEIAN_NUMBER && (
          <a href={POLICE_BEIAN_URL} target="_blank" rel="noreferrer"
            style={{ fontSize: 12, color: 'var(--text-muted)', textDecoration: 'none' }}>
            {POLICE_BEIAN_NUMBER}
          </a>
        )}
        <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>© 2026 小元AI</span>
        {isAdmin && (
          <Link to="/chat/admin" style={{ fontSize: 12, color: 'var(--text-muted)', textDecoration: 'none' }}>
            管理后台
          </Link>
        )}
      </footer>

      <style>{`
        /* ============================
           官网首页 — 全局样式
           ============================ */
        /* 锚点平滑滚动（Hero「了解能力 ↓」跳转） */
        html { scroll-behavior: smooth; }

        .landing-page {
          min-height: 100dvh;
          display: flex;
          flex-direction: column;
          background: var(--bg-primary);
          opacity: 0;
          transition: opacity 0.5s ease;
        }
        .landing-page.visible { opacity: 1; }

        /* ============================
           Hero 区
           ============================ */
        .landing-hero {
          position: relative;
          background: linear-gradient(180deg, #e8f2ff 0%, #f8fafc 72%);
          border-bottom: 1px solid var(--border-light);
          overflow: hidden;
          padding: 72px 24px 88px;
        }
        [data-theme="dark"] .landing-hero {
          background:
            radial-gradient(ellipse 80% 60% at 70% -10%, rgba(255,255,255,0.05) 0%, transparent 60%),
            radial-gradient(ellipse 60% 50% at 10% 110%, var(--accent-glow) 0%, transparent 60%),
            linear-gradient(135deg, #10263e 0%, #0a1628 45%, #0f1a2e 100%);
          border-bottom: none;
        }
        /* 神经元网络背景（Canvas，覆盖整块 Hero，网格纹理已由神经元取代） */
        .landing-neural {
          position: absolute; inset: 0; z-index: 0;
          pointer-events: none;
        }

        /* 装饰光晕（复用登录页 orb 思路） */
        .landing-orb {
          position: absolute;
          border-radius: 50%;
          filter: blur(80px);
          opacity: 0.45;
          animation: orb-float 12s ease-in-out infinite;
        }
        .orb-1 {
          width: 380px; height: 380px;
          background: rgba(147,197,253,0.55);
          top: -110px; right: -80px;
          animation-delay: 0s;
        }
        .orb-2 {
          width: 280px; height: 280px;
          background: rgba(165,180,252,0.5);
          bottom: -90px; left: -60px;
          animation-delay: -4s;
        }
        .orb-3 {
          width: 200px; height: 200px;
          background: rgba(125,211,252,0.45);
          top: 60%; right: 16%;
          animation-delay: -8s;
        }
        /* mesh 光斑：双色径向渐变（2026 营销页 mesh gradient 方向） */
        .orb-4 {
          width: 520px; height: 520px;
          background: radial-gradient(circle at 30% 30%, rgba(129,140,248,0.30) 0%, rgba(56,189,248,0.18) 45%, transparent 70%);
          top: -160px; left: 24%;
          animation-delay: -6s;
          filter: blur(60px);
          opacity: 0.6;
        }
        [data-theme="dark"] .landing-orb { opacity: 0.18; }
        [data-theme="dark"] .orb-1 { background: rgba(96,165,250,0.4); }
        [data-theme="dark"] .orb-2 { background: rgba(59,130,246,0.35); }
        [data-theme="dark"] .orb-3 { background: rgba(129,140,248,0.3); }
        [data-theme="dark"] .orb-4 {
          background: radial-gradient(circle at 30% 30%, rgba(129,140,248,0.22) 0%, rgba(56,189,248,0.10) 45%, transparent 70%);
          opacity: 0.5;
        }
        @keyframes orb-float {
          0%, 100% { transform: translate(0, 0) scale(1); }
          33%  { transform: translate(30px, -20px) scale(1.05); }
          66%  { transform: translate(-20px, 15px) scale(0.95); }
        }
        /* 星尘粒子：缓慢上升 + 明暗呼吸（高级感点缀） */
        .landing-dust {
          position: absolute;
          inset: 0;
          z-index: 0;
          pointer-events: none;
        }
        .dust-dot {
          position: absolute;
          width: 3px; height: 3px;
          border-radius: 50%;
          background: var(--accent);
          opacity: 0.5;
          animation: dust-rise linear infinite;
        }
        [data-theme="dark"] .dust-dot {
          background: #93c5fd;
          opacity: 0.6;
        }
        @keyframes dust-rise {
          0%   { transform: translateY(0) scale(1); opacity: 0; }
          12%  { opacity: 0.55; }
          88%  { opacity: 0.35; }
          100% { transform: translateY(-120px) scale(0.4); opacity: 0; }
        }

        .landing-hero-content {
          position: relative;
          z-index: 1;
          max-width: 960px;
          margin: 0 auto;
          text-align: center;
          color: var(--text-primary);
        }
        [data-theme="dark"] .landing-hero-content { color: #fff; }
        /* 吉祥物：Hero 主视觉——光晕底座 + 缓慢悬浮 */
        .landing-hero-mascot {
          position: relative;
          display: inline-block;
          margin-bottom: 26px;
          animation: logo-in 0.6s cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        .landing-hero-mascot::before {
          content: '';
          position: absolute;
          inset: -30px;
          border-radius: 50%;
          background: radial-gradient(circle, var(--accent-soft) 0%, transparent 68%);
          z-index: -1;
        }
        .landing-hero-mascot svg {
          animation: float 5s ease-in-out infinite;
        }
        @keyframes logo-in {
          from { opacity: 0; transform: scale(0.8); }
          to   { opacity: 1; transform: scale(1); }
        }
        .landing-hero-badge {
          display: inline-flex;
          align-items: center;
          gap: 8px;
          padding: 6px 16px;
          border-radius: 999px;
          border: 1px solid var(--border-light);
          background: rgba(255,255,255,0.75);
          backdrop-filter: blur(8px);
          font-size: 12px;
          letter-spacing: 1px;
          color: var(--text-secondary);
          margin-bottom: 30px;
          animation: fade-up 0.6s 0.25s cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        .landing-hero-badge-dot {
          width: 6px; height: 6px; border-radius: 50%;
          background: var(--accent);
          box-shadow: 0 0 8px var(--accent-glow);
          animation: badge-pulse 2.4s ease-in-out infinite;
        }
        [data-theme="dark"] .landing-hero-badge {
          border-color: rgba(255,255,255,0.25);
          background: rgba(255,255,255,0.10);
          color: rgba(255,255,255,0.92);
        }
        [data-theme="dark"] .landing-hero-badge-dot {
          background: #4fc3f7;
          box-shadow: 0 0 8px #4fc3f7;
        }
        @keyframes badge-pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.45; }
        }
        .landing-hero-title {
          font-size: 46px;
          font-weight: 800;
          margin: 0 0 12px;
          letter-spacing: 2px;
          background: linear-gradient(120deg, #1e40af 10%, #2563eb 50%, #0ea5e9 95%);
          background-size: 200% 100%;
          -webkit-background-clip: text;
          background-clip: text;
          -webkit-text-fill-color: transparent;
          animation: fade-up 0.6s 0.1s cubic-bezier(0.16, 1, 0.3, 1) both,
                     title-flow 8s ease-in-out infinite;
        }
        /* 标题流动光：渐变缓慢位移（2026-11-22 高级感升级） */
        @keyframes title-flow {
          0%, 100% { background-position: 0% 50%; }
          50% { background-position: 100% 50%; }
        }
        [data-theme="dark"] .landing-hero-title {
          background: none;
          color: #fff;
          -webkit-text-fill-color: #fff;
          text-shadow: 0 0 32px rgba(96,165,250,0.5);
        }
        .landing-hero-desc {
          font-size: 17px;
          color: var(--text-secondary);
          margin: 0 0 18px;
          letter-spacing: 3px;
          animation: fade-up 0.6s 0.2s cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        [data-theme="dark"] .landing-hero-desc { color: #fff; opacity: 0.92; }
        @keyframes fade-up {
          from { opacity: 0; transform: translateY(12px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        .landing-hero-actions {
          display: flex;
          justify-content: center;
          gap: 14px;
          animation: fade-up 0.6s 0.4s cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        .landing-cta {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          height: 46px;
          padding: 0 34px;
          border-radius: 23px;
          font-size: 15px;
          font-weight: 700;
          text-decoration: none;
          transition: all 0.15s;
        }
        .landing-cta-primary {
          background: var(--accent-gradient);
          color: #fff;
          box-shadow: 0 6px 20px var(--accent-glow);
        }
        .landing-cta-primary:hover {
          transform: translateY(-2px);
          box-shadow: 0 10px 28px var(--accent-glow);
          filter: brightness(1.05);
        }
        .landing-cta-ghost {
          border: 1px solid var(--border);
          color: var(--text-primary);
          background: rgba(255,255,255,0.7);
          backdrop-filter: blur(8px);
        }
        .landing-cta-ghost:hover {
          background: rgba(255,255,255,0.95);
          border-color: var(--accent);
        }
        [data-theme="dark"] .landing-cta-primary {
          background: linear-gradient(135deg, #ffffff 0%, #dbeafe 100%);
          color: #0d47a1;
          box-shadow: 0 4px 24px rgba(0,0,0,0.22), 0 0 0 1px rgba(255,255,255,0.35) inset;
        }
        [data-theme="dark"] .landing-cta-primary:hover {
          box-shadow: 0 10px 32px rgba(0,0,0,0.28), 0 0 0 1px rgba(255,255,255,0.5) inset;
          filter: none;
        }
        [data-theme="dark"] .landing-cta-ghost {
          border: 1px solid rgba(255,255,255,0.45);
          color: #fff;
          background: rgba(255,255,255,0.06);
        }
        [data-theme="dark"] .landing-cta-ghost:hover {
          background: rgba(255,255,255,0.16);
          border-color: rgba(255,255,255,0.7);
        }

        /* ============================
           通用 Section
           ============================ */
        .landing-section {
          max-width: 960px;
          margin: 0 auto;
          padding: 72px 24px 0;
          width: 100%;
          box-sizing: border-box;
        }
        .landing-section-title {
          font-size: 26px;
          font-weight: 800;
          margin: 0 0 10px;
          color: var(--text-primary);
          text-align: center;
          position: relative;
          padding-bottom: 16px;
        }
        /* 标题下渐变装饰线 */
        .landing-section-title::after {
          content: '';
          position: absolute;
          left: 50%; bottom: 0;
          transform: translateX(-50%);
          width: 44px; height: 3px;
          border-radius: 2px;
          background: var(--accent-gradient);
        }
        .landing-section-desc {
          font-size: 14px;
          color: var(--text-secondary);
          margin: 0 auto 40px;
          text-align: center;
          max-width: 520px;
          line-height: 1.7;
        }

        /* ============================
           统计条
           ============================ */
        .landing-stats {
          display: flex;
          justify-content: center;
          gap: 48px;
          flex-wrap: wrap;
          max-width: 960px;
          margin: 0 auto;
          padding: 44px 24px 0;
        }
        .landing-stat {
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 4px;
        }
        .landing-stat-num {
          font-size: 26px;
          font-weight: 800;
          background: var(--accent-gradient);
          -webkit-background-clip: text;
          background-clip: text;
          -webkit-text-fill-color: transparent;
        }
        .landing-stat-label {
          font-size: 12px;
          color: var(--text-muted);
          letter-spacing: 0.5px;
        }

        /* ============================
           多智能体卡片网格
           ============================ */
        .landing-agent-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
          gap: 16px;
        }
        .landing-agent-card {
          position: relative;
          padding: 20px 20px 20px 24px;
          border-radius: 14px;
          border: 1px solid var(--border-light);
          background: #ffffff;
          box-shadow: 0 1px 3px var(--shadow-sm);
          transition: transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.18s, border-color 0.18s;
          animation: fade-up 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
          overflow: hidden;
        }
        /* 暗色：玻璃拟态（亮色下背景近纯色，白卡+浅描边分离更清晰） */
        [data-theme="dark"] .landing-agent-card {
          background: var(--bg-secondary);
          border-color: var(--border);
          box-shadow: none;
          backdrop-filter: blur(6px);
        }
        /* 悬浮光晕：左上角柔光跟随 hover */
        .landing-agent-card::before {
          content: '';
          position: absolute;
          inset: -1px;
          border-radius: 14px;
          background: radial-gradient(220px circle at 20% 0%, var(--agent-glow, rgba(66,133,244,0.10)) 0%, transparent 70%);
          opacity: 0;
          transition: opacity 0.25s;
          pointer-events: none;
        }
        .landing-agent-card:hover::before { opacity: 1; }
        .landing-agent-card:hover {
          transform: translateY(-4px);
          box-shadow: 0 10px 32px rgba(0,0,0,0.10);
          border-color: var(--accent);
        }
        [data-theme="dark"] .landing-agent-card:hover {
          box-shadow: 0 10px 32px rgba(0,0,0,0.45);
        }
        .landing-agent-dot {
          position: absolute;
          left: 0; top: 0; bottom: 0;
          width: 4px;
          border-radius: 0 2px 2px 0;
        }

        /* ============================
           特性卡片网格
           ============================ */
        .landing-feature-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
          gap: 16px;
        }
        .landing-feature-card {
          position: relative;
          padding: 24px;
          border-radius: 14px;
          border: 1px solid var(--border-light);
          background: #ffffff;
          box-shadow: 0 1px 3px var(--shadow-sm);
          transition: transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.18s, border-color 0.18s;
          animation: fade-up 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
          overflow: hidden;
        }
        [data-theme="dark"] .landing-feature-card {
          background: var(--bg-secondary);
          border-color: var(--border);
          box-shadow: none;
          backdrop-filter: blur(6px);
        }
        .landing-feature-card::before {
          content: '';
          position: absolute;
          inset: -1px;
          border-radius: 14px;
          background: radial-gradient(240px circle at 15% 0%, rgba(66,133,244,0.08) 0%, transparent 70%);
          opacity: 0;
          transition: opacity 0.25s;
          pointer-events: none;
        }
        .landing-feature-card:hover::before { opacity: 1; }
        .landing-feature-card:hover {
          transform: translateY(-4px);
          box-shadow: 0 10px 32px rgba(0,0,0,0.10);
          border-color: var(--accent);
        }
        [data-theme="dark"] .landing-feature-card:hover {
          box-shadow: 0 10px 32px rgba(0,0,0,0.45);
        }
        .landing-feature-icon {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 44px; height: 44px;
          border-radius: 12px;
          background: linear-gradient(135deg, var(--accent-soft), rgba(125,211,252,0.16));
          color: var(--accent);
          margin-bottom: 14px;
          flex-shrink: 0;
          box-shadow: 0 2px 8px rgba(0,0,0,0.06);
        }

        /* ============================
           功能入口卡片
           ============================ */
        .landing-entry-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
          gap: 14px;
        }
        .landing-entry-card {
          display: flex;
          align-items: center;
          gap: 14px;
          padding: 18px 20px;
          border-radius: 14px;
          border: 1px solid var(--border-light);
          background: #ffffff;
          box-shadow: 0 1px 3px var(--shadow-sm);
          text-decoration: none;
          transition: transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.18s, border-color 0.18s;
          animation: fade-up 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        [data-theme="dark"] .landing-entry-card {
          background: var(--bg-secondary);
          border-color: var(--border);
          box-shadow: none;
          backdrop-filter: blur(6px);
        }
        .landing-entry-card .landing-feature-icon { margin-bottom: 0; }
        .landing-entry-card:hover {
          transform: translateY(-4px);
          border-color: var(--accent);
          box-shadow: 0 10px 32px rgba(0,0,0,0.10);
        }
        [data-theme="dark"] .landing-entry-card:hover {
          box-shadow: 0 10px 32px rgba(0,0,0,0.45);
        }
        .landing-entry-arrow {
          color: var(--text-muted);
          flex-shrink: 0;
          transition: transform 0.15s, color 0.15s;
        }
        .landing-entry-card:hover .landing-entry-arrow {
          transform: translateX(3px);
          color: var(--accent);
        }

        /* ============================
           CTA 带
           ============================ */
        .landing-cta-band-wrap { padding-bottom: 72px; }
        .landing-cta-band {
          position: relative;
          background:
            radial-gradient(ellipse 70% 90% at 80% 10%, rgba(255,255,255,0.14) 0%, transparent 60%),
            var(--accent-gradient);
          border-radius: 22px;
          padding: 52px 32px;
          text-align: center;
          overflow: hidden;
        }
        .landing-cta-band::after {
          content: '';
          position: absolute; inset: 0;
          background-image:
            linear-gradient(rgba(255,255,255,0.05) 1px, transparent 1px),
            linear-gradient(90deg, rgba(255,255,255,0.05) 1px, transparent 1px);
          background-size: 36px 36px;
          mask-image: radial-gradient(ellipse 80% 90% at 50% 0%, #000 20%, transparent 70%);
          pointer-events: none;
        }
        [data-theme="dark"] .landing-cta-band {
          background:
            radial-gradient(ellipse 70% 90% at 80% 10%, rgba(255,255,255,0.05) 0%, transparent 60%),
            linear-gradient(135deg, #10263e 0%, #0a1628 55%, #0f1a2e 100%);
        }
        .landing-cta-light {
          background: linear-gradient(135deg, #ffffff 0%, #dbeafe 100%);
          color: #0d47a1;
          box-shadow: 0 4px 24px rgba(0,0,0,0.25);
        }
        .landing-cta-light:hover {
          transform: translateY(-2px);
          box-shadow: 0 10px 32px rgba(0,0,0,0.32);
        }

        /* ============================
           Footer
           ============================ */
        .landing-footer {
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 16px;
          flex-wrap: wrap;
          padding: 28px 24px 36px;
          border-top: 1px solid var(--border);
          font-size: 13px;
        }

        /* ============================
           响应式
           ============================ */
        /* 平板：缩小 Hero 标题 */
        @media (max-width: 1024px) {
          .landing-hero { padding: 64px 24px 72px; }
          .landing-hero-title { font-size: 36px; }
        }

        /* 手机：卡片单列、Hero 收缩 */
        @media (max-width: 800px) {
          .landing-hero { padding: 48px 16px 56px; }
          .landing-hero-title { font-size: 30px; }
          .landing-hero-desc { font-size: 14px; letter-spacing: 2px; }
          .landing-hero-actions { flex-direction: column; align-items: center; }
          .landing-cta { width: min(100%, 280px); }  /* 全宽按钮，方便拇指点按 */
          /* 光晕降模糊半径与透明度，减轻移动端 GPU 负担 */
          .landing-orb { filter: blur(60px); opacity: 0.35; }
          [data-theme="dark"] .landing-orb { opacity: 0.22; }
          .landing-section { padding: 48px 16px 0; }
          .landing-section-title { font-size: 22px; }
          .landing-agent-grid,
          .landing-feature-grid,
          .landing-entry-grid { grid-template-columns: 1fr; }
          .landing-cta-band-wrap { padding-bottom: 48px; }
          .landing-cta-band { padding: 36px 20px; }
          .landing-footer { gap: 10px; }
        }

        /* 小屏手机：进一步收缩 */
        @media (max-width: 480px) {
          .landing-hero { padding: 40px 12px 48px; }
          .landing-hero-title { font-size: 26px; }
          .landing-hero-mascot svg { width: 88px; height: 88px; }  /* 吉祥物缩小，小屏不挤压文案 */
          .landing-orb { filter: blur(50px); }
          .orb-3 { display: none; }  /* 隐藏第三个光晕，减渲染量 */
          .landing-section { padding: 40px 12px 0; }
          .landing-section-title { font-size: 20px; }
          .landing-cta-band { padding: 32px 16px; border-radius: 16px; }
        }
      `}</style>
    </div>
  )
}
