/* 笔记编辑器（T51 换芯，2026-12-08）：CodeMirror 6 + markdown 实时装饰渲染（Obsidian 同路线）。
   存储仍纯 markdown、预览仍走 DiagramMdContent（mermaid/svg/html/wiki 芯片/ZoomableImage）——换芯不动两端。 */
import { useMemo, useRef, useState, type ChangeEvent, type ReactNode } from 'react'

/* basicSetup 必须模块级常量：@uiw/react-codemirror 的重配置 effect 依赖
   defaultBasicSetup（useCodeMirror cjs 168-175 行）——JSX 内联对象每渲染换
   身份 → 每次键入都 reconfigure extensions → autocomplete 状态字段被重置、
   补全弹层瞬间被杀（T19 实测：状态 50ms 内归 null）。 */
const NOTE_BASIC_SETUP = {
  lineNumbers: false, foldGutter: false, syntaxHighlighting: false, autocompletion: false,
  highlightActiveLine: true, highlightActiveLineGutter: false,
}
import CodeMirror, { type ReactCodeMirrorRef } from '@uiw/react-codemirror'
import { markdown } from '@codemirror/lang-markdown'
import { EditorView } from '@codemirror/view'
import {
  autocompletion, startCompletion, completionStatus, type Completion, type CompletionSource,
} from '@codemirror/autocomplete'
import { compressImage } from '../chat/imageUtils'
import { DiagramMdContent } from '../chat/DiagramBlocks'
import ZoomableImage from '../chat/ZoomableImage'
import { useTheme } from '../../contexts/ThemeContext'
import {
  BoldIcon, ItalicIcon, HeadingIcon, ListIcon, QuoteIcon, CodeIcon,
  LinkIcon, WikiIcon, ImageIcon, EyeIcon,
} from '../icons'
import { markdownDecorations } from './markdownEdit'
import './NoteEditor.css'

/* [[wiki]] 补全源：输入 [[ 自动弹列表（既有笔记标题 + 「创建新笔记」）。
   经 getProps 读最新 props——源只创建一次；若随父组件重渲换新源，
   extensions 数组变引用 → @uiw/react-codemirror 重配置 compartment，
   活跃补全当场被杀（2026-12-08 T19 实测：状态 100ms 内归 null）。 */
function wikiCompletionSource(getProps: () => {
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
}): CompletionSource {
  return (ctx) => {
    const { wikiTitles, onWikiLink, onWikiCreate } = getProps()
    const titles = wikiTitles ? [...wikiTitles] : []
    const word = ctx.matchBefore(/\[\[[^\[\]\n]*$/)
    if (!word || word.from === word.to) return null
    const raw = word.text.slice(2)
    const query = raw.toLowerCase()
    // closeBrackets 已自动补 ]]——apply 连它一起吞，防 [[名]]]] 双尾
    const insertAt = (view: EditorView, name: string) => {
      const swallow = view.state.sliceDoc(word.to, word.to + 2) === ']]' ? 2 : 0
      const insert = `[[${name}]]`
      view.dispatch({
        changes: { from: word.from, to: word.to + swallow, insert },
        selection: { anchor: word.from + insert.length },
      })
    }
    const options: Completion[] = titles
      .filter((t) => !query || t.toLowerCase().includes(query))
      .slice(0, 12)
      .map((name) => ({
        label: name, type: 'text', detail: '笔记',
        apply: (view) => { insertAt(view, name); onWikiLink?.(name) },
      }))
    if (query && !titles.some((t) => t.toLowerCase() === query)) {
      options.push({
        label: `创建笔记「${raw}」`, type: 'function',
        apply: (view) => { insertAt(view, raw); onWikiCreate?.(raw) },
      })
    }
    /* from = [[ 之后（word.from + 2）：CM6 对话框用 sliceDoc(from, to) 作
       FuzzyMatcher pattern 过滤选项——含 [[ 会让 pattern 变成 "[["、选项全被
       滤光 → 0 选项 → 对话框 null → 补全自杀（2026-12-08 最小复现实测）。
       validFor 只针对查询段，输 ] 即失效关弹层。 */
    return { from: word.from + 2, options, validFor: /^[^\[\]\n]*$/ }
  }
}

/* 键入 [[ 自动弹补全（Obsidian 手感：两字符照常输入，第二下 [ 后弹列表） */
const wikiAutoOpen = EditorView.updateListener.of((update) => {
  if (!update.docChanged || !update.view.hasFocus || update.view.composing) return
  const sel = update.state.selection.main
  if (!sel.empty) return
  const line = update.state.doc.lineAt(sel.head)
  const before = line.text.slice(0, sel.head - line.from)
  if (!/\[\[[^\[\]\n]*$/.test(before)) return
  if (completionStatus(update.state) !== 'active') startCompletion(update.view)
})

/* 粘贴/拖入图片 → compressImage（聊天同款图片单点，1024px/0.7 压缩）→ 插入 markdown */
async function insertImageFiles(view: EditorView, files: File[]): Promise<void> {
  for (const f of files) {
    try {
      const dataUrl = await compressImage(f)
      const insert = `![图片](${dataUrl})`
      const { from, to } = view.state.selection.main
      view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length } })
    } catch { /* 压缩失败跳过该图 */ }
  }
}

const imageHandlers = EditorView.domEventHandlers({
  paste: (event, view) => {
    const files = Array.from(event.clipboardData?.files ?? []).filter((f) => f.type.startsWith('image/'))
    if (!files.length) return false
    event.preventDefault()
    void insertImageFiles(view, files)
    return true
  },
  drop: (event, view) => {
    const files = Array.from(event.dataTransfer?.files ?? []).filter((f) => f.type.startsWith('image/'))
    if (!files.length) return false
    event.preventDefault()
    void insertImageFiles(view, files)
    return true
  },
})

export default function NoteEditor({ initial, onSave, onCancel, wikiTitles, onWikiLink, onWikiCreate }: {
  initial: string
  onSave: (content: string) => Promise<void>
  onCancel: () => void
  wikiTitles?: Set<string>
  onWikiLink?: (name: string) => void
  onWikiCreate?: (name: string) => void
}) {
  const [content, setContent] = useState(initial)
  const [preview, setPreview] = useState(false)
  const [saving, setSaving] = useState(false)
  // 预览图片点击放大（统一 ZoomableImage，2026-10-21 清洁2）
  const [zoomSrc, setZoomSrc] = useState<string | null>(null)
  const cmRef = useRef<ReactCodeMirrorRef>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  // 最新 props 走 ref：补全源只建一次（见 wikiCompletionSource 注释）
  const propsRef = useRef({ wikiTitles, onWikiLink, onWikiCreate })
  propsRef.current = { wikiTitles, onWikiLink, onWikiCreate }
  const wikiSource = useMemo(() => wikiCompletionSource(() => propsRef.current), [])
  const { isDark } = useTheme()

  const cmTheme = useMemo(() => EditorView.theme({
    '&': { backgroundColor: 'transparent', fontSize: '14px', color: 'var(--text-primary)' },
    '.cm-content': { fontFamily: 'inherit', lineHeight: '1.7', minHeight: '420px', padding: '12px 14px', caretColor: 'var(--text-primary)' },
    '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--text-primary)' },
    '&.cm-focused': { outline: 'none' },
    '.cm-selectionBackground, &.cm-focused .cm-selectionBackground': { backgroundColor: 'var(--accent-light)' },
    '.cm-activeLine': { backgroundColor: 'var(--hover-bg)' },
    '.cm-tooltip': { backgroundColor: 'var(--bg-input)', color: 'var(--text-primary)', border: '1px solid var(--border)', borderRadius: '8px', overflow: 'hidden' },
    '.cm-tooltip.cm-tooltip-autocomplete > ul': { fontFamily: 'inherit', maxHeight: '260px' },
    '.cm-tooltip.cm-tooltip-autocomplete > ul > li': { padding: '4px 10px' },
    '.cm-tooltip.cm-tooltip-autocomplete > ul > li[aria-selected]': { backgroundColor: 'var(--accent-light)', color: 'var(--accent)' },
    '.cm-completionDetail': { color: 'var(--text-muted)' },
  }, { dark: isDark }), [isDark])

  const extensions = useMemo(() => [
    markdown(),
    EditorView.lineWrapping,
    markdownDecorations,
    autocompletion({ override: [wikiSource], activateOnTyping: false }),
    wikiAutoOpen,
    imageHandlers,
    cmTheme,
  ], [wikiSource, cmTheme])

  const view = () => cmRef.current?.view

  /* ---- 工具栏动作 ---- */
  const wrap = (before: string, after: string, placeholder = '') => {
    const v = view()
    if (!v) return
    const { state } = v
    const { from, to } = state.selection.main
    const text = state.sliceDoc(from, to) || placeholder
    const insert = before + text + after
    v.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length } })
    v.focus()
  }

  const toggleLinePrefix = (prefix: string, markerRe: RegExp) => {
    const v = view()
    if (!v) return
    const { state } = v
    const { from, to } = state.selection.main
    const startLine = state.doc.lineAt(from)
    const endLine = state.doc.lineAt(to)
    const changes: Array<{ from: number; to: number; insert: string }> = []
    for (let n = startLine.number; n <= endLine.number; n++) {
      const line = state.doc.line(n)
      const m = line.text.match(markerRe)
      if (m) changes.push({ from: line.from, to: line.from + m[0].length, insert: '' })
      else changes.push({ from: line.from, to: line.from, insert: prefix })
    }
    v.dispatch({ changes })
    v.focus()
  }

  const toggleCodeBlock = () => {
    const v = view()
    if (!v) return
    const { state } = v
    const { from, to } = state.selection.main
    const sel = state.sliceDoc(from, to)
    if (sel.includes('\n')) {
      const insert = '```\n' + sel + '\n```'
      v.dispatch({ changes: { from, to, insert }, selection: { anchor: from + 4 } })
    } else {
      wrap('`', '`')
    }
  }

  const insertLink = () => {
    const v = view()
    if (!v) return
    const { state } = v
    const { from, to } = state.selection.main
    const sel = state.sliceDoc(from, to)
    if (sel) {
      wrap('[', '](url)')
    } else {
      const insert = '[文字](url)'
      v.dispatch({ changes: { from, to, insert }, selection: { anchor: from + 5, head: from + 8 } })
      v.focus()
    }
  }

  const onPickImage = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    e.target.value = '' // 允许同文件重复选
    const v = view()
    if (v && files.length) await insertImageFiles(v, files)
  }

  const tool = (title: string, onClick: () => void, icon: ReactNode) => (
    <button type="button" className="ne-btn" title={title} onClick={onClick}>{icon}</button>
  )

  return (
    <>
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div className="note-editor-bar">
        {tool('加粗', () => wrap('**', '**', '加粗文字'), <BoldIcon size={15} />)}
        {tool('斜体', () => wrap('*', '*', '斜体文字'), <ItalicIcon size={15} />)}
        {tool('标题', () => toggleLinePrefix('## ', /^(#{1,6})[ \t]/), <HeadingIcon size={15} />)}
        <span className="ne-sep" />
        {tool('列表', () => toggleLinePrefix('- ', /^[-*+][ \t]/), <ListIcon size={15} />)}
        {tool('引用', () => toggleLinePrefix('> ', /^>[ \t]?/), <QuoteIcon size={15} />)}
        {tool('代码块', toggleCodeBlock, <CodeIcon size={15} />)}
        <span className="ne-sep" />
        {tool('链接', insertLink, <LinkIcon size={15} />)}
        {tool('双链 [[笔记]]', () => wrap('[[', ']]', '笔记名'), <WikiIcon size={15} />)}
        {tool('插入图片', () => fileRef.current?.click(), <ImageIcon size={15} />)}
        <div style={{ flex: 1 }} />
        <button onClick={() => setPreview(!preview)} className="btn btn-outline btn-sm" title={preview ? '返回编辑' : '渲染预览'}>
          <EyeIcon size={14} /> {preview ? '编辑' : '预览'}
        </button>
        <button onClick={onCancel} className="btn btn-outline btn-sm">取消</button>
        <button disabled={saving} className="btn btn-primary btn-sm"
          onClick={async () => { setSaving(true); try { await onSave(content) } finally { setSaving(false) } }}>
          {saving ? '保存中...' : '保存'}
        </button>
      </div>
      {preview ? (
        <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: '14px 18px', background: 'var(--bg-primary)' }}>
          {/* T32（2026-12-02）：分段渲染——笔记内 mermaid/svg/html 图块与消息同口径直渲；
              T37-C5：预览同样识别 [[wiki 链接]] */}
          <DiagramMdContent content={content} indent onImageExpand={setZoomSrc}
            wikiTitles={wikiTitles} onWikiLink={onWikiLink} onWikiCreate={onWikiCreate} />
        </div>
      ) : (
        <div className="note-editor-shell">
          <CodeMirror ref={cmRef} value={content} onChange={setContent} autoFocus
            height="auto" extensions={extensions}
            basicSetup={NOTE_BASIC_SETUP} />
        </div>
      )}
      <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={onPickImage} />
    </div>
    {zoomSrc && <ZoomableImage src={zoomSrc} onClose={() => setZoomSrc(null)} />}
    </>
  )
}
