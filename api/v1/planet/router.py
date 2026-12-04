"""知识星球 API — 星球/导图/笔记/导入任务

- 所有端点鉴权走全局中间件；所有权校验在 store（越权一律 404）
- 耗时操作（解析/落盘）放 planet 线程池 + jobs 表轮询
- 图片资产走 query token（<img> 无法带 Authorization 头），见 middleware._extract_token
"""
import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from api.v1.planet import store
from db.session import get_db

router = APIRouter(prefix="/api/v1/planet", tags=["planet"])

# 知识星球专用线程池（导入/转换共用，最多 2 个并发）
_planet_executor = ThreadPoolExecutor(max_workers=2)

# T23-P2：_uid 收口 middleware.require_user（三份重复合一）
from api.v1.middleware import require_user as _uid


class PlanetBody(BaseModel):
    name: str
    description: str = ""
    sort_order: int = 0


class PlanetPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None


class NoteBody(BaseModel):
    title: str = ""
    content: str
    planet_id: int = 0
    map_id: Optional[int] = None


class VerifyBody(BaseModel):
    verified: bool = True


def _job_json(j: dict, uid: int) -> dict:
    """轮询响应；超时看门狗把假死 running 判为 failed"""
    store.apply_job_watchdog(get_db(), j["id"], uid, j)
    return {"id": j["id"], "job_type": j["job_type"], "status": j["status"],
            "progress": j["progress"], "total_steps": j["total_steps"],
            "done_steps": j["done_steps"], "message": j["message"], "error": j["error"],
            "result_json": j["result_json"], "planet_id": j["planet_id"], "map_id": j["map_id"]}


# ====================== 星球 CRUD ======================

@router.get("/list")
def list_planets(request: Request):
    uid = _uid(request)
    return {"planets": get_db().list_planets(uid)}


@router.post("/")
def create_planet(request: Request, body: PlanetBody):
    uid = _uid(request)
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="星球名称不能为空")
    p = get_db().create_planet(uid, body.name.strip(), body.description, body.sort_order)
    return {"ok": True, "planet": p}


@router.patch("/{pid}")
def update_planet(request: Request, pid: int, body: PlanetPatch):
    uid = _uid(request)
    store.owned_planet(pid, uid)
    ok = get_db().update_planet(pid, uid, name=body.name, description=body.description,
                                sort_order=body.sort_order)
    return {"ok": ok}


@router.delete("/{pid}")
def delete_planet(request: Request, pid: int):
    uid = _uid(request)
    store.delete_planet_cascade(uid, pid)
    return {"ok": True}


# ====================== 导图 ======================

@router.get("/{pid}/maps")
def list_maps(request: Request, pid: int):
    uid = _uid(request)
    store.owned_planet(pid, uid)
    return {"maps": get_db().list_maps(pid, user_id=uid)}


@router.post("/{pid}/import")
async def import_maps(request: Request, pid: int,
                      files: list[UploadFile] = File(...),
                      paths: list[str] = Form(default=[])):
    """批量导入（多文件 / webkitdirectory 文件夹）。files 与 paths 平行对齐。"""
    uid = _uid(request)
    store.owned_planet(pid, uid)
    if get_db().has_running_job(uid, "import"):
        raise HTTPException(status_code=409, detail="已有导入任务进行中，请稍候")

    # 先把字节读进内存再交给线程池（UploadFile 在请求结束后即被关闭）
    items: list[tuple[str, str, bytes]] = []
    for i, f in enumerate(files):
        raw = await f.read()
        rel = paths[i] if i < len(paths) else (f.filename or "")
        items.append((f.filename or "", rel, raw))
    if not items:
        raise HTTPException(status_code=400, detail="未收到文件")

    # 星球路由：paths 首段目录名自动归星（仅当全部属于同一目录时）
    auto_planet = ""
    if paths and all("/" in p for p in paths):
        first = paths[0].split("/")[0]
        if first and all(p.split("/")[0] == first for p in paths):
            auto_planet = first

    job_id = get_db().create_job(uid, "import", planet_id=pid)
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_planet_executor, store.run_import, job_id, uid, pid, items, auto_planet)
    return {"ok": True, "job_id": job_id}


@router.get("/maps/{mid}")
def get_map(request: Request, mid: int):
    uid = _uid(request)
    return {"map": store.owned_map(mid, uid)}


@router.get("/maps/{mid}/tree")
def get_map_tree(request: Request, mid: int):
    uid = _uid(request)
    m = store.owned_map(mid, uid)
    path = os.path.join(store.map_dir(uid, m["planet_id"], mid), "tree.json")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="树文件不存在")
    return FileResponse(path, media_type="application/json")


@router.get("/maps/{mid}/outline")
def get_map_outline(request: Request, mid: int):
    uid = _uid(request)
    m = store.owned_map(mid, uid)
    path = os.path.join(store.map_dir(uid, m["planet_id"], mid), "outline.md")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="大纲文件不存在")
    return FileResponse(path, media_type="text/markdown; charset=utf-8")


@router.get("/maps/{mid}/origin")
def get_map_origin(request: Request, mid: int):
    """导图原始文件（万兴 html 导出为自包含可交互页面——原布局/配色/图片全保留）

    S1.2：用户上传的 html 以不透明源沙箱运行（CSP sandbox），即使内嵌恶意脚本
    也读不到本站存储；前端 iframe 同步加 sandbox="allow-scripts" 双保险。
    """
    uid = _uid(request)
    m = store.owned_map(mid, uid)
    mdir = store.map_dir(uid, m["planet_id"], mid)
    candidates = [f for f in os.listdir(mdir) if f.startswith("origin.")]
    if not candidates:
        raise HTTPException(status_code=404, detail="该导图没有原始文件")
    path = os.path.join(mdir, candidates[0])
    media = "text/html" if candidates[0].endswith(".html") else "application/octet-stream"
    headers = {"Cache-Control": "private, max-age=600"}
    if media == "text/html":
        headers.update({
            "Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'",
            "X-Content-Type-Options": "nosniff",
        })
    return FileResponse(path, media_type=media, headers=headers)


@router.delete("/maps/{mid}")
def delete_map(request: Request, mid: int):
    uid = _uid(request)
    store.delete_map_cascade(uid, mid)
    return {"ok": True}


@router.post("/maps/{mid}/convert")
async def convert_map(request: Request, mid: int):
    """启动「导图 → 文章化笔记」转换任务，立即返回 job_id（前端轮询进度）"""
    uid = _uid(request)
    m = store.owned_map(mid, uid)
    if get_db().has_running_job(uid, "convert"):
        raise HTTPException(status_code=409, detail="已有转换任务进行中，请稍候（防连点烧钱）")
    # 上次进程被杀等异常留下的假 converting 状态：无运行中任务即可重试
    if m["status"] == "converting":
        get_db().update_map(mid, uid, status="imported", error="")
    job_id = get_db().create_job(uid, "convert", planet_id=m["planet_id"], map_id=mid)
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_planet_executor, store.run_convert, job_id, uid, mid)
    return {"ok": True, "job_id": job_id}


# ====================== 笔记 ======================

@router.get("/notes")
def list_notes(request: Request, pid: int = 0, mid: int = 0):
    uid = _uid(request)
    return {"notes": get_db().list_notes(uid, planet_id=pid or None, map_id=mid or None)}


@router.get("/notes/lookup")
def lookup_note(request: Request, title: str = ""):
    """wiki 链接解析（T37-C5）：按标题精确查找本人笔记——跳转/创建判定。
    必须注册在 /notes/{nid} 之前（FastAPI 按声明序匹配）"""
    uid = _uid(request)
    t = title.strip()
    if not t:
        raise HTTPException(status_code=400, detail="标题不能为空")
    return {"note": get_db().find_note_by_title(uid, t)}


@router.get("/notes/{nid}")
def get_note(request: Request, nid: int):
    uid = _uid(request)
    return {"note": store.owned_note(nid, uid)}


@router.get("/notes/{nid}/backlinks")
def note_backlinks(request: Request, nid: int):
    """反向链接（T37-C5，大融合愿景原则①）：正文含 [[本笔记标题]] 的其他笔记"""
    uid = _uid(request)
    note = store.owned_note(nid, uid)
    if not note.get("title"):
        return {"backlinks": []}
    return {"backlinks": get_db().backlink_notes(uid, nid, note["title"])}


@router.put("/notes/{nid}")
def update_note(request: Request, nid: int, body: NoteBody):
    """编辑笔记（用户手改，source 转 user），保存后重建检索索引；
    P2：内容变化 → AI 字段自动刷新（fire-and-forget，源变 hash 检测）"""
    uid = _uid(request)
    note = store.owned_note(nid, uid)
    db = get_db()
    ok = db.update_note(nid, uid, content=body.content, title=body.title or None,
                        summary=None, source="user")
    if ok and note.get("map_id"):
        store.index_note(db, uid, note["planet_id"], note["map_id"], body.content)
    if ok:
        try:
            from api.v1.planet.note_fields import maybe_schedule_note_fields
            maybe_schedule_note_fields(uid, nid)
        except Exception:
            logger.warning("笔记 AI 字段调度失败（不影响保存）", exc_info=True)
    return {"ok": ok}


@router.post("/notes/{nid}/verify")
def verify_note(request: Request, nid: int, body: VerifyBody):
    """复审徽章（P2）：人确认/撤销「已验证」——内容正确性的公开背书"""
    uid = _uid(request)
    store.owned_note(nid, uid)
    db = get_db()
    r = db.verify_note(nid, uid, bool(body.verified))
    if not r:
        raise HTTPException(status_code=404, detail="笔记不存在")
    return {"ok": True, "verified": r["verified"]}


@router.post("/notes")
def create_note(request: Request, body: NoteBody):
    """新建自由笔记（可挂在星球下，不关联导图）；P2：AI 字段自动填充"""
    uid = _uid(request)
    pid = body.planet_id
    if not pid:
        pid = store._resolve_planet(get_db(), uid, "收件箱")
    store.owned_planet(pid, uid)
    db = get_db()
    nid = db.add_note(uid, pid, body.map_id, body.title or "未命名笔记",
                      body.content, source="user")
    if body.map_id:
        store.index_note(db, uid, pid, body.map_id, body.content)
    try:
        from api.v1.planet.note_fields import maybe_schedule_note_fields
        maybe_schedule_note_fields(uid, nid)
    except Exception:
        logger.warning("笔记 AI 字段调度失败（不影响创建）", exc_info=True)
    return {"ok": True, "note_id": nid}


@router.delete("/notes/{nid}")
def delete_note(request: Request, nid: int):
    uid = _uid(request)
    db = get_db()
    row = db.delete_note(nid, uid)
    if not row:
        raise HTTPException(status_code=404, detail="笔记不存在")
    if row.get("map_id"):
        from yuanai_core.rag import remove_source
        try:
            remove_source(store.source_of_note(uid, row["planet_id"], row["map_id"]), user_id=uid)
        except Exception:
            pass
    return {"ok": True}


# ====================== 检索 / 重建 ======================

@router.get("/search")
async def search_planet(request: Request, q: str = "", pid: int = 0, top_k: int = 5):
    """知识星球内检索（结构化 hits，仅共享+自己的私有）"""
    uid = _uid(request)
    if not q.strip():
        return {"query": q, "results": []}
    from yuanai_core.rag import search_knowledge_hits

    sources = None
    if pid:
        store.owned_planet(pid, uid)
        sources = []
        for m in get_db().list_maps(pid, user_id=uid):
            sources.append(store.source_of_map(uid, pid, m["id"]))
            sources.append(store.source_of_note(uid, pid, m["id"]))
        if not sources:
            return {"query": q, "results": []}
    loop = asyncio.get_running_loop()
    hits = await loop.run_in_executor(
        _planet_executor, search_knowledge_hits, q, top_k, sources, uid, False)
    return {"query": q, "results": hits}


@router.post("/reindex")
async def reindex(request: Request):
    """重建我的全部知识星球索引（Milvus 丢数据时自救；job 轮询进度）"""
    uid = _uid(request)
    if get_db().has_running_job(uid, "reindex"):
        raise HTTPException(status_code=409, detail="已有重建任务进行中，请稍候")
    job_id = get_db().create_job(uid, "reindex")
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_planet_executor, _run_reindex, job_id, uid)
    return {"ok": True, "job_id": job_id}


def _run_reindex(job_id: int, uid: int):
    """重建执行体：遍历星球 → 重读 tree.json/笔记 → 重新入库"""
    import json as _json

    db = get_db()
    total = done = 0

    def report(msg: str):
        db.update_job(job_id, uid, progress=int(done / max(total, 1) * 100),
                      total_steps=total, done_steps=done, message=msg[:500])

    try:
        work = []
        for p in db.list_planets(uid):
            for m in db.list_maps(p["id"], user_id=uid):
                work.append((p["id"], m["id"]))
                for n in db.list_notes(uid, map_id=m["id"]):
                    work.append((p["id"], m["id"], n["id"]))
        total = len(work) or 1

        seen_notes = set()
        for item in work:
            pid, mid = item[0], item[1]
            tpath = os.path.join(store.map_dir(uid, pid, mid), "tree.json")
            if os.path.isfile(tpath):
                with open(tpath, encoding="utf-8") as f:
                    store.index_map(db, uid, pid, mid, _json.load(f))
            if len(item) == 3 and item[2] not in seen_notes:
                seen_notes.add(item[2])
                n = db.get_note(item[2], user_id=uid)
                if n:
                    store.index_note(db, uid, pid, mid, n["content"])
            done += 1
            report(f"重建中 {done}/{total}")
        db.update_job(job_id, uid, status="done", progress=100, message="索引重建完成")
    except Exception as e:
        db.update_job(job_id, uid, status="failed", error=str(e)[:1000])


# ====================== 任务 ======================

@router.get("/jobs/{jid}")
def get_job(request: Request, jid: int):
    uid = _uid(request)
    j = store.owned_job(jid, uid)
    return _job_json(j, uid)


# ====================== 图片资产（query token 鉴权） ======================

@router.get("/asset/{pid}/{mid}/{filename}")
def serve_asset(request: Request, pid: int, mid: int, filename: str):
    uid = _uid(request)
    m = store.owned_map(mid, uid)
    if m["planet_id"] != pid:
        raise HTTPException(status_code=404, detail="资源不存在")
    base = os.path.realpath(os.path.join(store.assets_dir(uid, pid, mid), ""))
    fp = os.path.normpath(os.path.join(base, filename))
    # realpath 归一化防路径穿越（照 chat/router.py 图片服务安全写法）
    if not fp.startswith(base) or not os.path.isfile(fp):
        raise HTTPException(status_code=404, detail="资源不存在")
    return FileResponse(fp, headers={"Cache-Control": "private, max-age=600",
                                     "X-Content-Type-Options": "nosniff"})
