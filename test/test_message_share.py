"""单条消息分享测试（2026-11-29）

覆盖：纯函数渲染（转义/META 剥离/SVG 围栏内嵌/品牌回链/C5+C7+canonical）
/端点（幂等同一链接/公开 GET/撤销下线/归属/执行窗口 400/非法 id/空内容 400）
/聊天自动展开兼容（m+hex 确定性 ID）。
"""
import json
import sys

import pytest

from api.v1.chat.share import (_msg_share_id, _code_share_id,
                               render_message_share_html, render_share_html)
from db.session import get_db


def _db_or_skip():
    try:
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


@pytest.fixture()
def user_session(db):
    """用户 + 带 msg_id 消息的会话"""
    from api.v1.auth.utils import create_token
    # 注意：MySQL REPEATABLE READ——同事务内先查 username 建立快照后，
    # register_user 在另一连接提交的新行不可见，注册分支直接取返回 id 不回查
    with db.session() as sess:
        from db.session import User
        u = sess.query(User).filter_by(username="__msgshare_user__").first()
        uid = u.id if u else db.register_user("__msgshare_user__", "test1234")["id"]
    sid = db.create_session("消息分享测试会话", user_id=uid)["session_id"]
    db.add_chat(sid, "user", "帮我画个架构图")
    db.add_chat(sid, "assistant", "好的，这是架构图\n```svg\n<svg viewBox='0 0 100 100'>"
                                    "<circle cx='50' cy='50' r='40'/></svg>\n```",
                msg_id="msg-svg-0001")
    db.add_chat(sid, "assistant", "\x00META\x00{\"s\":\"orchestrator\"}\x00普通文本回复",
                msg_id="msg-text-0002")
    yield {"uid": uid, "sid": sid, "token": create_token(uid, "user")}
    with db.session() as sess:
        from db.session import ChatSession, AIChat
        sess.query(AIChat).filter_by(session_id=sid).delete()
        sess.query(ChatSession).filter_by(session_id=sid).delete()
        sess.commit()


@pytest.fixture()
def shares_dir(monkeypatch, tmp_path):
    import api.v1.chat.share as sh
    monkeypatch.setattr(sh, "_shares_dir", lambda: str(tmp_path / "shares"))
    return str(tmp_path)


@pytest.fixture()
def img_dir(monkeypatch, tmp_path):
    import api.v1.chat.share as sh
    d = tmp_path / "chat_images"
    monkeypatch.setattr(sh, "_chat_images_dir", lambda: str(d))
    return d


# ---------------- 纯函数渲染 ----------------

def test_message_render_escapes_and_markers():
    html = render_message_share_html("mabc123456", "2026-11-29 12:00",
                                     {"role": "user", "content": "<script>alert(1)</script>"},
                                     "sid")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "AI 生成" in html and "举报入口" in html
    assert 'content="index, follow"' in html
    assert "/api/v1/share/mabc123456" in html  # canonical


def test_message_render_strips_meta():
    html = render_message_share_html("m1", "2026-11-29 12:00",
                                     {"role": "assistant",
                                      "content": "\x00META\x00{\"s\":\"orchestrator\"}\x00正文"},
                                     "sid")
    assert "正文" in html
    assert "META" not in html


def test_message_render_svg_fence_embedded_as_img():
    svg = "<svg><script>alert(1)</script></svg>"
    html = render_message_share_html("m1", "2026-11-29 12:00",
                                     {"role": "assistant", "content": f"```svg\n{svg}\n```"},
                                     "sid")
    assert "data:image/svg+xml;base64," in html
    assert "<script>alert(1)</script>" not in html  # 原始 SVG 源码不出现在页面
    assert "canonical" in html


def test_message_render_images_embedded(img_dir, monkeypatch):
    # 构造一张 1x1 PNG（合法最小 PNG 头）
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806"
                        "0000001f15c4890000000d49444154789c6360000002000100"
                        "0505000a5b0d" "0000000049454e44ae426082")
    sid = "11111111-1111-1111-1111-111111111111"
    (img_dir / sid).mkdir(parents=True)
    (img_dir / sid / "a.png").write_bytes(png)
    html = render_message_share_html("m1", "2026-11-29 12:00",
                                     {"role": "user",
                                      "images": json.dumps([f"/api/v1/chat/image/{sid}/a.png"])},
                                     sid)
    assert "data:image/png;base64," in html
    # 非本会话/外链图片不内嵌
    html2 = render_message_share_html("m1", "2026-11-29 12:00",
                                      {"role": "user",
                                       "images": json.dumps(["https://evil.example/x.png"])},
                                      sid)
    assert "evil.example" not in html2


def test_message_render_markdown_like_bubble():
    """2026-11-29：正文按聊天气泡同款 GFM 渲染（加粗/表格/代码块/任务清单/
    自动链接新标签），原始 HTML 仍全量转义"""
    html = render_message_share_html("m1", "2026-11-29 12:00", {
        "role": "assistant",
        "content": "要点 **加粗** 见 https://example.com\n\n"
                   "| 项 | 值 |\n|---|---|\n| a | 1 |\n\n"
                   "```python\nprint('hi')\n```\n\n- [ ] 待办",
    }, "sid")
    assert "<strong>加粗</strong>" in html
    assert 'href="https://example.com"' in html
    assert 'target="_blank"' in html
    assert "<table>" in html
    assert "print(&#x27;hi&#x27;)" in html
    assert "codehead" in html            # 代码块语言标签头
    assert "task-list-item-checkbox" in html


def test_message_title_short_role_based_not_excerpt():
    """2026-11-29：标题=说话人短标题（不截正文——与气泡内容不重复、不过长）"""
    long_content = "这是一段" + "非常长" * 30 + "的正文"
    html = render_message_share_html("m1", "2026-11-29 12:00",
                                     {"role": "assistant", "content": long_content,
                                      "sender": "claude"}, "sid")
    title_zone = html.split("</h1>")[0]
    assert "Claude Code 的回复" in title_zone
    assert "非常长" not in title_zone
    html2 = render_message_share_html("m1", "2026-11-29 12:00",
                                      {"role": "user", "content": long_content}, "sid")
    assert "用户的消息" in html2.split("</h1>")[0]


def test_message_render_html_fence_sandbox_iframe():
    """2026-11-29：```html 围栏同聊天气泡沙箱 iframe 直渲（allow-scripts、
    不给 allow-same-origin）；srcdoc 属性全量转义防逃逸"""
    html = render_message_share_html("m1", "2026-11-29 12:00", {
        "role": "assistant",
        "content": '```html\n<div onclick="alert(1)">图表</div>\n```',
    }, "sid")
    assert '<iframe class="hblock" sandbox="allow-scripts" ' in html
    assert '&lt;div onclick=&quot;' in html      # srcdoc 属性转义（html.escape quote）
    assert 'allow-same-origin' not in html       # opaque origin 安全边界


def test_message_render_mermaid_fence_sandbox():
    """2026-11-29：```mermaid 围栏走沙箱 iframe + 双 CDN 容错 loader；
    图表代码 JSON 内嵌（< 全 < 化，无 </script 逃逸面）"""
    code = 'graph TD\n  A["</script>"] --> B'
    html = render_message_share_html("m1", "2026-11-29 12:00", {
        "role": "assistant", "content": f"```mermaid\n{code}\n```"}, "sid")
    assert '<iframe class="mmd" sandbox="allow-scripts" ' in html
    assert "registry.npmmirror.com/mermaid/10.9.1" in html
    assert "cdn.jsdelivr.net/npm/mermaid@10.9.1" in html
    assert "securityLevel:&#x27;strict&#x27;" in html   # srcdoc 属性转义（引号 → &#x27;）
    assert "\\u003c/script" in html                # < 全 < 化
    assert "</script>" not in html                 # 全页无裸 script 闭合（srcdoc 已转义）


def test_message_render_html_over_limit_falls_back_to_source(monkeypatch):
    """超限 HTML 块回退源码代码块（不进沙箱 iframe）"""
    import api.v1.chat.share as sh
    monkeypatch.setattr(sh, "_MAX_HTML_BYTES", 32)
    html = render_message_share_html("m1", "2026-11-29 12:00", {
        "role": "assistant",
        "content": "```html\n<div>这是一段超出上限的 HTML 内容</div>\n```"}, "sid")
    assert 'class="hblock"' not in html
    assert "codehead" in html
    assert "&lt;div&gt;" in html


def test_code_blocks_index_counts_all_fences():
    """代码块索引口径：通用围栏在全文中的序号（特殊围栏同样占据索引，
    与前端 matchAll 计数严格一致）"""
    from api.v1.chat.share import _code_blocks
    content = ("```html\n<div>a</div>\n```\n中间文字\n```python\nprint(1)\n```\n"
               "```svg\n<svg/>\n```")
    blocks = _code_blocks(content)
    assert [lang for lang, _ in blocks] == ["html", "python", "svg"]
    assert blocks[1][1].strip() == "print(1)"
    # META 前缀无围栏，剥不剥序列一致（闭栏换行保留，与前端 matchAll 同口径）
    assert _code_blocks("\x00META\x00{}\x00```py\nx\n```") == [("py", "x\n")]


def test_code_share_render():
    """代码块分享页：短标题「代码分享」+ 只含该块代码（转义）+ 品牌回链"""
    from api.v1.chat.share import render_code_share_html
    html = render_code_share_html("babc123", "2026-11-29 12:00",
                                  "python", "print('<x>')\nprint('hi')")
    assert "代码分享" in html.split("</h1>")[0]
    assert "codehead" in html
    assert "&lt;x&gt;" in html
    assert "print(" in html
    assert '<a href="/">小元AI 平台</a>' in html
    assert "AI 生成" in html and "举报入口" in html
    assert "canonical" in html


def test_brand_links_in_both_templates():
    session_html = render_share_html("s1", "标题", "2026-11-06 12:00",
                                     [{"role": "user", "content": "你好"}])
    msg_html = render_message_share_html("m1", "2026-11-29 12:00",
                                         {"role": "user", "content": "你好"}, "sid")
    for html in (session_html, msg_html):
        assert '<a href="/">小元AI 平台</a>' in html   # 顶部 meta 回链
        assert '<div>—— <a href="/">小元AI</a></div>' in html  # 底部品牌回链


# ---------------- 端点 ----------------

def test_message_share_roundtrip_and_idempotent(client, db, user_session, shares_dir):
    h = {"Authorization": f"Bearer {user_session['token']}"}
    sid = user_session["sid"]
    r1 = client.post(f"/api/v1/chat/share/message/{sid}/msg-svg-0001", headers=h)
    assert r1.status_code == 200, r1.text
    url = r1.json()["url"]
    assert url == f"/api/v1/share/{_msg_share_id(sid, 'msg-svg-0001')}"
    # 公开访问：正文 + SVG 内嵌 + 标识 + 品牌回链
    pub = client.get(url)
    assert pub.status_code == 200
    body = pub.text
    assert "这是架构图" in body
    assert "data:image/svg+xml;base64," in body
    assert "AI 生成" in body and "举报入口" in body
    assert '<a href="/">小元AI 平台</a>' in body
    # 幂等：同消息再次分享 → 同一链接
    r2 = client.post(f"/api/v1/chat/share/message/{sid}/msg-svg-0001", headers=h)
    assert r2.status_code == 200
    assert r2.json()["url"] == url
    # 撤销 → 下线
    d = client.delete(f"/api/v1/chat/share/message/{sid}/msg-svg-0001", headers=h)
    assert d.status_code == 200
    assert client.get(url).status_code == 404


def test_message_share_ownership_and_auth(client, db, user_session, shares_dir):
    from api.v1.auth.utils import create_token
    with db.session() as sess:
        from db.session import User
        other = sess.query(User).filter_by(username="__msgshare_other__").first()
        other_id = other.id if other else db.register_user("__msgshare_other__", "test1234")["id"]
    h_other = {"Authorization": f"Bearer {create_token(other_id, 'user')}"}
    sid = user_session["sid"]
    r = client.post(f"/api/v1/chat/share/message/{sid}/msg-svg-0001", headers=h_other)
    assert r.status_code in (403, 404)
    assert client.post(f"/api/v1/chat/share/message/{sid}/msg-svg-0001").status_code == 401


def test_message_share_bad_inputs(client, db, user_session, shares_dir):
    h = {"Authorization": f"Bearer {user_session['token']}"}
    sid = user_session["sid"]
    # 消息不存在
    assert client.post(f"/api/v1/chat/share/message/{sid}/no-such-msg", headers=h).status_code == 404
    # 非法 msg_id 格式
    assert client.post(f"/api/v1/chat/share/message/{sid}/bad%2Fid", headers=h).status_code in (400, 404)
    # 执行窗口会话：T65 二次修正放开消息分享（同会话分享口径）
    exec_sid = db.create_session("执行窗口", user_id=user_session["uid"], agent_kind="claude")["session_id"]
    try:
        db.add_chat(exec_sid, "assistant", "执行日志", msg_id="msg-exec-0001")
        r = client.post(f"/api/v1/chat/share/message/{exec_sid}/msg-exec-0001", headers=h)
        assert r.status_code == 200
    finally:
        with db.session() as sess:
            from db.session import ChatSession, AIChat
            sess.query(AIChat).filter_by(session_id=exec_sid).delete()
            sess.query(ChatSession).filter_by(session_id=exec_sid).delete()
            sess.commit()


def test_message_share_empty_content_400(client, db, user_session, shares_dir):
    h = {"Authorization": f"Bearer {user_session['token']}"}
    sid = user_session["sid"]
    db.add_chat(sid, "assistant", "   ", msg_id="msg-empty-0003")
    try:
        assert client.post(f"/api/v1/chat/share/message/{sid}/msg-empty-0003",
                           headers=h).status_code == 400
    finally:
        with db.session() as sess:
            from db.session import AIChat
            sess.query(AIChat).filter_by(session_id=sid, msg_id="msg-empty-0003").delete()
            sess.commit()


# ---------------- 代码块粒度分享 ----------------

def test_code_share_roundtrip(client, db, user_session, shares_dir):
    """2026-11-29：代码块分享只含该块代码——确定性 ID 幂等/公开 GET/撤销下线"""
    h = {"Authorization": f"Bearer {user_session['token']}"}
    sid = user_session["sid"]
    db.add_chat(sid, "assistant",
                "第一步\n```python\nprint(1)\n```\n第二步\n```python\nprint(2)\n```",
                msg_id="msg-code-0004")
    try:
        r = client.post(f"/api/v1/chat/share/message/{sid}/msg-code-0004/block/1", headers=h)
        assert r.status_code == 200, r.text
        url = r.json()["url"]
        assert url == f"/api/v1/share/{_code_share_id(sid, 'msg-code-0004', 1)}"
        pub = client.get(url)
        assert pub.status_code == 200
        body = pub.text
        assert "代码分享" in body
        assert "print(2)" in body
        assert "print(1)" not in body          # 只分享该代码块，不含消息其余内容
        assert "AI 生成" in body and "举报入口" in body
        assert '<a href="/">小元AI 平台</a>' in body
        # 幂等：同块再次分享 → 同一链接
        r2 = client.post(f"/api/v1/chat/share/message/{sid}/msg-code-0004/block/1", headers=h)
        assert r2.status_code == 200
        assert r2.json()["url"] == url
        # 撤销 → 下线
        d = client.delete(f"/api/v1/chat/share/message/{sid}/msg-code-0004/block/1", headers=h)
        assert d.status_code == 200
        assert client.get(url).status_code == 404
    finally:
        with db.session() as sess:
            from db.session import AIChat
            sess.query(AIChat).filter_by(session_id=sid, msg_id="msg-code-0004").delete()
            sess.commit()


def test_code_share_bad_index(client, db, user_session, shares_dir):
    h = {"Authorization": f"Bearer {user_session['token']}"}
    sid = user_session["sid"]
    db.add_chat(sid, "assistant", "```python\nprint(1)\n```", msg_id="msg-code-0005")
    try:
        # 索引越界 → 404
        assert client.post(f"/api/v1/chat/share/message/{sid}/msg-code-0005/block/3",
                           headers=h).status_code == 404
        # 非数字索引 → 400
        assert client.post(f"/api/v1/chat/share/message/{sid}/msg-code-0005/block/abc",
                           headers=h).status_code == 400
        # 消息不存在 → 404
        assert client.post(f"/api/v1/chat/share/message/{sid}/no-such-msg/block/0",
                           headers=h).status_code == 404
        # 未登录 → 401
        assert client.post(f"/api/v1/chat/share/message/{sid}/msg-code-0005/block/0"
                           ).status_code == 401
    finally:
        with db.session() as sess:
            from db.session import AIChat
            sess.query(AIChat).filter_by(session_id=sid, msg_id="msg-code-0005").delete()
            sess.commit()


# ---------------- 聊天自动展开兼容 ----------------

def test_message_share_id_expandable(tmp_path, monkeypatch):
    """确定性 ID（m+hex）落同目录 → _expand_share_links 零改动兼容"""
    import api.v1.chat.share as share_mod
    from api.v1.chat.router import _expand_share_links
    share_id = _msg_share_id("sid-12345678", "msg-0001")
    assert len(share_id) == 33 and share_id[0] == "m"
    monkeypatch.setattr(share_mod, "_share_path",
                        lambda sid: str(tmp_path / f"{sid}.html"))
    (tmp_path / f"{share_id}.html").write_text(
        "<html><body><div class='bubble'>这是分享的消息正文</div></body></html>",
        encoding="utf-8")
    out = _expand_share_links(f"帮我看看 https://cjyuanai.cn/api/v1/share/{share_id}")
    assert "【分享内容已展开" in out
    assert "这是分享的消息正文" in out


if __name__ == "__main__":
    print("测试入口：pytest test/test_message_share.py -v")
