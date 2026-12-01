# -*- coding: utf-8 -*-
"""计划并行执行测试（T25 ①，2026-11-22）：依赖声明 + 并行认领。

覆盖：validate_steps 的 depends_on 校验/透传；claim_ready_plan_steps 的
依赖判定（隐式串行/显式并行/混合）；同计划并行上限；存量兼容。
"""
import json

import pytest

from db.session import get_db


def _db_or_skip():
    try:
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


def _mk_user(db, name):
    r = db.register_user(name, "test1234")
    if "error" in r:
        from db.session import User
        with db.session() as sess:
            return sess.query(User).filter_by(username=name).first().id
    return r["id"]


def _mk_plan(db, uid, steps, title="p"):
    from db.session import Plan, PlanStep
    with db.session() as sess:
        p = Plan(user_id=uid, title=title, goal="g", status="queued",
                 total_steps=len(steps))
        sess.add(p)
        sess.flush()
        for i, s in enumerate(steps, 1):
            sess.add(PlanStep(plan_id=p.id, user_id=uid, step_no=i,
                              skill=s.get("skill", "analysis"),
                              desc=s.get("desc", "d"),
                              params_json="{}",
                              depends_on=(json.dumps(s["depends_on"])
                                          if s.get("depends_on") is not None else None)))
        sess.commit()
        return p.id


def test_validate_depends_on_ok():
    from yuanai_core.pure.plan import validate_steps
    steps, err = validate_steps(json.dumps([
        {"skill": "analysis", "desc": "第一步"},
        {"skill": "analysis", "desc": "第二步", "depends_on": [1]},
        {"skill": "collection", "desc": "第三步", "depends_on": []},
    ]))
    assert not err
    assert steps[0]["depends_on"] is None       # 缺省 → 隐式串行
    assert steps[1]["depends_on"] == [1]
    assert steps[2]["depends_on"] == []         # 显式空 = 可并行


def test_validate_depends_on_rejects_self_and_bad():
    from yuanai_core.pure.plan import validate_steps
    _, err = validate_steps(json.dumps([
        {"skill": "analysis", "desc": "一", "depends_on": [1]},   # 依赖自身
    ]))
    assert err and "非法" in err
    _, err2 = validate_steps(json.dumps([
        {"skill": "analysis", "desc": "一", "depends_on": "1"},   # 非数组
    ]))
    assert err2 and "步骤号数组" in err2


def _cleanup_plans(db, uid):
    """删光该用户的计划与步骤（防残留：认领候选按 plan_id 排序 limit 40，
    残留 running 计划的 step2/3 依赖不满足、占满候选窗口，会让新计划
    step1 永远排不上——2026-12-01 实测 22 次残留即致 claim 返回空）"""
    from db.session import Plan, PlanStep
    with db.session() as sess:
        pids = [r[0] for r in sess.query(Plan.id).filter_by(user_id=uid).all()]
        sess.query(PlanStep).filter(PlanStep.plan_id.in_(pids)).delete(synchronize_session=False)
        sess.query(Plan).filter(Plan.id.in_(pids)).delete(synchronize_session=False)
        sess.commit()


def test_claim_implicit_serial_legacy(db):
    """存量兼容：depends_on 缺省 → 隐式依赖上一步（只认领第 1 步）"""
    uid = _mk_user(db, "__p_par_serial__")
    try:
        pid = _mk_plan(db, uid, [{"desc": "一"}, {"desc": "二"}, {"desc": "三"}])
        batch = db.claim_ready_plan_steps(uid, "dev-1", max_steps=3)
        assert len(batch) == 1
        assert batch[0]["step"]["step_no"] == 1  # 只有第 1 步就绪
    finally:
        _cleanup_plans(db, uid)


def test_claim_explicit_parallel_all(db):
    """显式 depends_on:[] → 全部无依赖步骤一次认领（并行）"""
    uid = _mk_user(db, "__p_par_all__")
    try:
        pid = _mk_plan(db, uid, [
            {"desc": "一", "depends_on": []},
            {"desc": "二", "depends_on": []},
            {"desc": "三", "depends_on": []},
        ])
        batch = db.claim_ready_plan_steps(uid, "dev-1", max_steps=3)
        assert len(batch) == 3
        assert {b["step"]["step_no"] for b in batch} == {1, 2, 3}
    finally:
        _cleanup_plans(db, uid)


def test_claim_mixed_deps(db):
    """混合依赖：1、2 并行（[]），3 依赖 1+2——首轮只认领 1、2"""
    uid = _mk_user(db, "__p_par_mix__")
    try:
        pid = _mk_plan(db, uid, [
            {"desc": "一", "depends_on": []},
            {"desc": "二", "depends_on": []},
            {"desc": "三", "depends_on": [1, 2]},
        ])
        batch = db.claim_ready_plan_steps(uid, "dev-1", max_steps=3)
        assert {b["step"]["step_no"] for b in batch} == {1, 2}
        # 步骤 1、2 完成后 → 步骤 3 就绪
        with db.session() as sess:
            from db.session import PlanStep
            sess.query(PlanStep).filter(PlanStep.plan_id == pid,
                                        PlanStep.step_no.in_((1, 2))).update(
                {"status": "done", "progress": 100}, synchronize_session=False)
            sess.commit()
        batch2 = db.claim_ready_plan_steps(uid, "dev-1", max_steps=3)
        assert len(batch2) == 1
        assert batch2[0]["step"]["step_no"] == 3
    finally:
        _cleanup_plans(db, uid)


def test_claim_max_steps_cap(db):
    """并行上限：max_steps=2 时 3 个无依赖步骤只认领 2 个"""
    uid = _mk_user(db, "__p_par_cap__")
    try:
        _mk_plan(db, uid, [
            {"desc": "一", "depends_on": []},
            {"desc": "二", "depends_on": []},
            {"desc": "三", "depends_on": []},
        ])
        batch = db.claim_ready_plan_steps(uid, "dev-1", max_steps=2)
        assert len(batch) == 2
    finally:
        _cleanup_plans(db, uid)


if __name__ == "__main__":
    print("测试入口：pytest test/test_plan_parallel.py -v")
