# T66 框架能力补强（2026-12-11 立项）

> 2026-12-11 用户问「现在项目还有哪些能力没发挥出来吗，fastapi 和 react 等框架的能力有没有完全发挥」→ Explore 全仓审计（2026-12-11 当日完成，报告 20K 字符）。

**状态：Top 1-4 已落地（2026-12-11 谷时开工执行完成，见第七节执行记录）；Top 5-10 挂账待排期。**

## 一、审计基线

后端 FastAPI 0.136.1 / Starlette 1.0.0 / Pydantic 2.12.5 / SQLAlchemy 2.0.48；前端 React 18.3.1 / Vite 4.5.14 / TypeScript 5.6 strict；部署 nginx + uvicorn 单 worker。

**总判断：没有完全发挥，而且短板分布很不均匀。** FastAPI 的「流式、实时、长任务、文件」重能力发挥得相当好（SSE 心跳/断连兜底、WS 鉴权前置、优雅停机都是真正工程化处理）；明显闲置的是「声明式契约与工程化」能力（Depends/response_model/Pydantic Settings/统一异常/orjson）。React 的「加载与离线」能力用得好（路由懒加载+预取、PWA、流式取消）；长列表渲染、数据请求层、并发特性、Web Worker、组件测试、分包基本没发挥。

## 二、已充分发挥（不动的部分）

- **FastAPI**：SSE 流式（心跳 30s/断连不中断生成/兜底落库）、WebSocket（鉴权前置+30s 心跳+优雅关闭 1001）、Lifespan 优雅停机、上传/流式下载（Range 断点续传）、CORS+白名单+Redis 限流双层防护、后台任务体系（create_task/to_thread/线程池——BackgroundTasks 未用但现机制更贴合，**不替换**）。
- **React**：路由级代码分割+登录后预取、高质量手写 Service Worker（API 永不缓存+离线壳）、AbortController 流式取消、TS strict、细粒度 memo+useSyncExternalStore、重依赖按需加载（katex/mermaid/elk/cytoscape 全懒加载 chunk）。
- **部署**：nginx gzip/限流/安全头/immutable 缓存、SEO 预渲染、PWA 安装卡。

## 三、未发挥 / 可补强（Top 10 按性价比排序）

| # | 建议 | 价值 | 成本 | 依据 |
|---|---|---|---|---|
| 1 | **异步路径去阻塞**：中间件同步 DB/Redis 包 to_thread、扩展用户态 Redis 缓存（role/token_version/frozen 30-60s+主动失效）、连接池补 pool_pre_ping/recycle/timeout | 高 | 低-中 | middleware.py:64/120-138/209-218、ratelimit.py:62-67、db/session.py:628——单 worker 下每次认证 MySQL 往返+限流 Redis 往返卡住整个事件循环，SSE/WS 全排队 |
| 2 | **ChatView 渲染减负**：消息 key 改 msg_id、稳定回调（useCallback）、useDeferredValue/startTransition、长会话（>200 条）窗口化 react-virtuoso | 高 | 中 | ChatView.tsx:206-237、MessageBubble.tsx:74（memo 被内联回调击穿）、ChatPage.tsx:1528/1532-1536（每 tick 复制整个数组） |
| 3 | **启用 orjson 默认响应**（default_response_class 一行，已装未用） | 低-中 | 极低 | requirements.txt:95 已装、全仓 0 引用 |
| 4 | **统一异常/422 校验错误 + request_id**（RequestValidationError 转前端友好字段错误、兜底 Exception 记堆栈不泄漏） | 中 | 低 | api/main.py:74 仅 AppError、exceptions.py:41-49 |
| 5 | **请求模型加固 + Pydantic Settings 启动校验**（三态字段改 Literal/枚举、history/images 加上限、BaseSettings fail-fast） | 中 | 低-中 | models.py:5-26 裸 str 无上限、settings.py 862 行手写 |
| 6 | **上传流式落盘**（300MB 现全量进内存：1MB 分块后 b"".join） | 中 | 低-中 | data/router.py:83-101、planet/router.py:115-119 |
| 7 | **热点端点补 response_model + status_code**（先 20-30 个高频；297 端点现仅 4 个模型 0 个状态码） | 中 | 中 | tools/router.py:40/59、voice/router.py:197/239 可作模板 |
| 8 | **HTTPBearer/Depends 安全方案 + OpenAPI 元数据**（新端点+3-5 核心 router 先行，中间件继续全局兜底） | 中 | 中 | 全仓 0 处 Depends/Security |
| 9 | **TanStack Query 接管轮询查询**（先 3-5 处：会话列表/公告/计划/Agent 状态；chat SSE 流继续手写不动） | 中 | 中 | 27 处 setInterval、ChatPage 五处 10s/15s 轮询无去重退避 |
| 10 | **低成本收尾批次**：公开文档 ETag/304 + 路由级 ErrorBoundary + react vendor manualChunks | 低-中 | 极低 | agent_docs.py:56-62、App.tsx:183/261、vite.config.ts |

**判定「未用但合理」不做**：StaticFiles（nginx 已服务+文件需鉴权）、BackgroundTasks（现有体系更贴合）、sse-starlette（手写已覆盖心跳断连）、FastAPI 层 GZip（nginx 已 gzip，加中间件有破坏流式风险）、TrustedHost（nginx 已限制）、zustand/redux（Context+外部 store 够用）、react-hook-form（仅 2 个原生表单）、framer-motion（CSS 已覆盖）、React Router data APIs（非痛点）。

**不建议现在做**：Mermaid/KaTeX Web Worker、多 worker 横向扩展（内存状态强绑定，先做 #1 再评估）、React 19 升级——成本高，收益被 #1/#2 掩盖。

## 四、拍板点

- **D1 开工范围**（2026-12-11 用户拍板）：**先做见效快一批 = Top 1-4**（异步去阻塞 / ChatView 渲染减负 / orjson / 统一异常+request_id），一次迭代完成；Top 5-10 挂账按证据排期。
- **D2 执行时机**：峰谷时段统一开工（谷时纪律，登记后不立即烧 token）。
- **D3 不动项**：chat SSE 流式手写实现、BackgroundTasks 替代方案、单 worker 架构（#1 落地后再评估多 worker）。

## 五、执行序（Top 1-4 一批）

1. **异步去阻塞（后端）**：middleware/ratelimit 同步 IO 包 `asyncio.to_thread`；用户态认证信息 Redis 缓存 30-60s（登录/改密/踢设备主动失效，与现有冻结延迟 ≤60s 口径一致）；连接池补 `pool_pre_ping=True, pool_recycle=1800, pool_timeout=10`。
2. **ChatView 渲染减负（前端）**：key 改 msg_id；onEditCancel 等内联回调 useCallback 稳定化；流式节奏队列更新包 startTransition；长会话窗口化挂账（react-virtuoso 立项时再调研）。
3. **orjson（后端）**：`default_response_class=ORJSONResponse` 一行 + 验证 SSE/文件响应不受影响。
4. **统一异常（后端）**：统一错误体 `{code, detail, request_id}`；RequestValidationError 定制；兜底 Exception 记堆栈；前端 api/index.ts 422 解析简化对齐。

## 六、验证口径

- 每项落地后：后端全量 pytest 绿 + 前端 tsc/build 绿 + E2E 回归绿。
- 异步去阻塞：压测/诊断日志验证中间件路径无同步阻塞（Redis 缓存命中后 DB 零查询）。
- ChatView：长会话（数百条）+ 流式输出场景输入框响应无卡顿。
- orjson/统一异常：全量 pytest + 冒烟（SSE 流式、文件下载、错误响应格式）。

## 七、执行记录（2026-12-11 谷时开工，Top 1-4 一批完成）

**T66-1 异步去阻塞**（`api/v1/middleware.py` / `db/session.py` / `api/v1/auth/router.py` / `api/v1/admin/users.py`）
- 认证中间件同步查库 → `asyncio.to_thread` 工作线程；限流三档同步 Redis INCR → to_thread；并发登录校验 is_login_session_valid → to_thread。
- 新增用户认证态缓存 `authstate:{uid}`（tv/frozen/exists，TTL 60s）：命中则冻结/tv/存在性检查零 DB 查询；改密/吊销/冻结解冻三端点主动失效（`invalidate_auth_state`，同时清 freeze 缓存——解冻延迟 ≤60s 旧口径改善为即时）。
- 连接池补 `pool_pre_ping=True, pool_recycle=1800, pool_timeout=10`。
- 验证：后端全量 1695 passed / 3 skipped；token 吊销测试改走真实 admin 端点（直接改库的模拟被缓存延迟——真实链路全部覆盖主动失效）。

**T66-2 ChatView 渲染减负**（`ChatView.tsx` / `ChatPage.tsx` / 新增 `hooks/useStableCallback.ts`）
- 消息 key `${currentSid}-${i}` → msg_id（插入/删除/编辑不再全量重挂载）。
- 新增 useStableCallback（渲染期 ref 快照 + 空依赖 useCallback，useEvent RFC 同款）——8 个传给 memo 气泡的回调稳定化（handleSend/handleEditMessage/handleRegenerate/handleFeedback/handleReport/handleSwitchKind/handleShareMessage/handleShareCodeBlock + onContinue inline arrow）；此前普通函数声明每渲染新引用 100% 击穿 MessageBubble memo。
- 节奏揭示 setMessages 的 `startTransition` **已回退（2026-12-12，用户实机反馈「用户气泡没了」）**：transition 排队期间用户发消息（紧急更新先 commit）→ pending transition 用不含用户消息的旧快照覆盖 state → 用户气泡消失（lessons #54）。回退后渲染减负收益由 msg_id key + useStableCallback（memo 生效）承担；后续如需降优先级改走 useDeferredValue（渲染层延迟，状态层保持同步）。
- 长会话虚拟化（react-virtuoso）**挂账**——后续立项时先调研再定。
- 验证：tsc 零错误 + vite build 绿；回退后 Playwright 探针实测（登录→发消息→用户气泡行存在/accent 背景/靠右缘/文字完整 4 断言全过）。

**T66-3 orjson**（`api/main.py`）
- 方案调整：FastAPI 0.136 官方 ORJSONResponse 已标 deprecated（框架对带 response_model 的端点内置 Pydantic 直序列化更快）——改自研 15 行 `ORJSONFastResponse(JSONResponse)`：orjson 原生 datetime/date；Decimal → float（与标准 jsonable_encoder 同口径）；未知类型 default=str 兜底（不 500）。
- 收益面：项目大量裸 dict/list 端点（无 response_model）仍走 default_response_class——orjson（Rust）比标准 json.dumps 快数倍。

**T66-4 统一异常体 + request_id**（`api/v1/exceptions.py` / `api/main.py` / `middleware.py` / 前端 `api/index.ts`）
- 统一错误体 `{code, detail, request_id}` 四来源全覆盖：AppError / HTTPException / RequestValidationError 422（detail 人话总提示 + errors 字段级明细）/ 兜底 Exception（记堆栈、不泄露内部信息）。
- 新增 request_id_middleware（最外层）：每请求 uuid + X-Request-Id 响应头（CORS 已 expose）——客户端报错可回传排查；中间件直返 401/403/429 同口径带 request_id。
- 前端 `_errorDetail`：422 优先取 errors[0].msg（具体字段提示），旧 pydantic 数组结构兜底保留。
- 新增 `test/test_unified_errors.py` 6 用例全绿。

**验证总览**：后端全量 1701 passed / 3 skipped（含 6 个新增统一异常用例）；E2E 19 用例 18 过 + 1 flaky（气泡对齐用例，单跑绿——并发下 AI 回复时序，非确定性回归）；前端 tsc + build 绿。

**挂账**：Top 5-10（请求模型加固/上传流式落盘/response_model 补全/Depends 安全方案/TanStack Query/低成本收尾批次）按证据排期；react-virtuoso 长会话虚拟化待立项调研。
