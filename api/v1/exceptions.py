"""统一异常层次 — 所有 API 错误通过 AppError 返回一致的结构。

T66-4（2026-12-11）：统一错误体 {code, detail, request_id}——AppError/
HTTPException/422 校验失败/未捕获异常四种来源同一结构；request_id 关联
服务端日志（客户端报错可回传排查，X-Request-Id 响应头同值）。
"""

import logging
import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("api.error")


def _request_id(request: Request) -> str:
    """取请求级 id（request_id_middleware 已设）；无则生成（兜底路径）"""
    rid = getattr(request.state, "request_id", None)
    if rid:
        return rid
    rid = uuid.uuid4().hex[:12]
    try:
        request.state.request_id = rid
    except Exception:
        pass
    return rid


class AppError(Exception):
    """应用异常基类。status_code + internal_msg(日志) + user_msg(客户端)"""

    def __init__(self, status_code: int, user_msg: str, internal_msg: str = ""):
        self.status_code = status_code
        self.user_msg = user_msg
        self.internal_msg = internal_msg or user_msg


class Unauthorized(AppError):
    def __init__(self, msg: str = "未提供 token"):
        super().__init__(401, msg)


class Forbidden(AppError):
    def __init__(self, msg: str = "无权限"):
        super().__init__(403, msg)


class NotFound(AppError):
    def __init__(self, msg: str = "资源不存在"):
        super().__init__(404, msg)


class BadRequest(AppError):
    def __init__(self, msg: str = "请求参数错误"):
        super().__init__(400, msg)


class InternalError(AppError):
    def __init__(self, internal_msg: str = ""):
        super().__init__(500, "服务器内部错误", internal_msg)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """全局异常处理器：internal_msg 写日志，user_msg 返回客户端"""
    if exc.status_code >= 500:
        logger.error("内部错误: %s (request_id=%s)", exc.internal_msg, _request_id(request), exc_info=True)
    else:
        logger.warning("客户端错误 %d: %s", exc.status_code, exc.internal_msg)
    return JSONResponse(status_code=exc.status_code, content={
        "code": exc.status_code, "detail": exc.user_msg, "request_id": _request_id(request)})


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """T66-4：未走 AppError 的 HTTPException 也归入统一体"""
    if exc.status_code >= 500:
        logger.error("HTTPException %d: %s (request_id=%s)", exc.status_code, exc.detail,
                     _request_id(request), exc_info=True)
    return JSONResponse(status_code=exc.status_code, content={
        "code": exc.status_code, "detail": str(exc.detail), "request_id": _request_id(request)})


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """T66-4：422 定制——detail 人话总提示 + errors 字段级明细
    （前端取 errors[0].msg 作具体提示，如「密码至少 8 个字符」）"""
    errors = []
    for e in exc.errors():
        errors.append({
            "loc": [str(x) for x in e.get("loc", [])],
            "msg": str(e.get("msg", "")),
            "type": str(e.get("type", "")),
        })
    logger.warning("参数校验失败 422 (request_id=%s): %s", _request_id(request), errors)
    return JSONResponse(status_code=422, content={
        "code": 422, "detail": "请求参数校验失败", "request_id": _request_id(request),
        "errors": errors})


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """T66-4：兜底 500——统一体 + request_id；客户端只见人话（不泄露内部信息），
    服务端日志带完整堆栈"""
    rid = _request_id(request)
    logger.error("未处理异常 (request_id=%s): %s", rid, repr(exc), exc_info=True)
    return JSONResponse(status_code=500, content={
        "code": 500, "detail": "服务器内部错误，请稍后重试", "request_id": rid})
