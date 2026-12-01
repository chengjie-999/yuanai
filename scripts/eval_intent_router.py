# -*- coding: utf-8 -*-
"""
意图路由命中率评估（T30 P2-10-C2 门禁）——只读取数脚本。

用法（开发者）：
    venv/Scripts/python.exe scripts/eval_intent_router.py [--days 90] [--limit 3000] [--dedup]

门禁口径（方案 §10）：policy_no_model_rate = 1 - model_candidates/samples ≥ 0.90
——规则覆盖 ≥90% 场景免模型调用，才允许进入 C3 云端第一跳。未达标只调
共享层规则（关键词/合并阈值）重跑回填数字。

退出码：0=过门禁；1=未过门禁；2=无法评估（DB 不可用/无样本）。

纪律：
- 只读取数：utils.sensitive_data.get_mysql_config() + 独立 create_engine 纯
  SELECT——禁调 db.session.get_db()（其 __init__ 会 create_all + 迁移，
  DDL 副作用）
- 低置信样本导出含用户消息原文（截断 200 字）——评估数据，勿提交勿外传
- 分母 caveat：ai_chat 无 chat_mode 列，娱乐模式消息计入分母为保守估计
  （真实免模型率只会更高）
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import timedelta
from urllib.parse import quote_plus

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from utils.data_path import root_path  # noqa: E402
from yuanai_core.pure.beijing_time import beijing_now  # noqa: E402
from yuanai_core.pure.intent_router import (  # noqa: E402
    SHORT_MESSAGE_CHARS,
    _normalize,
    classifier,
    needs_fallback_llm,
)

load_dotenv()

GATE_RATE = 0.90
DEFAULT_EXPORT = os.path.join(root_path(), "data", "logs", "intent_lowconf.jsonl")
LOWCONF_TRUNCATE = 200


def _load_rows(days: int, limit: int):
    """连 MySQL 只读拉取候选用户消息（raw rows，业务过滤在 filter_samples）。"""
    from utils.sensitive_data import get_mysql_config
    cfg = get_mysql_config()
    # 北京时间墙钟 − 8h = UTC 墙钟：MySQL TIMESTAMP 按 UTC 会话时区比较
    # （云端/服务器口径正确；本机 dev MySQL 若系统时区非 UTC 则窗口平移 8h，
    #   不影响评估口径）
    cutoff = beijing_now() - timedelta(days=days, hours=8)
    engine = create_engine(
        f"mysql+pymysql://{cfg['user']}:{quote_plus(cfg['password'])}"
        f"@{cfg['host']}:{cfg['port']}/{cfg['database']}?charset=utf8mb4",
        poolclass=NullPool, pool_pre_ping=True)
    try:
        sql = text(
            "SELECT c.content, c.images FROM ai_chat c "
            "JOIN chat_session s ON c.session_id = s.session_id "
            "WHERE c.role='user' AND c.type='chat' "
            "AND (c.sender='' OR c.sender IS NULL OR c.sender='user' OR c.sender='orchestrator') "
            "AND (c.recipient='' OR c.recipient IS NULL OR c.recipient='user' OR c.recipient='orchestrator') "
            "AND s.agent_kind='chat' AND s.deleted_at IS NULL "
            "AND c.create_time >= :cutoff ORDER BY c.id DESC LIMIT :limit")
        with engine.connect() as conn:
            return conn.execute(sql, {"cutoff": cutoff, "limit": limit}).fetchall()
    finally:
        engine.dispose()


def filter_samples(rows) -> list:
    """raw rows [(content, images)] → 纯文本消息列表。

    排除：非 str / <4 字 / 带图片（含 base64 data:image）/ 工具产物
    （\\x00META\\x00 截断边界标记、__DASHBOARD__ 大屏指令）。
    """
    out = []
    for content, images in rows:
        if not isinstance(content, str):
            continue
        msg = content.strip()
        if len(msg) < 4:
            continue
        if images:
            imgs = str(images).strip()
            if imgs not in ("", "[]", "null", "None"):
                continue
        if "data:image" in content:
            continue
        if "\x00META\x00" in content or "__DASHBOARD__" in content:
            continue
        out.append(msg)
    return out


def dedup_samples(messages: list) -> list:
    """按共享层归一化口径去重（与分类器同一 _normalize，评估口径一致）。"""
    seen = set()
    out = []
    for msg in messages:
        key = _normalize(msg)
        if key and key not in seen:
            seen.add(key)
            out.append(msg)
    return out


def compute_metrics(messages: list) -> dict:
    """统计命中率指标。

    口径：direct（本地直接命令，零网络零模型）；短消息（<20 字）按
    2026-10-26 提速策略跳过兜底；长消息中 needs_fallback_llm 的才是
    模型兜底候选（model_candidates）。policy_no_model_rate =
    1 - model_candidates/samples ≥ 0.90 即过门禁。
    """
    direct = short = long = model_candidates = 0
    dist = Counter()
    lowconf = []
    for msg in messages:
        m = classifier.classify(msg)
        dist[m.group] += 1
        if m.is_direct:
            direct += 1
        elif len(msg.strip()) < SHORT_MESSAGE_CHARS:
            short += 1
        else:
            long += 1
            if needs_fallback_llm(m, msg):
                model_candidates += 1
                lowconf.append((msg, m.group, m.confidence))
    samples = len(messages)
    rate = 1 - (model_candidates / samples) if samples else 0.0
    return {
        "samples": samples,
        "direct": direct,
        "short": short,
        "long": long,
        "model_candidates": model_candidates,
        "policy_no_model_rate": rate,
        "distribution": dict(dist),
        "lowconf": lowconf,
    }


def gate_passed(metrics: dict) -> bool:
    """门禁：免模型率 ≥ 0.90；零样本无证据 → 不通过。"""
    return metrics["samples"] > 0 and metrics["policy_no_model_rate"] >= GATE_RATE


def _print_report(args, metrics):
    m = metrics
    print("=" * 60)
    print(f"意图路由命中率评估（近 {args.days} 天，LIMIT {args.limit}）")
    print("=" * 60)
    print(f"样本总数:        {m['samples']}")
    print(f"  direct 直接命令: {m['direct']}")
    print(f"  短消息(<{SHORT_MESSAGE_CHARS}字, 策略跳过兜底): {m['short']}")
    print(f"  长消息(≥{SHORT_MESSAGE_CHARS}字): {m['long']}")
    print(f"模型兜底候选:    {m['model_candidates']}")
    print(f"免模型率:        {m['policy_no_model_rate']:.1%}  (门禁 ≥ {GATE_RATE:.0%})")
    print(f"门禁结果:        {'[通过]' if gate_passed(m) else '[未通过]'}")
    print("-" * 60)
    print("意图分布（direct + 11 类，按样本数降序）:")
    for group, cnt in sorted(m["distribution"].items(), key=lambda kv: -kv[1]):
        print(f"  {group:<22} {cnt}")
    print("-" * 60)
    print("口径说明：分母为 ai_chat 用户消息（含娱乐模式消息，ai_chat 无")
    print("chat_mode 列无法剔除）——娱乐消息计入分母是保守估计，真实免模型率")
    print("只会更高。低置信样本见导出文件（含用户消息原文，勿提交勿外传）。")


def _export_lowconf(m, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for msg, group, conf in m["lowconf"]:
            f.write(json.dumps({
                "len": len(msg),
                "intent": group,
                "confidence": round(conf, 4),
                "text": msg[:LOWCONF_TRUNCATE],
            }, ensure_ascii=False) + "\n")
    print(f"低置信样本已导出 {len(m['lowconf'])} 条 → {path}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="意图路由命中率评估（90% 门禁）")
    parser.add_argument("--days", type=int, default=90, help="采样窗口天数（默认 90）")
    parser.add_argument("--limit", type=int, default=3000, help="拉取上限（默认 3000）")
    parser.add_argument("--dedup", action="store_true", help="按共享层归一化口径去重")
    parser.add_argument("--no-export", action="store_true", help="不导出低置信样本")
    parser.add_argument("--export", default=DEFAULT_EXPORT, help="低置信样本导出路径")
    args = parser.parse_args(argv)

    try:
        rows = _load_rows(args.days, args.limit)
    except Exception as e:
        print(f"[评估失败] DB 连接/查询失败: {e}", file=sys.stderr)
        return 2

    messages = filter_samples(rows)
    if args.dedup:
        messages = dedup_samples(messages)
    metrics = compute_metrics(messages)
    _print_report(args, metrics)
    if metrics["lowconf"] and not args.no_export:
        _export_lowconf(metrics, args.export)

    if not metrics["samples"]:
        print("[评估失败] 过滤后零样本，无法评估", file=sys.stderr)
        return 2
    return 0 if gate_passed(metrics) else 1


if __name__ == "__main__":
    sys.exit(main())
