import { useState, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { updateProfile, changePassword, deleteAccount, uploadAvatar } from '../api'
import { useIsMobile } from '../hooks/useIsMobile'
import { useKeyboardScrollIntoView } from '../hooks/useKeyboardScrollIntoView'
import Modal from './Modal'

const C = {
  card: { background: 'var(--bg-primary)', borderRadius: 12, border: '1px solid var(--border)', overflow: 'hidden' } as const,
  title: { fontSize: 15, fontWeight: 600, color: 'var(--text-primary)', padding: '16px 20px', borderBottom: '1px solid var(--border-light)' } as const,
  sub: { fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 } as const,
  row: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', borderBottom: '1px solid var(--border-light)', gap: 16 } as const,
  label: { fontSize: 13, color: 'var(--text-primary)', fontWeight: 500 } as const,
  hint: { fontSize: 11, color: 'var(--text-muted)', marginTop: 2 } as const,
  input: { padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border)', fontSize: 13, outline: 'none', background: 'var(--bg-input)', color: 'var(--text-primary)' } as const,
  btn: { padding: '8px 18px', borderRadius: 6, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 13, fontWeight: 500, cursor: 'pointer' } as const,
  btnDanger: { padding: '8px 18px', borderRadius: 6, border: '1px solid var(--danger)', background: 'transparent', color: 'var(--danger)', fontSize: 13, cursor: 'pointer' } as const,
}

export default function UserPage({ user, onLogout }: { user: any; onLogout: () => void }) {
  const isMobile = useIsMobile()
  const { refresh } = useAuth()
  // C4 注销（2026-10-29）：密码确认 → 级联删除全部数据 → 退出
  const [deleting, setDeleting] = useState(false)
  const handleDeleteAccount = async () => {
    const pwd = window.prompt('此操作将永久删除你的全部数据（会话/记忆/数据集/知识星球等），不可恢复。' +
      '请输入密码确认：')
    if (!pwd) return
    if (!window.confirm('再次确认：删除后所有数据将无法找回，确定注销账号？')) return
    setDeleting(true)
    try {
      const ok = await deleteAccount(pwd)
      if (ok) {
        window.alert('账号已注销，所有数据已删除。')
        onLogout()
      } else {
        window.alert('注销失败，请重试（密码是否正确？）')
      }
    } finally {
      setDeleting(false)
    }
  }
  const [name, setName] = useState(user?.display_name || '')
  const [nameMsg, setNameMsg] = useState('')
  // 键盘弹起遮挡兜底（2026-11-19 用户实测个人页输入被键盘盖住）
  useKeyboardScrollIntoView()
  // R1'（2026-11-06）：邮箱注册用户无密码 → 「设置密码」跳过原密码步骤
  const hasPw = !!user?.has_password
  // password flow
  const [showPw, setShowPw] = useState(false)
  const [pwStep, setPwStep] = useState(0) // 0=old, 1=new+confirm, 2=done
  const [oldPw, setOldPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [pwMsg, setPwMsg] = useState('')
  const [pwErr, setPwErr] = useState(false)
  // 头像上传
  const [avatarUpdating, setAvatarUpdating] = useState(false)
  const avatarFileRef = useRef<HTMLInputElement>(null)

  const handleAvatarUpload = async (file: File) => {
    if (!file || avatarUpdating) return
    if (file.size > 2 * 1024 * 1024) { window.alert('图片过大（≤2MB）'); return }
    setAvatarUpdating(true)
    try {
      await uploadAvatar(file)
      refresh()  // 重新拉用户信息（含新头像 URL）
    } catch (e: any) {
      window.alert(e.message || '头像上传失败')
    } finally {
      setAvatarUpdating(false)
    }
  }

  const handleSaveName = async () => {
    if (!name.trim()) return
    // 2026-11-19 修复「昵称只能改一次」的反馈缺陷：保存成功后把输入框
    // state 同步为落库值（此前只靠顶部 refresh，输入框与已保存值一致却
    // 无「生效了」的感知；再次修改时旧 nameMsg 已清除、按钮可继续用——
    // 后端本就无次数限制）
    try {
      const saved = name.trim()
      await updateProfile(saved)
      setName(saved)
      setNameMsg(`已保存为「${saved}」，随时可再次修改`)
      refresh()
      setTimeout(() => setNameMsg(''), 2500)
    } catch (e: any) { setNameMsg(e.message || '保存失败') }
  }

  const resetPw = () => { setShowPw(false); setPwStep(0); setOldPw(''); setNewPw(''); setConfirmPw(''); setPwMsg(''); setPwErr(false) }

  // 打开密码抽屉：无密码用户（邮箱注册）直接进新密码步骤
  const openPw = () => { setPwStep(hasPw ? 0 : 1); setShowPw(true) }

  const handlePwNext = () => {
    setPwErr(false); setPwMsg('')
    if (!oldPw) { setPwMsg('请输入原密码'); setPwErr(true); return }
    setPwStep(1)
  }

  const handlePwSubmit = async () => {
    setPwErr(false); setPwMsg('')
    if (!newPw) { setPwMsg('请输入新密码'); setPwErr(true); return }
    if (newPw.length < 8) { setPwMsg('新密码至少 8 个字符'); setPwErr(true); return }
    if (newPw !== confirmPw) { setPwMsg('两次输入的密码不一致'); setPwErr(true); return }
    try {
      await changePassword(hasPw ? oldPw : '', newPw)
      setPwStep(2)
    } catch (e: any) { setPwMsg(e.message || '修改失败'); setPwErr(true) }
  }

  return (
    <div style={{ height: '100%', overflow: 'auto', background: 'var(--bg-secondary)', padding: isMobile ? '20px 14px' : '40px 20px', display: 'flex', justifyContent: 'center' }}>
      <div style={{ maxWidth: 480, width: '100%', display: 'flex', flexDirection: 'column', gap: 16 }}>

        {/* ---- 个人信息 ---- */}
        <div style={C.card}>
          <div style={{ padding: '32px', textAlign: 'center', borderBottom: '1px solid var(--border-light)' }}>
            {/* 头像（2026-11-06 用户拍板：可上传图片作头像）——点击上传，无头像时显示首字圆 */}
            <input ref={avatarFileRef} type="file" accept="image/*" style={{ display: 'none' }}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) handleAvatarUpload(f); e.target.value = '' }} />
            <div onClick={() => !avatarUpdating && avatarFileRef.current?.click()} title="点击上传头像" aria-label="点击上传头像"
              style={{
                width: 72, height: 72, borderRadius: '50%', background: 'var(--accent)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                margin: '0 auto 12px', color: '#fff', fontSize: 26, fontWeight: 700,
                cursor: 'pointer', overflow: 'hidden', position: 'relative',
                opacity: avatarUpdating ? 0.5 : 1, transition: 'opacity 0.15s',
              }}>
              {user?.avatar ? (
                <img src={user.avatar} alt="头像" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
              ) : (
                (user?.display_name || user?.username || 'U')[0].toUpperCase()
              )}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 10 }}>
              {avatarUpdating ? '上传中…' : '点击头像可上传图片（≤2MB，自动裁为正方形）'}
            </div>
            <h2 style={{ fontSize: 20, fontWeight: 700, color: 'var(--text-primary)', margin: '0 0 4px' }}>{user?.display_name || user?.username}</h2>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>@{user?.username}</span>
          </div>
          <div style={C.row}>
            <div>
              <div style={C.label}>用户 ID</div>
            </div>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)', fontFamily: 'monospace' }}>{user?.id}</span>
          </div>
          <div style={C.row}>
            <div>
              <div style={C.label}>邮箱</div>
              <div style={C.hint}>验证码登录的收件邮箱（密码登录账号可能为空）</div>
            </div>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{user?.email || '—'}</span>
          </div>
          <div style={C.row}>
            <div>
              <div style={C.label}>角色</div>
            </div>
            <span style={{
              fontSize: 12, fontWeight: 500, padding: '2px 10px', borderRadius: 4,
              background: user?.role === 'admin' ? 'var(--accent-light)' : 'var(--bg-tertiary)',
              color: user?.role === 'admin' ? 'var(--accent)' : 'var(--text-secondary)',
            }}>{user?.role === 'admin' ? '管理员' : '普通用户'}</span>
          </div>
          <div style={{ ...C.row, flexWrap: 'wrap', gap: 10 }}>
            <div style={{ flex: 1, minWidth: 120 }}>
              <div style={C.label}>显示名称</div>
              <div style={C.hint}>对话中显示的名称</div>
            </div>
            {/* 窄屏换行防横向溢出遮挡（2026-11-19 用户实测「功能有遮挡」）：
                输入框 flex:1 自适应，保存按钮固定不动 */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 200 }}>
              <input value={name} onChange={e => setName(e.target.value)}
                style={{ ...C.input, flex: 1, minWidth: 0 }} placeholder={user?.username} />
              <button onClick={handleSaveName} style={{ ...C.btn, fontSize: 12, padding: '6px 14px', flexShrink: 0 }}>保存</button>
            </div>
          </div>
          {nameMsg && (
            <div style={{ padding: '0 20px 14px', fontSize: 12, color: 'var(--success)' }}>{nameMsg}</div>
          )}
          {/* T39（2026-12-04）：本机 Agent 行仅对开放本地能力者可见（普通用户=
              纯云端体验，本地概念不出现）；充值入口对所有用户常驻——本地页入口
              对普通用户隐藏后，这里是站内充值中心的直达路径 */}
          {user?.has_local_access !== false && (
            <div style={C.row}>
              <div>
                <div style={C.label}>本机 Agent</div>
                <div style={C.hint}>安装请到「Agent 页」下载并粘贴安装码；开发者见终端指南</div>
              </div>
            </div>
          )}
          <div style={C.row}>
            <div>
              <div style={C.label}>用量与充值</div>
              <div style={C.hint}>查看用量明细、余额与充值</div>
            </div>
            <Link to="/chat/billing" style={{ fontSize: 13, color: 'var(--accent)', textDecoration: 'none', fontWeight: 600 }}>去充值中心</Link>
          </div>
        </div>

        {/* ---- 修改/设置密码（R1' 两态：无密码=设置，有密码=修改） ---- */}
        <button onClick={openPw} style={{
          width: '100%', padding: '12px 0', borderRadius: 10,
          border: '1px solid var(--border)', background: 'var(--bg-primary)',
          cursor: 'pointer', fontSize: 14, color: 'var(--text-secondary)',
        }}>{hasPw ? '修改密码' : '设置密码'}</button>

        {/* ---- 退出 ---- */}
        <button onClick={onLogout} style={{
          width: '100%', padding: '12px 0', borderRadius: 10,
          border: '1px solid var(--border)', background: 'var(--bg-primary)',
          cursor: 'pointer', fontSize: 14, color: 'var(--danger)',
        }}>退出登录</button>

        {/* ---- 注销账号（C4 合规 2026-10-29：降级为不显眼的小字入口——密码确认 + 级联删除，不可恢复） ---- */}
        <div style={{ textAlign: 'center', marginTop: 8 }}>
          <button onClick={handleDeleteAccount} disabled={deleting}
            style={{ background: 'none', border: 'none', cursor: deleting ? 'default' : 'pointer',
              fontSize: 12, color: 'var(--text-muted)', textDecoration: 'underline',
              opacity: deleting ? 0.6 : 1 }}
            onMouseEnter={(e) => { if (!deleting) e.currentTarget.style.color = 'var(--danger)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}>
            {deleting ? '注销中…' : '注销账号'}
          </button>
        </div>
      </div>

      {/* ---- 修改密码侧边抽屉（共享 Modal mode=right） ---- */}
      <Modal open={showPw} mode="right" onClose={resetPw}
        title={pwStep === 2 ? (hasPw ? '修改完成' : '设置完成')
          : pwStep === 1 ? (hasPw ? '设置新密码' : '设置密码') : '修改密码'}
        footer={pwStep !== 2 ? (
          <>
            <button onClick={pwStep === 0 || !hasPw ? resetPw : () => { setPwStep(0); setPwMsg('') }}
              style={{ padding: '10px 24px', borderRadius: 6, border: '1px solid var(--border)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 14, cursor: 'pointer' }}>
              {pwStep === 0 || !hasPw ? '取消' : '上一步'}
            </button>
            <button onClick={pwStep === 0 ? handlePwNext : handlePwSubmit}
              style={{ ...C.btn, fontSize: 14, padding: '10px 24px' }}>
              {pwStep === 0 ? '下一步' : (hasPw ? '确认修改' : '确认设置')}
            </button>
          </>
        ) : (
          <button onClick={onLogout} style={{ ...C.btn, fontSize: 14, padding: '10px 32px' }}>重新登录</button>
        )}>
        {pwStep === 0 && (
          <div>
            <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 20px' }}>为确保账号安全，请先验证原密码</p>
            <div style={{ marginBottom: 20 }}>
              <div style={{ ...C.label, marginBottom: 6, fontSize: 14 }}>原密码</div>
              <input type="password" value={oldPw} onChange={e => setOldPw(e.target.value)}
                style={{ ...C.input, width: '100%', fontSize: 14, padding: '10px 14px' }}
                placeholder="输入当前密码" autoFocus
                onKeyDown={e => e.key === 'Enter' && handlePwNext()} />
            </div>
            {pwMsg && <div style={{ fontSize: 13, color: pwErr ? 'var(--danger)' : 'var(--success)', marginBottom: 16, padding: '8px 12px', borderRadius: 6, background: pwErr ? 'rgba(244,71,71,0.08)' : 'rgba(106,153,85,0.08)' }}>{pwMsg}</div>}
          </div>
        )}
        {pwStep === 1 && (
          <div>
            <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 20px' }}>
              {hasPw ? '请输入新密码：至少 8 位，任意字符均可（中文/字母/数字/符号）'
                : '首次设置密码：设置后即可用「密码登录」方式登录；至少 8 位，任意字符均可'}
            </p>
            <div style={{ marginBottom: 16 }}>
              <div style={{ ...C.label, marginBottom: 6, fontSize: 14 }}>新密码</div>
              <input type="password" value={newPw} onChange={e => setNewPw(e.target.value)}
                style={{ ...C.input, width: '100%', fontSize: 14, padding: '10px 14px' }}
                placeholder="至少 8 位，任意字符" autoFocus />
            </div>
            <div style={{ marginBottom: 20 }}>
              <div style={{ ...C.label, marginBottom: 6, fontSize: 14 }}>确认新密码</div>
              <input type="password" value={confirmPw} onChange={e => setConfirmPw(e.target.value)}
                style={{ ...C.input, width: '100%', fontSize: 14, padding: '10px 14px' }}
                placeholder="再次输入新密码"
                onKeyDown={e => e.key === 'Enter' && handlePwSubmit()} />
            </div>
            {pwMsg && <div style={{ fontSize: 13, color: pwErr ? 'var(--danger)' : 'var(--success)', marginBottom: 16, padding: '8px 12px', borderRadius: 6, background: pwErr ? 'rgba(244,71,71,0.08)' : 'rgba(106,153,85,0.08)' }}>{pwMsg}</div>}
          </div>
        )}
        {pwStep === 2 && (
          <div style={{ textAlign: 'center', paddingTop: 20 }}>
            <div style={{ marginBottom: 12, color: 'var(--success)' }}>
              <svg width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
              </svg>
            </div>
            <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 4 }}>{hasPw ? '密码修改成功' : '密码设置成功'}</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 20 }}>
              为安全起见，改密后所有旧登录已失效——请使用新密码重新登录。
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
