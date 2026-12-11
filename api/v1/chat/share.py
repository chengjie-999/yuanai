# -*- coding: utf-8 -*-
"""V1-4 会话静态产物化 + 分享（2026-11-06，用户拍板：主动分享才公开）

用户点「分享对话」→ POST /chat/share/{session_id}：服务端把完整会话渲染为
静态 HTML（标题/正文/时间 + canonical + robots 收录 + C5 AI 标识 + C7 举报
入口）落 data/shares/{session_id}.html → 公开 GET /api/v1/share/{session_id}
（curl 出完整正文、可被抓取）。取消分享 DELETE 删文件即下线。

安全/合规：
- 分享是用户主动动作（默认不公开）；会话归属校验（verify_session_owner）
- C5：页脚「内容由 AI 生成」标识（生成式 AI 内容标识办法硬要求）
- C7：页脚举报入口（平台邮箱 mailto，附会话 id 便于处置）
- 正文按聊天气泡同款 GFM markdown 渲染（HTML 全量转义防注入）；无 JS 零依赖自包含
"""
import base64
import hashlib
import html as _html
import json
import logging
import os
import re
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from markdown_it import MarkdownIt
from mdit_py_plugins.tasklists import tasklists_plugin

from utils.data_path import root_path

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["share"])

_SHARES_DIR = os.path.join(root_path(), "data", "shares")
_SID_RE = re.compile(r"^[0-9a-zA-Z\-]{8,64}$")

# 单条消息分享（2026-11-29）：确定性 ID + 内容/图片内嵌上限
_MSG_ID_RE = re.compile(r"^[0-9A-Za-z\-]{1,64}$")
_SPECIAL_FENCE_RE = re.compile(r"```(html|mermaid|svg)\s*\n(.*?)```", re.S | re.I)
# 通用围栏（代码块分享索引口径：全文第 index 个匹配，与前端 matchAll 计数一致）
_FENCE_ANY_RE = re.compile(r"```([^\n]*)\n(.*?)```", re.S)
_IMG_URL_RE = re.compile(r"^/api/v1/chat/image/([0-9a-fA-F\-]{36})/([^/]+)$")
_MAX_SVG_BYTES = 512 * 1024        # 单个 SVG 内嵌上限
_MAX_SVGS = 4                      # 单条消息内嵌 SVG 数量上限
_MAX_HTML_BYTES = 512 * 1024       # 单个 HTML 块上限
_MAX_HTMLS = 4                     # 单条消息 HTML 块数量上限
_MAX_MMD_BYTES = 256 * 1024        # 单个 Mermaid 块上限
_MAX_MMDS = 4                      # 单条消息 Mermaid 块数量上限
_MAX_IMG_BYTES = 4 * 1024 * 1024   # 单图上限
_MAX_IMG_TOTAL = 12 * 1024 * 1024  # 消息图片总量上限
# Mermaid CDN（双源容错；10.9.1 = UMD 自包含，沙箱 srcdoc 内可用——
# 12.x ESM 含动态 import，会按分享页 origin 解析而 404）
_MMD_CDNS = [
    "https://registry.npmmirror.com/mermaid/10.9.1/files/dist/mermaid.min.js",
    "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js",
]


def _shares_dir() -> str:
    return os.path.join(root_path(), "data", "shares")


def _share_path(session_id: str) -> str:
    return os.path.join(_shares_dir(), f"{session_id}.html")


def _strip_meta(content: str) -> str:
    """剥 \x00META\x00 前缀（消息原文字段含工具卡/信封元数据）"""
    if isinstance(content, str) and content.startswith("\x00META\x00"):
        end = content.find("\x00", 6)
        if end > 6:
            content = content[end + 1:]
    return content or ""


def _meta_of(content: str) -> tuple:
    """(meta, 正文)——META 前缀解析（无前缀/坏 JSON 兜底 ({}, 原文)）"""
    try:
        from yuanai_core.core.message import split_meta
        return split_meta(content or "")
    except Exception:
        return {}, content or ""


def _has_web_sources(meta: dict) -> bool:
    """消息是否含 search_web 工具调用（引用标记 [N] → 上标的门槛，与聊天气泡同口径）"""
    for tc in meta.get("t") or []:
        if isinstance(tc, dict) and str(tc.get("name") or "").startswith("search_web"):
            return True
    return False


# ==================== 引用标记 [N] → 上标（2026-12-11 用户反馈） ====================
# 网络搜索回答句尾引用编号渲染为上标（豆包/ChatGPT/Perplexity 同款形态），
# 与聊天气泡 MarkdownContent citeTransform 同口径；fence + 行内代码掩码防误转
_CITE_RE = re.compile(r"(?<![\w])\[(\d+)\]")
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


def _cite_transform(text: str) -> str:
    """[N] → [N](cite:N)（仅消息含 search_web 工具调用时启用）——
    渲染器把 cite: 链接转 <sup>"""
    masks: list = []

    def _mask(m):
        masks.append(m.group(0))
        return "\x00C%d\x00" % (len(masks) - 1)

    masked = _SPECIAL_FENCE_RE.sub(_mask, text)
    masked = _FENCE_ANY_RE.sub(_mask, masked)
    masked = _INLINE_CODE_RE.sub(_mask, masked)
    out = _CITE_RE.sub(lambda m: "[\\[%s\\]](cite:%s)" % (m.group(1), m.group(1)), masked)
    for i, s in enumerate(masks):
        out = out.replace("\x00C%d\x00" % i, s)
    return out


# P1-4（2026-11-09）：说话人标签 + 身份色（对齐聊天界面 AGENT_CONFIG）
_SENDER_META = {
    "orchestrator": ("小元AI", "#2563eb"),
    "local": ("小元AI", "#2563eb"),
    "analysis": ("数据分析 Agent", "#7b1fa2"),
    "collection": ("数据采集 Agent", "#00695c"),
    "automation": ("自动化 Agent", "#e65100"),
    "claude": ("Claude Code", "#d97757"),
    "cloud_fallback": ("云端小元", "#64748b"),  # T57（2026-12-09）去「兜底」贬义标注
    "planet": ("知识星球", "#6a9955"),
    "plan": ("计划", "#0b7285"),
}


def _sender_of(m: dict) -> str:
    """说话人解析：sender 列 > META.s > 缺省（assistant→orchestrator）"""
    sender = (m.get("sender") or "").strip()
    if not sender:
        from yuanai_core.core.message import split_meta
        meta, _ = split_meta(m.get("content") or "")
        sender = str(meta.get("s") or "")
    if not sender and m.get("role") == "assistant":
        sender = "orchestrator"
    return sender


def _render_page(title: str, share_id: str, created_at: str, body_html: str,
                 description: str = "小元AI 平台用户分享的对话内容") -> str:
    """公共页面壳（会话分享与单条消息分享共用；内联样式自包含，无 JS）。
    品牌文字两处均为回链（2026-11-29 用户要求：点击回项目首页）。"""
    title_esc = _html.escape(title or "小元AI 对话分享")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_esc} - 小元AI</title>
<meta name="description" content="{_html.escape(description)}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="/api/v1/share/{_html.escape(share_id)}">
<meta property="og:title" content="{title_esc}">
<meta property="og:type" content="article">
<meta property="og:description" content="小元AI 对话分享">
<style>
  body {{ font-family: 'PingFang SC','Microsoft YaHei',sans-serif; background:#f1f5f9;
         margin:0; padding:24px 12px; color:#0f172a; }}
  .wrap {{ max-width:720px; margin:0 auto; }}
  header {{ background:#fff; border-radius:12px; padding:20px 24px; margin-bottom:16px;
            border:1px solid #e2e8f0; }}
  h1 {{ font-size:20px; margin:0 0 6px; }}
  .meta {{ font-size:12px; color:#64748b; }}
  .meta a {{ color:#2563eb; text-decoration:none; }}
  .msg {{ display:flex; margin-bottom:10px; }}
  .msg.user {{ justify-content:flex-end; }}
  .msg.ai {{ justify-content:flex-start; }}
  .bubble {{ max-width:85%; padding:10px 14px; border-radius:10px; font-size:14px;
             line-height:1.7; word-break:break-word; }}
  .bubble img.svg, .bubble img.img {{ max-width:100%; height:auto; display:block;
             margin:8px 0 0; border-radius:8px; }}
  .bubble iframe.hblock, .bubble iframe.mmd {{ width:100%; height:420px; display:block;
             margin:8px 0 0; border:1px solid #e2e8f0; border-radius:8px; background:#fff; }}
  .user .bubble iframe.hblock, .user .bubble iframe.mmd {{ border-color:rgba(255,255,255,.35); }}
  /* markdown 元素（2026-11-29 与聊天气泡渲染对齐） */
  .bubble p {{ margin:4px 0; }}
  .bubble h1,.bubble h2,.bubble h3,.bubble h4 {{ margin:12px 0 6px; }}
  .bubble h1 {{ font-size:19px; }} .bubble h2 {{ font-size:17px; }}
  .bubble h3 {{ font-size:15px; }} .bubble h4 {{ font-size:14px; }}
  .bubble ul,.bubble ol {{ padding-left:22px; margin:4px 0; }}
  .bubble li {{ margin-bottom:2px; }}
  .bubble li.task-list-item {{ list-style:none; margin-left:-20px; }}
  .bubble input.task-list-item-checkbox {{ margin-right:6px; }}
  .bubble blockquote {{ margin:6px 0; padding:4px 12px; border-left:3px solid #cbd5e1;
             color:#64748b; }}
  .bubble hr {{ border:none; border-top:1px solid #e2e8f0; margin:8px 0; }}
  .bubble code {{ background:#f1f5f9; padding:1px 4px; border-radius:3px;
             font-size:12.5px; font-family:Consolas,Menlo,monospace; }}
  .bubble a {{ color:#2563eb; }}
  .bubble sup.cite {{ font-size:.7em; font-weight:600; color:#2563eb; line-height:1; margin-left:1px; }}
  .bubble table {{ border-collapse:collapse; margin:6px 0; font-size:13px;
             display:block; overflow-x:auto; max-width:100%; }}
  .bubble th,.bubble td {{ border:1px solid #e2e8f0; padding:6px 10px; }}
  .bubble th {{ background:#f8fafc; }}
  .codeblock {{ margin:6px 0; border:1px solid #e2e8f0; border-radius:8px;
             overflow:hidden; background:#f8fafc; }}
  .codehead {{ padding:4px 12px; font-size:11px; color:#64748b; background:#f1f5f9;
             border-bottom:1px solid #e2e8f0;
             font-family:Consolas,Menlo,monospace; }}
  .codeblock pre {{ margin:0; padding:10px 12px; overflow-x:auto; font-size:12.5px;
             line-height:1.55; font-family:Consolas,Menlo,monospace; }}
  .user .bubble a {{ color:#fff; text-decoration:underline; }}
  .user .bubble code {{ background:rgba(255,255,255,.25); }}
  .user .bubble th {{ background:rgba(255,255,255,.15); }}
  .user .bubble td {{ border-color:rgba(255,255,255,.35); }}
  .user .codeblock {{ border-color:rgba(255,255,255,.25); background:rgba(0,0,0,.15); }}
  .user .codehead {{ background:rgba(0,0,0,.15); border-color:rgba(255,255,255,.25);
             color:#dbeafe; }}
  .user .codeblock pre {{ color:#fff; }}
  .sender {{ font-size:11px; font-weight:600; margin-bottom:4px; }}
  .user .bubble {{ background:#2563eb; color:#fff; border-bottom-right-radius:3px; }}
  .ai .bubble {{ background:#fff; border:1px solid #e2e8f0; border-bottom-left-radius:3px; }}
  .empty {{ text-align:center; color:#64748b; }}
  footer {{ margin-top:24px; padding:16px 24px; background:#fff; border-radius:12px;
            border:1px solid #e2e8f0; font-size:12px; color:#64748b; line-height:1.9; }}
  footer a {{ color:#2563eb; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>{title_esc}</h1>
    <div class="meta">分享于 {_html.escape(created_at)} · <a href="/">小元AI 平台</a></div>
  </header>
  {body_html}
  <footer>
    <div>本页面内容由 <b>AI 生成</b>，可能存在不准确之处，仅供参考。</div>
    <div>如内容涉嫌违规或侵权，请通过
      <a href="mailto:chengjie2017020@163.com?subject=%E4%B8%BE%E6%8A%A5%E5%88%86%E4%BA%AB%E5%86%85%E5%AE%B9%20{_html.escape(share_id)}">举报入口</a>
      联系我们处理（附上本页链接）。</div>
    <div>—— <a href="/">小元AI</a></div>
  </footer>
</div>
</body>
</html>
"""


def _render_html(title: str, session_id: str, created_at: str, messages: list) -> str:
    """会话分享：整段对话 rows 组装后套公共页面壳（2026-11-29 气泡内容与
    单条消息分享同款 markdown 渲染）"""
    rows = []
    for m in messages:
        role = m.get("role", "user")
        content = _content_html(m.get("content", ""))
        if not content.strip():
            continue
        is_user = role == "user"
        sender_html = ""
        if not is_user:
            # P1-4：气泡上方说话人标签 + 身份色（蓝=小元 / 棕=CC / 灰=云端兜底…）
            sender = _sender_of(m)
            if sender in _SENDER_META:
                label, color = _SENDER_META[sender]
                sender_html = f'<div class="sender" style="color:{color}">{_html.escape(label)}</div>'
        rows.append(
            f'<div class="msg {"user" if is_user else "ai"}">'
            f'<div class="bubble">{sender_html}{content}</div></div>'
        )
    body = "\n".join(rows) if rows else '<p class="empty">该会话暂无内容</p>'
    return _render_page(title, session_id, created_at, body)


def render_share_html(session_id: str, title: str, created_at: str, messages: list) -> str:
    """渲染分享 HTML（纯函数，测试可注入）"""
    return _render_html(title, session_id, created_at, messages)


def _session_meta(db, session_id: str) -> tuple:
    """(title, kind)——会话标题与窗口类型；异常兜底 ('', 'chat')"""
    from db.session import ChatSession
    try:
        with db.session() as sess:
            row = sess.query(ChatSession).filter_by(session_id=session_id).first()
            if row:
                return row.title or "", row.agent_kind or "chat"
    except Exception:
        pass
    return "", "chat"


def _chat_images_dir() -> str:
    """聊天图片目录（独立函数便于测试 monkeypatch）"""
    return os.path.join(root_path(), "data", "chat_images")


def _msg_share_id(session_id: str, msg_id: str) -> str:
    """确定性分享 ID：同一条消息永远同一公开链接（幂等、免索引、可撤销）；
    m+32hex 命中 _SID_RE，公开 GET 与聊天自动展开零改动兼容"""
    digest = hashlib.sha256(f"{session_id}\0{msg_id}".encode("utf-8")).hexdigest()[:32]
    return f"m{digest}"


def _write_share(share_id: str, html: str) -> None:
    """原子落盘（临时文件加随机后缀防并发撞名；os.replace 覆盖式幂等）"""
    os.makedirs(_shares_dir(), exist_ok=True)
    tmp = _share_path(share_id) + f".{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, _share_path(share_id))


def _code_fence_rule(self, tokens, idx, options, env):
    """代码块：语言标签头 + pre（对齐聊天气泡 CodeBlock 视觉；无 JS 无按钮）"""
    token = tokens[idx]
    lang = _html.escape((token.info or "").strip())
    code = _html.escape(token.content)
    head = f'<div class="codehead"><span>{lang or "code"}</span></div>'
    return f'<div class="codeblock">{head}<pre><code>{code}</code></pre></div>'


def _link_open_rule(self, tokens, idx, options, env):
    """链接一律新标签打开（对齐聊天气泡 a 组件 target=_blank）；
    cite: 引用链接已被 core 规则改写为 <sup>，直接放行不再加链接属性"""
    token = tokens[idx]
    if token.tag != "a":
        return self.renderToken(tokens, idx, options, env)
    token.attrSet("target", "_blank")
    token.attrSet("rel", "noreferrer")
    return self.renderToken(tokens, idx, options, env)


def _cite_links_core(state):
    """cite: 内链改写（2026-12-11）：link_open/link_close 配对转 <sup>——渲染为
    句尾引用上标（与聊天气泡 MarkdownContent cite: 拦截同口径），避免开放口
    变成可点击外链（cite: 不是合法 URL）"""

    def _walk(tokens):
        for t in tokens:
            children = list(getattr(t, "children", None) or [])
            i = 0
            while i < len(children):
                c = children[i]
                if c.type == "link_open" and str(c.attrGet("href") or "").startswith("cite:"):
                    c.tag = "sup"
                    c.attrs.pop("href", None)
                    c.attrSet("class", "cite")
                    depth = 1
                    j = i + 1
                    while j < len(children):
                        if children[j].type == "link_open":
                            depth += 1
                        elif children[j].type == "link_close":
                            depth -= 1
                            if depth == 0:
                                children[j].tag = "sup"
                                break
                        j += 1
                    i = j + 1
                else:
                    i += 1
            _walk(children)

    _walk(state.tokens)


def _md_renderer() -> "MarkdownIt":
    """分享页 markdown 渲染器（2026-11-29）：与聊天气泡 react-markdown +
    remark-gfm 同口径——表格/删除线/任务清单/自动链接；html:False 全量转义
    （防注入）；代码块走自定义 fence 规则"""
    md = MarkdownIt("commonmark", {"html": False, "linkify": True})
    md.enable("table")
    md.enable("strikethrough")
    md.enable("linkify")
    tasklists_plugin(md, enabled=False)
    md.add_render_rule("fence", _code_fence_rule)
    md.add_render_rule("link_open", _link_open_rule)
    md.core.ruler.push("cite_links", _cite_links_core)
    return md


_MD = _md_renderer()


def _md_html(text: str, cites: bool = False) -> str:
    """markdown 段 → HTML（空段/纯空白返回空串）；cites=True（消息含
    search_web 工具调用）时先把 [N] 引用编号转 cite: 内链再渲染为上标"""
    if not text or not text.strip():
        return ""
    if cites:
        text = _cite_transform(text)
    return _MD.render(text).strip()


def _wrap_fragment_doc(html_src: str) -> str:
    """HTML 块包自包含文档壳（对齐前端 buildInlineHtmlSrcDoc 亮色口径）：
    完整文档补 color-scheme meta（尊重文档自带配色）；片段套壳上色"""
    if re.match(r"^\s*<!DOCTYPE html", html_src, re.I) or \
            re.match(r"^\s*<html[\s>]", html_src, re.I):
        return re.sub(r"(<head[^>]*>)", r"\1<meta name=\"color-scheme\" content=\"light dark\">",
                      html_src, count=1, flags=re.I)
    return ("<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
            "<style>body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;"
            "margin:16px;line-height:1.7;color:#1f2937}"
            "table{border-collapse:collapse}td,th{border:1px solid #d1d5db;padding:6px 10px}"
            "a{color:#60a5fa}</style></head><body>"
            + html_src + "</body></html>")


def _html_block_html(src: str) -> str:
    """```html 围栏 → 沙箱 iframe 直渲（2026-11-29 对齐聊天气泡口径）：srcDoc
    自包含 + sandbox=allow-scripts——脚本可跑（图表可交互）但 opaque origin
    碰不到分享页（不给 allow-same-origin）；公开页少弹窗面故不给 allow-popups"""
    doc = _wrap_fragment_doc(src)
    return ('<iframe class="hblock" sandbox="allow-scripts" '
            f'srcdoc="{_html.escape(doc, quote=True)}" title="HTML 渲染" loading="lazy"></iframe>')


# Mermaid 沙箱渲染模板：__PAYLOAD__ = JSON 转义后的图表代码（< 全部 < 化，
# 无 </script 逃逸面）；__CDNS__ = 双源列表。双源容错 loader，渲染失败显示
# 错误文字（失败可感知，不静默白块）。
# 关键实测契约（Edge 真机验证，2026-11-29）：mermaid.render 会【自行移除】
# 目标 #mm1 元素再把 svg 字符串交给调用方插入（失败时则保留原 div 并额外
# 造出 #dmm1 包装 + id=mm1 的错误 svg）——所以 .then 里必须重建 #mm1 再
# innerHTML，fail 里必须先清掉 dmm1/mm1 残留再展示错误文字
_MMD_TPL = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:14px;background:#fff}
.mm-err{color:#b91c1c;font:12px/1.7 Consolas,Menlo,monospace;white-space:pre-wrap;word-break:break-all}
#mm1{display:flex;justify-content:center}
#mm1 svg{max-width:100%;height:auto}</style></head>
<body><div id="mm1"></div>
<script id="mmcode" type="application/json">__PAYLOAD__</script>
<script>
(function(){var cds=__CDNS__;
var code=JSON.parse(document.getElementById('mmcode').textContent);
function fail(msg){var a=document.getElementById('mm1'),b=document.getElementById('dmm1');
if(a)a.remove();if(b)b.remove();
var d=document.createElement('div');d.className='mm-err';
d.textContent='图表渲染失败：'+String(msg).slice(0,500);
document.body.appendChild(d)}
function draw(){mermaid.render('mm1',code).then(function(r){
var t=document.getElementById('mm1');
if(!t){t=document.createElement('div');t.id='mm1';document.body.appendChild(t)}
t.innerHTML=r.svg;
var s=t.querySelector('svg');if(s)s.removeAttribute('id')}).catch(fail)}
function load(i){if(i>=cds.length)return fail('CDN 加载失败');
var s=document.createElement('script');s.src=cds[i];
s.onload=function(){if(!window.mermaid)return load(i+1);
try{mermaid.initialize({startOnLoad:false,theme:'default',securityLevel:'strict',
fontFamily:'-apple-system, PingFang SC, Microsoft YaHei, sans-serif'});draw()}
catch(e){fail(e)}};
s.onerror=function(){load(i+1)};
document.body.appendChild(s)}
load(0)})();
</script></body></html>"""


def _mermaid_block_html(code: str) -> str:
    """```mermaid 围栏 → 沙箱 iframe + CDN mermaid 渲染（2026-11-29 对齐聊天
    气泡口径）。图表代码 JSON 内嵌（< 全 < 化防 script 上下文逃逸），
    整个文档再按 srcdoc 属性转义"""
    payload = json.dumps(code).replace("<", "\\u003c")
    doc = (_MMD_TPL.replace("__PAYLOAD__", payload)
           .replace("__CDNS__", json.dumps(_MMD_CDNS)))
    return ('<iframe class="mmd" sandbox="allow-scripts" '
            f'srcdoc="{_html.escape(doc, quote=True)}" title="Mermaid 图表" loading="lazy"></iframe>')


def _content_html(content: str) -> str:
    """消息正文 → 分享页 HTML（2026-11-29 对齐聊天气泡渲染）：```svg 围栏内嵌
    data URI 图片（img 上下文不执行脚本）；```html/```mermaid 围栏走沙箱
    iframe 直渲（同聊天气泡口径）；其余段落 GFM markdown（HTML 全量转义）；
    超限/超量特殊围栏按源码代码块展示。2026-12-11：消息含 search_web 工具
    调用时 [N] 引用编号渲染为上标（与聊天气泡同门槛同口径）"""
    meta, text = _meta_of(content)
    cites = _has_web_sources(meta)
    out = []
    last = 0
    n_svg = n_html = n_mmd = 0
    for m in _SPECIAL_FENCE_RE.finditer(text):
        out.append(_md_html(text[last:m.start()], cites=cites))
        lang = m.group(1).lower()
        body = (m.group(2) or "").strip()
        rendered = False
        if body:
            if lang == "svg":
                if n_svg < _MAX_SVGS and len(body.encode("utf-8")) <= _MAX_SVG_BYTES:
                    b64 = base64.b64encode(body.encode("utf-8")).decode("ascii")
                    out.append(f'<img class="svg" src="data:image/svg+xml;base64,{b64}" '
                               f'alt="SVG 图形" loading="lazy"/>')
                    n_svg += 1
                    rendered = True
            elif lang == "html":
                if n_html < _MAX_HTMLS and len(body.encode("utf-8")) <= _MAX_HTML_BYTES:
                    out.append(_html_block_html(body))
                    n_html += 1
                    rendered = True
            else:  # mermaid
                if n_mmd < _MAX_MMDS and len(body.encode("utf-8")) <= _MAX_MMD_BYTES:
                    out.append(_mermaid_block_html(body))
                    n_mmd += 1
                    rendered = True
        if not rendered:
            out.append(_md_html(m.group(0)))
        last = m.end()
    out.append(_md_html(text[last:], cites=cites))
    return "".join(out)


def _images_html(images, session_id: str) -> str:
    """消息图片 → 分享页 HTML：只读本会话 data/chat_images 文件转 base64 内嵌
    （聊天图片端点非公开白名单，不能直接引用 URL）；已有 data URL 直接复用。
    realpath 前缀校验防软链逃逸 + 单图/总量上限，失败静默跳过"""
    try:
        items = json.loads(images) if isinstance(images, str) else images
    except Exception:
        return ""
    if not isinstance(items, list):
        return ""
    out = []
    total = 0
    for it in items:
        if not isinstance(it, str) or not it:
            continue
        if it.startswith("data:image/"):
            header, _, b64 = it.partition(",")
            if re.fullmatch(r"data:image/(png|jpeg|gif|webp);base64", header) \
                    and len(b64) <= _MAX_IMG_BYTES * 4 // 3 + 8:
                total += len(b64) * 3 // 4
                if total <= _MAX_IMG_TOTAL:
                    out.append(f'<img class="img" src="{_html.escape(it)}" '
                               f'alt="消息图片" loading="lazy"/>')
            continue
        m = _IMG_URL_RE.match(it)
        if not m or m.group(1) != session_id:
            continue
        fname = m.group(2)
        if fname.startswith("."):
            continue
        fpath = os.path.join(_chat_images_dir(), m.group(1), fname)
        try:
            real = os.path.realpath(fpath)
            root_real = os.path.realpath(_chat_images_dir())
            if real != root_real and not real.startswith(root_real + os.sep):
                continue
            if not os.path.isfile(real):
                continue
            size = os.path.getsize(real)
            if size > _MAX_IMG_BYTES or total + size > _MAX_IMG_TOTAL:
                continue
            total += size
            with open(real, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
        except Exception:
            continue
        ext = fname.rsplit(".", 1)[-1].lower()
        mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "gif": "image/gif", "webp": "image/webp"}.get(ext, "image/png")
        out.append(f'<img class="img" src="data:{mime};base64,{b64}" '
                   f'alt="消息图片" loading="lazy"/>')
    return "".join(out)


def _message_title(message: dict) -> str:
    """标题精简（2026-11-29 用户反馈）：不再截正文摘录（与气泡内容重复且过长），
    改按说话人固定短标题"""
    if message.get("role") == "user":
        return "用户的消息"
    sender = _sender_of(message)
    label = _SENDER_META.get(sender, ("小元AI", "#2563eb"))[0]
    return f"{label} 的回复"


def render_message_share_html(share_id: str, created_at: str, message: dict,
                              session_id: str) -> str:
    """渲染单条消息分享 HTML（纯函数，测试可注入）。标题按说话人短标题
    （不截正文）；正文与聊天气泡同款 markdown 渲染"""
    content = _content_html(message.get("content", ""))
    images = _images_html(message.get("images") or "", session_id)
    is_user = (message.get("role") == "user")
    sender_html = ""
    if not is_user:
        sender = _sender_of(message)
        if sender in _SENDER_META:
            label, color = _SENDER_META[sender]
            sender_html = f'<div class="sender" style="color:{color}">{_html.escape(label)}</div>'
    body = (f'<div class="msg {"user" if is_user else "ai"}">'
            f'<div class="bubble">{sender_html}{content}{images}</div></div>')
    return _render_page(_message_title(message), share_id, created_at, body,
                        description="小元AI 平台用户分享的消息内容")


def _code_blocks(content: str):
    """消息内代码块列表 [(lang, code), ...]——代码块粒度分享（2026-11-29 用户
    拍板「代码块应该只分享代码」）。索引口径 = 通用围栏在全文中的第 index 个
    匹配（含 ```svg/```html/```mermaid 等特殊围栏——它们占据索引但前端只对
    普通代码块弹「分享代码」，与前端 matchAll 计数严格一致）"""
    text = _strip_meta(content or "")
    blocks = []
    for m in _FENCE_ANY_RE.finditer(text):
        blocks.append(((m.group(1) or "").strip() or "code", m.group(2)))
    return blocks


def _code_share_id(session_id: str, msg_id: str, index: int) -> str:
    """代码块分享确定性 ID：b+32hex（命中 _SID_RE，公开 GET/自动展开零改动兼容）"""
    digest = hashlib.sha256(f"{session_id}\0{msg_id}\0{index}".encode("utf-8")).hexdigest()[:32]
    return f"b{digest}"


def render_code_share_html(share_id: str, created_at: str, lang: str, code: str) -> str:
    """渲染代码块分享 HTML（纯函数，测试可注入）。标题固定短标题「代码分享」；
    正文=该代码块本身（语言标签头 + 转义 pre，与消息分享页代码块同款视觉）"""
    body = (f'<div class="msg ai"><div class="bubble">'
            f'<div class="codeblock"><div class="codehead"><span>{_html.escape(lang)}</span></div>'
            f'<pre><code>{_html.escape(code)}</code></pre></div></div></div>')
    return _render_page("代码分享", share_id, created_at, body,
                        description="小元AI 平台用户分享的代码片段")


@router.post("/chat/share/{session_id}")
async def share_session(session_id: str, request: Request):
    """分享对话：服务端渲染静态 HTML 落盘 → 返回公开链接。分享是用户主动动作。"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    db = get_db()
    verify_session_owner(db, session_id, uid)
    msgs = db.get_chats(session_id)
    if not msgs:
        raise HTTPException(status_code=400, detail="会话暂无内容，无法分享")
    title, kind = _session_meta(db, session_id)
    # 多窗口 P0（2026-11-13，决策点 D4）曾被排除执行窗口（「执行日志分享价值低」）；
    # T65 二次修正（2026-12-12 用户纠正「通用功能合并给 CC」）：CC/自动化窗口
    # 放开分享（分享页说话人表已支持 claude/automation）；仅反馈窗口不分享
    if kind not in ("chat", "claude", "automation"):
        raise HTTPException(status_code=400, detail="该类型会话暂不支持分享")
    from yuanai_core.pure.beijing_time import beijing_now
    created = beijing_now().strftime("%Y-%m-%d %H:%M")
    _write_share(session_id, render_share_html(session_id, title, created, msgs))
    logger.info("会话已分享: sid=%s user=%s", session_id, uid)
    return {"ok": True, "url": f"/api/v1/share/{session_id}"}


@router.delete("/chat/share/{session_id}")
async def unshare_session(session_id: str, request: Request):
    """取消分享：删除静态文件即下线（会话数据不受影响）"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    verify_session_owner(get_db(), session_id, uid)
    path = _share_path(session_id)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="该会话未分享")
    os.remove(path)
    return {"ok": True}


@router.post("/chat/share/message/{session_id}/{msg_id}")
async def share_message(session_id: str, msg_id: str, request: Request):
    """分享单条消息（2026-11-29）：渲染静态 HTML 落盘 → 返回公开链接。
    确定性 ID：同一条消息永远同一链接，重新分享原地更新。"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import AIChat, get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    if not _MSG_ID_RE.match(msg_id or ""):
        raise HTTPException(status_code=400, detail="消息 ID 格式不正确")
    db = get_db()
    verify_session_owner(db, session_id, uid)
    _, kind = _session_meta(db, session_id)
    # T65 二次修正（2026-12-12）：CC/自动化窗口放开消息分享（同会话分享口径）
    if kind not in ("chat", "claude", "automation"):
        raise HTTPException(status_code=400, detail="该类型会话暂不支持分享")
    try:
        with db.session() as sess:
            rec = sess.query(AIChat).filter_by(session_id=session_id, msg_id=msg_id).first()
            if rec is None:
                raise HTTPException(status_code=404, detail="消息不存在")
            message = {"role": rec.role, "content": rec.content or "",
                       "images": rec.images or "", "sender": rec.sender or ""}
    except HTTPException:
        raise
    except Exception:
        logger.warning("消息分享读取失败: sid=%s msg=%s", session_id, msg_id, exc_info=True)
        raise HTTPException(status_code=500, detail="消息读取失败，请稍后重试")
    has_images = bool(_images_html(message["images"], session_id))
    if not _strip_meta(message["content"]).strip() and not has_images:
        raise HTTPException(status_code=400, detail="该消息无内容，无法分享")
    share_id = _msg_share_id(session_id, msg_id)
    from yuanai_core.pure.beijing_time import beijing_now
    created = beijing_now().strftime("%Y-%m-%d %H:%M")
    _write_share(share_id, render_message_share_html(share_id, created, message, session_id))
    logger.info("消息已分享: sid=%s msg=%s share=%s user=%s", session_id, msg_id, share_id, uid)
    return {"ok": True, "url": f"/api/v1/share/{share_id}", "share_id": share_id}


@router.delete("/chat/share/message/{session_id}/{msg_id}")
async def unshare_message(session_id: str, msg_id: str, request: Request):
    """取消消息分享：删静态文件即下线"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    if not _MSG_ID_RE.match(msg_id or ""):
        raise HTTPException(status_code=400, detail="消息 ID 格式不正确")
    verify_session_owner(get_db(), session_id, uid)
    share_id = _msg_share_id(session_id, msg_id)
    path = _share_path(share_id)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="该消息未分享")
    os.remove(path)
    return {"ok": True}


@router.post("/chat/share/message/{session_id}/{msg_id}/block/{index}")
async def share_message_block(session_id: str, msg_id: str, index: str, request: Request):
    """分享消息中的单个代码块（2026-11-29 用户拍板「代码块应该只分享代码」）：
    标题固定「代码分享」，正文=该代码块本身。index = 通用围栏在消息全文中的
    序号（前后端同口径计数，越界 404）"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import AIChat, get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    if not _MSG_ID_RE.match(msg_id or ""):
        raise HTTPException(status_code=400, detail="消息 ID 格式不正确")
    if not (index or "").isdigit():
        raise HTTPException(status_code=400, detail="代码块序号格式不正确")
    db = get_db()
    verify_session_owner(db, session_id, uid)
    _, kind = _session_meta(db, session_id)
    # T65 二次修正（2026-12-12）：CC/自动化窗口放开代码块分享（同会话分享口径）
    if kind not in ("chat", "claude", "automation"):
        raise HTTPException(status_code=400, detail="该类型会话暂不支持分享")
    try:
        with db.session() as sess:
            rec = sess.query(AIChat).filter_by(session_id=session_id, msg_id=msg_id).first()
            if rec is None:
                raise HTTPException(status_code=404, detail="消息不存在")
            content = rec.content or ""
    except HTTPException:
        raise
    except Exception:
        logger.warning("代码块分享读取失败: sid=%s msg=%s", session_id, msg_id, exc_info=True)
        raise HTTPException(status_code=500, detail="消息读取失败，请稍后重试")
    blocks = _code_blocks(content)
    idx = int(index)
    if idx >= len(blocks):
        raise HTTPException(status_code=404, detail="代码块不存在")
    lang, code = blocks[idx]
    share_id = _code_share_id(session_id, msg_id, idx)
    from yuanai_core.pure.beijing_time import beijing_now
    created = beijing_now().strftime("%Y-%m-%d %H:%M")
    _write_share(share_id, render_code_share_html(share_id, created, lang, code))
    logger.info("代码块已分享: sid=%s msg=%s block=%s share=%s user=%s",
                session_id, msg_id, idx, share_id, uid)
    return {"ok": True, "url": f"/api/v1/share/{share_id}", "share_id": share_id}


@router.delete("/chat/share/message/{session_id}/{msg_id}/block/{index}")
async def unshare_message_block(session_id: str, msg_id: str, index: str, request: Request):
    """取消代码块分享：确定性 ID 删文件即下线"""
    from api.v1.db_helpers import verify_session_owner
    from api.v1.middleware import get_user_id
    from db.session import get_db
    uid = get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="会话 ID 格式不正确")
    if not _MSG_ID_RE.match(msg_id or ""):
        raise HTTPException(status_code=400, detail="消息 ID 格式不正确")
    if not (index or "").isdigit():
        raise HTTPException(status_code=400, detail="代码块序号格式不正确")
    verify_session_owner(get_db(), session_id, uid)
    share_id = _code_share_id(session_id, msg_id, int(index))
    path = _share_path(share_id)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="该代码块未分享")
    os.remove(path)
    return {"ok": True}


@router.get("/share/{session_id}")
async def get_share(session_id: str):
    """公开分享页（静态 HTML；未分享 404）"""
    if not _SID_RE.match(session_id or ""):
        raise HTTPException(status_code=404, detail="分享不存在")
    path = _share_path(session_id)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="分享不存在或已取消")
    return FileResponse(path, media_type="text/html",
                        headers={"Cache-Control": "public, max-age=300"})
