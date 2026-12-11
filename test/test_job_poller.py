# -*- coding: utf-8 -*-
"""T61-C2 作业队列客户端测试（2026-12-10）：poll 取活/并发执行/流式攒批
+seq/连接类失败重排队/result 收尾/401 停连/404 回退 WS/事件按 rid 路由。
零网络——_post 打桩（httpx 不发起真实请求）。
"""
import asyncio
from types import SimpleNamespace

import pytest

from agent.job_poller import AgentJobClient, _StreamSink
from yuanai_core.core.schemas import AgentEvent


def _client(**kw):
    return AgentJobClient(server_url="http://127.0.0.1:8000", agent_id="42",
                          agent_name="测试", capabilities=["analysis"],
                          agent_token="sec", **kw)


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


# ── 取活与派发 ──────────────────────────────────────────────────────────

def test_poll_claims_and_runs_stop_job():
    calls = []
    client = _client()
    stopped = {}

    async def fake_post(url, body, timeout=None):
        calls.append((url, body))
        if url.endswith("/jobs/poll"):
            if len([c for c in calls if c[0].endswith("/jobs/poll")]) == 1:
                return _Resp(200, {"job": {"job_id": 7, "kind": "stop_request",
                                           "payload": {"request_id": "r9"},
                                           "request_id": ""}})
            client._running = False  # 第二次 poll 前停循环
            return _Resp(200, {"job": None})
        return _Resp(200, {"ok": True})

    client._post = fake_post
    client.on_stop_request(lambda rid: stopped.update(rid=rid))

    async def main():
        await client.connect()

    asyncio.run(main())
    assert stopped == {"rid": "r9"}
    # result 收尾走 result 端点
    assert any(u.endswith("/jobs/7/result") for u, _ in calls)


def test_poll_dispatches_job_then_keeps_polling():
    """认领后立即继续轮询（stop/RPC 不排队等长对话）——第二轮 poll 发出时
    对话作业仍未执行完（并发证明）"""
    client = _client()
    started = asyncio.Event()
    release = asyncio.Event()
    chat_finished = asyncio.Event()
    poll_count = 0

    async def chat(req):
        started.set()
        await release.wait()
        chat_finished.set()
        yield AgentEvent(type="done", data="", request_id=req.request_id)

    client._on_chat_request = chat

    async def fake_post(url, body, timeout=None):
        nonlocal poll_count
        if url.endswith("/jobs/poll"):
            poll_count += 1
            if poll_count == 1:
                return _Resp(200, {"job": {"job_id": 1, "kind": "chat_request",
                                           "payload": {"prompt": "x"},
                                           "request_id": "c1"}})
            # 第二轮 poll：此时对话必须还在执行（未 release）
            assert not chat_finished.is_set(), "第二轮 poll 发出前对话不该已结束"
            client._running = False
            return _Resp(200, {"job": None})
        return _Resp(200, {})

    client._post = fake_post

    async def main():
        task = asyncio.create_task(client.connect())
        await started.wait()
        await asyncio.sleep(0.05)  # 给第二轮 poll 时间发出
        assert poll_count >= 2, "认领后应继续轮询"
        release.set()
        await task

    asyncio.run(main())


def test_poll_401_stops_and_calls_auth_rejected():
    client = _client()
    rejected = {}
    client.on_auth_rejected(lambda code: rejected.update(code=code))

    async def fake_post(url, body, timeout=None):
        return _Resp(401)

    client._post = fake_post

    async def main():
        await client.connect()

    asyncio.run(main())
    assert rejected == {"code": "401"}
    assert client._running is False


def test_poll_404_falls_back_to_ws(monkeypatch):
    captured = {}

    class _FakeWs:
        def __init__(self, **kw):
            captured["kw"] = kw
            self.handlers = {}

        def __getattr__(self, name):  # 任意 on_xxx 注册统一收
            if name.startswith("on_"):
                return lambda h: self.handlers.__setitem__(name, h)
            raise AttributeError(name)

        async def connect(self):
            captured["connected"] = True

    import agent.ws_client as wsm
    monkeypatch.setattr(wsm, "AgentWSClient", _FakeWs)
    client = _client()

    async def fake_post(url, body, timeout=None):
        return _Resp(404)

    client._post = fake_post

    async def main():
        await client.connect()

    asyncio.run(main())
    assert captured["connected"] is True
    assert captured["kw"]["agent_id"] == "42"
    assert captured["kw"]["agent_token"] == "sec"
    # 回调转移：stop 已注册到回退客户端
    assert captured["kw"]["on_chat_request"] is None
    client.on_stop_request(lambda rid: None)
    assert client._fallback is not None


def test_hello_payload_shape():
    c = _client(features=["cloud_intent_v1"])
    hello = c._hello_payload()
    assert hello["agent_name"] == "测试"
    assert hello["features"] == ["cloud_intent_v1"]
    assert "machine_name" in hello


# ── 流式 sink ───────────────────────────────────────────────────────────

def _resp_recorder():
    calls = []

    async def fake_post(url, body, timeout=None):
        calls.append((url, body))
        return _Resp(200, {})

    return fake_post, calls


def test_stream_sink_batches_and_advances_seq():
    client = _client()
    fake, calls = _resp_recorder()
    client._post = fake
    sink = _StreamSink(client, 5)

    async def main():
        await sink.push(AgentEvent(type="token", data="你", request_id="r"))
        assert sink.buffer        # 未达阈值不立即刷
        await sink.flush(force=True)
        assert sink.buffer == []
        assert sink.seq == 1

    asyncio.run(main())
    url, body = calls[0]
    assert url.endswith("/jobs/5/stream")
    assert body["seq"] == 0
    assert body["events"][0]["data"] == "你"


def test_stream_sink_retries_on_connection_error(monkeypatch):
    import httpx
    client = _client()
    state = {"fails": 1}

    async def fake_post(url, body, timeout=None):
        if state["fails"] > 0:
            state["fails"] -= 1
            raise httpx.ConnectError("boom")
        return _Resp(200, {})

    client._post = fake_post
    sink = _StreamSink(client, 5)

    async def main():
        await sink.push(AgentEvent(type="token", data="A", request_id="r"))
        await sink.flush(force=True)   # 失败 → 事件重排队
        assert len(sink.buffer) == 1
        await sink.flush(force=True)   # 第二次成功
        assert sink.buffer == []
        assert sink.seq == 1

    asyncio.run(main())


# ── 非流式派发 ──────────────────────────────────────────────────────────

def test_dispatch_get_cwd_and_set_cwd():
    client = _client()
    client.on_cwd_query(lambda: {"cwd": "D:/x", "is_git": True, "branch": "develop"})
    client.on_cwd_set(lambda p: {"cwd": p, "is_git": False, "branch": ""})

    async def main():
        g = await client._dispatch(1, "", "get_cwd", {})
        s = await client._dispatch(2, "", "set_cwd", {"path": "D:/y"})
        return g, s

    g, s = asyncio.run(main())
    assert g == {"ok": True, "detail": "", "cwd": "D:/x", "is_git": True,
                 "branch": "develop"}
    assert s["cwd"] == "D:/y"


def test_dispatch_set_cwd_rejection():
    client = _client()

    def boom(path):
        raise ValueError("不能把系统目录当作工作仓库")

    client.on_cwd_set(boom)
    r = asyncio.run(client._dispatch(1, "", "set_cwd", {"path": "C:/Windows"}))
    assert r["ok"] is False
    assert "系统目录" in r["detail"]


def test_dispatch_screenshot_uses_registered_handler():
    client = _client()
    SHOT = {"ok": True, "image": "JPEG", "width": 1920, "height": 1080,
            "monitors": 1, "detail": ""}
    seen = {}
    client.on_screenshot(lambda m: seen.update(monitor=m) or dict(SHOT))
    r = asyncio.run(client._dispatch(1, "", "take_screenshot", {"monitor": 1}))
    assert r == SHOT
    assert seen == {"monitor": 1}


def test_dispatch_list_commands():
    client = _client()
    client.on_list_commands(lambda: [{"name": "/claude", "description": "d"}])
    r = asyncio.run(client._dispatch(1, "", "list_commands", {}))
    assert r == {"commands": [{"name": "/claude", "description": "d"}]}


def test_dispatch_unknown_kind():
    client = _client()
    r = asyncio.run(client._dispatch(1, "", "nope", {}))
    assert r["ok"] is False
    assert "未知作业类型" in r["detail"]


# ── 对话作业 ────────────────────────────────────────────────────────────

def test_chat_job_streams_events_and_finishes():
    client = _client()
    streamed = []
    results = []

    async def fake_post(url, body, timeout=None):
        if url.endswith("/stream"):
            streamed.append(body)
            return _Resp(200, {})
        if url.endswith("/result"):
            results.append(body)
            return _Resp(200, {"ok": True})
        raise AssertionError(f"意外请求: {url}")

    client._post = fake_post

    async def chat(req):
        assert req.request_id == "c1"
        yield AgentEvent(type="token", data="你", request_id="c1")
        yield AgentEvent(type="done", data="", request_id="c1")

    client._on_chat_request = chat

    async def main():
        await client._run_chat_job(9, "c1", {"prompt": "hi", "user_id": 3})

    asyncio.run(main())
    assert len(streamed) == 1
    assert [e["data"] for e in streamed[0]["events"]] == ["你", ""]
    assert streamed[0]["events"][1]["type"] == "done"
    assert results[-1] == {"status": "done", "result": {"ok": True}, "error": ""}


def test_chat_job_error_marks_failed_and_sends_error_event():
    client = _client()
    streamed = []
    results = []

    async def fake_post(url, body, timeout=None):
        if url.endswith("/stream"):
            streamed.append(body)
            return _Resp(200, {})
        if url.endswith("/result"):
            results.append(body)
            return _Resp(200, {"ok": True})
        raise AssertionError(f"意外请求: {url}")

    client._post = fake_post

    async def chat(req):
        if False:  # 保持 async generator 形态（真实 route 即异步生成器）
            yield
        raise RuntimeError("本机炸了")

    client._on_chat_request = chat

    async def main():
        await client._run_chat_job(9, "c2", {"prompt": "hi"})

    asyncio.run(main())
    assert [e["type"] for e in streamed[0]["events"]] == ["error"]
    assert results[-1]["status"] == "failed"
    assert "本机炸了" in results[-1]["error"]


def test_chat_job_final_flush_recovers_and_done(monkeypatch):
    """2026-12-11 截断排查回归：末批 flush 连接失败重排队后重试补发成功——
    尾部事件（含 done）不丢，result 正常 done（此前无人补发，桥接干等超时）"""
    import httpx
    from agent import job_poller
    client = _client()
    state = {"fails": 1}
    streamed = []
    results = []

    async def fake_post(url, body, timeout=None):
        if url.endswith("/stream"):
            if state["fails"] > 0:
                state["fails"] -= 1
                raise httpx.ConnectError("网断了一下")
            streamed.append(body)
            return _Resp(200, {})
        if url.endswith("/result"):
            results.append(body)
            return _Resp(200, {"ok": True})
        raise AssertionError(f"意外请求: {url}")

    client._post = fake_post

    async def _nosleep(_s):
        return None

    monkeypatch.setattr(job_poller.asyncio, "sleep", _nosleep)

    async def chat(req):
        yield AgentEvent(type="token", data="尾部", request_id="c3")
        yield AgentEvent(type="done", data="", request_id="c3")

    client._on_chat_request = chat

    async def main():
        await client._run_chat_job(9, "c3", {"prompt": "hi"})

    asyncio.run(main())
    assert len(streamed) == 1  # 首次失败重排队，重试一次成功
    assert [e["data"] for e in streamed[0]["events"]] == ["尾部", ""]
    assert results[-1] == {"status": "done", "result": {"ok": True}, "error": ""}


def test_chat_job_final_flush_always_fails_marks_failed(monkeypatch):
    """2026-12-11 截断排查回归：末批 flush 重试 3 次仍失败 → 标 failed
    （失败可感知，桥接走 error 终止；不假 done 静默丢尾）"""
    import httpx
    from agent import job_poller
    client = _client()
    attempts = []
    results = []

    async def fake_post(url, body, timeout=None):
        if url.endswith("/stream"):
            attempts.append(1)
            raise httpx.ConnectError("网彻底断了")
        if url.endswith("/result"):
            results.append(body)
            return _Resp(200, {"ok": True})
        raise AssertionError(f"意外请求: {url}")

    client._post = fake_post

    async def _nosleep(_s):
        return None

    monkeypatch.setattr(job_poller.asyncio, "sleep", _nosleep)

    async def chat(req):
        yield AgentEvent(type="token", data="尾部", request_id="c4")
        yield AgentEvent(type="done", data="", request_id="c4")

    client._on_chat_request = chat

    async def main():
        await client._run_chat_job(9, "c4", {"prompt": "hi"})

    asyncio.run(main())
    assert len(attempts) == 4  # 首次 + 3 次重试
    assert results[-1]["status"] == "failed"
    assert "流式回传失败" in results[-1]["error"]


# ── 事件路由 ────────────────────────────────────────────────────────────

def test_send_event_routes_by_request_id():
    client = _client()
    got = []

    class _FakeSink:
        async def push(self, event):
            got.append((event.request_id, event.data))

    client._sinks["r1"] = _FakeSink()
    client._sinks["r2"] = _FakeSink()

    async def main():
        client.send_event(AgentEvent(type="progress", data={"n": 1}, request_id="r1"))
        await asyncio.sleep(0.05)

    asyncio.run(main())
    assert got == [("r1", {"n": 1})]


def test_send_event_without_sink_is_silent():
    client = _client()

    async def main():
        client.send_event(AgentEvent(type="progress", data={}, request_id="rx"))
        await asyncio.sleep(0.05)

    asyncio.run(main())


def test_send_activity_posts_rest():
    client = _client()
    posted = []
    client._post = None  # 连接未建立 → 丢弃（_post_activity 守卫）

    async def main():
        await client._post_activity({"message": "m"})
        return posted

    asyncio.run(main())
    assert posted == []
