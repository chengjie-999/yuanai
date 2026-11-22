# -*- coding: utf-8 -*-
"""对话沉淀候选区端点（T6-P1，2026-11-21；设计 plans/planet-candidates-2026-11.md）

AI 写回提案制的人确认侧：候选（pending）列表 → 采纳（晋升星球笔记，
source=ai 标识）/ 拒绝（保留可反悔）/ 回滚（accepted → 删除晋升笔记 +
候选回 pending——用户明确反向操作的例外）。全部 JWT 归属校验。
"""

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api/v1/planet", tags=["planet-candidates"])


def _uid(request: Request) -> int:
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    return uid


@router.get("/candidates")
async def list_candidates(request: Request, status: str = "pending",
                          session_id: str = "", limit: int = 50):
    """候选列表（默认 pending；status 白名单 pending/rejected/accepted/archived）。
    session_id 可选按会话过滤（对话页轻提示用）。"""
    if status not in ("pending", "rejected", "accepted", "archived"):
        raise HTTPException(status_code=400, detail="status 不合法")
    from db.session import get_db
    db = get_db()
    uid = _uid(request)
    items = db.list_candidate_notes(uid, status, min(int(limit), 100), session_id)
    counts = {}
    if status == "pending" and not session_id:
        counts["pending"] = len(items)
    return {"items": items, "counts": counts}


@router.post("/candidates/{cid}/accept")
async def accept_candidate(cid: int, request: Request):
    """采纳：候选晋升星球笔记（调既有创建链 planet_notes + 归属校验；v1 只做
    线性笔记挂星球，导图节点晋升挂账）。source=ai（AI 生成标识）。

    T23-P1（2026-11-22 事务化）：pending → accepting 占位（CAS）→ 建笔记 →
    accepting → accepted 回填；建笔记失败补偿回 pending（可再次采纳），
    回填失败补偿删笔记——任一步失败不留孤儿笔记、不锁死候选。
    """
    from api.v1.planet import store
    from db.session import get_db

    db = get_db()
    uid = _uid(request)
    cand = db.get_candidate_note(uid, cid)
    if not cand:
        raise HTTPException(status_code=404, detail="候选不存在")
    if cand["status"] != "pending":
        raise HTTPException(status_code=400, detail="仅 pending 候选可采纳")
    if not db.claim_candidate_note(uid, cid):
        raise HTTPException(status_code=400, detail="候选状态已变化，请刷新后重试")

    pid = store._resolve_planet(db, uid, cand["suggest_planet"] or "收件箱")
    try:
        nid = db.add_note(uid, pid, 0, cand["title"] or "未命名笔记",
                          cand["summary"], source="ai", model="candidate_gen")
    except Exception:
        db.revert_candidate_note(uid, cid)  # 补偿：占位回 pending
        raise HTTPException(status_code=500, detail="晋升失败，请稍后重试")
    if not db.finish_candidate_note(uid, cid, pid, nid):
        # 补偿：回填失败 → 删掉刚建的笔记（防孤儿）+ 候选回 pending
        try:
            db.delete_note(nid, uid)
        except Exception:
            pass
        db.revert_candidate_note(uid, cid)
        raise HTTPException(status_code=500, detail="晋升状态回写失败，请重试")
    return {"ok": True, "planet_id": pid, "note_id": nid}


@router.post("/candidates/{cid}/reject")
async def reject_candidate(cid: int, request: Request):
    """拒绝：pending → rejected（保留可见，可反悔重采）"""
    from db.session import get_db
    db = get_db()
    uid = _uid(request)
    if not db.reject_candidate_note(uid, cid):
        raise HTTPException(status_code=404, detail="候选不存在或状态不允许拒绝")
    return {"ok": True}


@router.post("/candidates/{cid}/rollback")
async def rollback_candidate(cid: int, request: Request):
    """回滚：accepted → 删除晋升的星球笔记 + 候选回 pending（用户明确反向
    操作——「只归档不删除」纪律的例外）。

    T23-P1（2026-11-22 顺序修复）：先删笔记（+索引）→ 再 CAS 状态回写——
    原实现先改状态再删笔记，删除失败会留下「已回 pending 但笔记还在」的
    孤儿（再次采纳又晋升出第二条重复笔记）。
    """
    from api.v1.planet import store
    from db.session import get_db

    db = get_db()
    uid = _uid(request)
    r = db.get_accepted_candidate(uid, cid)
    if not r:
        raise HTTPException(status_code=404, detail="候选不存在或非已采纳状态")
    nid = r.get("note_id", 0)
    if nid:
        row = db.delete_note(nid, uid)
        if row and row.get("map_id"):
            from yuanai_core.rag import remove_source
            try:
                remove_source(store.source_of_note(uid, row["planet_id"], row["map_id"]),
                              user_id=uid)
            except Exception:
                pass
    db.rollback_candidate_note(uid, cid)  # CAS 回写（失败=被并发处理，已删笔记是用户意图）
    return {"ok": True}
