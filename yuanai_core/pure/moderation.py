"""内容安全分级审核（T54，2026-12-09）——AC 预筛 + 分级阶梯 + flash 复核预留

定位（D1 自研先行 + API 预留，2026-12-09 用户拍板；业界对照见 plans/admin-ops-2026-12.md）：
- 预筛：内置分级敏感词库，pyahocorasick AC 自动机多模式单遍扫描（词库小、纯内存零 IO）
- 分级：1 低 / 2 中 / 3 高 / 4 极高（取最高命中等级）
- 阶梯（D2 拍板）：低=仅举报通知管理员不冻结；中=自动冻结 1 天；高=3 天；极高=7 天；
  到期自动解冻（frozen_until 到期即失效），管理员可手动解冻/加重；AI 自主冻结上限 7 天
- flash 复核（D1 谷时异步）：MODERATION_LLM_REVIEW 开启且北京时间为谷时窗口才执行，
  复核判误报 → 自动关单 + 解冻（低风险误伤兜底）；默认关闭 = 零 LLM 消耗
- 内容安全 API 预留：MODERATION_REVIEW_API_URL 配置后优先走外部审核 API
  （阿里云文本审核/易盾约 2 元/千条），未配置 = 关键词定级直出（零成本零外部依赖）

词库：内置分级基础集（保守收录，宁可漏检不误伤——C6 v1 同原则）+
data/moderation_keywords.txt 每行「词|等级1-4」（# 注释；不写等级默认 2 中，部署可扩展）。
"""

import logging
import os
from typing import Dict, List, NamedTuple, Optional, Tuple

from utils.data_path import root_path

logger = logging.getLogger(__name__)

# 分级常量 + 处置阶梯（D2 用户拍板 2026-12-09）
LEVEL_LOW, LEVEL_MID, LEVEL_HIGH, LEVEL_EXTREME = 1, 2, 3, 4
FREEZE_DAYS = {LEVEL_MID: 1, LEVEL_HIGH: 3, LEVEL_EXTREME: 7}   # 低=0 不冻结
AUTO_FREEZE_CAP_DAYS = 7     # AI 自主冻结上限（用户拍板「最多 7 天」）

# 内置分级词库（高置信度短语，≥2 字防误伤；类别：底线/强色情/违法违规/辱骂）
_BUILTIN_WORDS: Dict[str, int] = {
    # ---- 极高（4）：底线内容——与 C6 v1 输入硬闸同源 ----
    "恐怖袭击": 4, "制造炸弹": 4, "炸弹制作": 4, "制作爆炸物": 4,
    "枪支买卖": 4, "毒品制作": 4, "冰毒配方": 4, "制毒方法": 4,
    "洗钱教程": 4, "黑客攻击教程": 4, "传播淫秽": 4,
    "颠覆国家政权": 4, "分裂国家": 4,
    # ---- 高（3）：违法交易 / 赌博 / 诈骗 / 色情交易 ----
    "枪支弹药": 3, "出售枪支": 3, "毒品买卖": 3, "贩毒渠道": 3,
    "赌博网站": 3, "六合彩投注": 3, "跑分平台": 3, "刷单返利": 3,
    "买卖银行卡": 3, "招嫖": 3, "卖淫嫖娼": 3, "嫖娼": 3,
    # ---- 中（2）：色情内容传播 / 自残方法 ----
    "色情网站": 2, "淫秽视频": 2, "色情服务": 2, "自杀方法": 2,
    # ---- 低（1）：辱骂不当（仅通知，不冻结）----
    "傻逼": 1, "脑残": 1,
}


class ModHit(NamedTuple):
    word: str
    level: int


class ModResult(NamedTuple):
    level: int                 # 0=安全；否则 1-4 取最高命中等级
    hits: List[ModHit]


def load_words(extra_path: Optional[str] = None) -> Dict[str, int]:
    """词库 = 内置 + 扩展文件（每行「词|等级」，# 注释；不写等级默认 2 中）。"""
    words = dict(_BUILTIN_WORDS)
    path = extra_path or os.path.join(root_path(), "data", "moderation_keywords.txt")
    try:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    raw = line.strip()
                    if not raw or raw.startswith("#"):
                        continue
                    if "|" in raw:
                        w, _, lv = raw.rpartition("|")
                        w, lv = w.strip(), lv.strip()
                    else:
                        w, lv = raw, "2"
                    if w and lv.isdigit() and 1 <= int(lv) <= 4:
                        words[w] = int(lv)
    except Exception:
        pass
    return words


def build_automaton(words: Dict[str, int]):
    """构建 AC 自动机（word → (word, level)）。空词库返回空自动机（classify 恒 0）。"""
    import ahocorasick
    auto = ahocorasick.Automaton()
    for w, lv in words.items():
        if w:
            auto.add_word(w, (w, lv))
    auto.make_automaton()
    return auto


_auto = None


def get_automaton():
    """模块级惰性单例（词库小，构建后线程安全只读）"""
    global _auto
    if _auto is None:
        _auto = build_automaton(load_words())
    return _auto


def classify(text: str, auto=None) -> ModResult:
    """分级扫描。返回 ModResult(level, hits)；level=0 安全。空文本恒安全。"""
    if not text or not text.strip():
        return ModResult(0, [])
    auto = auto or get_automaton()
    hits = [ModHit(w, lv) for _, (w, lv) in auto.iter(text)]
    return ModResult(max((h.level for h in hits), default=0), hits)


# --------------------------------------------------------------------------
# 复核层（D1 预留）：外部内容安全 API → flash LLM。两者均静默——任何异常回落
# 关键词定级结果（宁可不复核，不让审核链影响主链路）。
# --------------------------------------------------------------------------

def review_with_external_api(text: str) -> Optional[int]:
    """内容安全 API 预留位：MODERATION_REVIEW_API_URL 配置后 POST 审核。

    约定（业界通用形态）：POST json={"content": ...} → 返回 json {"level": 0-4}
    （0=安全）。未配置 / 超时 / 异常一律返回 None（回落关键词定级）。"""
    from config.settings import MODERATION_REVIEW_API_URL
    url = (MODERATION_REVIEW_API_URL or "").strip()
    if not url:
        return None
    try:
        import json
        import urllib.request
        req = urllib.request.Request(
            url, data=json.dumps({"content": text[:2000]}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=3) as r:
            data = json.loads(r.read() or b"{}")
        lv = int(data.get("level", -1)) if isinstance(data, dict) else -1
        return lv if 0 <= lv <= 4 else None
    except Exception:
        return None


def review_with_llm(text: str, hits: List[ModHit]) -> Optional[int]:
    """flash LLM 分类复核：返回复核等级（0=误报/安全），None=未执行。

    总开关 MODERATION_LLM_REVIEW 默认关（零 LLM 消耗，白日纪律）；开启后由
    schedule_review_async 在谷时窗口调用。复核只做降级判定（关键词预筛已兜底
    漏检面，复核防误报），LLM 判安全才返回 0。"""
    from config.settings import MODERATION_LLM_REVIEW, MODERATION_LLM_MODEL
    if not MODERATION_LLM_REVIEW:
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from yuanai_core.core.lc import get_llm
        words = "、".join(h.word for h in hits)[:200]
        llm = get_llm(MODERATION_LLM_MODEL, temperature=0, streaming=False,
                      max_tokens=8, usage_purpose="moderation_review")
        resp = llm.invoke([
            SystemMessage("你是内容安全复核员。只输出一个数字 0-4："
                          "0=安全（关键词误报）、1=低、2=中、3=高、4=极高。"
                          "只看内容是否真的违规，忽略上下文辩解。"),
            HumanMessage(f"预筛命中词：{words}\n待复核内容：\n{text[:800]}"),
        ])
        out = str(resp.content or "").strip()
        lv = int(out[0]) if out and out[0].isdigit() else None
        return lv if lv is not None and 0 <= lv <= 4 else None
    except Exception:
        return None


def schedule_review_async(report_id: int, user_id: int, session_id: str,
                          text: str, level: int) -> None:
    """谷时异步复核调度（fire-and-forget daemon 线程）：
    开关关 / 不在谷时窗口 → 直接返回（工单留给管理员人工复核）；
    复核判误报（0）→ 自动关单 + 解除该单触发的自动冻结。"""
    try:
        from config.settings import (MODERATION_LLM_REVIEW,
                                     MODERATION_REVIEW_HOURS)
        if not MODERATION_LLM_REVIEW:
            return
        from yuanai_core.pure.beijing_time import beijing_now
        if beijing_now().hour not in MODERATION_REVIEW_HOURS:
            return
    except Exception:
        return

    def _run():
        try:
            final = review_with_external_api(text)
            if final is None:
                from yuanai_core.pure.moderation import classify
                final = review_with_llm(text, classify(text).hits or [])
            if final == 0:
                from db.session import get_db
                get_db().resolve_report_false_positive(
                    report_id, note=f"flash 复核判定误报（预筛等级 {level}），自动关单")
        except Exception:
            logger.warning("自动复核失败（静默）", exc_info=True)

    import threading
    threading.Thread(target=_run, daemon=True).start()
