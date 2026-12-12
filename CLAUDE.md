# 小元AI — 云边协同多智能体平台

前后端分离的多智能体协作平台，以对话为统一入口，集成数据分析、数据采集、浏览器自动化。Web 运行在云服务器（火山引擎），本地 Agent 负责实际任务执行。统筹 Agent（Orchestrator）自动识别意图并委派专业子 Agent 处理。

**大方向定版（2026-11-15 用户拍板「先完善愿景和大方向，不要偏」，方案 `plans/local-agent-vision-2026-11.md`）**：
- **网站/移动端 = 主对话入口**——操控（发指令/建计划/审批/委派）+ 监控（执行观测/计划进度/CC 活动/产物回看）本地智能体
- **本地以终端形式运行——直接用 Claude Code 终端**（有模型凭证的用户；凭证用户自持——CC 安装直接链接 DeepSeek 官方集成指南，Anthropic 2026-09 条款禁平台代付），经「小元AI 本地 MCP」具备：本地其他智能体的**发现与调用**（分析脚本/采集/自动化/计划/记忆/知识星球）+ **跨系统运行**（shell/浏览器/文件/计划执行器/托盘 Agent 一个入口调度）
- yuan = **无凭证用户的本地终端**（平台云端为模型层，可访问云端会话）——不是「网站桌面客户端」；CC 桥接（网站→本机 CC 执行通道）不变；桌宠/托盘维持

**架构三原则（2026-12-12 用户立规「功能服务于架构，架构服务于最终愿景。多智能体不做角色分工只做触及不到的分工，比如云端和本地，其他角色分工只做设定上的切换比如娱乐和工作」）**：
- **功能服务于架构，架构服务于最终愿景**——一切决策从愿景出发往下落，功能不得反过来绑架架构
- **多智能体只做「触及不到的分工」**——唯一的智能体分工=云端↔本地（物理不可达、能力各有所长）；**不再新增角色型智能体**
- **其余分工一律做设定切换，不做角色**——娱乐↔工作等场景差异=同一智能体的人格/模式设定切换，不造第二个角色

```
网站 / 移动端（主对话入口：操控 + 监控）
        │ SSE / WebSocket
        ▼
云端统筹 Orchestrator（意图路由 + function calling + 委派）
        │ 委派
        ▼
本地（终端形态 = Claude Code 终端 + 小元AI 本地 MCP）
   ├─ CC 终端：对话/代码/终端/Git 原生 + 本地智能体发现与调用（MCP）+ 跨系统执行
   ├─ 托盘 Agent：后台执行体（云端连接=T61 作业队列 HTTP 长轮询 + WS 兼容并存、计划执行器、自动化、脚本）
   └─ yuan 终端：无凭证用户的本地终端（平台云端为模型层，保留维护）
```

## 本地 MCP（T13 大方向核心）

`agent/mcp_server.py`——小元AI 本地 MCP 服务器（mcp SDK 2.x stdio）：CC 终端发现+调用本地智能体。发现=`list_local_agents`；调用=`script_*`（10 个，签名与参数校验从 ScriptRegistry 动态生成）+ `run_automation`/计划三件套（create/execute/status）/记忆两件套（get/remember）`/retrieve_planet_knowledge`/`cloud_chat`（与网站同一主对话）+ `project_docs`/`project_todo`（T22 站点智能体面直读）。云端依赖工具经 `_check_identity` 前置检查；cloud_chat 审批默认拒绝（fail-closed）。注册：`claude mcp add xiaoyuan -- venv\Scripts\python.exe -m agent.mcp_server`。

## 网站双面接口（T22）

智能体爬虫阅读面：站点根 `/llms.txt` → `/api/v1/agents/{name}.md` markdown 直链（白名单查表防路径穿越：readme/claude/terminal-guide/acceptance/project-overview 公开；todo=开发待办需凭据）。**单事实源纪律**：规范/教训/待办的唯一事实源仍是仓库文件——智能体端点只是「读同一份文件的另一个渲染面」，改仓库即改智能体面，不复制不漂移。

## 开发待办看板

全局待办/状态/优先级索引见 **`plans/todo-2026-11.md`**。口径：看板只做状态索引，细节以各 `plans/*.md` 方案文件为事实源；批次落地时同步改「看板状态列 + 方案文件状态段」两处。新增立项先写方案文件，再到看板挂一行。

## 启动方式

```bash
# 云端 API（端口 8000）
python -m api.main

# React 前端（端口 5173）
cd frontend && npm run dev

# 本地 Agent 日常启动（自动读 data/agent_identity.json）
python -m agent.main        # 或 --tray 托盘模式；exe 双击自动引导安装

# 一键启动（Windows 双击 start_agent.bat）
# 发布版 exe：python scripts/build_agent.py <版本号>（产物 dist/versions/，自动注入 AGENT_VERSION + sha256）
```

## 不可妥协纪律（细节与完整教训 → docs/lessons.md）

1. **迁移必须幂等**（Alembic）：create_table 前 inspect 守卫、add_column 前查 get_columns——任何中间态重启都能自愈，防「alembic 失败→create_all→upgrade 撞表→容器崩溃循环」
2. **下载一律国内镜像**（pip 清华/阿里云、npm npmmirror、torch 阿里云 pytorch-wheels、docker 三源容错）——配置前先 curl 验证镜像可达且包真实存在；新增依赖后重新 freeze 并 diff 漂移
3. **工具输出全链路截断上限**：凡新工具先问「最坏输出多大」，回传/落库/塞回模型三处都截断（曾致消息消失事故）
4. **同一条消息不要走两条通道进模型**：「history + prompt」双字段协议发送侧剥末条、接收侧兜底再剥
5. **exe 冻结模式 `__file__` 是崩雷**：一切秘密/配置/数据写入走 `utils/data_path` 的 `frozen_data_root()`（%LOCALAPPDATA%\XiaoYuanAI\）
6. **LLM 可见时间只用 `beijing_now()`**（yuanai_core/pure/beijing_time.py）——云服务器时区是 UTC，`datetime.now()` 差 8 小时
7. **UI 规范**（docs/ui-conventions.md）：图标=内联 SVG（零图标库，禁用 emoji 字符画）；颜色一律 CSS 变量禁硬编码；界面文字最小化（图标+悬浮提示）；图片/SVG 放大复用 ZoomableImage/SvgZoomViewer 禁自写；SVG 直渲前必须 sanitizeSvg
8. **前端上传单点**：multipart 走 `uploadFile`/`uploadFileWithProgress`（api/index.ts），禁止手写 FormData；新子页面必须 App.tsx 路由 + ChatPage resolvePanel 双形态注册
9. **失败兜底必须让失败可感知**：api 层吞错=兜底死代码；状态替换必须校验并发期间尾部同一性
10. **余额/欠费口径单点**：`db.get_user_balance`（事务内 `_money_in_session`）；Agent→云端 HTTP 统一 `yuanai_core/pure/agent_remote.py` 单点
11. **提交前**：本地全量测试过 + 前端 tsc/build 过（部署前另跑 scripts/predeploy_check.py）；每次 commit 同步更新 `plans/current-session.md` 交接单（SessionStart 钩子自动注入）
12. **push/部署由用户执行**——AI 不提醒不代做；交付按普通用户路径写（点哪里/出现什么），命令行形态标「开发者」
13. **做功能先调研成熟方案**（2026-12-08 用户立规「以后做功能不要让我再说了」）：动手前先查业界基准产品怎么做的（入口/交互/边界/安全共识），结论+拍板点写进方案文件对照表，按业界推荐直接执行，不等用户提醒
14. **每周全面审查**（2026-12-09 用户立规「每周进行依次全面审查排查重复、bug跟合规情况」；2026-12-12 定档**每周六**执行）：每周六按 `docs/audit-weekly.md` 六类清单排查——重复代码 / bug（全量 pytest+E2E+tsc/build 三绿 + 挂账扫尾 + lessons 回查）/ 合规（单事实源漂移·权限口径·安全基线·依赖漂移）/ UI 自检 / 测试覆盖盲区 / 文档一致性；结果登记执行记录表
15. **该做的功能自主做，不等用户指出问题**（2026-12-11 用户立规「有写功能你觉得是应该做的就自主做，不要等我指出问题来再做，就比如这次聊天框内容的问题」）：交付功能时主动补全关联体验（草稿防丢/切页不断流/失败可感知），发现缺陷按「用户迟早会撞见」标准自主修
16. **新功能先查现存代码复用，不重复造轮子**（2026-12-11 用户立规「添加新功能是要先看看现存代码有没有可以复用的，轮子可以改成各种各样的但不要重复造轮子」）：写任何新组件/工具/端点前先 grep 现有实现（组件/hook/渲染口径/落库协议），能复用先复用再改造；通用功能多窗口共用同一套代码，特有功能只出现在特定窗口（T64 对齐审计口径）
17. **管理员长令牌传递约定**（2026-12-11 用户立规「去桌面找令牌文件 token.txt，用完清空内容」）：需要管理员长令牌（如 build_agent --upload）时去用户桌面 `token.txt` 读取；**用完立即清空文件内容**，令牌不复制进仓库/文档/记忆，只驻进程内存用完即弃
18. **多智能体不做角色分工**（2026-12-12 用户立规，详见「大方向定版·架构三原则」）：新能力一律并入现有智能体做人格/模式切换（娱乐↔工作），不新增角色型智能体；多智能体只保留触及不到的分工（云端↔本地）

## 细节文档指针（T24 拆分，改功能同步改对应文档）

| 文档 | 内容 |
|------|------|
| `docs/architecture.md` | 智能体架构、执行体分配、目录结构 |
| `docs/features.md` | 对话界面（群聊/多窗口/滚动/用量/长按/PWA）、娱乐模式、消息 id、多端同步、安装器、知识星球、记忆、计划闭环、桌宠、终端、语音、工具系统、分析大屏——各功能演进历史 |
| `docs/backend-conventions.md` | 后台管理 22 页、模型淘汰、WebSocket 桥接、权限、安全须知、成本护栏、迁移、CI/CD、下载源纪律 |
| `docs/ui-conventions.md` | UI 规范、自检清单、配色变量表 |
| `docs/lessons.md` | 全部开发经验教训 |
| `docs/agents/*.md` | 智能体身份卡（改文档即改智能体认知） |
| `docs/compliance-audit-2026-10.md` | 合规审计（C1-C11） |
| `plans/audit-fix-2026-11.md` | T23 项目全面扫描修复（P0/P1 已落地，P2 收尾） |
| `plans/current-session.md` | 会话交接单（每次 commit 更新三行：当前任务/最近改动/下一步） |
| `docs/acceptance/` | 部署验收规范分版本清单（2026-11-28 用户立规：每批交付给管理员的验收清单，通过才部署；T63 拆按批次文件 + README 流程规范，后台「验收规范」页状态徽章动态算） |
| `docs/audit-weekly.md` | 每周全面审查清单与执行记录（重复/bug/合规/UI/覆盖/文档六类，2026-12-09 立规，每周六执行） |
| `docs/workflow.md` | 项目交付工作流全链（立项→开发→三道测试关卡→管理员拍板放量→交付，2026-12-11 定版） |

## 会话总结惯例

每次对话结束时，用表格总结本次修改的内容和对应的 commit，方便回顾。

示例格式：
```markdown
| 提交 | 内容 |
|------|------|
| `abc1234` | 修复了什么 + 改了什么 |
| `def5678` | 新增了什么功能 |
```
