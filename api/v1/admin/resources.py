"""后台管理 — 数据/系统资源：网站、文件浏览、模型配置、API Key"""

import os
import base64
import logging
from pydantic import BaseModel, Field
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from db.session import get_db
from api.v1.middleware import require_admin
from utils.data_path import root_path
from api.v1.models_file import read_models_file as _read_models_file, write_models_file as _write_models_file

logger = logging.getLogger(__name__)
router = APIRouter(tags=["admin"])  # 无 prefix：由主 router 统一加 /admin


class WebsiteCreate(BaseModel):
    name: str
    url: str
    remark: str = ""
    sort_order: int = 0


class WebsiteUpdate(BaseModel):
    name: str = None
    url: str = None
    remark: str = None
    sort_order: int = None


# ===================== 网站管理 =====================

@router.get("/websites")
async def list_websites(request: Request):
    require_admin(request)
    db = get_db()
    websites = db.get_websites()
    if not websites:
        # 数据库为空时，从 spiderlx 注册表自动导入
        try:
            from spiderlx.core.save.urls import get_urls
            get_urls()
            websites = db.get_websites()
        except ImportError:
            pass
    return websites


@router.post("/websites")
async def add_website(req: WebsiteCreate, request: Request):
    require_admin(request)
    db = get_db()
    result = db.add_website(req.name, req.url, req.remark, req.sort_order)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.put("/websites/{wid}")
async def edit_website(wid: int, req: WebsiteUpdate, request: Request):
    require_admin(request)
    db = get_db()
    ok = db.update_website(wid, req.name, req.url, req.remark, req.sort_order)
    if not ok:
        raise HTTPException(status_code=404, detail="网站不存在")
    return {"ok": True}


@router.delete("/websites/{wid}")
async def delete_website(wid: int, request: Request):
    require_admin(request)
    db = get_db()
    ok = db.delete_website(wid)
    if not ok:
        raise HTTPException(status_code=404, detail="网站不存在")
    return {"ok": True}


# ===================== 文件管理 =====================

def _is_hidden_entry(rel_dir: str, name: str) -> bool:
    """文件列表过滤：data 根级隐藏 '.' 开头条目（.yuan 记忆内部存储、
    .pt_token.txt 令牌等敏感 dotfile 不对外暴露）；子层不隐藏"""
    return not rel_dir and name.startswith(".")


@router.get("/files")
async def list_files(request: Request, path: str = ""):
    require_admin(request)
    path = (path or "").replace("\\", "/")
    target = _resolve_in_data(path)
    if not os.path.exists(target):
        return {"path": path, "items": []}
    items = []
    for name in sorted(os.listdir(target)):
        if _is_hidden_entry(path, name):
            continue
        full = os.path.join(target, name)
        # 正斜杠拼接（Windows 下 os.path.join 会产出 \ 脏路径）
        rel = f"{path}/{name}" if path else name
        is_dir = os.path.isdir(full)
        size = 0 if is_dir else os.path.getsize(full)
        items.append({"name": name, "path": rel, "is_dir": is_dir, "size_kb": round(size / 1024, 1)})
    return {"path": path, "items": items}


@router.get("/file/read")
async def read_file(request: Request, path: str = ""):
    """读取文件内容（图片返回 base64，HTML 走渲染预览，其余文本返回内容）"""
    require_admin(request)
    path = (path or "").replace("\\", "/")
    target = _resolve_in_data(path)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="文件不存在")
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
        with open(target, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode()
        return {"type": "image", "ext": ext, "data": b64}
    if ext == '.html':
        # HTML 渲染预览（iframe 走 /file-html 端点 + 沙箱）；content 供「源码」切换
        try:
            with open(target, 'r', encoding='utf-8') as f:
                text = f.read()
        except UnicodeDecodeError:
            text = ""
        return {"type": "html", "path": path, "content": text}
    if ext == '.md':
        # Markdown 渲染预览（前端 MarkdownContent）；content 供「源码」切换
        try:
            with open(target, 'r', encoding='utf-8') as f:
                text = f.read()
        except UnicodeDecodeError:
            text = ""
        return {"type": "markdown", "path": path, "content": text}
    if ext == '.csv':
        try:
            with open(target, 'r', encoding='utf-8') as f:
                text = f.read(512 * 1024)
        except UnicodeDecodeError:
            text = ""
        return {"type": "csv", "path": path, "content": text}
    if ext == '.json':
        try:
            with open(target, 'r', encoding='utf-8') as f:
                text = f.read(512 * 1024)
        except UnicodeDecodeError:
            text = ""
        return {"type": "json", "path": path, "content": text}
    if ext in ('.mp4', '.webm', '.mov', '.m4v', '.mp3', '.wav', '.m4a', '.ogg'):
        return {"type": "media", "path": path, "ext": ext}
    if ext == '.pdf':
        return {"type": "pdf", "path": path}
    if ext in ('.txt', '.py', '.js', '.tsx', '.ts', '.css', '.yml', '.yaml', '.xml', '.log'):
        try:
            with open(target, 'r', encoding='utf-8') as f:
                text = f.read()
            return {"type": "text", "content": text}
        except UnicodeDecodeError:
            return {"type": "binary", "detail": "无法解码为文本"}
    return {"type": "unsupported", "detail": f"暂不支持预览 {ext} 文件"}


@router.get("/file-media")
async def serve_file_media(request: Request, path: str = ""):
    """音视频/PDF 流式播放（FileResponse 自带 Range 支持，可拖动进度条）"""
    require_admin(request)
    path = (path or "").replace("\\", "/")
    target = _resolve_in_data(path)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="文件不存在")
    ext = os.path.splitext(path)[1].lower()
    media_types = {
        '.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime',
        '.m4v': 'video/x-m4v', '.mp3': 'audio/mpeg', '.wav': 'audio/wav',
        '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.pdf': 'application/pdf',
    }
    media_type = media_types.get(ext)
    if not media_type:
        raise HTTPException(status_code=404, detail="不支持的文件类型")
    from fastapi.responses import FileResponse
    return FileResponse(target, media_type=media_type,
                        headers={"Cache-Control": "private, max-age=600"})


_PROTECTED_DATA_ROOTS = {"chat_images", "qimg", "datasets", "analysis", "planet",
                          "logs", "aiprompt", "file", "crawl", "cases",
                          ".yuan", "user_files"}


def _is_protected_root(target: str) -> bool:
    """data/ 一级关键目录保护（系统数据目录禁止改名/删除）"""
    data_root = os.path.realpath(os.path.join(root_path(), "data"))
    return (os.path.dirname(target) == data_root
            and os.path.basename(target) in _PROTECTED_DATA_ROOTS)


def _resolve_in_data(path: str):
    """realpath 包含校验（文件管理读写共用）；越权抛 400；.yuan 记忆内部存储封禁 404"""
    p = (path or "").replace("\\", "/")
    base = os.path.realpath(os.path.join(root_path(), "data"))
    target = os.path.realpath(os.path.join(base, p))
    if not (target == base or target.startswith(base + os.sep)):
        raise HTTPException(status_code=400, detail="路径越权")
    # 记忆内部存储（data/.yuan/{uid}/）不对外暴露：列表已隐藏，此处防手构造 URL
    rel = os.path.relpath(target, base)
    if rel.split(os.sep)[0] == ".yuan":
        raise HTTPException(status_code=404, detail="文件不存在")
    return target


@router.post("/file/upload")
async def upload_file(request: Request, path: str = "", file: UploadFile = File(...)):
    """上传文件到 data/ 目录（文件名净化 + 100MB 上限）"""
    require_admin(request)
    from utils.safe import safe_filename
    try:
        name = safe_filename(file.filename or "")
    except ValueError:
        raise HTTPException(status_code=400, detail="文件名非法")
    target_dir = _resolve_in_data(path)
    if not os.path.isdir(target_dir):
        raise HTTPException(status_code=400, detail="目标目录不存在")
    dest = os.path.join(target_dir, name)
    if os.path.exists(dest):
        raise HTTPException(status_code=409, detail="同名文件已存在")
    size = 0
    with open(dest, "wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > 100 * 1024 * 1024:
                out.close()
                os.remove(dest)
                raise HTTPException(status_code=400, detail="文件超过 100MB 上限")
            out.write(chunk)
    return {"ok": True, "name": name, "size_kb": round(size / 1024, 1)}


class FileOpBody(BaseModel):
    path: str = ""
    name: str = ""  # 新建目录名 / 重命名目标名


@router.post("/file/mkdir")
async def make_dir(request: Request, body: FileOpBody):
    require_admin(request)
    from utils.safe import safe_filename
    try:
        name = safe_filename(body.name)
    except ValueError:
        raise HTTPException(status_code=400, detail="目录名非法（仅中英文/数字/下划线/点/横线）")
    target = _resolve_in_data(body.path)
    new_dir = os.path.join(target, name)
    if os.path.exists(new_dir):
        raise HTTPException(status_code=409, detail="同名目录已存在")
    os.makedirs(new_dir, exist_ok=True)
    return {"ok": True}


@router.post("/file/rename")
async def rename_file(request: Request, body: FileOpBody):
    """重命名文件/目录（同一目录内；保护 data/ 根下的关键目录不被改名）"""
    require_admin(request)
    from utils.safe import safe_filename
    try:
        name = safe_filename(body.name)
    except ValueError:
        raise HTTPException(status_code=400, detail="新名称非法")
    target = _resolve_in_data(body.path)
    if not os.path.exists(target):
        raise HTTPException(status_code=404, detail="文件不存在")
    if _is_protected_root(target):
        raise HTTPException(status_code=400, detail="不允许重命名系统数据目录")
    new_path = os.path.join(os.path.dirname(target), name)
    if os.path.exists(new_path):
        raise HTTPException(status_code=409, detail="同名项已存在")
    os.rename(target, new_path)
    return {"ok": True, "name": name}


@router.delete("/file/delete")
async def delete_file(request: Request, path: str = ""):
    """删除文件或空目录（保护 data/ 根目录项；非空目录拒绝）"""
    require_admin(request)
    target = _resolve_in_data(path)
    if not os.path.exists(target):
        raise HTTPException(status_code=404, detail="文件不存在")
    if _is_protected_root(target):
        raise HTTPException(status_code=400, detail="不允许删除系统数据目录")
    if os.path.isdir(target):
        if os.listdir(target):
            raise HTTPException(status_code=400, detail="目录非空，请先清空再删除")
        os.rmdir(target)
    else:
        os.remove(target)
    return {"ok": True}


@router.get("/file-html")
async def serve_file_html(request: Request, path: str = ""):
    """HTML 文件渲染预览（iframe 加载；S1.2 同款沙箱头防存储型 XSS）"""
    require_admin(request)
    path = (path or "").replace("\\", "/")
    target = _resolve_in_data(path)
    if not os.path.isfile(target) or not path.lower().endswith(".html"):
        raise HTTPException(status_code=404, detail="文件不存在")
    from fastapi.responses import HTMLResponse
    with open(target, "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(content=content, headers={
        "Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-cache",
    })


# ===================== 模型配置 =====================

class ModelUpsert(BaseModel):
    model_id: str
    label: str
    provider: str = "Custom"


class ModelDelete(BaseModel):
    model_id: str


@router.get("/models")
async def list_models(request: Request):
    from config.settings import MODELS, _DEFAULT_MODELS
    result = {}
    for k, v in MODELS.items():
        result[k] = {**v, "builtin": k in _DEFAULT_MODELS}
    return result


@router.post("/models")
async def add_model(req: ModelUpsert, request: Request):
    require_admin(request)
    data = _read_models_file()
    data[req.model_id] = {"label": req.label, "provider": req.provider}
    _write_models_file(data)
    from config.settings import _load_models, MODELS
    from config.settings import reload_models_registry
    reload_models_registry()
    return {"ok": True, "model_id": req.model_id}


@router.delete("/models")
async def delete_model(req: ModelDelete, request: Request):
    require_admin(request)
    # 模型淘汰可更换（2026-10-16）：被 Agent 分配引用的模型先切换再删，防分配悬空
    from config.settings import AGENT_MODEL_MAP
    used_by = [k for k, v in AGENT_MODEL_MAP.items() if v == req.model_id]
    if used_by:
        raise HTTPException(status_code=400, detail=(
            f"模型 {req.model_id} 正被使用（{'、'.join(used_by)}），"
            f"请先在「Agent 模型分配」切换到其他模型再删除"))
    data = _read_models_file()
    if req.model_id in data:
        del data[req.model_id]
        _write_models_file(data)
    from config.settings import _load_models, MODELS
    from config.settings import reload_models_registry
    reload_models_registry()
    return {"ok": True}


# ===================== Agent 模型分配（模型淘汰可更换） =====================

# 分配键白名单（settings._DEFAULT_AGENT_MODEL_MAP 的全部键）
_AGENT_MODEL_KEYS = ("orchestrator", "collection", "analysis", "automation",
                     "audit", "memory_fold", "planet_article")


class AgentModelsUpdate(BaseModel):
    agent_models: dict


@router.get("/agent-models")
async def get_agent_models(request: Request):
    """Agent 模型分配表（当前生效值，含默认）"""
    require_admin(request)
    from config.settings import AGENT_MODEL_MAP
    return {"agent_models": dict(AGENT_MODEL_MAP)}


# ===================== 分析技能包计费（0037，2026-11-19 盈利第一批；订阅档 0039） =====================


class SubscriptionTierIn(BaseModel):
    key: str = ""
    name: str = ""
    price: float = 0
    included_calls: int = 0
    duration_days: int = 30


class BillingUpdate(BaseModel):
    enabled: bool = True
    free_quota: int = 2
    price: float = 9.9
    subscriptions: list = None  # 0039：订阅档位清单（None=不动）


def _validate_subscriptions(subs) -> list:
    """档位清单校验（fail-closed：任何一档不合法整单拒绝）"""
    if not isinstance(subs, list) or not subs:
        raise HTTPException(status_code=400, detail="订阅档位不能为空")
    if len(subs) > 10:
        raise HTTPException(status_code=400, detail="订阅档位最多 10 档")
    keys, tiers = set(), []
    for t in subs:
        if not isinstance(t, dict) or not str(t.get("key", "")).strip():
            raise HTTPException(status_code=400, detail="档位 key 必填")
        key = str(t["key"]).strip()[:32]
        if key in keys:
            raise HTTPException(status_code=400, detail=f"档位 key 重复：{key}")
        keys.add(key)
        price = float(t.get("price", 0))
        calls = int(t.get("included_calls", 0))
        days = int(t.get("duration_days", 30))
        if price <= 0 or price > 100000:
            raise HTTPException(status_code=400, detail=f"档位 {key} 价格须在 0-100000 之间")
        if calls <= 0 or calls > 100000:
            raise HTTPException(status_code=400, detail=f"档位 {key} 包含次数须在 1-100000 之间")
        if days <= 0 or days > 3650:
            raise HTTPException(status_code=400, detail=f"档位 {key} 时长须在 1-3650 天之间")
        tiers.append({"key": key, "name": str(t.get("name", key))[:64],
                      "price": round(price, 2), "included_calls": calls,
                      "duration_days": days})
    return tiers


@router.get("/billing")
async def get_billing(request: Request):
    """分析技能包计费配置（当前生效值）"""
    require_admin(request)
    from config.settings import SCRIPT_BILLING
    return {"billing": dict(SCRIPT_BILLING)}


@router.put("/billing")
async def update_billing(req: BillingUpdate, request: Request):
    """更新计费配置：写 models.json _billing + 热更新（无需重启）"""
    require_admin(request)
    if req.free_quota < 0 or req.free_quota > 1000:
        raise HTTPException(status_code=400, detail="免费次数须在 0-1000 之间")
    if req.price < 0 or req.price > 10000:
        raise HTTPException(status_code=400, detail="单价须在 0-10000 之间")
    data = _read_models_file()
    billing = {"enabled": bool(req.enabled),
               "free_quota": int(req.free_quota),
               "price": round(float(req.price), 2)}
    if req.subscriptions is not None:
        billing["subscriptions"] = _validate_subscriptions(req.subscriptions)
    elif isinstance(data.get("_billing", {}).get("subscriptions"), list):
        billing["subscriptions"] = data["_billing"]["subscriptions"]
    data["_billing"] = billing
    _write_models_file(data)
    from config.settings import reload_script_billing
    reload_script_billing()
    return {"ok": True}


@router.put("/agent-models")
async def update_agent_models(req: AgentModelsUpdate, request: Request):
    """更新 Agent 模型分配：写 models.json _agent_models + 热更新（无需重启）"""
    require_admin(request)
    from config.settings import MODELS, reload_agent_models
    incoming = req.agent_models or {}
    for k, v in incoming.items():
        if k not in _AGENT_MODEL_KEYS:
            raise HTTPException(status_code=400, detail=f"未知分配项: {k}")
        if not isinstance(v, str) or not v or v not in MODELS:
            raise HTTPException(status_code=400, detail=f"模型不存在或未配置: {v}")
    data = _read_models_file()
    merged = dict(data.get("_agent_models") or {})
    merged.update(incoming)
    data["_agent_models"] = merged
    _write_models_file(data)
    reload_agent_models()
    return {"ok": True}


# ===================== 模型自动检查更新（确认后自动添加和更换） =====================

def _audit_upgrade(entries: list) -> None:
    """升级变更审计日志（data/logs/model_upgrade.log，一行一条 JSON）"""
    import json as _j
    from datetime import datetime as _dt
    try:
        log_dir = os.path.join(root_path(), "data", "logs")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "model_upgrade.log"), "a", encoding="utf-8") as f:
            f.write(_j.dumps({"time": _dt.now().isoformat(timespec="seconds"),
                              "upgrades": entries}, ensure_ascii=False) + "\n")
    except OSError:
        pass


@router.get("/models/upgrade-plan")
async def model_upgrade_plan(request: Request):
    """自动检查更新：在用模型/语音配置 vs 升级知识表 → 待升级清单 + 可添加新模型"""
    require_admin(request)
    from config.settings import AGENT_MODEL_MAP, VOICE_CONFIG
    from yuanai_core.pure.model_upgrades import (
        plan_model_upgrades, plan_new_models, plan_voice_upgrades)
    data = _read_models_file()
    effective = dict(AGENT_MODEL_MAP)
    effective.update(data.get("_agent_models") or {})
    return {
        "model_upgrades": plan_model_upgrades(effective),
        "voice_upgrades": plan_voice_upgrades(dict(VOICE_CONFIG)),
        "available": plan_new_models(data),
    }


@router.post("/models/upgrade")
async def model_upgrade_apply(request: Request):
    """确认后自动更换：加新模型 + 切分配 + 移旧模型 + 语音配置切换，热更新 + 审计"""
    require_admin(request)
    from config.settings import AGENT_MODEL_MAP, reload_agent_models, reload_voice_config
    from yuanai_core.pure.model_upgrades import (
        plan_model_upgrades, plan_voice_upgrades, provider_of)
    data = _read_models_file()
    agent_models = dict(data.get("_agent_models") or {})
    effective = dict(AGENT_MODEL_MAP)
    effective.update(agent_models)

    applied = []
    for p in plan_model_upgrades(effective):
        old, new, label = p["old"], p["new"], p["label"]
        if new not in data:
            data[new] = {"label": label, "provider": provider_of(new)}
        for k in p["used_by"]:
            agent_models[k] = new          # 显式固化新分配（防默认表回退）
        if old in data:
            del data[old]                  # 旧模型登记移除
        applied.append(p)

    voice_applied = []
    for p in plan_voice_upgrades(dict(data.get("_voice_config") or {})):
        vc = dict(data.get("_voice_config") or {})
        vc[p["key"]] = p["new"]
        data["_voice_config"] = vc
        voice_applied.append(p)

    if agent_models:
        data["_agent_models"] = agent_models
    _write_models_file(data)
    reload_agent_models()
    reload_voice_config()
    from config.settings import _load_models, MODELS
    from config.settings import reload_models_registry
    reload_models_registry()
    _audit_upgrade(applied + voice_applied)
    return {"ok": True, "model_upgrades": applied, "voice_upgrades": voice_applied}


# ===================== 后台设定中心（查看与编辑，2026-10-17） =====================

# 可编辑键声明：类型 / 范围 / 选择（GET 返回给前端渲染控件）
_SYSTEM_CONFIG_SCHEMA = {
    "memory_enabled": {"type": "bool"},
    "memory_working_window": {"type": "int", "min": 1, "max": 500},
    "memory_trigger_chars": {"type": "int", "min": 500, "max": 100000},
    "memory_fold_min_messages": {"type": "int", "min": 1, "max": 100},
    "memory_fold_min_chars": {"type": "int", "min": 100, "max": 100000},
    "memory_fold_input_max_chars": {"type": "int", "min": 500, "max": 200000},
    "memory_max_items": {"type": "int", "min": 1, "max": 1000},
    "memory_max_chars": {"type": "int", "min": 100, "max": 20000},
    "memory_fold_timeout_s": {"type": "int", "min": 10, "max": 600},
    "memory_fold_daily_max": {"type": "int", "min": 0, "max": 500},
    "memory_organize_delete_daily_max": {"type": "int", "min": 0, "max": 50},
    "reasoning_effort": {"type": "str", "choices": ["low", "medium", "high"]},
    "register_open": {"type": "bool"},
    "daily_message_quota": {"type": "int", "min": 0, "max": 10000},
    "voice_enabled": {"type": "bool"},
    "cost_profit_multiplier": {"type": "float", "min": 0.1, "max": 100},
    "arrears_limit": {"type": "float", "min": 0, "max": 100000},
    "model_pricing": {"type": "json"},
    "chat_system_prompt": {"type": "text", "max": 20000},
    "self_report_template": {"type": "text", "max": 2000},
    "capability_note": {"type": "text", "max": 5000},
}


class SystemConfigUpdate(BaseModel):
    system_config: dict


# ===================== 邮箱验证码 SMTP 配置（R1' 后台热配置，2026-11-05） =====================
# 用户拍板「不用手动配服务器」：管理员在后台设置页粘贴邮箱+授权码即生效
# （models.json `_smtp`，password 与 _apikeys 同套透明加密；env 优先于后台配置）。

class SmtpConfigBody(BaseModel):
    host: str = Field("", max_length=100)
    port: int = Field(465, ge=1, le=65535)
    user: str = Field("", max_length=190)
    password: str = Field("", max_length=200)   # 留空 = 保持原密码不变
    from_addr: str = Field("", max_length=190)
    use_ssl: bool = True


def _smtp_status() -> dict:
    """当前生效配置（密码脱敏）+ 加密状态（明文落盘风险明示给 UI）"""
    from config.settings import get_smtp_config
    cfg = get_smtp_config()
    has_pw = bool(cfg["password"])
    return {
        "configured": bool(cfg["host"] and cfg["user"] and has_pw),
        "host": cfg["host"],
        "port": cfg["port"],
        "user": cfg["user"],
        "has_password": has_pw,
        "password_masked": (cfg["password"][:4] + "****" + cfg["password"][-4:])
                           if has_pw and len(cfg["password"]) > 8 else "****",
        "from_addr": cfg["from_addr"],
        "use_ssl": cfg["use_ssl"],
        # 安全状态：ENCRYPTION_PASSWORD 未配置时授权码明文落盘（与 _apikeys 同口径告警）
        "encryption_enabled": bool(os.getenv("ENCRYPTION_PASSWORD", "")),
        # env 覆盖时后台表单只读提示（选择链 env 优先）
        "env_override": bool(os.getenv("SMTP_HOST", "")),
    }


@router.get("/smtp-config")
async def get_smtp_config_endpoint(request: Request):
    """邮箱验证码配置读（管理员）——密码永不回传，只回脱敏态"""
    require_admin(request)
    return _smtp_status()


@router.put("/smtp-config")
async def put_smtp_config(body: SmtpConfigBody, request: Request):
    """邮箱验证码配置写（管理员）：写 models.json `_smtp`，热生效无需重启。
    密码留空 = 保持原密码；保存前提 = host/user/密码（新旧皆可）齐全。"""
    require_admin(request)
    host = body.host.strip()
    user = body.user.strip()
    if not host or not user:
        raise HTTPException(status_code=400, detail="发信服务器与邮箱账号不能为空")
    data = _read_models_file()
    old = data.get("_smtp") or {}
    old_pw = old.get("password", "") if isinstance(old, dict) else ""
    if not body.password.strip() and not old_pw:
        raise HTTPException(status_code=400, detail="请填写授权码（163/QQ 邮箱的 SMTP 授权码，非登录密码）")
    data["_smtp"] = {
        "host": host,
        "port": body.port,
        "user": user,
        "password": body.password.strip() or old_pw,
        "from_addr": body.from_addr.strip(),
        "use_ssl": body.use_ssl,
    }
    _write_models_file(data)
    logger.info("SMTP 配置已更新（后台热配置）: host=%s user=%s", host, user)
    return {"ok": True, "status": _smtp_status()}


@router.post("/smtp-config/test")
async def test_smtp_config(req: dict, request: Request):
    """发送测试邮件（管理员）：验证配置连通性。60s 冷却防误触连发。"""
    require_admin(request)
    to = str((req or {}).get("email", "")).strip()
    if not to or "@" not in to:
        raise HTTPException(status_code=422, detail="请填写测试收件邮箱")
    # 冷却护栏：测试发送 60s 一次（Redis 不可用降级放行）
    uid = getattr(request.state, "user_id", 0)
    try:
        from db.redis_client import get_redis
        rds = get_redis()
        cd_key = f"smtptest:{uid}"
        if rds.get(cd_key):
            remaining = max(0, int(rds.ttl(cd_key) or 1))
            raise HTTPException(status_code=429, detail=f"测试发送过于频繁，请 {remaining} 秒后再试")
        rds.set(cd_key, 1, ex=60)
    except HTTPException:
        raise
    except Exception:
        pass
    from api.v1.auth.email_code import smtp_configured, send_test_email
    if not smtp_configured():
        raise HTTPException(status_code=503, detail="SMTP 尚未配置（先在下方保存邮箱与授权码）")
    import asyncio
    try:
        await asyncio.to_thread(send_test_email, to)
    except Exception as e:
        logger.error("SMTP 测试发送失败: to=%s err=%s", to, e)
        raise HTTPException(status_code=502, detail=f"测试邮件发送失败：{str(e)[:120]}（请核对授权码/SSL 端口）")
    logger.info("SMTP 测试邮件已发送: to=%s", to)
    return {"ok": True, "message": f"测试邮件已发送至 {to}，请查收（可能在垃圾箱）"}


@router.get("/system-config")
async def get_system_config(request: Request):
    """设定中心读：可编辑项（合并默认 + env_override 标记）+ 运行实况（只读）"""
    require_admin(request)
    from config.settings import (
        SYSTEM_CONFIG, _DEFAULT_SYSTEM_CONFIG, env_overrides_system_config,
        AGENT_MODEL_MAP, VOICE_CONFIG, CHAT_SYSTEM_PROMPT, MODEL_PRICING,
    )
    editable = {}
    for key in _SYSTEM_CONFIG_SCHEMA:
        editable[key] = {
            "value": SYSTEM_CONFIG.get(key, _DEFAULT_SYSTEM_CONFIG.get(key)),
            "env_override": env_overrides_system_config(key),
        }
    try:
        from yuanai_core.tools import all_tools, _tool_category_map
        tool_count = len(all_tools)
        categories = {c: sum(1 for v in _tool_category_map.values() if v == c)
                      for c in set(_tool_category_map.values())}
    except Exception:
        tool_count, categories = 0, {}
    return {
        "editable": editable,
        "schema": _SYSTEM_CONFIG_SCHEMA,
        "effective": {
            "agent_models": dict(AGENT_MODEL_MAP),
            "voice_config": dict(VOICE_CONFIG),
            "chat_system_prompt": CHAT_SYSTEM_PROMPT or "（内置默认提示词）",
            "model_pricing": MODEL_PRICING,
            "tool_count": tool_count,
            "tool_categories": categories,
        },
    }


@router.put("/system-config")
async def update_system_config(req: SystemConfigUpdate, request: Request):
    """设定中心写：白名单 + 类型/范围校验 → 写 models.json `_system_config` → 热更新"""
    require_admin(request)
    incoming = req.system_config or {}
    for key, val in incoming.items():
        schema = _SYSTEM_CONFIG_SCHEMA.get(key)
        if not schema:
            raise HTTPException(status_code=400, detail=f"未知设定项: {key}")
        t = schema["type"]
        if t == "bool" and not isinstance(val, bool):
            raise HTTPException(status_code=400, detail=f"{key} 需为布尔值")
        if t == "int":
            if not isinstance(val, int) or isinstance(val, bool):
                raise HTTPException(status_code=400, detail=f"{key} 需为整数")
            if "min" in schema and val < schema["min"]:
                raise HTTPException(status_code=400, detail=f"{key} 不能小于 {schema['min']}")
            if "max" in schema and val > schema["max"]:
                raise HTTPException(status_code=400, detail=f"{key} 不能大于 {schema['max']}")
        if t == "str" and "choices" in schema and val not in schema["choices"]:
            raise HTTPException(status_code=400, detail=f"{key} 仅支持: {schema['choices']}")
        if t == "float":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise HTTPException(status_code=400, detail=f"{key} 需为数字")
            if "min" in schema and val < schema["min"]:
                raise HTTPException(status_code=400, detail=f"{key} 不能小于 {schema['min']}")
            if "max" in schema and val > schema["max"]:
                raise HTTPException(status_code=400, detail=f"{key} 不能大于 {schema['max']}")
        if t in ("str", "text") and not isinstance(val, str):
            raise HTTPException(status_code=400, detail=f"{key} 需为字符串")
        if t == "json" and not isinstance(val, dict):
            raise HTTPException(status_code=400, detail=f"{key} 需为 JSON 对象")
        if t == "text" and "max" in schema and len(val) > schema["max"]:
            raise HTTPException(status_code=400, detail=f"{key} 超过长度上限 {schema['max']}")
    data = _read_models_file()
    merged = dict(data.get("_system_config") or {})
    merged.update(incoming)
    data["_system_config"] = merged
    _write_models_file(data)
    from config.settings import reload_system_config
    reload_system_config()
    return {"ok": True}


# ===================== 语音配置（合成模型/音色/资源，易淘汰项可换） =====================

_VOICE_CONFIG_KEYS = ("tts_model", "tts_voice", "tts_voice_bot", "asr_resource", "tts_resource")


class VoiceConfigUpdate(BaseModel):
    voice_config: dict


@router.get("/voice-config")
async def get_voice_config(request: Request):
    """语音配置表（当前生效值，含默认）"""
    require_admin(request)
    from config.settings import VOICE_CONFIG
    return {"voice_config": dict(VOICE_CONFIG)}


@router.put("/voice-config")
async def update_voice_config(req: VoiceConfigUpdate, request: Request):
    """更新语音配置：写 models.json _voice_config + 热更新（无需重启）"""
    require_admin(request)
    incoming = req.voice_config or {}
    for k, v in incoming.items():
        if k not in _VOICE_CONFIG_KEYS:
            raise HTTPException(status_code=400, detail=f"未知语音配置项: {k}")
        if not isinstance(v, str) or not v or len(v) > 200:
            raise HTTPException(status_code=400, detail=f"配置值非法: {k}")
    data = _read_models_file()
    merged = dict(data.get("_voice_config") or {})
    merged.update(incoming)
    data["_voice_config"] = merged
    _write_models_file(data)
    from config.settings import reload_voice_config
    reload_voice_config()
    return {"ok": True}


# ===================== API Key =====================

class ApiKeyUpsert(BaseModel):
    provider: str
    key: str


@router.get("/apikeys")
async def list_apikeys(request: Request):
    require_admin(request)
    # 2026-10-21 清洁5：原样返回明文 key 的泄露面收口为脱敏（与 /auth/apikeys 同款）
    from api.v1.models_file import masked_apikeys
    return {"keys": masked_apikeys()}


@router.post("/apikeys")
async def save_apikey(req: ApiKeyUpsert, request: Request):
    require_admin(request)
    from api.v1.models_file import upsert_apikey
    upsert_apikey(req.provider, req.key)
    return {"ok": True}


@router.delete("/apikeys")
async def delete_apikey(req: ApiKeyUpsert, request: Request):
    require_admin(request)
    from api.v1.models_file import remove_apikey
    remove_apikey(req.provider)
    return {"ok": True}
