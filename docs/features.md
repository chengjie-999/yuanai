# 产品功能细节（T24 从 CLAUDE.md 拆分，2026-11-22）

> 对话界面/娱乐模式/消息id/多端同步/安装器/知识星球/记忆/计划/桌宠/终端/语音/工具系统/大屏——各功能演进历史。

## 云边连接 v2（2026-12-10 T61，方案 plans/cloud-local-connection-v2-2026-12.md；细节以方案文件为事实源）

- **连接=作业队列**：云端 `agent_jobs` 表 + 本地 HTTPS 长轮询（GitHub runner 同款）——离线任务排队不丢（10 分钟超时重排 3 次）、云端重启队列在 DB、每次轮询即存活证明（心跳/重连调参消失）
- **配对=设备码（替换安装码）**：本地首启显示 6 位码 + 网址 cjyuanai.cn/device → 已登录网站输码（`/device` 页，6 位数字输入框）→ 本地 5s 轮询拿凭据。码 15 分钟过期、5 次错锁定；网站侧「我的设备」列表可解绑（解绑后本地自动引导重新配对）
- **双协议过渡**：老 WS 客户端兼容期一至两个版本；云端按在线状态自动分流新旧客户端
- **Agent 页**：设备绑定卡（设备列表+解绑）+ 安装码卡标记「旧版」；设置面板重新配对卡（tray 显示码+状态，重新生成按钮）；菜单「重新配对（换账号）」

## 对话界面

业务入口。域名根路径 `/` 是**免登录的官网公开首页**（LandingPage，静态内容 + 基础 SEO + 神经元网络 Hero 背景 `NeuralBackground.tsx`，零依赖 Canvas，主题跟随明暗），`/about` 是**关于我公开页**（个人简历，匿名署名），两者共享 LandingHeader（首页/关于我们导航）。**SEO 预渲染（2026-10-26）**：`frontend/scripts/prerender.mjs`（puppeteer-core + 本机 Edge/Docker chromium，`npm run prerender`，构建后脚本）——`/` 与 `/api-docs` 渲染为静态 `dist/index.html` / `dist/docs/index.html`（对外 `/docs`，浏览器访问经 /docs 路由重定向 SPA）；`public/robots.txt` + `sitemap.xml`；`usePageMeta` 按路由 title/description/og/canonical；index.html 含 noscript 业务介绍；Dockerfile.frontend 构建链已接（apk chromium）。聊天页在 `/chat`（ProtectedRoute 保护，未登录跳 `/login`，登录后落 `/chat`），Header 按登录态显示「进入对话」/「登录」。聊天欢迎页居中显示输入框，历史对话以群聊形式展示：

- **首屏加载壳（2026-10-23）**：`frontend/index.html` 的 `#root` 内嵌纯 HTML 转圈+「加载中/检查网络」提示（含暗色媒体查询），JS 未到达时不再纯白屏——React createRoot 挂载时自动整段替换，零 JS 依赖
- 蓝色 = 小元AI（统筹）
- 棕色/橙色 = Claude Code（本机桥接）
- 紫色 = 数据分析 Agent
- 青色 = 数据采集 Agent
- 橙色 = 自动化 Agent

每个 Agent 气泡上方有彩色标签和身份标识，工具调用卡片显示 Agent 归属。

**思考/工具/回答时序交叉渲染（2026-10-19）**：模型输出顺序 = 思考→工具调用→思考→…→最终思考→正式回答。气泡内不再把思考堆顶部——每段思考快照到其触发的工具卡上方（tool_start 时取累积 reasoning 并复位重计），首个 token 时剩余思考存为「最终思考」（`finalReasoning`，META 短键 fr）置于回答上方；旧消息整段 reasoning（META.r）兼容渲染在折叠区顶部。折叠区标题「思考 (Xs) · N 次工具调用」，流式期间展开、完成后默认收起（用户手动了则不干预）。

**@指定智能体（群聊式定向）**：输入区 @ 按钮（或输入 `@`）弹出选择面板（**统筹/自动化/Claude**，融合后分析/采集并入统筹不再单独指定），选定后本条消息确定性分派。分派链路：`target_agent` 字段贯穿 ChatRequest（云端 models/schemas → chat/router → ws_client）→ Agent 端 `agent/main.py` + `agent/tray.py` 的 `route()` 三路分派（mode=claude 桥接 / target=automation → `Orchestrator.stream_target()` 直接调 automation Agent / 其余统筹）。`stream_target` 与 delegate 工具共用 `_extract_tool_output`（图片/大屏/HTML 协议提取）。**群聊规则（微信式群聊定位）**：本地 Agent 离线时子智能体在 @ 面板置灰不可选（不做云端角色冒充），@Claude Code 需桥接在线；离线降级 role_hint（仅 API 直调时）强制身份不自称小元AI。

**多智能体窗口 P0+P1（2026-11-13，方案 plans/multi-agent-windows-2026-11.md v2：对话式 AI vs 长任务智能体双形态）**：P0 会话打标——`chat_session.agent_kind`（迁移 0031，chat/claude/automation，server_default=chat）：`POST /chat/session/new` 带 agent_kind（白名单外回落 chat）、`GET /chat/sessions?agent_kind=` 过滤（空=全部）、`/chat/save` 执行窗口跳过记忆折叠/自动整理/AI 自动标题、分享仅 chat kind（share.py 400）；旧 @私聊会话按标题推断回填（`0031.infer_legacy_kind`，幂等）。P1 前端——**侧边栏智能体切换器**（「新对话」上方横向平铺 小元/CC/自动化，排序用户拍板 CC 主力；`WINDOW_AGENTS` config/agents.ts；在线点绿/灰，离线可点看历史）：点击切换窗口=会话列表换 kind + lastSid 记忆（localStorage `agentLastSid`，无会话自动新建）+ 执行窗口固定定向该智能体（复用 dmTargets 路由：CC 走 claude-stream、自动化 /stream target=automation 200 条截断）；「新对话」=当前窗口新会话；执行窗口壳（身份/在线/最近活动条）+ 输入区占位「向 XX 下达任务…」+ 隐藏 @（固定定向）；**@ 面板「小窗」按钮移除**（openDirectChat 退役，窗口切换器替代）；娱乐模式隐藏切换器并强制回小元窗口；ChatView 推荐问题仅对话窗口。P2 执行时间线——MessageBubble 双形态 `variant: chat|exec`：exec=扁平块全宽灰底（Linear 式左色条）+ 操作行裁剪（仅复制/修改，去朗读/点赞/点踩/举报/重生成/继续/追问）+ 自动朗读与语音通话仅对话窗口 + 空态任务引导；思考折叠/终端面板/审批卡/流式替换全复用。P3 委派任务卡——**主对话不再出现 CC/自动化 聊天气泡（2026-11-13 用户拍板「小元里怎么还有艾特和cc的聊天气泡」）**：委派消息以带边框卡片呈现（身份+状态徽章 执行中蓝脉冲/完成绿/失败红/停止灰 + 执行摘要折叠 +「去执行窗口」按钮），卡片无点赞点踩朗读重生成追问；**@ 按钮/面板从主对话完全移除**（智能体切换走侧边栏切换器，派活由统筹自主委派 delegate 工具或切窗口直达；targetAgent 定向 chip 与 InputArea @ 面板相关代码退役）；「后台执行中」指示条按智能体分组（计划队列 + CC 活动心跳 <60s 判定）。**朗读双音轨修复（同日）**：stopReading 作废在途分段循环 seq——此前只暂停当前 Audio，另一气泡接走朗读时前气泡的预取/在途段继续 pump → 小元与 CC 两段同时播。**#16 委派双写（2026-11-13 落地，纯前端零后端）**：流结束落库时 `persistWithDelegationSplit` 把主对话里统筹委派 CC/自动化 的执行段（sender=claude/automation 的 assistant 消息）从主对话落库中剥出，**全量落执行窗口会话**（读旧+拼新=全量替换语义天然幂等，本轮用户原话作指令块一并落）；主对话只落一条**任务卡摘要消息**（META 短键 `w`=窗口会话/`wk`=窗口类型，msgType=note）——60 条截断不被执行日志吃掉；「去执行窗口」按 w 精确定位执行会话（handleSwitchKind 支持 sidOverride）；任务卡执行中显示 CC 最近活动（ccActivity 心跳）；@ 粘性定向（activeTargets）随本批退役（state/localStorage/prefs 读写全清，后端 prefs 白名单键保留兼容旧客户端）；双写任何失败退回全量落主对话（不丢数据）。挂账：执行窗口真·多流推送（15s 增量轮询已覆盖跨端委派可见性，随 #30 重估）+ diff 高亮（任务 #18）。**任务卡事件双流（T3/T4，2026-11-21 落地）**：云端 `_task_events`（api/v1/chat/router.py——委派工具起止 → task_event：tool_start→running / tool_end→done / 流异常终止 stream_end→stopped，`_DELEGATE_TOOLS` 表 claude/automation，桥接路径接入 + open_delegates 追踪未收尾委派；与 tool 事件并行不互斥）→ 前端 ChatPage 消费 task_event → `liveDelegates` 状态 → 「后台执行中」指示条按智能体分组实时显示「CC/自动化 委派中」（点击切执行窗口），停止/流结束清理；落库双写仍由 #16 persistSession 前端承载（任务卡摘要 + 执行窗口全量）；云端回退无委派工具天然无任务卡。测试 test_task_events.py 4 项。**星型通话制 P0（T30，2026-11-30，方案 plans/agent-relations-2026-11.md 任务 #1-#5）**：委派事件全链升级——①任务信封：task_event 带 task_id（"c"+16hex）+ agent + status（working/done/failed/cancelled）+ phase/progress/duration_seconds；agent_calls 表（迁移 0042，inspect 幂等守卫）记每次通话（goal/摘要/产物/时长/错误），流异常收尾补 cancelled 终态不残留 working 行；②**SSE 按 target 分流**：委派执行事件（工具卡/进度/图片/大屏/HTML）被 _exec_event_route 捕获进 journal，flush_call 服务端直写执行窗口会话（指令块 "i"+task_id / 执行卡 "d"+task_id 幂等，产物图片/大屏/HTML 一并落窗口），主对话 SSE 只收任务卡事件——三条污染根因（执行内容进主对话/回灌撑爆统筹上下文/执行日志落主对话）全消除；③**摘要制**：flush 返回 ≤1500 字摘要 + artifacts 产物引用 → 附着终态事件 → agent_calls 落库 + write_call_note 服务端注入主对话摘要卡（msg_id "n"+task_id，正文=摘要+执行窗口引用+通话时长+产物计数「通话 X 秒 · 产物 N 件」，失败/中断带错误与停止标记）；统筹上下文零执行内容；④**通话卡升级**：前端 liveDelegates 升级携带阶段/进度（指示条「XX 执行中 · 阶段 N%」），终态暂存 pendingCallNotesRef 流结束统一追加摘要卡（与旧摘要卡同构同 id，保存幂等；停止生成/断流/超时三路径均补）；跨端/刷新由既有 15s syncPoll 追平服务端注入摘要卡；旧前端 persistSession「剥」保留兜底（异常路径双写互斥：服务端已写摘要卡的 kind 前端不再重复生成摘要）；LangGraph v2 同调用双发 start 防重（复用同一通话）。测试 28+ 新用例（test_exec_journal/test_call_log/test_task_events）+ DB 冒烟。**星型通话制 P1-6 前端智能体清单（T30，2026-11-30，方案任务 #6）**：侧栏切换器从三窗口写死升级为智能体清单——①**统筹置顶固定行**（「统筹 · 小元AI」全宽一行，云端恒在线绿点，待审批红点=10s 轮询新端点 /chat/approvals/pending 按 user 归属计数（approvals 注册表 _PENDING 值从裸 Future 升级为 {"fut","user_id"}，await_decision/resolve_decision 适配；gate_wait 传 user_id），红点引导回主对话处理审批卡）；②**本地动态清单**（第二行 CC/自动化两键）从用户侧 /agent/status 注册表派生：在线状态实时、悬浮提示=设备名+能力声明（能力名中文标签化：script_* 走 SCRIPT_LABELS、analysis/collection/automation/claude_code 兜底映射），离线置灰+下载安装提示不变；③窗口切换（lastSid 机制）沿用；未读红点挂账（需 last-seen 追踪，远期）。**星型通话制 P1-7 Agent 会话视图（T30，2026-12-01，方案任务 #7）**：执行窗口升级为 Agent 会话视图（对齐 Claude Code Agent View）——①**身份卡**：在线状态 + 能力声明 chips（该窗口 agent 多设备能力并集，中文标签同 #6 口径，最多 4 枚）+ 在线设备悬浮提示 + 「任务 N」开关；②**Agent View 式任务列表面板**：新端点 GET /chat/calls/by-agent/{agent}（agent_calls 跨会话只查自己，新→旧，白名单外 400），15s 轮询——一行一个通话任务（状态点 执行中脉冲/已完成/失败/已取消 + 通话时长 + 开始时间 + 产物数）；行点击 **attach 进入**=窗口只显示该通话指令块（i+task_id）与执行卡（d+task_id）（过滤横幅显示任务名，可退出；直聊发消息自动退出过滤）；行尾箭头 **peek**=展开最近一轮摘要/失败原因不离开列表；桌面右侧面板/手机右侧抽屉两形态；③直聊输入框沿用（chat_backend=local 固定定向）；记忆入口随 #9 网页记忆页上线补挂。测试 test_agent_calls_api 2 项（归属/白名单/401 + 会话维度端点回归）+ E2E 9 项全绿。**星型通话制 P1-8 Agent 管理页关系图（T30，2026-12-01，方案任务 #8）**：Agent 页新增「智能体关系」卡——内联 SVG 星型图（零图标库）：云端统筹居中蓝（恒在线绿点）、CC 棕/自动化橙环绕，虚线箭头连线=委派关系，线上标通话统计「N 次 · 总时长 X · 最近 MM-DD HH:MM」（零通话标「尚无通话」），执行中节点脉冲环，节点在线状态点与侧栏清单同口径（/agent/status）；**点击本地节点 → `/chat?kind=` 深链直达该 agent 会话窗口**（ChatPage 挂载 init 消费参数并移除，切换成功回落主对话；关系图=操控面）；数据源新端点 GET /chat/calls/stats（agent_calls 按 to_agent 聚合次数/总时长/最近通话/执行中数，只查自己，零通话也返回两个 agent 0 值），15s 轮询。测试 test_agent_calls_api +1 项（聚合口径/他人隔离/401）+ 全量 1167 + E2E 9 + 前端 build 全绿。**五角度代码审查（2026-11-13，f58730a）22 项确认修复**：状态与落库一致化（防历史委派块重复拆分/feedback 下标重映射）、自动建窗补定向+窗口类型兜底、chat 列表显式过滤、saveMessages 成败可感知+loadMessages null 区分空会话、多智能体委派分组落库、三条落库路径统一、切换全链 seq 守卫、执行窗口强制本机+隐藏模式菜单+执行中隐藏跳转按钮、朗读 aborted 标记、终端 /sessions 过滤、历史加载失败阻断发送。审查教训：**「失败兜底」必须让失败可感知（api 层吞错=兜底死代码）；「状态替换」必须校验并发期间尾部同一性**。

**对话内嵌终端面板（P2 产品愿景，2026-10-23）**：命令类工具调用（args 带 command 的 Bash + Read/Write/Edit/Glob/Grep）不再逐张工具卡——`MessageBubble` 把**连续的命令类调用合并**为 `TerminalView` 终端面板（`frontend/src/components/chat/TerminalView.tsx`）：等宽字体、**主题适配（2026-11-13 用户拍板：亮色=浅色面板 #f1f5f9+深字，暗色=恒深色 #0d1526+浅字；`--terminal-*` CSS 变量双主题）**、「终端 · N 条命令」头部折叠（中性半透明叠层）、`$ 命令` 行 + 输出区（2000 字截断、180px 内滚）、逐命令复制（yuan-tip，复制后 1.5s 打勾）；`isTerminalCall` 判定 exports 共用。普通工具（搜索/脚本/计划）仍走 ToolCallCard 不变。

**移动响应式 P5（2026-10-24，产品愿景收尾）**：① 共享 `hooks/useIsMobile.ts`（≤768px + resize 监听）；② **PlanetPage 移动端侧栏抽屉化**（目录三横线按钮 + 左侧 280px 固定栏变 translateX 抽屉 + 半透明遮罩，选中即收起，标题副文案隐藏）——此前手机上是 280px 栏挤死内容区；③ SettingsPage/UserPage 移动端紧凑 padding；④ **HEIC 上传**：iPhone 原片解码失败不再原样回传（撞 nginx 20m），提示转 JPG；⑤ **localStorage 安全读收敛**（ThemeContext/useAutoRead/AuthContext/ChatPage/KnowledgePanel 全部 try 包裹或走 getToken——存储受限环境不崩）；⑥ NotFoundPage 100vh→100dvh；⑦ 语音通话 `isSecureContext` 前置检查（HTTP 环境麦克风必失败，通话卡内直接提示 HTTPS）。⑧ **PWA 添加到主屏幕（T17，2026-11-18，方案 plans/pwa-home-screen-2026-11.md）**：manifest + PIL 重绘吉祥物图标（`scripts/gen_pwa_icons.py`）+ SW 最小壳（**/api/ /downloads /docs /share 永不缓存**、微信 UA 不注册 SW——避让、不 skipWaiting 新版本下次启动生效）+ Android beforeinstallprompt 一键安装（`hooks/useInstallApp.ts` 模块级单例）+ iOS 分享引导（无安装 API 不 hack）+ 设置页安装卡/对话页安装横幅（拒绝记档不再烦）。⑨ **长按三层体系 + 生成中排队（T16 批次 2，同日）**：消息长按菜单（L1）与块级菜单（L2，`BlockLongPress` 标 `data-block-area`，行计时器命中块内跳过）互斥；微信内块长按不弹自定义菜单、HTML iframe 不注入长按桥接（避让）；查看器去桥接 srcDoc + `isZoomViewerOpen()` 标记（放大后长按彻底不生效）；生成中 Enter = 排队（上限 5、流完成/停止链式出队、切会话清空、voiceMsgId 透传防转录二次落库）。**挂账：SSE 自动重连**——错误卡+重新生成已兜底，主动重连会重复发送（消息无 id 无幂等键，架构债未清前不做）。

**群聊说话人协议（信封化，2026-10-11 升级）**：身份从「正文【xx】前缀靠模型写」升级为**信封元数据**（sender/recipient/turn/type，编排代码填，模型碰不到）+ **视图滤波**（每个 Agent 只看自己该看的部分）。核心：`yuanai_core/core/message.py`（Envelope 编解码，短键 s/rp/tn/ty，与前端 encodeMsg/parseHistory 对偶）+ `yuanai_core/core/views.py`（`view_for(agent, messages, self_senders, envelopes)` 七规则滤波 + `compose_target_prompt`）。信封过云端的载体 = ChatRequest **并行数组 `envelopes`**（build_input_messages 会重建 dict 丢附加键）；落库 ai_chat 四列（迁移 0014 + 自包含 backfill：user→'user'、assistant→META.s 或 orchestrator）；读取优先级 列 > META > 缺省；全空信封退化直通（旧数据兼容）。裁剪点四处：云端 /stream 与 claude-stream 回退分支、本地 Orchestrator.stream、stream_target/delegate_fn。tool_start/tool_end 事件带 sender（前端 senderFromTool 降级为兜底）。

**置顶主对话（豆包式）**：`chat_session.is_main`（迁移 0013）每用户一条，`ensure_main_session()` 幂等取/建，`POST /api/v1/chat/main-session`；侧栏图钉置顶显示；**登录直接落主对话**（挂载时 ensure + setCurrentSid + parseHistory，欢迎页仅接口异常兜底）；「新对话」按钮=另开普通会话。主对话历史截断最近 **60 条**（chat/router.py `/stream` 主链路，前置「更早的对话已整理进长期记忆」HumanMessage）——与记忆机制配套（二期挂账的 history 截断在此落地）；claude-stream 不截断。欢迎页退场后：推荐问题卡移到对话空状态（ChatView SUGGESTIONS 前 5 条，手机横滑一行）、数据集上传并入输入区回形针（csv/xlsx/xls/json → uploadDataset → `[数据集 #id]` 注入输入框）。输入区布局（2026-11-14 重构，方案 chat-input-ux-enterprise）：textarea 行只留输入框+发送，功能键下沉工具行——左动作群 图片/语音/下载（数据集上传并入回形针），右侧**工作/娱乐唯一常驻分段开关 + 齿轮「任务设置」弹层**（模型/推理强度/执行位置/数据集四合一，移动端底部抽屉，切换即提示条反馈；执行窗口右侧整体隐藏）。**AI 会话标题（2026-10-16 修复）**：前端仅新会话首次发送传 title（sendMessages 只透传显式 title）；后端 /chat/save 仅当现标题是自动标题才覆盖（`_is_auto_title` 兼容前端 50 字与后端 80 字两种截断口径）；AI 生成标题（title_gen 豆包 lite 异步）不再被下一条消息压掉。

**滚动跟随（2026-10-12）**：聊天自动跟随最新消息——贴底才跟随（流式直接设 `scrollTop`，无平滑动画防逐 token 抖动）；发送/修改重发/切换会话**无条件滚底并恢复跟随**（`sendTick` 计数从 ChatPage 传入，不看当前位置判定）；上滑阅读历史时**暂停跟随**，同时浮出「回到底部」圆形按钮（`ChatView.tsx` sticky 钉可视区底部居中，yuan-tip 提示 + aria-label，点击平滑滚底恢复跟随）；贴底状态由 scroll 监听实时维护（`nearBottomRef` + `showJump`）。**长回答防顶屏（2026-10-25）**：回答超过一屏时生成快于阅读——跟随前检查最后一条消息顶部，即将滚出视口就把消息顶部钉在视口顶部并冻结跟随（`chatEndRef.previousElementSibling` 定位 + `scrollTop +=` 对齐），用户按自己速度阅读，滚回底部或点「回到底部」恢复跟随。

**用量可见性（2026-11-06，Claude Code /cost /context 风格；用户拍板：气泡上方与折叠按钮同行、费用不对普通用户展示、思考时长并入折叠标题=思考的拓展）**：① 气泡上方折叠按钮同行「消耗 N tokens · 缓存命中 N」——`usage_event` SSE（done 前发，云端直连/回退双分支；**DeepSeek 原生通道绕过 langchain 回调 on_llm_end 不触发**，chat.py 在记账处 `accumulate_llm_usage` 显式累计到 handler.last_usage，LangGraph 通道由 UsageTrackingHandler.on_llm_end 累积）；思考时长=发送→首个回答 token 间隔（前端 thinkingStartRef 计时），显示在折叠标题「思考 (Xs)」；桥接路径无 usage_event（本地 Agent 用量经 /agent/usage 上行，挂账）。② 顶栏「上下文用量」徽标（仅主聊天页；`GET /chat/context-usage`：system 提示+用户记忆+最近历史 token 估算 vs 模型窗口，主对话 60 条/小窗 200 条截断口径同 /stream；`yuanai_core/pure/token_estimate.py` 纯函数估算——CJK 1 字≈1 token、其余 4 字符≈1 token、deepseek 128K/doubao 256K；ChatPage 写模块级 store 供顶栏消费，消息落库发 yuan-ctx-refresh 事件即刷 + 20s 兜底轮询，≥60% 黄 ≥85% 红）。

聊天图片：`data/chat_images/` 文件存储，经公开路由 `/api/v1/chat/image/{sid}/{fname}` 提供（`Cache-Control: immutable`，文件名含 UUID）。前端 `addToken` 对此路由**不拼接 JWT**——拼 token 会在每次登录后改变 URL，击穿浏览器缓存导致历史图片全部重新下载。

消息气泡操作（气泡内部图标行，常显）：用户气泡 = 复制/修改（修改后截断其后所有消息并重发，复用 SSE 发送链路）；AI 气泡 = 复制（**markdown 原文**）/点赞/点踩/**重新生成**（点踩后；截断本条及后续 → 重发它前面最后一条用户消息，同修改重发链路；`handleRegenerate` 同步清理被截断消息的反馈态）。点赞后端持久化：`ai_chat_feedback` 表（会话内消息下标定位，Alembic 0004 迁移），`POST/GET /api/v1/chat/feedback` 读写，`/chat/save` 全量替换时清理下标越界的孤儿行。图标均为内联 SVG stroke（项目零图标库）。**通用 AI 对话体验（2026-10-25）**：代码块头部语言标签 + 右上角一键复制（1.5s 打勾，`MarkdownContent.CodeBlock`，文章长文走消息级复制）；流式生成中文本末尾闪烁光标（`.stream-cursor`）；链接新标签/表格横滚/图片放大对齐通用方案。已知限制：Claude 桥接模式修改重发/重新生成 = 续接对话（claude 会话无法回退）；消息无 id，点赞/修改按数组下标定位；语音转录（/voice/message append）与文字保存（/chat/save 全量替换）两条持久化路径并存无幂等键——根治需消息引入 id（架构债，见审查基线 6c154fd 之后再做）。

**聊天框 UI 对齐业界（T33，2026-12-03，方案 plans/chat-ui-align-2026-12.md 六 commit）**：①**气泡头像化（移动端专属）**——微信式横向行（头像列+内容列）只在手机端（≤768）：AI 左侧 AgentAvatar（身份色块+首字）/用户右侧 UserAvatar（头像图回退首字圆，`chat/Avatars.tsx`），删除用户气泡上方昵称行（头像即身份）；**桌面端无头像无边框**（2026-12-03 用户验收否决「桌面手机化」：头像圆/底部对齐=微信式，AI PC 端惯例是头像顶部对齐或干脆无头像——桌面对齐豆包/ChatGPT/DeepSeek 常规形态：浅底圆角气泡定边界）；exec 执行窗口/委派任务卡保持全宽无头像。②**边界强化（移动端）**——手机端 AI 气泡 1px 边框（底色与页面底对比弱用边框解决）+ 左 3px 身份色条；桌面靠底色+圆角定边界；桌面气泡 max-width 75%→65%；手机端 padding 12px 8px、气泡 90%/94%→85%（不再铺满）。③**微信式语音输入（移动端，2026-12-12 #36 按用户原始规格「点一下=键盘输入、长按=语音输入、侧滑可编辑」重做）**——`useHoldToTalk` hook（录音/ASR/发送**唯一实现点**，VoiceCall 弹卡改纯外壳同源复用，审查重复代码 top1 合并；HoldToTalkOptions：zones/minDurationMs/recordingHint）+ `HoldToTalkOverlay` 全屏浮层（纯展示 pointer-events:none，手势挂「按住 说话」条 pointer capture）：空输入+触屏+键盘未拉起 → **「按住 说话」条常驻**（无语音模式切换、发送位不再变麦克风）；**点一下=拉起键盘**（切 textarea，焦点走挂载后 effect）；**按住 ≥450ms=语音录音**，**上滑两档**（用户拍板微信标准：60-120px=转文字进输入框可编辑并自动拉起键盘、>120px=取消、原地松手=识别后直接发送），<1s 或 ASR 空文本=取消；**全部终态文案**（已发送/已取消/太短/没录到/权限拒绝）经输入区提示条外抛（失败可感知，纪律 #9）；桌面不加（键鼠习惯=打字）；`isComposing` 保护（中文输入法选词回车不误发）。④**流式节奏层**——token 进 paceRef 缓冲，rAF 40ms tick 按 30 字/秒揭示（首块 ≤8 字立即）＝人打字节奏不堆大段；非 token 事件前 paceFlushNow 保流序；done 有界尾速 flush（≤120 字立即，否则 ≤3s 揭示完，setTimeout 保证后台标签页）；停止/出错立即 flush；done.display_content 兜底补齐（直接命令不空白）；滚动改贴底跟随+用户主动上滑 >40px 才冻结（长回答不钉死尾部屏外堆积）。⑤**后端流式体验**——追问预测后置（done 前串行 LLM 最长 12s 假 loading → 新端点 GET /chat/followups/{sid}，前端落库后异步拉取挂气泡）；模式判定 to_thread 并行+1.5s 上限；意图决策等待 0.35s 收紧（超时本地规则兜底）；@automation/@analysis 伪流式按句切块、直接命令补 token。挂账：语音气泡/真实音量波形/桌面按住说话/移动端回车换行。

**小元体验批次·对话界面三项（T37，2026-12-04，方案 plans/yuan-cc-experience-2026-12.md）**：①**节奏层 v2（C4，用户拍板「获取 AI 全部内容后慢慢的展示」）**——展示速度从打字节奏 30 字/秒改为**人的阅读速度**（默认 1x=8 字/秒，设置页「展示节奏」卡可调 0.5x–2x，localStorage chatPaceMode/chatPaceSpeed）；**拿全后缓冲重放**（replay 默认模式：done 前 token 只进缓冲，done/stop/error 后 40ms tick 按阅读速度逐字揭示，后台标签节流也走到终点；委派 tool 换泡前保流序条件化 flush）；朗读同 tick 同步（视觉与朗读同速）；停止语义（生成中停止=按阅读速度揭示完缓冲再收尾；重放中停止=快进立即揭示完，均不丢内容）；边到边 stream 模式保留可选项。②**桌面打磨五项（C6，T34-B 并入）**——AI 气泡底色独立变量 `--bubble-ai-bg`（亮 `#cbd5e1` 加深一档 / 暗 `#1c2d4a` 抬升面，页面底对比更清晰；exec/委派/用户气泡不变）；深色模式走查（Playwright 深浅双主题 dump 实测达标）；色点保留/exec 全宽左色条/停止按钮位=零改动（拍板）。③**气泡操作图标收敛（C8，用户指令「保留5个常用的，多余的折叠」）**——操作行 10 图标 → 常用 5 平铺 +「⋯」三点折叠子面板，双端同构：桌面 flat 5=朗读/复制/点赞/点踩/重新生成，折叠=分享/保存图片/修改/举报/继续生成（BubbleMoreMenu 锚定弹层：portal+锚点定位+视口边缘向上翻转+透明遮罩点外即关）；移动长按 sheet 常用 5=朗读/复制/自由复制/点赞/点踩（自由复制保留常用区=核心入口不藏二级），「⋯ 更多操作」展开折叠组（分享/保存图片/修改/举报/重新生成/继续生成/下载 HTML/下载图表 PNG）；折叠空平铺提升规则（纯图片消息等无常用入口时折叠项直接平铺，免两步）；零改动=编辑态保存/取消、委派卡「去执行窗口」、自由复制结束 chip。

**屏幕监控卡 T41 + 自动化重构 T42（2026-12-05，方案 plans/agent-screen-monitor-2026-12.md + plans/automation-playwright-refactor-2026-12.md，用户立项「自动化智能体是不是有一个电脑显示的监控，看看能不能加到本地智能体页面」+「selenium重构吧」）**：①**屏幕监控卡**——本机 `ws_client` 新增 take_screenshot 消息（线程执行 mss 全屏截图 + JPEG + 最大宽 1280 等比缩放 + list_monitors 一并带回）→ 云端 `POST /agent/screenshot`（登录 + `_require_bound_agent` 双守卫，T55 后无 has_local_access 单独守卫，不落库单次即焚，5s 超时）→ AgentPage「屏幕监控」卡（本机在线才渲染；显示器下拉 + 立即截图 + ZoomableImage 放大 + 失败人话三文案）；**会议直播式全屏视图**（用户拍板形态）：深色沉浸背景 + 截图等比自适应 + 底部控制条（显示器切换/重新截图/退出全屏 + 自动刷新间隔关/5s/10s/30s 轮询）+ 顶部状态条（截图时间/设备名/分辨率），手机 Fullscreen API 全屏横屏 + 桌面 F11 语义 + 双击截图双入口。②**自动化重构**——Selenium 退役（spiderlx/auto/web/selenium 全家 + ui 死代码 + cdp_events + audit_tools/xiaoyuan 审核预置全删，git 历史即档案）：browser_manager 换芯 Playwright 同步 API（`channel="chrome"` 系统 Chrome 零捆绑零镜像，反检测吸收 spiderlx 原型，接口形状保留上层零改动）；**结构化感知三件套**（agent/tools/browser_tools/：browser_snapshot——aria 树 + 自建 `__pwref` ref 映射（实测 playwright 1.58 aria_snapshot 无 ref 输出，JS 注入文档序可见交互元素打标）/ browser_click(ref)/browser_type(ref,text) 走 Playwright actionability / browser_wait_for 状态等待，截图降级「给人看的证据」）；打包 datas 收 playwright（无官方 PyInstaller hook）+ hiddenimports 换血。③**自动化用户面下线（A 保能力位）**——前端入口清零（首页卡片/侧栏窗口/关系图/路由/深链全删 automation，历史会话仍可读且窗口只读），后端 `@automation` → 410 人话 + 委派工具移除；**spiderlx 全链 / MCP run_automation / agent_calls 口径 / 历史信封渲染全保留**，浏览器自动化以「终端智能体的工具」形态回归。

**切换页面不中断生成批次（T46，2026-12-07，用户四诉求「切换页面时 AI 也应异步生成 / HTML 放大点叉应直接回对话 / 自由复制没有复制 / 处理异步与高并发」）**：①**生成与 SSE 中继解耦（核心）**——此前生成跑在 StreamingResponse 生成器里：整页刷新/切页杀掉在途 fetch → uvicorn 取消请求任务 → 生成器死亡 → 本轮内容整体丢失（前端只在 done 时落库）。现在生成放进独立 asyncio 后台任务（asyncio.Queue 缓冲事件），中继生成器只负责转发——断开只死中继，生成继续跑完；**done_delivered 握手**（中继把 done 帧 yield 完成才置位）→ 生成任务等 5s 未见送达即**断连兜底落库** `_persist_orphan_turn`：确定性 msg_id = "s"/"a"+sha1(session|turn|prompt)[:16] 幂等去重 + 尾部指纹守卫（最新两行=同 prompt 用户行 + assistant 行则跳过）+ savepoint 唯一索引兜底，turn 按会话全局用户行数+1 显式计算（assign_turns 只按传入列表计数会得 1）——用户回来刷新/openSession 即见；客户端收到 done 自行落库、服务端不重复（防双写）。②**SPA 导航加固（纵深防御）**——排查出多处整页刷新导航（`<a href>`/`location.href`：AgentPage 关系图节点/统筹回主对话/billing/两处说明书、UserPage 充值、MemoryPage 设置、CandidatePanel 星球跳转、ChatPage 工作记忆、NotFoundPage 返回）全改 react-router `<Link>`/`useNavigate`，SPA 内跳转不杀在途 fetch。③**HTML 查看器堆叠修复**——window message 是广播：InlineHtmlFrame 必须校验 `e.source === iframe 的 contentWindow`，否则每块 iframe 收到任意 `__yuanZoom` 消息都弹查看器（历史 HTML 逐层叠）。④**自由复制补复制能力**——selectionchange/touchend/mouseup 三事件跟踪气泡内选区，非空即浮出「复制所选」chip（copyText 统一复制 + 1.5s 已复制反馈）；补齐 assistant 气泡此前缺失的「结束自由复制」chip。测试：test_orphan_save.py 5 项（确定性 id/幂等/turn 递增/会话缺失静默/空文本兜底）+ E2E 导航定位全部 a[href] 锚定（教训 #23 全量落地）。

**节奏层围栏感知 + 朗读剥代码 + 气泡全宽（T47，2026-12-07，用户三诉求「写代码不用减慢，只需文字减慢 / 朗读会读代码，一点意义没有 / 气泡横向没占满，用户的窄到没边」）**：①**代码不减速**——节奏层围栏感知（`helpers.tsx` 导出 FENCE_OPEN_RE/FENCE_CLOSE_RE 共用口径：```/~~~，围栏符 ≥3 个，闭合行=只有围栏符与空白，代码里的 ` ```python` 示例行不算闭合）：replay/stream/尾速 flush 三种揭示路径统一走 `paceFenceReveal`——围栏内或围栏开头时开围栏行+代码+闭合行**整块即时揭示**，出围栏恢复阅读速度（replay 8 字/秒只作用于文字）；文字步长切到围栏起点为止（防把围栏符打散成两半）。②**朗读跳过代码**——流式同步朗读 `useStreamingRead` feed 前剥围栏（跨 feed 状态机：围栏符可能被 token 拆开，尾部 ≤2 个疑似围栏符扣 carry 等下一段拼接再判，stop/finish 复位防上轮未闭合围栏吞下轮开头文字）；整段朗读 `toSpeechText` 围栏块整体剔除（含 ~~~/四反引号/未闭合到文末），删掉「这里有一段代码」占位提示（用户拍板：同样无意义），行内代码一并剔除；顺带修 T36 口径缺口——朗读改读剥【提问】标记行的 cleanContent（与渲染/复制一致）。③**气泡宽度自适应**——T33-C1 的桌面 65%/手机 85% 上限废除：气泡按内容收窄、上限放满——短消息紧凑（用户同日追加「太短的也不要全铺」，全铺 stretch 一版被二次打回），长消息自然撑满 720 消息列（与输入区同宽），用户靠右/AI 靠左（业界口径：微信/ChatGPT 短气泡紧凑、长内容铺满）。**同日二次反馈四连修（用户「自动朗读没办法中断，他跟气泡的朗读按钮不是同步的吗 / 又开始读代码了，全部文字读完再读的代码，现在中断不了了 / 用户气泡靠右吧，改到设置里吧，默认靠右 / 之前不是说朗读的速度与文字生成的速度一致吗」）**：④**朗读与按钮互为镜像**——流式朗读全局活跃态（`onStreamingActiveChange` 订阅），正在被读的最后一条 AI 气泡朗读按钮实时镜像为「打断朗读」点击即断；反向同样成立（点任一气泡朗读先断流式读）；尾读自然播完自动复位（此前 reading 恒 true 不收敛）。⑤**朗读不再漏代码**——真凶是 toSpeechText 管线顺序：行内替换先于围栏剥离开启吃了围栏符（````→``、```→`），四反引号块/围栏内嵌示例行/未闭合围栏全失效——重排为先剥围栏再剥行内（教训 #35）；新增缩进代码行剥离（≥4 空格或 tab 的无围栏代码块，整段=逐行过滤、流式=缩进状态机跨 feed 累积行首空白）；围栏正则补 CRLF 容忍。⑥**朗读与揭示同速**——`pendingChars` 积压计数（缓冲+在途合成+队列），节奏层三揭示路径（replay/stream/尾速 flush）统一门控：积压 >30 字即暂停揭示等 TTS 消费，文字出现与朗读同速（代码围栏即时揭示在前——不喂 TTS 无需等待；合成失败 fail-open 扣减不死锁）。⑦**用户气泡位置设置**——设置页「气泡布局」卡（靠右默认/靠左可改，localStorage + 事件即时同步），桌面列式与移动头像行式（靠左时头像先行）双端生效。**（同日三次反馈「靠左靠右没用，点了也不改」修复）**：初版对齐写在内层列——外层列 `alignItems: flex-start` 收缩内列到内容宽后内层对齐成空操作，两个设置渲染完全一样（教训 #36）；位置对齐改到外层列（`isUser ? flex-end : flex-start`），并新增 E2E T17 坐标断言锁死（boundingBox 与视口中线比较，靠右/靠左/切回三态）。验证：剥代码管线 25 项逻辑 sanity（新顺序+CRLF+缩进）+ 单元 1485 绿 3 skip + E2E 18 绿 1 skip + 前端 tsc/build 绿。

**聊天气泡双端界面优化（T65，2026-12-11，方案 plans/chat-bubble-ui-2026-12.md，用户三连反馈「手机端聊天界面没一起改 / 头像不要用首字好丑 / 加动效有生命感」）**：业界对照拍板七项 D1-D7。①**AI 头像上置双端同构**——移动端 AI 头像从气泡左侧行式（T33-C1）改到**气泡上方身份行**（头像+色点+名称+「AI 生成」徽标），与桌面同构（用户「跟现在的小元一样加到气泡上面」，豆包删顶部头像遭差评反证身份行价值）。②**小元头像=吉祥物渐变球**——`Mascot.tsx` 抽 `MascotIcon`（渐变球+呼吸光点+环绕轨道点内建动画，useId 防多实例渐变 id 冲突）；orchestrator/local/cloud_fallback 三身份同形象（用户「我的小元有自己的图标」），其余智能体（CC/分析/采集等）保留首字圆。③**宽度差异化**——AI 气泡 max 100%（头像上置释放原 40px 头像偏移后真满宽）；用户气泡 max 66.67%（用户点名 2/3，落在 ChatGPT 78% 与微信 60% 之间）；短消息自适应紧凑不回退（T47 v2）；底色/圆角差异并存（「输出文字的特征不一样」）。④**生命感动效**（reduced-motion 全关）——吉祥物球永续呼吸、生成中头像光环脉冲 1.6s+身份行色点同脉冲（Kimi/通义口径）、气泡入场 fade-up 0.18s 仅最新一条（历史加载只动画一条不闪屏）、「思考中」三点跳动。⑤**验证抓出真 bug 修复**——用户行旧 DOM `[内列, 头像]`+row-reverse 翻转后头像渲染在气泡**左侧**（DOM 断言实测头像 x=123 < 气泡 x=236，D3「头像在气泡右侧」违例）；改头像统一首子项（`[头像, 内列]`），row（靠左）头像在左 / row-reverse（靠右）翻转后头像在右，移动端 201 行 DOM 断言全绿；桌面列式无头像不受影响（T17 桌面视口回归绿）。验证：E2E T17 绿 + Playwright DOM 双视口断言（AI maxW=100%/用户 66.67%/头像几何上置与右侧/吉祥物 svg/动效类名/流式光环）全绿 + 后端全量 1688 绿 2 skip + tsc/build 绿。**T65 二次修正（2026-12-12 用户纠正「用户头像和名字在气泡上面」+「通用功能合并给 CC」）**：①**用户身份行上置**——用户消息也改**气泡上方身份行**（UserAvatar 26px + display_name/username，12px 600 字重），与 AI 身份行同构；此前微信式右侧头像且无名字作废（D3 撤销）；用户气泡 66.67% 上限不变；双视口探针验证几何上置+名字渲染+右缘对齐。②**CC 窗口通用功能合并**（T64 P3 收口放宽）——气泡层全部 `!isExec` 条件移除：放开消息/代码块分享、HTML/SVG 块下载、重新生成、继续生成（截断续写走桥接，SessionStore 带上下文）；侧边栏会话分享入口本就窗口无关；后端 `share.py` 三守卫改 `("chat", "claude", "automation")` 白名单（分享页说话人表已有 claude #d97757 / automation #e65100 配色）。保留差异仅三条 CC 真不需要/不可行的：流式同步读（无数据源）、追问预测（桥接无预测数据源）、执行块平铺形态。share 相关 37 用例全绿 + tsc/build 绿。

**工具执行时长渲染（T58，2026-12-09，方案 plans/tool-duration-2026-12.md，用户「go」拍板）**：排查结论=气泡形态已对齐业界（单泡内嵌+折叠区），缺口=执行时长不可见（`ToolCall.duration` 字段闲置、事件链路无时间戳）。前端侧计时零后端改动：tool_start 挂 `startedAt`（内存态起表）→ tool_end 结算 `duration`（秒 1 位小数）并剥离 startedAt；encodeMsg 落库前统一剥离（防断连兜底中途保存写时间戳噪声，META `t` 短键只存 duration）。渲染：ToolCallCard 头部执行中**每秒实时计时**（1s interval，Manus 01:07 同款）、done/error 显示单步时长（<60s 秒制 1 位小数/≥60s 分秒）；MessageBubble 折叠头追加「· 总用时 Xs」（仅当调用卡带 duration——`some` 门控，历史消息维持原文案）。主对话与 CC 执行窗口共用 MessageBubble 同时生效。

**实机反馈修复批（2026-12-12，用户四连反馈「发两个字怎么显示成两行 / 5 个字显示 5 行大小不一 / 代码块太占地方做缩小版点击放大 / 朗读和生成依旧没同步」）**：①**用户气泡身份行打回**——T65 二次修正的用户身份行上置实机「两字两行」（署名一行+气泡一行）；微信/豆包/ChatGPT 惯例自己的消息不署名（身份行只留给 AI——多智能体需区分说话人），用户行回到纯气泡靠右。②**气泡宽度塌陷修复**——真凶：列容器收缩到气泡 max-content 后，气泡 maxWidth:66.67% 百分比对该宽度循环解析→短消息按比例压扁，overflow-wrap:anywhere 再把下限压到单字→每字一行；列定宽 `width:'100%'` 后百分比对消息列（定宽）解析：短消息仍 fit-content 紧凑、长消息封顶 2/3。③**操作图标规则**（用户拍板「功能图标只出现在最新消息里」+「AI 生成时先不要显示」）——最新消息完成态常显；历史气泡 hover 才显示；AI 生成中一律不显示（内容还在变，操作无意义）；移动端长按菜单不受影响。④**编辑两步确认**——替换 window.confirm（微信内置浏览器经常不弹/静默取消，手机端保存「没反应」）：其后还有消息时保存按钮第一点只武装确认态（图标变 ✕+danger 色+文案「将清空其后 N 条」），再点才真保存；修改内容后自动解除武装（确认语境已变）。⑤**朗读与生成同步（揭示随播放）**——用户报「朗读和生成依旧没同步，生成应该跟着朗读节奏走」：节奏层改**只喂不揭示**（文字进 TTS 不进屏幕），揭示由朗读引擎**每段音频开播回调**驱动（onSegmentPlay → revealRef noFeed 揭示 + feed 时锚定 msgIdx 防委托换泡串位）；**逐句串行合成**（同刻只一个 synth 在途，完成回调链式切下一句——完成序=文本序，播放/揭示不乱序；句末切割 + FORCE_CUT 90 字兜底）；收尾（落库/loading 复位）**延迟到播放完成**（onFinishAll 消费 p.finish——落库内容=揭示后全量，防刷新丢回复）；停止/关自动朗读=快进（在途未播文本补揭示，文字追上语音）；探针实测 32 句 TTS 揭示步长句级、complete 49.6s 落库、刷新保留完整。⑥**代码块缩小版**（用户「做缩小版吧，再点击放大看全貌」）——长代码（>15 行）从「前 12 行+行内展开」改为**迷你条**（一行高：语言+行数+复制/下载/分享/图表化图标+放大图标，图标 stopPropagation 不误开大视图，hover 高亮边框）→ 点击弹 **ZoomViewer plain 大视图**（全量代码 92vw/84vh 滚动——代码用滚动语义，plain 模式不包 ZoomViewport 缩放，Esc/✕/遮罩关闭）；短代码（≤15 行）保持全量直显（业界共识：短代码折叠过度）；CSV 图表化保留（迷你条图标开关，面板在条下方）。验证：单元 1704 绿 3 skip + E2E 20 绿 2 skip + tsc/build 绿 + Playwright 探针（气泡/图标/编辑 14 项 + 代码块 10 项 + 朗读 v6 时间线）全绿。

**重复内容双通道修复 + 图块简略形态（2026-12-12，用户报「气泡里好像有两次重复——两份相同 mermaid 时间线+结论两遍」+「为啥渲染的还是上面还这么大」+「之前不是要求代码块最后渲染成简略图吗」+「之前小元是不是有要求过回答的文字要简短」）**：①**后端草稿泄漏（重复通道 A）**——工具调用轮（草稿轮）的正文也被实时下发给前端，与最终回复轮拼接成两份（[mermaid][mermaid][结论][结论]）；三处同口径修复：`yuanai_core/core/chat.py` `_deepseek_agent_stream`（DeepSeek V4 云端直连主路径）+ `stream_agent_events` LangGraph 分支（豆包）+ `agent/orchestrator.py` 本地统筹循环——正文轮内缓冲、轮末定案：带 tool_calls 的轮整体丢弃（assistant content=None 不进模型历史），无工具调用的最终轮才整体下发（前端 pace 节奏层平滑大块，display_content 兜底只在前端内容为空时生效不叠加）。②**前端 done 兜底二次入队（重复通道 B）**——DB 实证「2 + 3 = 5。2 + 3 = 5。」逐字双份（字节级复制）：自动朗读+云端主对话的同步路径下，replay/同步模式 token 尚在缓冲（或已喂 TTS）未揭示、`lastMsg.content` 为空 → done 的 `display_content` 兜底被二次 paceEnqueue 拼成双份；修复=pace 对象加 `hadToken` 标记（token 事件置位、每轮 paceReset 复位）+ 兜底入队加 `!hadToken` 守卫（只在全程无 token 事件的流里放行兜底——直接命令才走这里）。③**图块简略形态（mermaid/SVG）**——#55 代码迷你条同款口径扩展：`DiagramBlocks.tsx` 共享 `DiagramMiniBar`（源码 >15 行的 mermaid/SVG 图块气泡内缩成一行条「图表 N 行」+ 放大图标，点击 SvgZoomViewer 全屏大视图；渲染仍在后台进行，PNG/SVG 下载随时可用；≤15 行短图保持直渲——业界共识小图折叠过度）；`MarkdownContent` 的 COLLAPSE_LINES 导出复用同一阈值。④**简洁要求再收紧**（用户「文字还是很多」）——`docs/agents/orchestrator.md`/`cloud_fallback.md` 两卡「简洁硬性风格」收紧为「先结论后要点、默认两三段以内、不铺陈背景；搜索/工具结果不整段复述只给结论与来源」+ `_OFFLINE_SYSTEM_PROMPT`/`_ENTERTAINMENT_SYSTEM_PROMPT` 同款 + 草稿纪律（工具调用前不输出正文草稿——中间轮正文会被丢弃用户看不到）。验证：全量 pytest 1705 绿 2 skip + tsc/build 绿 + Playwright 双探针（mermaid 迷你条=1/条高 37px/点击大视图含渲染 SVG/Esc 关闭/无重复短语；自动朗读开「2+3」答案单份）。

**长块气泡外 + 缩略图 + 查看器交互修复批（2026-12-12，用户三连纠正「不是迷你条，是缩略图」「是气泡外的底部」「放大滑动滚轮外面的聊天界面滚动、拖动丝滑一点」+ 同批收紧「html为啥在原位，我说的全提出来」「还有其他代码块」「先横向排，满了再纵向」「html放大滑动滚轮上下不放大缩小了就上下滑动吧」）**：①**所有非文字产物段抽到气泡外底部**——`MessageBubble` 层 `splitSpecialBlocks` 切分后把 mermaid/SVG/HTML/代码段**不分长短**全部从正文流抽出，渲染到气泡容器**之外**（气泡下方独立块区，flexWrap 横向排满换行、保序——用户「先横向排，满了再纵向」）；气泡内只剩正文文字；候选区/星球笔记（DiagramMdContent）渲染口径不变。HTML 渲染块同批抽出：块区里以 320×200 顶裁缩略预览呈现（iframe 自然高度 420 顶裁 + pointerEvents none 防预览交互 + 底部渐变遮罩「点击查看全貌」），点击开全屏查看器。②**图表缩略图形态**——一行迷你条改为 `DiagramThumb` 缩略图：渲染后的 SVG 缩小预览（宽 ≤320px、高 ≤200px，scoped 样式 `svg{width:100%;height:auto;max-height:200px}`），底部 30px 渐变遮罩条（放大图标+「点击查看全貌」，pointerEvents none 点击整体开大图），点击全屏 SvgZoomViewer；**渲染中点缩略图也立即开查看器**（svg 空显示「图表渲染中…」占位、就绪自动换图——修「点了没反应」）；代码块保留迷你条（代码无渲染图，迷你条即其简略形态；仅长代码 >15 行折叠为迷你条，短代码全量直显——业界共识短代码折叠过度）。③**查看器滚轮不穿透**（用户实测「放大滑动滚轮外面的聊天界面滚动」）——React 合成 wheel 挂根级被动监听，stopPropagation 拦不住浏览器对冒泡链祖先滚动容器的默认滚动；ZoomViewport 容器挂原生非被动 wheel 监听 preventDefault 截断（只 preventDefault 不 stopPropagation——合成事件根级委托，原生 stopPropagation 会把事件拦在容器、缩放逻辑整个失效，探针实证）。④**HTML 查看器滚轮=自然上下滚动**（用户「html放大滑动滚轮上下不放大缩小了就上下滑动吧」）——HTML 全屏查看器改 ZoomViewer plain 模式（去缩放注入脚本）：iframe 内滚轮走内容自然滚动（独立文档不冒泡宿主），遮罩区原生 wheel preventDefault 防滚动穿透聊天列表；代码大视图同 plain（代码需要滚动语义）。⑤**拖拽丝滑**——拖拽中原先每帧 setState 重渲染整棵子树；改为 mousemove 直写 wrapper DOM transform（ref），松手一次性提交状态（徽章/重置按钮仍读状态）。验证：tsc/build 绿 + Playwright 探针 22 项全绿（块在气泡外且紧跟气泡/块区横向 wrap 前两块同行/缩略图 ≤280 高/HTML 预览 320×200 气泡外/短代码 json 1 行气泡外/大视图滚轮缩放徽章且 .chat-main scrollTop 不变/拖拽 transform 变化/Esc 关闭/HTML 查看器滚轮无缩放徽章自然滚动）。

## 娱乐模式（双模式产品，E1 基建 2026-10-21）

- **双模式**：工作模式=现状（云+本地 Agent：数据分析/计划/自动化）；娱乐模式=**纯云端智能体**（不走本地 Agent），C 端陪伴式对话。入口：输入区工具行右侧「工作/娱乐」分段开关（localStorage `entertainmentMode` 持久化）。
- **协议**：ChatRequest 新增 `chat_mode: "work" | "entertainment"`（api/v1/models.py；frontend streamChat 透传）；云端 /stream 里 entertainment 强制跳过 Agent 桥接、忽略 @定向（不委派、hist_limit 不因 target 放宽）、专属娱乐人设提示 `_ENTERTAINMENT_SYSTEM_PROMPT` + 身份卡 `docs/agents/entertainment.md`（agent_docs 加载，单一事实源，改文档即改人设）。
- **前端联动**：娱乐模式下 @ 按钮隐藏、聊天模式强制 cloud（退出恢复原模式，prevChatModeRef）、欢迎页模式下拉替换为「娱乐模式 · 云端直达」徽章；发送链路（sendMessages/sendWithNewSession）entMode 时忽略 target/dmTarget、isClaude 恒 false、placeholderSender=orchestrator。
- **记忆复用**：娱乐对话走同一 /chat/save 落库 → 折叠 worker 同样沉淀记忆；system 注入与云端直连分支同一段代码。
- **E4 搜索联动已完成（3602f15）**：云端直连分支注入当前日期（娱乐/回退通用）——模型知识截止滞后会把资讯 query 写成旧年份；身份卡加强「聊到时效话题主动搜索」。
- **E5 C 端打磨已完成（2026-10-21）**：娱乐版开场话题 ENT_SUGGESTIONS（欢迎页/空状态按模式切换）、欢迎页副标题换「云端聊天搭子」、输入框 placeholder 换娱乐引导（@ 已隐藏不再引导 @）；**语音通话人设联动**——/voice/start 透传 chat_mode，同通道换娱乐 SystemMessages（api/v1/voice/router.py `_ENTERTAINMENT_SYSTEM_PROMPT`；气泡朗读本就不分模式）。测试 +2（语音人设切换/请求体接受 chat_mode）。
- **E6 模式自主路由 + 主题自主切换（2026-10-22）**：① 每轮消息判定娱乐/工作——`yuanai_core/pure/chat_mode_router.py` 关键词打分（零成本，work/ent 信号抵消保持现状、单向切换防横跳）+ 无信号长消息豆包 lite 兜底（`CHAT_MODE_ROUTER_LLM=0` 可关）；/stream 判定后切换桥接/人设并发 `mode_event`（@定向尊重用户不路由），前端分段开关跟随（entMode/localStorage 联动）。② `set_theme` 工具（ui_tools，general 类别，云边同款）——模型可自主切换明暗主题：后端拦截 tool_start 发 `theme_event`（/stream 双分支 + _bridge_sse 转发 Agent 工具事件），前端 ThemeContext.setTheme 应用并持久化。测试 test_chat_mode_router.py 11 项。
- **修复（2026-10-21）**：ToolCallCard fmtArgs 崩溃——后端 tool_start 的 args 是 dict（如 search_web 的 {query,max_results}），fmtArgs 只收字符串，对象原样渲染触发 React「Objects are not valid as a React child」；fmtArgs 兼容两种形态（对象 JSON.stringify），ToolCall 类型放宽。
- **路线图**（plans/entertainment-mode-2026-10.md）：E2 火山生图 / E3 生视频挂账（执行前确认方舟账号开通与模型）。限额护栏必须与生图/生视频工具同日上线，不允许裸奔。
- **验证**：test/test_entertainment_mode.py（娱乐跳过桥接+人设生效+@定向忽略 / 工作模式对照）；真机 SSE 双模式均实测通过。conftest 登录密码改 test1234（批次3 起密码最少 8 位，test123 只有 7 位导致所有鉴权测试静默跳过）。

## 2026-10-30 晚批次（任务 #17-#24 全部完成，用户定时开工指令）

- **注册开放**：register_open 默认 True；注册端点强化（协议后端强制+agreed_at、admin 词/违规词拦截、每 IP 3 账号/日、IntegrityError 兜底）；前端登录页注册模式+自动登录
- **邮箱验证码登录 R1'（2026-11-05，零资质先行）**：`api/v1/auth/email_code.py` 注册登录合一（`POST /auth/email-code` 发码 + `/auth/email-login` 登录；公开端点入 middleware PUBLIC_PATHS）——输邮箱发码（SMTP 未配置 503）→ 输码 → 存在=登录 / 不存在=自动注册（协议勾选强制留痕 agreed_at、用户名 `u_{md5前10}` 确定性分配、昵称「小元用户_xxxx」、**password_hash 空串=无密码**，2026-11-06 起）→ 自动登录（5 台设备限制同口径）；防刷护栏同日上线（60s 冷却 / 每日 10 条每邮箱 / 错 5 次作废 / 一次性消费防重放 / Redis TTL 5 分钟）；登录页双 tab（密码/验证码）；users.email 列（迁移 0027，唯一可空）；隐私政策第一清单已加邮箱。**SMTP 后台热配置（用户拍板「不用手动配服务器」，2026-11-06）**：选择链 env 优先 → 后台「设置 → 邮箱验证码」卡（`GET/PUT /admin/smtp-config` + `/admin/smtp-config/test` 测试发送 60s 冷却）写 models.json `_smtp` 热生效零重启——models_file 透明加密扩展至 `_smtp.password`（与 _apikeys 同套 ENCRYPTION_PASSWORD，GET 永不回传密码只回脱敏态，未配加密时 UI 黄条明示明文风险）。**密码两态 + 头像（2026-11-06）**：邮箱注册用户个人页显示「设置密码」（old_password 空，change_password 两态：空 hash=首次设置忽略原密码 / 有 hash=必须校验），设置后可密码登录；`POST /auth/avatar` 头像上传（PIL 校验 + 256x256 压缩 + 2MB 上限，`data/user_avatars/{uid}.png`）→ 公开 `GET /api/v1/auth/user-avatar/{uid}`（迁移 0028 users.avatar）；右上角/个人页显示昵称+头像；**坑：新版 FastAPI 的 `fastapi.UploadFile` 与 `request.form()` 返回的 `starlette.datastructures.UploadFile` 不同类，isinstance 必失败——用 hasattr(file, "read") 鸭子判断**。短信通道资质到位后并轨（火山 SMS，验证码逻辑同构）。**原则（用户拍板 2026-11-06）：需服务器配置的项先做成本地代码（后台热配置），服务器命令越少越好**
- **R2 默认头像 + T4 三步文案（2026-11-15 收尾）**：顶栏无头像用户显示默认首字圆（accent 底白字，与个人页同口径）；下载卡①步改三步傻瓜口径（「右下角出现小元AI图标即成功」，去托盘/Agent 黑话）；scripts/agent_usage_guide.txt 三步使用说明模板（打包时生成发布包说明）
- **Agent 多版本管理**：上传不再覆盖——downloads/versions/ 多版本共存 + versions.json 清单（default_version）；后台版本卡（上传版本号+备注/设默认/删除）；version.json 兼容同步指向默认（客户端自动更新零改动）
- **用户下载入口**：设置页「本地 Agent 下载」卡（版本列表+自服务安装码——生成即预绑定 user_id，注册即绑定）；小元身份卡含下载指引段
- **yuan --update**：终端下载默认版本（sha256 fail-closed、明文远程拒绝）
- **全局 401 自动登出**：fetch 全局包装（68+ 调用点零改动）→ AuthContext 清 token 跳登录 + loginError 原因提示
- **认证恢复本地优先（2026-11-14 修复「频繁刷新掉登录」）**：刷新时 token + 缓存用户（localStorage currentUser）同步恢复，登录态不等服务端往返；后台 /auth/check 软校验三分——401/403=明确失效（清 token + loginError 提示）、网络/5xx/429=transient（保持本地态下次再验）。教训：**身份校验的失败处理必须区分「凭证无效」与「校验通道故障」——把通道故障当凭证无效处理 = 故障期全员被踢**
- **主对话降级**：POST /chat/demote-main（is_main=0 + ensure 新建空主对话）；侧栏归档图标
- **会话回收站 v1**：ChatSession.deleted_at（迁移 0024）；删除=软删除可恢复；两级惰性清理（AUTO_ARCHIVE_DAYS 365 不活跃归档 / RECYCLE_RETENTION_DAYS 365 回收站超期级联删）；侧栏回收站入口+恢复/彻底删除
- **欠费阈值后台可管**：arrears_limit 系统参数化热更新（SettingsTab 行）
- 测试：test_register 8 / test_agent_versions 5 / test_agent_my_code 3 / cmd_update 4 / test_trash 4 / demote 1 等；全量 608 过 2 跳过（test_rag_isolation 2 项为既有隔离 flaky，单跑全过）

## 消息 id 架构债 #30 + SSE 重连 #28（2026-11-14 完成，迁移 0032/0033）

- **保存幂等化**：ai_chat.msg_id（36 位 UUID 可空+索引）——/chat/save 消息全带 id
  走增量 upsert（只插新 id、不动未知消息——「旧快照晚到覆盖新消息」竞态根治），
  编辑重发截断改 `deleted_ids` 显式按 id 删；旧客户端不带 id 自动走全量替换兼容
- **反馈按 id 定位**：ai_chat_feedback.message_id（index 兼容保留），POST 双键
  （message_id 优先）、GET 返回 id 键；前端 feedback state/pending 键全切 msg_id
- **多端同步 diff**：syncPoll 按 msg_id 去重合并
- **#28 SSE 自动重连**：streamChat 网络错误/5xx 自动重试一次（同请求体，落库
  幂等不重复），onRetry 重置占位气泡（新流从头续显）
- 前端消息 id 全链路：encodeMsg 生成（crypto.randomUUID，历史透传）/parseHistory
  读回/编辑截断收集 deleted_ids

## 多端同步（2026-11-09 立项，方案 plans/multi-device-sync-2026-11.md；P0-1+P1+P2 全部落地 2026-11-14，见下节 #30/#28）

- **P0-1 会话消息增量轮询**：当前会话 15s + 窗口聚焦/切回拉 `/chat/messages`，`(条数, 末条哈希)` 指纹一致跳过；有新增且无进行中 SSE → 尾部合入（只追加不缩减，防误删本端未落库瞬时气泡）；会话切换重置指纹基线；自动朗读联动
- **P1 用户偏好上云**：`users.prefs` JSON 列（迁移 0030，幂等；MySQL TEXT 无 server_default 避 1101）+ `GET/PUT /api/v1/auth/prefs`（白名单五键 fail-soft：entertainmentMode/chatBackend/autoRead/dmTargets/activeTargets，映射 ≤50 条目标白名单）；前端 fetchUserPrefs 挂载回填 + 变更 fire-and-forget 回写（prefsReadyRef 防默认值冲服务端）；登录响应带 agreed（双路径）→ 同端不再重复勾选（C11 强制勾选保留）
- **P2 消息 id 架构债（2026-11-14 已落地，迁移 0032/0033）**：ai_chat.msg_id 增量 upsert + ai_chat_feedback.message_id 双键定位；SSE 自动重连 #28 已在同一批落地——详见上节

## 第二批（2026-11-06：T5 LLM 代理 + V1-3 记忆事件化 + T2 免输码注册）

- **T5 用户 Agent LLM 云端代理（544c0b1）**：普通用户本机无 key 的 Agent 可用前置——`POST /api/v1/agent/llm/chat/completions` OpenAI 兼容代理（设备凭据鉴权 + 模型白名单 + 欠费 403 + 流式透传 + 强制 include_usage → record_usage purpose=agent_llm 落绑定用户）；lc.get_llm 无本地 key 时自动回退（identity.server_url + agent_secret），代理模式不挂本地记账回调防双计
- **V1-3 记忆条目事件化（2abf23d）**：facts.jsonl v3（id/session_id/turn/supersedes 链/last_hit/hit_count/status）；只归档不删除（delete/rewrite/apply 移除行 archived）；淘汰三步 run_maintenance（superseded 7 天/零命中 90 天/相似 0.9 冲突队列 conflicts.jsonl）；注入点 mark_hit（60s 节流）；RLock 防死锁
- **T2 免输码自动注册**：`GET /api/v1/agent/download-exe?code=` 文件名内嵌预绑定安装码（码归属校验），Agent 首启从自身 exe 文件名解析静默注册（register_device），输码弹窗仅兜底；AgentPage 下载按钮有码时自动走带码下载

## 企业级安装器（2026-11-07 立项落地，设计 plans/agent-installer-enterprise.md）

- **双产物打包**：`scripts/build_agent.py <版本号>` 现在产出两个文件——裸 exe `yuanai-agent-v{版本}.exe`（自动更新用）+ Inno Setup 安装器 `yuanai-agent-setup-v{版本}.exe`（用户下载用）；`--upload` 自动先传 exe 再传 setup（`kind=setup` 表单字段，须同版本 exe 已存在）
- **安装器**（`agent/installer/yuanai_agent.iss`，ISCC 编译，路径探测 env `INNO_ISCC` > 常见目录 > D:\installed）：AppId 固定 GUID（升级=覆盖安装）；per-user 免 UAC（{localappdata}\XiaoYuanAI\bin\小元AI Agent.exe，与 bootstrap 布局一致——`is_frozen_in_install_dir` 判定不破）；协议页（docs/agreements/用户协议.txt，build 时由 .md 剥 markdown 生成）；开始菜单/桌面快捷方式；控制面板卸载（先 taskkill 托盘进程、数据默认保留、确认后才删）
- **免输码链路三顺位**（码一次消费，注册成功即清码文件）：① 安装器读自身文件名（`ParamStr(0)`，**Inno 会复制到临时目录执行、扩展名变 .tmp——按第一个点截断**；签名的内容不变故文件名可带码）→ 写 `%LOCALAPPDATA%\XiaoYuanAI\install_code.txt` ② 裸 exe 文件名内嵌码（旧链路；bootstrap 改名前把码带进码文件，`_carry_install_code`）③ 输码弹窗兜底。tray 首启优先级 = 码文件 > exe 文件名 > 弹窗
- **下载端点**：有码且该版本存在 setup 文件 → 发安装器（文件名 `yuanai-agent-setup-v{版本}_{码}.exe`）；无 setup → 裸 exe 带码名（旧链路）；无码 → 裸 exe 原名
- **.iss 踩坑**（编译过三关才过）：AppId 花括号内不能嵌 ISPP 宏（`{{#GUID}` 两种闭合都实测编译失败，硬编码）；Pascal `{}` 注释内不能出现花括号字符（`{版本}`/「}」都会把注释提前截断 → 语法错误）；LicenseFile 相对路径按「cwd/脚本目录」解析不一致——用 `..\..` 两级上跳两种基准都对；中文路径需 .iss UTF-8 BOM（否则 ISCC 按 ANSI 误读）
- **测试**：test_agent_install_code.py 4 项 + test_agent_code_download.py setup 分支；真机模拟（静默安装/码提取/静默卸载/数据保留）全通——**静默参数必须经 Python subprocess 直发，Git Bash 会把 /VERYSILENT 转义坏掉**
- **SmartScreen**：暂不买证书（下载页指引「更多信息→仍要运行」），EV 证书挂账（有营业执照后对安装器+exe 双签名根治）
- **断线重连心跳（2026-11-08）**：ws_client `ping_interval=None` 曾致合盖唤醒后半开连接永不重连（本地以为在线、云端已踢）——改 ping_interval 20s/ping_timeout 10s/open_timeout 15s，30s 内检出走重连循环。**托盘两连修**：① agent/main.py `--tray` 分支必须从 sys.argv 清掉 --tray（tray.py 自己的 argparse 只有 4 参数，残留必报 unrecognized——exe 入口直接是 tray.py 无此问题，纯源码模式雷）② tray.py `--server-url` 默认值曾写死 wss://cjyuanai.cn 顶掉身份文件里的地址（本地联调 ws://localhost:8000 → 拿本地设备号连生产 403）——default=None 身份优先
- **本机账号归属（2026-11-08）**：`GET /api/v1/agent/my-profile`（设备凭据自鉴权，middleware 放行）→ 托盘菜单「账号：昵称」行（未绑定显示引导）；托盘菜单重排（开关组/常用入口/工具组），「检查更新」常显项移除——仅发现新版时出现「立即更新 vX」（后台 6h 循环）；**托盘图标定版**：吉祥物渐变核心球（PIL 渐变 #60a5fa→#1d4ed8）+ 状态色外环（在线绿/执行黄/离线灰球），`_make_icon(status)` 取代纯色圆点
- **桌宠窗口缩放**：UI 滑杆最小 0.5，config-slot-0.json 直写 `scale` 可突破（0.3=65×81，2026-11-08 实测）——见记忆 dsh-pet-config
- **2026-11-09 打包发布 v20261108 最终版**：此前 19:42 的产物早于角色串线三连修（ea80abd）与托盘菜单修复——重打后双产物已上传生产（exe sha256 d6e5b495… / setup 17e7a8c7…，生产清单核对一致，installer=True，默认 20261108；旧版 20261030-135832 已删，保留 1107/1108）；本机托盘已换新 exe（日志确认已连接云端、selenium 报错消失、菜单「账号：」行 my-profile 实测 200 绑定成功）。两处收尾修复：① 托盘菜单动态刷新——`update_menu()` 只重估勾选态不增删菜单项，发现新版/账号归属变化必须走 `self._icon.menu = self._build_menu()` 整体重建（「立即更新」项此前从未出现）② claude_delegate 补 `import sys`——ea80abd 引入 `getattr(sys, "frozen")` 冻结判定但漏导入，agent/tools 整包 import 即崩 NameError（源码/冻结双模式，回归测试抓出）
- **桌宠窗口缩放**：UI 滑杆最小 0.5，config-slot-0.json 直写 `scale` 可突破（0.3=65×81，2026-11-08 实测）——见记忆 dsh-pet-config

## 本地能力开放口径（T39 → T55，2026-12-04 曾收紧「本地 agent 相关的就不提供给普通用户了」→ 2026-12-09 用户拍板「下载+注册连接全开」完全放开）

**T55 现状（2026-12-09）**：本地 Agent 下载/注册连接对所有登录用户开放——自服务取码（`/agent/my-code` GET/POST）生成即预绑定、`/agent/downloads` 完整版本清单、`/agent/download-exe` 带码/无码下载，全链路无 has_local_access 判定；入口由云端小元提供（Agent 页「本地 Agent 下载」卡，默认版本大按钮 + 历史版本折叠——2026-11-28 用户拍板的形态，业界=VS Code/微信官网下载页同款）；普通用户本机 Agent 无需 LLM key（执行体走云端模型层，yuan 终端同口径）。`_user_has_local_access`/`_require_local_access` 判定单点与三处登录载荷注入已整体移除（T39 撤销）；敏感能力（截屏 `/agent/screenshot`）仍由「登录 + 设备绑定」双守卫兜底。

**T39 历史（2026-12-04 曾收紧，已反转，留档）**：普通用户=纯云端对话体验，判定单点 `_user_has_local_access`（admin / CC 桥接白名单 / enabled 设备行→True）；后端守卫 `/agent/my-code`、`/agent/download-exe` 403、`/agent/downloads` 空清单；前端 fail-open 收敛（侧栏清单/chatMode 默认 cloud/AgentPage 仅用量卡/UserPage 隐藏本机 Agent 行）。管理员后台签发待装码是当时唯一下发路径。

## 后台管理五件套（2026-12-09 用户立项，方案 plans/admin-ops-2026-12.md：T52 用户分析 / T53 反馈通道 / T54 内容安全 / T55 下载开放）

### T52 用户分析三件套（IP 定位 + 按用户浏览量 + 角色分组）

- **IP → 省市**：`yuanai_core/pure/ip_region.py`（ip2region 离线库，xdb 随部署走；游客也定位——visit_log 埋点已存 ip，未登录点击同样记录）
- **按用户浏览量**：后台「用户分析」页按用户（含未注册游客）PV 明细排行——游客 IP 指纹（cookie）标注「未注册」；点用户行看该用户浏览明细
- **用户管理角色分组**：UsersTab 角色 Tab（全部/管理员/普通用户/未注册游客），GitLab/语雀同款分组

### T53 反馈通道（普通用户 ↔ 管理员聊天，复用主对话管道）

- **用户端**：侧栏底部「问题反馈」入口（与回收站并列沉底）→ feedback 会话（agentKind='feedback'，后端同 chat 云端流式）
- **管理员端**：后台「用户对话」页（分类：全部/普通对话/反馈/违规），点会话进聊天窗看完整内容（复用 MessageBubble/DiagramMdContent 渲染），可回复（用户端侧栏实时可见）
- **零新建**：整体照搬 AI 对话形式（会话/消息表 + SSE + 气泡组件），feedback ≈ chat 仅 kind 标记区分

### T54 内容安全（AI 违规举报 + 分级冻结 + 审核标准文档）

- **链路**：AC 自动机单遍预筛（`yuanai_core/pure/moderation.py`，pyahocorasick 内置分级词库 + data/moderation_keywords.txt 扩展词库）→ 落库端每条新用户消息扫描 → 命中自动工单（AIReport source=auto_mod，幂等去重按 message_id）→ 分级自动冻结（低1=仅通知 / 中2=1天 / 高3=3天 / 极高4=7天封顶，到期自动解冻，middleware 全局 403 + Redis 60s 缓存）→ 后台「举报工单」红点（30s 轮询）；**输入端硬闸**（C6 v1）：极高词命中直接 403 拦截 + 工单 + 7 天冻结
- **管理员终审**：工单列表（等级/命中词/内容预览/展开全文）——「误报」一键关单+解冻（冻结≤8天才解冻，防误删更新冻结）、「冻结」手动加重/0=解冻、「审核标准」按钮渲染 docs/moderation-standards.md（仓库文件单事实源，管理员直接修订）
- **预留（D1 拍板：自研先行+API 预留）**：flash LLM 复核（MODERATION_LLM_REVIEW 默认关=零消耗，谷时 23-5 时异步 daemon）+ 外部内容安全 API（MODERATION_REVIEW_API_URL，契约 POST {"content"}→{"level":0-4}）
- **审核标准文档**：`docs/moderation-standards.md` AI 起草 v1（分级表/处置阶梯/复核指南），管理员共同修订区

### T55 下载开放（本地 Agent 下载+注册连接全开）

T39 完全放开——见上「本地能力开放口径」段：自服务取码/版本清单/带码下载全链对登录用户开放；下载页默认版本优先 + 历史版本折叠（复用既有形态）；普通用户本机 Agent 无需 LLM key（执行体走云端模型层）。

### T63 验收工作流修复（2026-12-11 用户四问「这版本验收是怎样的？为啥部署了管理员也是老版的？验收成功后验收文档应该显示已验收；不同版本验收文档写在一起不方便；负责验收的管理员应该先体验到部署后的能力吧」）

- **管理员登录必看新版（根因修复）**：邮箱验证码登录补设 `xy_fe=next` 灰度 cookie（此前只有密码登录设，邮箱是主推登录方式）+ auth 中间件在 admin 每个响应统一续期 Max-Age（此前登录时只设一次、1 天后过期分流回老版）——管理员一次登录，token 有效期内永远看待验收版
- **顶栏「验收预览」徽章**：仅 admin 且有待验收版本（pending_review）显示——「验收预览 v{tag}」pill（warning 色，60s 轮询），点击直达后台「版本发布」页；「我在验收哪一版」应用内可感知
- **验收规范页分版本重做**：单文件堆 5 批次 → 按批次文件列表（docs/acceptance/*.md 每批一文件 + README 流程规范），每行状态徽章由后端按发布历史动态算——✅ 已验收（stable_tag 及更早）/ ⏳ 待验收（之后全部批次，攒批口径=累积批次并集），**放量后自动变已验收**，不需要人工改文档；点行进该批次清单
- **版本 tag 自动绑定**：Dockerfile 构建时取最新验收文件名写进 version.json——「next 构建 ↔ 最新验收清单」自动对上，后台按 tag 判定批次状态
- **部署冒烟脚本**（scripts/deploy_smoke.py，工作流「测试关卡二」）：部署后验收前跑——首页/登录页渲染 + 管理员登录拿 cookie 且页面=待验收版（「部署了还是老版」回归锁）+ 普通账号仍看 stable + 后台两页渲染；零 LLM 消耗，出口码 0/1

- **N3 云端/本地三态（f2a8b79）**：ChatRequest.chat_backend（auto/cloud/local）；cloud 跳过桥接、local 离线 SSE 报错不回退；用户命令 route_chat_backend 关键词判定 → backend_event；模型工具 set_chat_backend（L1）拦截发事件；前端输入区「云端/自动/本机」分段开关（localStorage 持久化）；_bridge_sse prefix_events 列表
- **N1 一账号多设备（61ffb32）**：绑定放开一对一（AGENT_MAX_DEVICES_PER_USER 默认 10 env 可配）；桥接选设备在线优先/最近活跃（只算已注册设备，pending 码不计）；my-code 设备数未满再发码（换电脑零迁移）
- **V1-4 会话静态产物化分享（3846ab4）**：POST /chat/share/{sid} 服务端渲染自包含静态 HTML（canonical/robots/C5 AI 标识/C7 举报入口/HTML 转义/剥 META）落 data/shares/ → 公开 GET /api/v1/share/{sid} 可抓取；DELETE 取消分享下线；前端侧栏分享图标一键生成+复制链接。**注意：分享需 nginx 部署后 HTTPS 域名 canonical 才准确（canonical 用相对路径挂账）**。2026-11-29 气泡内容改 GFM markdown 渲染（与单条消息分享同口径）
- **单条消息分享（2026-11-29，手机长按菜单升级批次）**：粒度到单条消息——`POST/DELETE /chat/share/message/{session_id}/{msg_id}`（JWT + 会话归属 + 仅 chat kind；share_id 确定性 = "m"+sha256(session_id+"\0"+msg_id)[:32]，同消息永远同一链接、幂等免索引、重新分享原地更新），落盘 data/shares/ 与 V1-4 同目录——聊天自动展开（_expand_share_links）零改动兼容；分享页渲染：正文与聊天气泡同款 GFM markdown（markdown-it-py：加粗/标题/列表/表格/删除线/任务清单/自动链接新标签，HTML 全量转义；自定义 fence 渲染语言标签头代码块，会话分享气泡同口径），`svg 代码围栏` 转 base64 `<img>` 内嵌（img 上下文不执行脚本）、本会话图片读 data/chat_images 转 base64（上限 4 张 SVG/12MB 图片）、**Mermaid/HTML 块沙箱 iframe 直渲（与聊天气泡同口径）**：HTML 块自包含套壳 + `sandbox=allow-scripts`（opaque origin 碰不到分享页，脚本可交互）；Mermaid 块 srcdoc 内双 CDN 容错加载 mermaid 10.9.1（npmmirror + jsdelivr）渲染图表，**关键实测契约：mermaid.render 会自行移除目标元素再把 svg 交给调用方插入**——loader 在 .then 里重建容器 div 并剥掉 svg 自带的重复 id，失败路径先清 mermaid 残留（dmm1 包装 + 错误 svg）再显示「图表渲染失败」错误文字（真浏览器冒烟验证，不静默白块）；超限/超量特殊围栏按源码代码块回退展示。**代码块粒度分享**：`POST/DELETE /chat/share/message/{sid}/{msg_id}/block/{index}` 只分享该代码块（share_id 确定性 = "b"+sha256(sid+"\0"+msg_id+"\0"+index)[:32]；索引口径=正文所有围栏顺序计数含特殊围栏，前后端 `_FENCE_ANY_RE` 同一正则）；分享页固定标题「代码分享」+ 语言标签头代码块，正文/其他代码块一律不带。**标题按说话人短标题**（「用户的消息」/「{sender} 的回复」，不截正文——初版截 60 字摘录与气泡内容重复且过长，用户反馈后改）；分享页两处品牌文字「小元AI 平台/—— 小元AI」改 `<a href="/">` 回链首页（Landing/About 页脚同口径统一）。前端入口：桌面操作行/块头分享图标 + 手机长按菜单「分享」（行级 + HTML/Mermaid/SVG 块级菜单同构），代码块块头「分享代码」按钮 + 长按菜单同项（splitSpecialBlocks 按起点+优先级稳定排序，code 段携带全局围栏序号）；复制统一走 copyText（clipboard + execCommand 兜底）；旧消息无 msg_id 不显示入口、执行窗口无分享。**同批次块菜单统一**：长按菜单删「放大」（块单击即放大）、恢复「查看/复制源码」（4590d21 移入长按菜单时只搬了下载）、三块菜单复用同一 menuItems 数组；`svgToPngBlob` 高清重构（viewBox > 根数值 > 固有尺寸 > 800×600 判尺寸，2x-4x 按 dpr 封顶 2048，改写根节点矢量重栅格化 + 白底）；纯图片消息修复（showActions 改文本或图片任一存在，补「保存图片」入口）。测试 31 项（test_message_share.py + 会话分享 + 链接展开）+ 真浏览器冒烟 scripts/smoke_browser_share.py

## 知识星球（三级知识库）

用户个人知识库：**知识星球（主题域）→ 思维导图 → 线性笔记 markdown**，页面 `/chat/planet`（登录后，按用户隔离）。

- **导入**：整个文件夹拖入（万兴脑图导出），同 stem 自动择优（html 高保真 > md > xmind > mm > opml > emmx 纯文本 > txt），自动归星（文件夹名=星球名）；解析器 `yuanai_core/pure/mindmap_parser.py`（html 的 ed:parentid 完整层级 / emmx 明文文本兜底）
- **AI 文章化**：`yuanai_core/planet_convert.py` 把导图树重写为线性文章（分箱 6000 字、3 箱并行、硬超时 120s、失败落大纲兜底）；模型 `PLANET_ARTICLE_MODEL`（默认豆包 lite，DeepSeek 本地直连实测不稳）；jobs 表 + 1.5s 轮询
- **导图视图**：html 来源直接 iframe 渲染**原始文件**（自包含交互页）；非 html 回退手绘 SVG 树 + 大纲视图
- **检索只读**：`retrieve_planet_knowledge` 工具（聊天可查，气泡挂「知识星球」标签 + 打开面板）；Milvus source=`planet:{uid}:{pid}:{mid}[:note]`；文件 `data/planet/{uid}/{pid}/{mid}/`（**不复用 data/aiprompt**——全量重建会以共享身份索引私人笔记）
- **表**：planets / planet_maps / planet_notes（内容 MEDIUMTEXT）/ planet_jobs（Alembic 0007）
- **视觉**：Canvas 星野背景（Starfield.tsx）+ 天体图标（银河=星球、恒星=导图、行星/卫星=笔记）
- **架构图/ER 图**：`api/v1/monitor/diagrams.py` 请求时实时生成（ER 图 ast 解析 db/session.py）；端点 `/monitor/arch-diagram`、`/er-diagram`（admin）；后台「代码监控」页卡片 + README 嵌入（`python scripts/gen_diagrams.py` 刷新）
- **wiki 化（T37-C5，2026-12-04）**：`[[笔记名]]`/`[[笔记名|别名]]` 网页端渲染为站内跳转（Obsidian 惯例，不发明新语法）——MarkdownContent 加 wiki 三件套（fence 掩码替换防代码块误伤/WikiLinkChip/WikiInline 表格单元格），**回调存在才启用**（聊天气泡不传回调=纯文本零影响）；PlanetPage 挂载拉全量笔记标题集客户端解析，命中→jumpNote 分流（导图笔记切导图/自由笔记开面板），无匹配→「创建」胶囊（收件箱建同名笔记自动打开）；NotePane 从 PlanetReader 抽出（阅读器/自由笔记面板共用）+ 底部反向链接面板（「反向链接 · N 条笔记引用本文」）；后端 GET /notes/lookup + /notes/{nid}/backlinks（LIKE `%[[esc]]%` 转义 `\%_` + 越权隔离 + 同名取最新）；PlanetTree 列出自由笔记行（「自由」小标）——wiki「创建」产物树中可见
- **T51 笔记编辑器换芯（2026-12-08，CM6 + @uiw/react-codemirror，Obsidian 同路线）**：NoteEditor 从 textarea+预览切换升级为 CM6 实时装饰渲染（markdown 原文权威零转换）——装饰模块 `planet/markdownEdit.ts`（纯函数区：标题/分割线/引用/列表/代码围栏/行内代码/wiki/图片/链接/粗体/删除线/斜体按优先级链 + CM6 ViewPlugin 可见区重建，样式类全 CSS 变量）；工具栏 10 内联 SVG（加粗/斜体/标题/列表/引用/代码块/链接/双链/图片 + 预览切换/取消/保存）；`[[wiki]]` 自动补全（wikiTitles 过滤 + 「创建笔记」项，closeBrackets 双尾吞并防 `]]]]`）；图片粘贴/拖入走 compressImage 单点；预览仍走 DiagramMdContent（mermaid/svg/html 图表直渲不变）；存储仍纯 markdown（换芯不动两端）。AI 辅助写作挂账另立项。
- **T59 生成笔记闭环（2026-12-10 用户立项「说生成笔记的时候再生成」+「HTML/SVG 能当笔记吗」+「笔记可根据用户要求修改」，拍板全按推荐）**：三工具落云端工具链（`yuanai_core/tools/note_tools.py`，gate L0/L1/L1，frozen exe 静态登记）——`create_note`（说「生成笔记/记个笔记/把这记下来」→ AI 组织正文，html/svg/mermaid 围栏块原样带入【T32 已直渲零新代码】，归属「收件箱」星球 source=ai，标题 ≤80 字/正文 ≤20000 字护栏）/ `get_note_content`（修改前先读；非精确匹配回相近标题 ≤8 条）/ `update_note`（「把 XX 笔记的 YY 改成 ZZ」→ 全文替换+索引重建+AI 字段刷新，用户可再手改）。前端 ToolCallCard 专用结果卡（已保存/已更新/已读取 + 字数 + 跳星球页）。**主动建议（拍板 D2 气泡下轻提示）**：候选 worker（T6-P1）生成后，最后一条气泡正下方小字条「要不要存成笔记？已备好 N 条候选」（原输入区上方 chip 迁址，轮询 4s×8 次，新发送/切会话即灭）→ 点击进候选区确认升笔记。顺带修复 planet_tool 检索工具 get_db 缺导入（2026-11-21 起静默失效）。

## Obsidian vault 双向同步（2026-09-25 落地）

知识星球笔记 ↔ Obsidian vault 指定目录（`知识星球/`）双向同步，本地 Agent 作桥（CLI 模式 `python -m agent.main --vault-sync`，配置存 `data/agent_config.json` 的 vault 节）。**托盘菜单入口已下架（2026-11-09 用户拍板：知识星球非主力）**——根因=托盘菜单回调线程弹 tkinter 目录选择框无焦点不可用（选不了/✕取消不响应/切窗口消失）；已配置用户的同步循环不受影响。去留待办：修复对话框（原生 Windows 目录选择器）或彻底移除三件套（vault_sync.py/planet_sync/前端徽标）。

- **同步引擎**：`agent/vault_sync.py` VaultSyncLoop——20s 纯轮询、`(size,mtime)` 两轮防抖、三向判定（`yuanai_core/pure/vault_note.py` sync_decision：双改本地赢 + 云端版落 `*.conflict-*.md`）、冷启动云端全量建基线、本地删 trash 归档 + 云端删保守墓碑、笔记级重试 + 请求级 20→40→80→300s 退避、状态 `data/vault_sync_state.json`（原子写 + .bak）
- **内容规范**：`vault_note.py` canonical_body 把图片链接统一为 `asset:{mid}/{basename}` 再算哈希（token/写法不同内容相同 → 哈希一致，防无限回环）；自实现 frontmatter（扁平标量，不引 PyYAML）；vault 文件名保留中文空格
- **落盘格式（S3）**：pull 内容里的 `asset:` 链接 → 下载到 `知识星球/assets/{mid}/` 并改写相对路径；frontmatter 锚点（planet_note_id/map_id/tags=星球名/source）；新文件上传成功后只回填 id 段（已有锚点绝不动用户内容）；云端标题变化 → vault 文件改名；本地图片上行未实现（状态报告 images_not_uploaded 计数不静默，S3b）
- **云端地基（S1）**：`api/v1/agent/planet_sync.py`（X-Agent-Id/X-Agent-Secret 鉴权，设备绑定映射，未绑定 403）——/pull/index（含星球名 JOIN）、/pull/content（≤50）、/push/upsert（按 map_id 幂等覆盖 + index_note 重建检索索引）、/push/delete、/asset 下载；planet_notes.content_hash（迁移 0010 + scripts/backfill_note_hash.py，存量空则现算）
- **状态徽标（S4）**：vault_sync_event 经 WS 上报 → `/admin/agent-status` 带 vault_sync 字段 → PlanetPage header 徽标（15s 轮询：已同步 N 篇 / 上传下载冲突计数）；SettingsPage 只读说明卡
- **验证**：`python -m agent.verify_vault_sync`（离线断言 15 项 + --online）；测试 test_vault_note/test_planet_sync_api/test_vault_sync_agent 共 17 项

## 记忆机制（短期工作记忆 + 长期条目化记忆）

「一个对话用到底」：最近 20 条原样保留（工作记忆）；超阈值（>20 条或 >8000 字）由豆包 lite 后台异步折叠成条目化事实（寒暄遗忘、点踩内容剔除）；设置页「我的记忆」卡透明可编辑；记忆注入 system prompt（`chat/router.py` 注入点，桥接与云端直连均生效）。

**记忆文件化（data/.yuan/，Claude Code 式，2026-10-11；v2 单文件 JSONL 2026-10-26）**：记忆不再写 MySQL 字段，改为云端工作目录 `data/.yuan/{user_id}/` 文件存储——**v2 = `facts.jsonl` 单文件**（每行一条 JSON：text/created_at/type/source，可 grep 排查，单行损坏跳过不丢全部）；v1 旧形态（每条一个 .md + `MEMORY.md` 索引）首次读取时**懒迁移**：读旧条目 → 写 facts.jsonl → 删旧文件（唯一真相切换）；**写入口只有云端进程**（折叠 worker + API 端点），本地 Agent 工具（remember/get/forget）经 `/api/v1/agent/memory`（agent 凭据）走 HTTP；`users.memory` 字段废弃，首次读时懒迁移导出为文件并清空旧字段（`yuanai_core/memory_store.py`：per-user 锁 + 单文件原子替换 tmp+os.replace + 微秒单调 created_at 保序 + 超限丢最旧）。**工具路径判定（2026-10-12 修复「部署后记忆失效」）按进程身份而非「试连 MySQL」**——试连在用户电脑上会连到本机开发 MySQL、记忆写进本地库云端永远读不到：云端容器（APP_HOME / APP_ENV=production）直连；本地 Agent 的 identity.server_url 指向远程云端 → 强制 HTTP 且 GET/DELETE 必须带 user_id（曾丢 uid 致 400），指向 localhost（本地联调）→ 直连本机库（`yuanai_core/tools/user_memory.py` `_memory_path()`）

- **触发**：`/chat/save` 落库后 fire-and-forget（`api/v1/chat/memory_fold.py`；请求内零成本预筛 + in-flight 防重 + 异常全吞）；工作线程重读 DB 消息数组 → 游标 clamp → 烧钱护栏（≥5 条或 800 字才调 LLM）→ 每日 50 次限额 → 折叠 → 合并 → 游标前进（失败不动自然重试；LLM 空输出=遗忘也前进）
- **游标**：`session_memory_state` 表（session_id PK / folded_count，max 语义只增不减；ai_chat 每次 save 全量重建 id 会变，游标必须是独立前缀计数；编辑重发自动回夹）
- **合并**：`yuanai_core/memory.py` merge_facts 只追加 + **双向去重升级语义**（新行 ⊃ 旧行 → 原地替换不丢细节）+ 上限 100 条/2000 字丢最旧；`parse_facts` 占位词黑名单（无/没有/暂无/（无）等，根治「无」垃圾记忆）
- **智能体自整理（organize_user_memory 工具，2026-10-12）**：模型可自行合并/改写/补充/删除记忆（`plan_organize` 差异推断：清单缺的旧行=删除候选，改写升级复用原 created_at 不洗白）。**删除硬护栏**（安全事故教训）：只删本会话内新增（created_at ≥ 会话首条消息时间，`current_session_id` ContextVar 三处 set：ws_client//stream/claude-stream）、每用户每日删 ≤ `MEMORY_ORGANIZE_DELETE_DAILY_MAX`(3) 条（Redis 计数 `mem_org:{uid}`）、审计日志 `data/logs/memory_audit.log`、任何护栏不过整单拒绝（fail-closed）；本地 Agent 经 `POST /api/v1/agent/memory/organize`（agent 凭据 + user_id + session_id）
- **定期自动整理（2026-10-25，模型自管理记忆）**：`api/v1/chat/memory_organize.py` 挂 /chat/save fire-and-forget——Redis TTL 节流（`mem_org_auto:{uid}`，每用户每 24h 一次）+ 条目数 ≥8 才触发；豆包 lite（`MEMORY_MODEL`，可 env 换 deepseek）把当前清单重写为「整理后清单」（合并重复/清理过时/补充事实，提示词明确「未列出的旧行将被删除」）→ plan_organize 差异推断 → 原子写回。护栏：单次删除 ≤ `MEMORY_ORGANIZE_AUTO_DELETE_MAX`(10，超出保留不删)、审计 source=auto_organize、LLM 异常/空输出静默跳过、Redis 故障跳过（烧钱保守）。与工具护栏并存不互扰
- **点踩**：ai_chat_feedback 三态互斥（liked/disliked，迁移 0009）；点踩消息在折叠 transcript 中被剔除并标注
- **编辑入口**：`GET/PUT/DELETE /api/v1/auth/memory`（PUT 超限 400 拒绝而非截断；DELETE 按行文本定位，多条命中 400 不误删）；前端 `MemoryCard.tsx`（每行删除按钮 + 全量编辑抽屉）
- **配置**：config/settings.py MEMORY_* 12 项（模型/窗口/阈值/护栏/上限/超时/日限额，.env 可覆盖）
- 已知限制（二期）：历史仍全量发送模型（不截断省 token）；claude-stream 无记忆注入；/voice/message 不触发折叠

## per-agent 分层记忆（2026-12-01，T30 P1-9 智能体关系架构 §5.4）

三层记忆的第二层（第一层=上文共享层 facts.jsonl；第三层=任务经验沉淀，远期 P3）：**每个智能体一份工作记忆，云端权威 + 本地缓存**。

- **存储**（`yuanai_core/agent_memory.py`）：`data/.yuan/{uid}/agent_memory/{agent}/`——`MEMORY.md` 索引（≤200 行，每行 `## slug — 摘要` 自动维护）+ 主题文件（≤2000 字，frontmatter 命中统计；slug 白名单防路径穿越；per-(user,agent) 锁 + 原子替换；写前先校验索引行数防孤儿文件）。agent 枚举：orchestrator（统筹）/claude/automation
- **注入口径**：每个 agent 只注入「共享层 + 自己私有层索引」；统筹额外读全部 agent 索引做委派决策（不读全文——引用式 + 提示用工具按需读）；注入块 3000 字截断（主路径 + offline 路径双注入点）
- **本地缓存**：`get_agent_memory` 工具（TOOL_CATEGORY=memory，gate L0）双路径——云端进程直连文件存储（唯一真相）；本地 Agent 经 `/api/v1/agent/agent-memory`（设备凭据，agent 白名单 400）全量同步 `data/agent_memory_cache/{agent}/`（1h 节流，失败读旧缓存离线兜底）。**删除类操作不暴露为 LLM 工具**（user_memory 安全事故教训同款）
- **网页记忆页** `/chat/memory`（三 tabs 分组 + 概览统计 + 主题列表展开/新建/编辑/删除；`GET /chat/memory/agents`、`GET|PUT|DELETE /chat/memory/{agent}[/{slug}]` JWT；固定段 /memory/agents 定义在 {agent} 参数路由之前）；入口=执行窗口身份卡「记忆」按钮（`?agent=` 深链锚定分组）+ 设置页共享层链
- 已知限制：任务卡「沉淀到 XX 记忆」入口未做（方案 §5.4 后续补）；命中统计 60s 节流写回（进程内）

## 计划闭环（2026-10-12，产品定位头号缺口）

「手机定计划、电脑执行」：① 对话制定计划（统筹 `create_plan` 工具拆步骤，只建草稿不自动执行；**本地统筹建计划时尽量绑定 script 工具名+params**）→ ② 云端持久化队列（**用户说「执行」** `execute_plan` 或计划页按钮才 queued；**v1 无定时调度**）→ ③ 本地 Agent `agent/plan_executor.py` 轮询拉取执行（10s 空转；**步骤绑定脚本 → registry.run 零 LLM 直跑**；未绑定（云端 fallback 建的，`.dockerignore` 排除 agent//skills/ 云端无脚本清单）→ bind_tools 一次 LLM 现场选脚本）→ ④ 手机看进度+结果（`/chat/plan` 计划页 3s/15s 轮询 + 结构化渲染）。

- **三表**（迁移 0015）：`plans`（draft/queued/running/done/failed + 冗余计数）/ `plan_steps`（skill 白名单 analysis|collection，automation 挂账；unique(plan_id,step_no)）/ `plan_runs`（**事件溯源 append-only**，只 INSERT——抄 dsh 设计）
- **断点续跑**：认领 = 条件 `UPDATE ... WHERE status='pending'` + rowcount==1 判定（CAS）；同计划严格串行（排除有 running 步骤的计划）；看门狗：认领超时 900s 由 pull 端点惰性重置回 pending、计划级 3600s 无进展判 failed；本地不落状态文件，云端是唯一真相源
- **失败重试**：retryable 且 attempt<2 → 回 pending 自动重试 1 次；确定性失败（无法处理/参数校验失败/未知脚本）不重试；failed 步骤用户可在计划页「重新执行失败步骤」
- **API**：用户侧 JWT `/api/v1/plan/*`（list/detail 带 runs+看门狗/execute 幂等带 agent_online/delete 运行中 409）；Agent 侧设备凭据 `/api/v1/agent/plan/*`（body 不带 user_id 由设备绑定推导，伪造 step_id 被 user_id 冗余校验 404；进度节流 HTTP ≥3s、事件表 ≥10s 或 Δ5%）
- **工具**：`yuanai_core/tools/plan_tools.py`（TOOL_CATEGORY=plan 自动发现）双路径复用 user_memory 的 `_memory_path/_agent_http`；intent_classifier 的 plan_task 平局优先；**计划工具不独立成气泡**（用户拍板，2026-10-14）：sender 归 orchestrator、工具卡挂统筹气泡
- **计划面板独立窗口化（2026-10-15，用户拍板：AI 不自动开关）**：气泡「打开面板」以命名弹窗打开 /chat/plan（`chat/planWindow.ts` 协议 + `chat/usePlanWindow.ts` 模块级单例——同名复用不堆叠、手机端同标签回退、弹窗拦截 navigate 兜底、1s 握手超时强制重载）；**开关完全由用户手动**（窗口内「关闭」按钮）；聊天页顶部「后台执行中」指示条（15s 轮询 queued/running 计划，显示标题与步骤进度，点击同样手动开面板）；弹窗模式 AppLayout 整条顶栏隐藏（完全独立形态）；Landing 入口卡已移除，路由保留作弹窗宿主。分析/自动化面板后续照此推广
- **执行器安全**：skill 白名单 + 托盘开关 callable 实时读 toggles + ScriptRegistry 参数校验；结果三层截断（文本 20K/blocks 200KB/事件 5KB）
- **验证**：`python -m agent.verify_plan [--online]`；pytest test_plan_*.py 五件套；P0 教训：`ScriptRegistry.run` 曾不接受 progress_cb 致委派路径 TypeError（061381a 修复 + test_plan_pure 回归断言锁死）

## 知识星球大融合愿景（2026-11-15 立项探索，方案 docs/knowledge-planet-vision-2026-11.md）

用户拍板（2026-11-15）：vault 与记忆、文件管理、知识库有相似处——方向=合并成「AI 与人类共同打造的知识星球」作为未来愿景；先根据成熟产品探索（三组并行调研完成：Notion/Coda 协作形态、Obsidian 生态本地优先与安全边界、AI 原生记忆产品沉淀与提案制）。**三条核心原则**：① 分层不合表（记忆=可变事实/笔记=人工长文/文件=原始素材/对话=来源，统一 id+backlink 串联）② AI 写回提案制（AI 永不直写人的正文——产出落候选区，人一键采纳/拒绝/回滚；用户原话等观察自动入档防审批疲劳；复用「只归档不删除」纪律）③ 文件为王+云边协同（md 唯一事实源，Milvus/文章化/记忆均为可重建派生层；本地 Agent 执行产物可回流——Notion/Obsidian 都没有）。借鉴落地映射 8 条（引用式问答/AI 字段自动填充/对话晋升知识/记忆可见可改/知识卫生/收件箱撤销/反链建议/只审推断）；**P0 记忆可见化已落地（2026-11-18）**：GET /auth/memory 附加 `entries`（facts.jsonl v3 来源字段）→ 记忆卡每行来源行（来源类型·时间·第 N 轮）+「查看对话」深链 `/chat?sid=xxx`（ChatPage 挂载初始化后串行打开并消费 query）。**P1 对话沉淀候选区已落地（2026-11-21）**：`candidate_worker.py` 生成链（/chat/save fire-and-forget，护栏同折叠：条数 ≥6 或 1200 字、每用户每日 ≤5 条、每会话每日一次 Redis 节流、in-flight 防重、异常全吞；CANDIDATE_MODEL 选择链 env→后台分配→deepseek-flash；source_refs 带 msg_id 深链回对话）+ 端点 `api/v1/planet/candidates.py`（list 按 status/session 过滤 / accept 调既有星球笔记创建链晋升 source=ai / reject 保留可反悔 / rollback 删晋升笔记回 pending——写回提案制的反向例外）+ 前端 `CandidatePanel`（星球页候选区卡：待确认/已处理两 tab、AI 生成 C5 徽标、采纳/拒绝/回滚、查看来源深链）+ 对话页轻提示（流结束 6s 后查本会话 pending 数 → 输入区上方小字链接，进入会话也查）；测试 test_candidates.py 9 项。**T32 人话化改版（2026-12-02，用户拍板「频率太高、全是 md 符号、体现形式依次是文字图片视频」）**：候选区/星球笔记/编辑器三处改 `DiagramMdContent` 分段渲染（`DiagramBlocks.tsx` 从 MessageBubble 提取 MermaidBlock/SvgBlock/InlineHtmlFrame 共享，markdown 排版 + mermaid/svg 图表直渲 + html 沙箱，符号不再裸露）+ 提示词按内容配 1-2 张图（表格可图表化/mermaid 白名单 flowchart、sequenceDiagram、pie/html 可选）+ 频率整改（同会话 pending 未清不再生成、每日上限 5→2、阈值 8 条/1600 字、skip 宁缺毋滥）。位图生图/视频形态挂账演进（`plans/candidate-humanize-2026-12.md`）。**P2 笔记 AI 字段 + 复审徽章已落地（2026-11-21）**：迁移 0040（planet_notes 加 tags/verified/verified_at/ai_fields_hash）——笔记创建/内容变化后 fire-and-forget `api/v1/planet/note_fields.py` 自动填充摘要+标签（源变检测：ai_fields_hash 锚定上次生成哈希，内容没变不重烧 LLM；护栏同折叠：in-flight 防重+每日 ≤20+异常全吞；NOTE_FIELD_MODEL 选择链同款）；「已验证」复审徽章 `POST /planet/notes/{nid}/verify` 人确认/撤销（前端笔记视图标签行+徽章按钮，PlanetReader）；**P3 vault 回归已落地（2026-11-21）**：网页面板加「Obsidian 双向同步」卡（当前目录显示 + 「选择文件夹」按钮 → 托盘原生目录选择器 → save_vault_config → `tray.restart_vault_loop()` 停旧线程按新配置重启）——根治托盘菜单回调线程 tkinter 无焦点不可选的历史问题（面板入口=唯一例外原生选择器通道的复用例）。vault 三件套代码保留；P2/P3 之后的挂账候选（知识卫生/AI 关联建议/执行产物回流）未排期。

## 桌宠联动（dsh-pet-indesktop，2026-10-22）

愿景 P4「PC 桌面悬浮宠物」从 pywebview 自研改为**直接整合开源桌宠 dsh-pet-indesktop**（MIT，PySide6；用户原则：不重复造轮子，先联动可用、换皮挂账）。

- **协议**：本地 JSONL 文件事件总线（docs/AGENT_LINK_PROTOCOL.md）——桌宠 ByteOffsetTailer 只读监听 `agent-events/xiaoyuan.jsonl`；六态 thinking/working/attention/error/idle/sleeping + Claude hooks 兼容事件名；零改桌宠代码
- **写方**：`agent/pet_events.py`（追加写 / 连续同状态去重 / ~1MB 轮转 / 失败静默 / **只写元数据**）；orchestrator 四时机挂事件：思考→thinking、工具调用→working+工具名、工具结束→thinking、完成→idle、报错→error
- **配置**：`python -m agent.pet_events --setup` 一键探测 %APPDATA% 桌宠配置目录并合并写入 custom_agents「小元AI」（改前备份 .bak）；`PET_EVENTS_PATH` 可覆盖路径；`--test` 发演示事件
- **验证**：setup 后重启桌宠 → 右键「Agent 联动」勾选「小元AI」→ 聊天派活观察动作/气泡
- **托盘托管（2026-10-22 完成）**：托盘菜单「桌宠」子菜单——启动/关闭桌宠（`find_pet_exe` 探测 PET_EXE_PATH > %LOCALAPPDATA%\dsh-pet\* > Agent exe 同目录 dsh-pet\*）+ 一键联动设置（跑 setup()，未装桌宠时通知指引）；全部独立线程 + 失败只通知不崩托盘
- **换皮机制（2026-11-11 实机核查）**：外观 = `assets/characters/<角色>/videos/` 下 7 类动作透明底 WebM（idle/move/click/drag/random/turn/events）+ `frameseq/` 帧序列回退——换 WebM 文件即换皮，零代码改动
- **融合路线（2026-11-11 用户拍板方向）**：① 近期=体验一体化（Agent 退出自动关桌宠 / 设置面板加桌宠卡 / 下载入口自家网站）② 长期=内嵌融合——dsh-pet MIT 源码 vendored 进 Agent 进程（PySide6 入 exe，单安装单进程单菜单），**只融核心（动画播放/置顶/拖拽/点击 + 状态联动），丢弃冗余（占卜/聊天/自带更新器/多槽位/overlay）**，换皮小元球 WebM 一并做；前置=VPN 拉源码 + 体积评估
- **挂账**：换皮小元球素材（assets/characters manifest + WebM 帧动画）；stream_target/CC 桥接 approval→attention 扩展

## 终端对话 CLI（P1 产品愿景，2026-10-23 落地；v2 企业级重构 2026-10-25）

`python -m agent.terminal` 或直接 `yuan`——Windows 终端直接对话本机 Claude Code / 本地 LLM（终端=P4 桌宠的天然搭档，补桌面主动对话入口）。

- **启动（仿 claude 命令，2026-10-25 用户拍板两入口合一——本地 Agent = CC 式终端）**：`python -m agent.terminal --install-yuan` 一键装进用户 PATH（%LOCALAPPDATA%\yuan\，PowerShell 用户级 PATH 写回防 setx 截断，幂等）——**`yuan` = 本地 Agent 的终端形态**：REPL 模式**同进程后台拉起 Agent**（云端 WS 联动 + 计划执行器 + 桌宠一体，`agent/main.py` 抽出 `run_agent()→AgentHandle` 供 terminal 复用；无身份文件静默跳过）；`yuan --install <安装码>` 注册 / `yuan --tray` 托盘 / `yuan -p "问题"` 单轮（claude -p 同款，思考不外泄）/ `yuan --mode chat` 本地 LLM；**`yuancc` = Claude Code 原生终端**（薄封装透传，无 claude 报错提示）。**桌宠联动双通道**：yuan 走 pet_events，yuancc 走 CC hooks（claude_guard 扩展 PreToolUse→working / PostToolUse→thinking / Stop|SessionEnd→idle）。ws:// 护栏收敛：localhost 免环境变量放行，远程明文一律拒绝。备选：`terminal.bat` / 托盘「终端对话」
- **v2 企业级交互（2026-10-25）**：**rich** 渲染——回答以 Markdown 流式渲染（标题/粗体/表格/代码块 pygments 着色）+ 面板回答块，思考 dim 斜体；**prompt_toolkit** 输入——多行（Enter 提交 / Esc+Enter 换行，粘贴多行代码不碎行）、跨会话命令历史 data/terminal_history.txt（↑↓ 找回/光标编辑）；**Ctrl+C 第一下停止本轮生成回到提示符**，空闲再按退出；非 Windows 控制台（Git Bash mintty 无 winpty）输入层自动回退 input()，rich 渲染保留；/chat 与 /claude 统一流式（llm.astream / SDK loop，不再全文突现）；渲染层抽象 Plain/Rich（管道纯文本 / tty 流式，测试可注入）
- **模式**：`/claude` 默认（复用 `claude_loop.run_sdk_loop`，与云端桥接同一条代码路径；审批流终端内 Y/N，fail-closed）/ `/chat` 本地 LLM 直连（`TERMINAL_CHAT_MODEL` 可配）；`/history` `/clear` `/quit`
- **托盘入口（2026-10-23 三本地合一）**：托盘菜单「终端对话」→ `find_terminal_launcher()` 探测（源码树=当前解释器+仓库根；frozen exe=向上四级探测 venv\Scripts\python.exe+agent\terminal.py）→ CREATE_NEW_CONSOLE 开新控制台窗口；发布版无源码环境通知提示。Agent 常驻+桌宠+终端三样统一托盘托管
- **会话续接**：独立 `data/terminal_sessions.json`（不与云端桥接 claude_sessions.json 互串）；REPL 默认自动续接上次会话（--new 新开会话）；管道模式单轮不落盘
- **安全**：cwd 锁仓库根（CC_PROJECT_DIR / 数据根 cc_config.json 可指真实仓库）；工具执行经 claude_loop.execute_tool 安全分类（deny/review 与桥接同口径）；`_BRIDGE_SYSTEM_PROMPT` 已上移至 claude_loop 共享（改一处两端生效）
- **CC 工作目录可配置（2026-11，取代「必须设系统环境变量 + 重启」）**：选择链 `CC_PROJECT_DIR`（进程级覆盖）> 数据根 `cc_config.json` 的 `project_dir`（持久化；`python -m agent.cc_workspace --set <目录>` / `--show` / `--clear`，写数据根故不污染仓库、不进 git status）> 源码根 / 内建 workspace。`agent/cc_workspace.resolve_project_dir()` 为唯一解析器，`bridge_policy.current_project_root()`（Write/Edit 边界）与 spawn cwd 均**每次动态解析**——运行期切换下一轮即生效，不必重启 agent/Windows。安全不放松：目标目录缺 guard 时 `guard_ready` 仍 fail-closed 拒绝 spawn；`set_project_dir` 拒绝盘符根 / 用户主目录 / 不存在目录，配置坏 JSON 或目录被删自动回落默认根。测试 `test/test_cc_workspace_config.py`（12 项）
- **编码防护（真机踩坑）**：Windows 管道 GBK/UTF-8 错位与网关流脏字节会产生孤立 surrogate——stdin 按字节读 + utf-8/gbk 双解码兜底（`read_stdin_query`），token/结果/落盘全链路 `_clean_text` 清洗（anthropic SDK openapi_dumps 严格 utf-8 编码，带 surrogate 必崩）
- **网关工具声明形态（2026-10-23 修复，云端桥接 SDK 模式同时受益）**：DeepSeek 官方 anthropic 兼容网关不认内置工具 type（422: unknown variant `bash_20250124`，只认 web_search_*）——`sdk_tools()` 按 ANTHROPIC_BASE_URL 含 deepseek 判定：网关端点发自定义 schema 工具（Bash/Edit 别名，classify/执行器零变化），Anthropic 官方端点保持内置声明
- **桌宠联动**：thinking/working+工具名/attention(审批)/idle/error 挂 pet_events
- **云端观测面（O1-O3，2026-10-26）**：执行元数据单一收口云端——`POST /api/v1/agent/activity`（设备凭据，只收状态/工具名/≤120 字，**绝不上传内容**）；yuancc 无 WS 连接经 claude_guard 独立线程异步上报（桥接调用跳过防重复，读 agent_identity.json，失败静默）；`_get_agent_status` 合并 WS+REST 活动（`_merged_activities` 按时间取最近 10 条），离线设备带「（离线上报）」条目——手机随时看电脑在干什么（愿景「手机定计划、电脑执行」观测面）
- **测试**：test/test_terminal.py 21 项（零网络 mock，v2 流式 astream 注入）+ test_claude_loop 3 项网关形态 + test_agent_activity 5 项；真机实测管道 /claude /chat、活动上报 200 与工具调用闭环全通
- **终端 TUI v3.0 全屏三区（2026-11-12，#36 落地，方案 plans/terminal-tui-2026-11.md）**：`FullscreenRenderer`（agent/terminal.py）——顶部状态栏（本地 Agent 在线点=进程内 WS 状态 AgentHandle.status / 模式 / cc_workspace 工作目录 / 会话号 / 桌宠最近状态 / ?帮助）+ 对话流块（thinking 折叠块「▸ 思考 (Xs) · N 次工具调用」挂工具卡上方、tool 紧凑行「▸ ⚙ 工具名」折叠输出、answer Markdown、info/error 行）+ ptk 输入 dock。**交互**：↑↓ 选块 / Enter 展开折叠 / PgUp/PgDn 滚动回看（scroll_blocks）/ Esc 取消——keybinding 改状态后以 `_REFRESH` 哨兵退出 prompt，run_repl 重绘后重新进入（pending_input 保留未提交输入）；流式 = Live 原地刷新（非 alt-screen 与 ptk 不打架）+ 光标 ▍。回退链不变：ptk 失败 → ANSI 正常降 v2 RichRenderer / 无 ANSI 降 PlainRenderer(use_ansi=False)；管道模式纯文本零改动。**托盘「终端对话」WT 化**：源码形态优先 `wt.exe new-tab` 开 Windows Terminal（未装回落 CREATE_NEW_CONSOLE）；冻结 exe 形态维持 --run-terminal 自建控制台。**#40 chat-token 端点**（api/v1/agent/router.py）：`POST /api/v1/agent/chat-token` 设备凭据 → 绑定用户会话 JWT（与 my-profile 同模式；冻结检查 C7 同口径；track_session 不登记不占登录会话数）——v3.1 云端对话通道的前置，middleware 放行清单已加。
- **终端 TUI v3.1 云端对话通道（2026-11-12，d1206ff/122a367，#37 落地）**：`agent/chat_client.py` CloudChatClient——chat-token 换 JWT（懒取缓存+401 清缓存重取一次）→ 复用 /chat/* 用户端点（main-session/sessions/messages/stream/save）——**终端=网站对话第三端**（发消息走 /chat/save 同链路，网页立即可见）；SSE 流逐事件 yield（调用方按需 await 审批）；`/chat` 改为云端对话（云端=小元AI 正身，文案无「兜底」），`/claude` 本机直连专业模式保留（本地草稿 terminal_sessions.json）；/sessions 列表+切换（历史→块：你▸/回答）；backend_event → 状态栏「本机执行/云端执行」；审批卡=approval 事件→终端 Y/N→body.decision 回传（120s 超时默认拒）；斜杠命令补全（WordCompleter pattern ^/）；Ctrl+R 反向历史搜索（ptk enable_history_search）；/status /plan(网页入口，终端队列视图 v3.2) /panel(panel.py 落盘 URL 文件) /pet on|off；/clear 云端模式只清显示。测试 test_chat_client.py 8 项（假 httpx 注入）。**#13 VT 自愈**：GUI 程序 AllocConsole 自建控制台默认无 VT 处理（色码乱码+ptk 失败根因）——tray._alloc_console 与 terminal._try_enable_vt 双处 SetConsoleMode 开 ENABLE_VIRTUAL_TERMINAL_PROCESSING/INPUT。测试：test_terminal_fullscreen.py 8 项（Console(record=True) 注入断言块状态/折叠/滚动/哨兵循环/WT 承载）+ test_terminal 补 5 项（#13）+ test_agent_chat_token 4 项
- **终端 TUI v3.2 观测右栏（2026-11-12，#38 落地）**：① 右栏「执行观测」——`/chat/cc-activity` 增 `activities` 字段（最近 5 条，向后兼容），chat_client.activity() 拉取；FullscreenRenderer `_body()` 用 `Table.grid` 两列并排（左列弹性=全宽−34，右栏固定 34；窄终端 <72 或无身份降级无右栏）；15s 轮询线程 `_start_observe_poll` → `tick_observation` 渲染时机守卫（**ptk 输入等待中只更新状态不重绘**——防与输入行打架，工具栏 mini 观测线由 ptk refresh_interval=1s 自身刷新兜底实时性；Live 流式中走帧更新；非输入态整屏 redraw；Console/Live 均有锁线程安全）；状态点活跃绿/空闲黄/无响应黄条（>300s 网页同语义）/离线灰；usage_event → set_usage 上轮 token 消耗进右栏（v3.1 挂账消费）。② `/plan` 终端队列视图——用户 JWT 走 /api/v1/plan/list + /plan/{pid}（与网站同列表），列表=状态词+rich ProgressBar 进度条（WT utf-8 下 `━`，legacy 控制台 ASCII 降级），`/plan <序号|id>` 详情=步骤逐行（✔完成/●执行中%/✗失败错误）；Esc/Enter 退出回对话流（任何输入也退出，命令照常分发——曾因编辑错位吞命令，测试锁死）。③ 桌宠六态进状态栏色点（working 黄/error 红/idle 绿/thinking 青/attention 紫/sleeping 灰空心，PET_STATE_STYLE）。**顺手修复 v3.0 遗留 bug**：`Text.assemble` 不解析 markup——状态栏曾显示字面 `[green]● 在线[/green]`（#36 起一直存在），改样式直传。测试：test_terminal_fullscreen 补 9 项（右栏并排/降级/状态词/tick 守卫/计划视图/色点/markup 回归）+ test_chat_client 补 3 项 + test_agent_activity 补 activities 断言
- **终端连接与启动分离（2026-11-12 用户拍板「连接是连接、启动是启动」）**：yuan **不再同进程拉起后台 Agent**（main() 里 run_agent 调用移除）——纯对话客户端。在线点改由观测轮询驱动（`_agent_dot` 回退链：status_provider → `_observe` online 字段 → 离线灰；通道就绪无数据=连接中黄）；后台 Agent（云端 WS 联动+计划执行器）是独立进程（托盘 exe / `python -m agent.main`，本地启动由 AI 管理）；`--no-agent` 参数保留兼容（发布版 exe 传递，现为无操作）；/status 消费观测数据。**alt-screen 固定顶栏/输入（用户诉求「像 CC」）**：FullscreenRenderer `enter/exit_alt_screen`（\x1b[?1049h/l）——scrollback 不再残留重复顶栏帧；REPL 正常退出恢复主缓冲（异常路径进程退出时终端自动恢复）；ptk 输入与 alt-screen 共存是 pgcli 同款成熟模式；管道/纯文本回退不进；启动即重绘一次（此前状态栏要等首次按键）。**真机崩溃×2 修复**：① ptk `prompt_async(default=None)` → `Document(None)` len(None) TypeError（b02ac43，潜伏自 #36，#13 VT 自愈后 ptk 首次真正工作才暴露）② keybinding 以 `_REFRESH` 哨兵退出 prompt → prompt_fn 曾对哨兵对象 `.strip()` 崩 AttributeError（↑↓/Enter/Esc 选块路径从 #36 起从未真正跑通）——非 str 原样回传。**刷屏×2 修复**：后台线程 warning（ws/plan）+ httpx/sqlalchemy/alembic 的 INFO 经 `_quiet_background_loggers` 降 ERROR（agent.log 仍全量留档）。**capabilities 补 claude_code**：`agent_capabilities()` 纯函数（skill 清单 + claude_code）——cc-activity 观测过滤与前端 @面板都认该键，此前终端设备缺它致观测右栏把本机条目过滤掉显示离线
- **测试隔离事故（2026-11-12 全量 307 个 UnicodeDecodeError 排查）**：GBK 字节泄漏进 pytest 捕获缓冲→后续无关测试 teardown utf-8 解码全崩。根因=测试内 `Console(record=True)` 不指定 file（默认写真实控制台），富文本渲染输出落进全局捕获。**教训：测试注入渲染器必须 `file=StringIO()` 与真实终端隔离**（test_terminal_fullscreen 全部收敛）。另修 test_context_usage 数据债：每次跑插 3 条不清理，主对话累积超 60 条后 truncated 翻转断言崩——测试开头先清残留
- **终端 TUI v4 Textual 渲染层（2026-11-15，决策点 A 拍板引入）**：用户实测痛点（消息多全帧重绘抽搐/无鼠标滚轮/固定顶栏不牢）→ 选型回答**不换 JS**（CC 用 TS+Ink 是 Node 生态；换 JS=拆进程重写全终端）——Python 界 CC 对应物=**Textual**（widget 树+diff 渲染只重绘变化 widget+原生鼠标滚轮+固定 Header/输入 dock+alt-screen 自动进出+自带测试工具）。`agent/textual_ui.py`（TextualRenderer + YuanTerminalApp + ApprovalModal + DockInput）：渲染器接口与 v3 同形；**命令分发与回合执行与 v3 共用**（terminal.dispatch_command/run_turn + ReplContext 单一行为事实源）；共享渲染逻辑提取 `_header_text`/`_agent_dot_tuple`/`_observe_lines`/`PLAN_ST_WORD`/`PLAN_ST_STYLE`/`SLASH_COMMANDS`/`_truncate_tool_output`/`history_to_blocks`/`_wire_observe`。**本地终端第三端（2026-11-15 用户验收拍板「消息同步没有/cc 接续没有/仿照成熟产品」；同日修正：不是「网站桌面客户端」——主对话入口唯一=网站/移动端，yuan=无凭证用户的本地终端）**：/claude=接续**网站的 CC 窗口会话**（agent_kind=claude，无则自动新建；发消息走 /chat/claude-stream 云端桥接本机 CC，与网页 CC 窗口完全同步）；/chat=云端小元主对话；原「本机 SDK 草稿」降级为 /local（不与网站同步）；/sessions 按当前窗口过滤；启动即接续云端窗口（v3/v4 双路径，云端不可达回退本地历史）；chat_client 增 list_sessions(agent_kind)/create_session(agent_kind)/stream(kind)/send_decision(kind)；真机探针 chat-token→CC 窗口会话全链路通过。**简洁化**：审批卡紧凑（max-width 80 列/命令截断 80/小按钮，网页 ApprovalCard 同款，modal 即呈现不塞重复 info 块）；空闲态提示条隐藏（CC 同款零噪音）；思考/工具行并入回答气泡视觉。
- **Claude Code 环境自部署（2026-12-03，T35-P0 愿景第一步，方案 plans/local-entry-merge-2026-12.md）**：愿景定调「PC 就只是终端，智能体进入系统后检测环境和阅读说明书」——本地 Agent 现在能**自动扫描必须环境并自行补全**。设置面板新增「Claude Code 环境」卡：六行状态点实时扫描（Node.js≥18/npm/Git/Claude Code/小元AI 插件/DeepSeek Key），「一键补全」逐项 check-then-act 幂等安装（npmmirror 镜像，约 2 分钟，已装步骤自动跳过），「验证 Key」DeepSeek 原生 API 最小请求，「打开终端」直接进带小元AI 插件的 Claude Code，「还原环境」一键卸载（Node.js/Git 不动）。托盘「Claude Code 原生终端」未装时不再弹 npm 命令，改为引导面板一键补全。核心逻辑 `agent/cc_env.py` 纯 stdlib 零新依赖 + 可探测分层（Node/Git/CC/MCP/key 各层独立），将来换系统（含机器人 OS）只换安装命令层。key 只走面板进程内存 → setx 本机环境变量（11 变量白名单，模型默认 deepseek-v4-pro[1m]+deepseek-v4-flash 可改），不上传不落盘，日志全链路脱敏截断。**P1（同日）托盘菜单合并智能路由**：原「终端对话」+「Claude Code 原生终端」两个入口合并为一个「打开终端」（default=True）——智能路由（CC 就绪→原生 CC / 环境不完整→通知+面板补全 / 有 Key 未装→面板一键补全 / 无 Key→内置终端兜底），默认方式在面板「Claude Code 环境」卡单选组可改（`terminal_pref` 存 agent_config.json：auto/cc/tui）；新增托盘独立菜单项「Claude Code 环境」直达面板补全卡，「打开 Web 对话」提级为「打开网站对话」。**图标单击直达终端**（用户追问「左键单击直接进终端，现在是进web」）：pystray Windows 左键单击=激活菜单 default 项（`WM_LBUTTONUP → Menu.__call__`），「打开终端」作默认项即左键直达；桌面「小元AI Agent」图标新增 `--open-terminal` 参数（单实例保护之前拦截）走同一套智能路由直接开终端（托盘继续后台运行，没在跑顺手拉起；安装器/引导器快捷方式带参数，老安装的快捷方式由新 exe 启动自愈改写）；防连点冷却从内存全局变量改为落盘时间戳（`terminal_launch.json`）——托盘左键双击与桌面图标双击跨进程共享冷却，只开一个终端窗口。**本次批次不涉及打包**——面板新卡与菜单合并需下一次打包 exe 才进用户机器
- **展示层对齐网页端对话（2026-11-15 用户拍板「仿照网页端」）**：用户消息=右对齐品牌蓝底白字气泡（urow 容器级对齐——Textual 8 子件级 align-horizontal 不生效）、AI=身份标签行（● 色点+名称+AI 徽标）+左侧品牌色条+面板底（sender 戳记全链路：claude 棕色/历史透传）、流式回答同款气泡+`Markdown.append` 增量解析+50ms 节流。**跟随滚动=事件驱动**（滚轮上滑/PgUp/拖拽=暂停，回底/End=恢复——watch_scroll_y 曾把 reflow 抖动误判为用户滚动：跟随被误杀、flush 把滚轮拉回底部、结束停首页）。**发送体验（用户实测第二批）**：`add_user_message` 双渲染器——自己发的消息发送即上屏右对齐蓝底气泡（此前只落库/发云端渲染器无用户块，历史可见是因 load_history 重建）；Esc+Enter 换行改和弦窗口（1.2s 定时解除——粘性武装曾劫持之后每次 Enter 误插换行）；生成中 Enter 提示条反馈（不再静默）。交互：Enter 提交（计划视图退出/选中块优先，生成中忽略）、Esc+Enter 换行、↑↓ 选块、PgUp/PgDn 滚动、End 回底、Tab 斜杠补全、Ctrl+R 历史 modal（**CC 同款增量搜索：键入即过滤 + ↓ 进列表 + Enter 回填**）、**? 帮助浮层（HelpModal：命令/按键/说明一屏速查，? 键与 /help 同入口，Esc/q 关闭）**、F2 网站对话、Ctrl+C/Ctrl+Q 第一下停止/空闲退出；审批=App 内 modal（默认焦点拒绝=回车 deny、120s 超时 deny fail-closed、停止时收起即决议拒绝）。**核心架构（审查根因修复）**：**回合在独立 asyncio 任务跑**——提交 handler 内整段 await 回合会阻塞 Textual 消息泵（Ctrl+C 停不下且回合结束后误退出 + 审批 modal 死锁 120s 自动拒绝 + 生成中滚轮/输入全部排队）；流式走 stream 快速路径 + header/hint/observe/plan 签名比对防每 token 重建。**实现教训**：① Textual 8 的 `call_from_thread` 拒绝同线程调用——`_post` 按 thread ident 分路 ② `Widget.remove()` 延迟生效——块对账按 bid 不按下标 ③ `on_resize` 先于 `on_mount` ④ 流式节流 + monotonic 计时 ⑤ FileHistory 同格式（单一写路径教训 #3）⑥ CSS width:auto 挂容器致内容测量塌缩（标签一字一行/内容不可见，SVG 截图抓出）——气泡样式挂子件。降级链保留：textual 未装/运行期失败→回退 v3 全屏 ptk（main/run_repl 双处 try + return_code 检查 + 轮询线程 detach）；requirements +textual、spec +collect_data_files/hiddenimports（打包批次验证）；tray 自建控制台补 `sys.__stdout__`（Textual WindowsDriver 依赖）。测试 test_textual_ui.py 65 项；全量 947 过+12 既有环境项（token_usage 同源 flaky 单跑全过）。**终端愿景定版（2026-11-15 用户指令「仔细设计一下，本地终端到底该怎么样、如何实现愿景」，方案 plans/terminal-vision-2026-11.md，D1-D4 已拍板，P0+P1 落地）**：定位一句话=**终端=网站的桌面窗口 + CC 的形态 + 电脑执行的可视化现场**。P0 消息同步闭环：15s 增量轮询当前窗口会话（指纹协议同网页多端同步、msg_id 去重合入、进行中跳过）——网站发的消息终端实时上屏（「消息同步没有」的另一半）；D1 启动永远接续网站 CC 窗口（/local 手动）；D3 /new 按窗口新建会话；P1 CC 窗口执行时间线形态（D4 仅 CC 窗口：扁平全宽+CC 棕左色条、标签行隐藏；小元窗口保持气泡）；状态栏窗口徽标中文。**T2 品牌对齐已完成（2026-11-18）**：`register_theme` 注册 yuanai-dark/light（**Textual 8 CSS tokenizer 不支持规则内 `$var:` 声明**——实测 TokenError，色板走 Theme 字段与网站 index.css 变量对偶；用户气泡暗色底经 `-dark-mode` 类覆盖 #1d4ed8）；`agent/terminal_theme.py` 启动链=云端 `/api/v1/agent/my-theme`（新增端点，设备凭据→users.theme，与网站 ThemeContext 同列互同步）→ data/theme.json 缓存 → TERMINAL_DARK（v3 兼容）→ 暗色；`/theme [dark|light]` 翻转+回推。**T1 挂账代码侧已完成（2026-11-18）**：滚轮落位判定同帧去重（`_refollow_scheduled`）+ `_new_block` 块构造单一工厂（8 处字面量收敛）+ `_plan_detail_head`/`_plan_step_line`/`_plan_item_head` 计划行模型 v3/v4 共用。挂账：P2 /sessions 窗口徽标+委派任务卡呈现、P3 流式 diff 高亮（#18）、打包批次真机验证、吉祥物彩蛋

## 语音对话

**半双工语音聊天（2026-11-14 重写，用户拍板「语音通话基本残废，直接用 deepseek」）**：DeepSeek ASR + TTS 替代火山 RTC——`VoiceCall.tsx` 按住说话卡（Portal 挂 body 全屏居中，手机 X5/WebView 下 fixed 不偏移）：按住录音（MediaRecorder opus，指针捕获 + pointercancel 兜底 + 识别中防重按）→ 松手 → OfflineAudioContext 重采样 16kHz WAV → `POST /api/v1/voice/asr`（DeepSeek ASR，≤8MB）→ `POST /api/v1/voice/message` 转录落库**拿 msg_id** → 发送链路追加唯一用户气泡带同 id（**转录不直接追加 UI**——2026-11-16 事故：await 落库后追加的气泡落在 assistant 占位之后，SSE 按「最后一条」更新致 AI 回答写进用户消息且显示两遍）→ AI 流式回答 → 自动朗读（DeepSeek TTS）。**自动朗读 tick 一律在最后一条气泡处消费**（执行窗口/任务卡不读但消费——残留 tick 曾泄漏到切回后的会话乱读旧消息，同批修复）。生成中按住说话：转录先落库，流结束按 msg_id flush 追加。

- 旧火山 RTC 链路保留未删（前端不再使用）：`POST /voice/start|end`（room/task + StartVoiceChat/StopVoiceChat）、`api/v1/voice/rtc_token.py`（VeRTC Token「001」二进制格式）、`v4_sign.py`（OpenAPI V4 签名）、请求体对齐官方 rtc-server-demo-open 1201 模板（联调参数集中在 `_build_start_body()`）
- 配置：`.env` 的 VOLCANO_ACCESS_KEY/SECRET_KEY（IAM）、VOLCANO_RTC_APP_ID/APP_KEY（RTC 应用）、VOICE_LLM_ENDPOINT_ID（方舟接入点）、VOICE_ASR/TTS_APP_ID+ACCESS_TOKEN（豆包语音控制台）、VOICE_ASR_RESOURCE_ID（须并发版）、VOICE_TTS_VOICE_BOT（通话机器人音色，主智能体=少年梓辛小男孩）；未配置时 /voice/start 返回 503；**调参**（VolumeGain/StreamMode/end_window_size/MaxTokens/TopP/Prefill 等 12 项）已下沉 `config/settings.py` 的 VOICE_* 常量，`.env` 可覆盖（.env.example 有注释档）
- **气泡朗读（豆包同款，流式边收边播 + 帧协议，T60 起双源）**：AI 消息喇叭图标 → `POST /api/v1/voice/tts`（**逐请求双源分流**：speaker 前缀解析——DeepSeek TTS 流式裸 wav/mp3 直转 或 豆包 seed-tts-2.0 单向流式，豆包凭据缺失自动回退 DeepSeek）→ 后端 `_tts_response` 边到边转发并**聚合 ≥VOICE_TTS_CHUNK_BYTES(8192) 发帧**（`api/v1/voice/tts_proto.py` 帧协议：kind 1B + len 4B BE，0x01 音频/0x02 错误/0x00 结束；EOF flush 残余 buf；中途失败发显式错误帧不再静默断流）→ 前端 `_voiceStream`（voiceTtsStream/voicePreview 共用）帧解析 + **首字节嗅探**兼容旧裸 mp3 → MessageBubble **分段连播**（`toSpeechText` 口语化 + `splitSpeechSegments` ≤200 字/段；串行合成+预取 1 段；**每段一个 Audio 整段播放**，段内不再字节切分根除接缝咔哒）——长文不再截断（原双重 1000 字上限已去），首声延迟 ≈ 首个分片合成
- **语速**：`VOICE_TTS_SPEECH_RATE_BUBBLE`（int [-50,100]，100=2.0x；火山 v3 unidirectional `audio_params.speech_rate`，**与 RTC 双向通道的 float 倍率 `VOICE_TTS_SPEECH_RATE` 语义不同勿混用**）；`VOICE_TTS_MAX_CHARS`（默认 3000，单请求上限）
- **自动朗读开关**：**顶部栏右上角喇叭图标**（豆包同款位置，开=accent 喇叭/关=斜线喇叭）+ 设置页「自动朗读」卡；`hooks/useAutoRead.ts` useSyncExternalStore 跨组件同步（localStorage 键 `autoRead`，**默认开启**，仅显式存 '0' 为关）
- **每 Agent 独立音色（T60 双源 2026-12-10 升级）**：单一事实源 `yuanai_core/pure/voice_providers.py`——`VOICE_PROVIDERS` 14 音色（DeepSeek 2：stella/tide + 豆包 12：`*_uranus_bigtts` 系列，全部本地实测有效；1.0 mars 会 55000000 不匹配）；speaker 带 provider 前缀（`volcano:zh_...`/`deepseek:tide`）经 `parse_speaker` 分流，裸名自动识别（stella/tide→DeepSeek、zh_*→豆包）兼容存量配置，豆包凭据缺失自动回退 DeepSeek tide。`_DEFAULT_AGENT_VOICE_MAP`（6 键：orchestrator/local/analysis/collection/automation/claude）恢复 per-agent 差异化（小元=少年梓辛、分析=小鹤、采集=开朗弟弟、自动化=清新女生、CC=阳光青年）；后台 ModelsTab「Agent 音色分配」卡（admin 专属，T23-P0 口径）下拉 14 音色分组 + 试听（`POST /api/v1/voice/preview` 与朗读同帧协议）；`GET /api/v1/auth/agent-voices` 下发 options（前端单一事实源）、`PUT` 按注册表严格校验；`voice_tts` 按消息 sender 查表选音色

## 工具系统

- **北京时间权威来源（2026-10-23）**：云服务器时区是 UTC——LLM 可见时间（`get_current_time` 等 datetime 工具、/stream 日期注入）必须走 `yuanai_core/pure/beijing_time.py` 的 `beijing_now()`（UTC+8 固定偏移 naive 墙钟，零 zoneinfo 依赖，中国无夏令时），**禁止在 LLM 可见链路直接用 `datetime.now()`**（曾致对话报时差 8 小时）
- 通用工具：`yuanai_core/tools/` 自动发现，61 个（21 个模块，7 个类别子集 53 个：general/crawl/data/file/memory/knowledge/stats）
- 工具类别标签：每个模块顶部 `TOOL_CATEGORY`，`load_tools_for("crawl", "data")` 按需加载
- Agent 专用工具：`agent/tools/` 递归扫描，20 个（浏览器 18 + 截图监控 2；题目审核 T42 已退役）
- 工具总计：61 共享 + 20 专用 = 81 个，按 Agent 角色精准分配
- 分析脚本：10 个 script_*（9 分析 + 1 网页采集，SCRIPT_KEYS 静态表），输出协议：`__IMAGES__` + `__HTML__` + `__RESULT__`
- **文件工具云边口径 + 写入回读校验（V1-1，2026-11-05）**：路径口径单点实现于 `utils/safe.py`——`resolve_within`（外部路径归一化为 base 下相对路径、拒穿越）/ `normalize_save_filename`（写工具剥离 data/file/csv 合法前缀）/ `verified_write`（写后回读比对，不一致抛 IOError 上游收到异常）；`save_data_csv` 成功消息返回规范相对路径 `data/file/csv/x.csv`（模型回读即中，不再双拼 data/ 读不回）；`read_data_file`/`list_data_files` 同走 `resolve_within`（`yuanai_core/pure/files.py` `_data_rel` 剥 data/ 前缀）。**新写/读工具禁止自带路径校验实现**（曾致本地能跑云端报「非法文件名」/NoneType pydantic 校验错）
- **联网搜索（2026-10-17 接入官方 API）**：`yuanai_core/pure/web_search.py` 三级兜底——DeepSeek 官方 Search（`POST /v1/tools/search`，结构化结果+权威评级+长摘要，免费过渡期至 11-01 后 5 元/千次成功计费）→ Bing 国内 → DDG 兜底；`_search_deepseek` 复用 DEEPSEEK_API_KEY 鉴权。**来源网站列表（2026-11-19 用户「搜索的网站显示在下面，借鉴成熟产品」）**：`SourcesBlock`（chat/SourcesBlock.tsx）从 search_web 工具结果解析 title/url 渲染回答下方（序号+标题新标签+域名小字，豆包/Perplexity 形态）；工具描述引导模型文内 [N] 角标引用——引用处标号、来源列表见回答下方，界面不再重复罗列链接。**2026-12-11 用户反馈三改**：①句尾 [N] 渲染为**上标**（豆包/ChatGPT 同款）——前端 MarkdownContent citeTransform（`[N]`→`cite:N` 内链，`a` 组件拦截转 `<sup>`，仅消息含 search_web 工具调用时启用防 arr[1] 误转）+ 分享页 share.py 同门槛同口径（core 规则改写 link_open/link_close 配对）；②朗读静默跳过 [N]——toSpeechText（整段）与 useStreamingRead stripFeed（流式，尾部疑似拆开的 `[`/`[1` 扣 carry 等下一段）双路径；③来源列表**默认折叠成一行**（「来源 · N 个网站」+ 箭头，点击展开全部）
- **审批分层 gate（V1-2，2026-11-05）**：`yuanai_core/pure/tool_gate.py` 分级 L0 只读直执行 / L1 可逆写直执行 / L2 不可逆需确认（审批卡）/ L3 高危拦截仅人工；**未登记默认 L3（fail-closed）——新工具必须登记**（test_tool_gate 有守门员）。云端直连链路（/stream 回退 + claude-stream 回退）`stream_agent_events(gate_fn, gate_wait)` 接线：DeepSeek 路径 L2 发 approval 事件（source=cloud，复用 ApprovalCard，120s 超时默认 deny）→ 决议经新 POST /stream body.decision 早分支配对（`api/v1/chat/approvals.py` 进程内 Future 注册表，不烧配额不审核）；LangGraph 路径无法交互 → L2/L3 fail-closed 拒绝；本地 Agent 不传 gate 参数零影响；拦截/拒绝审计落 `data/logs/tool_gate.log`

### 耗时工具约定（2026-10-22 用户拍板：耗时任务异步化）

- **retrieve_knowledge 双路径**：部署 Agent 无云端 Milvus——曾直连本机 Milvus 连接重试挂死对话 120s，改经 `POST /api/v1/agent/knowledge/search` HTTP（agent 凭据，user_id 由设备绑定推导+冗余校验）由云端执行；云端进程/本地联调直连本机 Milvus。桥接公共模块 `yuanai_core/tools/_agent_remote.py`（`is_remote_agent`/`agent_http`，user_memory/plan_tools/knowledge_tool 三处共用，不再各自复制）
- **Milvus 快速失败**：`rag._get_db` 连接失败进 60s 冷却期快速返回 None（不再每轮工具调用重试连接）；`_safe_milvus` 改模块级守护线程池（曾每次新建 `with ThreadPoolExecutor`——超时后 with 退出仍等挂死线程收尾，15s 保护形同虚设）
- **异步原则**：新工具先问「最坏卡多久」——网络类一律 fail-fast 超时（现有工具 timeout 8–30s 全覆盖）；>30s 长任务走后台队列（plan_executor 轮询 + CAS 认领 + 事件回传；脚本 registry 10s 心跳 + 停止联动），绝不阻塞工具调用循环
- **已知限制**：`retrieve_planet_knowledge` 部署 Agent 仍直连本机 DB/Milvus（MySQL 拒连快速报错，未走 HTTP，挂账）

### 本地 Claude Code 委派工具

`agent/tools/claude_delegate.py` — 统筹 Agent 的 `delegate_to_claude_agent` 工具：以 `claude -p --output-format stream-json` 子进程在**本机仓库**执行代码/终端/Git 任务，30s `progress` 心跳防 SSE 300s 超时，输出截断 8000 字符。

安全边界（重要，2026-09-23 加固后）：
- **三层防线**（不依赖 hook 是否真的在无头模式生效）：
  1. `.claude/settings.json` 已注册 PreToolUse/PostToolUse 钩子（**绝对路径** `$CLAUDE_PROJECT_DIR/scripts/hooks/claude_guard.py`，且 guard 内部 `CLAUDE_CODE_BRIDGE != 1` 时 exit 0 → 对交互会话 no-op，不会锁死）
  2. **fail-closed 门禁**：`bridge_policy.guard_ready()` —— hook 脚本/settings.json 缺失或未注册时，claude_bridge 与 claude_delegate **拒绝 spawn 子进程**
  3. **进程级白名单收敛**：`build_allowed_tools()` 默认不含裸 Bash，只留 `Bash(git status/diff/log、pytest、py_compile:*)` 前缀白名单；`CLAUDE_BRIDGE_ENABLE_BASH=0` 纯只读、`CLAUDE_BRIDGE_BASH_UNRESTRICTED=1` 逃生舱
- 提示词硬约束（黑名单命令清单）+ 审计日志 `data/logs/claude_audit.log` + cwd 锁仓库根 + `--max-budget-usd 10`
- `agent/bridge_policy.py` 命令分类（allow/deny/review）与 `scripts/hooks/claude_guard.py` 保留，供后续 SDK 桥接（can_use_tool 审批流）复用
- **T36 桥接交互面完备化（2026-12-04，方案 plans/bridge-interaction-2026-12.md，用户立项「web/手机发挥本地全部能力」）**——web/手机 = 本地终端完整操控面：①**斜杠命令**（headless 不解析，桥接层展开）——prompt 以 `/` 开头查项目+用户级 `.claude/commands/*.md`（frontmatter+`$ARGUMENTS`/`$1..$9` 替换），未知命令 error_event 人话清单；输入框 `/` 前缀弹提示浮层（SlashCommandMenu，内置 /help /clear + 本机命令经新 WS 通道：云端 `list_commands`→本机 `command_list` 事件→`query_agent_commands` 60s 缓存→`GET /agent/commands` 端点→前端 60s 缓存，路径不出网只发 name/description）②**任务登记**——桥接解析 TodoWrite tool_use → `todo_event`（每次携带完整清单）→ 前端 TodoListCard（状态图标/计数/正在执行/50 条滚动，事件零后端改造穿透中继链）③**询问用户**——SDK 审批流（`claude_loop.run_sdk_loop` 自建 anthropic loop，review 级命令 → approval 事件 → 手机审批卡 → decision 回传，超时默认 deny fail-closed；auto 模式=有凭证+合规端点即启用，无凭证降级 CLI 无审批）+ 【提问】标记约定（桥接系统提示，headless 兜底提问 → `question_event` → 前端 QuestionCard，回复经 resume 续聊继续原任务）。协议与组件按 dsh 可复用形状设计（dsh 桥接本体随 T31）。**live 审批验证（2026-12-04 真 Agent+真 DeepSeek 双轮通过）**：同意→git commit 落地、拒绝→审计「用户拒绝」命令未执行；期间修复决议类型错配真 bug——`_wait_decision_future` 把 Future 的 bool 决议透传给只认字符串 "approve"/"deny" 的 SDK loop，同意也被误判「超时 deny」（集成层从无测试，live 验证才暴露；源头映射修复 + 回归测试 2 项锁死）。E2E 15 绿 1 skip。**T37 桥接三项（2026-12-04）**：①**CC 窗口工作目录显示+调整（C1）**——bridge stream 开头恒 yield cwd_event（cwd+is_git+branch）→ SSE 直通 → 前端 cwd 条（桌面=Cursor 式细条：路径+git 徽章+行内编辑 Enter/Esc；手机=身份卡图标+悬浮提示+Modal 弹层）；调整走 POST /agent/cwd → WS set_cwd → set_project_dir（validate_target 家目录白名单，系统目录拒绝）→ cc_config.json 持久化 → cwd_response 回传；`_require_bound_agent` 401/403 守卫。②**git 自建库约定（C2）**——桥接系统提示追加「写代码前检查是否 git 仓库，不是则 git init 自建（无需审批，commit 仍需审批）」+ `git init` 入 `_DEFAULT_BASH_ALLOW` 显式化。③**小元简洁硬性风格 + 项目说明书注入（C3）**——orchestrator/cloud_fallback 两卡加「先给结论再展开、要点式」硬性风格；docs/agents/project-overview.md（≤800 字项目概况）云端三注入点挂载（/stream 主提示静态段 + 两处回退提示），用户问「能干什么/项目是什么」直接可答；T22 白名单 + llms.txt 同步智能体面

### 工具分配（Token 优化）

| Agent | 工具数 | 加载方式 |
|-------|:------:|---------|
| 统筹 | 8-42 | 意图分类器 → 按类别动态加载（`agent/intent_classifier.py`） |
| 数据分析 | 7 builtin | 脚本派发模式（`skills/analysis/skill.yaml`） |
| 数据采集 | 8 builtin | 脚本派发模式（`skills/collection/skill.yaml`） |
| 自动化（2026-12 用户面下线，工具保留于本机 MCP） | 20 | 意图分类器 → 按组动态加载（`agent/tools/__init__.py`：browser 16 + cookie 2 + monitor 2） |

### 意图分类器（零成本）

`yuanai_core/pure/intent_router.py`（单一事实源，`agent/intent_classifier.py` 为兼容薄层）——关键词匹配 + LLM 降级，直接命令（如 "200+300"）跳过 LLM 直接执行工具，节省 30-55% token。

**云端第一跳意图路由（2026-12，T30 P2-10）**：意图分类上云——云端用同一共享规则先行判定（规则覆盖实测 99%+ 免模型调用，dev 90 天 305 样本 99.0% / 365 天 2588 样本 99.5%），仅长低置信消息才豆包 lite 兜底（1.2s 超时）；决策随 WS `chat_request.intent_decision` 下发（`{v, rules_version, intent, confidence, source: rule|llm, fallback}`）。能力协商：新 exe WS hello 声明 `features: ["cloud_intent_v1"]` 云端才生成/下发——旧 exe 零感知零成本。本地消费矩阵：direct 命令永远本地最优先 → 决策合法跳过本地分类与兜底 → 云端兜底失败（fallback=failed）长低置信本地补一次兜底 → fallback=disabled 不偷偷兜底 → 决策缺失/畸形完整本地 legacy。开关：`INTENT_ROUTER_ENABLED`（总熔断）/`INTENT_ROUTER_LLM`（兜底开关）。

## Skill 系统（融合后：脚本工具直调）

Agent 能力通过 `skills/` 目录下的 YAML 配置定义：脚本类 skill（analysis/collection）由 `agent/scripts/tools.py` 为每个脚本自动生成 `script_*` StructuredTool 挂统筹（function calling 直调）；automation 保持 react 子 Agent（T42 2026-12-05 起用户面下线：网页不再委派，能力保留于本机 MCP run_automation，将来以终端智能体工具形态回归）。

```
skills/
├── __init__.py              SkillRegistry 注册中心
├── analysis/skill.yaml      数据分析（模型、脚本目录、兜底提示词）
├── collection/skill.yaml    数据采集（模型、脚本目录、兜底提示词）
└── automation/skill.yaml    自动化（模型、工具列表；唯一 react 子 Agent）
```

每个 `skill.yaml` 包含：名称、描述、模型、运行模式（script_dispatch / react）、脚本目录、兜底系统提示词（计划步骤未绑定脚本时 bind_tools 现场选用）。

**加新能力无需改代码**：新建 `skills/xxx/skill.yaml` + 可选脚本 → 重启 Agent → 自动注册。Orchestrator 遍历 `skill_registry.get_all()` 动态生成 `delegate_to_xxx_agent` 工具，capabilities 从 `skill_registry.names` 自动生成。

## 数据分析大屏

分析能力为「脚本工具直调」模式：ScriptRegistry 为 `agent/datanalysis/scripts/` 的每个脚本自动生成 `script_*` 工具（schema 自动生成），统筹 LLM function calling 一次调用选定脚本与参数，经 subprocess 执行（校验咽喉 registry.run）。

**脚本输出协议：**
- `__script_name__` / `__script_tags__` / `__script_params__` — 脚本元数据，ScriptRegistry 自动发现
- `__IMAGES__:path` — 图片输出（脚本 stdout），Registry 转为 base64 嵌入聊天
- `__RESULT__:{json}` — 结构化结果（用于大屏展示），Registry 检测后缓存到文件，通过 `__DASHBOARD__:path` 回传
- `__PROGRESS__:{json}` — 脚本进度（可选，`{"current","total","message"}`）；registry 同时有 10s 时间心跳（存量脚本零改动也有进度）
- 协调器检测 `__DASHBOARD__` → 缓存 Redis（TTL 1h）**并落库 analysis_history** → yield dashboard_event

**A 看板缓存（2026-10-16，脚本运行一次即保存完整看板，未更新直接展示不重跑）：**
- registry 执行前算 `cache_key = md5(脚本源文件 + 规范化参数 + **数据集文件指纹(mtime+size)**)`（`_dashboard_cache_key` / `_dataset_fingerprint`：dataset_id 查库取 file_path；上传覆盖同名文件 → 旧看板自动失效），`data/analysis/dashboards/{key}.html` 命中 → 直接输出 `__DASHBOARD__:{key}` 不启动子进程；未命中执行成功后组装**完整看板 HTML**（__RESULT__ 拍平 KPI 卡前 12 + 各 __HTML__ 图表全文去 plotly CDN script 内联 + plotly.min.js 从本地包 package_data 内联**单文件自包含离线可看**）写缓存
- `__DASHBOARD__` 两态：32hex = 看板缓存 key（orchestrator finditer 区分 → dashboard_event 带 `dashboard_html` 字段）；文件路径 = 原 __RESULT__ JSON（Redis + 历史落库）
- 展示：`GET /api/v1/data/dashboard-html/{key}`（32hex 白名单 + sandbox CSP；全局缓存无 .owner——分析产物非个人数据；middleware `_extract_token` 白名单已加该路径）→ 前端 dashboard 事件有 dashboard_html 时「打开面板」指向轻量页 `/chat/agent/board/:key`（DashboardBoardPage，useSecuredUrl + sandbox iframe）；否则原通用大屏
- **分析历史（2026-10-18 B1-10）**：AnalysisDashboard 页内嵌历史分析列表（消费 `GET /analysis/history`，点击回溯查看历次结果，附「回到最新」）；`/history` 与 `/dashboard/{sid}` 已做会话归属校验（verify_session_owner）；修复 B0 遗留 bug——add_analysis_history 传 script_name 但模型缺列（TypeError 被吞、历史持久化一直失败），迁移 0017 补列
- **停止联动（2026-10-18 B1-11）**：聊天「停止生成」→ SSE 中断 → 云端 `_bridge_sse` CancelledError → `send_stop_to_agent` WS `stop_request` 事件 → 本地 Agent `on_stop_request` → `Orchestrator.cancel_request` → `registry.cancel_running(request_id)` 杀脚本子进程（按 request_id 登记隔离，计划执行器不受影响；脚本返回 `__ERROR__:已停止生成`）
- 已知限制：本地形态成立；跨机/云端挂账（.dockerignore 排除 agent/、无 html 上行通道）；RFM 大屏端点未接（云端无 registry 组装函数）
- 测试：test/test_script_dashboard_cache.py 11 项（hash 命中不重跑/参数与脚本变更重跑/数据集指纹/停止联动杀进程/组装断言/端点白名单）

**大屏页面：**
- `/agent/rfm` — RFM 3D 散点大屏（直连 API，不需要 Agent）
- `/agent/dashboard/:sessionId` — **通用分析大屏**：任意 __RESULT__ JSON → KPI 卡/表格/段落/嵌套分组（已知键位中文适配，`frontend/src/pages/AnalysisDashboard.tsx` 的 KEY_LABELS）；plotly 图表走 iframe
- 聊天中「打开面板」按钮由 **dashboard SSE 事件**触发挂载（数据就绪才出现，非 tool_start 预挂）
- Redis 过期后 `GET /analysis/dashboard/{sid}` 从 analysis_history 恢复（带 recovered/created_at），数据不再 1 小时蒸发

**分析 API：**
- `POST /api/v1/analysis/rfm` — RFM 分析（支持 dataset_id 或默认示例文件）
- `GET /api/v1/analysis/dashboard/{session_id}` — 大屏数据（Redis → analysis_history 降级）
- `GET /api/v1/analysis/history?session_id=` — 大屏历史列表
- `GET /api/v1/analysis/rfm-chart/{filename}` — Plotly 3D 图表 HTML（公开路径，iframe 嵌入）
- iframe 鉴权：`/api/v1/data/script-html`、`/api/v1/data/analysis-html` 支持 `?token=`（middleware `_extract_token`）
- **iframe 安全（2026-09-25 S1.2 加固）**：iframe 资源用 5 秒 sse token（`GET /auth/sse-token`，单次使用）替代 7 天 JWT 拼 URL（`helpers.tsx useSecuredUrl`）；前端 5 处 iframe 全部 `sandbox="allow-scripts"`；后端三个 HTML 端点（planet origin / analysis-html / script-html）响应 `CSP: sandbox allow-scripts; frame-ancestors 'self'` + nosniff；script-html 增加 html_id 白名单（12 位 hex）+ `.owner` 归属校验（registry 生成时写入 current_user_id）；middleware 冻结检查改读 request.state.user_id（sse 分支原静默失效）

**医学 API（`api/v1/medical/router.py`，JWT 保护）：**
- `GET /api/v1/medical/species` — 物种→MeSH 导航列表
- `GET /api/v1/medical/search?q=&max=` — PubMed 文献检索（esearch+efetch，NCBI 失败返回 502）
- `POST /api/v1/medical/feasibility` — 药物可行性评估（LLM，verdict 高/中/低 + 理由 + 置信度）

**内置工具（Agent 可直接调用）：**
- `list_datasets` / `preview_dataset` / `analyze_dataset` — 数据集管理
- `transform_dataset` / `describe_column` / `correlate_columns` — 数据转换与分析

## 元素周期表（2026-12-06，T43 知识线第一站，方案 plans/periodic-table-2026-12.md）

知识线总纲（T45：元素 → 化学 → 生化 → 细胞 → 生态）的起点，对话 + 可视化双形态：

- **C1 数据层**：`api/v1/elements_data.json`（118 元素，IUPAC/NIST 公开数据，来源 Bowserinator Periodic-Table-JSON MIT，`scripts/build_elements_data.py` 生成）；`GET /api/v1/elements` 登录后一次下发全表（前端内存缓存）；加载器单点 `yuanai_core/pure/elements.py`（`load_elements`/`find_element`：符号/英文名不区分大小写 → 中文名精确 → 子串）
- **C2 页面**：`/chat/agent/elements`（AppLayout 路由 + ChatPage resolvePanel 浮窗双形态，首页入口卡）——SVG 周期表（118 格，镧锕系下沉两行）+ 8 种着色（10 类语义色 / 7 种热力图蓝→红色相插值，无数据灰格）+ 桌面侧栏详情 / 移动端底部 sheet（isMobile 分流）+ 同族电离能 / 同周期电负性趋势曲线
- **C3 对话联动**：
  - `get_element_data` 工具（`yuanai_core/tools/element_tools.py`，TOOL_CATEGORY=general，gate L0 只读直执行；空参=118 元素紧凑索引，命中=修剪后详情，异常人话兜底）——统筹查 IUPAC 数据作答，统筹气泡挂「打开面板」直达元素（tool_start pageLink `?element=`）
  - 元素芯片：回答中 `[锂](element:Li)` 渲染为可点击芯片（MarkdownContent `element:` scheme，SPA 跳周期表详情）
  - 深链：`?element=符号/中文名` 自动选中元素；详情「问一问小元」→ `/chat?ask=...` 预填输入框（ChatPage 初始化消费，不自动发送）
  - 内置数据集：启动幂等 seed（`ensure_builtin_dataset`）把 118 行扁平 CSV 落 datasets 表（`source='builtin'`、`user_id=NULL` 全员可见、删除保护）——分析管线（`script_descriptive_stats` 等）直接可查
- 测试：test_elements_api 3 项 + test_element_tools 11 项（加载/查找/工具/守门 gate L0/内置数据集幂等可见与删除保护）

## 生态模拟（2026-12-06，T44 知识线终点「模拟即数据」，方案 plans/ecosystem-simulation-2026-12.md）

对话式科学实验双形态——对话里问结论（免费小规模预览），模拟页跑完整实验（计费受控端点）+ 结果落库进分析管线：

- **C1 引擎**（`yuanai_core/pure/ecosim.py`，纯 numpy/scipy/stdlib，禁 config/db/langchain）：L1 Lotka-Volterra 方程（solve_ivp + 守恒量自检 H=δx−γlnx+βy−αlny 相对波动 conservation_error）；L2 狼羊草空间 ABM（NetLogo Wolf-Sheep-Predation 经典移植：离散草地 + 再生计时器、繁殖无阈值概率触发父母子能量平分、初始能量 U[0,2×获能)、torus 8 邻域、代谢 -1/步）；护栏：SPEC 白名单 fail-closed（未知/超范围人话 SimError）、MAX_STEPS 500/MAX_GRID 40/POP_CAP 5 万、每步 time.monotonic 超时（默认 10s）、RandomState 确定性、帧采样 ≤60 强制含末帧；**默认参数经 seed 1-8 扫描定版**（wolves0=20 + wolf_gain=30 达 8/8 共存零灭绝，默认 seed=1 呈经典捕食-被捕食周期振荡），灭绝是合法结果（summary.extinctions 呈现）
- **C2 端点**：`POST /api/v1/simulation/run`（401 鉴权 → 模型校验 → **先参数校验后计费**（参数错不扣费）→ check_script_access 独立免费额度池 `sim_free`（订阅/免费/付费三档，Redis 异常放行）→ 402 人话「免费模拟次数已用完且余额不足，请充值后再试」→ 引擎运行；SimError→400，其他→500）
- **C3 对话 + 页面**：
  - `run_ecosim` 工具（TOOL_CATEGORY=general，gate L0）——对话预览强制 ≤200 步 / 时序降采样 ≤60 点 / 不回帧 / 超时 8s（工具无 uid 不走计费，靠上限兜底）；返回 JSON 结论卡（ToolCallCard EcoSummary 专用渲染：终值/峰值/灭绝 + 模拟页引导，替代原始 JSON）；统筹气泡挂「打开面板」直达模拟页
  - 模拟页 `/chat/agent/eco`（AppLayout 路由 + resolvePanel 浮窗双形态，首页入口卡）：参数面板（模型 Select + 白名单参数镜像 + seed，深链 `?model=/?seed=/?参数` 预填）→ 结果区（SVG 字符网格动画回放播放/暂停/进度条 + 种群时序折线图草右轴 + LV 相图散点 + 结论卡 chips 含灭绝红标/守恒量误差）+ **存为数据集**（series→CSV→前端上传单点 uploadDataset 落 datasets 表，接 script_timeseries 分析闭环）+ 「问一问小元」带结果摘要深链 `/chat?ask=`
- 测试：test_ecosim 20 项（引擎行为/相移滞后/帧采样/护栏/端点计费 402）；前端 Playwright 24 项 DOM 断言（双模型跑通/动画切换/落库/深链预填/人话报错）

## 账号切换（2026-12-08，T48 用户立项「加个可切换账号的功能」，方案 plans/account-switching-2026-12.md）

本机多账号免密切换，业界基准=Google/淘宝式双入口，后端零改动（纯客户端会话快照）：

- **顶栏切换器**（AccountSwitcher，顶栏头像/昵称点开下拉）：当前账号行（点击进用户页，原「头像=用户页入口」语义保留）→ 其他已存账号行（点击即切，**免密**——首次密码登录后信任本机，与本机 token 存储同信任级，密码门不增安全只增摩擦）→「添加账号」→「退出登录」（退出=**从本机移除该账号**，Google/Discord 同款，再登录需密码）
- **登录页账号选择器**（Google 登录页式）：已存账号列表置顶点选即切 +「使用其他账号」分割线 → 原登录表单；`/login?add=1` 添加账号模式（已登录不重定向，登录成功后激活新账号、旧账号留在列表仍可切回）
- **存储**（api/index.ts）：localStorage `savedAccounts`（`{username, user, token, lastUsed}`，**上限 5** 超出按最后使用淘汰，只存账号标识+会话令牌**绝不存密码**）；登录勾「记住我」写入、不勾=仅本会话不进列表
- **切换语义**：token/currentUser 快照替换 + 整页刷新（SSE/会话/上下文全重置，状态零残留）；401 自动登出同样从列表移除（token 已失效）
- 测试：E2E T18（添加账号→登录激活新账号→免密切回原账号→顶栏昵称随切换变化 + 切换器两账号俱在 + savedAccounts 落两行）

## 项目工作台 + CC 一步安装（2026-12-09，T56 用户立项，方案 plans/cc-workflow-workspace-2026-12.md）

业界口径定版：**项目 = 文件夹路径**（VS Code/Cursor/CC 共识），新建项目 = 统一工作台根目录下建一个文件夹并进入它，会话按项目归属，项目级 CLAUDE.md 自动加载（CC 原生能力）。云端 DB 项目注册表权威、本机幂等惰性补齐。

- **数据模型**（迁移 0044，inspect 幂等）：`projects` 表（name/user_id/description/status active|archived/creat_time + 同用户同名唯一索引）；`chat_session.project_id` 可空列。名称创建后不可改（机器文件夹名=项目名，改名需迁移文件夹——挂账）
- **云端端点** `/api/v1/agent/projects`（T55 起普通用户可用）：GET 列表（默认只出 active，最近项目在前）；POST 创建（名校验 400 → 云端建行 → 本机在线则 WS best-effort 建文件夹、离线/失败也成功，machine.ready=false + 人话「首次使用项目时自动创建文件夹」；同名=幂等返回已有 duplicate=true）；POST /{pid}/switch（登录+设备绑定守卫 → 404/归档 400/离线 503/失败 502）；PATCH /{pid}（简介/归档）
- **本机**（agent/cc_workspace.py）：`ensure_project(name)` 幂等就绪——mkdir + guard 三件套（钩子脚本+.claude/settings.json）+ 项目 CLAUDE.md 模板 + git init；项目名云边双守（yuanai_core/pure/project_name.py 共用口径：非法字符/保留设备名/≤64/不能以空格点结尾）；switch=set_project_dir 落盘（全局 cwd 跟随）
- **桥接按项目 cwd**（C4）：claude-stream 带 project_id → 云端按注册表解析 project_name → WS 下发 → 机器 `_cwd_for(req)`=ensure_project(name) 失败/无项目一律回落全局目录，绝不阻断对话；`_cwd_snapshot(req)` 每请求解析（CC 窗口切换项目后下一条消息即生效）；SessionStore 镜像 project_id/project_name；claude_loop 的 `_work_root()` 每调用解析（修 POLICY_ROOT 导入时快照不一致）
- **前端项目选择器**（ChatPage CC 窗口）：身份卡行「项目」chip（FolderIcon+当前项目名/全部项目）→ 下拉（切换/新建项目）；会话按项目过滤（无归属会话兼容显示）；新建项目弹窗 → 创建后自动切换 + cwd 条刷新
- **安装一步化**（C6）：一步安装口诀「点一下，装全部；只缺一个 DeepSeek key」——托盘「打开终端」智能路由（CC 就绪直开 / 环境不完整自动跳「Claude Code 环境」一键补全）；唯一不可省略=DeepSeek key 用户自持（官方集成指南链接）；无 key 自动落 yuan 终端。`docs/terminal-guide.md` 按普通用户路径重写；**云端检索式说明书**——claude-stream/stream 离线分支检测「安装/环境/配置类提问」自动注入说明书「一步安装」段（锚点截段 + mtime 缓存，改文档即生效）
- 测试：test_projects_api 18 项（端点守卫/CRUD/幂等/降级人话）+ test_cc_workspace 17 项 + test_cc_bridge_cwd 6 项；C4 端到端已验证（云端解析→WS→机器 ensure→spawn cwd 全链，首帧 cwd=项目文件夹且 is_git:true）
- 挂账：本地 CC 会话回传（~/.claude/projects jsonl→云端）、项目级上下文检索索引、多设备路径漂移治理、项目改名（文件夹迁移）
