/* 验收规范页（T63 分版本重做，2026-12-11）：此前单文件堆 5 批次全标
   「待验收」且放量后不更新。现在按批次列表呈现——每行 tag + 状态徽章
   （✅ 已验收 = stable 已放量版本 tag 及更早 / ⏳ 待验收 = 之后全部批次，
   攒批部署口径：待验收清单 = 累积批次并集），状态由后端 /admin/acceptance/list
   按发布历史动态计算——放量后全部自动变「已验收」，不需要人工改文档。
   点某行 → 读该批次清单（/api/v1/agents/acceptance-<tag>.md，仓库文件
   单一事实源）；「流程规范」= README 规范面。 */
import { useEffect, useState } from 'react'
import { Card } from './shared'
import MarkdownContent from '../MarkdownContent'

type Batch = { tag: string; status: 'accepted' | 'pending' }

export default function AcceptanceTab() {
  const [files, setFiles] = useState<Batch[]>([])
  const [stableTag, setStableTag] = useState('')
  const [err, setErr] = useState('')
  const [detail, setDetail] = useState<{ tag: string; md: string } | null>(null)
  const [detailErr, setDetailErr] = useState('')

  useEffect(() => {
    fetch('/api/v1/admin/acceptance/list', { headers: { Authorization: `Bearer ${localStorage.getItem('token') || ''}` } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d) => { setFiles(d.files || []); setStableTag(d.stable_tag || '') })
      .catch((e) => setErr(`验收批次列表读取失败：${e?.message || '网络错误'}`))
  }, [])

  const openBatch = (tag: string) => {
    setDetail({ tag, md: '' })
    setDetailErr('')
    fetch(`/api/v1/agents/acceptance-${encodeURIComponent(tag)}.md`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((md) => setDetail({ tag, md }))
      .catch((e) => setDetailErr(`批次清单读取失败：${e?.message || '网络错误'}`))
  }

  const openGuide = () => {
    setDetail({ tag: '流程规范', md: '' })
    setDetailErr('')
    fetch('/api/v1/agents/acceptance.md', { cache: 'no-store' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((md) => setDetail({ tag: '流程规范', md }))
      .catch((e) => setDetailErr(`流程规范读取失败：${e?.message || '网络错误'}`))
  }

  // 详情视图（批次清单 / 流程规范）
  if (detail) {
    return (
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
          <button onClick={() => setDetail(null)}
            style={{
              background: 'var(--bg-primary)', border: '1px solid var(--border)',
              borderRadius: 8, padding: '6px 12px', fontSize: 12.5, cursor: 'pointer',
              color: 'var(--text-secondary)',
            }}>← 返回批次列表</button>
          <span style={{ fontSize: 15, fontWeight: 700, color: 'var(--text-primary)' }}>{detail.tag}</span>
        </div>
        {detailErr && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--danger)' }}>{detailErr}</div></Card>}
        {!detailErr && !detail.md && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--text-muted)' }}>加载中…</div></Card>}
        {detail.md && (
          <Card>
            <div style={{ padding: '20px 24px' }}>
              <MarkdownContent content={detail.md} />
            </div>
          </Card>
        )}
      </div>
    )
  }

  return (
    <div>
      <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--text-primary)', marginBottom: 4 }}>
        部署验收规范
        <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-muted)', marginLeft: 8 }}>
          事实源：仓库 docs/acceptance/（状态按发布历史动态计算，放量后自动变「已验收」）
        </span>
      </div>
      <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
        攒批口径：一次部署覆盖自上次放量以来全部已交付批次——本次部署的验收项 = 全部「⏳ 待验收」批次并集。
      </div>
      {err && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--danger)' }}>{err}</div></Card>}
      {!err && files.length === 0 && <Card><div style={{ padding: 20, fontSize: 13, color: 'var(--text-muted)' }}>加载中…</div></Card>}
      {files.length > 0 && (
        <Card>
          <div style={{ padding: '8px 12px' }}>
            <button onClick={openGuide}
              style={{
                width: '100%', textAlign: 'left', padding: '10px 12px', borderRadius: 8,
                border: '1px dashed var(--border)', background: 'transparent',
                fontSize: 13, color: 'var(--text-secondary)', cursor: 'pointer',
                display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                marginBottom: 6,
              }}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke="currentColor"
                  strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
                  <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z" />
                  <path d="M14 2v4a2 2 0 0 0 2 2h4" />
                  <path d="M10 9H8" /><path d="M16 13H8" /><path d="M16 17H8" />
                </svg>
                验收流程规范（部署三要点 / 灰度发布流程 / 验收流程）
              </span>
              <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>点击查看</span>
            </button>
            {files.map((f) => (
              <button key={f.tag} onClick={() => openBatch(f.tag)}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--hover-bg)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                style={{
                  width: '100%', textAlign: 'left', padding: '10px 12px', borderRadius: 8,
                  border: 'none', background: 'transparent', cursor: 'pointer',
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  gap: 8, fontSize: 13, color: 'var(--text-primary)',
                  borderBottom: '1px solid var(--border-light)',
                }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                  <span style={{
                    display: 'inline-block', minWidth: 18, height: 18, borderRadius: 9,
                    fontSize: 11, lineHeight: '18px', textAlign: 'center', padding: '0 5px',
                    background: f.status === 'accepted' ? 'var(--success)' : 'var(--warning)',
                    color: '#fff', flexShrink: 0,
                  }}>{f.status === 'accepted' ? '✓' : '…'}</span>
                  <span style={{ fontWeight: 600 }}>{f.tag}</span>
                </span>
                <span style={{
                  display: 'inline-block', padding: '2px 10px', borderRadius: 999, fontSize: 11,
                  flexShrink: 0, whiteSpace: 'nowrap',
                  background: f.status === 'accepted' ? 'rgba(22,163,74,0.12)' : 'rgba(217,119,6,0.14)',
                  color: f.status === 'accepted' ? 'var(--success)' : 'var(--warning)',
                }}>
                  {f.status === 'accepted' ? '✅ 已验收' : '⏳ 待验收'}
                </span>
              </button>
            ))}
            <div style={{ padding: '10px 12px 4px', fontSize: 11, color: 'var(--text-muted)' }}>
              当前 stable 已放量批次 tag：{stableTag || '（旧版本无 tag，首次放量后自动对齐）'}
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
