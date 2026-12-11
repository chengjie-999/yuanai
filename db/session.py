import logging
from urllib.parse import quote_plus
from sqlalchemy import create_engine, Column, Integer, BigInteger, Text, TIMESTAMP, String, text, UniqueConstraint, Computed, Numeric, Boolean, or_
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.sql import func
import os
import json
import uuid
from datetime import datetime, timedelta
from utils.data_path import root_path
from config.settings import DEFAULT_MODEL

logger = logging.getLogger(__name__)

# ---------------------- SQLAlchemy 基础配置 ----------------------
Base = declarative_base()


# ---------------------- 数据库模型定义（对应原表结构） ----------------------
class ChatSession(Base):
    """会话表"""
    __tablename__ = 'chat_session'
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), unique=True, nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String(200), default='新对话')
    model = Column(String(50), default='doubao-seed-2-0-pro-260628')
    is_main = Column(Integer, default=0)  # 1 = 豆包式置顶主对话（每用户一条）
    # 多智能体窗口 P0（2026-11-13，迁移 0031）：chat=对话窗口（小元）/ claude /
    # automation=执行窗口。执行窗口消息不进记忆折叠、不可分享、AI 自动标题不适用
    agent_kind = Column(String(20), default="chat", server_default="chat")
    # 主对话唯一性（迁移 0018）：is_main=1 时等于 user_id，否则 NULL——唯一索引在
    # NULL 上不冲突，相当于 MySQL 版的部分唯一索引（MySQL 不支持 WHERE 过滤索引）
    main_uid = Column(BigInteger, Computed("CASE WHEN is_main = 1 THEN user_id END", persisted=True))
    # T56 项目工作台（2026-12-09，迁移 0044）：会话按项目归属（可空=无项目，
    # 旧数据与「全部项目」视图）；CC 窗口按此过滤会话、切换项目=切换对话集合
    project_id = Column(Integer, nullable=True, index=True)
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    deleted_at = Column(TIMESTAMP, nullable=True)  # 回收站软删除（2026-10-30，迁移 0024）


class Project(Base):
    """项目工作台（T56，2026-12-09，迁移 0044）：云端项目注册表。

    项目=统一工作台根目录下的一个文件夹（业界口径：VS Code/Cursor 的
    workspace=打开的文件夹，CC 的项目边界=启动目录）。云端只存相对信息
    （name/description/status），绝对路径由本机「统一工作台根目录」组合——
    多设备同项目名一致，首版接受路径漂移。
    status=active/archived（软归档，不物理删除）。"""
    __tablename__ = 'projects'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    name = Column(String(64), nullable=False)
    # 项目简介：AI 按项目内容生成/维护，注入云端对话（「智能体根据工作台
    # 获取完整项目信息」的云端层；本机层=项目级 CLAUDE.md，CC 原生自动加载）
    description = Column(Text, nullable=False, default='')
    status = Column(String(16), nullable=False, server_default='active')
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    # 同用户项目名唯一（跨用户可重名；唯一索引兜底并发同建）
    __table_args__ = (UniqueConstraint('user_id', 'name', name='uq_projects_user_name'),)


class AIChat(Base):
    """AI 聊天记录表模型（信封四列：多智能体群聊身份协议，迁移 0014）"""
    __tablename__ = 'ai_chat'
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    # MEDIUMTEXT（迁移 0026 已 ALTER；模型同口径，防 create_all 新建库回退 TEXT 64KB）
    content = Column(Text().with_variant(MEDIUMTEXT, 'mysql'), nullable=False)
    images = Column(Text, nullable=True)
    sender = Column(String(32), default='')          # 说话人：user/orchestrator/analysis/...
    recipient = Column(String(32), default='')       # '' = 广播；否则定向
    turn = Column(Integer, default=0)                # 1-based 轮次
    type = Column(String(16), default='chat')        # chat/tool_call/tool_result/summary/note
    aigc = Column(Integer, default=0)                 # C5：AI 生成标识（1=AI 生成，迁移 0021）
    # #30 消息 id（2026-11-14，迁移 0032）：按 id 定位/幂等保存/同步 diff；
    # 可空——旧数据与旧客户端（不带 id 的保存）走全量替换兼容路径
    msg_id = Column(String(36), nullable=True, index=False)
    create_time = Column(TIMESTAMP, server_default=func.now())


class AIChatArchive(Base):
    """消息冷表（T62 阶段 0，2026-12-10，迁移 0046）：N 月无活动会话整会话
    归档至此（scripts/archive_messages.py）。id=原 ai_chat.id（主键天然防
    重复归档）；get_chats 读路径热冷合并，网页回看无感。"""
    __tablename__ = 'ai_chat_archive'
    id = Column(Integer, primary_key=True, autoincrement=False)
    session_id = Column(String(36), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    # MEDIUMTEXT：与热表 0026 口径一致（TEXT 64KB 会击穿 >64KB 归档消息）
    content = Column(Text().with_variant(MEDIUMTEXT, 'mysql'), nullable=False)
    images = Column(Text, nullable=True)
    sender = Column(String(32), default='')
    recipient = Column(String(32), default='')
    turn = Column(Integer, default=0)
    type = Column(String(16), default='chat')
    aigc = Column(Integer, default=0)
    msg_id = Column(String(36), nullable=True)
    create_time = Column(TIMESTAMP, server_default=func.now())
    archived_at = Column(TIMESTAMP, server_default=func.now(), index=True)


class AIChatFeedback(Base):
    """AI 消息反馈表（消息无 id，以数组下标定位，会话内唯一；liked/disliked 三态互斥）"""
    __tablename__ = 'ai_chat_feedback'
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), nullable=False, index=True)
    message_index = Column(Integer, nullable=False)
    message_id = Column(String(36), nullable=True)  # #30（迁移 0033）：按消息 id 定位
    liked = Column(Integer, default=0)       # 0=未赞 1=已赞
    disliked = Column(Integer, default=0)    # 0=未踩 1=已踩（与 liked 不可同时为 1）
    user_id = Column(Integer, nullable=True, index=True)
    create_time = Column(TIMESTAMP, server_default=func.now())
    __table_args__ = (UniqueConstraint('session_id', 'message_index', name='uq_feedback_session_index'),)


class TokenUsage(Base):
    """Token 用量统计（支付与金融分析账本；lc.py 回调批量落库）"""
    __tablename__ = 'token_usage'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, index=True)
    model = Column(String(64), default='')
    purpose = Column(String(32), default='chat')
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    cache_hit_tokens = Column(Integer, default=0)  # 前缀缓存命中 token（迁移 0019）
    source = Column(String(16), default='cloud')
    multiplier = Column(Numeric(5, 2), nullable=True)  # 盈利系数快照（2026-10-30，迁移 0025）
    create_time = Column(TIMESTAMP, server_default=func.now())


class AIReport(Base):
    """C7 举报/申诉工单（2026-10-29，生成式AI办法第 15 条投诉举报机制）

    source=user（用户举报/申诉）/ auto（C6 输出侧审核自动建单）/ auto_mod（T54 AI 自动审核）
    kind=message（消息举报）/ appeal（账号冻结申诉，无消息定位，session/message 可空）
    """
    __tablename__ = 'ai_chat_reports'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(36), nullable=True, index=True)
    message_index = Column(Integer, nullable=True)
    reason = Column(String(500), nullable=False, server_default='')
    content_preview = Column(Text, nullable=False)
    source = Column(String(16), nullable=False, server_default='user')    # user/auto
    kind = Column(String(16), nullable=False, server_default='message')   # message/appeal
    status = Column(String(16), nullable=False, server_default='pending')
    handler_note = Column(String(500), nullable=False, server_default='')
    created_at = Column(TIMESTAMP, server_default=func.now())
    handled_at = Column(TIMESTAMP, nullable=True)
    # T54 内容安全（2026-12-09，迁移 0043）：AI 自动审核扩展——
    # message_id=定位消息；level=1低/2中/3高/4极高（0=用户举报无分级）；
    # hits=命中词；auto_freeze_days=该单触发的自动冻结天数（0=未冻结）
    message_id = Column(String(36), nullable=True)
    level = Column(Integer, nullable=False, server_default='0')
    hits = Column(String(300), nullable=False, server_default='')
    auto_freeze_days = Column(Integer, nullable=False, server_default='0')


class PaymentRecord(Base):
    """收款记录（2026-10-30：逐笔记账，线下收款管理员登记；累计收款 = 各笔之和。
    MVP（2026-11-06）：status=confirmed 已到账 / pending 用户下单待确认 /
    rejected 驳回；仅 confirmed 计入收款总额（迁移 0029））"""
    __tablename__ = 'payment_records'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    amount = Column(Numeric(10, 2), nullable=False)
    note = Column(String(200), nullable=False, server_default='')
    status = Column(String(16), nullable=False, server_default='confirmed')
    created_at = Column(TIMESTAMP, server_default=func.now())


class SessionMemoryState(Base):
    """会话记忆折叠游标：folded_count = 已折叠进长期记忆的前缀消息条数

    ai_chat 每次 save 全量重建（id 每轮全变），故游标必须是独立持久化的
    前缀计数；编辑重发使消息数组变短时由调用方回夹（clamp）。
    """
    __tablename__ = 'session_memory_state'
    session_id = Column(String(36), primary_key=True)
    user_id = Column(Integer, nullable=True, index=True)
    folded_count = Column(Integer, default=0, nullable=False)
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class TaskImage(Base):
    """任务图片记录表"""
    __tablename__ = 'task_image'
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), nullable=False, index=True)
    task_name = Column(Text, nullable=False)
    task_url = Column(Text, nullable=False)
    image_dir = Column(Text, nullable=False)
    image_count = Column(Integer, default=0)
    meta = Column(Text)
    create_time = Column(TIMESTAMP, server_default=func.now())


class VisitLog(Base):
    """网站访问日志（前端埋点上报，后台仪表盘统计 PV/UV）"""
    __tablename__ = 'visit_log'
    id = Column(Integer, primary_key=True, autoincrement=True)
    path = Column(String(200), nullable=False, default='/')
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    user_id = Column(Integer, nullable=True, index=True)  # 登录用户行为分析（游客=0）
    create_time = Column(TIMESTAMP, server_default=func.now())


class AnalysisHistory(Base):
    """分析大屏结果历史（Redis 1h TTL 过期后从此恢复，数据不再蒸发）"""
    __tablename__ = 'analysis_history'
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), nullable=False, index=True)
    dataset_id = Column(Integer, nullable=True)
    script_name = Column(String(64), nullable=False, server_default="")
    result_json = Column(Text, nullable=False)
    create_time = Column(TIMESTAMP, server_default=func.now())


class LoginAttempt(Base):
    """登录审计（0036，2026-11-19）：每次登录尝试落一行——谁/什么 IP/何时/
    什么结果打哪个账号。此前失败计数只有数据库计数、日志只在服务器文件，
    后台对「账号为什么被锁」零可见性；此表支撑后台登录监控与冻结排查。"""
    __tablename__ = 'login_attempts'
    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), nullable=False, index=True)
    ip = Column(String(64), nullable=False, server_default="")
    ua = Column(String(200), nullable=False, server_default="")
    result = Column(String(20), nullable=False, server_default="")   # success/fail/locked/frozen
    reason = Column(String(300), nullable=False, server_default="")
    create_time = Column(TIMESTAMP, server_default=func.now(), index=True)


class ScriptCall(Base):
    """脚本调用计费（0037，2026-11-19「分析技能包付费档」）：
    每次脚本执行落一行（免费额度内 price=0；付费=按次售价）。
    billed 口径并入 query_user_cost——欠费阈值自动涵盖脚本消费。"""
    __tablename__ = 'script_calls'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    script_name = Column(String(64), nullable=False, server_default="")
    price = Column(Numeric(8, 2), nullable=False, server_default=text("0"))
    create_time = Column(TIMESTAMP, server_default=func.now())


class AgentCall(Base):
    """智能体通话记录（0042，2026-11-30，T30 星型通话制 P0-1；方案
    plans/agent-relations-2026-11.md §5.2）：统筹↔本地 agent 每次委派一行。
    主对话只展示进度/时长/摘要（通话卡），完整执行日志留在该 agent 会话——
    本表是通话卡与 Agent View 的数据源，不是执行日志的落点。
    状态机：queued（预留）→ working → done/failed/cancelled。"""
    __tablename__ = 'agent_calls'
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(32), nullable=False, index=True, server_default="")
    user_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(36), nullable=False, index=True, server_default="")
    request_id = Column(String(36), nullable=False, index=True, server_default="")
    from_agent = Column(String(32), nullable=False, server_default="orchestrator")
    to_agent = Column(String(32), nullable=False, index=True, server_default="")
    goal = Column(String(500), nullable=False, server_default="")   # 通话卡标题
    envelope_json = Column(Text, nullable=True)       # 完整信封（参数/优先级，P0-1 存参数）
    status = Column(String(16), nullable=False, index=True, server_default="queued")
    summary = Column(Text, nullable=True)             # 回传摘要（≤2k，P0-4 摘要制）
    artifacts_json = Column(Text, nullable=True)      # 产物引用 JSON（P0-4）
    error = Column(String(500), nullable=False, server_default="")
    phase = Column(String(32), nullable=False, server_default="")   # P0-2 阶段名
    progress = Column(Integer, nullable=False, server_default=text("0"))  # P0-2 进度 %
    duration_seconds = Column(Integer, nullable=True)  # 通话时长（终态回写）
    created_at = Column(TIMESTAMP, nullable=True)      # beijing_now 显式写入
    started_at = Column(TIMESTAMP, nullable=True)
    finished_at = Column(TIMESTAMP, nullable=True)


class CandidateNote(Base):
    """对话沉淀候选笔记（0038，T6-P1，2026-11-20；设计
    plans/planet-candidates-2026-11.md）。AI 写回提案制：AI 生成的候选
    独立存储（pending），人确认晋升星球笔记（accepted）/拒绝（rejected，
    保留可反悔）/过期归档（archived，只归档不删除）。"""
    __tablename__ = 'candidate_notes'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(36), nullable=False, index=True, server_default="")
    title = Column(String(200), nullable=False, server_default="")
    summary = Column(Text, nullable=False)
    source_refs = Column(Text, nullable=False)   # JSON 来源引用（TEXT 无 server_default，1101）
    suggest_planet = Column(String(100), nullable=False, server_default="")
    suggest_map = Column(String(100), nullable=False, server_default="")
    status = Column(String(16), nullable=False, index=True, server_default="pending")
    accepted_planet_id = Column(Integer, nullable=True)
    accepted_note_id = Column(Integer, nullable=True)
    create_time = Column(TIMESTAMP, server_default=func.now())


class UserSubscription(Base):
    """用户订阅（0039，2026-11-21「订阅档」；方案 plans/monetization-2026-11.md
    第二步：订阅 + 用量混合）——active 且未过期时脚本调用优先消耗订阅额度；
    续费/换档 = expire_time 顺延 + included_calls 累加；过期回落按次扣费。"""
    __tablename__ = 'user_subscriptions'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    plan_key = Column(String(32), nullable=False, server_default="")
    plan_name = Column(String(64), nullable=False, server_default="")
    price_paid = Column(Numeric(8, 2), nullable=False, server_default=text("0"))
    included_calls = Column(Integer, nullable=False, server_default=text("0"))
    calls_used = Column(Integer, nullable=False, server_default=text("0"))
    start_time = Column(TIMESTAMP, server_default=func.now())
    expire_time = Column(TIMESTAMP, nullable=True, index=True)
    status = Column(String(16), nullable=False, server_default="active")


class SubscriptionPurchase(Base):
    """订阅购买账单（0039）：订阅费进 billed 口径（余额=收款−billed，
    不记账订阅费就扣不动余额）——query_user_cost 并入此表。"""
    __tablename__ = 'subscription_purchases'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    plan_key = Column(String(32), nullable=False, server_default="")
    plan_name = Column(String(64), nullable=False, server_default="")
    price = Column(Numeric(8, 2), nullable=False, server_default=text("0"))
    create_time = Column(TIMESTAMP, server_default=func.now())


class User(Base):
    """用户表"""
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    # R1' 邮箱验证码登录（2026-11-05）：邮箱=登录凭据（唯一可空，迁移 0027）
    email = Column(String(190), unique=True, nullable=True, index=True)
    # 头像（2026-11-06，迁移 0028）：公开 URL 相对路径；空 = 前端默认首字圆
    avatar = Column(String(255), nullable=False, server_default="")
    password_hash = Column(String(200), nullable=False)
    display_name = Column(String(50), default='')
    role = Column(String(20), default='user')
    memory = Column(Text, default='')
    theme = Column(String(10), default='')
    frozen_until = Column(TIMESTAMP, nullable=True)
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(TIMESTAMP, nullable=True)
    # 0036（2026-11-19）：失败计数窗口化锚点——15 分钟窗口外的旧失败重新起算，
    # 根治「累计 5 次即锁」（注释写连续、实现是累计，几天前的失误永久攒着）
    failed_login_at = Column(TIMESTAMP, nullable=True)
    token_version = Column(Integer, default=0, nullable=False)  # S3.4：令牌吊销计数（+1 全量失效）
    freeze_reason = Column(String(500), default='')   # C7：冻结原因（登录时展示，迁移 0021）
    agreed_at = Column(TIMESTAMP, nullable=True)      # C11：协议接受时间（登录勾选留痕，迁移 0021）
    # 多端同步 P1（2026-11-09，迁移 0030）：用户跨端偏好 JSON（娱乐模式/三态/
    # 自动朗读/小窗定向/@粘性定向）；白名单校验在 /auth/prefs 端点。
    # MySQL TEXT 不能带 server_default（1101）——Python 侧 default=''，读取兜底空串
    prefs = Column(Text, default='')
    # 用户自持自定义模型（2026-11-15，迁移 0034）：JSON 列表
    # [{name, base_url, key_encrypted, overseas}]——key 经 ENCRYPTION_PASSWORD
    # 加密（models.json _apikeys 同款）；overseas=用户显式确认数据出境
    custom_models = Column(Text, default='')
    create_time = Column(TIMESTAMP, server_default=func.now())


class AgentDevice(Base):
    """本地 Agent 设备表（机器识别：后台签发安装码 → 本机注册 → 一对一绑定云端用户）

    - id 即 WS 路径的 agent_id（与用户 id 解耦）
    - install_code 由后台预签发（agent_secret 为空 = 未注册），本机注册时消费
    - agent_secret 注册时生成，本机持久化，连接 WS 时校验
    - T61（2026-12-10）设备码配对：pair_code 由设备发起、网站侧输入消费
    """
    __tablename__ = 'agent_devices'
    id = Column(Integer, primary_key=True, autoincrement=True)
    install_code = Column(String(32), unique=True, nullable=False)
    agent_secret = Column(String(64), default='')  # 空 = 安装码尚未被注册消费
    machine_name = Column(String(64), default='')
    user_id = Column(Integer, nullable=True, index=True)  # 一对一绑定的云端用户
    enabled = Column(Integer, default=1)  # 0 = 冻结
    last_seen = Column(TIMESTAMP, nullable=True)
    # T61 设备码配对（RFC 8628 同款）：pair_code 未消费前为 6 位码；绑定即清空
    pair_code = Column(String(12), default='')
    pair_expires = Column(TIMESTAMP, nullable=True)
    pair_failed = Column(Integer, default=0)  # 连续错误次数（5 次锁定）
    create_time = Column(TIMESTAMP, server_default=func.now())


class AgentJob(Base):
    """本地 Agent 作业队列（T61 2026-12-10）：云端作业表，本地轮询取活。

    - kind 枚举替代 WS 消息类型（chat_request/stop_request/list_commands/
      get_cwd/set_cwd/take_screenshot/create_project/switch_project/workspace_request）
    - 生命周期：queued → taken → streaming/done/failed/timeout
    - 超时 10 分钟自动失败；attempts ≥3 失败；离线作业排队（GitHub runner 同款）
    """
    __tablename__ = 'agent_jobs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(Integer, nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    payload = Column(Text, default='')          # JSON（ChatRequest / 参数）
    request_id = Column(String(64), default='', index=True)  # 关联 id（停止联动等）
    status = Column(String(16), default='queued', index=True)  # queued/taken/streaming/done/failed/timeout
    attempts = Column(Integer, default=0)
    result = Column(Text, default='')           # 非流式作业的结果 JSON
    error = Column(String(500), default='')
    create_time = Column(TIMESTAMP, server_default=func.now())
    taken_at = Column(TIMESTAMP, nullable=True)
    finish_time = Column(TIMESTAMP, nullable=True)


class AgentJobEvent(Base):
    """作业流式事件（T61）：chat_request 的分块事件落库（观测/重启重放），
    seq 自增防重排；SSE 实时读内存队列，本表为持久层。"""
    __tablename__ = 'agent_job_events'
    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(Integer, nullable=False, index=True)
    seq = Column(Integer, default=0)
    data = Column(Text, nullable=False)         # 单条事件 JSON
    create_time = Column(TIMESTAMP, server_default=func.now())


class Website(Base):
    """网站配置表"""
    __tablename__ = 'websites'
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False)
    url = Column(Text, nullable=False)
    remark = Column(Text, default='')
    sort_order = Column(Integer, default=0)
    create_time = Column(TIMESTAMP, server_default=func.now())


class CrawlRecord(Base):
    """爬取记录表"""
    __tablename__ = 'crawl_records'
    id = Column(Integer, primary_key=True, autoincrement=True)
    url = Column(Text, nullable=False)
    retype = Column(String(20), default='text')
    file_path = Column(Text, default='')   # 原始文件保存路径
    preview = Column(String(2000), default='')  # 预览文本
    result_length = Column(Integer, default=0)
    parsed_title = Column(String(500), default='')
    parsed_text = Column(Text, default='')
    parsed_links = Column(Text, default='')
    user_id = Column(Integer, nullable=True, index=True)
    create_time = Column(TIMESTAMP, server_default=func.now())


class Dataset(Base):
    """数据集表"""
    __tablename__ = 'datasets'
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    file_path = Column(Text, nullable=False)
    file_type = Column(String(10), default='csv')
    file_size = Column(Integer, default=0)
    row_count = Column(Integer, default=0)
    columns_info = Column(Text, default='')
    preview_rows = Column(Text, default='')
    source = Column(String(20), default='upload')
    user_id = Column(Integer, nullable=True, index=True)
    analysis_json = Column(Text, default='')
    analyzed_at = Column(TIMESTAMP, nullable=True)
    create_time = Column(TIMESTAMP, server_default=func.now())


class Planet(Base):
    """知识星球表（一级：主题域）"""
    __tablename__ = 'planets'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, default='')
    sort_order = Column(Integer, default=0)
    map_count = Column(Integer, default=0)   # 冗余计数，列表页免 join
    note_count = Column(Integer, default=0)
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PlanetMap(Base):
    """思维导图表（二级：导图）"""
    __tablename__ = 'planet_maps'
    id = Column(Integer, primary_key=True, autoincrement=True)
    planet_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # 冗余，单条件隔离查询
    title = Column(String(200), default='')
    source_format = Column(String(16), default='md')      # emmx/html/md/mm/xmind/opml/txt
    origin_filename = Column(String(300), default='')
    dir_path = Column(String(500), default='')            # 相对 data/planet 的目录
    node_count = Column(Integer, default=0)
    max_depth = Column(Integer, default=0)
    quality = Column(String(16), default='full')          # full/text-only/flat
    warnings = Column(Text, default='')                   # JSON 数组
    note_id = Column(Integer, nullable=True)              # 最新 AI 笔记
    status = Column(String(16), default='imported')       # imported/converting/ready/failed
    error = Column(String(500), default='')
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PlanetNote(Base):
    """线性笔记表（三级：markdown 文章）"""
    __tablename__ = 'planet_notes'
    id = Column(Integer, primary_key=True, autoincrement=True)
    planet_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    map_id = Column(Integer, nullable=True, index=True)   # 可为空 = 自由笔记
    title = Column(String(200), default='')
    # 中文文章 2 万字可超 MySQL TEXT 64KB 上限，必须 MEDIUMTEXT
    content = Column(Text().with_variant(MEDIUMTEXT, 'mysql'))
    summary = Column(String(500), default='')
    # 0040（2026-11-21，知识星球 P2）：AI 字段（tags 自动填充 / ai_fields_hash
    # 源变检测）+ 复审徽章（verified 人工确认内容正确）
    tags = Column(String(200), nullable=False, server_default=text("''"))
    verified = Column(Boolean, nullable=False, server_default=text("0"))
    verified_at = Column(TIMESTAMP, nullable=True)
    ai_fields_hash = Column(String(64), nullable=False, server_default=text("''"))
    source = Column(String(8), default='ai')              # ai/user
    model = Column(String(50), default='')
    word_count = Column(Integer, default=0)
    # vault 同步变更检测：规范化正文的 sha256（空 = 存量数据未回填，读时现算）
    content_hash = Column(String(64), default='')
    status = Column(String(12), default='ready')
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PlanetJob(Base):
    """知识星球任务表（导入/转换/重建进度，前端轮询）"""
    __tablename__ = 'planet_jobs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    planet_id = Column(Integer, nullable=True, index=True)
    map_id = Column(Integer, nullable=True, index=True)
    job_type = Column(String(16), default='import')       # import/convert/reindex
    status = Column(String(12), default='pending')        # pending/running/done/failed
    progress = Column(Integer, default=0)                 # 0-100
    total_steps = Column(Integer, default=0)
    done_steps = Column(Integer, default=0)
    message = Column(String(500), default='')
    result_json = Column(Text, default='')
    error = Column(String(1000), default='')
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class Plan(Base):
    """计划（2026-10-12 计划闭环 v1）：手机对话制定 → 用户说「执行」→ 本机 Agent 拉取分步执行"""
    __tablename__ = 'plans'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(36), nullable=False, server_default='', index=True)
    title = Column(String(200), nullable=False, server_default='')
    goal = Column(Text, nullable=True)
    status = Column(String(12), nullable=False, server_default='draft')  # draft/queued/running/done/failed
    device_id = Column(String(32), nullable=False, server_default='')   # '' = 该用户任意绑定设备
    total_steps = Column(Integer, nullable=False, server_default='0')
    done_steps = Column(Integer, nullable=False, server_default='0')
    failed_steps = Column(Integer, nullable=False, server_default='0')
    progress = Column(Integer, nullable=False, server_default='0')
    message = Column(String(500), nullable=False, server_default='')
    result_json = Column(Text, nullable=True)
    error = Column(String(1000), nullable=False, server_default='')
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PlanStep(Base):
    """计划步骤：只存 skill + 意图描述 + 参数（云端无脚本清单，执行机现场 LLM 选脚本）"""
    __tablename__ = 'plan_steps'
    id = Column(Integer, primary_key=True, autoincrement=True)
    plan_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # 冗余防伪造 step_id
    step_no = Column(Integer, nullable=False)
    skill = Column(String(16), nullable=False, server_default='analysis')  # 白名单 analysis/collection
    script = Column(String(64), nullable=False, server_default='')  # 绑定脚本名/key（本地统筹建时填；空=执行器现场选）
    desc = Column(String(500), nullable=False, server_default='')
    params_json = Column(Text, nullable=True)
    status = Column(String(12), nullable=False, server_default='pending')  # pending/running/done/failed/skipped
    attempt = Column(Integer, nullable=False, server_default='0')
    progress = Column(Integer, nullable=False, server_default='0')
    claimed_at = Column(TIMESTAMP, nullable=True)      # 看门狗基准
    claimed_by = Column(String(32), nullable=False, server_default='')
    started_at = Column(TIMESTAMP, nullable=True)
    finished_at = Column(TIMESTAMP, nullable=True)
    last_message = Column(String(500), nullable=False, server_default='')
    result_json = Column(Text, nullable=True)          # {"text","blocks","truncated","script"}
    error = Column(String(1000), nullable=False, server_default='')
    # T25 ①（2026-11-22）：依赖声明——JSON 数组（依赖步骤 step_no）；显式 "[]"
    # =无依赖可并行；NULL/空串=隐式依赖上一步（存量串行语义兼容）
    depends_on = Column(Text, nullable=True)
    create_time = Column(TIMESTAMP, server_default=func.now())
    update_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint('plan_id', 'step_no', name='uq_plan_step_no'),)


class PlanRun(Base):
    """计划执行记录（事件溯源，append-only：只 INSERT，绝不 UPDATE/DELETE）"""
    __tablename__ = 'plan_runs'
    id = Column(Integer, primary_key=True, autoincrement=True)  # 自增即单调序
    plan_id = Column(Integer, nullable=False, index=True)
    step_id = Column(Integer, nullable=True, index=True)        # 计划级事件为空
    user_id = Column(Integer, nullable=False, index=True)
    event = Column(String(24), nullable=False)  # created/queued/claimed/progress/step_done/step_failed/step_retry/plan_done/plan_failed/watchdog_reset/step_reset
    status_from = Column(String(12), nullable=False, server_default='')
    status_to = Column(String(12), nullable=False, server_default='')
    message = Column(String(500), nullable=False, server_default='')
    payload_json = Column(Text, nullable=True)
    device_id = Column(String(32), nullable=False, server_default='')
    create_time = Column(TIMESTAMP, server_default=func.now())


# ---------------------- 数据库操作类（功能完全对齐原代码） ----------------------
class AgentDatabase:
    def __init__(self, mysql_config: dict = None):
        from utils.sensitive_data import get_mysql_config
        cfg = mysql_config or get_mysql_config()
        logger.info("连接 MySQL: %s:%s/%s", cfg.get('host', 'localhost'), cfg.get('port', 3306), cfg.get('database', 'ai_agent'))
        # 手动构造连接字符串（URL 编码密码，处理 @ 等特殊字符）
        user = cfg.get("user", "root")
        password = quote_plus(cfg.get("password", ""))
        host = cfg.get("host", "localhost")
        port = cfg.get("port", 3306)
        database = cfg.get("database", "ai_agent")
        conn_url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
        # T66-1（2026-12-11）：pool_pre_ping 防「MySQL 8 小时断连后首个请求 500」、
        # pool_recycle 兜底回收陈旧连接、pool_timeout 显式化等待上限（默认 30s 过久）
        self.engine = create_engine(conn_url, pool_size=5, max_overflow=10,
                                    pool_pre_ping=True, pool_recycle=1800,
                                    pool_timeout=10)
        Base.metadata.create_all(self.engine)  # 全新数据库首次建表
        self._run_alembic_migrations()         # Alembic 增量迁移（替代原始 ALTER TABLE）
        Base.metadata.create_all(self.engine)  # 迁移后兜底：幂等补建缺失的新表（如无迁移文件的模型）
        self.Session = sessionmaker(bind=self.engine)

    from contextlib import contextmanager

    @contextmanager
    def session(self):
        """上下文管理器，自动关闭会话"""
        sess = self.Session()
        try:
            yield sess
        finally:
            sess.close()

    def _run_alembic_migrations(self):
        """通过 Alembic 执行增量迁移（替代原始 ALTER TABLE）"""
        try:
            from alembic.config import Config
            from alembic import command
            import os

            alembic_ini = os.path.join(os.path.dirname(__file__), '..', 'alembic.ini')
            if not os.path.exists(alembic_ini):
                logger.warning("alembic.ini 不存在，跳过 Alembic 迁移")
                return

            alembic_cfg = Config(alembic_ini)
            # 使用在线连接（共用 engine）
            alembic_cfg.set_main_option("sqlalchemy.url", str(self.engine.url))
            # 将 engine 注入 env.py，避免重复创建连接
            alembic_cfg.attributes["connection"] = self.engine.connect()

            command.upgrade(alembic_cfg, "head")
            logger.info("Alembic 迁移已应用至最新版本")
        except ImportError:
            logger.warning("alembic 未安装，跳过迁移（仅使用 create_all 创建表）")
        except Exception as e:
            logger.error("Alembic 迁移失败，数据库可能缺少新列: %s", e)

    def _init_tables(self):
        """自动创建表：SQLite 全表创建，MySQL 只建聊天相关表"""
        pass

    # --------------------------------------------------------------------------
    # 会话操作
    # --------------------------------------------------------------------------
    def create_session(self, title: str = "新对话", model: str = DEFAULT_MODEL, user_id: int = None,
                       agent_kind: str = "chat", project_id: int = None) -> dict:
        """创建新会话（多窗口 P0：agent_kind 白名单外一律回落 chat，防脏值；
        T53（2026-12-09）加 feedback=用户问题反馈窗口，普通对话语义；
        T56（2026-12-09）加 project_id=CC 会话归属项目（云端已校验）"""
        session = self.Session()
        try:
            sid = str(uuid.uuid4())
            cs = ChatSession(session_id=sid, title=title, model=model, user_id=user_id,
                             project_id=project_id,
                             agent_kind=agent_kind if agent_kind in ("chat", "claude", "automation", "feedback") else "chat")
            session.add(cs)
            session.commit()
            return {"session_id": sid, "title": title, "model": model,
                    "agent_kind": cs.agent_kind, "project_id": cs.project_id}
        finally:
            session.close()

    def get_sessions(self, limit: int = 50, user_id: int = None, agent_kind: str = "") -> list:
        """获取会话列表（按最后活跃时间倒序：旧对话发新消息后自动置顶）。
        回收站软删除（2026-10-30）：deleted_at 非空的会话不出现在列表。
        agent_kind 非空时只返回该类会话（多窗口 P0 侧栏切换器过滤用）。"""
        session = self.Session()
        try:
            q = session.query(ChatSession).filter(ChatSession.deleted_at.is_(None))
            if user_id is not None:
                q = q.filter(ChatSession.user_id == user_id)
            if agent_kind:
                q = q.filter(ChatSession.agent_kind == agent_kind)
            q = q.order_by(ChatSession.is_main.desc(), ChatSession.update_time.desc()).limit(limit).all()
            return [{"session_id": s.session_id, "title": s.title, "model": s.model,
                     "create_time": str(s.create_time), "update_time": str(s.update_time),
                     "is_main": bool(s.is_main), "agent_kind": s.agent_kind or "chat",
                     # T56（2026-12-09）：CC 会话归属项目（前端按项目过滤）
                     "project_id": s.project_id} for s in q]
        finally:
            session.close()

    def ensure_main_session(self, user_id: int, model: str = "") -> dict:
        """取/建当前用户的置顶主对话（豆包式；每用户一条）
        并发防护（2026-10-19）：main_uid 唯一索引兜底——并发插入撞唯一约束时
        回滚并重查，返回竞态赢家已建的那条，绝不复用 check-then-insert 双建。"""
        sess = self.Session()
        try:
            row = sess.query(ChatSession).filter_by(user_id=user_id, is_main=1).first()
            if row:
                return {"session_id": row.session_id, "title": row.title,
                        "create_time": str(row.create_time), "is_main": True}
            sid = str(uuid.uuid4())
            sess.add(ChatSession(session_id=sid, user_id=user_id, title="主对话",
                                 model=model or DEFAULT_MODEL, is_main=1))
            try:
                sess.commit()
            except IntegrityError:
                # 并发竞态：另一请求已建好主对话 → 回滚，取它返回
                sess.rollback()
                row = sess.query(ChatSession).filter_by(user_id=user_id, is_main=1).first()
                if row:
                    return {"session_id": row.session_id, "title": row.title,
                            "create_time": str(row.create_time), "is_main": True}
                raise
            return {"session_id": sid, "title": "主对话",
                    "create_time": str(datetime.now()), "is_main": True}
        finally:
            sess.close()

    def delete_session(self, session_id: str):
        """删除会话 = 移入回收站（2026-10-30 软删除：消息原地保留可恢复）"""
        from datetime import datetime as _dt
        sess = self.Session()
        try:
            sess.query(ChatSession).filter_by(session_id=session_id).update(
                {"deleted_at": _dt.utcnow()})
            sess.commit()
        finally:
            sess.close()

    def restore_session(self, session_id: str) -> bool:
        """回收站恢复（deleted_at 置空）；不存在返回 False"""
        sess = self.Session()
        try:
            row = sess.query(ChatSession).filter_by(session_id=session_id).first()
            if not row:
                return False
            row.deleted_at = None
            sess.commit()
            return True
        finally:
            sess.close()

    def purge_session(self, session_id: str) -> bool:
        """回收站彻底删除（级联删消息/反馈/记忆游标）；不存在返回 False"""
        sess = self.Session()
        try:
            row = sess.query(ChatSession).filter_by(session_id=session_id).first()
            if not row or not row.deleted_at:
                return False
            sess.query(AIChat).filter_by(session_id=session_id).delete()
            sess.query(AIChatFeedback).filter_by(session_id=session_id).delete()
            sess.query(SessionMemoryState).filter_by(session_id=session_id).delete()
            sess.delete(row)
            sess.commit()
            return True
        finally:
            sess.close()

    def list_trash(self, user_id: int, limit: int = 200) -> list:
        """某用户回收站会话列表（新→旧）"""
        sess = self.Session()
        try:
            rows = (sess.query(ChatSession)
                    .filter(ChatSession.user_id == user_id,
                            ChatSession.deleted_at.isnot(None))
                    .order_by(ChatSession.deleted_at.desc()).limit(limit).all())
            return [{"session_id": s.session_id, "title": s.title,
                     "update_time": str(s.update_time),
                     "deleted_at": str(s.deleted_at)[:19] if s.deleted_at else ""}
                    for s in rows]
        finally:
            sess.close()

    def auto_archive_inactive(self, days: int = 365) -> int:
        """自动归档（2026-10-30）：非主对话 update_time 超过 N 天未更新 →
        软删除进回收站。返回归档条数（惰性触发：会话列表请求时调用）。"""
        if days <= 0:
            return 0
        sess = self.Session()
        try:
            since = datetime.utcnow() - timedelta(days=days)
            rows = (sess.query(ChatSession)
                    .filter(ChatSession.is_main == 0,
                            ChatSession.deleted_at.is_(None),
                            ChatSession.update_time < since)
                    .update({"deleted_at": datetime.utcnow()}, synchronize_session=False))
            sess.commit()
            return rows
        finally:
            sess.close()

    def purge_expired_trash(self, days: int = 365) -> int:
        """回收站自动清理（2026-10-30）：deleted_at 超过 N 天 → 级联彻底删除。
        返回清理条数（惰性触发：回收站列表请求时调用）。"""
        if days <= 0:
            return 0
        sess = self.Session()
        try:
            since = datetime.utcnow() - timedelta(days=days)
            rows = (sess.query(ChatSession)
                    .filter(ChatSession.deleted_at.isnot(None),
                            ChatSession.deleted_at < since).all())
            for r in rows:
                sess.query(AIChat).filter_by(session_id=r.session_id).delete()
                sess.query(AIChatFeedback).filter_by(session_id=r.session_id).delete()
                sess.query(SessionMemoryState).filter_by(session_id=r.session_id).delete()
                sess.delete(r)
            sess.commit()
            return len(rows)
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 聊天记录操作
    # --------------------------------------------------------------------------
    def add_chat(self, session_id: str, role: str, content: str, images: list = None,
                 sender: str = None, msg_id: str = None):
        """添加一条聊天记录（信封：sender 缺省按 role 推导；turn 会话内 user 计数+1）。
        msg_id（迁移 0032）：语音转录等 append 路径显式传 id——多端同步按 id
        去重，无 id 的 append 会在轮询合入时重复显示（用户实测「语音发两遍」）"""
        import uuid as _uuid
        session = self.Session()
        try:
            if not sender:
                sender = "user" if role == "user" else "orchestrator"
            # turn 推导：当前会话 user 消息数 + 1（user 与后续 assistant 同轮）
            turn = session.query(AIChat).filter_by(session_id=session_id, role="user").count()
            if role == "user":
                turn += 1
            chat = AIChat(session_id=session_id, role=role, content=content,
                          sender=sender, turn=turn,
                          msg_id=msg_id or _uuid.uuid4().hex)
            if images:
                chat.images = json.dumps(images, ensure_ascii=False)
            session.add(chat)
            session.flush()
            count = session.query(AIChat).filter_by(session_id=session_id).count()
            if role == "user" and count == 1:
                from yuanai_core.core.message import strip as _strip_meta
                plain = _strip_meta(content)
                title = plain[:80] + ("..." if len(plain) > 80 else "")
                session.query(ChatSession).filter_by(session_id=session_id).update(
                    {"title": title, "update_time": func.now()}
                )
            else:
                session.query(ChatSession).filter_by(session_id=session_id).update(
                    {"update_time": func.now()}
                )
            session.commit()
        finally:
            session.close()

    def get_chats(self, session_id: str) -> list:
        """获取指定会话的消息（含信封四列；Redis 旧缓存缺键时前端按缺省处理）
        2026-11-18：改按 create_time 排序（同秒内按 id 稳定）——插入顺序在多端
        并发/语音转录场景下不等于时间顺序（用户实测「藏文轮次跑到最前面」）
        T62 阶段 0（2026-12-10）：热冷合并——归档会话（冷表）+ 复活会话
        （归档后继续发言，新消息落热表）都返回完整历史，回看无感。"""
        session = self.Session()
        try:
            from yuanai_core.pure.beijing_time import beijing_str
            chats = list(session.query(AIChat).filter_by(session_id=session_id)
                         .order_by(AIChat.create_time, AIChat.id).all())
            chats += list(session.query(AIChatArchive)
                          .filter_by(session_id=session_id)
                          .order_by(AIChatArchive.create_time,
                                    AIChatArchive.id).all())
            # 热冷按 (create_time, id) 稳定合并（id 无碰撞：冷表 id 来自已删热行）
            chats.sort(key=lambda c: (c.create_time, c.id))
            result = [{"role": c.role, "content": c.content,
                       "sender": c.sender or "", "recipient": c.recipient or "",
                       "turn": c.turn or 0, "type": c.type or "chat",
                       "msg_id": c.msg_id or "",  # #30：id 透传（前端同步 diff/保存幂等）
                       "create_time": beijing_str(c.create_time)} for c in chats]
            for i, c in enumerate(chats):
                if c.images:
                    try:
                        result[i]["images"] = json.loads(c.images)
                    except Exception:
                        result[i]["images"] = []
            return result
        finally:
            session.close()

    def clear_chats(self):
        """清空所有聊天记录"""
        session = self.Session()
        try:
            session.query(AIChat).delete()
            session.query(ChatSession).delete()
            session.query(SessionMemoryState).delete()
            session.commit()
        finally:
            session.close()

    # --------------------------------------------------------------------------
    # 分析大屏结果历史
    # --------------------------------------------------------------------------
    def add_analysis_history(self, session_id: str, result_json: str, dataset_id: int = None,
                             script_name: str = ""):
        """保存分析大屏结果（每次分析追加一条；Redis TTL 过期后从此恢复）"""
        sess = self.Session()
        try:
            sess.add(AnalysisHistory(session_id=session_id, dataset_id=dataset_id,
                                     result_json=result_json, script_name=script_name))
            sess.commit()
        finally:
            sess.close()

    def get_analysis_history(self, session_id: str, limit: int = 20) -> list:
        """获取会话的分析大屏历史（最新在前）"""
        sess = self.Session()
        try:
            rows = sess.query(AnalysisHistory).filter_by(session_id=session_id) \
                .order_by(AnalysisHistory.id.desc()).limit(limit).all()
            return [{"id": r.id, "session_id": r.session_id, "dataset_id": r.dataset_id,
                     "script_name": r.script_name or "",
                     "result": json.loads(r.result_json) if r.result_json else {},
                     "create_time": str(r.create_time)[:19]} for r in rows]
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 任务图片记录
    # --------------------------------------------------------------------------
    def save_task_images(self, session_id: str, task_name: str, task_url: str,
                         image_dir: str, image_count: int, meta: list) -> dict:
        """保存任务图片记录到数据库"""
        sess = self.Session()
        try:
            record = TaskImage(
                session_id=session_id,
                task_name=task_name,
                task_url=task_url,
                image_dir=image_dir,
                image_count=image_count,
                meta=json.dumps(meta, ensure_ascii=False),
            )
            sess.add(record)
            sess.commit()
            return {"id": record.id, "session_id": session_id}
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 用户操作
    # --------------------------------------------------------------------------
    def register_user(self, username: str, password: str, display_name: str = "", role: str = "user") -> dict:
        """注册新用户。用户名唯一性双层防线（2026-10-30）：
        查重 + IntegrityError 兜底（并发同名同时注册 → 唯一索引拦下，
        rollback 返回友好错误，不 500 不脏数据）"""
        import bcrypt as _bcrypt
        sess = self.Session()
        try:
            existing = sess.query(User).filter_by(username=username).first()
            if existing:
                return {"error": "用户名已存在"}
            pw_hash = _bcrypt.hashpw(password.encode(), _bcrypt.gensalt()).decode()
            user = User(
                username=username,
                password_hash=pw_hash,
                display_name=display_name or username,
                role=role,
            )
            sess.add(user)
            try:
                sess.commit()
            except IntegrityError:
                sess.rollback()
                return {"error": "用户名已存在"}
            return {"id": user.id, "username": user.username, "role": user.role}
        finally:
            sess.close()

    def authenticate_user(self, username: str, password: str):
        """验证用户登录，成功返回 user 对象，失败返回 None。
        调用方需自行检查 locked_until 是否已过期。"""
        import bcrypt as _bcrypt
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(username=username).first()
            # R1'（2026-11-06）：邮箱注册用户 password_hash 为空串（未设置密码，
            # 验证码是唯一登录方式）——checkpw 对空串会抛 ValueError，先守卫
            if user and user.password_hash and \
                    _bcrypt.checkpw(password.encode(), user.password_hash.encode()):
                return user
            return None
        finally:
            sess.close()

    def verify_password(self, user_id: int, password: str) -> bool:
        """密码二次确认（C4 注销等危险操作前校验；2026-10-29）"""
        import bcrypt as _bcrypt
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            return bool(user and user.password_hash
                        and _bcrypt.checkpw(password.encode(), user.password_hash.encode()))
        except Exception:
            return False
        finally:
            sess.close()

    def get_user_by_username(self, username: str):
        """根据用户名获取用户（用于登录前锁定检查等）"""
        sess = self.Session()
        try:
            return sess.query(User).filter_by(username=username).first()
        finally:
            sess.close()

    def record_failed_login(self, username: str):
        """记录一次登录失败（0036 窗口化，2026-11-19 排查「登录被冻结」）。

        原实现注释写「连续 5 次」实际是「累计 5 次」——计数只在成功登录时
        清零，几天前的失误永久攒着，任何知道用户名的人（或自己的旧设备）
        打 5 次错误密码即可锁死账号（DoS 向量）。窗口化语义：
        - 距上次失败超 15 分钟 → 旧计数作废重新起算（真正的「连续」）
        - 达 5 次 → 锁定 15 分钟并清零计数——锁过期后需要全新 5 次才会
          再锁，不再「每次失败都再锁 15 分钟」近似永久锁
        """
        from datetime import datetime, timedelta
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(username=username).first()
            if not user:
                return
            now = datetime.utcnow()
            if user.failed_login_at and now - user.failed_login_at > timedelta(minutes=15):
                user.failed_login_attempts = 0  # 窗口外旧失败重新起算
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            user.failed_login_at = now
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=15)
                user.failed_login_attempts = 0
                user.failed_login_at = None
            sess.commit()
        finally:
            sess.close()

    def reset_login_attempts(self, user_id: int):
        """登录成功后重置失败计数和锁定状态"""
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            if user:
                user.failed_login_attempts = 0
                user.locked_until = None
                user.failed_login_at = None
                sess.commit()
        finally:
            sess.close()

    def log_login_attempt(self, username: str, ip: str, ua: str,
                          result: str, reason: str = ""):
        """登录审计落库（0036）：失败静默——审计绝不能炸登录链路"""
        sess = self.Session()
        try:
            sess.add(LoginAttempt(username=str(username or "")[:50],
                                  ip=str(ip or "")[:64],
                                  ua=str(ua or "")[:200],
                                  result=result, reason=str(reason or "")[:300]))
            sess.commit()
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
        finally:
            sess.close()

    def get_user_by_id(self, user_id: int):
        """根据 ID 获取用户"""
        sess = self.Session()
        try:
            return sess.query(User).filter_by(id=user_id).first()
        finally:
            sess.close()

    def get_user_memory(self, user_id: int, mark_hit: bool = False) -> str:
        """获取用户记忆（data/.yuan/ 文件存储；首次读时把旧字段懒迁移为文件）。
        mark_hit=True（对话注入点）：更新命中统计（V1-3 零命中 90 天归档判定）。"""
        from yuanai_core import memory_store

        facts = memory_store.load_facts(user_id, mark_hit=mark_hit)
        if facts:
            return "\n".join(facts)
        # 懒迁移：目录为空且旧 users.memory 字段有值 → 导出为文件并清空旧字段
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            legacy = user.memory if user and user.memory else ""
            if legacy.strip():
                lines = [ln.strip() for ln in legacy.split("\n") if ln.strip()]
                memory_store.add_facts(user_id, lines, source="legacy")
                user.memory = ""
                sess.commit()
                return "\n".join(lines)
            return ""
        finally:
            sess.close()

    def update_user_memory(self, user_id: int, memory: str) -> bool:
        """替换用户记忆（全量覆盖为文件；旧字段已废弃不写）"""
        from yuanai_core import memory_store

        if not self.get_user_by_id(user_id):
            return False
        lines = [ln.strip() for ln in str(memory or "").split("\n") if ln.strip()]
        memory_store.rewrite(user_id, lines, source="edit")
        return True

    # --------------------------------------------------------------------------
    # 记忆机制（会话折叠游标 / 反馈三态 / 记忆合并）
    # --------------------------------------------------------------------------
    def get_session_memory_state(self, session_id: str):
        """读折叠游标；无行返回 None（视作 folded=0）"""
        sess = self.Session()
        try:
            row = sess.query(SessionMemoryState).filter_by(session_id=session_id).first()
            if not row:
                return None
            return {"session_id": row.session_id, "user_id": row.user_id,
                    "folded_count": row.folded_count or 0}
        finally:
            sess.close()

    def upsert_session_memory_state(self, session_id: str, user_id: int, folded_count: int) -> None:
        """幂等 upsert 折叠游标；已存在时取 max（游标只增不减，防并发回退）"""
        sess = self.Session()
        try:
            row = sess.query(SessionMemoryState).filter_by(session_id=session_id).first()
            if row:
                row.folded_count = max(row.folded_count or 0, folded_count)
                row.user_id = user_id or row.user_id
            else:
                sess.add(SessionMemoryState(session_id=session_id, user_id=user_id,
                                            folded_count=folded_count))
            sess.commit()
        finally:
            sess.close()

    def get_session_feedback(self, session_id: str) -> dict:
        """{message_index: {"liked": bool, "disliked": bool}}；两态皆 0 的行不返回"""
        sess = self.Session()
        try:
            rows = sess.query(AIChatFeedback).filter_by(session_id=session_id).all()
            out = {}
            for r in rows:
                if r.liked or r.disliked:
                    out[r.message_index] = {"liked": bool(r.liked), "disliked": bool(r.disliked)}
            return out
        finally:
            sess.close()

    def merge_user_memory(self, user_id: int, new_lines: list, max_items: int, max_chars: int,
                          session_id: str = "", turn: int = 0) -> dict:
        """把折叠出的新事实合并进长期记忆（data/.yuan/ 文件存储，per-user 锁）

        只追加 + 双向去重（升级语义：V1-3 显式替代链）+ 超限丢最旧，
        逻辑在 yuanai_core.memory.merge_facts。返回 {"added": int, "total": int}。
        """
        from yuanai_core import memory_store

        if not self.get_user_by_id(user_id):
            return {"added": 0, "total": 0}
        return memory_store.add_facts(user_id, new_lines,
                                      max_items=max_items, max_chars=max_chars,
                                      source="fold", session_id=session_id, turn=turn)

    def delete_user_memory_line(self, user_id: int, line: str) -> dict:
        """按行文本删除一条记忆（精确匹配 → 唯一子串匹配；多条命中不误删）

        返回 {"deleted": n, "total": m, "memory": str, "asked_more": bool}
        """
        from yuanai_core import memory_store

        if not self.get_user_by_id(user_id):
            return {"deleted": 0, "total": 0, "memory": "", "asked_more": False}
        return memory_store.delete_fact(user_id, line)

    def get_session_start_time(self, session_id: str):
        """会话首条消息时间（datetime；无消息返回 None）——记忆自整理删除边界判定"""
        from sqlalchemy import func as _func
        sess = self.Session()
        try:
            return sess.query(_func.min(AIChat.create_time)).filter(
                AIChat.session_id == session_id).scalar()
        finally:
            sess.close()

    def organize_user_memory(self, user_id: int, items: list, session_id: str = "") -> dict:
        """智能体自整理记忆（organize_user_memory 工具）：合并/改写即时生效；
        删除只允许本会话内新增的行（created_at ≥ 会话首条消息时间），每用户每日删
        ≤ MEMORY_ORGANIZE_DELETE_DAILY_MAX 条，每次删除写审计日志
        data/logs/memory_audit.log。fail-closed：任何护栏不过 → 整单拒绝。

        返回 {"ok": True, "deleted": n, "total": m} 或 {"ok": False, "detail": ...}
        """
        from yuanai_core import memory_store
        from yuanai_core.memory import plan_organize, _is_placeholder

        if not self.get_user_by_id(user_id):
            return {"ok": False, "detail": "用户不存在"}
        lines = []
        for it in (items or []):
            for ln in str(it).splitlines():
                ln = ln.strip()
                if ln and not _is_placeholder(ln):
                    lines.append(ln)

        old = memory_store.load_entries(user_id)
        plan = plan_organize(old, lines)
        deletions = plan["deletions"]

        if deletions:
            # 护栏 1：只删本会话内新增（会话起始时间查不到 → 禁止删除，fail-closed）
            session_start = self.get_session_start_time(session_id) if session_id else None
            if not session_start:
                return {"ok": False, "detail": "无法确定会话起始时间，本次不执行删除"
                                               "（可只做合并改写：清单保留全部旧行）"}
            too_old = [d for d in deletions
                       if _parse_created_at(d.get("created_at")) < session_start]
            if too_old:
                names = "；".join(d["text"][:30] for d in too_old[:3])
                return {"ok": False, "detail": f"以下记忆在本会话之前创建，智能体不能删除，"
                                               f"请在设置页手动操作：{names}"}
            # 护栏 2：每日删除额度（Redis 计数；删除条数一次扣足）
            from config.settings import MEMORY_ORGANIZE_DELETE_DAILY_MAX
            from api.v1.db_helpers import consume_daily_quota
            if not consume_daily_quota(f"mem_org:{user_id}",
                                       MEMORY_ORGANIZE_DELETE_DAILY_MAX, len(deletions)):
                return {"ok": False, "detail": f"今日删除额度已用完（智能体自整理每天最多删"
                                               f" {MEMORY_ORGANIZE_DELETE_DAILY_MAX} 条）"}
            self._audit_organize(user_id, session_id, [d["text"] for d in deletions])

        # 上限兜底（不算删除额度，语义同合并「超限丢最旧」）
        from config.settings import MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS
        kept = plan["kept"]
        while len(kept) > MEMORY_MAX_ITEMS:
            kept.pop(0)
        while len(kept) > 1 and sum(len(e["text"]) for e in kept) + len(kept) > MEMORY_MAX_CHARS:
            kept.pop(0)

        total = memory_store.apply_entries(user_id, kept)
        return {"ok": True, "deleted": len(deletions), "total": total,
                "memory": "\n".join(e["text"] for e in kept)}

    def _audit_organize(self, user_id: int, session_id: str, texts: list) -> None:
        """自整理删除审计（data/logs/memory_audit.log，云端进程落盘）"""
        from datetime import datetime
        # 函数内 import = 测试 monkeypatch 注入点（动态取模块属性；模块级
        # from-import 的旧绑定会绕过 monkeypatch——ruff F401 曾误删）
        from utils.data_path import root_path  # noqa: F401
        path = os.path.join(root_path(), "data", "logs", "memory_audit.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        line = (f"{datetime.now().strftime('%Y-%m-%dT%H:%M:%S')} uid={user_id} "
                f"sid={session_id} deleted={json.dumps(texts, ensure_ascii=False)}\n")
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)

    # --------------------------------------------------------------------------
    # C7 举报工单（2026-10-29）
    # --------------------------------------------------------------------------

    def add_report(self, user_id: int, session_id: str, message_index: int,
                   reason: str, content_preview: str,
                   source: str = "user", kind: str = "message") -> int:
        """落工单。source=user/auto（C6 输出审核自动建单）；kind=message/appeal"""
        sess = self.Session()
        try:
            r = AIReport(user_id=user_id, session_id=session_id or None,
                         message_index=message_index, reason=reason[:500],
                         content_preview=(content_preview or "")[:1000],
                         source=source, kind=kind, status="pending")
            sess.add(r)
            sess.commit()
            return r.id
        finally:
            sess.close()

    def add_appeal(self, user_id: int, reason: str, contact: str) -> int:
        """C7 冻结申诉工单（无消息定位；contact=申诉人联系方式写入 content_preview）"""
        return self.add_report(user_id, None, None,
                               reason=f"冻结申诉：{reason}",
                               content_preview=contact or "",
                               source="user", kind="appeal")

    def list_reports(self, status: str = "", limit: int = 100) -> list:
        sess = self.Session()
        try:
            q = sess.query(AIReport)
            if status:
                q = q.filter(AIReport.status == status)
            rows = q.order_by(AIReport.id.desc()).limit(limit).all()
            return [{"id": r.id, "user_id": r.user_id, "session_id": r.session_id,
                     "message_index": r.message_index, "reason": r.reason,
                     "content_preview": r.content_preview, "status": r.status,
                     "source": r.source, "kind": r.kind,
                     "level": r.level or 0, "hits": r.hits or "",
                     "message_id": r.message_id or "",
                     "auto_freeze_days": r.auto_freeze_days or 0,
                     "handler_note": r.handler_note,
                     "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
                     "handled_at": r.handled_at.strftime("%Y-%m-%d %H:%M:%S") if r.handled_at else ""}
                    for r in rows]
        finally:
            sess.close()

    def add_payment(self, user_id: int, amount: float, note: str = "",
                    status: str = "confirmed") -> int:
        """登记一笔收款（2026-10-30 逐笔记账；MVP status：confirmed/pending/rejected）。
        返回记录 id；用户不存在返回 0。"""
        from decimal import Decimal
        from yuanai_core.pure.beijing_time import beijing_now
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            if not user:
                return 0
            p = PaymentRecord(user_id=user_id,
                              amount=Decimal(str(amount)).quantize(Decimal("0.01")),
                              note=(note or "")[:200],
                              status=status if status in ("confirmed", "pending", "created", "rejected", "cancelled") else "confirmed",
                              # 北京时间写入（云服务器时区 UTC——func.now() 差 8 小时，
                              # 2026-11-06 用户反馈充值时间不对）
                              created_at=beijing_now())
            sess.add(p)
            sess.commit()
            return p.id
        finally:
            sess.close()

    def set_payment_status(self, payment_id: int, status: str, note: str = "",
                           amount: float = None) -> str:
        """后台确认/驳回收款订单。状态机（2026-11-06 审查加固）：
        - pending → confirmed / rejected ✓
        - rejected → confirmed ✓（款后到可补确认）
        - confirmed → 任何 ✗（已到账不可逆转——防误操作吞掉用户余额）
        - rejected → rejected ✗（幂等拒绝，需先补确认）
        返回 "ok" / "not_found" / "already"（已处理，端点映射 404/409）。"""
        sess = self.Session()
        try:
            p = sess.query(PaymentRecord).filter_by(id=payment_id).first()
            if not p:
                return "not_found"
            cur = p.status or "confirmed"
            if cur == "confirmed":
                return "already"
            if cur in ("rejected", "cancelled") and status != "confirmed":
                return "already"
            if cur == "cancelled":
                return "already"  # 已取消终态，不可复活
            # created 直接确认/驳回：管理员直调 API 的兜底路径（正常流程用户先提交）
            p.status = status
            if note:
                p.note = (note or "")[:200]
            # 实际到账金额（2026-11-06 用户拍板：管理员核对转账与订单金额不一致时
            # 按实入账——多转多充、少转少充；明显不符走驳回）
            if amount is not None and amount > 0:
                from decimal import Decimal
                p.amount = Decimal(str(round(amount, 2))).quantize(Decimal("0.01"))
            sess.commit()
            return "ok"
        finally:
            sess.close()

    def get_payment_detail(self, payment_id: int, user_id: int) -> dict | None:
        """订单详情（归属校验；可点击查看订单信息）"""
        sess = self.Session()
        try:
            p = sess.query(PaymentRecord).filter_by(id=payment_id, user_id=user_id).first()
            if not p:
                return None
            return {"id": p.id, "amount": float(p.amount or 0), "note": p.note or "",
                    "status": p.status or "confirmed",
                    "created_at": p.created_at.strftime("%Y-%m-%d %H:%M:%S") if p.created_at else ""}
        finally:
            sess.close()

    def cancel_user_payment(self, payment_id: int, user_id: int) -> str:
        """用户取消自己的订单（created/pending → cancelled；终态不可取消）。
        返回 "ok" / "not_found" / "already"——与 set_payment_status 同口径。"""
        sess = self.Session()
        try:
            p = sess.query(PaymentRecord).filter_by(id=payment_id, user_id=user_id).first()
            if not p:
                return "not_found"
            cur = p.status or "confirmed"
            if cur not in ("created", "pending"):
                return "already"
            p.status = "cancelled"
            sess.commit()
            return "ok"
        finally:
            sess.close()

    def list_pending_payments(self, limit: int = 100) -> dict:
        """后台待确认订单队列（新→旧）。返回 {"pending": [...], "cancelled": [...]}
        ——用户取消订单时告知管理员（最近 20 条已取消进历史区，灰态展示）。"""
        sess = self.Session()
        try:
            def _fmt(p, u):
                return {"id": p.id, "user_id": p.user_id,
                        "username": u.username if u else str(p.user_id),
                        "amount": float(p.amount or 0), "note": p.note or "",
                        "status": p.status or "confirmed",
                        "created_at": p.created_at.strftime("%Y-%m-%d %H:%M:%S") if p.created_at else ""}
            rows = sess.query(PaymentRecord).filter_by(status="pending") \
                .order_by(PaymentRecord.id.desc()).limit(limit).all()
            pending = []
            for p in rows:
                u = sess.query(User).filter_by(id=p.user_id).first()
                pending.append(_fmt(p, u))
            cancelled_rows = sess.query(PaymentRecord).filter_by(status="cancelled") \
                .order_by(PaymentRecord.id.desc()).limit(20).all()
            cancelled = []
            for p in cancelled_rows:
                u = sess.query(User).filter_by(id=p.user_id).first()
                cancelled.append(_fmt(p, u))
            return {"pending": pending, "cancelled": cancelled}
        finally:
            sess.close()

    def list_payments(self, user_id: int, limit: int = 200) -> list:
        """某用户收款记录（新→旧，含状态）"""
        sess = self.Session()
        try:
            rows = sess.query(PaymentRecord).filter_by(user_id=user_id) \
                .order_by(PaymentRecord.id.desc()).limit(limit).all()
            return [{"id": p.id, "amount": float(p.amount or 0), "note": p.note or "",
                     "status": p.status or "confirmed",
                     "created_at": p.created_at.strftime("%Y-%m-%d %H:%M:%S") if p.created_at else ""}
                    for p in rows]
        finally:
            sess.close()

    def delete_payment(self, payment_id: int, user_id: int) -> bool:
        """删除一笔收款记录（归属校验）"""
        sess = self.Session()
        try:
            p = sess.query(PaymentRecord).filter_by(id=payment_id, user_id=user_id).first()
            if not p:
                return False
            sess.delete(p)
            sess.commit()
            return True
        finally:
            sess.close()

    def user_paid_totals(self, user_ids: list = None) -> dict:
        """累计收款按用户聚合（user_ids 为空 = 全部；MVP：仅 confirmed 计入——
        待确认订单不算已收款，防欠费判定被未到账订单干扰）"""
        from sqlalchemy import func as _func
        sess = self.Session()
        try:
            q = sess.query(PaymentRecord.user_id,
                           _func.sum(PaymentRecord.amount))
            q = q.filter(PaymentRecord.status == "confirmed")
            if user_ids:
                q = q.filter(PaymentRecord.user_id.in_(user_ids))
            q = q.group_by(PaymentRecord.user_id)
            return {int(uid or 0): float(total or 0) for uid, total in q.all()}
        finally:
            sess.close()

    def handle_report(self, report_id: int, note: str) -> bool:
        from datetime import datetime
        sess = self.Session()
        try:
            r = sess.query(AIReport).filter_by(id=report_id).first()
            if not r:
                return False
            r.status = "handled"
            r.handler_note = note[:500]
            r.handled_at = datetime.utcnow()
            sess.commit()
            return True
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # T54 内容安全（2026-12-09）：AI 自动审核工单 + 分级自动冻结 + 误报关单
    # --------------------------------------------------------------------------

    def add_moderation_report(self, user_id: int, session_id: str, message_id: str,
                              content: str, level: int, hits: list,
                              freeze_days: int) -> int:
        """AI 自动审核工单（source=auto_mod）。幂等：同 (session_id, message_id)
        已有自动审核单则跳过返回 None（/save 重复调用不重复建单）。"""
        sess = self.Session()
        try:
            if message_id:
                dup = sess.query(AIReport).filter_by(
                    session_id=session_id, message_id=message_id,
                    source="auto_mod").first()
                if dup:
                    return None
            r = AIReport(user_id=user_id or 0, session_id=session_id or None,
                         message_id=message_id or None, message_index=None,
                         reason=f"AI 自动审核：命中违规内容（{level} 级）",
                         content_preview=(content or "")[:300],
                         source="auto_mod", kind="message", status="pending",
                         level=level or 0,
                         hits=",".join(hits or [])[:300],
                         auto_freeze_days=freeze_days or 0)
            sess.add(r)
            sess.commit()
            return r.id
        finally:
            sess.close()

    def apply_auto_freeze(self, user_id: int, level: int) -> int:
        """T54 D2 分级自动冻结：中 1 天 / 高 3 天 / 极高 7 天；低=0 不冻结。
        上限 7 天（AI 自主冻结封顶，到期自动解除）；admin 豁免；
        已冻结且剩余更久时不缩短不覆盖（管理员冻结优先）。
        返回实际冻结天数（0=未冻结）。"""
        from datetime import datetime, timedelta
        from yuanai_core.pure.moderation import FREEZE_DAYS, AUTO_FREEZE_CAP_DAYS
        days = FREEZE_DAYS.get(level, 0)
        if days <= 0 or not user_id:
            return 0
        sess = self.Session()
        try:
            u = sess.query(User).filter_by(id=user_id).first()
            if not u or u.role == "admin":
                return 0
            now = datetime.utcnow()
            remaining = ((u.frozen_until - now).total_seconds()
                         if u.frozen_until and u.frozen_until > now else 0)
            if remaining >= days * 86400:
                return 0  # 已有更长冻结（可能管理员手动），不缩短不覆盖
            u.frozen_until = now + timedelta(days=min(days, AUTO_FREEZE_CAP_DAYS))
            u.freeze_reason = (f"AI 自动审核：命中违规内容（等级 {level}），"
                               f"自动冻结 {days} 天，到期自动解除。"
                               f"如有疑问可联系管理员申诉。")[:500]
            sess.commit()
            return days
        finally:
            sess.close()

    def resolve_report_false_positive(self, report_id: int, note: str = "") -> dict:
        """T54 误报关单（管理员判定 / flash 复核自动调用）：关单 + 若该单触发的
        自动冻结仍在生效则一并解除。解冻判定：用户冻结中且冻结截止与该单创建时间
        差 ≤ 8 天（自动冻结上限 7 天 + 余量，避免误删更新的冻结）。"""
        from datetime import datetime, timedelta
        sess = self.Session()
        try:
            r = sess.query(AIReport).filter_by(id=report_id).first()
            if not r:
                return {"ok": False}
            unfrozen = False
            if r.auto_freeze_days > 0 and r.user_id:
                u = sess.query(User).filter_by(id=r.user_id).first()
                if u and u.frozen_until and u.frozen_until > datetime.utcnow():
                    started = r.created_at or datetime.utcnow()
                    if (u.frozen_until - started) <= timedelta(days=8):
                        u.frozen_until = None
                        u.freeze_reason = ""
                        unfrozen = True
            r.status = "handled"
            r.handler_note = (f"误报：{note}" if note else "误报")[:500]
            r.handled_at = datetime.utcnow()
            sess.commit()
            return {"ok": True, "unfrozen": unfrozen}
        finally:
            sess.close()


    # --------------------------------------------------------------------------
    # C4 合规：用户注销级联删除（2026-10-29）
    # --------------------------------------------------------------------------

    def delete_user_cascade(self, user_id: int) -> dict:
        """删除用户全部数据（PIPL 删除权）：业务表全清 + 磁盘文件（记忆/聊天
        图片/数据集/星球/私有知识库）+ Milvus 向量（星球笔记/私有知识库 chunk）
        + 设备解绑。返回删除计数摘要。"""
        import shutil
        # 函数内 import = 测试 monkeypatch 注入点（同 _audit_organize 注释）
        from utils.data_path import root_path  # noqa: F401

        summary = {}
        sess = self.Session()
        try:
            # 1) 会话链：session_ids → 消息/反馈/游标 → 会话行
            sids = [r[0] for r in sess.query(ChatSession.session_id)
                    .filter_by(user_id=user_id).all()]
            if sids:
                sess.query(AIChat).filter(AIChat.session_id.in_(sids))                     .delete(synchronize_session=False)
                sess.query(AIChatFeedback).filter(AIChatFeedback.session_id.in_(sids))                     .delete(synchronize_session=False)
                sess.query(SessionMemoryState).filter(SessionMemoryState.session_id.in_(sids))                     .delete(synchronize_session=False)
                sess.query(TaskImage).filter(TaskImage.session_id.in_(sids))                     .delete(synchronize_session=False)
            sess.query(ChatSession).filter_by(user_id=user_id)                 .delete(synchronize_session=False)
            summary["chat_sessions"] = len(sids)

            # 2) 数据集（含文件）
            datasets = sess.query(Dataset).filter_by(user_id=user_id).all()
            for ds in datasets:
                if ds.file_path and os.path.exists(ds.file_path):
                    try:
                        os.remove(ds.file_path)
                    except OSError:
                        pass
            sess.query(Dataset).filter_by(user_id=user_id).delete(synchronize_session=False)
            summary["datasets"] = len(datasets)

            # 3) 分析历史 / 访问日志 / 用量 / 采集记录
            if sids:
                sess.query(AnalysisHistory)                     .filter(AnalysisHistory.session_id.in_(sids))                     .delete(synchronize_session=False)
            sess.query(VisitLog).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(TokenUsage).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(CrawlRecord).filter_by(user_id=user_id).delete(synchronize_session=False)
            # T23-P1（2026-11-22）：新表补齐（合规注销即抹除——此前这四张
            # 盈利/候选表注销后残留，PIPL 删除权不完整）
            sess.query(CandidateNote).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(ScriptCall).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(UserSubscription).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(SubscriptionPurchase).filter_by(user_id=user_id).delete(synchronize_session=False)

            # 4) 知识星球：先记星球 id（行删后再级联文件与 Milvus）
            planet_ids = [r[0] for r in sess.query(Planet.id).filter_by(user_id=user_id).all()]
            sess.query(PlanetJob).filter(PlanetJob.planet_id.in_(planet_ids))                 .delete(synchronize_session=False) if planet_ids else None
            sess.query(PlanetNote).filter(PlanetNote.planet_id.in_(planet_ids))                 .delete(synchronize_session=False) if planet_ids else None
            sess.query(PlanetMap).filter(PlanetMap.planet_id.in_(planet_ids))                 .delete(synchronize_session=False) if planet_ids else None
            sess.query(Planet).filter_by(user_id=user_id).delete(synchronize_session=False)
            summary["planets"] = len(planet_ids)

            # 5) 计划（plans/plan_steps/plan_runs 均带 user_id 冗余）
            sess.query(PlanRun).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(PlanStep).filter_by(user_id=user_id).delete(synchronize_session=False)
            sess.query(Plan).filter_by(user_id=user_id).delete(synchronize_session=False)

            # 6) 设备解绑（保留设备行，解除用户关联并停用）
            sess.query(AgentDevice).filter_by(user_id=user_id)                 .update({"user_id": None, "enabled": 0}, synchronize_session=False)

            # 7) 用户行
            user = sess.query(User).filter_by(id=user_id).first()
            if user:
                sess.delete(user)
            sess.commit()
        finally:
            sess.close()

        # 8) 磁盘文件（DB 提交后；失败不阻塞注销）
        root = root_path()
        import yuanai_core.memory_store as ms
        try:
            ms.clear(user_id)  # data/.yuan/{uid} 长期记忆
        except Exception:
            pass
        for sid in sids:
            shutil.rmtree(os.path.join(root, "data", "chat_images", sid),
                          ignore_errors=True)
        for pid in planet_ids:
            shutil.rmtree(os.path.join(root, "data", "planet", str(user_id), str(pid)),
                          ignore_errors=True)
        # 私有知识库目录（u{uid}_* 形态）
        try:
            aip = os.path.join(root, "data", "aiprompt")
            if os.path.isdir(aip):
                for name in os.listdir(aip):
                    if name.startswith(f"u{user_id}_"):
                        shutil.rmtree(os.path.join(aip, name), ignore_errors=True)
        except Exception:
            pass

        # 9) Milvus 向量（星球笔记 + 私有知识库 chunk）
        try:
            from api.v1.planet.store import deindex_map, _db as _planet_db
            pdb = _planet_db()
            for pid in planet_ids:
                try:
                    for m in pdb.list_maps(pid, user_id=user_id):
                        deindex_map(pdb, user_id, pid, m["id"])
                except Exception:
                    pass
        except Exception:
            pass
        try:
            from yuanai_core import rag
            rag.remove_user_chunks(user_id)
        except Exception:
            pass

        summary["user_id"] = user_id
        return summary


    # --------------------------------------------------------------------------
    # 项目工作台（T56，2026-12-09，迁移 0044）
    # --------------------------------------------------------------------------
    def create_project(self, user_id: int, name: str, description: str = "") -> dict:
        """创建项目（同用户同名=幂等返回已有，与机器侧 ensure_project 对齐——
        云端先建行、机器 mkdir 失败也不残留孤儿行，重复请求不重复建）。
        返回 {"ok": True, "project": {...}, "duplicate": bool} 或
        {"ok": False, "detail": ...}。"""
        name = (name or "").strip()[:64]
        if not name:
            return {"ok": False, "detail": "项目名不能为空"}
        if not user_id or not self.get_user_by_id(user_id):
            return {"ok": False, "detail": "用户不存在"}
        sess = self.Session()
        try:
            dup = sess.query(Project).filter(Project.user_id == user_id,
                                             Project.name == name).first()
            if dup:
                return {"ok": True, "project": _project_dict(dup), "duplicate": True}
            p = Project(user_id=user_id, name=name,
                        description=(description or "")[:2000])
            sess.add(p)
            sess.flush()
            sess.refresh(p)  # 取回服务器生成的 create_time
            result = {"ok": True, "project": _project_dict(p), "duplicate": False}
            sess.commit()
        except IntegrityError:
            sess.rollback()
            # 并发同建：唯一索引兜底，重复=幂等成功
            dup = sess.query(Project).filter(Project.user_id == user_id,
                                             Project.name == name).first()
            if dup:
                return {"ok": True, "project": _project_dict(dup), "duplicate": True}
            raise
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
        return result

    def list_projects(self, user_id: int, include_archived: bool = False) -> list:
        """项目列表（默认只出 active；按创建倒序=最近项目在前）"""
        sess = self.Session()
        try:
            q = sess.query(Project).filter(Project.user_id == user_id)
            if not include_archived:
                q = q.filter(Project.status == "active")
            rows = q.order_by(Project.id.desc()).all()
            return [_project_dict(r) for r in rows]
        finally:
            sess.close()

    def get_project(self, project_id: int, user_id: int = None) -> dict:
        """按 id 取项目（user_id 冗余校验防伪造他人 project_id）"""
        sess = self.Session()
        try:
            q = sess.query(Project).filter(Project.id == project_id)
            if user_id is not None:
                q = q.filter(Project.user_id == user_id)
            r = q.first()
            return _project_dict(r) if r else None
        finally:
            sess.close()

    def update_project(self, project_id: int, user_id: int, name: str = "",
                       description: str = "", status: str = "") -> dict:
        """更新项目（名称/简介/状态）；status 白名单 active/archived（软归档）。
        名称空串=不改；description 传空串=不改（首版不支持清空简介）。
        返回 {"ok": True, "project": {...}} 或 {"ok": False, "detail": ...}"""
        sess = self.Session()
        try:
            p = sess.query(Project).filter(Project.id == project_id,
                                           Project.user_id == user_id).first()
            if not p:
                return {"ok": False, "detail": "项目不存在"}
            if status:
                if status not in ("active", "archived"):
                    return {"ok": False, "detail": "状态不合法"}
                p.status = status
            if name:
                n = name.strip()[:64]
                if not n:
                    return {"ok": False, "detail": "项目名不能为空"}
                dup = sess.query(Project).filter(Project.user_id == user_id,
                                                 Project.name == n,
                                                 Project.id != project_id).first()
                if dup:
                    return {"ok": False, "detail": "已有同名项目"}
                p.name = n
            if description:
                p.description = description[:2000]
            sess.commit()
            result = {"ok": True, "project": _project_dict(p)}
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
        return result

    # --------------------------------------------------------------------------
    # 计划闭环（plans / plan_steps / plan_runs 事件溯源；2026-10-12）
    # --------------------------------------------------------------------------
    def create_plan(self, user_id: int, title: str, goal: str, steps: list,
                    session_id: str = "", device_id: str = "") -> dict:
        """建计划 + 步骤（事务一次提交，失败不留脏数据）。
        防重复：模型对同一次工具调用可能发两轮（LangGraph 双发事件），
        同用户 10 分钟内同标题同步骤视为重复 → 返回既有 id 不重复建。
        返回 {"ok": True, "plan_id": id, "duplicate": bool} 或 {"ok": False, "detail": ...}"""
        if not user_id or not self.get_user_by_id(user_id):
            return {"ok": False, "detail": "用户不存在"}
        if not isinstance(steps, list) or not (1 <= len(steps) <= 8):
            return {"ok": False, "detail": "步骤数须为 1-8"}
        sess = self.Session()
        try:
            from datetime import datetime, timedelta
            dup = sess.query(Plan).filter(
                Plan.user_id == user_id, Plan.title == (title or "")[:200],
                Plan.create_time >= datetime.now() - timedelta(minutes=10)
            ).order_by(Plan.id.desc()).first()
            if dup:
                old_steps = sess.query(PlanStep).filter(
                    PlanStep.plan_id == dup.id).order_by(PlanStep.step_no).all()
                same = (len(old_steps) == len(steps) and all(
                    old_steps[i].skill == str(steps[i].get("skill") or "analysis")
                    and old_steps[i].desc == str(steps[i].get("desc") or "")[:500]
                    and old_steps[i].script == str(steps[i].get("script") or "")[:64]
                    for i in range(len(steps))))
                if same:
                    return {"ok": True, "plan_id": dup.id, "duplicate": True}
            plan = Plan(user_id=user_id, session_id=session_id or "",
                        title=(title or "")[:200], goal=(goal or "")[:2000],
                        status="draft", device_id=device_id or "",
                        total_steps=len(steps))
            sess.add(plan)
            sess.flush()
            for i, s in enumerate(steps, 1):
                # T25 ①（2026-11-22）：depends_on 透传——显式列表序列化落库；
                # 空/缺省 → NULL（执行器按隐式依赖上一步处理，存量串行语义）
                deps = s.get("depends_on")
                deps_json = (json.dumps([int(d) for d in deps], ensure_ascii=False)
                             if isinstance(deps, list) and deps else None)
                sess.add(PlanStep(
                    plan_id=plan.id, user_id=user_id, step_no=i,
                    skill=s.get("skill", "analysis"),
                    script=str(s.get("script", ""))[:64],
                    desc=str(s.get("desc", ""))[:500],
                    params_json=json.dumps(s.get("params", {}) or {}, ensure_ascii=False),
                    depends_on=deps_json))
            sess.commit()
            plan_id = plan.id
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
        self.append_plan_run(plan_id, None, user_id, "created", "", "draft",
                             f"计划创建：{(title or '')[:60]}")
        return {"ok": True, "plan_id": plan_id}

    def list_plans(self, user_id: int, status: str = None, limit: int = 50) -> list:
        """计划卡列表（不含大字段）"""
        sess = self.Session()
        try:
            q = sess.query(Plan).filter(Plan.user_id == user_id)
            if status:
                q = q.filter(Plan.status == status)
            rows = q.order_by(Plan.id.desc()).limit(limit).all()
            return [{"id": r.id, "title": r.title or "", "status": r.status or "draft",
                     "progress": r.progress or 0, "total_steps": r.total_steps or 0,
                     "done_steps": r.done_steps or 0, "failed_steps": r.failed_steps or 0,
                     "message": r.message or "",
                     "create_time": str(r.create_time)[:19],
                     "update_time": str(r.update_time)[:19]} for r in rows]
        finally:
            sess.close()

    def get_plan(self, plan_id: int, user_id: int = None) -> dict:
        sess = self.Session()
        try:
            q = sess.query(Plan).filter(Plan.id == plan_id)
            if user_id is not None:
                q = q.filter(Plan.user_id == user_id)
            r = q.first()
            if not r:
                return None
            return {"id": r.id, "user_id": r.user_id, "session_id": r.session_id or "",
                    "title": r.title or "", "goal": r.goal or "", "status": r.status or "draft",
                    "device_id": r.device_id or "", "total_steps": r.total_steps or 0,
                    "done_steps": r.done_steps or 0, "failed_steps": r.failed_steps or 0,
                    "progress": r.progress or 0, "message": r.message or "",
                    "result_json": r.result_json or "", "error": r.error or "",
                    "create_time": str(r.create_time)[:19],
                    "update_time": str(r.update_time)[:19]}
        finally:
            sess.close()

    def get_plan_steps(self, plan_id: int, user_id: int = None) -> list:
        sess = self.Session()
        try:
            q = sess.query(PlanStep).filter(PlanStep.plan_id == plan_id)
            if user_id is not None:
                q = q.filter(PlanStep.user_id == user_id)
            rows = q.order_by(PlanStep.step_no).all()
            return [_plan_step_dict(r) for r in rows]
        finally:
            sess.close()

    def get_plan_step(self, step_id: int, user_id: int = None) -> dict:
        """按 step_id 取步骤（user_id 冗余校验防伪造他人 step_id）"""
        sess = self.Session()
        try:
            q = sess.query(PlanStep).filter(PlanStep.id == step_id)
            if user_id is not None:
                q = q.filter(PlanStep.user_id == user_id)
            r = q.first()
            return _plan_step_dict(r) if r else None
        finally:
            sess.close()

    def update_plan(self, plan_id: int, user_id: int, **fields) -> bool:
        """白名单 setattr 更新；越权返回 False"""
        sess = self.Session()
        try:
            p = sess.query(Plan).filter(Plan.id == plan_id, Plan.user_id == user_id).first()
            if not p:
                return False
            for k, v in fields.items():
                if hasattr(p, k):
                    setattr(p, k, v)
            sess.commit()
            return True
        finally:
            sess.close()

    def update_plan_step(self, step_id: int, user_id: int, **fields) -> bool:
        sess = self.Session()
        try:
            s = sess.query(PlanStep).filter(PlanStep.id == step_id,
                                            PlanStep.user_id == user_id).first()
            if not s:
                return False
            for k, v in fields.items():
                if hasattr(s, k):
                    setattr(s, k, v)
            sess.commit()
            return True
        finally:
            sess.close()

    def delete_plan_cascade(self, plan_id: int, user_id: int) -> bool:
        """删计划 + 步骤 + 事件（三段 DELETE）；仅非运行中可删（调用方判定）"""
        sess = self.Session()
        try:
            p = sess.query(Plan).filter(Plan.id == plan_id, Plan.user_id == user_id).first()
            if not p:
                return False
            if p.status in ("queued", "running"):
                return False
            sess.query(PlanRun).filter(PlanRun.plan_id == plan_id,
                                       PlanRun.user_id == user_id).delete()
            sess.query(PlanStep).filter(PlanStep.plan_id == plan_id,
                                        PlanStep.user_id == user_id).delete()
            sess.delete(p)
            sess.commit()
            return True
        finally:
            sess.close()

    def get_bound_device_last_seen(self, user_id: int):
        """该用户绑定设备的最新心跳时间（datetime；无绑定返回 None）。
        计划工具在线判定用（本地 Agent 直连路径没有云端内存 WS 表）"""
        sess = self.Session()
        try:
            from sqlalchemy import func as _func
            return sess.query(_func.max(AgentDevice.last_seen)).filter(
                AgentDevice.user_id == user_id).scalar()
        finally:
            sess.close()

    def has_running_plan(self, user_id: int) -> bool:
        sess = self.Session()
        try:
            return sess.query(Plan).filter(Plan.user_id == user_id,
                                           Plan.status.in_(("queued", "running"))).first() is not None
        finally:
            sess.close()

    def claim_ready_plan_steps(self, user_id: int, device_id: str,
                               max_steps: int = 3) -> list:
        """T25 ①（2026-11-22）：并行认领——认领该用户**依赖已满足**的 pending
        步骤（最多 max_steps 个），返回 [{"plan","step","prev"}, ...] 或 []。

        依赖判定：depends_on 显式 JSON（"[1,2]"）→ 前驱全部 done 才就绪；
        NULL/空串 → 隐式依赖上一步（存量串行语义）；显式 "[]" → 无依赖。
        同计划可并行（不再排除有 running 步骤的计划），单计划并行数受
        max_steps 约束；每个步骤独立 CAS（rowcount==1 才算抢到）。"""
        import json as _json
        sess = self.Session()
        try:
            claimed = []
            for _ in range(max_steps * 3):  # 候选循环上限（CAS 失败重找）
                cands = (sess.query(PlanStep).join(Plan, Plan.id == PlanStep.plan_id)
                         .filter(PlanStep.user_id == user_id,
                                 PlanStep.status == 'pending',
                                 Plan.status.in_(('queued', 'running')))
                         .order_by(PlanStep.plan_id, PlanStep.step_no)
                         .limit(40).all())
                # 依赖满足过滤：同计划 done 步骤号集合
                by_plan: dict = {}
                for c in cands:
                    if c.plan_id not in by_plan:
                        done_nos = {r[0] for r in sess.query(PlanStep.step_no).filter(
                            PlanStep.plan_id == c.plan_id,
                            PlanStep.status == 'done').all()}
                        by_plan[c.plan_id] = done_nos
                chosen = None
                for c in cands:
                    # 同计划已认领数（本批次内）控制：单计划并行 ≤ max_steps
                    if sum(1 for x in claimed
                           if x["step"].get("plan_id") == c.plan_id) >= max_steps:
                        continue
                    deps = self._step_depends_on(c)
                    if all(d in by_plan[c.plan_id] for d in deps):
                        chosen = c
                        break
                if chosen is None:
                    break
                n = sess.query(PlanStep).filter(
                    PlanStep.id == chosen.id, PlanStep.status == 'pending'
                ).update({
                    "status": "running", "claimed_at": func.now(),
                    "claimed_by": device_id or "",
                    "attempt": PlanStep.attempt + 1,
                    "started_at": func.coalesce(PlanStep.started_at, func.now()),
                    "progress": 0, "update_time": func.now(),
                }, synchronize_session=False)
                sess.commit()
                if n != 1:
                    continue  # 被别的设备抢走 → 找下一个候选
                sess.query(Plan).filter(Plan.id == chosen.plan_id,
                                        Plan.status == 'queued').update(
                    {"status": "running", "update_time": func.now()},
                    synchronize_session=False)
                sess.commit()
                self.append_plan_run(chosen.plan_id, chosen.id, user_id, "claimed",
                                     "pending", "running", "步骤认领（本机开始执行）",
                                     {"step_no": chosen.step_no, "skill": chosen.skill},
                                     device_id or "")
                plan = self.get_plan(chosen.plan_id, user_id)
                steps = self.get_plan_steps(chosen.plan_id, user_id)
                step = steps[chosen.step_no - 1] if len(steps) >= chosen.step_no else {
                    "id": chosen.id, "step_no": chosen.step_no, "plan_id": chosen.plan_id,
                    "skill": chosen.skill, "script": chosen.script, "desc": chosen.desc,
                    "params_json": chosen.params_json}
                prev = self._prev_step_summaries(chosen.plan_id, chosen.step_no, user_id)
                claimed.append({"plan": plan or {}, "step": step, "prev": prev or []})
                if len(claimed) >= max_steps:
                    break
            return claimed
        finally:
            sess.close()

    @staticmethod
    def _step_depends_on(step) -> list:
        """步骤依赖解析（T25 ①）：显式 JSON 列表；NULL/空串 → [step_no-1] 隐式
        依赖上一步（存量兼容）；显式空数组 → 无依赖"""
        import json as _json
        raw = (step.depends_on or "").strip()
        if raw:
            try:
                deps = _json.loads(raw)
                if isinstance(deps, list):
                    return [int(d) for d in deps if int(d) > 0]
            except (ValueError, TypeError):
                pass
        return [int(step.step_no) - 1] if int(step.step_no or 1) > 1 else []

    def claim_next_plan_step(self, user_id: int, device_id: str) -> dict:
        """CAS 原子认领该用户下一个 pending 步骤（只认领 queued/running 计划）。
        返回 {"plan":..., "step":..., "prev":[...]} 或 None（无事可做）。
        排他点：UPDATE ... WHERE status='pending'，rowcount==1 才算抢到。
        （T25 ① 后 pull 改走 claim_ready_plan_steps 并行版；本方法保留给
        严格串行场景与既有测试。）"""
        sess = self.Session()
        try:
            for _ in range(3):
                # 候选 = 该用户 queued/running 计划中最早的 pending 步骤。
                # 排除「已有步骤在跑」的计划：同计划严格串行（多设备同用户时
                # 不会出现第 2 步被别的设备抢跑）；ORDER BY plan_id, step_no
                # 保证同计划内按步序、计划间按创建先后。
                from sqlalchemy import select as _select
                running_plans = _select(PlanStep.plan_id).where(
                    PlanStep.user_id == user_id,
                    PlanStep.status == 'running').subquery()
                cand = sess.query(PlanStep).join(Plan, Plan.id == PlanStep.plan_id).filter(
                    PlanStep.user_id == user_id,
                    PlanStep.status == 'pending',
                    Plan.status.in_(('queued', 'running')),
                    ~PlanStep.plan_id.in_(running_plans),
                ).order_by(PlanStep.plan_id, PlanStep.step_no).first()
                if not cand:
                    return None
                # CAS：条件 UPDATE 保证并发下只有一个认领成功
                n = sess.query(PlanStep).filter(
                    PlanStep.id == cand.id, PlanStep.status == 'pending'
                ).update({
                    "status": "running", "claimed_at": func.now(),
                    "claimed_by": device_id or "",
                    "attempt": PlanStep.attempt + 1,
                    "started_at": func.coalesce(PlanStep.started_at, func.now()),
                    "progress": 0, "update_time": func.now(),
                }, synchronize_session=False)
                sess.commit()
                if n != 1:
                    continue  # 被别的设备抢走 → 找下一个候选
                # 首次认领推进计划状态（幂等：仅 queued 可迁移）
                sess.query(Plan).filter(Plan.id == cand.plan_id,
                                        Plan.status == 'queued').update(
                    {"status": "running", "update_time": func.now()},
                    synchronize_session=False)
                sess.commit()
                self.append_plan_run(cand.plan_id, cand.id, user_id, "claimed",
                                     "pending", "running", "步骤认领（本机开始执行）",
                                     {"step_no": cand.step_no, "skill": cand.skill},
                                     device_id or "")
                return {"plan": self.get_plan(cand.plan_id, user_id),
                        "step": self.get_plan_steps(cand.plan_id, user_id)[cand.step_no - 1],
                        "prev": self._prev_step_summaries(cand.plan_id, cand.step_no, user_id)}
        finally:
            sess.close()
        return None

    def _prev_step_summaries(self, plan_id: int, before_step_no: int, user_id: int) -> list:
        """前序已完成步骤的结果摘要（执行器 prompt 用，最多 3 条）"""
        sess = self.Session()
        try:
            rows = sess.query(PlanStep).filter(
                PlanStep.plan_id == plan_id, PlanStep.user_id == user_id,
                PlanStep.step_no < before_step_no, PlanStep.status == 'done'
            ).order_by(PlanStep.step_no).all()
            out = []
            for r in rows:
                summary = ""
                if r.result_json:
                    try:
                        summary = json.loads(r.result_json).get("text", "")[:200]
                    except Exception:
                        summary = str(r.result_json)[:200]
                out.append({"step_no": r.step_no, "desc": r.desc or "", "summary": summary})
            return out[-3:]
        finally:
            sess.close()

    def reset_stale_plan_claims(self, user_id: int, device_id: str = None,
                                timeout_s: int = 900) -> int:
        """看门狗：认领超时的 running 步骤重置回 pending（断点续跑）；返回重置数"""
        sess = self.Session()
        try:
            from datetime import datetime, timedelta
            cutoff = datetime.now() - timedelta(seconds=timeout_s)
            q = sess.query(PlanStep).filter(
                PlanStep.user_id == user_id, PlanStep.status == 'running',
                PlanStep.claimed_at.isnot(None), PlanStep.claimed_at < cutoff)
            if device_id:
                q = q.filter(PlanStep.claimed_by == device_id)
            rows = q.all()
            for r in rows:
                self.append_plan_run(r.plan_id, r.id, user_id, "watchdog_reset",
                                     "running", "pending",
                                     "执行超时，重置待重跑", {"attempt": r.attempt or 0},
                                     r.claimed_by or "")
                r.status = "pending"
                r.claimed_at = None
                r.claimed_by = ""
            sess.commit()
            return len(rows)
        finally:
            sess.close()

    def append_plan_run(self, plan_id: int, step_id, user_id: int, event: str,
                        status_from: str = "", status_to: str = "",
                        message: str = "", payload: dict = None,
                        device_id: str = "") -> int:
        """追加一条执行记录（append-only，绝不 UPDATE/DELETE）；返回 run id"""
        sess = self.Session()
        try:
            run = PlanRun(plan_id=plan_id, step_id=step_id, user_id=user_id,
                          event=event, status_from=status_from or "",
                          status_to=status_to or "", message=(message or "")[:500],
                          payload_json=json.dumps(payload, ensure_ascii=False)[:5000] if payload else None,
                          device_id=device_id or "")
            sess.add(run)
            sess.commit()
            return run.id
        finally:
            sess.close()

    def list_plan_runs(self, plan_id: int, user_id: int = None, limit: int = 100) -> list:
        sess = self.Session()
        try:
            q = sess.query(PlanRun).filter(PlanRun.plan_id == plan_id)
            if user_id is not None:
                q = q.filter(PlanRun.user_id == user_id)
            rows = q.order_by(PlanRun.id.desc()).limit(limit).all()
            out = []
            for r in rows:
                payload = {}
                if r.payload_json:
                    try:
                        payload = json.loads(r.payload_json)
                    except Exception:
                        pass
                out.append({"id": r.id, "step_id": r.step_id, "event": r.event,
                            "status_from": r.status_from or "", "status_to": r.status_to or "",
                            "message": r.message or "", "payload": payload,
                            "device_id": r.device_id or "",
                            "create_time": str(r.create_time)[:19]})
            return out
        finally:
            sess.close()

    def get_session_stats(self, session_id: str) -> dict:
        """会话消息条数 + 总字数（一次聚合查询，不加载正文）"""
        from sqlalchemy import func as _func
        sess = self.Session()
        try:
            cnt, total = sess.query(
                _func.count(AIChat.id), _func.coalesce(_func.sum(_func.length(AIChat.content)), 0)
            ).filter(AIChat.session_id == session_id).first()
            return {"msg_count": int(cnt or 0), "total_chars": int(total or 0)}
        finally:
            sess.close()

    def get_user_theme(self, user_id: int) -> str:
        """获取用户主题偏好"""
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            return (user.theme or '') if user else ''
        finally:
            sess.close()

    def update_user_theme(self, user_id: int, theme: str) -> bool:
        """更新用户主题偏好"""
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            if not user:
                return False
            user.theme = theme
            sess.commit()
            return True
        finally:
            sess.close()

    def update_display_name(self, user_id: int, display_name: str) -> bool:
        """更新用户显示名称"""
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            if not user:
                return False
            user.display_name = display_name.strip()
            sess.commit()
            return True
        finally:
            sess.close()

    def change_password(self, user_id: int, old_password: str, new_password: str) -> tuple:
        """修改密码，返回 (成功, 错误消息)。

        R1'（2026-11-06）两态：password_hash 为空（邮箱注册未设密码）→ 首次
        设置密码，old_password 忽略；已有密码 → 必须校验原密码。"""
        import bcrypt as _bcrypt
        sess = self.Session()
        try:
            user = sess.query(User).filter_by(id=user_id).first()
            if not user:
                return False, "用户不存在"
            if len(new_password) < 8:
                return False, "新密码至少 8 个字符"
            if user.password_hash:
                if not _bcrypt.checkpw(old_password.encode(), user.password_hash.encode()):
                    return False, "原密码错误"
            user.password_hash = _bcrypt.hashpw(new_password.encode(), _bcrypt.gensalt()).decode()
            # 2026-10-19 修复：改密后旧 JWT 全部继续有效（吊销机制未接上）——
            # token_version +1，携带旧 tv 的 token 立即失效
            user.token_version = (user.token_version or 0) + 1
            sess.commit()
            return True, ""
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 统计
    # --------------------------------------------------------------------------
    def get_stats(self) -> dict:
        """获取系统统计数据"""
        from sqlalchemy import func as sa_func
        sess = self.Session()
        try:
            # 用户统计
            user_count = sess.query(sa_func.count(User.id)).scalar() or 0

            # 会话统计
            session_count = sess.query(sa_func.count(ChatSession.id)).scalar() or 0
            msg_count = sess.query(sa_func.count(AIChat.id)).scalar() or 0
            avg_msgs = round(msg_count / session_count, 1) if session_count else 0

            # 每日消息量（近30天）
            from datetime import datetime, timedelta
            thirty_days_ago = datetime.utcnow() - timedelta(days=30)
            daily_rows = sess.query(
                sa_func.date(AIChat.create_time).label('day'),
                sa_func.count(AIChat.id).label('cnt'),
            ).filter(AIChat.create_time >= thirty_days_ago).group_by(sa_func.date(AIChat.create_time)).order_by('day').all()
            daily_messages = [{"date": str(r.day), "count": r.cnt} for r in daily_rows]

            # 任务图片统计
            task_image_count = sess.query(sa_func.count(TaskImage.id)).scalar() or 0

            # 扫描 data/ 下的 Excel/CSV 文件
            import os
            from utils.data_path import root_path
            data_dir = os.path.join(root_path(), 'data')
            excel_files = []
            for root_dir, dirs, files in os.walk(data_dir):
                for f in files:
                    if f.endswith(('.xlsx', '.xls', '.csv')):
                        fpath = os.path.join(root_dir, f)
                        rel = os.path.relpath(fpath, data_dir)
                        excel_files.append({
                            "name": rel,
                            "size_kb": round(os.path.getsize(fpath) / 1024, 1),
                        })

            # 图片缓存大小
            qimg_dir = os.path.join(root_path(), 'data', 'qimg')
            cache_size = 0
            if os.path.exists(qimg_dir):
                for f in os.listdir(qimg_dir):
                    fpath = os.path.join(qimg_dir, f)
                    if os.path.isdir(fpath):
                        for sub in os.listdir(fpath):
                            fp = os.path.join(fpath, sub)
                            if os.path.isfile(fp):
                                cache_size += os.path.getsize(fp)

            return {
                "users": user_count,
                "sessions": session_count,
                "messages": msg_count,
                "avg_messages_per_session": avg_msgs,
                "daily_messages": daily_messages,
                "task_images": task_image_count,
                "cache_size_mb": round(cache_size / 1024 / 1024, 2),
                "excel_files": excel_files,
            }
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 网站管理
    # --------------------------------------------------------------------------
    def get_websites(self) -> list:
        """获取网站列表"""
        sess = self.Session()
        try:
            rows = sess.query(Website).order_by(Website.sort_order, Website.id).all()
            return [{"id": r.id, "name": r.name, "url": r.url, "remark": r.remark or "", "sort_order": r.sort_order} for r in rows]
        finally:
            sess.close()

    def add_website(self, name: str, url: str, remark: str = "", sort_order: int = 0) -> dict:
        """添加网站"""
        sess = self.Session()
        try:
            existing = sess.query(Website).filter_by(name=name).first()
            if existing:
                return {"error": "网站名称已存在"}
            w = Website(name=name, url=url, remark=remark, sort_order=sort_order)
            sess.add(w)
            sess.commit()
            return {"id": w.id, "name": w.name}
        finally:
            sess.close()

    def update_website(self, wid: int, name: str = None, url: str = None, remark: str = None, sort_order: int = None) -> bool:
        """修改网站"""
        sess = self.Session()
        try:
            w = sess.query(Website).filter_by(id=wid).first()
            if not w:
                return False
            if name is not None:
                w.name = name
            if url is not None:
                w.url = url
            if remark is not None:
                w.remark = remark
            if sort_order is not None:
                w.sort_order = sort_order
            sess.commit()
            return True
        finally:
            sess.close()

    def delete_website(self, wid: int) -> bool:
        """删除网站"""
        sess = self.Session()
        try:
            w = sess.query(Website).filter_by(id=wid).first()
            if not w:
                return False
            sess.delete(w)
            sess.commit()
            return True
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 爬取记录管理
    # --------------------------------------------------------------------------
    def save_crawl_record(self, url: str, retype: str, file_path: str, preview: str, result_length: int, user_id: int = None) -> dict:
        """保存一条爬取记录，自动查重"""
        sess = self.Session()
        try:
            existing = sess.query(CrawlRecord).filter_by(url=url, user_id=user_id).first()
            if existing:
                # 删除旧文件
                import os
                if existing.file_path and os.path.exists(existing.file_path):
                    try:
                        os.remove(existing.file_path)
                    except Exception:
                        pass
                existing.file_path = file_path
                existing.preview = preview[:2000]
                existing.result_length = result_length
                existing.retype = retype
                sess.commit()
                return {"id": existing.id, "url": url, "duplicate": True}
            r = CrawlRecord(url=url, retype=retype, file_path=file_path, preview=preview[:2000], result_length=result_length, user_id=user_id)
            sess.add(r)
            sess.commit()
            return {"id": r.id, "url": url, "duplicate": False}
        finally:
            sess.close()

    def get_crawl_records(self, user_id: int = None, page: int = 1, limit: int = 20) -> tuple:
        """获取爬取记录列表，返回 (records, total)"""
        sess = self.Session()
        try:
            q = sess.query(CrawlRecord)
            if user_id is not None:
                q = q.filter(CrawlRecord.user_id == user_id)
            total = q.count()
            rows = q.order_by(CrawlRecord.id.desc()).offset((page - 1) * limit).limit(limit).all()
            records = [{
                "id": r.id, "url": r.url, "retype": r.retype,
                "file_path": r.file_path, "preview": r.preview,
                "result_length": r.result_length,
                "parsed_title": r.parsed_title,
                "create_time": str(r.create_time)[:19] if r.create_time else "",
            } for r in rows]
            return records, total
        finally:
            sess.close()

    def get_crawl_record(self, rid: int) -> dict:
        """获取单条爬取记录"""
        sess = self.Session()
        try:
            r = sess.query(CrawlRecord).filter_by(id=rid).first()
            if not r:
                return None
            return {"id": r.id, "url": r.url, "retype": r.retype, "file_path": r.file_path,
                    "preview": r.preview, "result_length": r.result_length,
                    "parsed_title": r.parsed_title, "parsed_text": r.parsed_text, "parsed_links": r.parsed_links,
                    "user_id": r.user_id,
                    "create_time": str(r.create_time)[:19] if r.create_time else ""}
        finally:
            sess.close()

    def save_parsed_data(self, rid: int, title: str, text: str, links: list) -> bool:
        """保存解析结果到爬取记录"""
        sess = self.Session()
        try:
            import json
            r = sess.query(CrawlRecord).filter_by(id=rid).first()
            if not r:
                return False
            r.parsed_title = title[:500]
            r.parsed_text = text[:50000]
            r.parsed_links = json.dumps(links, ensure_ascii=False)[:5000]
            sess.commit()
            return True
        finally:
            sess.close()

    def delete_crawl_record(self, rid: int) -> bool:
        """删除爬取记录及关联文件"""
        sess = self.Session()
        try:
            r = sess.query(CrawlRecord).filter_by(id=rid).first()
            if not r:
                return False
            # 删除关联文件
            if r.file_path:
                import os
                try:
                    if os.path.exists(r.file_path):
                        os.remove(r.file_path)
                except Exception:
                    pass
            sess.delete(r)
            sess.commit()
            return True
        finally:
            sess.close()


    # --------------------------------------------------------------------------
    # 数据集管理
    # --------------------------------------------------------------------------
    def add_dataset(self, name: str, file_path: str, file_type: str, file_size: int,
                    row_count: int, columns_info: list, preview_rows: list, source: str = 'upload',
                    user_id: int = None) -> int:
        """添加数据集记录，返回 id"""
        import json
        sess = self.Session()
        try:
            ds = Dataset(
                name=name, file_path=file_path, file_type=file_type,
                file_size=file_size, row_count=row_count,
                columns_info=json.dumps(columns_info, ensure_ascii=False),
                preview_rows=json.dumps(preview_rows, ensure_ascii=False),
                source=source, user_id=user_id,
            )
            sess.add(ds)
            sess.commit()
            return ds.id
        finally:
            sess.close()

    def ensure_builtin_dataset(self) -> int:
        """T43-C3 幂等 seed：内置数据集「元素周期表」（source='builtin'，user_id=NULL 全员可见）。

        源=仓库 vendored api/v1/elements_data.csv（scripts/build_elements_data.py 生成）
        → 复制到 data/datasets/elements_118.csv 后建行（path 必须落 DATASETS_DIR，
        否则 /data/analyze 的 _safe_dataset_path 拦截）。行已存在直接返回 id 不覆盖
        （各机器 seed 用自己的本地文件）。源文件缺失返回 0 不抛异常（seed 失败可感知
        但不断 API 启动）。"""
        sess = self.Session()
        try:
            r = sess.query(Dataset).filter_by(source="builtin").first()
            if r:
                return r.id
        finally:
            sess.close()
        import shutil
        import sys as _sys
        src = None
        meipass = getattr(_sys, "_MEIPASS", None)
        if meipass:
            cand = os.path.join(meipass, "api", "v1", "elements_data.csv")
            if os.path.isfile(cand):
                src = cand
        if not src:
            cand = os.path.join(root_path(), "api", "v1", "elements_data.csv")
            if os.path.isfile(cand):
                src = cand
        if not src:
            logger.warning("builtin dataset seed skipped: api/v1/elements_data.csv missing")
            return 0
        dst_dir = os.path.join(root_path(), "data", "datasets")
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, "elements_118.csv")
        shutil.copyfile(src, dst)
        columns_info, preview_rows, row_count = [], [], 0
        try:
            import pandas as pd
            df = pd.read_csv(dst)
            row_count = len(df)
            columns_info = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
            preview_rows = json.loads(df.head(5).fillna("").to_json(orient="records", date_format="iso"))
        except Exception as e:
            logger.warning("builtin dataset preview parse failed: %s", e)
        ds_id = self.add_dataset(
            name="元素周期表（内置）", file_path=dst, file_type="csv",
            file_size=os.path.getsize(dst), row_count=row_count,
            columns_info=columns_info, preview_rows=preview_rows,
            source="builtin", user_id=None,
        )
        logger.info("builtin dataset seeded: id=%s rows=%s", ds_id, row_count)
        return ds_id

    def get_datasets(self, user_id: int = None) -> list:
        """获取数据集列表，user_id=None 则返回全部（admin）。

        T43-C3：普通用户额外可见内置数据集（source='builtin'，user_id=NULL 全员共享）。"""
        sess = self.Session()
        try:
            q = sess.query(Dataset)
            if user_id is not None:
                q = q.filter(or_(Dataset.user_id == user_id, Dataset.source == 'builtin'))
            rows = q.order_by(Dataset.create_time.desc()).all()
            datasets = []
            for r in rows:
                columns_info = _json_loads_lenient(r.columns_info) if r.columns_info else []
                if not isinstance(columns_info, list):
                    columns_info = []
                datasets.append({
                    "id": r.id, "name": r.name, "file_type": r.file_type,
                    "file_size": r.file_size, "row_count": r.row_count,
                    "columns": columns_info,
                    "source": r.source,
                    "create_time": str(r.create_time)[:19] if r.create_time else "",
                })
            return datasets
        finally:
            sess.close()

    def get_dataset(self, ds_id: int) -> dict:
        """获取单个数据集详情（含预览数据）"""
        sess = self.Session()
        try:
            r = sess.query(Dataset).filter_by(id=ds_id).first()
            if not r:
                return None
            columns_info = _json_loads_lenient(r.columns_info) if r.columns_info else []
            if not isinstance(columns_info, list):
                columns_info = []
            preview_rows = _json_loads_lenient(r.preview_rows) if r.preview_rows else []
            if not isinstance(preview_rows, list):
                preview_rows = []
            return {
                "id": r.id, "name": r.name, "file_type": r.file_type,
                "file_path": r.file_path, "file_size": r.file_size,
                "row_count": r.row_count,
                "columns": columns_info, "preview_rows": preview_rows,
                "source": r.source, "user_id": r.user_id,
                "create_time": str(r.create_time)[:19] if r.create_time else "",
            }
        finally:
            sess.close()

    def delete_dataset(self, ds_id: int, user_id: int = None) -> bool:
        """删除数据集记录及文件，user_id 非 None 时校验所有权

        T43-C3：内置数据集（source='builtin'）不可删（管理员也不行）。"""
        sess = self.Session()
        try:
            q = sess.query(Dataset).filter_by(id=ds_id)
            if user_id is not None:
                q = q.filter(Dataset.user_id == user_id)
            r = q.first()
            if not r:
                return False
            if r.source == 'builtin':
                return False
            if r.file_path and os.path.exists(r.file_path):
                try:
                    os.remove(r.file_path)
                except Exception:
                    pass
            sess.delete(r)
            sess.commit()
            return True
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # 知识星球（星球 / 导图 / 笔记 / 任务）
    # --------------------------------------------------------------------------
    def create_planet(self, user_id: int, name: str, description: str = "", sort_order: int = 0) -> dict:
        """创建星球，返回 {id, name}"""
        sess = self.Session()
        try:
            p = Planet(user_id=user_id, name=name, description=description, sort_order=sort_order)
            sess.add(p)
            sess.commit()
            return {"id": p.id, "name": p.name}
        finally:
            sess.close()

    def list_planets(self, user_id: int) -> list:
        """我的星球列表（按 sort_order 升序，同序按创建时间）"""
        sess = self.Session()
        try:
            rows = sess.query(Planet).filter_by(user_id=user_id) \
                .order_by(Planet.sort_order, Planet.id).all()
            return [{"id": r.id, "name": r.name, "description": r.description or "",
                     "map_count": r.map_count, "note_count": r.note_count,
                     "create_time": str(r.create_time)[:19] if r.create_time else ""} for r in rows]
        finally:
            sess.close()

    def get_planet(self, pid: int, user_id: int = None) -> dict:
        sess = self.Session()
        try:
            q = sess.query(Planet).filter_by(id=pid)
            if user_id is not None:
                q = q.filter_by(user_id=user_id)
            r = q.first()
            if not r:
                return None
            return {"id": r.id, "name": r.name, "description": r.description or "",
                    "map_count": r.map_count, "note_count": r.note_count}
        finally:
            sess.close()

    def update_planet(self, pid: int, user_id: int, name: str = None, description: str = None,
                      sort_order: int = None) -> bool:
        sess = self.Session()
        try:
            r = sess.query(Planet).filter_by(id=pid, user_id=user_id).first()
            if not r:
                return False
            if name is not None:
                r.name = name
            if description is not None:
                r.description = description
            if sort_order is not None:
                r.sort_order = sort_order
            sess.commit()
            return True
        finally:
            sess.close()

    def delete_planet(self, pid: int, user_id: int) -> bool:
        """删星球（DB 行级联；文件目录与 Milvus 由 store 层负责）"""
        sess = self.Session()
        try:
            r = sess.query(Planet).filter_by(id=pid, user_id=user_id).first()
            if not r:
                return False
            sess.query(PlanetMap).filter_by(planet_id=pid).delete()
            sess.query(PlanetNote).filter_by(planet_id=pid).delete()
            sess.query(PlanetJob).filter_by(planet_id=pid).delete()
            sess.delete(r)
            sess.commit()
            return True
        finally:
            sess.close()

    def add_map(self, user_id: int, planet_id: int, title: str, source_format: str,
                origin_filename: str, dir_path: str, node_count: int, max_depth: int,
                quality: str, warnings: list) -> int:
        sess = self.Session()
        try:
            m = PlanetMap(user_id=user_id, planet_id=planet_id, title=title,
                          source_format=source_format, origin_filename=origin_filename,
                          dir_path=dir_path, node_count=node_count, max_depth=max_depth,
                          quality=quality, warnings=json.dumps(warnings, ensure_ascii=False))
            sess.add(m)
            sess.commit()
            self._refresh_planet_counts(sess, planet_id)
            return m.id
        finally:
            sess.close()

    def get_map(self, mid: int, user_id: int = None) -> dict:
        sess = self.Session()
        try:
            q = sess.query(PlanetMap).filter_by(id=mid)
            if user_id is not None:
                q = q.filter_by(user_id=user_id)
            r = q.first()
            if not r:
                return None
            try:
                warnings = json.loads(r.warnings) if r.warnings else []
            except Exception:
                warnings = []
            return {"id": r.id, "planet_id": r.planet_id, "user_id": r.user_id, "title": r.title,
                    "source_format": r.source_format, "origin_filename": r.origin_filename,
                    "dir_path": r.dir_path, "node_count": r.node_count, "max_depth": r.max_depth,
                    "quality": r.quality, "warnings": warnings, "note_id": r.note_id,
                    "status": r.status, "error": r.error or "",
                    "create_time": str(r.create_time)[:19] if r.create_time else ""}
        finally:
            sess.close()

    def list_maps(self, planet_id: int, user_id: int = None) -> list:
        sess = self.Session()
        try:
            q = sess.query(PlanetMap).filter_by(planet_id=planet_id)
            if user_id is not None:
                q = q.filter_by(user_id=user_id)
            rows = q.order_by(PlanetMap.id.desc()).all()
            out = []
            for r in rows:
                try:
                    warnings = json.loads(r.warnings) if r.warnings else []
                except Exception:
                    warnings = []
                out.append({"id": r.id, "planet_id": r.planet_id, "title": r.title,
                            "source_format": r.source_format, "node_count": r.node_count,
                            "max_depth": r.max_depth, "quality": r.quality, "warnings": warnings,
                            "note_id": r.note_id, "status": r.status, "error": r.error or "",
                            "create_time": str(r.create_time)[:19] if r.create_time else ""})
            return out
        finally:
            sess.close()

    def update_map(self, mid: int, user_id: int, **fields) -> bool:
        sess = self.Session()
        try:
            r = sess.query(PlanetMap).filter_by(id=mid, user_id=user_id).first()
            if not r:
                return False
            for k, v in fields.items():
                if hasattr(r, k):
                    setattr(r, k, v)
            sess.commit()
            return True
        finally:
            sess.close()

    def delete_map(self, mid: int, user_id: int) -> dict:
        """删导图行，返回 {planet_id} 供 store 层清目录与索引；不存在返回 None"""
        sess = self.Session()
        try:
            r = sess.query(PlanetMap).filter_by(id=mid, user_id=user_id).first()
            if not r:
                return None
            planet_id = r.planet_id
            sess.query(PlanetNote).filter_by(map_id=mid).delete()
            sess.query(PlanetJob).filter_by(map_id=mid).delete()
            sess.delete(r)
            sess.commit()
            self._refresh_planet_counts(sess, planet_id)
            return {"planet_id": planet_id}
        finally:
            sess.close()

    def add_note(self, user_id: int, planet_id: int, map_id: int, title: str, content: str,
                 source: str = "user", model: str = "", summary: str = "") -> int:
        from yuanai_core.pure.vault_note import note_body_hash
        sess = self.Session()
        try:
            n = PlanetNote(user_id=user_id, planet_id=planet_id, map_id=map_id, title=title,
                           content=content, source=source, model=model, summary=summary,
                           word_count=len(content),
                           content_hash=note_body_hash(content, map_id or 0))
            sess.add(n)
            sess.commit()
            if map_id:
                sess.query(PlanetMap).filter_by(id=map_id).update({"note_id": n.id, "status": "ready"})
                sess.commit()
            self._refresh_planet_counts(sess, planet_id)
            return n.id
        finally:
            sess.close()

    def get_note(self, nid: int, user_id: int = None) -> dict:
        sess = self.Session()
        try:
            q = sess.query(PlanetNote).filter_by(id=nid)
            if user_id is not None:
                q = q.filter_by(user_id=user_id)
            r = q.first()
            if not r:
                return None
            return {"id": r.id, "planet_id": r.planet_id, "map_id": r.map_id, "title": r.title,
                    "content": r.content or "", "summary": r.summary or "", "source": r.source,
                    "model": r.model, "word_count": r.word_count,
                    "tags": r.tags or "", "verified": bool(r.verified),
                    "verified_at": str(r.verified_at)[:19] if r.verified_at else "",
                    "ai_fields_hash": r.ai_fields_hash or "",
                    "create_time": str(r.create_time)[:19] if r.create_time else "",
                    "update_time": str(r.update_time)[:19] if r.update_time else ""}
        finally:
            sess.close()

    def list_notes(self, user_id: int, planet_id: int = None, map_id: int = None) -> list:
        """笔记列表（不含正文，仅标题/摘要/字数）"""
        sess = self.Session()
        try:
            q = sess.query(PlanetNote).filter_by(user_id=user_id)
            if planet_id is not None:
                q = q.filter_by(planet_id=planet_id)
            if map_id is not None:
                q = q.filter_by(map_id=map_id)
            rows = q.order_by(PlanetNote.id.desc()).all()
            return [{"id": r.id, "planet_id": r.planet_id, "map_id": r.map_id, "title": r.title,
                     "summary": r.summary or "", "source": r.source, "word_count": r.word_count,
                     "tags": r.tags or "", "verified": bool(r.verified),
                     "update_time": str(r.update_time)[:19] if r.update_time else ""} for r in rows]
        finally:
            sess.close()

    def find_note_by_title(self, user_id: int, title: str) -> dict:
        """按标题精确查找本人笔记（T37-C5 wiki 链接解析；同名多篇取最新）"""
        sess = self.Session()
        try:
            r = (sess.query(PlanetNote).filter_by(user_id=user_id, title=title)
                 .order_by(PlanetNote.id.desc()).first())
            if not r:
                return None
            return {"id": r.id, "planet_id": r.planet_id, "map_id": r.map_id, "title": r.title}
        finally:
            sess.close()

    def backlink_notes(self, user_id: int, nid: int, title: str) -> list:
        """反向链接（T37-C5）：正文含 [[标题]] 的本人其他笔记（不含自身；
        %/_ 转义防 LIKE 通配误配）"""
        sess = self.Session()
        try:
            esc = title.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pat = f"%[[{esc}]]%"
            rows = (sess.query(PlanetNote)
                    .filter(PlanetNote.user_id == user_id,
                            PlanetNote.id != nid,
                            PlanetNote.content.like(pat, escape="\\"))
                    .order_by(PlanetNote.id.desc()).all())
            return [{"id": r.id, "planet_id": r.planet_id, "map_id": r.map_id,
                     "title": r.title} for r in rows]
        finally:
            sess.close()

    def update_note(self, nid: int, user_id: int, content: str = None, title: str = None,
                    summary: str = None, source: str = None) -> bool:
        from yuanai_core.pure.vault_note import note_body_hash
        sess = self.Session()
        try:
            r = sess.query(PlanetNote).filter_by(id=nid, user_id=user_id).first()
            if not r:
                return False
            if content is not None:
                r.content = content
                r.word_count = len(content)
                r.content_hash = note_body_hash(content, r.map_id or 0)
            if title is not None:
                r.title = title
            if summary is not None:
                r.summary = summary
            if source is not None:
                r.source = source
            sess.commit()
            return True
        finally:
            sess.close()

    # ===================== 笔记 AI 字段 + 复审徽章（0040，知识星球 P2） =====================

    def set_note_ai_fields(self, nid: int, user_id: int, summary: str, tags: str,
                           content_hash: str) -> bool:
        """AI 字段写入（摘要/标签 + 源变哈希锚点）；归属校验；失败静默"""
        sess = self.Session()
        try:
            r = sess.query(PlanetNote).filter_by(id=nid, user_id=user_id).first()
            if not r:
                return False
            r.summary = str(summary or "")[:500]
            r.tags = str(tags or "")[:200]
            r.ai_fields_hash = str(content_hash or "")[:64]
            sess.commit()
            return True
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return False
        finally:
            sess.close()

    def verify_note(self, nid: int, user_id: int, verified: bool) -> dict:
        """复审徽章：人确认/撤销「已验证」；返回最新状态（归属校验）。
        T23-P1（2026-11-22）：verified_at 改北京墙钟——func.now() 是服务器
        UTC 时钟，显示早 8 小时。"""
        sess = self.Session()
        try:
            from yuanai_core.pure.beijing_time import beijing_now
            r = sess.query(PlanetNote).filter_by(id=nid, user_id=user_id).first()
            if not r:
                return None
            r.verified = bool(verified)
            r.verified_at = beijing_now() if verified else None
            sess.commit()
            return {"verified": bool(r.verified), "verified_at": r.verified_at}
        finally:
            sess.close()

    # --------------------------------------------------------------------------
    # vault 同步专用读接口
    # --------------------------------------------------------------------------
    def list_notes_index(self, user_id: int) -> list:
        """笔记索引（不含正文）：id/map_id/title/content_hash/update_time + 星球名（tags 用）。
        content_hash 空 = 存量未回填 → 现算（读一次正文，兼容先发代码后迁移）。"""
        from yuanai_core.pure.vault_note import note_body_hash
        sess = self.Session()
        try:
            rows = (sess.query(PlanetNote, Planet.name)
                    .outerjoin(Planet, Planet.id == PlanetNote.planet_id)
                    .filter(PlanetNote.user_id == user_id)
                    .order_by(PlanetNote.id).all())
            out = []
            for r, planet_name in rows:
                h = r.content_hash or ""
                if not h and r.content:
                    h = note_body_hash(r.content, r.map_id or 0)
                out.append({"id": r.id, "map_id": r.map_id or 0, "title": r.title,
                            "planet": planet_name or "收件箱",
                            "content_hash": h, "source": r.source,
                            "update_time": str(r.update_time)[:19] if r.update_time else ""})
            return out
        finally:
            sess.close()

    def get_notes_content(self, user_id: int, nids: list) -> list:
        """批量取正文（pull content 用；无正文内容返回 content='' 而非缺行）"""
        sess = self.Session()
        try:
            rows = sess.query(PlanetNote).filter(
                PlanetNote.user_id == user_id, PlanetNote.id.in_(nids)).all()
            found = {r.id: r for r in rows}
            return [{"id": nid, "title": found[nid].title,
                     "content": found[nid].content or "",
                     "map_id": found[nid].map_id or 0,
                     "content_hash": found[nid].content_hash or ""}
                    for nid in nids if nid in found]
        finally:
            sess.close()

    def find_note_by_map(self, user_id: int, map_id: int):
        """按 map_id 找笔记（vault 锚点 map_id 反查云端行）"""
        sess = self.Session()
        try:
            r = sess.query(PlanetNote).filter_by(user_id=user_id, map_id=map_id).first()
            if not r:
                return None
            return {"id": r.id, "planet_id": r.planet_id, "map_id": r.map_id or 0,
                    "title": r.title, "content": r.content or "",
                    "content_hash": r.content_hash or "", "source": r.source}
        finally:
            sess.close()

    def delete_note(self, nid: int, user_id: int) -> dict:
        """删笔记行，返回 {planet_id, map_id} 供索引清理；不存在返回 None"""
        sess = self.Session()
        try:
            r = sess.query(PlanetNote).filter_by(id=nid, user_id=user_id).first()
            if not r:
                return None
            planet_id, map_id = r.planet_id, r.map_id
            sess.delete(r)
            if map_id:
                sess.query(PlanetMap).filter_by(id=map_id).update({"note_id": None})
            sess.commit()
            self._refresh_planet_counts(sess, planet_id)
            return {"planet_id": planet_id, "map_id": map_id}
        finally:
            sess.close()

    def create_job(self, user_id: int, job_type: str, planet_id: int = None, map_id: int = None) -> int:
        sess = self.Session()
        try:
            j = PlanetJob(user_id=user_id, job_type=job_type, planet_id=planet_id, map_id=map_id,
                          status="pending", progress=0)
            sess.add(j)
            sess.commit()
            return j.id
        finally:
            sess.close()

    def get_job(self, jid: int, user_id: int = None) -> dict:
        sess = self.Session()
        try:
            q = sess.query(PlanetJob).filter_by(id=jid)
            if user_id is not None:
                q = q.filter_by(user_id=user_id)
            r = q.first()
            if not r:
                return None
            return {"id": r.id, "job_type": r.job_type, "status": r.status, "progress": r.progress,
                    "total_steps": r.total_steps, "done_steps": r.done_steps,
                    "message": r.message or "", "error": r.error or "",
                    "result_json": r.result_json or "",
                    "planet_id": r.planet_id, "map_id": r.map_id,
                    "update_time": str(r.update_time)[:19] if r.update_time else ""}
        finally:
            sess.close()

    def update_job(self, jid: int, user_id: int, **fields) -> bool:
        sess = self.Session()
        try:
            r = sess.query(PlanetJob).filter_by(id=jid, user_id=user_id).first()
            if not r:
                return False
            for k, v in fields.items():
                if hasattr(r, k):
                    setattr(r, k, v)
            sess.commit()
            return True
        finally:
            sess.close()

    def has_running_job(self, user_id: int, job_type: str) -> bool:
        sess = self.Session()
        try:
            return sess.query(PlanetJob).filter_by(user_id=user_id, job_type=job_type,
                                                   status="running").count() > 0
        finally:
            sess.close()

    def _refresh_planet_counts(self, sess, planet_id: int):
        """重算星球的 map/note 冗余计数（写入后调用）"""
        from sqlalchemy import func as sa_func
        map_count = sess.query(sa_func.count(PlanetMap.id)).filter_by(planet_id=planet_id).scalar() or 0
        note_count = sess.query(sa_func.count(PlanetNote.id)).filter_by(planet_id=planet_id).scalar() or 0
        sess.query(Planet).filter_by(id=planet_id).update({"map_count": map_count, "note_count": note_count})
        sess.commit()

    # ===================== 简易键值存储（审计反馈等） =====================

    def set_state(self, key: str, value: dict) -> None:
        """保存键值对状态（JSON 文件存储，跨 Agent 重启持久化）"""
        import json as _json
        import os as _os
        import threading as _threading
        _lock = getattr(self, '_state_lock', None)
        if _lock is None:
            _lock = _threading.Lock()
            self._state_lock = _lock
        with _lock:
            try:
                state_file = _os.path.join(
                    _os.path.dirname(_os.path.dirname(__file__)), 'data', 'agent_state.json'
                )
                _os.makedirs(_os.path.dirname(state_file), exist_ok=True)
                data = {}
                if _os.path.exists(state_file):
                    with open(state_file, 'r', encoding='utf-8') as f:
                        data = _json.load(f)
                data[key] = value
                with open(state_file, 'w', encoding='utf-8') as f:
                    _json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.warning("set_state 失败 key=%s: %s", key, e)

    def get_state(self, key: str) -> dict | None:
        """读取键值对状态"""
        import json as _json
        import os as _os
        try:
            state_file = _os.path.join(
                _os.path.dirname(_os.path.dirname(__file__)), 'data', 'agent_state.json'
            )
            if not _os.path.exists(state_file):
                return None
            with open(state_file, 'r', encoding='utf-8') as f:
                data = _json.load(f)
            return data.get(key)
        except Exception as e:
            logger.warning("get_state 失败 key=%s: %s", key, e)
            return None

    def get_all_states(self) -> dict:
        """读取全部键值对状态"""
        import json as _json
        import os as _os
        try:
            state_file = _os.path.join(
                _os.path.dirname(_os.path.dirname(__file__)), 'data', 'agent_state.json'
            )
            if not _os.path.exists(state_file):
                return {}
            with open(state_file, 'r', encoding='utf-8') as f:
                return _json.load(f)
        except Exception as e:
            logger.warning("get_all_states 失败: %s", e)
            return {}

    # --------------------------------------------------------------------------
    # Token 用量统计（支付与金融分析）
    # --------------------------------------------------------------------------
    def record_visit(self, path: str, ip: str, user_agent: str, user_id: int = 0) -> None:
        """记录一次页面访问（用户维度分析数据源；游客 user_id=0）"""
        sess = self.Session()
        try:
            sess.add(VisitLog(path=path[:200], ip=ip[:64],
                              user_agent=user_agent[:300], user_id=user_id or 0))
            sess.commit()
        finally:
            sess.close()

    def query_visit_analytics(self, days: int = 30) -> dict:
        """用户行为分析（指标体系 L1-L3）：
        - overview: 今日/近N天 PV、UV（按 IP 去重）、登录用户 PV 占比 + 角色分布
        - pages: 页面访问排行（path → PV/UV/登录PV）
        - daily: 近 N 天 PV/UV 趋势
        - users: 活跃用户排行（用户名/角色/访问次数/访问天数/会话数/消息数/最后活跃）
        - segments: 活跃分层（高活≥15天/中活7-14/低活1-6/流失0，近30天口径）

        口径（2026-11-19 用户拍板）：admin 用户不参与用户维度统计——登录 UV/
        登录 PV/活跃排行/会话消息/分层全部排除 admin；PV/UV 是站点 IP 流量
        口径保持全量（站长自己的访问也是真实流量）。"""
        from sqlalchemy import func as _func, distinct, text as _text, case as _case
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")
            today = _text("CURDATE()")

            # 登录用户口径（排除 admin，2026-11-19）：JOIN users 按角色过滤
            _login_filter = (VisitLog.user_id == User.id, User.role != "admin")

            # 今日
            t_pv, t_uv, t_login = sess.query(
                _func.count(VisitLog.id),
                _func.count(distinct(VisitLog.ip)),
                _func.count(VisitLog.id),
            ).filter(VisitLog.create_time >= today).first()
            t_login_uv = sess.query(_func.count(distinct(VisitLog.user_id))).join(
                User, _login_filter[0]).filter(
                VisitLog.create_time >= today, VisitLog.user_id > 0,
                _login_filter[1]).first()[0] or 0
            # 近 N 天
            n_pv, n_uv, n_login = sess.query(
                _func.count(VisitLog.id),
                _func.count(distinct(VisitLog.ip)),
                _func.count(VisitLog.id),
            ).filter(VisitLog.create_time >= since).first()
            n_login_uv = sess.query(_func.count(distinct(VisitLog.user_id))).join(
                User, _login_filter[0]).filter(
                VisitLog.create_time >= since, VisitLog.user_id > 0,
                _login_filter[1]).first()[0] or 0
            # 登录 PV（占比分母），同样排除 admin
            n_login_pv = sess.query(_func.count(VisitLog.id)).join(
                User, _login_filter[0]).filter(
                VisitLog.create_time >= since, VisitLog.user_id > 0,
                _login_filter[1]).first()[0] or 0

            # 角色分布（2026-11-19 用户拍板「按角色分类」）：
            # total = 全部账号按角色；active = 近 N 天有访问的账号按角色
            role_total = {r: int(c or 0) for r, c in sess.query(
                User.role, _func.count(User.id)).group_by(User.role).all()}
            role_active = {r: int(c or 0) for r, c in sess.query(
                User.role, _func.count(distinct(VisitLog.user_id)))
                .join(User, _login_filter[0])
                .filter(VisitLog.user_id > 0, VisitLog.create_time >= since)
                .group_by(User.role).all()}

            overview = {
                "today": {"pv": int(t_pv or 0), "uv": int(t_uv or 0),
                          "login_uv": int(t_login_uv)},
                "period": {"pv": int(n_pv or 0), "uv": int(n_uv or 0),
                           "login_uv": int(n_login_uv),
                           "login_ratio": round((int(n_login_pv or 0) / max(int(n_pv or 0), 1)) * 100, 1)},
                "roles": {"total": role_total, "active": role_active},
            }

            # 页面排行（近 N 天，前 12；登录 PV 排除 admin）
            page_rows = (sess.query(VisitLog.path.label("path"),
                                    _func.count(VisitLog.id).label("pv"),
                                    _func.count(distinct(VisitLog.ip)).label("uv"),
                                    _func.sum(_case((_login_filter[1], 1), else_=0)).label("login_pv"))
                         .outerjoin(User, _login_filter[0])
                         .filter(VisitLog.create_time >= since)
                         .group_by(VisitLog.path)
                         .order_by(_func.count(VisitLog.id).desc()).limit(12).all())
            pages = [{"path": r.path, "pv": int(r.pv or 0), "uv": int(r.uv or 0),
                      "login_pv": int(r.login_pv or 0)} for r in page_rows]

            # 日趋势（补零由前端做）
            daily_rows = (sess.query(_func.date(VisitLog.create_time).label("d"),
                                     _func.count(VisitLog.id).label("pv"),
                                     _func.count(distinct(VisitLog.ip)).label("uv"))
                          .filter(VisitLog.create_time >= since)
                          .group_by("d").order_by("d").all())
            daily = [{"date": str(r.d), "pv": int(r.pv or 0), "uv": int(r.uv or 0)}
                     for r in daily_rows]

            # 活跃用户排行（JOIN users；排除 admin；访问天数 = 有访问记录的不同日期数）
            user_rows = (sess.query(VisitLog.user_id.label("uid"),
                                    User.username.label("username"),
                                    User.role.label("role"),
                                    _func.count(VisitLog.id).label("visits"),
                                    _func.count(distinct(_func.date(VisitLog.create_time))).label("days"),
                                    _func.max(VisitLog.create_time).label("last"))
                         .join(User, User.id == VisitLog.user_id)
                         .filter(VisitLog.user_id > 0, VisitLog.create_time >= since,
                                 User.role != "admin")
                         .group_by(VisitLog.user_id, User.username, User.role)
                         .order_by(_func.count(VisitLog.id).desc()).limit(15).all())
            users = [{"user_id": r.uid, "username": r.username,
                      "role": r.role or "user",
                      "visits": int(r.visits or 0),
                      "active_days": int(r.days or 0),
                      "last_active": str(r.last)[:10] if r.last else ""} for r in user_rows]

            # T52（2026-12-09）：用户行补 IP 大概位置（最近一次访问的 IP；top15 逐条
            # 查询代价可忽略）。ip_region 查询纯内存（content-buffer 二分），失败降级 None
            from yuanai_core.pure.ip_region import lookup as _ip_lookup
            for u in users:
                last_ip = (sess.query(VisitLog.ip)
                           .filter(VisitLog.user_id == u["user_id"],
                                   VisitLog.create_time >= since)
                           .order_by(VisitLog.create_time.desc(), VisitLog.id.desc())
                           .first())
                u["ip"] = last_ip[0] if last_ip else ""
                u["location"] = _ip_lookup(u["ip"]) if u["ip"] else None

            # T52（2026-12-09）：游客（未注册，user_id=0）按 IP 聚合的浏览量排行——
            # 未注册也有 IP 与浏览量，标注「未注册」由前端渲染
            guest_rows = (sess.query(VisitLog.ip.label("ip"),
                                     _func.count(VisitLog.id).label("pv"),
                                     _func.count(distinct(_func.date(VisitLog.create_time))).label("days"),
                                     _func.max(VisitLog.create_time).label("last"))
                          .filter(VisitLog.user_id == 0, VisitLog.create_time >= since)
                          .group_by(VisitLog.ip)
                          .order_by(_func.count(VisitLog.id).desc()).limit(15).all())
            visitors = [{"ip": r.ip, "pv": int(r.pv or 0),
                         "active_days": int(r.days or 0),
                         "last_active": str(r.last)[:10] if r.last else "",
                         "location": _ip_lookup(r.ip) if r.ip else None}
                        for r in guest_rows]

            # 会话/消息数（JOIN chat_session / ai_chat 聚合；排除 admin 会话）
            sess_rows = (sess.query(ChatSession.user_id.label("uid"),
                                    _func.count(ChatSession.id).label("sessions"),
                                    _func.count(AIChat.id).label("messages"))
                         .outerjoin(AIChat, AIChat.session_id == ChatSession.session_id)
                         .join(User, User.id == ChatSession.user_id)
                         .filter(ChatSession.user_id.isnot(None), User.role != "admin")
                         .group_by(ChatSession.user_id).all())
            sess_map = {r.uid: {"sessions": int(r.sessions or 0), "messages": int(r.messages or 0)}
                        for r in sess_rows}
            for u in users:
                u.update(sess_map.get(u["user_id"], {"sessions": 0, "messages": 0}))

            # 活跃分层（近 30 天访问天数；流失口径排除 admin）
            seg = {"high": 0, "mid": 0, "low": 0, "churned": 0}
            for u in users:
                d = u["active_days"]
                if d >= 15:
                    seg["high"] += 1
                elif d >= 7:
                    seg["mid"] += 1
                elif d >= 1:
                    seg["low"] += 1
            # 流失 = 有账号但从未来过（30 天内 0 访问；排除 admin）
            total_users = sess.query(_func.count(User.id)).filter(
                User.role != "admin").scalar() or 0
            seg["churned"] = max(0, int(total_users) - (seg["high"] + seg["mid"] + seg["low"]))

            return {"overview": overview, "pages": pages, "daily": daily,
                    "visitors": visitors,
                    "users": users, "segments": seg, "days": days}
        finally:
            sess.close()

    def query_chat_analytics(self, days: int = 30) -> dict:
        """对话维度分析：消息/会话趋势、深度使用（长会话）、满意度（点赞率）、活跃时段"""
        from sqlalchemy import func as _func, distinct, text as _text
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")

            daily_rows = (sess.query(_func.date(AIChat.create_time).label("d"),
                                     _func.count(AIChat.id).label("messages"),
                                     _func.count(distinct(AIChat.session_id)).label("sessions"))
                          .filter(AIChat.create_time >= since)
                          .group_by("d").order_by("d").all())
            daily = [{"date": str(r.d), "messages": int(r.messages or 0),
                      "sessions": int(r.sessions or 0)} for r in daily_rows]

            total_msgs = sess.query(_func.count(AIChat.id)).filter(AIChat.create_time >= since).scalar() or 0
            total_sessions = sess.query(_func.count(distinct(AIChat.session_id))).filter(AIChat.create_time >= since).scalar() or 0
            per_session = (sess.query(AIChat.session_id.label("sid"), _func.count(AIChat.id).label("c"))
                           .filter(AIChat.create_time >= since)
                           .group_by(AIChat.session_id).all())
            long_sessions = sum(1 for r in per_session if (r.c or 0) >= 10)

            likes = sess.query(_func.count(AIChatFeedback.id)).filter(
                AIChatFeedback.liked == 1, AIChatFeedback.create_time >= since).scalar() or 0
            dislikes = sess.query(_func.count(AIChatFeedback.id)).filter(
                AIChatFeedback.disliked == 1, AIChatFeedback.create_time >= since).scalar() or 0

            hour_rows = (sess.query(_func.hour(AIChat.create_time).label("h"), _func.count(AIChat.id).label("c"))
                         .filter(AIChat.create_time >= since)
                         .group_by("h").order_by("h").all())
            hours = [{"hour": int(r.h or 0), "count": int(r.c or 0)} for r in hour_rows]

            return {
                "daily": daily,
                "overview": {
                    "messages": int(total_msgs),
                    "sessions": int(total_sessions),
                    "avg_per_session": round(int(total_msgs) / max(int(total_sessions), 1), 1),
                    "long_session_ratio": round(long_sessions / max(len(per_session), 1) * 100, 1),
                    "likes": int(likes), "dislikes": int(dislikes),
                    "like_ratio": round(int(likes) / max(int(likes) + int(dislikes), 1) * 100, 1),
                },
                "hours": hours,
                "days": days,
            }
        finally:
            sess.close()

    def query_feature_analytics(self, days: int = 30) -> dict:
        """功能维度分析：各功能数据量与近 N 天新增 + 使用用户数（渗透率）"""
        from sqlalchemy import func as _func, distinct, text as _text
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")

            def counts(model, user_col="user_id", via_session=False):
                total = sess.query(_func.count(model.id)).scalar() or 0
                recent = sess.query(_func.count(model.id)).filter(model.create_time >= since).scalar() or 0
                if via_session:
                    # 无 user_id 的表（AnalysisHistory）经 chat_session 关联用户
                    recent_sids = sess.query(model.session_id).filter(
                        model.create_time >= since).subquery()
                    users = sess.query(_func.count(distinct(ChatSession.user_id))).filter(
                        ChatSession.session_id.in_(recent_sids),
                        ChatSession.user_id.isnot(None)).scalar() or 0
                else:
                    users = sess.query(_func.count(distinct(getattr(model, user_col)))).filter(
                        model.create_time >= since,
                        getattr(model, user_col).isnot(None)).scalar() or 0
                return {"total": int(total), "recent": int(recent), "active_users": int(users)}

            active_users = sess.query(_func.count(distinct(VisitLog.user_id))).filter(
                VisitLog.user_id > 0, VisitLog.create_time >= since).scalar() or 0

            features = {
                "planet": {"label": "知识星球（笔记）", **counts(PlanetNote)},
                "datasets": {"label": "数据集上传", **counts(Dataset)},
                "analysis": {"label": "分析大屏", **counts(AnalysisHistory, via_session=True)},
                "crawl": {"label": "数据采集记录", **counts(CrawlRecord)},
            }
            for key in features:
                f = features[key]
                f["penetration"] = round(f["active_users"] / max(int(active_users), 1) * 100, 1)
            return {"features": features, "active_users": int(active_users), "days": days}
        finally:
            sess.close()

    def query_retention_analytics(self, days: int = 90) -> dict:
        """留存维度分析：注册趋势 + 注册周留存矩阵（第1/2/3/4周回访率）

        口径：按注册周分组，注册后第 k 周内（7k,7k+7 天）有访问的用户占比。
        """
        from sqlalchemy import text as _text
        from datetime import datetime, timedelta
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")

            reg_rows = (sess.query(User.id, User.create_time)
                        .filter(User.create_time >= since).all())
            users = [(r.id, r.create_time) for r in reg_rows]
            reg_daily = {}
            for _uid, ct in users:
                d = str(ct)[:10]
                reg_daily[d] = reg_daily.get(d, 0) + 1

            visits = (sess.query(VisitLog.user_id, VisitLog.create_time)
                      .filter(VisitLog.user_id > 0).all())
            user_visits = {}
            for uid, vt in visits:
                user_visits.setdefault(uid, []).append(vt)

            matrix = []
            today = datetime.utcnow().date()
            for week_off in range(7, -1, -1):
                w_start = today - timedelta(days=today.weekday()) - timedelta(weeks=week_off)
                w_end = w_start + timedelta(days=7)
                # ct 是 datetime（TIMESTAMP 列）→ .date() 归一；w_start/w_end 是 date
                cohort = [uid for uid, ct in users if w_start <= ct.date() < w_end]
                if not cohort:
                    matrix.append({"week": w_start.strftime("%m-%d"), "registered": 0,
                                   "r1": 0, "r2": 0, "r3": 0, "r4": 0})
                    continue
                ret = {}
                for k in (1, 2, 3, 4):
                    lo = w_end + timedelta(days=7 * (k - 1))
                    hi = w_end + timedelta(days=7 * k)
                    cnt = 0
                    for uid in cohort:
                        for vt in user_visits.get(uid, []):
                            # lo/hi 是 date；vt 是 datetime（TIMESTAMP 列）→ vt.date()
                            if lo <= vt.date() < hi:
                                cnt += 1
                                break
                    ret[f"r{k}"] = round(cnt / len(cohort) * 100, 1)
                matrix.append({"week": w_start.strftime("%m-%d"), "registered": len(cohort), **ret})

            reg_trend = sorted(reg_daily.items())
            return {"daily": [{"date": d, "count": c} for d, c in reg_trend],
                    "matrix": matrix, "days": days}
        finally:
            sess.close()

    def record_script_call(self, user_id: int, script_name: str, price: float) -> None:
        """脚本调用记账（0037）：失败静默——计费异常绝不能炸脚本执行链路"""
        sess = self.Session()
        try:
            sess.add(ScriptCall(user_id=user_id, script_name=str(script_name)[:64],
                                price=round(float(price or 0), 2)))
            sess.commit()
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
        finally:
            sess.close()

    # ===================== 通话记录（0042，T30 星型通话制 P0-1） =====================

    def start_agent_call(self, task_id: str, user_id: int, session_id: str,
                         request_id: str, to_agent: str, goal: str,
                         envelope_json: str = "") -> None:
        """委派通话开始落库（tool_start 见流时）。失败静默——记账绝不能炸对话流。"""
        from yuanai_core.pure.beijing_time import beijing_now
        sess = self.Session()
        try:
            now = beijing_now()
            sess.add(AgentCall(task_id=str(task_id)[:32], user_id=int(user_id),
                               session_id=str(session_id)[:36], request_id=str(request_id)[:36],
                               from_agent="orchestrator", to_agent=str(to_agent)[:32],
                               goal=str(goal)[:500], envelope_json=envelope_json or None,
                               status="working", created_at=now, started_at=now))
            sess.commit()
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
        finally:
            sess.close()

    def finish_agent_call(self, task_id: str, status: str, summary: str = "",
                          artifacts_json: str = "", error: str = "",
                          phase: str = "", progress: int = 0) -> "int | None":
        """委派通话终态回写（done/failed/cancelled）：摘要/产物/阶段/进度/耗时。
        返回 duration_seconds（通话时长，终态行查不到返回 None）；失败静默。"""
        from yuanai_core.pure.beijing_time import beijing_now
        sess = self.Session()
        try:
            row = sess.query(AgentCall).filter(AgentCall.task_id == str(task_id)[:32]).first()
            if row is None:
                return None
            now = beijing_now()
            row.status = str(status)[:16]
            row.finished_at = now
            if row.started_at is not None:
                row.duration_seconds = int((now - row.started_at).total_seconds())
            if summary:
                row.summary = str(summary)[:2000]      # P0-4 摘要制上限
            if artifacts_json:
                row.artifacts_json = str(artifacts_json)[:4000]
            if error:
                row.error = str(error)[:500]
            if phase:
                row.phase = str(phase)[:32]
            if progress:
                row.progress = int(progress)
            sess.commit()
            return row.duration_seconds
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return None
        finally:
            sess.close()

    def update_agent_call_progress(self, task_id: str, phase: str,
                                   progress: int) -> None:
        """通话进行中回写阶段/进度（T30 P0-2）。失败静默——进度记账绝不炸对话流。"""
        sess = self.Session()
        try:
            row = sess.query(AgentCall).filter(AgentCall.task_id == str(task_id)[:32]).first()
            if row is None:
                return
            if phase:
                row.phase = str(phase)[:32]
            row.progress = max(0, min(100, int(progress)))
            sess.commit()
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
        finally:
            sess.close()

    def get_agent_calls(self, session_id: str, limit: int = 50) -> list:
        """会话通话记录（T30 P0-2，新→旧）：通话卡与 Agent View 的持久数据源
        ——跨端/刷新后按 15s 轮询口径追平（真·推送挂账）。"""
        rows = []
        sess = self.Session()
        try:
            q = sess.query(AgentCall).filter(
                AgentCall.session_id == str(session_id)[:36]) \
                .order_by(AgentCall.id.desc()).limit(max(1, min(100, int(limit))))
            rows = [self._agent_call_row(r) for r in q.all()]
        finally:
            sess.close()
        return rows

    def get_agent_calls_by_agent(self, user_id: int, to_agent: str,
                                 limit: int = 100) -> list:
        """某 agent 全部通话记录（T30 P1-7 Agent View 任务列表数据源，
        2026-12-01）：跨会话按新→旧——执行窗口一行一个通话任务
        （running/done/failed + 时长），attach 进入看完整日志。"""
        rows = []
        sess = self.Session()
        try:
            q = (sess.query(AgentCall)
                 .filter(AgentCall.user_id == int(user_id),
                         AgentCall.to_agent == str(to_agent))
                 .order_by(AgentCall.id.desc())
                 .limit(max(1, min(200, int(limit)))))
            rows = [self._agent_call_row(r) for r in q.all()]
        finally:
            sess.close()
        return rows

    @staticmethod
    def _agent_call_row(r) -> dict:
        """agent_calls 行 → 通话卡/Agent View 行字典（两处列表共用口径）"""
        return {
            "task_id": r.task_id, "from_agent": r.from_agent,
            "to_agent": r.to_agent, "goal": r.goal, "status": r.status,
            "summary": r.summary, "artifacts_json": r.artifacts_json,
            "error": r.error, "phase": r.phase, "progress": r.progress,
            "duration_seconds": r.duration_seconds,
            "created_at": str(r.created_at)[:19] if r.created_at else "",
            "started_at": str(r.started_at)[:19] if r.started_at else "",
            "finished_at": str(r.finished_at)[:19] if r.finished_at else "",
        }

    def get_agent_call_stats(self, user_id: int) -> list:
        """通话统计（T30 P1-8 关系图数据源，2026-12-01）：agent_calls 按
        to_agent 聚合——次数/总时长/最近通话/执行中数，只查自己；
        固定返回两个 agent（零通话也返回 0 值，前端星型图节点恒在）。"""
        out = {a: {"agent": a, "count": 0, "total_seconds": 0,
                   "last_at": "", "working": 0}
               for a in ("claude", "automation")}
        sess = self.Session()
        try:
            q = (sess.query(AgentCall.to_agent,
                            func.count(AgentCall.id),
                            func.coalesce(func.sum(AgentCall.duration_seconds), 0),
                            func.max(AgentCall.finished_at))
                 .filter(AgentCall.user_id == int(user_id))
                 .group_by(AgentCall.to_agent))
            for ag, cnt, dur, last in q.all():
                if ag in out:
                    out[ag]["count"] = int(cnt)
                    out[ag]["total_seconds"] = int(dur or 0)
                    if last:
                        out[ag]["last_at"] = str(last)[:19]
            w = (sess.query(AgentCall.to_agent, func.count(AgentCall.id))
                 .filter(AgentCall.user_id == int(user_id),
                         AgentCall.status == "working")
                 .group_by(AgentCall.to_agent))
            for ag, cnt in w.all():
                if ag in out:
                    out[ag]["working"] = int(cnt)
        finally:
            sess.close()
        return [out["claude"], out["automation"]]

    # ===================== 订阅档（0039，2026-11-21 盈利第二批） =====================

    def get_active_subscription(self, user_id: int) -> dict:
        """当前生效订阅（status=active 且未过期；读到过期行顺手惰性标
        expired——不引入定时器）。无订阅/异常 → None。
        T23-P1（2026-11-22）：到期比较改北京墙钟——expire_time 存北京时间，
        服务器 UTC 时钟直接比较会提前 8 小时判过期。"""
        sess = self.Session()
        try:
            from yuanai_core.pure.beijing_time import beijing_now
            row = (sess.query(UserSubscription)
                   .filter(UserSubscription.user_id == user_id,
                           UserSubscription.status == "active")
                   .order_by(UserSubscription.id.desc()).first())
            if not row:
                return None
            if row.expire_time and row.expire_time < beijing_now():
                row.status = "expired"
                sess.commit()
                return None
            return {"id": row.id, "plan_key": row.plan_key, "plan_name": row.plan_name,
                    "price_paid": float(row.price_paid or 0),
                    "included_calls": int(row.included_calls or 0),
                    "calls_used": int(row.calls_used or 0),
                    "start_time": row.start_time, "expire_time": row.expire_time}
        except Exception:
            return None
        finally:
            sess.close()

    def consume_subscription_call(self, user_id: int) -> dict:
        """消耗一次订阅额度（CAS 原子：UPDATE ... WHERE 条件 + rowcount==1
        判定，与计划执行器认领同款防并发超卖）。成功返回剩余额度，
        无有效订阅/额度耗尽 → None。到期比较=北京墙钟（T23-P1）。"""
        sess = self.Session()
        try:
            from yuanai_core.pure.beijing_time import beijing_now
            rows = sess.query(UserSubscription).filter(
                UserSubscription.user_id == user_id,
                UserSubscription.status == "active",
                UserSubscription.expire_time >= beijing_now(),
                UserSubscription.calls_used < UserSubscription.included_calls,
            ).update(
                {UserSubscription.calls_used: UserSubscription.calls_used + 1},
                synchronize_session=False)
            sess.commit()
            if rows < 1:
                return None
            sub = sess.query(UserSubscription).filter(
                UserSubscription.user_id == user_id,
                UserSubscription.status == "active",
                UserSubscription.expire_time >= beijing_now(),
            ).order_by(UserSubscription.id.desc()).first()
            if not sub:
                return None
            return {"included": int(sub.included_calls or 0),
                    "used": int(sub.calls_used or 0),
                    "remaining": max(0, int(sub.included_calls or 0) - int(sub.calls_used or 0)),
                    "expire_time": sub.expire_time}
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return None
        finally:
            sess.close()

    def purchase_subscription_atomic(self, user_id: int, plan: dict,
                                     duration_days: int, price: float) -> tuple:
        """购买/续费订阅（T23-P1 2026-11-22 原子化）：锁 users 行（FOR UPDATE）
        → 事务内重算余额 → 校验 → 落账单 + 订阅 upsert 一次提交。此前
        「读余额→校验→落账单」三步无锁——并发购买双双通过校验超额扣款。
        到期时间用北京墙钟（⑤ 时区修复同批）。

        返回 (sub_dict, balance_after)；余额不足 → (None, balance)。
        异常上抛（事务已回滚），调用方兜底 500。
        """
        from yuanai_core.pure.beijing_time import beijing_now
        sess = self.Session()
        try:
            sess.execute(text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
                         {"uid": int(user_id)})
            balance = self._money_in_session(sess, user_id)
            if balance < price:
                return None, balance
            sess.add(SubscriptionPurchase(
                user_id=user_id, plan_key=str(plan.get("key", ""))[:32],
                plan_name=str(plan.get("name", ""))[:64],
                price=round(float(price or 0), 2)))
            sub = sess.query(UserSubscription).filter(
                UserSubscription.user_id == user_id,
                UserSubscription.status == "active",
                UserSubscription.expire_time >= beijing_now(),
            ).order_by(UserSubscription.id.desc()).first()
            now = beijing_now()
            new_expire = now + timedelta(days=int(duration_days or 30))
            if sub:
                if sub.expire_time and sub.expire_time > now:
                    new_expire = sub.expire_time + timedelta(days=int(duration_days or 30))
                sub.plan_key = str(plan.get("key", ""))[:32]
                sub.plan_name = str(plan.get("name", ""))[:64]
                sub.included_calls = int(sub.included_calls or 0) + int(plan.get("included_calls", 0))
                sub.price_paid = round(float(sub.price_paid or 0) + float(plan.get("price", 0)), 2)
                sub.expire_time = new_expire
            else:
                sub = UserSubscription(
                    user_id=user_id, plan_key=str(plan.get("key", ""))[:32],
                    plan_name=str(plan.get("name", ""))[:64],
                    price_paid=round(float(plan.get("price", 0)), 2),
                    included_calls=int(plan.get("included_calls", 0)),
                    calls_used=0, start_time=now, expire_time=new_expire)
                sess.add(sub)
            sess.commit()
            return {"plan_key": sub.plan_key, "plan_name": sub.plan_name,
                    "price_paid": float(sub.price_paid or 0),
                    "included_calls": int(sub.included_calls or 0),
                    "calls_used": int(sub.calls_used or 0),
                    "expire_time": sub.expire_time}, round(balance - price, 6)
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            raise
        finally:
            sess.close()

    def get_user_balance(self, user_id: int) -> float:
        """余额单点（T23-P2 2026-11-22）：显示余额 = 收款 − billed 全口径
        （token_usage 折算 + script_calls + subscription_purchases − payments）。
        此前同口径在 script_billing/subscriptions/chat_router 三处各写——
        统一收敛到此，改口径只动一处。异常 → 0.0（计费护栏不炸链路）。"""
        try:
            paid = self.user_paid_totals([user_id]).get(user_id, 0.0)
            cost = self.query_user_cost(user_id)
            return round(paid - float(cost.get("billed_total", 0)), 6)
        except Exception:
            return 0.0

    def _money_in_session(self, sess, user_id: int) -> float:
        """事务内重算余额 = 收款 − billed（与 query_user_cost/_user_balance 同口径）：
        token_usage 按模型定价 × 系数快照折算 + script_calls + subscription_purchases。
        必须在 FOR UPDATE 锁用户行之后调用——同一把锁保证「校验+记账」原子。"""
        from sqlalchemy import func as _func
        from yuanai_core.usage import model_cost
        from config.settings import COST_PROFIT_MULTIPLIER
        rows = (sess.query(TokenUsage.model, _func.sum(TokenUsage.prompt_tokens),
                           _func.sum(TokenUsage.completion_tokens),
                           _func.count(TokenUsage.id), TokenUsage.multiplier)
                .filter(TokenUsage.user_id == user_id)
                .group_by(TokenUsage.model, TokenUsage.multiplier).all())
        billed = sum(model_cost(r[0], int(r[1] or 0), int(r[2] or 0),
                                calls=int(r[3] or 1))
                     * (float(r[4]) if r[4] is not None else COST_PROFIT_MULTIPLIER)
                     for r in rows)
        billed += float(sess.query(_func.sum(ScriptCall.price))
                        .filter(ScriptCall.user_id == user_id).scalar() or 0)
        billed += float(sess.query(_func.sum(SubscriptionPurchase.price))
                        .filter(SubscriptionPurchase.user_id == user_id).scalar() or 0)
        paid = float(sess.query(_func.sum(PaymentRecord.amount))
                     .filter(PaymentRecord.user_id == user_id,
                             PaymentRecord.status == "confirmed").scalar() or 0)
        return round(paid - billed, 6)

    def record_script_call_charged(self, user_id: int, script_name: str,
                                   price: float) -> tuple:
        """按次扣费原子化（T23-P1 2026-11-22）：锁行 → 事务内校验余额 → 条件
        记账一次提交。此前「读余额≥单价→记账」两步无锁——并发调用双双通过
        校验，余额可被打穿为负。返回 (ok, balance_after)。
        DB 异常 → (True, 0) 放行——计费护栏绝不炸脚本链路（与既有口径一致）。"""
        sess = None
        try:
            sess = self.Session()
            sess.execute(text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
                         {"uid": int(user_id)})
            balance = self._money_in_session(sess, user_id)
            if balance < price:
                return False, balance
            sess.add(ScriptCall(user_id=user_id, script_name=str(script_name)[:64],
                                price=round(float(price or 0), 2)))
            sess.commit()
            return True, round(balance - price, 6)
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return True, 0.0  # 计费故障放行（记账失败不阻断脚本）
        finally:
            if sess is not None:
                sess.close()

    def list_subscription_purchases(self, user_id: int, limit: int = 20) -> list:
        """订阅购买记录（用户侧展示；新在前）"""
        sess = self.Session()
        try:
            rows = (sess.query(SubscriptionPurchase)
                    .filter(SubscriptionPurchase.user_id == user_id)
                    .order_by(SubscriptionPurchase.id.desc()).limit(limit).all())
            return [{"id": r.id, "plan_key": r.plan_key, "plan_name": r.plan_name,
                     "price": float(r.price or 0), "create_time": r.create_time}
                    for r in rows]
        except Exception:
            return []
        finally:
            sess.close()

    # ===================== 对话沉淀候选区（0038，T6-P1） =====================

    def add_candidate_note(self, user_id: int, session_id: str, title: str,
                           summary: str, source_refs: str = "",
                           suggest_planet: str = "", suggest_map: str = "") -> int:
        """新增候选笔记（pending）；返回 id。异常静默（生成链不炸主链路）"""
        sess = self.Session()
        try:
            c = CandidateNote(user_id=user_id, session_id=str(session_id or "")[:36],
                              title=str(title or "")[:200], summary=summary or "",
                              source_refs=source_refs or "",
                              suggest_planet=str(suggest_planet or "")[:100],
                              suggest_map=str(suggest_map or "")[:100],
                              status="pending")
            sess.add(c)
            sess.commit()
            return int(c.id)
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return 0
        finally:
            sess.close()

    def list_candidate_notes(self, user_id: int, status: str = "pending",
                             limit: int = 50, session_id: str = "") -> list:
        """候选列表（默认 pending；新→旧；session_id 可选按会话过滤）。
        T23-P1：先惰性恢复卡死候选——accepting 超 10 分钟（晋升链路秒级，
        超时=进程中断残留）回 pending，否则候选永久不可见不可操作。
        T23-P2（2026-11-22）：同时惰性归档——pending 超 30 天 → archived
        （只归档不删除；此前 archive_expired_candidates 从未接线）。"""
        sess = self.Session()
        try:
            from sqlalchemy import text as _text
            (sess.query(CandidateNote)
             .filter(CandidateNote.user_id == user_id,
                     CandidateNote.status == "accepting",
                     CandidateNote.create_time < _text(
                         "DATE_SUB(NOW(), INTERVAL 10 MINUTE)"))
             .update({"status": "pending"}, synchronize_session=False))
            (sess.query(CandidateNote)
             .filter(CandidateNote.user_id == user_id,
                     CandidateNote.status == "pending",
                     CandidateNote.create_time < _text(
                         "DATE_SUB(NOW(), INTERVAL 30 DAY)"))
             .update({"status": "archived"}, synchronize_session=False))
            sess.commit()
            q = sess.query(CandidateNote).filter(CandidateNote.user_id == user_id,
                                                 CandidateNote.status == status)
            if session_id:
                q = q.filter(CandidateNote.session_id == session_id)
            rows = q.order_by(CandidateNote.id.desc()).limit(limit).all()
            # T23-P1（2026-11-22）：create_time 是服务器 UTC 时钟——转北京墙钟
            # 字符串（beijing_str 自校准偏移，与 chats 列表同口径）
            from yuanai_core.pure.beijing_time import beijing_str
            return [{"id": c.id, "session_id": c.session_id, "title": c.title,
                     "summary": c.summary, "source_refs": c.source_refs,
                     "suggest_planet": c.suggest_planet, "suggest_map": c.suggest_map,
                     "status": c.status, "create_time": beijing_str(c.create_time)[:16]}
                    for c in rows]
        finally:
            sess.close()

    def claim_candidate_note(self, user_id: int, candidate_id: int) -> bool:
        """T23-P1（2026-11-22）：pending → accepting 占位（CAS，只认 pending）——
        并发采纳/回滚互斥，防止同一候选被重复晋升出两条笔记"""
        sess = self.Session()
        try:
            rows = (sess.query(CandidateNote)
                    .filter(CandidateNote.id == candidate_id,
                            CandidateNote.user_id == user_id,
                            CandidateNote.status == "pending")
                    .update({"status": "accepting"}, synchronize_session=False))
            sess.commit()
            return rows == 1
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return False
        finally:
            sess.close()

    def finish_candidate_note(self, user_id: int, candidate_id: int,
                              planet_id: int, note_id: int) -> bool:
        """accepting → accepted + 回填晋升产物 id（晋升成功后的最终确认）"""
        sess = self.Session()
        try:
            rows = (sess.query(CandidateNote)
                    .filter(CandidateNote.id == candidate_id,
                            CandidateNote.user_id == user_id,
                            CandidateNote.status == "accepting")
                    .update({"status": "accepted",
                             "accepted_planet_id": int(planet_id),
                             "accepted_note_id": int(note_id)},
                            synchronize_session=False))
            sess.commit()
            return rows == 1
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return False
        finally:
            sess.close()

    def revert_candidate_note(self, user_id: int, candidate_id: int) -> bool:
        """accepting → pending（晋升失败补偿，候选可再次采纳）"""
        sess = self.Session()
        try:
            rows = (sess.query(CandidateNote)
                    .filter(CandidateNote.id == candidate_id,
                            CandidateNote.user_id == user_id,
                            CandidateNote.status == "accepting")
                    .update({"status": "pending"}, synchronize_session=False))
            sess.commit()
            return rows == 1
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return False
        finally:
            sess.close()

    def reject_candidate_note(self, user_id: int, candidate_id: int) -> bool:
        """拒绝：pending → rejected（保留可见，可反悔重采）"""
        sess = self.Session()
        try:
            c = (sess.query(CandidateNote)
                 .filter(CandidateNote.id == candidate_id,
                         CandidateNote.user_id == user_id,
                         CandidateNote.status == "pending").first())
            if not c:
                return False
            c.status = "rejected"
            sess.commit()
            return True
        finally:
            sess.close()

    def get_candidate_note(self, user_id: int, candidate_id: int) -> dict:
        """单条候选（归属校验；端点操作前用）"""
        sess = self.Session()
        try:
            c = (sess.query(CandidateNote)
                 .filter(CandidateNote.id == candidate_id,
                         CandidateNote.user_id == user_id).first())
            if not c:
                return None
            return {"id": c.id, "session_id": c.session_id, "title": c.title,
                    "summary": c.summary, "source_refs": c.source_refs,
                    "suggest_planet": c.suggest_planet, "suggest_map": c.suggest_map,
                    "status": c.status,
                    "accepted_planet_id": c.accepted_planet_id,
                    "accepted_note_id": c.accepted_note_id,
                    "create_time": str(c.create_time)[:16]}
        finally:
            sess.close()

    def get_accepted_candidate(self, user_id: int, candidate_id: int) -> dict:
        """读 accepted 候选的晋升产物 id（只读不改状态——回滚第一步「先删
        笔记」用；T23-P1 拆分，原实现先改状态再删笔记，删失败留下孤儿笔记）"""
        sess = self.Session()
        try:
            c = (sess.query(CandidateNote)
                 .filter(CandidateNote.id == candidate_id,
                         CandidateNote.user_id == user_id,
                         CandidateNote.status == "accepted").first())
            if not c:
                return None
            return {"note_id": int(c.accepted_note_id or 0)}
        finally:
            sess.close()

    def rollback_candidate_note(self, user_id: int, candidate_id: int) -> bool:
        """回滚状态变更（T23-P1）：CAS accepted → pending + 清空晋升回填——
        在晋升笔记删除成功之后调用；CAS 失败说明被并发处理，放弃改状态"""
        sess = self.Session()
        try:
            rows = (sess.query(CandidateNote)
                    .filter(CandidateNote.id == candidate_id,
                            CandidateNote.user_id == user_id,
                            CandidateNote.status == "accepted")
                    .update({"status": "pending", "accepted_planet_id": None,
                             "accepted_note_id": None}, synchronize_session=False))
            sess.commit()
            return rows == 1
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            return False
        finally:
            sess.close()

    def archive_expired_candidates(self, days: int = 30) -> int:
        """过期归档：pending 超 N 天 → archived（只归档不删除；懒触发）"""
        from sqlalchemy import text as _text
        sess = self.Session()
        try:
            rows = (sess.query(CandidateNote)
                    .filter(CandidateNote.status == "pending",
                            CandidateNote.create_time < _text(
                                f"DATE_SUB(CURDATE(), INTERVAL {int(days)} DAY)"))
                    .update({"status": "archived"}, synchronize_session=False))
            sess.commit()
            return int(rows)
        finally:
            sess.close()

    def query_user_cost(self, user_id: int) -> dict:
        """用户本人 API 成本（2026-10-30，用户侧用量展示）：
        本月 30 天 + 累计成本、调用次数（真实成本口径）。
        盈利系数快照（2026-10-30）：按 (model, multiplier) 分组——
        历史消费按写入时系数锁定，改系数只影响新消费。
        0037（2026-11-19）：billed 口径并入 script_calls 按次售价
        （脚本本机执行无上游 token 成本——cost 侧不加，billed 加售价；
        calls 计入调用次数）。"""
        from sqlalchemy import func as _func, text as _text
        from yuanai_core.usage import model_cost
        from config.settings import COST_PROFIT_MULTIPLIER
        sess = self.Session()
        try:
            def _agg(rows):
                cost = sum(model_cost(r[0], int(r[1] or 0), int(r[2] or 0),
                                      calls=int(r[3] or 1)) for r in rows)
                billed = sum(model_cost(r[0], int(r[1] or 0), int(r[2] or 0),
                                        calls=int(r[3] or 1))
                             * (float(r[4]) if r[4] is not None else COST_PROFIT_MULTIPLIER)
                             for r in rows)
                calls = sum(int(r[3] or 0) for r in rows)
                return round(cost, 4), round(billed, 6), calls

            month_rows = (sess.query(TokenUsage)
                          .filter(TokenUsage.user_id == user_id,
                                  TokenUsage.create_time >= _text("DATE_SUB(CURDATE(), INTERVAL 29 DAY)"))
                          .with_entities(TokenUsage.model,
                                         _func.sum(TokenUsage.prompt_tokens),
                                         _func.sum(TokenUsage.completion_tokens),
                                         _func.count(TokenUsage.id),
                                         TokenUsage.multiplier)
                          .group_by(TokenUsage.model, TokenUsage.multiplier).all())
            total_rows = (sess.query(TokenUsage)
                          .filter(TokenUsage.user_id == user_id)
                          .with_entities(TokenUsage.model,
                                         _func.sum(TokenUsage.prompt_tokens),
                                         _func.sum(TokenUsage.completion_tokens),
                                         _func.count(TokenUsage.id),
                                         TokenUsage.multiplier)
                          .group_by(TokenUsage.model, TokenUsage.multiplier).all())
            month_cost, month_billed, month_calls = _agg(month_rows)
            total_cost, total_billed, total_calls = _agg(total_rows)

            # 0037：脚本调用售价并入 billed 与 calls（月/累计同口径）
            def _script_agg(since_sql):
                q = sess.query(_func.sum(ScriptCall.price),
                               _func.count(ScriptCall.id)).filter(
                    ScriptCall.user_id == user_id)
                if since_sql is not None:
                    q = q.filter(ScriptCall.create_time >= since_sql)
                row = q.first()
                return (float(row[0] or 0), int(row[1] or 0))

            s_month_billed, s_month_calls = _script_agg(
                _text("DATE_SUB(CURDATE(), INTERVAL 29 DAY)"))
            s_total_billed, s_total_calls = _script_agg(None)
            month_billed = round(month_billed + s_month_billed, 6)
            total_billed = round(total_billed + s_total_billed, 6)

            # 0039：订阅费并入 billed（余额=收款−billed，订阅费不记账则扣不动余额）
            def _sub_agg(since_sql):
                q = sess.query(_func.sum(SubscriptionPurchase.price)).filter(
                    SubscriptionPurchase.user_id == user_id)
                if since_sql is not None:
                    q = q.filter(SubscriptionPurchase.create_time >= since_sql)
                return float(q.scalar() or 0)

            month_billed = round(month_billed + _sub_agg(
                _text("DATE_SUB(CURDATE(), INTERVAL 29 DAY)")), 6)
            total_billed = round(total_billed + _sub_agg(None), 6)

            return {"month_cost": month_cost, "month_calls": month_calls + s_month_calls,
                    "total_cost": total_cost, "total_calls": total_calls + s_total_calls,
                    "billed_month": month_billed, "billed_total": total_billed}
        finally:
            sess.close()

    def query_cost_analytics(self, days: int = 30) -> dict:
        """成本维度指标体系 v2（2026-10-22）：总成本/单条成本/缓存命中率 + 日趋势
        + 用途拆分 + 每模型效率 + 用户 TopN。多维度成本按「细粒度 SQL 聚合 +
        Python 折算」——成本依赖模型定价，先按 (维度, model) 聚合再逐行折算。"""
        from sqlalchemy import func as _func, text as _text
        from yuanai_core.usage import model_cost
        from config.settings import COST_PROFIT_MULTIPLIER
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")

            def _cost(rows):
                return round(sum(model_cost(r[0], int(r[1] or 0), int(r[2] or 0),
                                            calls=int(r[3] or 1)) for r in rows), 4)

            base = sess.query(TokenUsage).filter(TokenUsage.create_time >= since)

            # 模型维度
            model_rows = (base.with_entities(TokenUsage.model, _func.sum(TokenUsage.prompt_tokens),
                                             _func.sum(TokenUsage.completion_tokens), _func.count(TokenUsage.id))
                          .group_by(TokenUsage.model).all())
            models = [{"model": r[0], "prompt_tokens": int(r[1] or 0),
                       "completion_tokens": int(r[2] or 0), "calls": int(r[3] or 0),
                       "cost": _cost([r])} for r in model_rows]
            models.sort(key=lambda x: -x["cost"])
            total_cost = round(sum(m["cost"] for m in models), 4)
            for m in models:
                m["share"] = round(m["cost"] / total_cost * 100, 1) if total_cost else 0.0

            # 日维度（按 (日, model, 系数快照) 聚合后折算；改系数只影响新消费）
            daily_rows = (base.with_entities(_func.date(TokenUsage.create_time), TokenUsage.model,
                                             _func.sum(TokenUsage.prompt_tokens),
                                             _func.sum(TokenUsage.completion_tokens),
                                             _func.count(TokenUsage.id),
                                             _func.sum(TokenUsage.total_tokens),
                                             TokenUsage.multiplier)
                          .group_by(_func.date(TokenUsage.create_time), TokenUsage.model,
                                    TokenUsage.multiplier).all())
            by_day = {}
            for r in daily_rows:
                d = str(r[0])
                e = by_day.setdefault(d, {"cost": 0.0, "tokens": 0, "calls": 0, "billed": 0.0})
                c = model_cost(r[1], int(r[2] or 0), int(r[3] or 0), calls=int(r[4] or 1))
                e["cost"] += c
                e["billed"] += c * (float(r[6]) if r[6] is not None else COST_PROFIT_MULTIPLIER)
                e["tokens"] += int(r[5] or 0)
                e["calls"] += int(r[4] or 0)
            daily = [{"date": d, "cost": round(v["cost"], 4), "tokens": v["tokens"],
                      "calls": v["calls"],
                      # 日应计 = Σ 成本×写入时系数快照（实际精度，展示端格式化）
                      "billed": round(v["billed"], 6)}
                     for d, v in sorted(by_day.items())]

            # 用途维度（按 (purpose, model) 聚合后折算）
            purpose_rows = (base.with_entities(TokenUsage.purpose, TokenUsage.model,
                                               _func.sum(TokenUsage.prompt_tokens),
                                               _func.sum(TokenUsage.completion_tokens),
                                               _func.count(TokenUsage.id))
                            .group_by(TokenUsage.purpose, TokenUsage.model).all())
            by_purpose = {}
            for r in purpose_rows:
                e = by_purpose.setdefault(r[0] or "chat", {"cost": 0.0, "calls": 0,
                                                           "prompt_tokens": 0, "completion_tokens": 0})
                e["cost"] += model_cost(r[1], int(r[2] or 0), int(r[3] or 0), calls=int(r[4] or 1))
                e["calls"] += int(r[4] or 0)
                e["prompt_tokens"] += int(r[2] or 0)
                e["completion_tokens"] += int(r[3] or 0)
            purposes = [{"purpose": k, "cost": round(v["cost"], 4), **{kk: v[kk] for kk in
                        ("calls", "prompt_tokens", "completion_tokens")}}
                        for k, v in sorted(by_purpose.items(), key=lambda x: -x[1]["cost"])]

            # 用户维度（按 (user, model, 系数快照) 聚合后折算；用户名 JOIN）。
            # 2026-10-30：每个用户实际成本 + 系数成本（写入时系数锁定）
            user_rows = (base.with_entities(TokenUsage.user_id, TokenUsage.model,
                                            _func.sum(TokenUsage.prompt_tokens),
                                            _func.sum(TokenUsage.completion_tokens),
                                            _func.count(TokenUsage.id),
                                            TokenUsage.multiplier)
                         .group_by(TokenUsage.user_id, TokenUsage.model,
                                   TokenUsage.multiplier).all())
            by_user = {}
            for r in user_rows:
                e = by_user.setdefault(int(r[0] or 0), {"cost": 0.0, "calls": 0, "billed": 0.0})
                c = model_cost(r[1], int(r[2] or 0), int(r[3] or 0), calls=int(r[4] or 1))
                e["cost"] += c
                e["billed"] += c * (float(r[5]) if r[5] is not None else COST_PROFIT_MULTIPLIER)
                e["calls"] += int(r[4] or 0)
            names = {}
            paid_by_uid = {}
            if by_user:
                uids = list(by_user.keys())
                for u in sess.query(User.id, User.username).filter(User.id.in_(uids)).all():
                    names[u[0]] = u[1]
                # 累计收款（2026-10-30 逐笔记账）
                paid_by_uid = self.user_paid_totals(uids)
            users = [{"user_id": uid, "username": names.get(uid, f"用户#{uid}"),
                      "cost": round(v["cost"], 4),
                      # 系数成本快照口径（round 6 去浮点噪声）；显示金额 = billed − paid 由前端算
                      "billed": round(v["billed"], 6),
                      "paid": paid_by_uid.get(uid, 0.0),
                      "calls": v["calls"]}
                     for uid, v in sorted(by_user.items(), key=lambda x: -x[1]["cost"])]

            # 概览 + 缓存命中率（前缀缓存成效指标）
            calls_total = sum(m["calls"] for m in models)
            prompt_total = sum(m["prompt_tokens"] for m in models)
            hit_total = int(base.with_entities(_func.sum(TokenUsage.cache_hit_tokens)).scalar() or 0)
            msgs = sess.query(_func.count(AIChat.id)).filter(AIChat.create_time >= since).scalar() or 0
            # 财务管理指标（2026-10-30）：应计总额 = Σ 成本×写入时系数快照（日口径汇总）；
            # 毛利 = 应计 - 成本；收款 = 线下收款管理员登记。计算全程实际精度
            # （round 6 去浮点噪声），展示端才格式化——不用显示取整值参与计算
            revenue = round(sum(v["billed"] for v in daily), 6)
            profit = round(revenue - total_cost, 6)
            paid_total = round(sum(self.user_paid_totals().values()), 2)  # 累计收款全量汇总
            return {
                "overview": {"total_cost": total_cost,
                             "revenue": revenue, "profit": profit,
                             "profit_rate": round(profit / revenue * 100, 1) if revenue else 0.0,
                             "multiplier": COST_PROFIT_MULTIPLIER,
                             "paid_total": paid_total,
                             "outstanding": round(revenue - paid_total, 6),
                             "cost_per_message": round(total_cost / max(int(msgs), 1), 6),
                             "messages": int(msgs), "calls": calls_total,
                             "cache_hit_rate": round(hit_total / prompt_total * 100, 1) if prompt_total else 0.0},
                "daily": daily, "purposes": purposes, "models": models, "users": users,
                "days": days,
            }
        finally:
            sess.close()

    def add_token_usage_rows(self, rows: list) -> None:
        """批量落库用量记录（usage.py 缓冲冲刷用；失败整批回滚）"""
        sess = self.Session()
        try:
            for r in rows:
                sess.add(TokenUsage(
                    user_id=r.get("user_id") or 0,
                    model=(r.get("model") or "")[:64],
                    purpose=(r.get("purpose") or "chat")[:32],
                    prompt_tokens=r.get("prompt_tokens") or 0,
                    completion_tokens=r.get("completion_tokens") or 0,
                    total_tokens=r.get("total_tokens") or 0,
                    cache_hit_tokens=r.get("cache_hit_tokens") or 0,
                    multiplier=r.get("multiplier"),  # 盈利系数快照（None = 存量回填前）
                    source=(r.get("source") or "cloud")[:16],
                ))
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    def query_token_usage(self, days: int = 7, group_by: str = "day",
                          user_id: int = None) -> list:
        """聚合用量：group_by = day / model / user（近 N 天）。

        曾漏日期过滤——days 参数无效，仪表盘「近30天」实际查全量（2026-10-22 修复）。
        """
        from sqlalchemy import func as _func, text as _text
        sess = self.Session()
        try:
            since = _text(f"DATE_SUB(CURDATE(), INTERVAL {int(days) - 1} DAY)")
            q = sess.query(TokenUsage).filter(TokenUsage.create_time >= since)
            if user_id is not None:
                q = q.filter(TokenUsage.user_id == user_id)
            if group_by == "model":
                key = TokenUsage.model
            elif group_by == "user":
                key = TokenUsage.user_id
            else:  # day
                key = _func.date(TokenUsage.create_time)
            rows = (q.with_entities(
                key.label("k"),
                _func.sum(TokenUsage.total_tokens).label("total"),
                _func.sum(TokenUsage.prompt_tokens).label("prompt"),
                _func.sum(TokenUsage.completion_tokens).label("completion"),
                _func.count(TokenUsage.id).label("calls"))
                .group_by(key)
                .order_by(key.desc() if group_by == "day" else None)
                .limit(60).all())
            return [{"key": str(r.k), "total_tokens": int(r.total or 0),
                     "prompt_tokens": int(r.prompt or 0),
                     "completion_tokens": int(r.completion or 0),
                     "calls": int(r.calls or 0)} for r in rows]
        finally:
            sess.close()

def _json_loads_lenient(raw):
    """JSON 解析（最多两层）：曾出现 columns_info/preview_rows 被双重编码
    （JSON 里再塞 JSON 字符串），单次 loads 得到字符串，下游按 list[dict]
    取下标抛 TypeError「string indices must be integers」——工具一次调用整个流断掉。"""
    import json
    v = raw
    for _ in range(2):
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                break
        else:
            break
    return v


def _plan_step_dict(r) -> dict:
    """PlanStep ORM 行 → dict（get_plan_steps / get_plan_step 共用）"""
    return {
        "id": r.id, "plan_id": r.plan_id, "user_id": r.user_id,
        "step_no": r.step_no or 0, "skill": r.skill or "analysis",
        "script": r.script or "",
        "desc": r.desc or "", "params_json": r.params_json or "{}",
        "status": r.status or "pending", "attempt": r.attempt or 0,
        "progress": r.progress or 0, "last_message": r.last_message or "",
        "result_json": r.result_json or "", "error": r.error or "",
        "claimed_at": str(r.claimed_at)[:19] if r.claimed_at else "",
        "started_at": str(r.started_at)[:19] if r.started_at else "",
        "finished_at": str(r.finished_at)[:19] if r.finished_at else "",
    }


def _project_dict(r) -> dict:
    """Project ORM 行 → dict（T56 项目 CRUD 共用）"""
    return {
        "id": r.id, "name": r.name or "",
        "description": r.description or "",
        "status": r.status or "active",
        "create_time": str(r.create_time)[:19] if r.create_time else "",
        "update_time": str(r.update_time)[:19] if r.update_time else "",
    }


def _parse_created_at(s) -> "datetime":
    """记忆条目 created_at → datetime；解析失败返回 datetime.min（视为最旧，禁止智能体删）"""
    from datetime import datetime
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(str(s or ""), fmt)
        except ValueError:
            continue
    return datetime.min


_db_instance = None



def get_db():
    """获取 MySQL 数据库实例（单例）"""
    global _db_instance
    if _db_instance is None:
        _db_instance = AgentDatabase()
    return _db_instance


# ---------------------- 测试代码 ----------------------
if __name__ == '__main__':
    db = AgentDatabase()
    print("AgentDatabase initialized OK")


