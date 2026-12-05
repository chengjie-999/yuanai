"""结构化感知工具三件套（T42 C2 2026-12-05，Playwright MCP 交互范式）

browser_snapshot → 页面可访问性树 + 可交互元素 ref 表（一次性文本，LLM 从中
选目标）→ browser_click/browser_type(ref) 精确操作，不再猜坐标/文本模糊匹配。

ref 机制（实测 1.58 的 aria_snapshot() 无 ref 输出，自建映射）：
- browser_snapshot 注入 JS 按文档序给可见交互元素打 __pwref 属性（e1..eN）
- click/type 用 `[__pwref="eN"]` locator 精确定位，走 Playwright 完整
  actionability 检查（可见/稳定/可点），比坐标点击可靠
- 页面跳转后属性随 DOM 消失 → 旧 ref 自然失效，报错提示重新 snapshot
"""
from langchain_core.tools import tool
from spiderlx.core.browser_manager import browser_manager
from agent.tools.errors import classify_error

# 交互元素候选选择器（可见性在 JS 内二次过滤）
_INTERACTIVE_SELECTOR = (
    'a[href], button, input:not([type=hidden]), textarea, select, '
    '[role="button"], [role="link"], [role="checkbox"], [role="radio"], '
    '[role="tab"], [role="menuitem"], [role="switch"], [role="option"], '
    '[role="combobox"], [role="listbox"], [contenteditable="true"], [onclick]'
)

# 注入 ref：按文档序给可见交互元素打 __pwref 属性，返回 (ref, role, name, tag) 表
_REF_JS = """(selector) => {
  const els = Array.from(document.querySelectorAll(selector));
  const seen = new Set(); const out = []; let n = 0;
  for (const el of els) {
    if (seen.has(el)) continue;
    seen.add(el);
    const rects = el.getClientRects();
    let visible = rects && rects.length > 0;
    if (!visible) {
      const s = getComputedStyle(el);
      visible = s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
    }
    if (!visible) continue;
    const ref = 'e' + (++n);
    el.setAttribute('__pwref', ref);
    const role = el.getAttribute('role')
      || (el.tagName === 'A' ? 'link'
        : el.tagName === 'BUTTON' ? 'button'
        : el.tagName === 'INPUT' ? (el.type === 'checkbox' ? 'checkbox'
          : el.type === 'radio' ? 'radio'
          : el.type === 'submit' ? 'button' : 'textbox')
        : el.tagName === 'TEXTAREA' ? 'textbox'
        : el.tagName === 'SELECT' ? 'combobox'
        : el.tagName === 'IMG' ? 'img'
        : el.tagName.toLowerCase());
    let name = el.getAttribute('aria-label') || el.getAttribute('title')
      || el.getAttribute('placeholder') || el.getAttribute('alt');
    if (!name) {
      const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
      if (t) name = t;
    }
    if (!name) name = el.getAttribute('value') || el.getAttribute('href') || '';
    out.push({ref, role, name: (name || '').slice(0, 80), tag: el.tagName.toLowerCase()});
  }
  return out;
}"""

# 工具输出全链路截断上限（CLAUDE.md 纪律 3）：树文本与 ref 表都截断
_MAX_TREE_CHARS = 4000
_MAX_REFS = 200


def _get_driver():
    driver = browser_manager.get_driver()
    if not driver:
        return None
    return driver


def _format_snapshot(driver) -> str:
    page = driver.page
    parts = [f"URL: {page.url}\n标题: {page.title()}"]

    # 1) 可访问性树（aria_snapshot，结构上下文；无 ref 输出，ref 走自建映射）
    try:
        tree = page.locator("body").aria_snapshot(timeout=3000)
    except Exception as e:
        tree = f"(可访问性树获取失败: {type(e).__name__})"
    if len(tree) > _MAX_TREE_CHARS:
        tree = tree[:_MAX_TREE_CHARS] + "\n…（树已截断，操作请以 ref 表为准）"
    parts.append(f"页面结构:\n{tree}")

    # 2) 交互元素 ref 表（自建映射：ref → 精确操作句柄）
    refs = page.evaluate(_REF_JS, _INTERACTIVE_SELECTOR)
    if refs:
        lines = [f"[{r['ref']}] {r['role']} {r['name']!r}" for r in refs[:_MAX_REFS]]
        if len(refs) > _MAX_REFS:
            lines.append(f"…（共 {len(refs)} 个交互元素，已截断至 {_MAX_REFS}）")
        parts.append("可交互元素 ref 表（操作时用 ref 调用 browser_click/browser_type）:\n" + "\n".join(lines))
    else:
        parts.append("可交互元素 ref 表:（无）——页面可能未加载完成或无交互元素")
    return "\n\n".join(parts)


@tool
def browser_snapshot() -> str:
    """
    获取当前页面快照：可访问性树 + 可交互元素 ref 表（e1..eN）。
    操作页面前必须先调用本工具拿 ref，再用 browser_click/browser_type 精确操作；
    页面跳转或操作失败后需重新调用本工具获取最新 ref。
    """
    driver = _get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网页"
    try:
        return _format_snapshot(driver)
    except Exception as e:
        return classify_error(e, "获取页面快照失败")


@tool
def browser_click(ref: str) -> str:
    """
    点击页面元素。ref: browser_snapshot 返回的 ref 编号（如 "e5"）。
    页面跳转后旧 ref 失效，失败时重新 browser_snapshot。
    """
    driver = _get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网页"
    if not isinstance(ref, str) or not ref or not ref.startswith("e") or not ref[1:].isdigit():
        return f"❌ [参数错误] 无效 ref：{ref}（应为 browser_snapshot 返回的编号，如 e5）"
    try:
        locator = driver.page.locator(f'[__pwref="{ref}"]')
        if locator.count() == 0:
            return "❌ [可重试] ref 无效或页面已变化，请先调用 browser_snapshot 获取最新 ref"
        locator.first.click(timeout=10000)
        return f"✅ 已点击 [{ref}]，当前 URL: {driver.page.url}"
    except Exception as e:
        return classify_error(e, f"点击 [{ref}] 失败")


@tool
def browser_type(ref: str, text: str) -> str:
    """
    向输入框输入文字。ref: browser_snapshot 返回的 ref 编号；text: 要输入的内容。
    """
    driver = _get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网页"
    if not isinstance(ref, str) or not ref or not ref.startswith("e") or not ref[1:].isdigit():
        return f"❌ [参数错误] 无效 ref：{ref}（应为 browser_snapshot 返回的编号，如 e5）"
    try:
        locator = driver.page.locator(f'[__pwref="{ref}"]')
        if locator.count() == 0:
            return "❌ [可重试] ref 无效或页面已变化，请先调用 browser_snapshot 获取最新 ref"
        target = locator.first
        try:
            target.fill(text, timeout=10000)
        except Exception:
            # 非标准输入框（contenteditable 等）：点击聚焦后逐键输入
            target.click(timeout=5000)
            target.press_sequentially(text, timeout=10000)
        return f"✅ 已输入 [{ref}]"
    except Exception as e:
        return classify_error(e, f"输入 [{ref}] 失败")


@tool
def browser_wait_for(text: str, state: str = "visible") -> str:
    """
    等待页面出现/消失指定文本（替代固定 sleep）。
    text: 要等待的文本；state: visible(出现，默认)/hidden(消失)/detached(移除)。
    """
    driver = _get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网页"
    if state not in ("visible", "hidden", "detached", "attached"):
        return f"❌ [参数错误] 无效 state：{state}（可选 visible/hidden/detached/attached）"
    try:
        driver.page.get_by_text(text).first.wait_for(state=state, timeout=15000)
        return f"✅ 文本「{text}」已{('出现' if state in ('visible', 'attached') else '消失')}"
    except Exception as e:
        return classify_error(e, f"等待文本「{text}」{state} 失败")
