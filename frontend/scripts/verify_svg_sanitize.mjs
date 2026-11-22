/**
 * SVG sanitize 真机验证（T23-P0，2026-11-22）——真实浏览器 DOM 里跑攻击场景：
 * 用 typescript.transpileModule 把 src/components/chat/svgSanitize.ts 转 JS
 * 内联注入本机 Edge 执行，断言事件属性/伪协议/可执行元素被剥、合法内容保留。
 *
 * 用法：node scripts/verify_svg_sanitize.mjs
 */
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import puppeteer from 'puppeteer-core'

const __dirname = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(
  join(__dirname, '..', 'src', 'components', 'chat', 'svgSanitize.ts'), 'utf8')
const js = ts.transpileModule(src, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
}).outputText.replace(/export default sanitizeSvg;?/, '')

const EDGE = [
  process.env.EDGE_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
].find((p) => p)

const CASES = [
  {
    name: '① 事件属性剥除',
    svg: '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><circle onmouseover="alert(2)" r="5"/></svg>',
    // 断言（在页面内执行）：
    ok: `(r) => !/onload|onmouseover/i.test(r) && r.includes('<circle')`,
  },
  {
    name: '② javascript:/vbscript: 伪协议剥除（href/xlink:href/src）',
    // 实体编码换行 = 真实混淆形态（裸换行是非法 XML，DOMParser 直接 fail-closed）
    svg: '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><a href="javascript:alert(1)"><text>x</text></a><a xlink:href="java&#10;script:alert(2)"><text>y</text></a></svg>',
    ok: `(r) => !/javascript:|vbscript:/i.test(r) && r.includes('<a')`,
  },
  {
    name: '③ script/foreignObject/handler 元素删除',
    svg: '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><foreignObject><div xmlns="http://www.w3.org/1999/xhtml"><script>alert(2)</script></div></foreignObject><circle r="3"/></svg>',
    ok: `(r) => !/<script|<foreignObject|<handler/i.test(r) && r.includes('<circle')`,
  },
  {
    name: '④ style 含 javascript:/expression( 剥除',
    svg: '<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:red;background:url(javascript:alert(1))"/></svg>',
    ok: `(r) => !/javascript:|expression\\s*\\(/i.test(r)`,
  },
  {
    name: '⑤ data: 白名单（png base64 保留、svg+xml 剥除）',
    svg: '<svg xmlns="http://www.w3.org/2000/svg"><image href="data:image/png;base64,AAAA"/><image href="data:image/svg+xml;base64,PHN2Zy8+"/></svg>',
    ok: `(r) => r.includes('data:image/png') && !r.includes('svg+xml')`,
  },
  {
    name: '⑥ 合法 SVG 原样保留',
    svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle fill="#fff" r="2"/><text>你好</text></svg>',
    ok: `(r) => r.includes('viewBox') && r.includes('你好')`,
  },
  {
    name: '⑦ 畸形输入 fail-closed 返回空串',
    svg: '<svg><unclosed',
    ok: `(r) => r === ''`,
  },
  {
    name: '⑧ 空输入返回空串',
    svg: '',
    ok: `(r) => r === ''`,
  },
]

const browser = await puppeteer.launch({
  executablePath: EDGE,
  headless: true,
  args: ['--no-sandbox', '--disable-gpu'],
})
try {
  const page = await browser.newPage()
  const results = await page.evaluate(`(() => {
    ${js}
    const CASES = ${JSON.stringify(CASES)}
    return CASES.map((c) => {
      try {
        const ok = eval(c.ok)
        const r = sanitizeSvg(c.svg)
        return { name: c.name, pass: ok(r), got: String(r).slice(0, 160) }
      } catch (e) {
        return { name: c.name, pass: false, got: 'THREW: ' + String(e).slice(0, 160) }
      }
    })
  })()`)
  let failed = 0
  for (const r of results) {
    if (!r.pass) {
      failed++
      console.log(`✗ ${r.name}\n  实际输出: ${r.got}`)
    }
  }
  if (failed) {
    console.log(`SVG sanitize 验证失败 ${failed}/${results.length}`)
    process.exit(1)
  }
  console.log(`SVG sanitize 真机验证 ${results.length} 场景全过 ✔`)
} finally {
  await browser.close()
}
