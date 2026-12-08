/* T48 账号切换器（2026-12-08 用户立项「加个可切换账号的功能」）——
   顶栏头像下拉（Google/淘宝式业界基准）：当前账号进用户页、已存账号点击
   免密切换（首次登录后信任本机，与本机 token 存储同信任级）、添加账号、
   退出登录（=从本机移除该账号，再登录需密码）。切换=token/currentUser
   快照替换 + 整页刷新（状态零残留，SSE/会话/上下文全重置）。 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useIsMobile } from '../hooks/useIsMobile'
import { getSavedAccounts, switchAccount, type SavedAccount } from '../api'
import { UserAvatar } from './chat/Avatars'
import { ChevronDownIcon, UserPlusIcon, LogOutIcon } from './icons'

export default function AccountSwitcher() {
  const { user, logout } = useAuth()
  const isMobile = useIsMobile()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [accounts, setAccounts] = useState<SavedAccount[]>([])
  const boxRef = useRef<HTMLDivElement>(null)

  // 打开时重读列表（登录页刚存的新账号即时可见）；点外部/Esc 关闭
  useEffect(() => {
    if (!open) return
    setAccounts(getSavedAccounts())
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const others = accounts.filter((a) => a.username !== user?.username)
  const currentName = user?.display_name || user?.username

  const doSwitch = (username: string) => {
    if (switchAccount(username)) window.location.href = '/chat'
  }
  const doLogout = () => {
    // token 清空 → AppLayout 自动回登录页；退出=从本机移除该账号（AuthContext.logout 内已处理）
    logout()
  }

  const itemStyle: React.CSSProperties = {
    width: '100%', border: 'none', background: 'transparent', cursor: 'pointer',
    display: 'flex', alignItems: 'center', gap: 10, padding: '8px 10px',
    borderRadius: 8, fontSize: 13, color: 'var(--text-primary)', textAlign: 'left',
  }

  return (
    <div ref={boxRef} style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
      <button onClick={() => setOpen((o) => !o)} aria-label="账号" aria-expanded={open}
        style={{
          background: 'none', border: 'none', cursor: 'pointer', padding: 0,
          display: 'flex', alignItems: 'center', gap: 6, fontSize: 13,
          color: 'var(--accent)',
        }}>
        {/* T33-C1：复用 UserAvatar（img onError 回退首字圆） */}
        <UserAvatar avatar={user?.avatar} name={currentName} size={22} />
        {/* 移动端只留头像（2026-11-08 顶栏压缩） */}
        {!isMobile && currentName}
        <ChevronDownIcon size={12} style={{ color: 'var(--text-muted)', flexShrink: 0, transition: 'transform 0.15s', transform: open ? 'rotate(180deg)' : undefined }} />
      </button>
      {open && (
        <div role="menu" aria-label="账号菜单" style={{
          position: 'absolute', top: 'calc(100% + 8px)', right: 0, zIndex: 1000,
          background: 'var(--bg-primary)', border: '1px solid var(--border)',
          borderRadius: 10, boxShadow: '0 8px 24px rgba(0,0,0,0.14)',
          padding: 6, minWidth: 230, maxWidth: 'calc(100vw - 24px)',
        }}>
          {/* 当前账号：点击进用户页（原顶栏头像入口语义保留） */}
          <button role="menuitem" aria-label="账号信息" className="account-menu-item"
            onClick={() => { setOpen(false); navigate('/chat/user') }}
            style={{ ...itemStyle, padding: '8px 10px' }}>
            <UserAvatar avatar={user?.avatar} name={currentName} size={34} />
            <span style={{ minWidth: 0, display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}>
              <span style={{ fontSize: 14, fontWeight: 600, maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{currentName}</span>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{user?.username}</span>
            </span>
          </button>
          {/* 已存账号：点击免密切换 */}
          {others.map((a) => (
            <button key={a.username} role="menuitem" aria-label={`切换账号 ${a.username}`}
              className="account-menu-item"
              onClick={() => doSwitch(a.username)} style={itemStyle}>
              <UserAvatar avatar={a.user?.avatar} name={a.user?.display_name || a.user?.username} size={28} />
              <span style={{ minWidth: 0, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', flex: 1 }}>
                <span style={{ fontSize: 13.5, fontWeight: 500, maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.user?.display_name || a.user?.username}</span>
                <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{a.user?.username}</span>
              </span>
            </button>
          ))}
          <div style={{ height: 1, background: 'var(--border)', margin: '6px 4px' }} />
          {/* 添加账号：登录新账号（旧账号留在列表仍可切回） */}
          <button role="menuitem" aria-label="添加账号" className="account-menu-item"
            onClick={() => { setOpen(false); navigate('/login?add=1') }} style={itemStyle}>
            <UserPlusIcon size={16} style={{ color: 'var(--text-secondary)' }} />
            <span>添加账号</span>
          </button>
          <button role="menuitem" aria-label="退出登录" className="account-menu-item"
            onClick={doLogout}
            style={{ ...itemStyle, color: 'var(--danger)' }}>
            <LogOutIcon size={16} />
            <span>退出登录</span>
          </button>
        </div>
      )}
    </div>
  )
}
