import { useEffect, useState } from 'react'
import Tooltip from '../common/Tooltip'
import { getMapTree, mapOriginUrl, verifyNote, noteBacklinks } from '../../api/planet'
import { useSecuredUrl } from '../chat/helpers'
import { DiagramMdContent } from '../chat/DiagramBlocks'
import ZoomableImage from '../chat/ZoomableImage'
import { WandIcon, NoteIcon, ChevronRightIcon, LoaderIcon, EditIcon, CheckIcon, LinkIcon } from '../icons'
import PlanetOutline from './PlanetOutline'
import PlanetMapView from './PlanetMapView'
import NoteEditor from './NoteEditor'
import JobProgress from './ConvertProgress'

export interface MapDetail {
  id: number; planet_id: number; title: string; source_format: string
  node_count: number; max_depth: number; quality: string; warnings: string[]
  note_id: number | null; status: string; error: string
}

type Tab = 'note' | 'map' | 'outline'

/* 笔记面板（T37-C5 从 PlanetReader 抽出，阅读器与自由笔记共用）：
   AI 标识/标签/复审徽章 + 正文（[[wiki 链接]] 渲染）+ 编辑 + 反向链接面板 */
export function NotePane({ note, wikiTitles, onWikiLink, onWikiCreate, onSaveNote, onNoteChanged, onJumpNote }: {
  note: { id: number; content: string; title: string; source: string; tags?: string; verified?: boolean }
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
  onSaveNote: (nid: number, content: string) => Promise<void>
  onNoteChanged: () => void
  onJumpNote?: (row: { id: number; map_id: number | null }) => void
}) {
  const [verifying, setVerifying] = useState(false)
  const [editing, setEditing] = useState(false)
  const [savedMsg, setSavedMsg] = useState('')
  // 笔记图片点击放大（统一 ZoomableImage，2026-10-21 清洁2）
  const [zoomSrc, setZoomSrc] = useState<string | null>(null)
  // 反向链接（T37-C5，大融合愿景原则①）：正文含 [[本笔记标题]] 的其他笔记
  const [backlinks, setBacklinks] = useState<any[] | null>(null)

  useEffect(() => {
    setEditing(false)
    setSavedMsg('')
    setBacklinks(null)
    let alive = true
    noteBacklinks(note.id).then((rows) => { if (alive) setBacklinks(rows) })
      .catch(() => { if (alive) setBacklinks([]) })
    return () => { alive = false }
  }, [note.id])

  if (editing) {
    return (
      <>
      {/* 保存反馈编辑态也可见（T51 收尾修复：原实现只在只读视图渲染，
          保存后仍处编辑态 → 提示永远不出现） */}
      {savedMsg && <div style={{ fontSize: 12, color: 'var(--success)', marginBottom: 6 }}>{savedMsg}</div>}
      <NoteEditor initial={note.content}
        wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate}
        onSave={async (content) => {
          await onSaveNote(note.id, content)
          setSavedMsg('已保存')
          setTimeout(() => setSavedMsg(''), 2000)
          onNoteChanged()
        }}
        onCancel={() => setEditing(false)} />
      </>
    )
  }

  return (
    <div>
      {savedMsg && <div style={{ fontSize: 12, color: 'var(--success)', marginBottom: 6 }}>{savedMsg}</div>}
      {/* C5 AI 标识（2026-10-29，《标识办法》第 4 条）：AI 生成的笔记
          正文前显式标注（note.source==='ai'） */}
      {note.source === 'ai' && (
        <div style={{
          fontSize: 11, padding: '3px 10px', borderRadius: 999, marginBottom: 8,
          background: 'var(--accent-light)', color: 'var(--accent)',
          display: 'inline-block',
        }}>本文由 AI 生成，仅供参考</div>
      )}
      {/* P2 复审徽章（2026-11-21）：人确认内容正确后点亮；再次点击撤销 */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8, flexWrap: 'wrap' }}>
        {(note.tags || '').split(',').filter(Boolean).map((t) => (
          <span key={t} style={{ fontSize: 11, padding: '2px 9px', borderRadius: 999, background: 'var(--bg-tertiary)', color: 'var(--text-secondary)' }}>{t.trim()}</span>
        ))}
        <Tooltip tip={note.verified ? '撤销已验证' : '确认内容正确后点亮'}>
        <button onClick={async () => {
          setVerifying(true)
          try { await verifyNote(note.id, !note.verified) } catch { /* 失败静默回显 */ }
          setVerifying(false)
          onNoteChanged()
        }} disabled={verifying} aria-label="复审徽章"
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 4, cursor: verifying ? 'wait' : 'pointer',
            fontSize: 11, padding: '2px 10px', borderRadius: 999, border: '1px solid var(--border)',
            background: 'var(--bg-primary)', color: note.verified ? 'var(--success)' : 'var(--text-muted)',
            opacity: verifying ? 0.6 : 1,
          }}>
          <CheckIcon size={11} /> {note.verified ? '已验证' : '标记已验证'}
        </button>
        </Tooltip>
      </div>
      <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: '16px 20px', background: 'var(--bg-primary)' }}>
        {/* T32（2026-12-02）：分段渲染——笔记内 mermaid/svg/html 图块与消息同口径直渲；
            T37-C5：[[wiki 链接]] 识别为站内跳转（无匹配=普通文本+创建提示） */}
        <DiagramMdContent content={note.content} indent onImageExpand={setZoomSrc}
          wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
        <button onClick={() => setEditing(true)}
          style={{ background: 'none', border: '1px solid var(--border)', borderRadius: 6, cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12.5, padding: '5px 12px', display: 'flex', alignItems: 'center', gap: 5 }}>
          <EditIcon size={13} /> 编辑
        </button>
      </div>

      {/* 反向链接面板（T37-C5，Obsidian 惯例：笔记底部列出引用本文的笔记） */}
      {backlinks !== null && (
        <div style={{ marginTop: 14, border: '1px solid var(--border)', borderRadius: 10, padding: '12px 16px', background: 'var(--bg-primary)' }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>
            反向链接 · {backlinks.length} 条笔记引用本文
          </div>
          {backlinks.length === 0 ? (
            <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.7 }}>
              还没有其他笔记引用本文。在别的笔记正文里写 [[笔记名]] 即可建立链接
            </div>
          ) : (
            backlinks.map((b) => (
              <button key={b.id} onClick={() => onJumpNote?.(b)}
                className="yuan-tip" data-tip={`打开笔记「${b.title}」`} aria-label={`打开笔记「${b.title}」`}
                style={{ display: 'flex', alignItems: 'center', gap: 6, width: '100%', textAlign: 'left',
                         background: 'none', border: 'none', cursor: 'pointer', padding: '5px 8px',
                         borderRadius: 6, fontSize: 12.5, color: 'var(--accent)' }}
                onMouseEnter={(e) => ((e.currentTarget as HTMLElement).style.background = 'var(--hover-bg)')}
                onMouseLeave={(e) => ((e.currentTarget as HTMLElement).style.background = 'transparent')}>
                <LinkIcon size={12} style={{ flexShrink: 0 }} /> {b.title}
              </button>
            ))
          )}
        </div>
      )}
      {zoomSrc && <ZoomableImage src={zoomSrc} onClose={() => setZoomSrc(null)} />}
    </div>
  )
}

/* 右栏阅读器：Tab（笔记 / 导图 / 大纲）+ AI 生成笔记 + 编辑 */
export default function PlanetReader({ map, note, job, onConvert, onSaveNote, onNoteChanged,
  wikiTitles, onWikiLink, onWikiCreate, onJumpNote }: {
    map: MapDetail
    note: { id: number; content: string; title: string; source: string; tags?: string; verified?: boolean } | null
    job: any
    onConvert: (mid: number) => void
    onSaveNote: (nid: number, content: string) => Promise<void>
    onNoteChanged: () => void
    wikiTitles?: Set<string>
    onWikiLink?: (name: string) => void
    onWikiCreate?: (name: string) => void
    onJumpNote?: (row: { id: number; map_id: number | null }) => void
  }) {
  const [tab, setTab] = useState<Tab>('note')
  const [tree, setTree] = useState<any>(null)
  // 导图原始文件 URL（5 秒 sse token；沙箱化防用户上传 html 读本站存储）
  const originUrl = useSecuredUrl(map.source_format === 'html' ? mapOriginUrl(map.id) : '')

  useEffect(() => {
    if (map.note_id) setTab('note')
    setTree(null)
  }, [map.id])

  useEffect(() => {
    if (tab !== 'note' && !tree) {
      getMapTree(map.id).then(setTree).catch(() => setTree(null))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, tree, map.id])

  const tabs: { key: Tab; label: string }[] = [
    { key: 'note', label: '笔记' },
    { key: 'map', label: '导图' },
    { key: 'outline', label: '大纲' },
  ]

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* 头部：标题 + 质量徽标 + AI 生成 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, paddingBottom: 10, borderBottom: '1px solid var(--border)', flexShrink: 0, flexWrap: 'wrap' }}>
        <h2 style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)', margin: 0, flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {map.title}
        </h2>
        <span style={{
          fontSize: 11, padding: '2px 10px', borderRadius: 10, flexShrink: 0,
          background: map.quality === 'full' ? 'var(--accent-light)' : 'var(--bg-tertiary)',
          color: map.quality === 'full' ? 'var(--accent)' : 'var(--text-muted)',
        }}>
          {map.quality === 'full' ? '完整层级' : map.quality === 'text-only' ? '纯文本（层级已丢失）' : '平铺文本'}
          {map.node_count ? ` · ${map.node_count} 节点` : ''}
        </span>
        <Tooltip tip={map.status === 'converting' ? '转换中...' : '把导图重写为一篇线性文章'}>
        <button onClick={() => onConvert(map.id)} disabled={map.status === 'converting' || job?.status === 'running'}
          style={{
            padding: '7px 14px', borderRadius: 8, border: 'none', cursor: 'pointer', fontSize: 13, fontWeight: 600,
            background: 'var(--accent)', color: '#fff', display: 'flex', alignItems: 'center', gap: 6, lineHeight: 1,
            opacity: map.status === 'converting' || job?.status === 'running' ? 0.6 : 1,
          }}
          aria-label="AI 生成笔记">
          {map.status === 'converting' || job?.status === 'running'
            ? <LoaderIcon size={14} style={{ animation: 'spin 0.8s linear infinite' }} />
            : <WandIcon size={14} />}
          AI 生成笔记
        </button>
        </Tooltip>
      </div>

      <JobProgress job={job} />

      {map.error && map.status === 'failed' && (
        <div style={{ fontSize: 12, color: 'var(--danger)', padding: '6px 0' }}>转换失败：{map.error}</div>
      )}

      {/* Tab 行 */}
      <div style={{ display: 'flex', gap: 4, padding: '10px 0', flexShrink: 0 }}>
        {tabs.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            style={{
              padding: '5px 14px', borderRadius: 16, border: tab === t.key ? '1px solid var(--accent)' : '1px solid var(--border)',
              background: tab === t.key ? 'var(--accent-light)' : 'transparent', cursor: 'pointer',
              color: tab === t.key ? 'var(--accent)' : 'var(--text-secondary)', fontSize: 12.5, fontWeight: tab === t.key ? 600 : 400,
              transition: 'all 0.15s',
            }}>
            {t.label}
          </button>
        ))}
      </div>

      {/* 内容区 */}
      <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
        {tab === 'note' && (
          note ? (
            <NotePane note={note}
              wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate}
              onSaveNote={onSaveNote} onNoteChanged={onNoteChanged} onJumpNote={onJumpNote} />
          ) : (
            <div style={{ textAlign: 'center', padding: '48px 20px', color: 'var(--text-muted)' }}>
              <NoteIcon size={36} style={{ opacity: 0.35, marginBottom: 10 }} />
              <div style={{ fontSize: 14, marginBottom: 6 }}>还没有笔记</div>
              <div style={{ fontSize: 12, lineHeight: 1.7, marginBottom: 14 }}>
                点击右上角「AI 生成笔记」，把这张导图重写为一篇连贯的线性文章
              </div>
              <button onClick={() => onConvert(map.id)} className="btn btn-primary btn-sm">AI 生成笔记</button>
            </div>
          )
        )}

        {tab === 'outline' && (
          tree ? <PlanetOutline tree={tree} /> : (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'center', padding: 30, color: 'var(--text-muted)', fontSize: 13 }}>
              <LoaderIcon size={14} style={{ animation: 'spin 0.8s linear infinite' }} /> 加载中...
            </div>
          )
        )}

        {tab === 'map' && (
          map.source_format === 'html' ? (
            /* 万兴 html 导出 = 自包含交互页面（原布局/配色/图片），直接渲染原文件。
               sandbox="allow-scripts"（不给 allow-same-origin）：用户上传内容以不透明源运行 */
            <iframe src={originUrl} title="导图原文件" sandbox="allow-scripts"
              style={{ width: '100%', height: '100%', border: 'none', borderRadius: 8, background: '#fff' }} />
          ) : tree ? <PlanetMapView tree={tree} /> : (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'center', padding: 30, color: 'var(--text-muted)', fontSize: 13 }}>
              <LoaderIcon size={14} style={{ animation: 'spin 0.8s linear infinite' }} /> 加载中...
            </div>
          )
        )}
      </div>

      {/* 层级提示（text-only 兜底说明） */}
      {map.quality !== 'full' && tab !== 'note' && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '8px 10px', borderTop: '1px solid var(--border)', display: 'flex', gap: 6, alignItems: 'center' }}>
          <ChevronRightIcon size={11} /> 原生 .emmx 无法恢复层级：重新导入同名 .html 导出（万兴脑图）即可获得完整层级
        </div>
      )}
      {map.warnings?.length > 0 && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '4px 10px 8px', borderTop: '1px solid var(--border-light)' }}>
          {map.warnings.map((w, i) => <div key={i}>· {w}</div>)}
        </div>
      )}
    </div>
  )
}
