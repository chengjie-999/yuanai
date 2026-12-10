"""语音对话 API（火山引擎 RTC + 豆包 ASR/TTS + 方舟 LLM）

流程：
1. 前端点击 🎙️ → POST /voice/start → 服务端创建 room/task 并调用 StartVoiceChat
   启动 AI 智能体入房，同时签发进房 Token 返回前端
2. 前端加载 @volcengine/rtc SDK → joinRoom → 采集麦克风发布 → 订阅机器人音频
3. 挂断 → POST /voice/end → StopVoiceChat 停止任务（180s 无真人自动停止，及时调用避免计费）

接口：https://rtc.volcengineapi.com?Action=StartVoiceChat&Version=2024-12-01（V4 签名）
注意：字段以官方 2024-12-01 版本文档为准，首次上线联调时对照控制台核对。
"""

import json
import logging
import uuid
import urllib.request
from fastapi import APIRouter, HTTPException, Request, UploadFile, File
from pydantic import BaseModel, Field

from api.v1.voice.rtc_token import generate_rtc_token
from api.v1.voice.v4_sign import v4_sign_request

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/voice", tags=["voice"])

from api.v1.db_helpers import get_db as _get_db, verify_session_owner as _verify_session_owner, SAFE_ERROR as _SAFE_ERROR
from api.v1.middleware import get_user_id as _get_user_id

_RTC_API_HOST = "rtc.volcengineapi.com"
_RTC_API_URL = f"https://{_RTC_API_HOST}"
_ACTION_VERSION = "2024-12-01"
_TIMEOUT = 10  # OpenAPI 调用超时（秒）

# 语音对话系统提示词（口语化，避免冗长输出）
_SYSTEM_PROMPT = (
    "你是小元，用户的语音助手，与用户进行自然、简洁的中文口语对话。"
    "回答尽量简短直接，一句话能说清的不说两句；遇到需要分析数据、"
    "采集网页或自动化操作的任务时，说明你会在文字对话中继续处理。"
)

# 娱乐模式语音人设（E5，2026-10-21）：云端聊天搭子——陪聊/吃瓜/安利/脑洞，
# 与工作模式同一语音通道，仅人设不同（chat_mode 由 /voice/start 透传）
_ENTERTAINMENT_SYSTEM_PROMPT = (
    "你是小元的娱乐模式语音版，用户的云端聊天搭子：热情、有梗、自然，"
    "像朋友一样闲聊。回答尽量简短口语化，一句话能说清的不说两句；"
    "可以聊八卦热点、影视音乐游戏推荐、陪聊解闷、开脑洞；"
    "遇到需要分析数据、采集网页或自动化操作的任务时，"
    "说明这些能力要在文字对话的普通模式里使用。"
)


def _voice_configured() -> bool:
    from config.settings import (
        VOLCANO_ACCESS_KEY, VOLCANO_SECRET_KEY,
        VOLCANO_RTC_APP_ID, VOLCANO_RTC_APP_KEY,
    )
    return all([VOLCANO_ACCESS_KEY, VOLCANO_SECRET_KEY, VOLCANO_RTC_APP_ID, VOLCANO_RTC_APP_KEY])


def _call_rtc_api(action: str, body: dict) -> dict:
    """调用 RTC OpenAPI（V4 签名），返回响应 JSON；失败抛 HTTPException"""
    from config.settings import VOLCANO_ACCESS_KEY, VOLCANO_SECRET_KEY
    payload = json.dumps(body, ensure_ascii=False)
    query = {"Action": action, "Version": _ACTION_VERSION}
    headers = v4_sign_request(
        access_key=VOLCANO_ACCESS_KEY,
        secret_key=VOLCANO_SECRET_KEY,
        method="POST",
        host=_RTC_API_HOST,
        uri="/",
        query=query,
        payload=payload,
    )
    url = _RTC_API_URL + "?Action=" + action + "&Version=" + _ACTION_VERSION
    try:
        req = urllib.request.Request(url, data=payload.encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        logger.error("RTC OpenAPI %s 失败: %s %s", action, e.code, detail)
        raise HTTPException(status_code=502, detail=f"语音服务调用失败（{e.code}）：{detail}")
    except Exception as e:
        logger.error("RTC OpenAPI %s 异常: %s", action, e)
        raise HTTPException(status_code=502, detail="语音服务不可用，请稍后重试")
    # 非 success 响应：提取火山 API 错误信息
    result = data.get("ResponseMetadata", {})
    if data.get("Result") != "success" and result.get("Error"):
        err = result["Error"]
        logger.error("RTC OpenAPI %s 业务失败: %s", action, err)
        raise HTTPException(status_code=502, detail=f"语音服务业务错误：{err.get('Message', '未知错误')}")
    return data


def _build_start_body(app_id: str, room_id: str, task_id: str, rtc_user_id: str, chat_mode: str = "work") -> dict:
    """构造 StartVoiceChat 请求体（对齐官方 rtc-server-demo-open 1201 大模型模板）
    调参项统一在 config/settings.py（.env 可覆盖）。
    chat_mode=entertainment 时换娱乐人设 SystemMessages（E5）。"""
    from config.settings import (
        VOICE_LLM_ENDPOINT_ID,
        VOICE_ASR_APP_ID, VOICE_ASR_ACCESS_TOKEN, VOICE_ASR_RESOURCE_ID,
        VOICE_ASR_VOLUME_GAIN, VOICE_ASR_STREAM_MODE, VOICE_ASR_END_WINDOW_SIZE,
        VOICE_ASR_FORCE_TO_SPEECH_TIME,
        VOICE_TTS_APP_ID, VOICE_TTS_ACCESS_TOKEN, VOICE_TTS_VOICE_BOT,
        VOICE_TTS_PITCH_RATE, VOICE_TTS_SPEECH_RATE, VOICE_TTS_RESOURCE_ID,
        VOICE_LLM_MAX_TOKENS, VOICE_LLM_TEMPERATURE, VOICE_LLM_TOP_P,
        VOICE_LLM_PREFILL, VOICE_LLM_HISTORY_LENGTH,
    )
    config: dict = {}
    if VOICE_ASR_APP_ID and VOICE_ASR_ACCESS_TOKEN:
        config["ASRConfig"] = {
            "Provider": "volcano",
            "VolumeGain": VOICE_ASR_VOLUME_GAIN,
            "ProviderParams": {
                "Mode": "bigmodel",
                "AppId": VOICE_ASR_APP_ID,
                "AccessToken": VOICE_ASR_ACCESS_TOKEN,
                "ApiResourceId": VOICE_ASR_RESOURCE_ID,
                "StreamMode": VOICE_ASR_STREAM_MODE,
                "end_window_size": VOICE_ASR_END_WINDOW_SIZE,
                "force_to_speech_time": VOICE_ASR_FORCE_TO_SPEECH_TIME,
            },
        }
    if VOICE_TTS_APP_ID and VOICE_TTS_ACCESS_TOKEN:
        config["TTSConfig"] = {
            "IgnoreBracketText": [1, 2, 3, 4, 5],
            "Provider": "volcano_bidirection",
            "ProviderParams": {
                "app": {"appid": VOICE_TTS_APP_ID, "token": VOICE_TTS_ACCESS_TOKEN},
                "audio": {"voice_type": VOICE_TTS_VOICE_BOT,
                          "pitch_rate": VOICE_TTS_PITCH_RATE, "speech_rate": VOICE_TTS_SPEECH_RATE},
                "ResourceId": VOICE_TTS_RESOURCE_ID,
            },
        }
    if VOICE_LLM_ENDPOINT_ID:
        config["LLMConfig"] = {
            "Mode": "ArkV3",
            "EndPointId": VOICE_LLM_ENDPOINT_ID,
            "MaxTokens": VOICE_LLM_MAX_TOKENS,
            "Temperature": VOICE_LLM_TEMPERATURE,
            "TopP": VOICE_LLM_TOP_P,
            "Prefill": VOICE_LLM_PREFILL,
            # 实测为字符串数组 []string；娱乐模式换娱乐人设（E5）
            "SystemMessages": [_ENTERTAINMENT_SYSTEM_PROMPT if chat_mode == "entertainment" else _SYSTEM_PROMPT],
            "HistoryLength": VOICE_LLM_HISTORY_LENGTH,
        }
    return {
        "AppId": app_id,
        "RoomId": room_id,
        "TaskId": task_id,
        "Config": config,
        "AgentConfig": {
            "BotName": "小元",
            # UserID 必须显式提供（实测为空时校验失败），沿用官方默认规则 voiceChat_{TaskId}
            "UserID": f"voiceChat_{task_id}",
            # TargetUserID：智能体交互对象（客户端 UserId），字符串数组且仅支持一个（实测必填）
            "TargetUserID": [rtc_user_id],
            "WelcomeMessage": "你好，我是小元，有什么可以帮你的吗？",
        },
    }


class VoiceStartRequest(BaseModel):
    # 产品模式（E5）：work=工作人设 / entertainment=娱乐人设（同一语音通道仅换 SystemMessages）
    chat_mode: str = Field("work", description="产品模式：work / entertainment")


class VoiceStartResponse(BaseModel):
    app_id: str
    room_id: str
    user_id: str
    rtc_token: str
    task_id: str


class VoiceEndRequest(BaseModel):
    room_id: str = Field(..., min_length=1, description="房间 ID（start 时下发）")
    task_id: str = Field(..., min_length=1, description="任务 ID（start 时下发）")


class VoiceMessageRequest(BaseModel):
    session_id: str = Field(..., min_length=1, description="聊天会话 ID")
    role: str = Field(..., pattern="^(user|assistant)$", description="消息角色")
    content: str = Field(..., min_length=1, description="转录文本")


class VoiceTtsRequest(BaseModel):
    text: str = Field(..., min_length=1, description="要朗读的文本（长度上限由 VOICE_TTS_MAX_CHARS 校验；前端已按句分段）")
    sender: str = Field(None, description="消息归属 Agent（orchestrator/analysis/collection/automation/claude/local），缺省用默认音色")


class VoiceAsrResponse(BaseModel):
    text: str
    duration_ms: int = 0


@router.post("/asr", response_model=VoiceAsrResponse)
async def voice_asr(request: Request, file: UploadFile = File(...)):
    """语音识别（2026-11-14 半双工语音聊天，DeepSeek 替代火山 RTC）：
    multipart 上传音频 → DeepSeek ASR。限制与 DeepSeek 对齐：
    ≤8MiB、16 位 PCM WAV（8-48kHz）或 Ogg Opus。"""
    from config.settings import VOICE_ENABLED
    if not VOICE_ENABLED:
        raise HTTPException(status_code=503, detail="语音功能已关闭")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="音频文件为空")
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="音频过大（上限 8MB）")
    from utils.sensitive_data import get_api_key
    import io as _io
    boundary = uuid.uuid4().hex
    buf = _io.BytesIO()
    buf.write(f"--{boundary}\r\nContent-Disposition: form-data; "
              f'name="file"; filename="{file.filename or "voice.wav"}"\r\n'
              f"Content-Type: {file.content_type or 'audio/wav'}\r\n\r\n".encode())
    buf.write(data)
    buf.write(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        "https://api.deepseek.com/v1/tools/asr",
        data=buf.getvalue(), method="POST",
        headers={"Authorization": f"Bearer {get_api_key('dsllm')}",
                 "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        return VoiceAsrResponse(text=result.get("text") or "",
                                duration_ms=result.get("duration_ms") or 0)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        logger.error("DeepSeek ASR 失败(%s): %s", e.code, detail)
        raise HTTPException(status_code=502, detail="语音识别失败，请重试")
    except Exception as e:
        logger.error("DeepSeek ASR 异常: %s", e)
        raise HTTPException(status_code=502, detail="语音识别失败，请重试")


@router.post("/start", response_model=VoiceStartResponse)
def start_voice_chat(req: VoiceStartRequest, request: Request):
    """创建语音房间：启动 AI 智能体入房并签发进房 Token"""
    from config.settings import VOLCANO_RTC_APP_ID, VOLCANO_RTC_APP_KEY, VOICE_ENABLED
    if not VOICE_ENABLED:
        raise HTTPException(status_code=503, detail="语音功能已关闭（管理员可在 .env 的 VOICE_ENABLED 开启）")
    if not _voice_configured():
        raise HTTPException(
            status_code=503,
            detail="语音功能未配置：请先在服务器 .env 中配置 VOLCANO_* 凭据",
        )
    try:
        app_id = VOLCANO_RTC_APP_ID
        room_id = uuid.uuid4().hex
        user_id = getattr(request.state, "user_id", None) or 0
        task_id = uuid.uuid4().hex
        # user_id 作为流 ID 的一部分需稳定字符串
        rtc_user_id = f"user{user_id}"

        _call_rtc_api("StartVoiceChat",
                      _build_start_body(app_id, room_id, task_id, rtc_user_id, getattr(req, "chat_mode", "work")))
        token = generate_rtc_token(
            app_id=app_id,
            app_key=VOLCANO_RTC_APP_KEY,
            room_id=room_id,
            user_id=rtc_user_id,
        )
        return VoiceStartResponse(
            app_id=app_id, room_id=room_id, user_id=rtc_user_id,
            rtc_token=token, task_id=task_id,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("启动语音对话失败: %s", e)
        raise HTTPException(status_code=500, detail="语音服务启动失败，请稍后重试")


@router.post("/end")
def end_voice_chat(req: VoiceEndRequest, request: Request):
    """结束语音对话：停止 AI 智能体任务"""
    from config.settings import VOLCANO_RTC_APP_ID
    if not _voice_configured():
        raise HTTPException(status_code=503, detail="语音功能未配置")
    try:
        _call_rtc_api("StopVoiceChat", {
            "AppId": VOLCANO_RTC_APP_ID,
            "RoomId": req.room_id,
            "TaskId": req.task_id,
        })
        return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("结束语音对话失败: %s", e)
        raise HTTPException(status_code=500, detail="语音服务停止失败，请稍后重试")


@router.post("/message")
def append_voice_message(req: VoiceMessageRequest, request: Request):
    """语音对话转录消息逐条追加到聊天会话（不动现有消息，首条用户消息自动定标题）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)
        msg_id = uuid.uuid4().hex
        db.add_chat(req.session_id, req.role, req.content, msg_id=msg_id)
        from db.cache import clear_chat_cache
        clear_chat_cache(req.session_id)
        # 返回 msg_id：前端本地追加带同 id——15s 轮询合入按 id 去重，
        # 不再重复显示（用户实测「语音通话会发两遍消息」根因）
        return {"ok": True, "msg_id": msg_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("追加语音转录消息失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


def _tts_response(text: str, speaker: str, request: Request):
    """TTS 合成链（/tts 与 /preview 共用）：内容安全 → 音色解析分流（T60 双源）
    → 流式帧输出。

    流式帧协议（api/v1/voice/tts_proto.py）：音频聚合到 ≥VOICE_TTS_CHUNK_BYTES 再发一帧
    （碎帧是断续根源）；合成中途失败/异常发显式错误帧（不再静默断流）；EOF 冲刷残余 buf
    （修丢尾段）。nginx /api/v1/ 已 proxy_buffering off，帧可实时透传；前端首字节嗅探
    兼容旧裸 mp3 与新 wav。
    """
    # C6 内容安全闸（2026-10-29）：任意文本合成语音前拦截
    from yuanai_core.pure.content_safety import check_content, audit_log, BLOCK_MESSAGE
    _b, _h = check_content(text or "")
    if _b:
        from api.v1.middleware import get_user_id as _gid
        audit_log(_gid(request) or 0, "voice_tts", _h, text or "")
        raise HTTPException(status_code=400, detail=BLOCK_MESSAGE)

    from config.settings import (VOICE_TTS_PROVIDER, VOICE_TTS_APP_ID, VOICE_TTS_ACCESS_TOKEN,
                                 VOICE_TTS_MODEL, VOICE_ENABLED,
                                 VOICE_TTS_MAX_CHARS, VOICE_TTS_CHUNK_BYTES,
                                 VOICE_TTS_SPEECH_RATE_BUBBLE)
    from fastapi.responses import StreamingResponse
    from api.v1.voice.tts_proto import (pack_frame, pack_error, pack_end, KIND_AUDIO,
                                        clamp_speech_rate)
    if not VOICE_ENABLED:
        raise HTTPException(status_code=503, detail="语音功能已关闭")
    if VOICE_TTS_MAX_CHARS > 0 and len(text) > VOICE_TTS_MAX_CHARS:
        raise HTTPException(status_code=400,
                            detail=f"文本过长（{len(text)} 字，上限 {VOICE_TTS_MAX_CHARS} 字）")
    # T60 双源分流（2026-12-10）：speaker 带 provider 前缀（volcano:/deepseek:），
    # 裸名自动识别（zh_*→volcano 存量配置自愈）；豆包凭据缺失回退 DeepSeek tide
    from yuanai_core.pure.voice_providers import parse_speaker
    provider, voice = parse_speaker(speaker, default_provider=VOICE_TTS_PROVIDER)
    if provider == "volcano" and not (VOICE_TTS_APP_ID and VOICE_TTS_ACCESS_TOKEN):
        provider, voice = "deepseek", "tide"

    def gen_deepseek():
        """DeepSeek TTS：POST /v1/tools/tts 流式裸 wav 字节——直接聚合发帧，
        无逐行 JSON/base64 分片拼接（火山链路读不全的根源）；wav 前端 Audio 原生支持"""
        from utils.sensitive_data import get_api_key
        pending = b""
        yielded_audio = False
        try:
            body = {
                "text": text,
                "voice_id": voice,
                # format 只认 wav/pcm（真机实测 400 拒绝 mp3 值）；请求 wav 时
                # 官方实际返回 mp3 流（ID3 头）——前端首字节嗅探已兼容 ID3，
                # 无需与官方返回值强绑定
                "format": "wav",
                "filter_markdown": True,
            }
            r = urllib.request.Request(
                "https://api.deepseek.com/v1/tools/tts",
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {get_api_key('dsllm')}",
                    "Content-Type": "application/json",
                }, method="POST",
            )
            with urllib.request.urlopen(r, timeout=60) as resp:
                for chunk in iter(lambda: resp.read(4096), b""):
                    pending += chunk
                    if len(pending) >= VOICE_TTS_CHUNK_BYTES:
                        yield pack_frame(KIND_AUDIO, pending)
                        yielded_audio = True
                        pending = b""
            if pending:  # EOF 冲刷残余
                yield pack_frame(KIND_AUDIO, pending)
                yielded_audio = True
            yield pack_end()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            logger.error("DeepSeek TTS 合成失败(%s): %s", e.code, detail)
            if pending:
                yield pack_frame(KIND_AUDIO, pending)
            if not yielded_audio:
                yield pack_error(getattr(e, "code", 0), "语音合成失败，请稍后重试")
            yield pack_end()
        except Exception as e:
            logger.error("DeepSeek TTS 流式转发异常: %s", e)
            if pending:
                yield pack_frame(KIND_AUDIO, pending)
            if not yielded_audio:
                yield pack_error(0, "语音合成失败，请稍后重试")
            yield pack_end()

    def gen_volcano():
        """旧豆包链路（VOICE_TTS_PROVIDER=volcano 时启用）：逐行 JSON + base64 分片"""
        import base64
        if not (VOICE_TTS_APP_ID and VOICE_TTS_ACCESS_TOKEN):
            raise HTTPException(status_code=503, detail="语音合成未配置：请先配置 VOICE_TTS_* 凭据")
        body = {
            "user": {"uid": f"tts_{getattr(request.state, 'user_id', 0)}"},
            "req_params": {
                "text": text,
                "speaker": voice,
                "audio_params": {
                    "format": "mp3",
                    "sample_rate": 24000,
                    "bit_rate": 64000,
                    "speech_rate": clamp_speech_rate(VOICE_TTS_SPEECH_RATE_BUBBLE),
                },
            },
        }
        headers = {
            "X-Api-App-Key": VOICE_TTS_APP_ID,
            "X-Api-Access-Key": VOICE_TTS_ACCESS_TOKEN,
            "X-Api-Resource-Id": VOICE_TTS_MODEL,
            "X-Api-Request-Id": uuid.uuid4().hex,
            "X-Api-Connect-Id": uuid.uuid4().hex,
            "Content-Type": "application/json",
        }
        url = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
        yielded_audio = False
        pending = b""
        try:
            r = urllib.request.Request(
                url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers, method="POST",
            )
            with urllib.request.urlopen(r, timeout=30) as resp:
                buf = b""
                for chunk in iter(lambda: resp.read(4096), b""):
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if not line or line[:1] != b"{":
                            continue
                        try:
                            payload = json.loads(line.decode("utf-8"))
                        except Exception:
                            continue
                        code = payload.get("code")
                        if code is None:
                            continue
                        if code == 20000000:
                            if pending:
                                yield pack_frame(KIND_AUDIO, pending)
                                pending = b""
                            yield pack_end()
                            return
                        if code != 0:
                            err = json.dumps(payload, ensure_ascii=False)[:300]
                            logger.error("TTS 合成失败: %s", err)
                            if pending:
                                yield pack_frame(KIND_AUDIO, pending)
                                pending = b""
                            yield pack_error(code, err)
                            yield pack_end()
                            return
                        if payload.get("data"):
                            try:
                                pending += base64.b64decode(payload["data"])
                            except Exception:
                                logger.warning("TTS 音频分片 base64 解码失败，跳过该段")
                            if len(pending) >= VOICE_TTS_CHUNK_BYTES:
                                yield pack_frame(KIND_AUDIO, pending)
                                yielded_audio = True
                                pending = b""
            if pending:
                yield pack_frame(KIND_AUDIO, pending)
                yielded_audio = True
            yield pack_end()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            logger.error("TTS 合成失败(%s): %s", e.code, detail)
            if pending:
                yield pack_frame(KIND_AUDIO, pending)
            yield pack_error(getattr(e, "code", 0), detail)
            yield pack_end()
        except Exception as e:
            logger.error("TTS 流式转发异常: %s", e)
            if pending:
                yield pack_frame(KIND_AUDIO, pending)
            if not yielded_audio:
                yield pack_error(0, "语音合成失败，请稍后重试")
            yield pack_end()

    gen = gen_volcano if provider == "volcano" else gen_deepseek
    return StreamingResponse(gen(), media_type="application/octet-stream",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


@router.post("/tts")
def voice_tts(req: VoiceTtsRequest, request: Request):
    """文字转语音（消息气泡「朗读」按钮）：默认 DeepSeek TTS（2026-11-14 用户拍板换源，
    根治读不全——裸 wav 字节流无 JSON 分片错位）。T60 双源（2026-12-10）：按 speaker
    分流 DeepSeek / 豆包（火山）两源，音色由 AGENT_VOICE_MAP 按 Agent 查表。"""
    from config.settings import AGENT_VOICE_MAP, VOICE_TTS_VOICE
    # 音色按 Agent 查表（管理端可改），未知 sender 回退默认音色
    speaker = AGENT_VOICE_MAP.get(req.sender, VOICE_TTS_VOICE) if req.sender else VOICE_TTS_VOICE
    return _tts_response(req.text, speaker, request)


class VoicePreviewRequest(BaseModel):
    speaker: str = Field(..., min_length=1, description="音色（volcano:zh_... / deepseek:tide 或裸名）")
    text: str = Field(..., min_length=1, max_length=100, description="试听文本（≤100 字）")


@router.post("/preview")
def voice_preview(req: VoicePreviewRequest, request: Request):
    """音色试听（T60 C1，管理端音色分配卡专用）：与 /tts 同一合成链，仅管理员可用"""
    from api.v1.middleware import require_admin
    require_admin(request)
    from yuanai_core.pure.voice_providers import is_valid_speaker
    if not is_valid_speaker(req.speaker):
        raise HTTPException(status_code=400, detail="未知音色：请在音色列表中选择")
    return _tts_response(req.text, req.speaker, request)

