# -*- coding: utf-8 -*-
"""T44 生态模型模拟测试（2026-12-06）：
引擎单测（确定性/震荡涌现/护栏 fail-closed/截断/超时）+ 端点（鉴权/模型与
参数白名单/计费 402/帧采样截断/seed 可复现）。"""

import pytest

from yuanai_core.pure import ecosim
from yuanai_core.pure.ecosim import (SimError, run_lv, run_wolf_sheep,
                                     validate_params)


# ---------------------------------------------------------------------------
# L1 Lotka-Volterra
# ---------------------------------------------------------------------------

def test_lv_basic_shape():
    r = run_lv()
    assert r["model"] == "lv"
    assert len(r["series"]) == 400
    assert r["series"][0]["t"] == 0.0
    assert r["series"][0]["prey"] == 40.0
    # 守恒量自检：H = δx − γlnx + βy − αlny 沿轨迹相对波动小
    assert r["summary"]["conservation_error"] < 0.1
    assert r["summary"]["peak_prey"] > 0 and r["summary"]["peak_predator"] > 0


def test_lv_determinism():
    assert run_lv()["series"] == run_lv()["series"]
    assert run_lv(seed=7)["series"] == run_lv(seed=7)["series"]


def test_lv_whitelist_rejects():
    for bad in ({"steps": 501}, {"alpha": -1}, {"bogus": 1}, {"duration": 1000}):
        with pytest.raises(SimError):
            validate_params("lv", bad)


# ---------------------------------------------------------------------------
# L2 狼羊草 ABM
# ---------------------------------------------------------------------------

def test_abm_default_emerges_cycle():
    """默认参数（seed 1 定版扫描值）：涌现捕食-被捕食周期震荡，无灭绝。"""
    r = run_wolf_sheep()
    s = r["summary"]
    assert len(r["series"]) == 400
    assert s["extinctions"] == []
    # 震荡涌现：狼峰滞后羊峰（经典相位差）——羊峰先于狼峰
    ws = r["series"]
    sheep_peak = max(ws, key=lambda x: x["sheep"])["step"]
    wolf_peak = max(ws, key=lambda x: x["wolves"])["step"]
    assert sheep_peak < wolf_peak
    assert s["peak_sheep"] > s["final_sheep"]  # 有起有落


def test_abm_determinism():
    a, b = run_wolf_sheep(seed=3), run_wolf_sheep(seed=3)
    assert a["series"] == b["series"] and a["frames"] == b["frames"]


def test_abm_frames_sampling_and_chars():
    """帧采样降频：400 步 → ≤60 帧等距采样，末帧必含，字符集合法。"""
    r = run_wolf_sheep({"max_steps": 400, "grid": 32})
    frames = r["frames"]
    assert len(frames) <= 60
    steps = [f["step"] for f in frames]
    assert steps[-1] == 400  # 末帧必含（动画收尾在最终状态）
    spacing = [steps[i] - steps[i - 1] for i in range(1, len(steps))]
    assert all(s == spacing[0] for s in spacing[:-1])  # 等距采样
    g = r["params"]["grid"]
    for f in frames:
        assert len(f["grid"]) == g
        assert all(len(row) == g for row in f["grid"])
        assert set("".join(f["grid"])) <= set(".gsw")


def test_abm_wolf_only_extinct():
    r = run_wolf_sheep({"sheep0": 0, "wolves0": 10, "max_steps": 50})
    assert r["summary"]["final_wolves"] == 0
    assert "狼" in r["summary"]["extinctions"]


def test_abm_sheep_only_bounded():
    """无狼时羊受草资源约束，不能指数爆炸（护栏前自检）。"""
    r = run_wolf_sheep({"wolves0": 0, "sheep0": 100, "max_steps": 200})
    assert r["summary"]["peak_sheep"] < 1000
    assert r["summary"]["final_wolves"] == 0


def test_abm_whitelist_rejects():
    for bad in ({"grid": 41}, {"grid": 9}, {"max_steps": 501},
                {"wolf_gain": -1}, {"sheep0": 2001}, {"bogus": 1},
                {"wolf_reproduce": 0.6}):
        with pytest.raises(SimError):
            validate_params("wolf-sheep", bad)


def test_validate_type_rejects():
    with pytest.raises(SimError):
        validate_params("wolf-sheep", {"grid": "abc"})
    with pytest.raises(SimError):
        validate_params("lv", "not-a-dict")


def test_seed_validation():
    for bad in (-1, "x", 2**31):
        with pytest.raises(SimError):
            run_lv(seed=bad)


def test_timeout_guard():
    with pytest.raises(SimError, match="超时"):
        run_wolf_sheep({"max_steps": 400, "grid": 40}, timeout=0)


def test_pop_cap_guard(monkeypatch):
    monkeypatch.setattr(ecosim, "POP_CAP", 50)
    with pytest.raises(SimError, match="护栏"):
        run_wolf_sheep({"max_steps": 100})


# ---------------------------------------------------------------------------
# 端点 POST /api/v1/simulation/run
# ---------------------------------------------------------------------------

def _billing_off(monkeypatch):
    """计费护栏关闭：端点 200 用例不受免费额度干扰（用例间不共享配额）。"""
    import config.settings as s
    monkeypatch.setitem(s.SCRIPT_BILLING, "enabled", False)


def test_sim_unauth_401(client):
    resp = client.post("/api/v1/simulation/run", json={"model": "lv"})
    assert resp.status_code == 401


def test_sim_unknown_model_400(client, auth_headers):
    resp = client.post("/api/v1/simulation/run", json={"model": "maze"},
                       headers=auth_headers)
    assert resp.status_code == 400
    assert "未知模型" in resp.json()["detail"]


def test_sim_bad_params_400(client, auth_headers):
    resp = client.post("/api/v1/simulation/run",
                       json={"model": "wolf-sheep", "params": {"grid": 999}},
                       headers=auth_headers)
    assert resp.status_code == 400
    assert "网格边长" in resp.json()["detail"]


def test_sim_run_lv_200(client, auth_headers, monkeypatch):
    _billing_off(monkeypatch)
    resp = client.post("/api/v1/simulation/run",
                       json={"model": "lv", "params": {"steps": 100}},
                       headers=auth_headers)
    assert resp.status_code == 200
    d = resp.json()
    assert d["model"] == "lv" and len(d["series"]) == 100
    assert d["params"]["steps"] == 100
    assert d["summary"]["conservation_error"] < 0.1


def test_sim_run_wolf_sheep_truncation(client, auth_headers, monkeypatch):
    """截断纪律：500 步 → series 500 点、frames ≤60 帧（帧采样降频）。"""
    _billing_off(monkeypatch)
    resp = client.post("/api/v1/simulation/run",
                       json={"model": "wolf-sheep",
                             "params": {"max_steps": 500, "grid": 40, "sheep0": 50}},
                       headers=auth_headers)
    assert resp.status_code == 200
    d = resp.json()
    assert len(d["series"]) == 500
    assert len(d["frames"]) <= 60
    assert all(len("".join(f["grid"])) == 40 * 40 for f in d["frames"])


def test_sim_seed_reproducible(client, auth_headers, monkeypatch):
    _billing_off(monkeypatch)
    body = {"model": "wolf-sheep", "params": {"max_steps": 50}, "seed": 9}
    a = client.post("/api/v1/simulation/run", json=body, headers=auth_headers).json()
    b = client.post("/api/v1/simulation/run", json=body, headers=auth_headers).json()
    assert a["series"] == b["series"]
    body["seed"] = 10
    c = client.post("/api/v1/simulation/run", json=body, headers=auth_headers).json()
    assert c["series"] != a["series"]


def _redis_or_skip():
    try:
        from db.redis_client import get_redis
        rds = get_redis()
        rds.ping()
        return rds
    except Exception as e:
        pytest.skip(f"Redis 不可用: {type(e).__name__}")


def test_sim_quota_free_then_402(client):
    """计费护栏：独立 sim_free 池免费 2 次 → 余额 0 第三次 402（人话）。"""
    rds = _redis_or_skip()
    from db.session import get_db
    db = get_db()
    name = "__sim_quota__"
    r = db.register_user(name, "test1234")
    uid = r["id"]
    try:
        rds.delete(f"sim_free:{uid}")
        login = client.post("/api/v1/auth/login",
                            json={"username": name, "password": "test1234"})
        h = {"Authorization": f"Bearer {login.json()['token']}"}
        body = {"model": "lv", "params": {"steps": 10}}
        assert client.post("/api/v1/simulation/run", json=body,
                           headers=h).status_code == 200
        assert client.post("/api/v1/simulation/run", json=body,
                           headers=h).status_code == 200
        resp = client.post("/api/v1/simulation/run", json=body, headers=h)
        assert resp.status_code == 402
        assert "免费" in resp.json()["detail"]
    finally:
        from db.session import User, ScriptCall
        with db.session() as sess:
            u = sess.query(User).filter_by(id=uid).first()
            if u:
                sess.query(ScriptCall).filter_by(user_id=uid).delete()
                sess.delete(u)
                sess.commit()
        try:
            rds.delete(f"sim_free:{uid}")
        except Exception:
            pass
