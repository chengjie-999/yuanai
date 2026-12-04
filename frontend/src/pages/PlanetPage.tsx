import { useCallback, useEffect, useMemo, useState } from 'react'
import Tooltip from '../components/common/Tooltip'
import { Link } from 'react-router-dom'
import {
  listPlanets, createPlanet, deletePlanet, getMap, getNote, deleteMap,
  convertMap, saveNote, listNotes, createNote,
} from '../api/planet'
import PlanetTree from '../components/planet/PlanetTree'
import PlanetReader, { NotePane } from '../components/planet/PlanetReader'
import ImportDialog from '../components/planet/ImportDialog'
import Starfield from '../components/planet/Starfield'
import CandidatePanel from '../components/planet/CandidatePanel'
import { API_BASE, authHeaders } from '../api'
import { usePlanetJob } from '../components/planet/ConvertProgress'
import { ArrowLeftIcon, GalaxyIcon, MenuIcon } from '../components/icons'
import { useIsMobile } from '../hooks/useIsMobile'

/* ============================================================
   知识星球 — /chat/planet（用户个人三级知识库）
   左：星球 → 导图 → 笔记 三级树 + 检索；右：笔记/导图/大纲阅读器
   ============================================================ */

export default function PlanetPage({ onClose, hideBack }: { onClose?: () => void; hideBack?: boolean } = {}, ) {
  // vault 同步徽标：轮询 /admin/agent-status 取本用户绑定 Agent 的 vault_sync 状态
  const [vaultStatus, setVaultStatus] = useState<{ label: string; tip: string; tone: string } | null>(null)
  useEffect(() => {
    let alive = true
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/admin/agent-status`, {
          headers: authHeaders(),
        })
        if (!res.ok || !alive) return
        const agents = await res.json()
        const info = (agents || []).find((a: any) => a.vault_sync && Object.keys(a.vault_sync).length > 0)
        if (!info || !alive) { setVaultStatus(null); return }
        const vs = info.vault_sync
        if (vs.event === 'baseline') {
          setVaultStatus({ label: `已同步 ${vs.downloaded ?? 0} 篇`, tip: '冷启动基线完成：云端笔记已下载到 vault', tone: 'var(--success)' })
        } else if (vs.event === 'sync') {
          const parts = []
          if (vs.uploaded) parts.push(`上传 ${vs.uploaded}`)
          if (vs.downloaded) parts.push(`下载 ${vs.downloaded}`)
          if (vs.conflicts) parts.push(`冲突 ${vs.conflicts}`)
          if (vs.images_not_uploaded) parts.push(`图片未上行 ${vs.images_not_uploaded}`)
          setVaultStatus({ label: parts.join(' · ') || '同步中', tip: 'Obsidian vault ↔ 知识星球 双向同步', tone: vs.conflicts ? 'var(--danger)' : 'var(--success)' })
        }
      } catch { if (alive) setVaultStatus(null) }
    }
    poll()
    const t = setInterval(poll, 15000)
    return () => { alive = false; clearInterval(t) }
  }, [])
  const [planets, setPlanets] = useState<any[]>([])
  const [selectedPid, setSelectedPid] = useState<number | null>(null)
  const [map, setMap] = useState<any | null>(null)
  const [note, setNote] = useState<any | null>(null)
  const [importPid, setImportPid] = useState<number | null>(null)
  const [jobId, setJobId] = useState<number | null>(null)
  const [notice, setNotice] = useState('')
  // P5 移动响应式：≤768px 侧栏抽屉化（ChatPage 侧栏同款交互）
  const isMobile = useIsMobile()
  const [treeOpen, setTreeOpen] = useState(false)

  const refreshPlanets = useCallback(async () => {
    try { setPlanets(await listPlanets()) } catch (e: any) { setNotice(e.message || '加载失败') }
  }, [])

  useEffect(() => { refreshPlanets() }, [refreshPlanets])

  // T37-C5 wiki 链接：全部笔记标题集（跳转解析 + 无匹配「创建」提示判定）
  const [allNotes, setAllNotes] = useState<any[]>([])
  const refreshAllNotes = useCallback(async () => {
    try { setAllNotes(await listNotes()) } catch { /* 忽略 */ }
  }, [])
  useEffect(() => { refreshAllNotes() }, [refreshAllNotes])
  const wikiTitles = useMemo(() => new Set(allNotes.map((n) => n.title)), [allNotes])

  // 任务完成时刷新列表与当前导图
  const job = usePlanetJob(jobId, async (j: any) => {
    if (j.job_type === 'import' || j.job_type === 'convert') {
      await refreshPlanets()
      if (map) { const m: any = await getMap(map.id); setMap(m); if (m.note_id) loadNote(m.note_id) }
    }
  })

  const loadNote = async (nid: number) => {
    try { setNote(await getNote(nid)) } catch { setNote(null) }
  }

  const handleSelectPlanet = (pid: number) => {
    setSelectedPid(pid)
    setMap(null); setNote(null)
    if (isMobile) setTreeOpen(false)  // 移动端选中即收起抽屉
  }

  const handleSelectMap = async (mid: number) => {
    try {
      const m: any = await getMap(mid)
      setMap(m)
      setSelectedPid(m.planet_id)
      if (m.note_id) await loadNote(m.note_id)
      else setNote(null)
      if (isMobile) setTreeOpen(false)
    } catch (e: any) { setNotice(e.message || '加载导图失败') }
  }

  const handleSelectNote = async (nid: number) => {
    // T37-C5：自由笔记（无导图）→ 自由笔记面板；导图笔记 → 切对应导图
    const row = allNotes.find((x) => x.id === nid)
    if (row && !row.map_id) { jumpNote(row); return }
    await loadNote(nid)
    if (isMobile) setTreeOpen(false)
  }

  /* T37-C5：wiki 跳转——导图笔记切导图（笔记随导图加载），自由笔记开面板 */
  const jumpNote = (row: { id: number; map_id: number | null; planet_id?: number }) => {
    if (row.map_id) { void handleSelectMap(row.map_id); return }
    setSelectedPid(row.planet_id ?? null)
    setMap(null)
    void loadNote(row.id)
    if (isMobile) setTreeOpen(false)
  }

  const handleWikiLink = (name: string) => {
    const n = allNotes.find((x) => x.title === name)
    if (n) jumpNote(n)
  }

  /* T37-C5：wiki 无匹配「创建」——在收件箱建同名自由笔记并打开 */
  const handleWikiCreate = async (name: string) => {
    try {
      await createNote(0, '', name)
      setNotice(`已在「收件箱」创建笔记「${name}」`)
      await Promise.all([refreshPlanets(), refreshAllNotes()])
      const created = (await listNotes()).find((x: any) => x.title === name)
      if (created) jumpNote(created)
    } catch (e: any) { setNotice(e.message || '创建失败') }
  }

  const handleCreatePlanet = async () => {
    const name = window.prompt('星球名称（如「Python 学习」）')
    if (!name?.trim()) return
    try {
      await createPlanet(name.trim())
      await refreshPlanets()
    } catch (e: any) { setNotice(e.message || '创建失败') }
  }

  const handleDeletePlanet = async (pid: number) => {
    const p = planets.find((x) => x.id === pid)
    if (!window.confirm(`删除星球「${p?.name}」？其下所有导图、笔记将一并删除。`)) return
    try {
      await deletePlanet(pid)
      if (selectedPid === pid) { setSelectedPid(null); setMap(null); setNote(null) }
      await refreshPlanets()
    } catch (e: any) { setNotice(e.message || '删除失败') }
  }

  const handleDeleteMap = async (mid: number) => {
    if (!window.confirm('删除这张导图？其笔记将一并删除。')) return
    try {
      await deleteMap(mid)
      if (map?.id === mid) { setMap(null); setNote(null) }
      await refreshPlanets()
    } catch (e: any) { setNotice(e.message || '删除失败') }
  }

  const handleConvert = async (mid: number) => {
    try {
      const res: any = await convertMap(mid)
      setJobId(res.job_id)
      setMap({ ...map, status: 'converting' })
    } catch (e: any) { setNotice(e.message || '启动转换失败') }
  }

  const handleSaveNote = async (nid: number, content: string) => {
    await saveNote(nid, content)
  }

  return (
    <div style={{ height: '100%', position: 'relative', background: 'var(--bg-secondary)' }}>
      {/* 星空背景（Canvas 粒子，明暗自适应） */}
      <Starfield />

      <div style={{ position: 'relative', zIndex: 1, height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Header（同 Agent 页面模板） */}
      <div style={{
        padding: '8px 12px', background: 'var(--header-bg)', borderBottom: '1px solid var(--border)',
        display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
      }}>
        {isMobile && (
          <button onClick={() => setTreeOpen((o) => !o)} className="yuan-tip"
            data-tip="星球目录" aria-label="星球目录"
            style={{
              background: 'none', border: 'none', cursor: 'pointer', padding: 6, flexShrink: 0,
              color: treeOpen ? 'var(--accent)' : 'var(--text-secondary)', display: 'flex', lineHeight: 1,
            }}>
            <MenuIcon size={18} />
          </button>
        )}
        {hideBack ? null : onClose ? (
        <button onClick={onClose} style={{
          fontSize: 12, color: 'var(--text-secondary)', textDecoration: 'none',
          padding: '4px 8px', borderRadius: 6, border: '1px solid var(--border)',
          flexShrink: 0, display: 'flex', alignItems: 'center', gap: 4, lineHeight: 1,
          background: 'transparent', cursor: 'pointer',
        }}><ArrowLeftIcon size={12} /> 返回对话</button>
      ) : (
        <Link to="/chat" style={{
          fontSize: 12, color: 'var(--text-secondary)', textDecoration: 'none',
          padding: '4px 8px', borderRadius: 6, border: '1px solid var(--border)',
          flexShrink: 0, display: 'flex', alignItems: 'center', gap: 4, lineHeight: 1,
        }}><ArrowLeftIcon size={12} /> 返回</Link>
      )}
        <span style={{ lineHeight: 1, color: 'var(--accent)', display: 'flex' }}><GalaxyIcon size={19} /></span>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--accent)' }}>知识星球</div>
          {!isMobile && (
            <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>银河 · 恒星 · 行星 —— 导图一键改写为文章</div>
          )}
        </div>
        <div style={{ flex: 1 }} />
        {vaultStatus && (
          <Tooltip tip={vaultStatus.tip}><span aria-label={vaultStatus.tip}
            style={{
              fontSize: 11, fontWeight: 600, padding: '3px 10px', borderRadius: 12,
              color: vaultStatus.tone, border: `1px solid ${vaultStatus.tone}`,
              background: 'var(--bg-primary)', whiteSpace: 'nowrap',
            }}>
            {vaultStatus.label}
          </span></Tooltip>
        )}
      </div>

      {notice && (
        <div style={{ padding: '6px 16px', fontSize: 12, color: 'var(--danger)', background: 'var(--bg-primary)', borderBottom: '1px solid var(--border)' }}>
          {notice}
        </div>
      )}

      {/* 主体双栏（背景透明，透出星空）；移动端侧栏变抽屉（P5） */}
      <div style={{ flex: 1, minHeight: 0, display: 'flex', position: 'relative' }}>
        {isMobile && treeOpen && (
          <div onClick={() => setTreeOpen(false)}
            style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, zIndex: 20, background: 'rgba(0,0,0,0.4)' }} />
        )}
        <div style={isMobile ? {
          position: 'absolute', left: 0, top: 0, bottom: 0, zIndex: 30,
          width: 'min(300px, 85vw)', borderRight: '1px solid var(--border)',
          padding: '12px 10px', overflow: 'hidden',
          display: 'flex', flexDirection: 'column',
          background: 'var(--bg-secondary)', boxShadow: 'var(--shadow-md)',
          transform: treeOpen ? 'translateX(0)' : 'translateX(-100%)',
          transition: 'transform 0.25s ease',
        } : {
          width: 280, flexShrink: 0, borderRight: '1px solid var(--border)',
          padding: '12px 10px', overflow: 'hidden',
          display: 'flex', flexDirection: 'column',
        }}>
          <PlanetTree
            planets={planets}
            selectedPid={selectedPid}
            selectedMid={map?.id || null}
            selectedNoteId={note?.id || null}
            onSelectPlanet={handleSelectPlanet}
            onSelectMap={handleSelectMap}
            onSelectNote={handleSelectNote}
            onCreatePlanet={handleCreatePlanet}
            onImport={(pid) => setImportPid(pid)}
            onDeletePlanet={handleDeletePlanet}
            onDeleteMap={handleDeleteMap}
            onRefresh={refreshPlanets}
          />
        </div>
        <div style={{ flex: 1, minWidth: 0, padding: isMobile ? '12px 10px' : '14px 18px', overflow: 'hidden' }}>
          {map ? (
            <PlanetReader
              map={map}
              note={note}
              job={job}
              onConvert={handleConvert}
              onSaveNote={handleSaveNote}
              onNoteChanged={() => { if (note) loadNote(note.id) }}
              wikiTitles={wikiTitles}
              onWikiLink={handleWikiLink}
              onWikiCreate={handleWikiCreate}
              onJumpNote={jumpNote}
            />
          ) : note ? (
            /* T37-C5：自由笔记面板（wiki 创建 / 树点击的无导图笔记） */
            <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, paddingBottom: 10, borderBottom: '1px solid var(--border)', flexShrink: 0 }}>
                <button onClick={() => setNote(null)} aria-label="关闭笔记"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 4, color: 'var(--text-secondary)', display: 'flex', lineHeight: 1 }}>
                  <ArrowLeftIcon size={14} />
                </button>
                <h2 style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)', margin: 0, flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {note.title}
                </h2>
                <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>自由笔记</span>
              </div>
              <div style={{ flex: 1, overflow: 'auto', minHeight: 0, paddingTop: 12 }}>
                <NotePane note={note}
                  wikiTitles={wikiTitles}
                  onWikiLink={handleWikiLink}
                  onWikiCreate={handleWikiCreate}
                  onSaveNote={handleSaveNote}
                  onNoteChanged={() => { if (note) loadNote(note.id) }}
                  onJumpNote={jumpNote} />
              </div>
            </div>
          ) : (
            <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 14, overflowY: 'auto' }}>
              {/* 对话沉淀候选区（T6-P1）：AI 提议、人确认——写回提案制入口；
                  T37-C5：候选里的 [[wiki 链接]] 同样可跳转 */}
              <CandidatePanel onChanged={refreshPlanets}
                wikiTitles={wikiTitles}
                onWikiLink={handleWikiLink}
                onWikiCreate={handleWikiCreate} />
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8, color: 'var(--text-muted)', padding: '20px 0' }}>
                <GalaxyIcon size={46} style={{ opacity: 0.45, color: 'var(--accent)' }} />
                <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>知识星球</div>
                <div style={{ fontSize: 13, lineHeight: 1.8, textAlign: 'center' }}>
                  把万兴脑图的整个文件夹拖进来，自动归星并择优解析<br />
                  再用 AI 把导图重写为一篇连贯的线性笔记
                </div>
                {planets.length > 0 && selectedPid && (
                  <button onClick={() => setImportPid(selectedPid)} className="btn btn-primary btn-sm" style={{ marginTop: 8 }}>
                    导入导图
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {importPid !== null && (
        <ImportDialog pid={importPid}
          onClose={() => setImportPid(null)}
          onImported={refreshPlanets} />
      )}
      </div>
    </div>
  )
}
