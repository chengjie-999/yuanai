# -*- coding: utf-8 -*-
"""网站双面接口（T22，2026-11-20 用户立项：给人看 + 给智能体看）——智能体文档端点

llms.txt 标准（llmstxt.org，AI 爬虫事实标准）的配套：站点根 /llms.txt 是静态
索引（frontend/public/llms.txt），本模块提供其链接的 markdown 直链端点
`/api/v1/agents/{name}.md`——FastAPI 读仓库文件，「改仓库即改智能体面」。

权限分层（方案 plans/site-dual-face-2026-11.md）：
- 公开白名单（readme/claude/terminal-guide）：无鉴权（GitHub 本就公开）
- `/agents/todo.md`（开发待办）：设备凭据（X-Agent-Id/Secret → 绑定用户
  role==admin）或 admin JWT 二选一；llms.txt 只标注「需凭据」不列内容

单事实源纪律：规范/教训/待办的唯一事实源仍是仓库文件——本端点只是
「读同一份文件的另一个渲染面」，不复制不漂移（与知识星球「文件为王」一致）。
"""

import hashlib
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from utils.data_path import root_path

router = APIRouter(tags=["agents"])

# 白名单：智能体面名称 → 仓库相对路径（查表即防路径穿越，不解析任何用户路径）
_PUBLIC_DOCS = {
    "readme": "README.md",
    "claude": "CLAUDE.md",
    "terminal-guide": "docs/terminal-guide.md",
    # T63（2026-12-11）验收文档分版本：入口改指 README（流程规范面）；
    # 批次清单 acceptance-<tag> 由 _acceptance_files() 目录查表动态提供
    "acceptance": "docs/acceptance/README.md",
    "project-overview": "docs/agents/project-overview.md",  # T37 C3（2026-12-04）项目说明书（注入主对话同源）
}
_CREDENTIAL_DOCS = {
    "todo": "plans/todo-2026-11.md",
}
_ALL = {**_PUBLIC_DOCS, **_CREDENTIAL_DOCS}

_ACCEPTANCE_DIR = "docs/acceptance"


def _acceptance_files() -> list:
    """docs/acceptance/ 下批次文件名（不含 README，按字典序=交付序）。
    目录列举即白名单——用户输入 tag 只能命中真实存在的文件名，路径由后端
    拼接，天然防穿越（与 _PUBLIC_DOCS 查表同口径）。"""
    try:
        names = [n for n in os.listdir(os.path.join(root_path(), _ACCEPTANCE_DIR))
                 if n.endswith(".md") and n != "README.md"]
    except OSError:
        return []
    return sorted(names)


def _serve(path: str, request: Request) -> Response:
    """读仓库文件回 markdown。ETag 条件请求（T67-A4）：内容 sha1 强校验器 +
    no-cache（每次必再验证）——爬虫重复抓取命中 304 省带宽，文件变内容
    变 ETag 自然失效（单事实源=仓库文件，ETag 与文件内容同源不漂移）。"""
    full = os.path.join(root_path(), path)
    if not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="文档缺失")
    with open(full, "r", encoding="utf-8") as f:
        content = f.read()
    etag = '"' + hashlib.sha1(content.encode("utf-8")).hexdigest() + '"'
    if request.headers.get("If-None-Match") == etag:
        return Response(status_code=304,
                        headers={"ETag": etag, "Cache-Control": "no-cache"})
    return Response(content=content, media_type="text/markdown; charset=utf-8",
                    headers={"ETag": etag, "Cache-Control": "no-cache"})


def _admin_jwt_ok(request: Request) -> bool:
    """凭据通道一：admin JWT（Authorization Bearer 优先，query ?token= 兜底）"""
    from api.v1.auth.utils import verify_token
    from api.v1.middleware import _extract_token

    token = _extract_token(request)
    if not token:
        return False
    try:
        payload = verify_token(token)
        return bool(payload) and payload.get("role") == "admin"
    except Exception:
        return False


def _device_admin_ok(request: Request) -> bool:
    """凭据通道二：设备凭据（X-Agent-Id/Secret）→ 绑定用户 role==admin"""
    from api.v1.agent.router import _verify_agent_secret, resolve_agent_uid

    agent_id = request.headers.get("X-Agent-Id", "")
    secret = request.headers.get("X-Agent-Secret", "")
    if not _verify_agent_secret(agent_id, secret):
        return False
    uid = resolve_agent_uid(agent_id)
    if not uid:
        return False
    from db.session import User, get_db

    try:
        with get_db().session() as sess:
            u = sess.query(User).filter_by(id=uid).first()
            return bool(u) and u.role == "admin"
    except Exception:
        return False


@router.get("/api/v1/agents/{name}.md")
async def serve_agent_doc(name: str, request: Request):
    """智能体面 markdown 直链。凭据文档先校验（403 说明需什么凭据），
    白名单外一律 404（不泄露文档是否存在）。

    T63（2026-12-11）：`acceptance-<tag>` 形态 = 验收批次清单（目录查表，
    验收清单不敏感公开，与旧 acceptance.md 同口径）。
    """
    if name in _CREDENTIAL_DOCS:
        if not (_admin_jwt_ok(request) or _device_admin_ok(request)):
            raise HTTPException(
                status_code=403,
                detail="待办看板需凭据：设备凭据（X-Agent-Id/X-Agent-Secret，绑定管理员）或管理员登录")
    if name in _ALL:
        return _serve(_ALL[name], request)
    if name.startswith("acceptance-"):
        tag = name[len("acceptance-"):]
        fname = f"{tag}.md"
        if fname in _acceptance_files():
            return _serve(f"{_ACCEPTANCE_DIR}/{fname}", request)
    raise HTTPException(status_code=404, detail="文档不存在")
