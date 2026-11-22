/* SVG 安全清洗（T23-P0 2026-11-22 安全止血）：AI 生成 SVG 直渲 DOM 前剥危险面——
   事件属性 on*、javascript:/vbscript: 伪协议 href/src、<script>/foreignObject
   等可执行元素。零依赖（DOMParser + XMLSerializer，浏览器原生，项目零图标库惯例）。

   清洗失败返回空串（fail-closed：宁白屏，不放行原始 SVG）。 */

const FORBIDDEN_TAGS = ['script', 'foreignobject', 'iframe', 'object', 'embed', 'handler']
// 属性值里的空白/控制字符（javascript: 的换行混淆形态，如 java&#10;script:）
// eslint-disable-next-line no-control-regex -- 控制字符类是清洗目标本身，非误写
const CONTROL_CHARS_RE = new RegExp('[\\s\\u0000-\\u001f]+', 'g')

function sanitizeSvg(svg: string): string {
  if (!svg) return ''
  let doc: Document
  try {
    doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
  } catch {
    return ''
  }
  if (doc.querySelector('parsererror')) return ''
  // 可执行元素在 walk 里按 localName 判定移除——XML 文档里 querySelector 的
  // 标签名匹配大小写敏感（foreignobject 匹配不到 foreignObject，真机踩坑），
  // 统一 toLowerCase 比较
  const walk = (el: Element) => {
    // 先子后父：可执行元素整体移除（子元素无需再洗）
    for (const child of Array.from(el.children)) walk(child)
    if (FORBIDDEN_TAGS.includes(el.localName.toLowerCase())) { el.remove(); return }
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase()
      const val = (attr.value || '').trim().toLowerCase().replace(CONTROL_CHARS_RE, '')
      // 事件属性（onload/onclick/... 及 onbegin 等 SMIL 事件）一律剥除
      if (name.startsWith('on')) { el.removeAttribute(attr.name); continue }
      // href/xlink:href/src：javascript:/vbscript: 剥除；data: 仅放行位图
      // base64（AI 图表嵌图的常见合法用法），data:svg+xml 同样剥除
      if ((name === 'href' || name.endsWith(':href') || name === 'src') && val) {
        if (/^(javascript|vbscript):/.test(val)
            || /^data:(?!image\/(png|jpe?g|gif|webp);base64,)/.test(val)) {
          el.removeAttribute(attr.name)
        }
        continue
      }
      // style 属性：含 javascript:/expression( 剥除（CSS 里 data: 不执行脚本，保留）
      if (name === 'style' && /javascript:|expression\s*\(/i.test(attr.value)) {
        el.removeAttribute(attr.name)
      }
    }
  }
  const root = doc.documentElement
  walk(root)
  return new XMLSerializer().serializeToString(root)
}

export default sanitizeSvg
