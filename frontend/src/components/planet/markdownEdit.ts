/* T51（2026-12-08）：markdown 实时装饰渲染——纯函数计算装饰区间 + CM6 ViewPlugin。
   纯函数与 CM 解耦（只吃行文本出区间），可独立验证；样式类见 NoteEditor.css（全部 CSS 变量）。 */
import { ViewPlugin, Decoration, EditorView, type DecorationSet, type ViewUpdate } from '@codemirror/view'
import { RangeSetBuilder } from '@codemirror/state'

export interface MdRange { from: number; to: number; cls: string }

/* ---- 行级模式（纯函数区） ---- */
const HEADING_RE = /^(#{1,6})[ \t]+\S/
const HR_RE = /^[ \t]*((?:-{3,})|(?:\*{3,})|(?:_{3,}))[ \t]*$/
const QUOTE_RE = /^(>[ \t]?)+/
const LIST_RE = /^([ \t]*)([-*+]|\d+[.)])[ \t]+/
const FENCE_RE = /^[ \t]*(`{3,}|~{3,})/

/* 内联模式优先级：行内代码 → wiki 链接 → 图片 → 链接 → 粗体 → 删除线 → 斜体 */
const INLINE_PATTERNS: Array<{ re: RegExp; cls: string }> = [
  { re: /`([^`\n]+)`/g, cls: 'cm-md-inline-code' },
  { re: /\[\[([^\[\]\n]+)\]\]/g, cls: 'cm-md-wiki' },
  { re: /!\[[^\[\]\n]*\]\([^()\s\n]+\)/g, cls: 'cm-md-image' },
  { re: /\[([^\[\]\n]+)\]\([^()\s\n]+\)/g, cls: 'cm-md-link' },
  { re: /\*\*([^*\n]+?)\*\*/g, cls: 'cm-md-bold' },
  { re: /~~([^~\n]+?)~~/g, cls: 'cm-md-strikethrough' },
  /* 斜体内容最少 2 字：防 `**粗体**和*斜体*` 里跨粗体闭合星的 `*和*` 误匹配
     （会抢走斜体开头星、遮蔽真斜体；装饰层取舍，单字斜体 *a* 不渲染） */
  { re: /\*([^\s*][^*\n]+?)\*/g, cls: 'cm-md-italic' },
]

type Span = { from: number; to: number }

function overlaps(from: number, to: number, spans: Span[]): boolean {
  return spans.some((s) => from < s.to && to > s.from)
}

export function computeInlineDecorations(line: string, base: number): MdRange[] {
  const out: MdRange[] = []
  const spans: Span[] = []
  for (const { re, cls } of INLINE_PATTERNS) {
    for (const m of line.matchAll(re)) {
      const from = base + (m.index ?? 0)
      const to = from + m[0].length
      if (!overlaps(from, to, spans)) {
        spans.push({ from, to })
        out.push({ from, to, cls })
      }
    }
  }
  return out
}

/** 多行 markdown → 装饰区间（from/to 为绝对文档偏移）。startPos=首行行首偏移。 */
export function computeLineDecorations(lines: string[], startPos: number): MdRange[] {
  const out: MdRange[] = []
  let pos = startPos
  let inFence = false
  for (const line of lines) {
    const len = line.length
    const fence = line.match(FENCE_RE)
    if (fence) {
      out.push({ from: pos, to: pos + len, cls: 'cm-md-codeblock' })
      inFence = !inFence
    } else if (inFence) {
      out.push({ from: pos, to: pos + len, cls: 'cm-md-codeblock' })
    } else if (HEADING_RE.test(line)) {
      const level = line.match(/^(#{1,6})/)![1].length
      out.push({ from: pos, to: pos + len, cls: `cm-md-heading cm-md-h${level}` })
    } else if (HR_RE.test(line)) {
      out.push({ from: pos, to: pos + len, cls: 'cm-md-hr' })
    } else {
      const q = line.match(QUOTE_RE)
      if (q) out.push({ from: pos, to: pos + q[0].length, cls: 'cm-md-quote-mark' })
      const l = line.match(LIST_RE)
      if (l) out.push({ from: pos + l[1].length, to: pos + l[1].length + l[2].length, cls: 'cm-md-list-mark' })
      out.push(...computeInlineDecorations(line, pos))
    }
    pos += len + 1 // +1 = 换行符
  }
  return out
}

/* ---- CM6 ViewPlugin：可见区重建装饰（docChanged/viewportChanged 触发） ---- */
function buildDecorations(view: EditorView): DecorationSet {
  const builder = new RangeSetBuilder<Decoration>()
  const doc = view.state.doc
  for (const range of view.visibleRanges) {
    if (range.from >= range.to) continue
    const startLine = doc.lineAt(range.from)
    const endLine = doc.lineAt(Math.min(range.to, doc.length))
    const lines: string[] = []
    for (let n = startLine.number; n <= endLine.number; n++) lines.push(doc.line(n).text)
    for (const d of computeLineDecorations(lines, startLine.from)) {
      if (d.from < d.to) builder.add(d.from, d.to, Decoration.mark({ class: d.cls }))
    }
  }
  return builder.finish()
}

export const markdownDecorations = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet
    constructor(view: EditorView) {
      this.decorations = buildDecorations(view)
    }
    update(update: ViewUpdate) {
      if (update.docChanged || update.viewportChanged) this.decorations = buildDecorations(update.view)
    }
  },
  { decorations: (v) => v.decorations },
)
