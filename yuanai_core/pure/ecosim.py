# -*- coding: utf-8 -*-
"""生态模型模拟引擎（T44-C1，2026-12-06）——云端受控端点的纯计算核心。

模型谱系两层（MVP，方案 plans/ecosystem-simulation-2026-12.md D1=B）：
- L1 Lotka-Volterra ODE（scipy.integrate.solve_ivp）：教学基线，
  输出种群时序 + 守恒量自检（H = δx − γlnx + βy − αlny 沿轨迹近似恒定）
- L2 狼羊草空间 ABM（NetLogo Wolf-Sheep-Predation 经典规则）：
  网格世界——狼吃羊/羊吃草/能量消耗/按能量繁殖/草再生，涌现动态平衡

护栏纪律（CLAUDE.md #3 截断 / #9 失败可感知 / 成本护栏）：
- 参数白名单：SPEC 表 + 类型/范围校验，未知参数 fail-closed 人话报错
- 资源上限：步数 ≤500 / 网格 ≤40 / 种群 ≤50000 硬顶，超时按步检查
- 确定性：numpy RandomState 固定 seed 可复现
- 输出截断：帧采样降频（400 步动画存 ≤60 帧），数值四舍五入压缩

纯模块纪律：只 import numpy/scipy/stdlib，禁 config/db/langchain。
"""
import math
import time

import numpy as np
from scipy.integrate import solve_ivp

# 资源护栏（成本护栏纪律）
MAX_STEPS = 500        # 模拟步数上限
MAX_GRID = 40          # 网格边长上限
POP_CAP = 50_000       # 狼+羊总种群硬顶
MAX_FRAMES = 60        # 动画帧数上限（帧采样降频）
DEFAULT_TIMEOUT = 10.0  # 秒


class SimError(ValueError):
    """模拟参数/资源错误——message 直接给用户看（人话，纪律 #9）。"""


# ---------------------------------------------------------------------------
# 参数白名单（SPEC = 默认值 + 类型 + 范围；未知参数拒绝）
# ---------------------------------------------------------------------------

def _spec(default, lo, hi, cast):
    return {"default": default, "lo": lo, "hi": hi, "cast": cast}


LV_SPEC = {
    "alpha": _spec(1.0, 0.0, 5.0, float),        # 猎物自然增长率
    "beta": _spec(0.1, 0.0, 1.0, float),         # 捕食率
    "delta": _spec(0.1, 0.0, 1.0, float),        # 捕食转化率
    "gamma": _spec(0.5, 0.0, 5.0, float),        # 捕食者自然死亡率
    "prey0": _spec(40.0, 1.0, 10000.0, float),   # 初始猎物
    "predator0": _spec(9.0, 1.0, 10000.0, float),  # 初始捕食者
    "duration": _spec(30.0, 1.0, 100.0, float),  # 模拟时长（时间单位）
    "steps": _spec(400, 10, MAX_STEPS, int),     # 输出点数（≤500）
}

# 默认值经 seed 1-8 扫描定版（2026-12-06 实测）：wolves0=20 + wolf_gain=30
# 达 8/8 共存零灭绝（NetLogo 原始 50/20 值在离散网格下狼高概率灭绝——
# 50 狼吃羊速率超羊再生，羊崩后狼在草恢复前饿死）。默认 seed=1（经典
# 捕食-被捕食震荡：羊峰→狼峰滞后→双崩→羊恢复→狼反弹）；涌现周期震荡是
# 目标行为，用户改参数导致局部灭绝也是合法结果（summary.extinctions 呈现）。
ABM_SPEC = {
    "grid": _spec(32, 10, MAX_GRID, int),            # 网格边长
    "wolves0": _spec(20, 0, 500, int),               # 初始狼数
    "sheep0": _spec(100, 0, 2000, int),              # 初始羊数
    "wolf_gain": _spec(30.0, 1.0, 100.0, float),     # 每吃一只羊获能
    "sheep_gain": _spec(4.0, 0.5, 50.0, float),      # 每吃一口草获能
    "wolf_reproduce": _spec(0.05, 0.0, 0.5, float),  # 狼繁殖概率
    "sheep_reproduce": _spec(0.04, 0.0, 0.5, float), # 羊繁殖概率
    "grass_regrow_time": _spec(30, 1, 100, int),     # 草被吃后再生步数（NetLogo=30）
    "max_steps": _spec(400, 10, MAX_STEPS, int),     # 模拟步数（≤500）
}

SPECS = {"lv": LV_SPEC, "wolf-sheep": ABM_SPEC}

# 中文名（参数人话报错与摘要用）
PARAM_NAMES = {
    "alpha": "猎物增长率", "beta": "捕食率", "delta": "转化率", "gamma": "捕食者死亡率",
    "prey0": "初始猎物", "predator0": "初始捕食者", "duration": "模拟时长", "steps": "输出点数",
    "grid": "网格边长", "wolves0": "初始狼数", "sheep0": "初始羊数",
    "wolf_gain": "狼获能", "sheep_gain": "羊获能",
    "wolf_reproduce": "狼繁殖率", "sheep_reproduce": "羊繁殖率",
    "grass_regrow_time": "草再生步数", "max_steps": "模拟步数",
}


def validate_params(model: str, params) -> dict:
    """参数白名单校验：未知参数/类型错/超范围 → SimError（人话）；返回补齐默认值的 dict。"""
    spec = SPECS.get(model)
    if spec is None:
        raise SimError(f"未知模型：{model}（可选 lv / wolf-sheep）")
    if not isinstance(params, dict):
        raise SimError("params 必须是对象")
    out = {}
    for k, v in params.items():
        s = spec.get(k)
        if s is None:
            raise SimError(f"未知参数：{k}")
        try:
            v2 = s["cast"](v)
        except (TypeError, ValueError):
            raise SimError(f"参数 {k} 无法解析：{v!r}")
        if not (s["lo"] <= v2 <= s["hi"]):
            raise SimError(f"参数 {PARAM_NAMES.get(k, k)} 超出范围 [{s['lo']}, {s['hi']}]")
        out[k] = v2
    for k, s in spec.items():
        out.setdefault(k, s["default"])
    return out


def _check_seed(seed) -> int:
    try:
        s = int(seed)
    except (TypeError, ValueError):
        raise SimError(f"seed 无法解析：{seed!r}")
    if not (0 <= s <= 2**31 - 1):
        raise SimError("seed 超出范围 [0, 2147483647]")
    return s


# ---------------------------------------------------------------------------
# L1 Lotka-Volterra ODE
# ---------------------------------------------------------------------------

def run_lv(params=None, seed=1, timeout=DEFAULT_TIMEOUT, max_frames=MAX_FRAMES):
    """Lotka-Volterra 捕食者-猎物模型。

    返回 {"model": "lv", "params": {...}, "seed": int,
          "series": [{"t":, "prey":, "predator":}, ...],
          "conservation_error": float|None}。
    conservation_error = 守恒量 H 沿轨迹相对波动（数值自检，None 表示
    种群过低 ln 溢出不计算）。"""
    p = validate_params("lv", params or {})
    _check_seed(seed)
    deadline = time.monotonic() + timeout

    def deriv(_t, y, alpha, beta, delta, gamma):
        x, z = y
        return [alpha * x - beta * x * z, delta * x * z - gamma * z]

    y0 = [p["prey0"], p["predator0"]]
    t_eval = np.linspace(0.0, p["duration"], p["steps"])
    sol = solve_ivp(deriv, (0.0, p["duration"]), y0, t_eval=t_eval,
                    args=(p["alpha"], p["beta"], p["delta"], p["gamma"]))
    prey, predator = sol.y[0], sol.y[1]
    if time.monotonic() > deadline:
        raise SimError("模拟超时，请减小 duration 或 steps")

    # 守恒量 H = δx − γlnx + βy − αlny 沿轨迹近似恒定（与解析性质对比）
    cons = None
    if prey.min() > 0.01 and predator.min() > 0.01:
        h = (p["delta"] * prey - p["gamma"] * np.log(prey)
             + p["beta"] * predator - p["alpha"] * np.log(predator))
        cons = round(float((h.max() - h.min()) / abs(h.mean())), 6)

    series = [{"t": round(float(t), 3), "prey": round(float(x), 2),
               "predator": round(float(z), 2)}
              for t, x, z in zip(t_eval, prey, predator)]
    summary = {
        "final_prey": round(float(prey[-1]), 2),
        "final_predator": round(float(predator[-1]), 2),
        "peak_prey": round(float(prey.max()), 2),
        "peak_predator": round(float(predator.max()), 2),
        "conservation_error": cons,
    }
    return {"model": "lv", "params": p, "seed": int(seed),
            "series": series, "summary": summary}


# ---------------------------------------------------------------------------
# L2 狼羊草空间 ABM（NetLogo Wolf-Sheep-Predation 经典规则）
# ---------------------------------------------------------------------------

def _move(pos, g, rng):
    """每只向 8 邻域随机移一格（torus 环绕，NetLogo 惯例）。"""
    n = pos.shape[0]
    if n:
        pos[:, 0] = (pos[:, 0] + rng.randint(-1, 2, n)) % g
        pos[:, 1] = (pos[:, 1] + rng.randint(-1, 2, n)) % g


def _reproduce(pos, energy, prob, rng):
    """NetLogo 经典繁殖：能量>0 按概率繁殖，亲子均分能量（孩子同格出生）。
    无阈值——草稀缺与代谢死亡率自然限制种群（阈值版实测 boom-bust）。"""
    n = energy.shape[0]
    if n == 0:
        return pos, energy
    idx = np.where((energy > 0.0) & (rng.rand(n) < prob))[0]
    if len(idx) == 0:
        return pos, energy
    half = energy[idx] / 2.0
    energy[idx] = half
    kids = np.column_stack([pos[idx, 0], pos[idx, 1]])
    return np.vstack([pos, kids]), np.concatenate([energy, half])


def _render_frame(g, grass, wpos, spos):
    """网格 → 字符行（'.'空 'g'草 's'羊 'w'狼，动物优先级高于草）。"""
    rows = [["."] * g for _ in range(g)]
    for yy, xx in np.argwhere(grass > 0.0):
        rows[yy][xx] = "g"
    for i in range(spos.shape[0]):
        rows[int(spos[i, 1])][int(spos[i, 0])] = "s"
    for i in range(wpos.shape[0]):
        rows[int(wpos[i, 1])][int(wpos[i, 0])] = "w"
    return ["".join(r) for r in rows]


def run_wolf_sheep(params=None, seed=1, timeout=DEFAULT_TIMEOUT,
                   max_frames=MAX_FRAMES):
    """狼羊草空间 ABM。返回 {"model": "wolf-sheep", "params": {...},
    "seed": int, "series": [{"step","wolves","sheep","grass"}, ...],
    "frames": [{"step","grid":[str 行...]}...]（≤max_frames 帧采样降频）,
    "summary": {...}}"""
    p = validate_params("wolf-sheep", params or {})
    _check_seed(seed)
    g = p["grid"]
    max_frames = max(1, min(int(max_frames), MAX_FRAMES))
    rng = np.random.RandomState(int(seed))
    deadline = time.monotonic() + timeout

    # 草离散化（NetLogo 经典）：1=有草，被吃后 grass_regrow_time 步再生
    grass = np.ones((g, g), dtype=float)
    timer = np.zeros((g, g), dtype=int)
    wpos = np.column_stack([rng.randint(0, g, p["wolves0"]),
                            rng.randint(0, g, p["wolves0"])]).astype(float)
    # NetLogo 经典能量方案：初始能量 U[0, 2×grain)，繁殖无阈值（能量>0
    # 按概率、亲子均分）——草稀缺与代谢死亡自然限制种群，涌现稳定震荡
    wenergy = rng.uniform(0.0, 2.0 * p["wolf_gain"], p["wolves0"])
    spos = np.column_stack([rng.randint(0, g, p["sheep0"]),
                            rng.randint(0, g, p["sheep0"])]).astype(float)
    senergy = rng.uniform(0.0, 2.0 * p["sheep_gain"], p["sheep0"])

    series, frames = [], []
    frame_every = max(1, math.ceil(p["max_steps"] / max_frames))
    for step in range(1, p["max_steps"] + 1):
        if time.monotonic() > deadline:
            raise SimError("模拟超时，请减小网格或步数")
        # 1) 狼：移动 → 吃羊 → 耗能
        _move(wpos, g, rng)
        if wpos.shape[0] and spos.shape[0]:
            sdict = {}
            for i in range(spos.shape[0]):
                sdict.setdefault((int(spos[i, 0]), int(spos[i, 1])), []).append(i)
            eaten = set()
            for i in range(wpos.shape[0]):
                cell = sdict.get((int(wpos[i, 0]), int(wpos[i, 1])))
                if cell:
                    j = int(rng.choice(cell))
                    eaten.add(j)
                    wenergy[i] += p["wolf_gain"]
            if eaten:
                keep = np.ones(spos.shape[0], dtype=bool)
                keep[list(eaten)] = False
                spos, senergy = spos[keep], senergy[keep]
        wenergy -= 1.0
        # 2) 羊：移动 → 吃草 → 耗能
        _move(spos, g, rng)
        if spos.shape[0]:
            xs, ys = spos[:, 0].astype(int), spos[:, 1].astype(int)
            has = grass[ys, xs] > 0.0
            grass[ys[has], xs[has]] = 0.0
            timer[ys[has], xs[has]] = p["grass_regrow_time"]
            senergy[has] += p["sheep_gain"]
        senergy -= 1.0
        # 3) 繁殖（能量>0 按概率、亲子均分，孩子同格出生）
        wpos, wenergy = _reproduce(wpos, wenergy, p["wolf_reproduce"], rng)
        spos, senergy = _reproduce(spos, senergy, p["sheep_reproduce"], rng)
        # 4) 死亡清理 + 草再生倒计时
        wpos, wenergy = wpos[wenergy > 0], wenergy[wenergy > 0]
        spos, senergy = spos[senergy > 0], senergy[senergy > 0]
        timer = np.maximum(timer - 1, 0)
        grass[timer == 0] = 1.0

        nw, ns = int(wpos.shape[0]), int(spos.shape[0])
        if nw + ns > POP_CAP:
            raise SimError("种群超过护栏上限（50000），请调低繁殖率或初始种群")
        series.append({"step": step, "wolves": nw, "sheep": ns,
                       "grass": round(float(grass.mean()), 3)})
        if step % frame_every == 0 or step == p["max_steps"]:
            # 末帧必含（动画收尾在最终状态），其余帧按上限截断
            if len(frames) < max_frames or step == p["max_steps"]:
                frames.append({"step": step,
                               "grid": _render_frame(g, grass, wpos, spos)})

    summary = {
        "steps_run": p["max_steps"],
        "final_wolves": int(wpos.shape[0]),
        "final_sheep": int(spos.shape[0]),
        "final_grass": round(float(grass.mean()), 3),
        "peak_wolves": max(s["wolves"] for s in series),
        "peak_sheep": max(s["sheep"] for s in series),
        "extinctions": [name for name, cnt in (
            ("狼", int(wpos.shape[0])), ("羊", int(spos.shape[0]))) if cnt == 0],
    }
    return {"model": "wolf-sheep", "params": p, "seed": int(seed),
            "series": series, "frames": frames, "summary": summary}
