# 后台/成本/部署/迁移纪律（T24 从 CLAUDE.md 拆分，2026-11-22）

> 后台管理 22 页/模型淘汰/桥接/权限/安全须知/成本护栏/迁移幂等/CI-CD/下载源纪律。

## 后台管理

22 个页面（T52-T55 后更新），每个有独立 URL 路由（`/chat/admin/:tab`，嵌套在 AppLayout 内）。导航为**左侧边栏按维度分组**（桌面 ≥769px；移动端回退顶部横向滚动 chip），分组结构在 `frontend/src/components/admin/index.tsx` 的 `NAV_GROUPS`：

| 分组 | 页面 | 路由 | 内容 |
|------|------|------|------|
| 概览 | 仪表盘 | `/admin/dashboard` | 用户数/会话数/消息数/在线Agent + 30天消息量图 + **账号监控卡（2026-11-19）：今日注册/冻结中账号名单含原因/今日登录成败/最近登录失败锁定事件** |
| 概览 | 验收规范 | `/admin/acceptance` | 部署验收规范清单（T63 起分版本：批次列表 + ✅已验收/⏳待验收状态徽章动态算 + 流程规范 README） |
| 概览 | 版本发布 | `/admin/release` | 版本发布记录 |
| 用户维度 | 用户管理 | `/admin/users` | 创建/冻结/删除用户 + **重置密码**（`POST /admin/users/{id}/reset-password`，bcrypt 单向哈希不可反解显示，忘记密码直接重置 + token_version+1 吊销旧会话）+ **角色 Tab 分组（全部/管理员/普通用户/未注册游客，T52）** |
| 用户维度 | 用户对话 | `/admin/user-chats` | **T53 全站会话分类查看（全部/普通对话/反馈/违规）+ 聊天窗看完整对话（MessageBubble 照搬）+ 管理员回复（写会话尾部 assistant+sender=admin，用户侧同形态可见）** |
| 用户维度 | 会话记录 | `/admin/sessions` | 历史会话查询 |
| 用户维度 | 举报工单 | `/admin/reports` | **T54 审核工单（AI 自动审核 source=auto_mod / 用户举报）：等级/命中词/内容预览 11 列 + 误报关单（关单+解冻）+「审核标准」读 docs/moderation-standards.md 渲染** |
| 数据分析 | 用户分析 | `/admin/user-analytics` | 流量/页面价值/活跃/漏斗 + **T52 按用户（含游客）PV 明细排行 + IP 省市定位（未注册游客标注）** |
| 数据分析 | 对话分析 | `/admin/chat-analytics` | 对话维度分析 |
| 数据分析 | 功能分析 | `/admin/feature-analytics` | 功能使用分析 |
| 数据分析 | 留存分析 | `/admin/retention-analytics` | 用户留存分析 |
| 数据分析 | 成本分析 | `/admin/cost-analytics` | 模型调用成本分析 |
| Agent 维度 | Agent 状态 | `/admin/agents` | 在线状态 + 能力矩阵卡片 + 实时活动记录 |
| Agent 维度 | Agent 管理 | `/admin/agent-devices` | 签发安装码、设备列表、一对一绑定、解绑/冻结 |
| Agent 维度 | 工具 | `/admin/tools` | 已注册工具列表 |
| 数据维度 | 数据集 | `/admin/datasets` | 上传/查看/删除数据集 |
| 数据维度 | 知识库 | `/admin/knowledge` | 知识库文档管理 |
| 数据维度 | 网站管理 | `/admin/websites` | 添加/删除采集网站 |
| 数据维度 | 文件管理 | `/admin/files` | 服务器文件浏览 |
| 系统维度 | 模型配置 | `/admin/models` | 已配置模型列表 + **Agent 模型分配**（模型淘汰可更换：加新模型 → 切分配 → 删旧模型，全程页面操作热更新） |
| 系统维度 | 代码监控 | `/admin/monitor` | Git 轮询 + 代码变更趋势图 + 文件类型分布 + 实时活动日志 |
| 系统维度 | 设置 | `/admin/settings` | 系统设置 |

**模型淘汰可更换（2026-10-16）**：后台「模型配置」页分三张卡——① 模型清单（添加新模型+API Key 加密存储 / 删除；`get_llm` 前缀匹配 deepseek-*/doubao-* 自动走对应通道）② **Agent 模型分配**（7 键：5 执行体 + memory_fold/planet_article 辅助任务，下拉切换存 models.json `_agent_models`，`PUT /admin/agent-models` 热更新 `settings.reload_agent_models()` 无需重启）③ **语音配置**（tts_model/气泡音色/通话机器人音色/ASR 资源/TTS 资源，`PUT /admin/voice-config` 热更新 `reload_voice_config()`；voice router 的 X-Api-Resource-Id 用 `VOICE_TTS_MODEL`）。删除保护：被分配引用的模型 400 拒绝删除。选择链：**env 优先 → 分配表/语音配置 → 代码默认**；用户侧设置页分配接口（/auth/agent-models）只暴露 5 个执行体（`AGENT_ROLE_KEYS`）。测试 test/test_agent_models_api.py 10 项。

**模型自动检查更新（2026-10-16，确认后自动添加和更换）**：升级知识表 `yuanai_core/pure/model_upgrades.py`（MODEL_UPGRADES 旧→新映射 / UPSTREAM_MODELS 上游清单 / VOICE_UPGRADES 语音模型）由 AI 维护——模型换代时改这一处登记。后台「自动检查更新」卡：`GET /admin/models/upgrade-plan` 对照知识表出升级清单（在用旧模型/语音升级/可添加新模型）→ 管理员点「确认自动更换」→ `POST /admin/models/upgrade` 自动执行（加新模型 + 切分配固化 `_agent_models` + 移旧登记 + 热更新 + 审计 `data/logs/model_upgrade.log`）。`get_llm` 对退役 ID 静默路由到新 ID（存量配置/历史数据不报错）。**2026-10-16 换代**：豆包 2.0→2.1（`doubao-seed-2-0-pro-260628`/`doubao-seed-2-0-lite-260915`）、DeepSeek V4 Flash→V4.1（新 ID `deepseek-flash`，v4-pro 保留）；语音合成 seed-tts-2.0 仍为官方最新（可配置待换）。**主模型定位（2026-10-22 修正）**：ChatRequest 默认模型 = `deepseek-flash`（曾默认豆包 pro——不带 model 字段的请求全落豆包，与「主模型永远 deepseek」相悖）；前端 DEFAULT_MODEL 同为 deepseek-flash；豆包只做多模态/审核/自动化分工。

## 灰度发布与验收流（T28 建，T63 修复，2026-12-11）

- **分流机制**：nginx `map $cookie_xy_fe $fe_root`（`"next" next; default stable`，整站 root 含 /version.json 都按 cookie 分流）——新构建进 `next/` 目录，`stable/` 全体用户版不动；管理员登录带 `xy_fe=next` cookie 即看新版（先行验收），后台「版本发布」页放量时 next→stable（先备份 .bak 可回滚）
- **cookie 补全+续期（T63-C1，修「部署了管理员还是老版」根因）**：① 密码/邮箱两登录通道 `role==admin` 都 Set-Cookie（此前 email-login 漏设，R1' 以来邮箱是主推登录方式）② auth 中间件在 admin 每个响应统一刷新 Max-Age=86400（此前登录时只设一次、1 天后过期被浏览器删掉分流回 stable）——共享助手 `api/v1/auth/utils.py set_fe_cookie()`（`FE_COOKIE_DOMAIN=".cjyuanai.cn"`）；cookie 仅 UI 分流无安全含义，非 HttpOnly 是 nginx 读取的既有决策
- **版本 tag 自动绑定（T63-C3）**：Dockerfile.frontend 构建时取 `docs/acceptance/` 最新批次文件名（去 .md、排除 README）写进 version.json `{"version": ..., "tag": ...}`——「当前 next 构建 ↔ 最新验收清单」零人工维护
- **release.py**：`GET /admin/release` 返回 stable/stable_tag/next/next_tag/pending_review/history；promote/rollback 落 tag 进 models.json 发布历史
- **验收批次端点（T63-C3）**：`GET /api/v1/admin/acceptance/list`（require_admin）——后端目录列举 docs/acceptance/*.md（不接受用户路径，防穿越），按 stable_tag 动态算每批状态（stable_tag 及更早=已验收/之后=待验收，**攒批口径：一次部署覆盖自上次放量以来全部已交付批次**）；内容端点复用 agents 白名单查表模式（`/api/v1/agents/acceptance-<tag>.md`，tag 命中目录真实文件名才放行）
- **部署冒烟（T63-C5）**：`scripts/deploy_smoke.py`（--url 必填 + 管理员账号经参数/环境变量）——部署后验收前跑，零 LLM 消耗；管理员登录拿 xy_fe cookie 且页面=待验收版（回归锁）+ 普通账号仍看 stable + 后台两页渲染；出口码 0/1

## WebSocket 桥接

- 本地 Agent 主动连接云端 `wss://<server>/api/v1/agent/ws/agent/{agent_id}`（明文 ws:// 仅本机联调豁免；agent/pairing.py `_http_base` 统一护栏）
- 云端收到 HTTP 对话请求 → 检查 Agent 在线 → WebSocket 转发 → Agent 处理后回传 → SSE 推送前端
- Agent 离线时自动回退到云端直接调用 LLM（**2026-10-12 加固**：云端回退系统提示整段重写去委派化 `_OFFLINE_SYSTEM_PROMPT`——前端原提示含 delegate 工具清单，那些工具只存在于本地 Agent 进程，云端回退里模型会反复发起不存在的工具调用；同名工具单轮调用 ≤3 次 `limited_tools`（yuanai_core/core/chat.py，包一层计数超限返回引导语）+ LangGraph `recursion_limit` 轮数上限，双层防重复调用死循环）

### 机器识别（每用户一台 PC）

- 安装流程：后台「Agent 管理」签发安装码（`POST /admin/agent-codes`）→ 用户本机 `python -m agent.main --install <安装码>`（或 exe 双击后弹窗粘贴安装码）→ 云端注册设备（`POST /agent/register`，公开路径，安装码即凭证）→ 本机保存 `data/agent_identity.json`（agent_id + agent_secret）
- **Agent 开关**：托盘菜单勾选启用哪些 Agent（数据分析/采集/自动化/Claude Code），持久化 `data/agent_config.json`，切换即重连生效；统筹 Agent 按开关过滤脚本工具与委派（`Orchestrator(enabled_skills=..., enable_claude=...)`）
- WS 鉴权两种凭据：JWT（旧模式，user_id==agent_id）或 agent_secret（机器模式，查 `agent_devices` 表）
- 路由：`get_agent(user_id)` 先查旧模式直连，再查一对一绑定（`agent_devices.user_id`，30s 缓存）→ 转发到绑定的设备 socket
- 一对一绑定：后台「Agent 管理」页操作（设备↔用户互不重复绑定，可解绑/冻结）
- 本机 Agent 是**二合一进程**：chat_request 带 `mode=claude` 走 Claude Code 桥接分支，否则走统筹 Agent

## Claude Code 桥接（Phase 2）

独立桥接进程让云端聊天直接对话本机 Claude Code（流式 token + 工具卡片 + 会话持久化）：

```bash
# 1. 后台管理创建专属用户（如 claude_bridge，role=user）→ POST /admin/agent-token 签发长令牌
# 2. 云端环境变量：CLAUDE_BRIDGE_AGENT_ID=<该用户id> CLAUDE_BRIDGE_ALLOWED_USERNAMES=<白名单用户名>
# 3. 本地启动桥接进程（专属 agent_id + 长令牌）
python -m agent.claude_bridge --server-url wss://cjyuanai.cn --agent-id <用户id> --agent-token <长令牌>
```

- 入口端点：`POST /api/v1/chat/claude-stream`（复用 SSE 桥；离线回退云端 LLM）；**微信式群聊下模式下拉已移除**——@Claude Code 即原 ⌘ 桥接模式（前端 sendMessages 里 `isClaude = target==='claude'` 走 claude-stream + 会话续接语义），chatMode 内部自动切换（本地离线 → cloud 标签），ChatModeSelector 组件仅欢迎页兜底保留；手机端顶部栏显示本地 Agent 在线状态（能力清单小屏隐藏），@ 面板内每个智能体标在线/离线
- 会话映射：`data/claude_sessions.json`（cloud session_id → claude session uuid，`--resume` 续接；`--session-id` 仅用于新建）
- 事件扩展：`sender_event`（type=agent，声明气泡归属）与 `approval_event`（type=approval，审批卡）
- **审批流未启用**：依赖 claude-agent-sdk 的 `can_use_tool`，当前网络装不了该包（pypi.org 不通、清华源无包）。review 级命令目前靠提示词黑名单约束（同 Phase 1 delegate）
- **全能力差距路线（2026-10-16 定稿，见 plans/goofy-inventing-turtle.md）**：P0 审批流自建——anthropic SDK 直连自建 agent loop 替换 `claude -p` 子进程（工具面照搬 bridge_policy 白名单；deny/review → approval_event → 前端 ApprovalCard/decision 审批，超时默认 deny fail-closed；只补 can_use_tool 缺口不复刻全功能）；P1 Bash 白名单→审核制；P2 MCP 客户端；P3 会话续接强化。联网被禁维持现状（search_web+fetch_url 替代）
- **CC 桥接搜索通道（2026-10-19）**：白名单 `Bash(python -m:*)` 内提供 `python -m yuanai_core.pure.cc_search "查询" [条数]`——封装平台三级搜索（DeepSeek 官方→Bing→DDG），CC 实时搜索的唯一允许方式；桥接提示词已写明该通道 + 被禁途径（WebSearch/WebFetch/curl/直接跑脚本文件），避免 CC 多轮撞权限墙。更深度检索引导用户走小元AI对话的联网搜索
- **P0 已完成（2026-10-16，`agent/claude_loop.py` + claude_bridge `--sdk` 开关）**：anthropic 1.15 已可安装（此前装不上的是 claude-agent-sdk）；`run_sdk_loop` 流式循环（claude-opus-4-8 默认、adaptive thinking + display summarized、流式 64K 输出）、内置工具声明（bash_20250124 / text_editor_20250728 schema-less + 自定义 Read/Write/Glob/Grep）、执行器（classify allow/deny/review 安全分类 + 仓库内路径校验 + 120s 超时）、审批流（review → approval_event → 前端 ApprovalCard/decision 回传 → approve/deny，超时默认 deny fail-closed）；测试 test_claude_loop.py 11 项全过
- **SDK 模式 auto 化 + DeepSeek 网关适配（2026-10-19 实测）**：sdk_mode 三态——`--sdk` 强制开 / `--no-sdk` 强制关 / **默认 auto（有 Anthropic 凭证即 SDK，无凭证自动降级 CLI）**；`CLAUDE_BRIDGE_MODEL` 换模型（如 deepseek-flash）、`CLAUDE_BRIDGE_THINKING=0` 关 thinking 参数（第三方网关不识别该字段会 400）；`start_bridge.bat` 一键启动（自动读 agent_identity.json 身份）。**国内可行链路已探针验证**：DeepSeek 官方 anthropic 兼容端点（api.deepseek.com/anthropic）流式 + 工具调用 + 网关自带 thinking 全通——数据链路与 Claude Code 同网关一致，合规面零新增；合规底线不变：默认不直连 Anthropic 官方（国内不可用），凭证指向自有/官方兼容网关时 auto 生效
- **智能体能力边界身份卡（2026-10-19，仿 CLAUDE.md 给智能体阅读）**：`docs/agents/*.md`（orchestrator/automation/claude_code/cloud_fallback）为每个智能体定义「你是谁/能做什么/不能做什么/工作方式」，单一事实源改文档即改智能体自我认知；`yuanai_core/agent_docs.py` 加载器（frozen 从 _MEIPASS 读，spec datas 已带 docs/agents/），注入点四处：统筹 stream 追加 system、AutomationAgent 构造、CC 桥接 _BRIDGE_SYSTEM_PROMPT（CLI/SDK 共用）、云端回退 _OFFLINE_SYSTEM_PROMPT。**README 与 /api-docs 同一文件**（`/api/v1/docs/readme` 每次请求读 README.md + `/docs/asset/` 图片资产端点，改 README 即改页面，图片点击放大）
- **长任务小窗（2026-10-16）**：@面板 Claude/自动化行「小窗」按钮 → 新建独立会话持久定向该智能体（dmTargets localStorage），不占主对话截断（@Claude 走 claude-stream 天然不截断；@自动化 后端截断放宽 200 条）；automation 加 10s 心跳进度（聊天气泡进度条可见）；主对话截断提示附各说话人归档计数
- 验证：`python -m agent.verify_claude_bridge`（离线断言 agent→token→tool→done + 会话续接）

### CC 桥接体验修复批次（2026-11-09 全部落地，方案 plans/cc-bridge-experience-2026-11.md；v20261109 已发布）

- **P0 可靠性（Agent 侧重打包）**：① 会话锁看门狗自愈——锁占用超 `CLAUDE_BRIDGE_LOCK_TIMEOUT`（默认 600s）新请求到来即强杀子进程/取消任务+复位锁+人话报错，忙提示带已运行时长；「停止生成」接 stop_request 通道杀挂起委派（`client.on_stop_request(handler.stop)`，与统筹 B1-11 同通道）② 委派静默化——spawn 加 CREATE_NO_WINDOW（不再弹空终端窗口），stderr 滚动保留末 2000 字失败带回 ③ 更新器自愈——启动/更新前清 `%TEMP%\_MEI*` 残留（跳过自身解包目录），更新失败按原因分类人话报错，6h 检查失败每进程提示一次 ④ 退出清子进程——bridge_policy PID 登记表，托盘退出/桥接进程退出 tree-kill（taskkill /T /F）
- **P1 身份管理（云端+前端）**：① claude-stream 回退提示重写——云端兜底首句自报身份+无本机信息如实说+结尾引导转回 ② 兜底独立说话人 `cloud_fallback`——回退流首个 agent 事件声明身份，AGENT_CONFIG/views AGENT_LABELS 双端注册，真 CC 视图显示【云端兜底】摘要 ③ CC 私聊窗桥接状态徽标（在线棕/离线灰）④ 分享页角色显示——share.py 读 sender 列+气泡说话人标签身份色 ⑤ CC 读自家分享链接——claude-stream 检测 `/api/v1/share/{sid}` 链接云端读静态页剥标签注入（12000 字截断，未分享人话提示）
- **P2 @ 粘性定向**：主对话 @Claude/@自动化 后进入会话级「定向对话期」（localStorage activeTargets），输入区「定向 · xx」徽标可退出，换 @ 即切换（统筹不粘性）；plan skill 白名单报错说清「仅支持数据分析/数据采集，v1 暂不支持 claude_code/automation」
- **P3 收尾（Agent 侧，随 v20261109 打包）**：① CC 身份卡环境自述——`claude_loop.env_hint()/bridge_system_prompt()` 动态注入工作目录（每轮解析）/shell=cmd.exe/Bash 全新会话 cd 不跨调用/文件工具锁目录（桥接 SDK+CLI、终端 /claude、delegate 四处）② 委派失败人话可行动指引 ③ 生成代码约束（docs/agents/claude_code.md：注释英文/外层 `'''`/显式 encoding='utf-8'）④ 托盘「设置 Claude 工作目录…」菜单——`cc_workspace.pick_directory` PowerShell FolderBrowserDialog 独立进程（绕开 pystray 回调线程 tkinter 无焦点坑 + 控制台 GBK 坑，UTF-8 临时文件传回）→ set_project_dir 校验落盘
- **#25 执行观测面进对话**：活动上报补 epoch ts；`GET /chat/cc-activity`（复用 agent-status 活动合并，优先本用户绑定设备）；CC 私聊窗显示「最近活动 · N 分钟前」，超 5 分钟无活动主动提示「电脑上 CC 已无响应，可停止生成后重试」
- **v20261109 已发布**（2026-11-09，P0+P3 一次打包）：裸 exe sha256 `f023f408…` / 安装器 `17f651e2…`，双产物已上传生产（默认 20261109）
- **托盘单实例保护 + 启动反馈（2026-11-09 用户实测多开后修复，8846bdb）**：双击 exe 启动无动静（解压加载数秒）→ 误判未启动连点 → 多实例。① Windows 命名互斥体单实例（内核对象退出自动释放；第二实例 MessageBox「已在运行，看托盘图标」即退；位置在 --run-script 与安装引导之后防误拦脚本子进程；0.5s 交接窗口重试；非 Windows 放行）② 托盘就绪 1.5s 后启动气泡确认。注意：任务管理器看到 2 条「小元AI Agent」进程 = PyInstaller 单文件模式一次正常启动（引导器+主进程），不是多开
- **T3 注销/停用兜底引导（2026-11-09，249aa80）**：ws_client 握手 401/403（账号注销/设备解绑/冻结）不再盲重连——`on_auth_rejected` 回调托盘：气泡通知「已与账号解除关联」+ 自动弹重新注册（每进程一次，注册成功复位）；注册成功后整循环重建（plan/vault 线程持旧 secret 同换）。5xx/网络问题仍通用重连。**重新注册弹窗线程 bug 修复**：菜单「重新注册」原在 pystray 回调线程跑 tkinter 无焦点不可用（vault 教训同款）——改 `_inputbox_ps` 独立进程输入框（PowerShell VB InputBox + UTF-8 临时文件传回），与注销兜底共用 `_reinstall_flow`。首启安装码弹窗（主线程 tkinter）不变
- **发布版 exe 内置终端（2026-11-11，11c2050）**：此前发布版无控制台、托盘「终端对话」只能提示无源码环境——现 spec 打包 agent.terminal + rich/prompt_toolkit；exe 加 `--run-terminal` 入口（窗口化程序 AllocConsole 自建控制台 + stdio 重指 CONIN$/CONOUT$，位置在单实例保护之前）；托盘菜单冻结模式 spawn 自身 `--run-terminal --no-agent`（--no-agent 跳过内嵌 Agent，托盘进程已持云端连接防双连互踢）；源码模式沿用解释器探测
- **本地设置面板网页化（2026-11-11 用户拍板，b3d8ab7）**：托盘原生弹窗老旧——`agent/panel.py` 内置本地 HTTP 服务（127.0.0.1 随机端口，stdlib 零新依赖），网页面板复用网站配色变量/圆角/吉祥物呼吸球（明暗自适应）：状态卡/能力开关（网页 toggle）/选择 CC 工作目录（网页按钮→托盘跑原生目录选择器的唯一例外）/重新注册（网页输码替代 InputBox）/检查更新+立即更新/退出。菜单「设置 Claude 工作目录…」→「打开设置面板…」；重新注册与注销兜底改开面板 `?reinstall`。右键菜单本身保持原生（Windows 系统渲染无法换膝）

### 项目工作台 + 一步安装（2026-12-09 T56，方案 plans/cc-workflow-workspace-2026-12.md）

项目=文件夹路径（业界口径）；云端 DB 项目注册表权威（迁移 0044），本机只存 projects_root 组合绝对路径：

- **端点** `/api/v1/agent/projects`（T55 起普通用户可用；守卫口径：列表/创建/更新=登录，切换=登录+设备绑定同 /agent/cwd）：
  - GET 列表（默认只出 active，按创建倒序）
  - POST 创建：`validate_project_name` 400 → `db.create_project`（同用户同名=幂等 duplicate）→ 本机在线则 WS `create_project` best-effort（`_ws_project_call` rid=`proj-{uuid}`、超时 20s、finally cleanup_pending），离线/失败也成功——`machine.ready=false` + 人话「本机 Agent 离线，首次使用项目时自动创建文件夹」
  - POST /{pid}/switch：`_require_bound_agent` → `db.get_project(pid, uid)`（404 / 归档 400）→ `get_agent` 离线 503 → WS `switch_project` 失败 502（detail 人话）
  - PATCH /{pid}：简介 / status=archived（软归档，列表默认隐藏；名称不可改——机器文件夹名=项目名，改名需迁移文件夹，挂账）
- **WS 消息约定**：机器回 `{"type": "create_project_response"/"switch_project_response", "request_id": rid, "data": {ok,path,created,detail}}`——云端 pending 队列按 request_id 匹配（同 workspace/cwd 机制）；机器侧 `handle_project_request`：create=仅 ensure_project；switch=ensure + set_project_dir（全局 cwd 跟随）
- **本机幂等**（agent/cc_workspace.py `ensure_project`）：mkdir + guard 三件套 + 项目 CLAUDE.md 模板 + git init；重复调用 created=False 绝不覆盖用户已写内容；项目名云边双守（yuanai_core/pure/project_name.py，与 agent_remote 同源随包分发）
- **CC 桥接按项目 cwd**：`POST /chat/claude-stream` 收 project_id → `db.get_project(project_id, user_id)` 解析 name（active 校验）→ WS 下发 project_id+project_name → 机器 `_cwd_for(req)`=ensure_project 失败/无项目回落全局目录；`/session/new` 收 project_id（404/归档 400 守卫）→ chat_session.project_id 落库；SessionStore 本机镜像 project_id/project_name（云端权威）
- **安装说明书注入**（C6，chat/router.py）：`_install_guide_snippet` 锚点截段（`## 1. 一步安装`→`## 2. 项目工作台`）+ 文件 mtime 缓存；/stream 离线分支与 /claude-stream 回退分支在「安装/环境/配置类提问」命中时把说明书段拼到首条消息，前缀声明「以官方说明书为准」——改 docs/terminal-guide.md 即改注入，零漂移
- **测试打桩**（test_projects_api.py）：端点测试 monkeypatch `get_agent`/`_require_bound_agent`/`_ws_project_call`（记录 msg 断言转发字段），零 WS 网络；DB 走本地真实库，项目名带前缀 teardown 统一清

## 权限

| 角色  | 聊天 | 后台管理 |
|-------|------|---------|
| admin | ✅   | ✅      |
| user  | ✅   | ❌      |

## 统一异常体与请求追踪（T66-4，2026-12-11）

所有错误响应统一结构 `{"code", "detail", "request_id"}`，四来源全覆盖（`api/v1/exceptions.py` 注册于 `api/main.py`）：

- **AppError**（应用内 raise）→ code=status_code，detail=user_msg
- **HTTPException**（FastAPI 原生）→ 同结构
- **RequestValidationError 422** → detail=「请求参数校验失败」总提示 + `errors` 字段级明细（loc/msg/type，前端 `_errorDetail` 优先取 errors[0].msg 展示具体字段错误）
- **兜底 Exception 500** → 人话「服务器内部错误，请稍后重试」不泄露内部信息，堆栈仅服务端日志

**request_id**：request_id_middleware（最外层）每请求生成 uuid，响应头 `X-Request-Id`（CORS 已 expose）+ 错误体同值——用户报错可回传排查对应日志。中间件直返的 401/403/429 同口径带 request_id。

新端点 raise 错误一律用 AppError 子类（Unauthorized/Forbidden/NotFound/BadRequest/InternalError），不再裸 raise HTTPException；中间件内不可 raise（ASGI 层不被 handler 接管，直接返回 JSONResponse 并用 `_err` helper）。

## 异步纪律（T66-1，2026-12-11）

单 worker 下事件循环是全局命脉——**async 路径内禁止直接调用同步 DB/Redis 操作**：一律 `await asyncio.to_thread(...)`（中间件鉴权查库/限流 INCR/并发登录校验已全部改造为范式）。认证态缓存 `authstate:{uid}`（tv/frozen/exists，TTL 60s）命中则零 DB 查询；**改密/吊销 token/冻结解冻三端点必须调 `invalidate_auth_state(uid)` 主动失效**（新加 token_version/frozen 变更点同步补，否则缓存延迟 ≤60s 才生效）。

## 安全须知

- `.env` 已被 gitignore，永不提交
- API Key 从环境变量读取，不在源码硬编码
- URL 爬取有 SSRF 防护（内网地址拦截）
- JWT 鉴权中间件统一验证
- API 全局限流：Redis 优先 + 内存降级（`api/v1/ratelimit.py`）
- 登录限流 5次/60s，通用 API 60次/60s，上传 10次/60s
- **登录失败锁定（2026-11-19 窗口化 + 审计，迁移 0036）**：15 分钟窗口内连续失败 5 次锁定 15 分钟——锁后计数清零、过期惰性清理（此前实现是「累计 5 次」：计数只在成功登录时清零，几天前的失误永久攒着，任何知道用户名的人 5 次错误密码即可近似永久锁死账号 = DoS 向量）；每次登录尝试落 `login_attempts` 审计表（result: success/fail/locked/frozen + IP/UA/原因）——后台仪表盘「账号监控」卡可见，冻结排查不再靠猜
- Nginx 层安全响应头（CSP/HSTS/X-Frame-Options 等）
- 知识库 zip 上传三道闸（条目数/总体积/压缩比/单成员上限 + 逐成员解压 + 路径校验 + 流式写盘 300MB 上限，`api/v1/knowledge/router.py` `_safe_extract_zip`；测试别用 admin/admin123 撞登录——连跑 5 轮会把本地 admin 锁死 15 分钟，conftest 已改自建测试账号）
- **S2 部署面（2026-09-25）**：nginx 安全头收口到 `deploy/snippets/security-headers.conf`（CSP 先 Report-Only）+ `sandbox-headers.conf`（iframe 端点无 XFO）；80 默认块改 301；MySQL 3307 只绑 127.0.0.1（公网关闭，db/merge.py 走 SSH 隧道）；Milvus 不发布端口；Redis requirepass（REDIS_PASSWORD，`db/redis_client.py` + `settings.REDIS_CONFIG` 两处连接点）；应用账号改最小权限（S3.5 随部署执行）

## 成本护栏（2026-09-11）

- 注册默认关闭：`REGISTER_OPEN`（.env，默认 false；用户由管理员后台创建，或开关打开后走 /auth/register 恢复注册逻辑）
- 每日消息配额：`DAILY_MESSAGE_QUOTA`（默认 50 条/用户/天，admin 不限；/chat/stream 入口 Redis 计数 `quota:msg:{uid}:{date}`，Redis 故障降级放行）
- **分析技能包计费（0037，2026-11-19 盈利第一批；订阅档 0039，2026-11-21 盈利第二批）**：脚本执行按次收费——免费额度 `script_free:{uid}` Redis 累计计数（默认 2 次，免费调用也记账 price=0）→ 额度用尽走余额扣费（余额=收款−billed，与欠费同口径）→ 不足拒绝（Agent 侧 `_billing_guard` 前置检查转述引导充值，拒绝态 30s 缓存防刷、任何异常 fail-open 不炸脚本链路）。`script_calls` 表记账，billed 并入 `query_user_cost`（欠费阈值自动涵盖）；配置热更新 `models.json _billing`（GET/PUT /admin/billing + reload_script_billing；env 兜底 SCRIPT_BILLING_*）；原则=免费额度「刚好不够用」、绝不给无限量。**订阅档（0039）**：`user_subscriptions` + `subscription_purchases` 两表（迁移 0039）——订阅+用量混合（调研结论：低月费含额度+超额按用量）；`check_script_access` 优先级=订阅额度（CAS 原子消耗，订阅期内不动免费额度）→ 免费额度 → 按次扣费；购买=扣余额（订阅费经 purchases 表并入 billed，扣不动余额的 bug 从设计上排除），续费/换档=到期顺延+额度累加，过期自然回落；档位热配置 `_billing.subscriptions`（默认两档：专业月卡 ¥29/60 次、企业月卡 ¥199/600 次）；端点 `GET/POST /api/v1/auth/subscriptions`（购买余额不足 402 人话）；前端=充值页订阅卡（确认弹窗+余额引导充值）+ 后台「设置 → 分析技能包计费」卡（开关/免费次数/单价/档位增删改，热生效零重启）；测试 test_subscriptions.py 7 项
- **Token 用量记账（token_usage 表，2026-10-22 修复上线）**：lc.get_llm 挂 UsageTrackingHandler 回调记账（流式自动 `stream_usage=True`——DeepSeek/豆包 Ark 实测支持 include_usage；handler 构造绑定模型名——流式 invocation_params 拿不到 model；缓冲 50 条/10s 冲刷）。曾两个叠加 bug 致零数据：`_maybe_interval_flush` 赋值未声明 global 抛 UnboundLocalError 被吞 + `rows, _buffer[:] = _buffer, []` 切片赋值把同对象 rows 清空（`_drain_buffer` 修复，测试锁死）。仪表盘「本月 API 成本」与「成本分析」Tab 消费 MODEL_PRICING 折算
- **前缀缓存策略（2026-10-22 探针实测）**：DeepSeek 官方端点**自动前缀缓存**（连续请求命中 `prompt_cache_hit_tokens`，命中价 0.1 元/1M ≈ 未命中 1/5）；豆包 Ark 无自动缓存（cached_tokens 恒 0，显式上下文缓存 API 挂账）。**Prompt 组装纪律：静态在前、动态收尾**——system = 静态人设提示 → 日期 → 自报 → 用户记忆（记忆已从最前移尾，折叠变化不击穿前缀缓存）；新增 prompt 组装先问「动态内容是否放在了静态前缀之前」
- **记账全链路覆盖（2026-10-22 补全）**：get_llm 自动记账（`usage_purpose` 参数区分用途：chat/title_gen/memory_fold/planet_article/audit/mode_router/bind_tools/embedding/search/claude_bridge）；**部署 Agent 经 `/api/v1/agent/usage` HTTP 上传**（此前 Agent 侧无 MySQL 用量全部丢失）；Embedding（rag.get_embeddings 记 usage.total_tokens）、DeepSeek 官方搜索（per_call 定价 0.005 元/次，`deepseek-search`）、CC 桥接 SDK（message_start/message_delta 提取 + cache_read）均已记账。cache_hit_tokens 列（迁移 0019）记录前缀缓存命中。**语音/TTS（火山服务端计费）仍不可见（挂账）**；新加 LLM/计费调用点必须接 record_usage
- **成本指标体系 v2（2026-10-22）**：`query_cost_analytics` 返回 overview（总成本/单条消息成本/缓存命中率/调用次数）+ 日成本趋势 + 用途成本拆分 + 每模型效率（均 tokens/占比）+ 用户成本 Top10；多维度成本按「细粒度 SQL 聚合 + Python 按模型定价折算」；成本精度 4 位小数（小金额不被 round 2 吞成 ¥0）
- 语音总开关：`VOICE_ENABLED`（voice/start 与 voice/tts 检查，关闭返回 503）
- 网站访问统计：`visit_log` 表（Alembic 0005）+ 公开 `POST /api/v1/stats/visit`（前端 LandingPage/AboutPage 埋点，全局限流保护）+ 后台仪表盘 PV/UV/7 天趋势

## 高并发预案（2026-12-10 立项，方案 plans/scalability-transition-2026-12.md，阶段 0 已落地）

- **消息表归档**：迁移 0046 `ai_chat_archive` 冷表 + `scripts/archive_messages.py`（N 月无活动会话整体搬冷表，默认演练、`--apply` 才动、按 id 段分批、主键=原 id 天然幂等）。**读路径 db.get_chats 热冷合并**——归档会话回看无感、归档后继续发言（会话复活）历史不丢。触发口径：ai_chat 行数逼近 `CHAT_TABLE_WARN_ROWS`（500 万）才归档，平时不动
- **/health 监控告警**：DB 连通 + ai_chat/archive 行数 + 作业积压（60s 缓存防监控高频重查询），超阈值 `CHAT_TABLE_WARN_ROWS`/`JOBS_BACKLOG_WARN` 或 DB 不通 → `degraded`——火山云监控拉 `/health` 配置告警（launch checklist 挂账项闭合）
- **LLM key 池接口预留**：lc.py `get_provider_keys`（env `{PROVIDER}_API_KEYS` 逗号池 + 存储单 key 去重保序）+ `KeyRotator`（pick/mark_failed 占位）——阶段 2（LLM 并发瓶颈）接入轮询/故障摘除，阶段 0 行为零变化
- **优雅停机**：api/main.py lifespan 关停时清扫器收尾 + 全部 WS `close(1001, "服务器重启")`；客户端（job_poller）jitter 退避 `[backoff, 1.5×backoff]` 防重启雪崩（实测：后端重启 20s 内设备自动恢复轮询）

## 数据库迁移

使用 Alembic 管理增量迁移（替代原来的原始 ALTER TABLE + try/except）。

```bash
alembic revision --autogenerate -m "描述"   # 自动检测模型变更
alembic upgrade head                          # 应用到最新
alembic downgrade -1                          # 回滚一个版本
# 或使用辅助命令
python -m db.migrations.helper revision -m "描述"
python -m db.migrations.helper upgrade
```

`AgentDatabase._run_alembic_migrations()` 在每次启动时自动调用 `alembic upgrade head`，失败时降级到 `create_all()`。

**迁移幂等纪律（2026-10-30 生产事故，务必遵守）**：
1. **每条迁移必须幂等**——create_table 前用 `inspect(bind).get_table_names()` 守卫、add_column 前查 `get_columns()`。事故：`_run_alembic_migrations` 失败 → create_all 兜底按新模型建出表（alembic 版本未戳）→ entrypoint 再跑 `alembic upgrade head` 撞「Table already exists」→ 容器崩溃循环 → 全站 502。幂等迁移 = 任何中间态重启都能自愈（跳过已存在、补齐缺失），无需人工修库。
2. **重写迁移文件必须保留 revision/down_revision 块**——曾漏写导致 alembic「Could not determine revision id」；`test/test_migrations_sanity.py` 锁死（每个文件可导入 + revision 唯一 + 链连通）。
3. 迁移失败降级 create_all 的兜底保留（新模型无迁移文件时建表），但幂等迁移保证它不再制造死循环。

## 会话总结惯例

每次对话结束时，用表格总结本次修改的内容和对应的 commit，方便回顾。

示例格式：
```markdown
| 提交 | 内容 |
|------|------|
| `abc1234` | 修复了什么 + 改了什么 |
| `def5678` | 新增了什么功能 |
```

## CI/CD

GitHub Actions（`.github/workflows/ci.yml`）：
- 后端：pip install → pytest → 语法检查
- 前端：npm ci → tsc → lint → build
- Docker：构建验证后端镜像 + 前端镜像

**服务器部署**：首次部署跑 `bash deploy/setup-docker.sh`（安装 `deploy/docker-daemon.json` 镜像加速：xuanyuan/1ms/daocloud 三源容错，重启 Docker 并验证拉取 node:18-alpine）；后续更新 `git pull` + `docker compose up -d --build`。国内服务器直连 docker.io 不稳，daocloud 公益源曾 502（2026-10），勿删三源容错结构。

**部署防复发纪律（2026-11-16 用户立规「部署不要再出问题」，事故复盘：8 小时镜像拉取×3 + resolver 卡死 7.5 小时）**：
1. **推送前本地跑 `python scripts/predeploy_check.py`**——镜像源可达性 + 服务器依赖清单清华源 dry-run 全量解析 + Dockerfile 续行完整性，全绿再推
2. **构建失败第一动作 = 拿完整日志**：`docker compose build 2>&1 | tail -60`，贴完整错误——禁止盲猜镜像源/包版本
3. **Dockerfile 分层纪律**：大依赖（numpy/scipy/pandas/playwright 等）冻结在 `COPY requirements.txt` **之前**的独立层（改动小依赖不重装大包）；新增依赖只落在小包层
4. **下载源纪律**见上节（一律国内镜像、配置前 curl 验证）；torch 系检索依赖已移出服务器镜像（用户拍板「直接不用了」，本地开发保留）
5. CI 的 docker-build job 只在 GitHub 触发（推 Gitee 不触发）——本地 predeploy_check 是主要防线
6. **freeze 快照漂移**（本次 too deep 根因）：requirements 是快照——新增依赖后 freeze 版本与依赖树不一致（idna==3.11 vs httpx2 需 >=3.18）。新增 Python 依赖的标准流程：本地装 → 重新 freeze 并 diff 同步漂移 → 依赖组整体锁定本机成功版本 → predeploy_check 完整解析（禁止 --no-deps）

**EIP 带宽教训（2026-10-23 移动端白屏排查）**：实例出口带宽 1Mbps 实测聚合仅 ~130KB/s——Agent exe 自动更新下载（200MB，同机 `/downloads/yuanai-agent.exe`）期间把带宽占满，全站请求排队超时，移动流量（路径差）首当其冲白屏转圈；修法：火山控制台 EIP 改**按流量计费**（带宽上限升到 100Mbps）或升固定带宽，静态资源/exe 长远走 CDN。代码侧已核实无责：路由懒加载+首屏 ~86KB gzip 本就达标。

`deploy/Dockerfile.backend` 注意：安装 torch 前必须先预装 `Jinja2`/`typing_extensions`（清华源、精确名称、版本与 requirements.txt 一致）——torch 依赖声明的小写/连字符写法会被新版 pip 严格校验判为不一致，丢弃 pytorch 索引 wheel 转 sdist 构建，而该索引不托管 flit_core 导致构建失败。改动这条 RUN 时勿删预装行。

## 开发待办看板（2026-11-15 用户建立）

`plans/todo-2026-11.md` = 全局待办/挂账/已完成的一张表索引（T1-T12 + 建议执行序）——细节以各方案文件为事实源；**维护约定**：批次落地时同步改两处（看板状态列 + 对应方案文件状态段），新增立项先登记方案文件再挂行。基线 `develop` @ aa9d5c9（2026-11-15）。

## 下载源纪律（2026-11-15 用户立规：「以后下载都走国内镜像」）

所有下载类配置一律国内镜像，禁止境外直连——新增任何依赖/下载先问「走哪个国内源」：
- pip：清华源（Dockerfile.backend 主源）；**torch：阿里云 pytorch-wheels**（download.pytorch.org 境外直连曾卡 50+ 分钟）
- npm：npmmirror；apk：阿里云→清华→中科大三源容错；apt：阿里云 debian 源
- docker 镜像：/etc/docker/daemon.json 三源容错（xuanyuan/1ms/daocloud）
- 排查口径：grep deploy/ 与 scripts/ 不得出现 download.pytorch.org / pypi.org / registry.npmjs.org / deb.debian.org 直连（国内镜像 URL 除外）
- **配置镜像前先验证**（2026-11-15 用户批评「先看一下有没有，别等出错了再改」）：curl 确认镜像可达 + 所需包/版本真实存在（如 torch-2.13.0+cpu-cp310-manylinux_2_28_x86_64 在 SJTU 有、阿里云 pytorch-wheels 已下线 404）——验证过了才写进 Dockerfile/配置

## 合规整改（2026-10-29，C1-C11 全清，审计依据 docs/compliance-audit-2026-10.md）

面向公众的生成式 AI 服务合规基建 **C1-C11 全部落地**：C1 GPL 排除 / C2 记忆 IDOR / C3 图片鉴权 / C4 注销级联 / C5 AI 标识（徽标+复制导出+aigc 落库+朗读提示音）/ C6 内容安全闸双向（输入拦截+输出审核自动工单）/ C7 举报工单+冻结申诉 / C8 桥接白名单复用+服务端固定提示 / C9 出境开关 / C10 爬虫收口 / C11 协议三件套+登录勾选+备案页脚。

- **迁移 0021**：ai_chat.aigc、ai_chat_reports.source(user/auto)+kind(message/appeal)、users.freeze_reason+agreed_at
- **C6 输出审核**：`_output_audit`（chat/router.py）缓冲流全文，done 时关键词审核——命中审计+自动工单（source=auto）+ `compliance_warning` SSE 事件（前端气泡挂警告条，MessageBubble complianceWarning）
- **C7 申诉**：登录 403 附冻结原因与申诉指引；`POST /auth/appeal` 公开端点（校验前置，配额仅有效申诉计 3 次/IP/日）→ kind=appeal 工单
- **C8**：/stream target=claude 与 /claude-stream 同白名单（CLAUDE_BRIDGE_ALLOWED_USERNAMES）；system_prompt 服务端固定（settings.DEFAULT_CHAT_SYSTEM_PROMPT 与前端 SYSTEM_PROMPT_BASE 同文；后台 chat_system_prompt 热更新覆盖）
- **C9**：`config/settings.py` LLM_BASE_URL_ALLOWLIST（自定义模型 base_url 白名单 fail-closed，默认境内+本机）/ OVERSEAS_BASE_URL_ALLOWED / OVERSEAS_LOOKUP_ENABLED（DDG/PubMed 默认关）；claude_loop.endpoint_compliant（ANTHROPIC_BASE_URL 未设或官方端点 → SDK 不启用/降级 CLI，终端 /claude 同拒）
- **C10**：`yuanai_core/pure/crawl_compliance.py`（robots 判定缓存 1h + 同域限流 1s + 统一 UA XiaoYuanBot/1.0 + guarded_get 三段式）；通用网页采集/fetch_url/check_url 全走合规链路；open_custom_url 加 validate_url（内网/file 拒）；小猿众包 15 工具下线（_preset_tool 开关，XIAOYUAN_PRESET_ENABLED=1 恢复）；示例数据改合成（data/user/from/，未入库）
- **C11**：docs/agreements/{用户协议,隐私政策,服务规则}.md → `GET /api/v1/docs/agreement/{terms,privacy,rules}`（公开，改文档即改页面）→ 前端 AgreementPage（/terms /privacy /rules）+ 登录强制勾选（未勾选不可登录）+ `POST /auth/agree` 留痕 agreed_at；ICP 页脚（Landing/Login/Agreement，鲁ICP备2026043700号）
- **测试**：test_compliance_batch.py 14 项；全量 565 过 2 跳过
- **C6 教训（前会话修复）**：/stream 读 `req.messages` 但 ChatRequest 字段是 `history`——曾致所有 /stream 500
- **剩余**：运营面——算法备案/大模型登记（向网信办提交）、公安联网备案、Privacy 第三方清单随部署 .env 开启项同步；C6 语义审核接模型审核 API、TTS 隐式标识挂账

