/* 验收规范页（2026-11-28 用户立规「在管理系统加验收文档」）：
   读仓库 docs/acceptance-checklist.md（智能体面 acceptance.md，单一事实源
   =仓库文件）渲染——管理员在后台随时对照验收清单，验收通过才部署。 */
import { useEffect, useState } from 'react'
import { Card } from './shared'
import MarkdownContent from '../MarkdownContent'

export default function AcceptanceTab() {
  const [md, setMd] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    fetch('/api/v1/agents/acceptance.md', { cache: 'no-store' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setMd)
      .catch((e) => setErr(`验收文档读取失败：${e?.message || '网络错误'}`))
  }, [])

  return (
    <div>
      <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--text-primary)', marginBottom: 12 }}>
        部署验收规范
        <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-muted)', marginLeft: 8 }}>
          事实源：仓库 docs/acceptance-checklist.md（每批交付更新）
        </span>
      </div>
      {err && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--danger)' }}>{err}</div></Card>}
      {!err && !md && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--text-muted)' }}>加载中…</div></Card>}
      {md && (
        <Card>
          <div style={{ padding: '20px 24px' }}>
            <MarkdownContent content={md} />
          </div>
        </Card>
      )}
    </div>
  )
}
