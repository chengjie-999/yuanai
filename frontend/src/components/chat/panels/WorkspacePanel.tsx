/* 工作台文件浏览器（T26，2026-11-23）：网页看本机工作台三区——
   ① 智能体记忆文件（脱敏只读）② 代码监控本机版 ③ 成品文件。
   顶部工作目录条：显示/切换 CC 工作目录（web↔本地 cc_config.json 同步热生效）。
   公共/私有资源区分：本面板只呈现用户私有面（本机绑定设备的数据）；
   平台内置示例不进白名单（agent/workspace.py 目录白名单口径）。 */
import { useEffect, useState } from 'react'
import { workspaceCall } from '../../../api'

type TabKey = 'memory' | 'git' | 'artifacts'

const TABS: { key: TabKey; label: string }[] = [
  { key: 'memory', label: '智能体文件' },
  { key: 'git', label: '代码监控' },
  { key: 'artifacts', label: '成品文件' },
]

export default function WorkspacePanel() {
  const [tab, setTab] = useState<TabKey>('memory')
  const [info, setInfo] = useState<any>(null)
  const [tree, setTree] = useState<any>(null)
  const [git, setGit] = useState<any>(null)
  const [preview, setPreview] = useState<any>(null)
  const [err, setErr] = useState('')
  const [dirInput, setDirInput] = useState('')
  const [busy, setBusy] = useState(false)

  const load = async () => {
    setErr('')
    setBusy(true)
    try {
      const [i, t] = await Promise.all([
        workspaceCall('info'),
        workspaceCall('tree'),
      ])
      setInfo(i)
      setTree(t)
      setGit(t.git)
    } catch (e: any) {
      setErr(e?.detail || e?.message || '加载失败')
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => { load() }, [])

  const changeDir = async (path?: string) => {
    setBusy(true)
    try {
      const r = await workspaceCall(path === undefined ? 'pick_dir' : 'set_dir',
                                    path === undefined ? {} : { path })
      setErr(r.detail ? '' : '')
      if (!r.ok) setErr(r.detail || '切换失败')
      setDirInput('')
      await load()
    } catch (e: any) {
      setErr(e?.detail || '切换失败')
    } finally {
      setBusy(false)
    }
  }

  const openFile = async (kind: string, path: string) => {
    setPreview({ loading: true, kind, path })
    try {
      const r = await workspaceCall('file', { kind, path })
      setPreview(r)
    } catch (e: any) {
      setPreview({ error: e?.detail || '读取失败' })
    }
  }

  const label: React.CSSProperties = { fontSize: 12.5, fontWeight: 600, color: 'var(--text-primary)' }
  const hint: React.CSSProperties = { fontSize: 11, color: 'var(--text-muted)' }
  const box: React.CSSProperties = { flex: 1, overflow: 'auto', padding: '10px 14px' }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', background: 'var(--bg-secondary)' }}>
      {/* 工作目录条 */}
      <div style={{ padding: '10px 14px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-primary)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span style={label}>工作目录</span>
          <span style={{ ...hint, fontFamily: 'monospace', fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1, minWidth: 120 }}>
            {info?.project_dir || '加载中…'}
          </span>
          <span style={{ fontSize: 10.5, color: 'var(--text-muted)', flexShrink: 0 }}>
            {info?.source === '自定义' ? '自定义' : '默认'}
          </span>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
          <input value={dirInput} onChange={(e) => setDirInput(e.target.value)}
            placeholder="输入目录路径（如 D:\projects）"
            style={{ flex: 1, minWidth: 140, padding: '5px 10px', borderRadius: 6, fontSize: 12,
                     border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-primary)' }} />
          <button onClick={() => { if (dirInput.trim()) changeDir(dirInput.trim()) }} disabled={busy}
            style={{ padding: '5px 14px', borderRadius: 6, border: 'none', background: 'var(--accent)', color: '#fff', fontSize: 12, fontWeight: 600, cursor: busy ? 'not-allowed' : 'pointer', opacity: busy ? 0.6 : 1 }}>
            切换
          </button>
          <button onClick={() => changeDir()} disabled={busy}
            style={{ padding: '5px 14px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-primary)', fontSize: 12, cursor: busy ? 'not-allowed' : 'pointer' }}>
            选择文件夹…
          </button>
        </div>
      </div>

      {/* 三 tab */}
      <div style={{ display: 'flex', gap: 4, padding: '8px 14px 0', background: 'var(--bg-primary)', borderBottom: '1px solid var(--border-light)' }}>
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            style={{ border: 'none', cursor: 'pointer', padding: '6px 14px', borderRadius: '8px 8px 0 0', fontSize: 12.5, fontWeight: 600,
                     background: tab === t.key ? 'var(--bg-secondary)' : 'transparent',
                     color: tab === t.key ? 'var(--accent)' : 'var(--text-secondary)' }}>
            {t.label}
          </button>
        ))}
      </div>

      {err && <div style={{ padding: '8px 14px', fontSize: 12, color: 'var(--danger)', background: 'var(--danger-soft)' }}>{err}</div>}
      {busy && !tree && <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>连接本机…</div>}

      {tab === 'memory' && tree && (
        <div style={box}>
          {(tree.memory || []).map((f: any) => (
            <div key={f.name} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '9px 10px', borderBottom: '1px solid var(--border-light)', cursor: f.exists ? 'pointer' : 'default' }}
              onClick={() => f.exists && openFile('memory', f.name)}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 12.5, color: 'var(--text-primary)', fontWeight: 600 }}>{f.name}</div>
                <div style={hint}>{f.note}{f.exists ? ` · ${(f.size / 1024).toFixed(1)}KB` : ' · 尚未生成（Agent 运行后自动创建）'}</div>
              </div>
            </div>
          ))}
          {preview && (
            <div style={{ marginTop: 10, padding: 10, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg-tertiary)' }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6 }}>{preview.path}（敏感字段已脱敏）</div>
              {preview.loading ? <div style={hint}>读取中…</div>
                : preview.error ? <div style={{ color: 'var(--danger)', fontSize: 12 }}>{preview.error}</div>
                : <pre style={{ margin: 0, fontSize: 11, color: 'var(--text-primary)', whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 280, overflow: 'auto' }}>
                    {JSON.stringify(preview.content, null, 2)}</pre>}
            </div>
          )}
        </div>
      )}

      {tab === 'git' && (
        <div style={box}>
          {!git ? <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>加载中…</div>
            : !git.has_git ? (
              <div style={{ padding: 20, textAlign: 'center' }}>
                <div style={{ fontSize: 13, color: 'var(--text-primary)', fontWeight: 600 }}>当前工作目录不是 git 仓库</div>
                <div style={{ ...hint, marginTop: 6 }}>{git.detail}</div>
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
                  <span style={hint}>分支 <b style={{ color: 'var(--accent)' }}>{git.branch}</b></span>
                  <span style={hint}>文件 {git.total_files} 个</span>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 14 }}>
                  {(git.file_dist || []).slice(0, 10).map((d: any) => (
                    <span key={d.ext} style={{ fontSize: 11, padding: '2px 8px', borderRadius: 999, background: 'var(--bg-tertiary)', color: 'var(--text-secondary)' }}>
                      {d.ext} · {d.count}
                    </span>
                  ))}
                </div>
                {(git.commits || []).map((c: any) => (
                  <div key={c.hash} style={{ padding: '7px 0', borderBottom: '1px solid var(--border-light)', display: 'flex', gap: 10, alignItems: 'baseline' }}>
                    <span style={{ fontFamily: 'monospace', fontSize: 11, color: 'var(--accent)', flexShrink: 0 }}>{c.hash}</span>
                    <span style={{ flex: 1, fontSize: 12.5, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.subject}</span>
                    <span style={{ ...hint, flexShrink: 0 }}>{c.date} · {c.author}</span>
                  </div>
                ))}
              </>
            )}
        </div>
      )}

      {tab === 'artifacts' && tree && (
        <div style={box}>
          <div style={{ ...hint, marginBottom: 8 }}>本机 data/ 产物（analysis 看板 · downloads 下载 · logs 日志）——全部为你本机私有资源</div>
          {(tree.artifacts || []).map((f: any) => (
            <div key={f.name} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '9px 10px', borderBottom: '1px solid var(--border-light)', cursor: 'pointer' }}
              onClick={() => openFile('artifact', f.name)}>
              <span style={{ fontSize: 12.5, color: 'var(--text-primary)', fontWeight: 600, flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'flex', alignItems: 'center', gap: 6 }}>
                {f.is_dir && (
                  <svg width={12} height={12} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ color: 'var(--accent)', flexShrink: 0 }}>
                    <path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
                  </svg>
                )}
                {f.name}{f.is_dir ? '/' : ''}
              </span>
              {!f.is_dir && <span style={hint}>{(f.size / 1024).toFixed(1)}KB</span>}
            </div>
          ))}
          {preview && preview.kind === 'artifact' && (
            <div style={{ marginTop: 10, padding: 10, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg-tertiary)' }}>
              {preview.loading ? <div style={hint}>读取中…</div>
                : preview.error ? <div style={{ color: 'var(--danger)', fontSize: 12 }}>{preview.error}</div>
                : preview.detail ? <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{preview.detail}</div>
                : <pre style={{ margin: 0, fontSize: 11, color: 'var(--text-primary)', whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 300, overflow: 'auto' }}>{preview.content}</pre>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
