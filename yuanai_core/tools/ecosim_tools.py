# -*- coding: utf-8 -*-
"""生态模拟查询工具（T44-C3，2026-12-06）

云端统筹 / 本地统筹共用：对话问「模拟草原生态，狼多会怎样」「LV 模型
α=1.2 时相图什么样」时，LLM 直接跑小规模模拟给结论（对话预览形态）。

护栏（全链路截断纪律）：
- **预览上限**：步数强制 ≤200（完整 500 步实验在模拟页走计费端点）、
  网格 ≤40、超时 8s——工具执行不经过计费护栏，靠上限兜底控制成本
- **不回帧**：动画帧网格只回时序降采样（≤60 点）+ 摘要，绝不塞满上下文
纯计算无副作用，TOOL_CATEGORY=general，gate 登记 L0。
"""
import json
import logging

from langchain_core.tools import tool

from yuanai_core.pure.ecosim import (SimError, run_lv, run_wolf_sheep,
                                     validate_params)

logger = logging.getLogger(__name__)

TOOL_CATEGORY = "general"

# 对话预览护栏：步数强制上限（完整实验在模拟页走计费端点）
_PREVIEW_MAX_STEPS = 200
_PREVIEW_SERIES_POINTS = 60
_PREVIEW_TIMEOUT = 8.0


def _downsample(series: list, n: int) -> list:
    """时序降采样到 ≤n 点（含首尾，等距）。"""
    if len(series) <= n:
        return series
    idx = {round(i * (len(series) - 1) / (n - 1)) for i in range(n)}
    return [series[i] for i in sorted(idx)]


@tool
def run_ecosim(model: str = "wolf-sheep", params_json: str = "{}", seed: int = 1) -> str:
    """运行生态模型小规模模拟（对话预览，上限 200 步）。

    参数：
    - model：模型名，可选 "lv"（Lotka-Volterra 捕食者-猎物方程，参数
      alpha/beta/delta/gamma/prey0/predator0/duration/steps）或
      "wolf-sheep"（狼羊草空间模拟，参数 grid/wolves0/sheep0/wolf_gain/
      sheep_gain/wolf_reproduce/sheep_reproduce/grass_regrow_time/max_steps）
    - params_json：JSON 字符串的参数对象（如 '{"wolves0":60,"max_steps":150}'），
      缺省参数用默认值；未知参数或超范围会返回人话错误
    - seed：随机种子（缺省 1，同参数同 seed 结果完全可复现）
    返回 JSON：{model, params_used, seed, series（≤60 点降采样时序）,
    summary（终值/峰值/灭绝/守恒量）, note}。
    对话里只给结论与关键数字；完整动画与数据集请引导用户去模拟页
    （/chat/agent/eco）。"""
    try:
        if model not in ("lv", "wolf-sheep"):
            return json.dumps({"error": f"未知模型 {model}——可选 lv / wolf-sheep"},
                              ensure_ascii=False)
        try:
            params = json.loads(params_json) if params_json else {}
        except json.JSONDecodeError:
            return json.dumps({"error": f"params_json 不是合法 JSON：{params_json[:100]}"},
                              ensure_ascii=False)
        if not isinstance(params, dict):
            return json.dumps({"error": "params_json 必须是 JSON 对象"}, ensure_ascii=False)
        # 预览护栏：步数强制压到上限（引擎白名单校验放行后再 clamp）
        step_key = "steps" if model == "lv" else "max_steps"
        params[step_key] = min(int(params.get(step_key, _PREVIEW_MAX_STEPS)),
                               _PREVIEW_MAX_STEPS)

        runner = run_lv if model == "lv" else run_wolf_sheep
        result = runner(params, seed=seed, timeout=_PREVIEW_TIMEOUT)
        out = {"model": result["model"], "params_used": result["params"],
               "seed": result["seed"],
               "series": _downsample(result["series"], _PREVIEW_SERIES_POINTS),
               "summary": result["summary"],
               "note": "对话预览已限 200 步；完整实验（500 步/动画/数据集）请到模拟页 /chat/agent/eco"}
        return json.dumps(out, ensure_ascii=False)
    except SimError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)
    except Exception as e:
        logger.warning("run_ecosim failed: %s", e)
        return json.dumps({"error": "模拟暂不可用，请稍后再试"}, ensure_ascii=False)
