import { useMemo, useState } from 'react'

/** 回答下方「来源」列表（2026-11-19 用户需求：搜索的网站显示在下面——
 * 借鉴豆包/Perplexity 成熟形态）：从 search_web 工具结果里解析 markdown
 * 链接（title + url）→ 序号 + 标题（点击新标签）+ 域名小字。
 * 2026-12-11 用户反馈「来源网站再进一步折叠」：默认只显示一行标题
 * （「来源 · N 个网站」+ 箭头），点击展开全部列表；无链接则不渲染。 */

const LINK_RE = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g

function domainOf(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '' }
}

export default function SourcesBlock({ toolCalls }: {
  toolCalls: { name?: string; result?: string }[]
}) {
  const sources = useMemo(() => {
    const seen = new Set<string>()
    const out: { title: string; url: string; domain: string }[] = []
    for (const tc of toolCalls || []) {
      if (!tc.name || !tc.name.startsWith('search_web') || !tc.result) continue
      for (const m of String(tc.result).matchAll(LINK_RE)) {
        const url = m[2]
        if (seen.has(url)) continue
        seen.add(url)
        out.push({ title: m[1], url, domain: domainOf(url) })
      }
    }
    return out
  }, [toolCalls])
  const [expanded, setExpanded] = useState(false)

  if (sources.length === 0) return null

  return (
    <div style={{
      marginTop: 10, padding: '6px 12px', borderRadius: 8,
      background: 'var(--bg-secondary)', border: '1px solid var(--border-light)',
      fontSize: 12,
    }}>
      <button onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="yuan-tip" data-tip={expanded ? '收起来源列表' : '展开来源列表'}
        style={{
          display: 'flex', alignItems: 'center', gap: 6, width: '100%',
          background: 'none', border: 'none', cursor: 'pointer', padding: '2px 0',
          color: 'var(--text-secondary)', fontWeight: 600, fontSize: 11.5,
          fontFamily: 'inherit', textAlign: 'left',
        }}>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ flexShrink: 0 }}>
          <circle cx="12" cy="12" r="10" />
          <path d="M2 12h20 M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
        </svg>
        来源 · {sources.length} 个网站
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
          style={{ marginLeft: 'auto', flexShrink: 0, transform: expanded ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }}>
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>
      {expanded && (
        <div style={{ marginTop: 4, display: 'flex', flexDirection: 'column', gap: 4 }}>
          {sources.map((s, i) => (
            <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer"
              style={{
                display: 'flex', alignItems: 'baseline', gap: 8,
                color: 'var(--text-primary)', textDecoration: 'none',
                padding: '2px 0', lineHeight: 1.5,
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--bg-tertiary)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}>
              <span style={{
                width: 16, height: 16, borderRadius: 4, flexShrink: 0,
                background: 'var(--accent-light)', color: 'var(--accent)',
                fontSize: 10, fontWeight: 700, display: 'inline-flex',
                alignItems: 'center', justifyContent: 'center', alignSelf: 'center',
              }}>{i + 1}</span>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {s.title}
              </span>
              <span style={{ color: 'var(--text-muted)', fontSize: 10.5, flexShrink: 0, fontFamily: 'monospace' }}>
                {s.domain}
              </span>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
