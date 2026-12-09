import { useState } from 'react'
import type { SessionInfo } from './helpers'
import { groupSessions } from './helpers'
import { PlusIcon, TrashIcon, PinIcon, SearchIcon, EditIcon, ArchiveIcon, LinkIcon, FlagIcon } from '../icons'

export default function Sidebar({ sessions, currentSid, sidebarOpen, isMobile, agents, orchestratorBadge, hasLocalDevice, activeKind, onSwitchKind, showSwitcher, onNewSession, onSelect, onDelete, onRename, onDemoteMain, onOpenTrash, onShare }: {
  sessions: SessionInfo[]; currentSid: string; sidebarOpen: boolean; isMobile: boolean
  // T42（2026-12-05）自动化下线：清单只剩 CC；automation 仅历史窗口渲染态
  agents: { key: 'claude'; label: string; fullLabel: string; color: string; online: boolean; tip: string }[]
  orchestratorBadge: number
  // T57（2026-12-09）：有没有本地设备（在线+离线绑定均算）——离线悬浮提示分流：
  // 有本地→引导启动，不推安装包（用户拍板「不要用户有了还给他安装包」）
  hasLocalDevice: boolean
  // T53（2026-12-09）加 feedback=问题反馈窗口（云端对话形态，全员开放）
  activeKind: 'chat' | 'claude' | 'automation' | 'feedback'
  onSwitchKind: (kind: 'chat' | 'claude' | 'automation' | 'feedback') => void
  showSwitcher: boolean
  onNewSession: () => void; onSelect: (sid: string) => void; onDelete: (e: React.MouseEvent, sid: string) => void
  onRename: (sid: string, title: string) => void
  onDemoteMain: (sid: string) => void
  onShare: (sid: string) => void
  onOpenTrash: () => void
}) {
  // U3 侧栏会话搜索（2026-10-25）：按标题客户端过滤
  const [query, setQuery] = useState('')
  const q = query.trim().toLowerCase()
  const filtered = q ? sessions.filter((s) => s.title.toLowerCase().includes(q)) : sessions

  return (
    <div className={`chat-sidebar ${sidebarOpen ? 'sidebar-open' : ''}`} style={{
      width: isMobile ? 0 : (sidebarOpen ? 260 : 0),
      overflow: 'hidden',
      background: 'var(--sidebar-bg)', borderRight: '1px solid var(--border)',
      display: 'flex', flexDirection: 'column', flexShrink: 0,
      transition: isMobile ? 'left 0.25s ease' : 'width 0.2s',
    }}>
      <div style={{ padding: '12px 12px 8px', flexShrink: 0 }}>
        {/* 多智能体窗口 P1（2026-11-13）：智能体切换器；T30 P1-6（2026-11-30）
            升级为智能体清单——云端统筹置顶固定（操控+监控主入口，待审批红点），
            本地 agent 动态清单（能力声明/在线状态，服务端注册表驱动）；
            离线置灰不可点击（2026-11-15 用户拍板），悬浮提示下载安装 */}
        {showSwitcher && (
          <button onClick={() => onSwitchKind('chat')} aria-label="切换到小元AI 主对话"
            className="yuan-tip yuan-tip-down"
            data-tip={orchestratorBadge > 0 ? `${orchestratorBadge} 条工具调用待审批` : '云端统筹 · 主对话（操控 + 监控）'}
            style={{
              width: '100%', marginBottom: 6, padding: '6px 10px', borderRadius: 8,
              cursor: 'pointer', position: 'relative',
              border: `1px solid ${activeKind === 'chat' ? '#2563eb' : 'var(--border)'}`,
              background: activeKind === 'chat' ? 'var(--accent-soft)' : 'var(--bg-input)',
              display: 'flex', alignItems: 'center', gap: 6,
              fontSize: 12, fontWeight: activeKind === 'chat' ? 600 : 400, lineHeight: 1.2,
              color: activeKind === 'chat' ? 'var(--text-primary)' : 'var(--text-secondary)',
              transition: 'all 0.12s',
            }}
          >
            <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#2563eb', flexShrink: 0 }} />
            <span>统筹 · 小元AI</span>
            {/* 在线状态点：统筹云端恒在线 */}
            <span style={{ width: 5, height: 5, borderRadius: '50%', background: 'var(--success)', flexShrink: 0, marginLeft: 'auto' }} />
            {/* 待审批红点（T30 P1-6）：审批卡在主对话，红点引导回主对话处理 */}
            {orchestratorBadge > 0 && (
              <span style={{
                position: 'absolute', top: -5, right: -5, minWidth: 16, height: 16,
                borderRadius: 999, background: 'var(--danger)', color: '#fff',
                fontSize: 10, fontWeight: 700, display: 'flex', alignItems: 'center',
                justifyContent: 'center', padding: '0 4px', boxSizing: 'border-box',
              }}>{orchestratorBadge}</span>
            )}
          </button>
        )}
        {showSwitcher && (
          <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
            {agents.map((a) => {
              const active = activeKind === a.key
              const offline = !a.online
              return (
                <button key={a.key} onClick={() => onSwitchKind(a.key)} aria-label={`切换到${a.fullLabel}`}
                  disabled={offline}
                  className="yuan-tip yuan-tip-down"
                  data-tip={offline ? (hasLocalDevice ? '本机 Agent 未运行：启动电脑上的小元AI Agent 即可' : '本地 Agent 未运行：请前往「本地 Agent」页下载安装') : (a.tip || undefined)}
                  title={offline || a.tip ? undefined : a.fullLabel}
                  style={{
                    flex: 1, minWidth: 0, padding: '6px 2px 5px', borderRadius: 8,
                    cursor: offline ? 'not-allowed' : 'pointer',
                    border: `1px solid ${active ? a.color : 'var(--border)'}`,
                    background: active ? 'var(--accent-soft)' : 'var(--bg-input)',
                    position: 'relative',
                    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 4,
                    fontSize: 11.5, fontWeight: active ? 600 : 400, lineHeight: 1.2,
                    color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                    opacity: offline ? 0.45 : 1, transition: 'all 0.12s',
                  }}
                >
                  <span style={{ width: 6, height: 6, borderRadius: '50%', background: a.color, flexShrink: 0 }} />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.label}</span>
                  {/* 在线状态点：绿=在线 / 灰=离线 */}
                  <span style={{
                    position: 'absolute', top: 3, right: 3, width: 5, height: 5, borderRadius: '50%',
                    background: a.online ? 'var(--success)' : 'var(--text-muted)', flexShrink: 0,
                  }} />
                </button>
              )
            })}
          </div>
        )}
        <button onClick={onNewSession} aria-label="新对话"
          style={{
            width: '100%', padding: '10px 0', borderRadius: 8,
            border: '1px solid var(--border)', background: 'var(--bg-input)',
            cursor: 'pointer', fontSize: 14, color: 'var(--text-primary)',
            transition: 'border-color 0.15s',
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, lineHeight: 1,
          }}
        >
          <PlusIcon size={15} /> 新对话
        </button>
        <div style={{ position: 'relative', marginTop: 8 }}>
          <span style={{
            position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)',
            color: 'var(--text-muted)', display: 'flex', pointerEvents: 'none',
          }}><SearchIcon size={13} /></span>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索会话"
            aria-label="搜索会话"
            style={{
              width: '100%', padding: '7px 10px 7px 30px', borderRadius: 8,
              border: '1px solid var(--border)', background: 'var(--bg-input)',
              fontSize: 13, outline: 'none', color: 'var(--text-primary)',
              boxSizing: 'border-box',
            }}
          />
        </div>
      </div>
      <div style={{ flex: 1, overflowY: 'auto', padding: '0 8px' }}>
        {filtered.length === 0 && q && (
          <div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '16px 14px', textAlign: 'center' }}>
            没有匹配「{query.trim()}」的会话
          </div>
        )}
        {groupSessions(filtered).map((group) => (
          <div key={group.label}>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '12px 14px 4px', fontWeight: 600, letterSpacing: 0.5 }}>{group.label}</div>
            {group.items.map((s) => (
              <div key={s.session_id} onClick={() => onSelect(s.session_id)}
                style={{
                  padding: '9px 12px', borderRadius: 8, cursor: 'pointer', margin: '0 6px 2px',
                  background: currentSid === s.session_id ? 'var(--hover-bg)' : 'transparent',
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  fontSize: 14, color: currentSid === s.session_id ? 'var(--text-primary)' : 'var(--text-secondary)',
                  transition: 'all 0.12s',
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1, display: 'flex', alignItems: 'center', gap: 4 }}>
                  {s.is_main && (
                    <span title="置顶主对话" aria-label="置顶主对话"
                      style={{ color: 'var(--accent)', display: 'flex', alignItems: 'center', flexShrink: 0 }}>
                      <PinIcon size={11} />
                    </span>
                  )}
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {s.title.startsWith('🔧') ? <>{s.title}</> : s.title}
                  </span>
                </span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 2, flexShrink: 0 }}>
                  {/* 主对话降级（2026-10-30）：不清数据——转普通对话 + 自动新建空主对话；2026-10-31 用户拍板：位置放最前 */}
                  {s.is_main && (
                    <span onClick={(e) => { e.stopPropagation(); onDemoteMain(s.session_id) }}
                      title="转为普通对话（保留全部历史，自动新建空主对话）" aria-label="转为普通对话"
                      style={{ color: 'var(--text-muted)', cursor: 'pointer', padding: '2px 4px', display: 'flex', alignItems: 'center' }}
                      onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--accent)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
                    ><ArchiveIcon size={13} /></span>
                  )}
                  {!s.is_main && (
                    <span onClick={(e) => onDelete(e, s.session_id)} title="删除对话" aria-label="删除对话"
                      className="chat-session-del"
                      style={{ color: 'var(--text-muted)', cursor: 'pointer', padding: '2px 4px', display: 'flex', alignItems: 'center' }}
                      onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--danger)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
                    ><TrashIcon size={13} /></span>
                  )}                  {/* 会话昵称：首轮对话结束后 AI 自动生成（2026-11-06 用户拍板：
                      去掉手动星光按钮——自动链路在 /chat/save fire-and-forget） */}
                  <span onClick={(e) => { e.stopPropagation(); onRename(s.session_id, s.title) }}
                    title="重命名" aria-label="重命名"
                    style={{ color: 'var(--text-muted)', cursor: 'pointer', padding: '2px 4px', display: 'flex', alignItems: 'center' }}
                    onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--accent)' }}
                    onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
                  ><EditIcon size={13} /></span>
                  {/* V1-4 分享（2026-11-06）：点击即生成公开链接并复制。
                      审查修复：执行窗口会话不渲染分享（后端 400 收口，D4）——
                      隐藏优于报错按钮 */}
                  {s.agent_kind === undefined || s.agent_kind === 'chat' ? (
                  <span onClick={(e) => { e.stopPropagation(); onShare(s.session_id) }}
                    title="分享对话（生成公开链接）" aria-label="分享对话"
                    style={{ color: 'var(--text-muted)', cursor: 'pointer', padding: '2px 4px', display: 'flex', alignItems: 'center' }}
                    onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--accent)' }}
                    onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
                  ><LinkIcon size={13} /></span>
                  ) : null}


                  {/* 主对话不可删除（2026-10-30 修复）：删除后当前页继续发消息会落孤儿数据，
                      刷新又自动重建——主对话是每用户唯一锚点，隐藏删除按钮 */}


                </span>
              </div>
            ))}
          </div>
        ))}
      </div>
      {/* 侧边栏底端辅助区（业界基准：次要入口沉底——DeepSeek/豆包/微信同款形态）：
          问题反馈（T53 2026-12-09，管理员可见并回复）+ 回收站（2026-10-31 拍板沉底） */}
      <div style={{ padding: '8px 12px 12px', borderTop: '1px solid var(--border-light)', flexShrink: 0, display: 'flex', gap: 2 }}>
        <button onClick={() => onSwitchKind('feedback')} aria-label="问题反馈"
          className="yuan-tip yuan-tip-down"
          data-tip="问题反馈：发的内容管理员可见并回复"
          style={{
            flex: 1, minWidth: 0, background: 'none', border: 'none', cursor: 'pointer',
            fontSize: 12, color: activeKind === 'feedback' ? 'var(--accent)' : 'var(--text-muted)',
            fontWeight: activeKind === 'feedback' ? 600 : 400,
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 4,
            padding: '7px 4px', borderRadius: 8,
          }}
          onMouseEnter={(e) => { if (activeKind !== 'feedback') e.currentTarget.style.color = 'var(--text-secondary)' }}
          onMouseLeave={(e) => { if (activeKind !== 'feedback') e.currentTarget.style.color = 'var(--text-muted)' }}
        >
          <FlagIcon size={13} /> 问题反馈
        </button>
        <button onClick={onOpenTrash} aria-label="回收站"
          title="回收站（已删除的对话可恢复）"
          style={{
            flex: 1, minWidth: 0, background: 'none', border: 'none', cursor: 'pointer',
            fontSize: 12, color: 'var(--text-muted)', display: 'flex', alignItems: 'center',
            justifyContent: 'center', gap: 4, padding: '7px 4px', borderRadius: 8,
          }}
          onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--text-secondary)' }}
          onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}>
          <TrashIcon size={13} /> 回收站
        </button>
      </div>
    </div>
  )
}
