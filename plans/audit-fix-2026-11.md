# 项目全面扫描修复方案（2026-11-22 立项）

**状态**：P0 ✅ 已落地（2026-11-22，六项全修 + 17 项测试 + SVG sanitize 真机验证）；P1 ✅ 已落地（2026-11-22，五项全修 + 10 项测试）；P2 待开工。
**背景**：2026-11-22 四维并行扫描（重复冗余/架构/安全合规/高危 bug）产出审计报告（见对话总结），关键发现均经抽验确认。本方案 = 修复清单，细节以扫描报告为事实源。

## P0 安全止血（高危 5 项 + 关键中危，目标 1 天）✅ 2026-11-22 落地

| # | 修复 | 位置 | 方案 |
|---|------|------|------|
| 1 | **全局模型分配越权**：普通用户可改全站模型 | `api/v1/auth/router.py` PUT /auth/agent-models + /agent-voices | 止血：两端点加 `require_admin` 校验 + model_id 白名单校验（已注册模型清单）；用户侧设置页「模型分配」卡同步隐藏（模型分配退回 admin 专属）；per-user 分配挂账 P2 |
| 2 | **用量伪造**：`/agent/usage` body.user_id 任填 | `api/v1/agent/router.py:746` | 强制 `uid = resolve_agent_uid(agent_id)`（未绑定 403），忽略 body.user_id |
| 3 | **SVG 存储型 XSS**：AI 生成 SVG 直渲 DOM，事件属性可执行 | `MessageBubble.tsx:244,348`（SvgZoomViewer 渲染面） | 渲染前 sanitize：剥 `on*=` 事件属性 + 过滤 `javascript:`/`data:` 伪协议（零依赖自写 sanitize 函数，项目零图标库惯例）——SvgZoomViewer 直渲 DOM 是用户拍板方案不改形态 |
| 4 | **知识库图片越权 + SVG 执行**：`/knowledge/img` 无归属校验 | `api/v1/knowledge/router.py:289` | 补文档归属校验（doc.user_id == 当前用户或公开 shared）；SVG 响应加 `Content-Disposition: attachment` + `CSP: sandbox` 头 |
| 5 | **限流身份失效**：Docker 反代后全站共用 IP 桶 | `api/v1/ratelimit.py:116` | `_client_ip()`：优先取 X-Forwarded-For 首 IP（仅当直连方为内网/容器地址时采信——防伪造）+ env 开关 `TRUST_PROXY_HEADERS`；nginx 补 `proxy_set_header X-Forwarded-For` |
| 6 | **LLM 代理无审核/配额**（C6 绕过面） | `api/v1/agent/llm_proxy.py` | 输入侧 check_content + 输出侧关键词审核 + 每用户每日调用配额（Redis，同 DAILY_MESSAGE_QUOTA 口径） |

**落地纪要（2026-11-22）**：
- ①② `api/v1/auth/router.py`：PUT /auth/agent-models、/auth/agent-voices 加 `require_admin` + model_id ∈ MODELS 白名单（与后台 /admin/agent-models 同口径）；用户侧设置页两张分配卡移除（前端 api 四函数同删）
- ② `/agent/usage`：user_id 强制 = resolve_agent_uid(设备绑定)，请求体 user_id 忽略；未绑定 403
- ③ `frontend/src/components/chat/svgSanitize.ts`（零依赖 DOMParser+XMLSerializer）：SvgZoomViewer/MermaidBlock 三处直渲点接入。**真机验证（本机 Edge 8 场景）抓出真 bug：XML 文档 querySelector 标签名大小写敏感，foreignobject 匹配不到 foreignObject——改 walk 按 localName.toLowerCase() 判定**。`scripts/verify_svg_sanitize.mjs` 留作回归工具
- ④ `api/v1/knowledge/router.py` serve_kb_image：私有源（u{uid}_ 前缀）仅本人；SVG 响应 attachment + CSP: sandbox（<img> 内嵌渲染不受影响）
- ⑤ `api/v1/ratelimit.py get_client_ip`：auto 模式采信 XFF 的直连方从「回环」扩展到「内网/回环」（Docker 网桥 172.17.0.1 修复全站共桶）；`TRUST_PROXY_HEADERS` env 开关 1/0/auto；nginx 已带 X-Forwarded-For 无需改
- ⑥ `api/v1/agent/llm_proxy.py`：输入侧 check_content（命中 403 不耗配额）→ 每日配额 `_consume_daily_quota`（settings `AGENT_LLM_DAILY_LIMIT` 默认 300，env 可改，0=不限）→ 输出侧流式缓冲/非流式提取走 `_output_audit`（kind=agent_llm，审计+自动工单不阻断回传）
- 测试 `test/test_audit_fix_p0_2026_11.py` 17 项（越权 403/伪造 user_id 拒绝/SVG 头/穿越/限流身份/配额 429/输入拦截）；存量 test_llm_proxy/test_token_usage/test_agent_models_api/test_knowledge_search_api 38 项回归过

## P1 正确性（资金原子性 + 数据一致性，目标 2-3 天）✅ 2026-11-22 落地

| # | 修复 | 位置 | 方案 |
|---|------|------|------|
| 1 | **资金扣减全链路无原子性** | `api/v1/subscriptions.py:57`、`api/v1/script_billing.py:83` | 购买：单事务 + `SELECT ... FOR UPDATE` 锁 users 行再校验余额/插 purchase；按次扣费：Redis `DECRBY balance` 式 CAS 或事务条件记账（记脚本调用先扣后记，失败回滚） |
| 2 | **注销级联漏删新表** | `db/session.py delete_user_cascade` | 补删 candidate_notes / script_calls / user_subscriptions / subscription_purchases（合规：注销即抹除） |
| 3 | **候选采纳/回滚非事务** | `api/v1/planet/candidates.py` | accept：先 CAS 占位（pending→accepting）→ 建笔记 → 回写 accepted，任一步失败补偿删笔记回 pending；rollback：先删笔记 → 再 CAS 回滚 |
| 4 | **前端流竞态三处** | `ChatPage.tsx` | ① onDone：drain 排队消息移到 setLoading(false)/占位泡清理之后 ② syncPoll：await 后复核 sidRef/streamRef 再合入 ③ onDone/onError：按 controller + sidRef 双重校验防旧流打断新流 |
| 5 | **时区漂移**（到期/verified 显示早 8h） | `BillingPage.tsx:89`、`CandidatePanel.tsx`、`db/session.py:2473` | 展示层统一 `beijing_str`；夜间购买的到期日判定改北京时间墙钟 |

**落地纪要（2026-11-22）**：
- ① `db/session.py`：`purchase_subscription_atomic`（锁 users 行 FOR UPDATE → `_money_in_session` 事务内重算余额[token_usage 折算+script_calls+subscription_purchases−payments] → 校验 → 账单+订阅 upsert 一次提交）+ `record_script_call_charged`（同锁同口径，条件记账；DB 异常 fail-open 放行）。端点 subscriptions.py/script_billing.py 改走原子路径，旧 `purchase_subscription` 删除
- ② delete_user_cascade 补删 candidate_notes/script_calls/user_subscriptions/subscription_purchases（PIPL 删除权完整）
- ③ 候选状态机四方法：claim（pending→accepting CAS）/finish/revert + get_accepted_candidate 拆读；accept 失败补偿删笔记回 pending，rollback 先删笔记再 CAS 回写；**审查补漏：accepting 超 10 分钟惰性恢复 pending**（进程中断残留否则永久不可见——list_candidate_notes 内 SQL 同源时钟判定）
- ④ streamChat 的 onDone/onError 回调带 controller → ChatPage 双重校验（旧流 done/error 晚到不打断新流）；onDone drain 移到最后（此前新流 loading 被覆盖）；syncPoll await 后复核 sidRef/streamRef
- ⑤ 订阅生命周期（get_active_subscription/consume_subscription_call/purchase）与 verify_note 改北京墙钟；候选列表 create_time 走 beijing_str；BillingPage 到期显示切片。**挂账：11-21 上线当天存量订阅 expire_time 为 UTC 存——新比较口径会提前 8h 判过期，量小接受，新数据全对**
- 测试 `test/test_audit_fix_p1_2026_11.py` 10 项（三连跑幂等验证）；存量 test_subscriptions/test_candidates/test_script_billing/test_delete_account 22 项回归过

## P2 技术债（冗余收口 + 架构治理 + 工具化，目标 3-5 天）

| # | 修复 | 方案 |
|---|------|------|
| 1 | 前端复制后端系统提示词死代码 | 删前端 SYSTEM_PROMPT_BASE 副本（后端已强制忽略 system_prompt，单一事实源=后台 chat_system_prompt） |
| 2 | 鉴权样板散落 35+ 处 | middleware 补 `require_user` 收口；`_uid` 三份合一 |
| 3 | Agent HTTP 桥接 6 处自建 urllib | 统一走 `yuanai_core/pure/agent_remote.py` 单点（补 headers/超时参数） |
| 4 | 余额口径 4 处各写 | `db.get_user_balance` 单点 |
| 5 | pubmed 双份 / RFM 双份 | 抽 `yuanai_core/pure/pubmed.py`、`pure/rfm.py` |
| 6 | `/stream` 与 `/claude-stream` 五段预检重复 | 抽 `_preflight()` |
| 7 | models.json 并发写无锁 | 写锁（线程锁 + 唯一 tmp 文件名） |
| 8 | middleware 每请求同步查库 | 冻结态 Redis 缓存（60s TTL）+ 失效即查 |
| 9 | 分层倒置 | `yuanai_core/tools/plan_tools.py` 反向 import 改注入；分析脚本直连 db.session 改 HTTP 通道（挂账：脚本迁移大，先登记方案） |
| 10 | 候选 30 天归档未接线 | 候选列表端点惰性触发 archive_expired_candidates |
| 11 | 工具化防回流 | Ruff + import-linter + Semgrep 配置进 pre-commit/CI；四维扫描清单沉淀为项目 skill |

## 验收口径

- 每项修复配测试（安全项附攻击场景复测：越权请求 403/伪造 user_id 拒绝/SVG 事件属性被剥）
- 全量回归 1050+ 项过（既有 flaky 单跑过）；tsc + build 过
- 批次落地同步改「看板状态列 + 本方案状态段」两处
- 部署由用户执行；P0 修复完成后建议尽快部署（安全止血优先级最高）
