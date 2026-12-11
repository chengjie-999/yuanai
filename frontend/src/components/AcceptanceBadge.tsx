import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { authHeaders } from '../api'

/* T63-C2（2026-12-11）：顶栏「验收预览」徽章——管理员登录即被灰度分流到 next
   新版，但此前应用内没有任何「我在看哪一版」的标识（登录页脚小版本号登录后
   即消失）。此徽章常驻提示正在验收哪一版 + 点开直达后台「版本发布」页
   （放量=最终拍板动作、退回旧版=回滚）。仅 pending_review 时显示，放量后
   自动消失（60s 轮询，与后台红点同源 /api/v1/admin/release）。 */

export default function AcceptanceBadge() {
  const navigate = useNavigate()
  const [info, setInfo] = useState<{
    pending_review: boolean
    next_tag?: string
    next?: string
  } | null>(null)

  useEffect(() => {
    let alive = true
    const load = () => {
      fetch('/api/v1/admin/release', { headers: authHeaders() })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => { if (alive && d) setInfo(d) })
        .catch(() => { /* 非 admin 403 / 网络异常 → 不显示徽章 */ })
    }
    load()
    const t = setInterval(load, 60000)
    return () => { alive = false; clearInterval(t) }
  }, [])

  if (!info || !info.pending_review) return null
  const tag = info.next_tag || info.next || ''
  const tip = '你正在验收待放量版本' + (tag ? ` v${tag}` : '')
    + '；验收通过后在「版本发布」页点「验收通过 · 放量全体用户」，有问题可「退回旧版」'
  return (
    <button onClick={() => navigate('/chat/admin/release')}
      className="yuan-tip yuan-tip-down" data-tip={tip} aria-label={tip}
      style={{
        display: 'flex', alignItems: 'center', gap: 4, padding: '3px 10px',
        borderRadius: 999, border: 'none', cursor: 'pointer',
        background: 'var(--warning)', color: '#fff',
        fontSize: 11, fontWeight: 600, whiteSpace: 'nowrap', flexShrink: 0,
        lineHeight: 1.5,
      }}>
      验收预览{tag ? ` v${tag}` : ''}
    </button>
  )
}
