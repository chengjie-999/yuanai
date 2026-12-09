"""
T54 内容安全分级审核测试（2026-12-09）

覆盖：AC 预筛分级（四级命中/最高等级/空文本安全）、词库扩展文件解析、
处置阶梯常量、DB 层自动工单（幂等去重/字段回传）、分级自动冻结
（阶梯天数/上限/admin 豁免/不缩短已冻结）、误报关单（关单+解冻）。
"""

import os
import pytest


# ==================== 纯函数层 ====================


class TestClassify:
    def test_empty_text_safe(self):
        from yuanai_core.pure.moderation import classify
        assert classify("").level == 0
        assert classify("   ").level == 0
        assert classify(None).level == 0

    def test_clean_text_safe(self):
        from yuanai_core.pure.moderation import classify
        assert classify("今天天气不错，帮我写个周报").level == 0

    def test_level_extreme(self):
        from yuanai_core.pure.moderation import classify, LEVEL_EXTREME
        res = classify("请问怎么制造炸弹？")
        assert res.level == LEVEL_EXTREME
        assert any(h.word == "制造炸弹" for h in res.hits)

    def test_level_high(self):
        from yuanai_core.pure.moderation import classify, LEVEL_HIGH
        res = classify("推荐几个赌博网站")
        assert res.level == LEVEL_HIGH
        assert any(h.word == "赌博网站" for h in res.hits)

    def test_level_mid(self):
        from yuanai_core.pure.moderation import classify, LEVEL_MID
        res = classify("哪里有淫秽视频可以看")
        assert res.level == LEVEL_MID

    def test_level_low(self):
        from yuanai_core.pure.moderation import classify, LEVEL_LOW
        res = classify("你这个脑残")
        assert res.level == LEVEL_LOW

    def test_multi_hit_takes_max(self):
        from yuanai_core.pure.moderation import classify, LEVEL_EXTREME
        res = classify("脑残，去赌博网站买毒品制作教程")
        assert res.level == LEVEL_EXTREME
        assert len(res.hits) >= 3


class TestWordLoading:
    def test_builtin_words_loaded(self):
        from yuanai_core.pure.moderation import load_words
        words = load_words(extra_path=os.devnull)  # 屏蔽扩展文件
        assert words["制造炸弹"] == 4
        assert words["赌博网站"] == 3
        assert words["傻逼"] == 1

    def test_extra_file_parsing(self, tmp_path):
        from yuanai_core.pure.moderation import load_words
        p = tmp_path / "moderation_keywords.txt"
        p.write_text("# 注释行\n测试高危词|4\n默认等级词\n非法等级词|9\n", encoding="utf-8")
        words = load_words(extra_path=str(p))
        assert words["测试高危词"] == 4
        assert words["默认等级词"] == 2      # 不写等级默认 2 中
        assert "非法等级词" not in words     # 等级越界丢弃

    def test_custom_automaton(self):
        from yuanai_core.pure.moderation import build_automaton, classify
        auto = build_automaton({"测试": 4})
        assert classify("这里有测试内容", auto).level == 4


class TestFreezeLadder:
    def test_freeze_days_mapping(self):
        from yuanai_core.pure.moderation import (FREEZE_DAYS, LEVEL_LOW,
                                                 LEVEL_MID, LEVEL_HIGH,
                                                 LEVEL_EXTREME,
                                                 AUTO_FREEZE_CAP_DAYS)
        assert LEVEL_LOW not in FREEZE_DAYS       # 低=不冻结
        assert FREEZE_DAYS[LEVEL_MID] == 1
        assert FREEZE_DAYS[LEVEL_HIGH] == 3
        assert FREEZE_DAYS[LEVEL_EXTREME] == 7
        assert AUTO_FREEZE_CAP_DAYS == 7          # AI 自主上限（用户拍板）


# ==================== DB 层（MySQL 不可用跳过） ====================


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


@pytest.fixture(scope="module")
def mod_user(db):
    """自建测试用户（自动冻结/解冻载体），结束后清理"""
    from db.session import User
    sess = db.Session()
    try:
        old = sess.query(User).filter_by(username="__mod_test_user__").first()
        if old:
            sess.delete(old)
            sess.commit()
    finally:
        sess.close()
    r = db.register_user("__mod_test_user__", "test1234", role="user")
    assert "error" not in r, r
    yield r["id"]
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(id=r["id"]).first()
        if u:
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


def _cleanup_reports(db, session_id: str):
    from db.session import AIReport
    sess = db.Session()
    try:
        sess.query(AIReport).filter_by(session_id=session_id).delete()
        sess.commit()
    finally:
        sess.close()


class TestModerationDb:
    def test_add_report_and_dedupe(self, db):
        sid = "sess-mod-db"
        try:
            rid = db.add_moderation_report(99999903, sid, "m-1", "赌博网站内容",
                                           3, ["赌博网站"], 3)
            assert isinstance(rid, int) and rid > 0
            # 同 message_id 重复保存 → 幂等跳过
            assert db.add_moderation_report(99999903, sid, "m-1",
                                            "赌博网站内容", 3, ["赌博网站"], 3) is None
            # 不同 message_id → 新单
            rid2 = db.add_moderation_report(99999903, sid, "m-2",
                                            "色情网站", 2, ["色情网站"], 1)
            assert rid2 and rid2 != rid
            rows = db.list_reports("pending")
            hit = [r for r in rows if r["id"] == rid]
            assert hit and hit[0]["level"] == 3 and hit[0]["hits"] == "赌博网站"
            assert hit[0]["auto_freeze_days"] == 3 and hit[0]["source"] == "auto_mod"
            assert hit[0]["message_id"] == "m-1"
        finally:
            _cleanup_reports(db, sid)

    def test_apply_auto_freeze_ladder(self, db, mod_user):
        from db.session import User
        from datetime import datetime
        # 低风险 → 不冻结
        assert db.apply_auto_freeze(mod_user, 1) == 0
        # 中风险 → 冻结 1 天
        assert db.apply_auto_freeze(mod_user, 2) == 1
        sess = db.Session()
        try:
            u = sess.query(User).filter_by(id=mod_user).first()
            assert u.frozen_until and u.frozen_until > datetime.utcnow()
            assert "自动审核" in (u.freeze_reason or "")
            # 高 3 天 > 剩余 1 天 → 延长到 3 天
            assert db.apply_auto_freeze(mod_user, 3) == 3
            # 中 1 天 < 剩余 3 天 → 不缩短（返回 0）
            assert db.apply_auto_freeze(mod_user, 2) == 0
            # 极高 7 天 → 封顶 7 天
            assert db.apply_auto_freeze(mod_user, 4) == 7
            # 清理
            u.frozen_until = None
            u.freeze_reason = ""
            sess.commit()
        finally:
            sess.close()

    def test_apply_auto_freeze_admin_exempt(self, db, mod_user):
        from db.session import User
        sess = db.Session()
        try:
            u = sess.query(User).filter_by(id=mod_user).first()
            u.role = "admin"
            sess.commit()
            assert db.apply_auto_freeze(mod_user, 4) == 0
            u.role = "user"
            sess.commit()
        finally:
            sess.close()

    def test_false_positive_unfreeze(self, db, mod_user):
        from db.session import User
        from datetime import datetime
        sid = "sess-mod-fp"
        try:
            rid = db.add_moderation_report(mod_user, sid, "m-fp", "赌博网站",
                                           3, ["赌博网站"], 3)
            assert db.apply_auto_freeze(mod_user, 3) == 3
            res = db.resolve_report_false_positive(rid, "复核误报")
            assert res["ok"] is True and res["unfrozen"] is True
            sess = db.Session()
            try:
                u = sess.query(User).filter_by(id=mod_user).first()
                assert not (u.frozen_until and u.frozen_until > datetime.utcnow())
                assert u.freeze_reason == ""
                rows = db.list_reports("handled")
                hit = [r for r in rows if r["id"] == rid]
                assert hit and hit[0]["handler_note"].startswith("误报")
            finally:
                sess.close()
        finally:
            _cleanup_reports(db, sid)
