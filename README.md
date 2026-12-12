# 小元AI — 云边协同 · 对话即执行

[![Python](https://img.shields.io/badge/Python-3.10-blue)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-18-61dafb)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-009688)](https://fastapi.tiangolo.com/)

前后端分离的个人智能体平台，以对话为统一入口：数据分析、数据采集、生命科学等能力以**脚本工具**形式挂统筹直调（一次函数调用出结果），浏览器自动化经本机 MCP 供 Claude Code 终端调用（T42 起），手机定计划、电脑执行。云服务器（火山引擎）运行 Web 服务，本地 Agent 负责实际任务执行。

**大方向（2026-11-15 定版）**：网站/移动端 = **唯一主对话入口**（操控 + 监控本地智能体）；本地以终端形式运行——**直接用 Claude Code 终端**（有模型凭证的用户，经「小元AI 本地 MCP」具备本地智能体发现与调用、跨系统运行）；yuan = 无凭证用户的本地终端（平台云端为模型层）。详见 [本地终端使用说明书](docs/terminal-guide.md)。

**手机 PWA（2026-11-18）**：安卓 Chrome/Edge 与桌面浏览器打开 → 点「安装到桌面」（设置页或对话页顶部横幅）→ 桌面图标全屏打开，App 级体验（零资质零商店）；iOS Safari 走分享 →「添加到主屏幕」。断网重开可见界面壳（对话数据需联网）。

---

## 快速开始

### 环境

- Python 3.10+
- Node.js 18+
- MySQL 8.0+
- Redis（可选，用于聊天缓存）

### 安装

```bash
pip install -r requirements.txt
cd frontend && npm install && cd ..
```

### 初始化数据库

```sql
CREATE DATABASE ai_agent DEFAULT CHARSET utf8mb4;
```

### 启动

**云后端 API（端口 8000）**：
```bash
python -m api.main
```

**React 前端（端口 5173）**：
```bash
cd frontend && npm run dev
```

**本地 Agent（命令行模式，开发调试用）**：
```bash
python -m agent.main --agent-id 1
```

**本地 Agent（系统托盘模式，发布用）**：
```bash
python -m agent.main --agent-id 1 --tray
```

**本地终端对话 CLI（2026-10-23，P1 产品愿景；2026-11-12 v3.0 全屏三区 / v3.1 云端对话通道 / v3.2 观测右栏）**：在 Windows 终端里直接对话本机 Claude Code（默认 `/claude`，anthropic SDK loop + 工具 + 审批 Y/N）；v3.0 起为全屏三区 TUI（备用屏幕缓冲，固定顶栏/输入不污染滚动回看）——顶部状态栏（本地 Agent 在线点/模式/工作目录/会话号/桌宠六态色点）+ 对话流块（思考折叠块「▸ 思考 (Xs) · N 次工具调用」/工具卡/回答 Markdown，**↑↓ 选择 · Enter 展开折叠 · PgUp/PgDn 滚动**）+ 底部输入 dock。v3.1 `/chat` = **云端对话通道**（终端=网站对话第三端，与网页/手机同一批会话，backend_event 显示「本机执行/云端执行」）。v3.2 右栏「执行观测」15s 轮询最近活动 + `/plan` 计划队列视图（进度条/步骤详情）。**连接与启动分离**：yuan 是纯对话客户端——云端连接/计划执行由独立的后台 Agent 进程承担（托盘 exe 或 `python -m agent.main`），终端在线点由观测轮询驱动。托盘「终端对话」优先开 Windows Terminal 标签页（未装 WT 回落新控制台）：
```bash
python -m agent.terminal                 # REPL 交互（自动续接上次会话）
echo "看看项目结构" | python -m agent.terminal   # 管道单轮
```

### 创建管理员

启动后用 admin 账号登录后台管理页 → 用户管理 → **创建用户**，设置角色为 admin。

---

## 智能体架构（2026-10-14 融合重构：脚本工具直调）

```
网站/移动端（主对话入口：操控 + 监控）→ SSE/WebSocket → 云端统筹 → 本地（终端形态）
                                                                        │
                                              ┌─────────────────────────┤
                                        CC 终端 + 小元AI MCP        托盘 Agent（后台执行体）
                                     （发现/调用本地智能体、       （WS 云端连接、计划执行器、
                                      跨系统执行）                 自动化、脚本执行）
                                              │
                                    统筹 Agent（意图路由 + function calling）
                                              ┌──────┼──────────┐
                                         脚本工具直调   浏览器自动化   Claude Code
                                        （分析/采集/医学）  （MCP 工具形态）
```

| 执行体 | 模型 | 形态 | 职责 |
|-------|------|------|------|
| 统筹 | doubao-seed-2-0-lite | 意图分类器 + function calling | 意图识别 → 直接调脚本工具（`script_*`） |
| 脚本工具 | （由统筹模型带 tools 调用） | ScriptRegistry 自动生成 schema | 9 个分析脚本 + 通用网页采集 + 医学工具（执行经 registry.run 统一校验） |
| 浏览器自动化（T42 2026-12-05 起） | 本机 MCP 直调 | Playwright 结构化感知工具（snapshot/ref 操作）+ 截图监控 | 供 CC 终端经 MCP `run_automation`/`script_*` 调用；网页端 @自动化 已下线 |
| Claude Code | 本机 | 桥接进程 | 代码编写、终端命令、Git 操作 |

**脚本工具 key 对照**：`script_descriptive_stats`=描述性统计分析、`script_correlation`=相关性分析、`script_regression`=回归分析、`script_categorical`=分类数据分析、`script_timeseries`=时间序列分析、`script_preprocess`=数据预处理、`script_rfm_cluster`=RFM客户分群、`script_churn_predict`=客户流失预测、`script_gene_expression`=基因表达分析、`script_generic_crawl`=通用网页采集（静态表 `agent/scripts/registry.py SCRIPT_KEYS`，未登记脚本 md5 兜底）。

### Skill 系统（配置驱动，可扩展）

能力定义统一在 `skills/` 目录下通过 YAML 配置（脚本目录 + 兜底提示词）：

```
skills/
├── __init__.py              SkillRegistry 注册中心（自动扫描子目录）
├── analysis/skill.yaml      数据分析：模型、脚本目录
├── collection/skill.yaml    数据采集：模型、脚本目录
└── automation/skill.yaml    自动化：模型、工具列表（react 子 Agent，T42 起网页端下线、经 MCP 供 CC 终端）
```

- `agent/scripts/tools.py` 按 skill 的 `script_dir` 为每个脚本生成 StructuredTool（schema 自动生成，执行走 `registry.run` 唯一校验咽喉）
- **加新能力**：新建 `skills/xxx/skill.yaml` + 可选脚本 → 重启 Agent → 自动注册（零代码改动）

### 对话界面

唯一业务入口，以群聊形式展示多 Agent 协作：

| 颜色 | 身份 |
|------|------|
| 蓝色 | 小元AI（统筹；脚本工具调用卡同挂此泡） |
| 橙色 | 自动化 Agent（T42 起仅历史会话气泡） |
| 棕色 | Claude Code（本机桥接） |

工具调用卡片按工具名显示中文标签（脚本 key/计划工具/医学工具，`ToolCallCard.tsx`）。

**@指定智能体（群聊式定向）**：输入区 @ 按钮（或直接输入 `@`）打开智能体选择面板——**统筹 / Claude Code**（分析、采集已并入统筹，不再单独指定；自动化 2026-12 下线）；选定后本条消息确定性分派：@Claude Code 走本机桥接分支，@分析/@采集 由统筹身份接管。发送后自动复位，下一条恢复统筹自行路由。

**消息信封（多智能体身份协议）**：每条消息带 sender/recipient/turn/type 信封元数据（编排代码填写，模型碰不到），**视图滤波**让每个 Agent 只看到自己该看的部分（别人的对话只给摘要）——身份不再靠模型自己写前缀，从根上杜绝复述/冒充/越界发言。展示层【xx】前缀仅用于渲染。

**置顶主对话（豆包式）**：每用户一条 `is_main` 置顶会话（侧栏图钉标识），`POST /api/v1/chat/main-session` 幂等取/建——「一个对话用到底」。**登录直接落主对话**（欢迎页已退场，推荐问题卡移到对话空状态，数据集上传并入输入区回形针）；主对话历史只保留最近 **60 条**，更早的对话由记忆机制折叠进长期记忆（system prompt 注入），避免上下文无限增长。

**长期记忆（data/.yuan/ 文件化，Claude Code 式）**：对话折叠出的用户事实存 `data/.yuan/{用户}/facts.jsonl` 单文件（每行一条 JSON；旧 .md 形态首次读取自动迁移；只接受云端 Agent 写入；本地 Agent 工具经 `/agent/memory` HTTP 读写，云端进程直连）；设置页「我的记忆」卡每行可删、全文可编辑，占位词（「无」等）自动拦截。**智能体可自行整理**（`organize_user_memory` 工具：合并去重/改写/补充/删除），删除硬护栏：只删本会话内新增、每天最多 3 条、审计日志留痕。**系统定期自动整理**（2026-10-25）：每次对话保存后节流触发（每用户每 24h 一次）——模型自动重写记忆清单，合并重复、清理过时、补充事实，单次删除上限 10 条 + 审计留痕。

**计划闭环（手机定计划、电脑执行）**：对话里说「帮我制定一个计划：先抓取 XX 数据，再做统计分析」→ 统筹 Agent 用 `create_plan` 工具拆成步骤存云端队列（草稿）→ 用户说「执行」→ 本地 Agent 自动拉取分步执行（采集/分析脚本 + 进度回传）→ `/chat/plan` 计划页看进度与结果（KPI 卡/表格，断点续跑、事件溯源执行记录）。步骤只声明意图与参数，本机执行时自动选脚本；删除/重跑失败步骤可在计划页操作。

**分析看板缓存**：脚本分析跑一次即自动保存**完整数据看板**（KPI 卡 + 交互图表 + plotly 内联，单文件离线可看），脚本与参数未变时再次提问**直接展示缓存看板不重跑**；脚本更新自动重新生成。聊天气泡「打开面板」按钮进入看板页。

当统筹委派子 Agent 时，消息中会出现 **打开面板 →** 按钮，点击在新标签页打开该 Agent 的**独立全屏操作页面**（`/chat/agent/analysis`、`/chat/agent/knowledge`），提供完整的数据分析、知识库检索功能。

**桌宠联动（2026-10-22）**：与开源桌宠 [dsh-pet-indesktop](https://github.com/MerZlin/dsh-pet-indesktop)（MIT）本地事件总线联动——小元 AI 干活时桌宠自动切换动作与气泡汇报（思考/干活/完成/报错）；一键配置 `python -m agent.pet_events --setup` 后在桌宠右键「Agent 联动」勾选「小元AI」。

**娱乐模式（双模式，2026-10-21）**：输入区工具行「工作 / 娱乐」一键切换（localStorage 持久化）。工作模式 = 现状（云+本地 Agent：数据分析/计划/采集）；娱乐模式 = **纯云端陪伴式智能体**——不走本地 Agent，人设活泼（陪聊/玩梗/吃瓜），资讯/时效话题**主动联网搜索最新内容**并附来源，结合用户长期记忆个性化对话；娱乐版开场话题、语音通话同步娱乐人设；@指定与本地能力入口在娱乐模式下隐藏。接口侧 `ChatRequest.chat_mode: "work" | "entertainment"`，entertainment 强制跳过本地 Agent 桥接。

### 前端路由

基于 React Router v6，支持独立页面链接和浏览器前进/后退：

| 路由 | 页面 | 权限 |
|------|------|------|
| `/` | 官网公开首页（免登录，聊天入口） | 公开 |
| `/about` | 关于我（个人简历，免登录） | 公开 |
| `/login` | 登录/注册 | 公开 |
| `/chat` | 对话主页 | 需登录 |
| `/chat/user` | 个人信息 | 需登录 |
| `/chat/agent` | Agent 状态 | 需登录 |
| `/chat/agent/analysis` | 数据分析全屏面板 | 需登录 |
| `/chat/agent/knowledge` | 知识库检索面板 | 需登录 |
| `/chat/agent/medical` | 医学与生命科学工作台 | 需登录 |
| `/chat/agent/records` | 采集记录 | 需登录 |
| `/chat/agent/elements` | 元素周期表（知识线起点，`?element=符号` 直达元素详情） | 需登录 |
| `/chat/agent/eco` | 生态模拟（知识线终点：狼羊草/LV 模拟 + 动画回放 + 数据集落库） | 需登录 |
| `/chat/planet` | 知识星球（星球→思维导图→线性笔记，导图 AI 文章化） | 需登录 |
| `/device` | 设备配对（T61：本地 Agent 显示 6 位码，此处输码绑定账号） | 需登录 |
| `/chat/admin/dashboard` | 仪表盘 | admin |
| `/chat/admin/users` | 用户管理 | admin |
| `/chat/admin/agents` | Agent 状态 | admin |
| `/chat/admin/sessions` | 会话记录 | admin |
| `/chat/admin/models` | 模型配置 | admin |
| `/chat/admin/*` | …其他 17 个管理 Tab（22 Tab 总表见下） | admin |

### 云边连接（T61 作业队列 + WebSocket 兼容并存）

- **作业队列（2026-12 起主通道）**：本地 Agent 轮询 `POST /api/v1/agent/jobs/poll`（45s 长轮询，每次轮询即存活证明）；云端委派落 `agent_jobs` 表（离线排队 10 分钟超时，进程重启不丢），本地认领执行、流式攒批回传（`jobs/stream`），结果经 `jobs/result` 回写。清扫器 10min 超时重排 3 次、7 天保留。
- **WebSocket 桥接（老客户端兼容保留）**：本地 Agent 主动连接云端 `wss://<server>/api/v1/agent/ws/agent/{agent_id}`；路由按在线状态分流（作业队列在线走作业 RPC，否则走 WS pending）。
- HTTP 对话请求 → 检查 Agent 在线 → 转发 → Agent 处理后回传 → SSE 推送前端；Agent 离线时自动回退到云端直接调用 LLM。
- **设备码配对**：本地 Agent 显示 6 位配对码 → 用户登录网站 `/device` 输码绑定（OAuth Device Flow 同款）；换绑=网站解绑后重新配对，安装码旧流程保留至老客户端兼容期结束。

---

## 功能模块

### 知识星球（`/chat/planet`，个人三级知识库）

星球（主题域）→ 思维导图 → 线性笔记：把万兴脑图导出的**整个文件夹拖入**，自动归星并择优解析（html 高保真 > md > xmind > mm > opml > emmx）；一键「AI 生成笔记」把导图树重写为连贯的线性文章（导图图片原样带入）；导图页直接渲染**原始文件**（万兴 HTML 自包含交互页）。聊天中 `retrieve_planet_knowledge` 只读检索个人知识，气泡挂「知识星球」标签可一键打开面板。星空主题视觉：银河=星球、恒星=导图、行星/卫星=笔记。

### 元素周期表（`/chat/agent/elements`，知识线起点）

知识线（元素 → 化学 → 生化 → 细胞 → 生态，T45 总纲）的第一站：118 元素 SVG 周期表，8 种着色模式（元素类别 + 电负性/原子半径/电离能/电子亲和能/熔点/沸点/密度热力图），点格子看详情（性质/电子构型/同族同周期趋势曲线/「问一问小元」带元素上下文直问）。对话联动：问「锂和钠哪个更活泼」时统筹用 `get_element_data` 工具查 IUPAC 数据作答，气泡挂「打开面板」直达该元素；回答里的 `[锂](element:Li)` 渲染为可点击元素芯片。数据同时落地为**内置数据集**「元素周期表（内置）」（118 行 CSV，全员可见、不可删除）——分析管线直接可查。

### 生态模拟（`/chat/agent/eco`，知识线终点）

「模拟即数据」对话式科学实验（T44）：两种模型——**狼羊草空间模拟**（NetLogo Wolf-Sheep-Predation 经典移植：离散草地 + 再生计时 + 无阈值繁殖，torus 边界）与 **Lotka-Volterra 捕食者-猎物方程**（含守恒量自检）。参数面板全白名单可调 + 随机种子复现（默认参数经 8 种子扫描定版，默认跑出经典捕食-被捕食周期振荡无灭绝），云端受控端点运行（独立免费额度池，超出按用量计费）。结果区：SVG 字符网格**动画回放**（播放/暂停/进度条）、种群时序折线图（草为右轴）、LV 相图（闭合环=周期振荡）、结论卡（终值/峰值/灭绝/守恒量误差）。**存为数据集**一键落库（CSV → datasets 表，分析管线直接可做时间序列分析）；「问一问小元」带结果摘要深链回对话。对话预览：问「草原生态狼多会怎样」时统筹用 `run_ecosim` 工具跑 ≤200 步免费小规模模拟给结论，气泡挂「打开面板」直达完整实验。

### 账号切换（T48，顶栏头像下拉 + 登录页选择器双入口）

本机多账号**免密切换**（业界基准=Google/淘宝式）：顶栏头像/昵称点开下拉——当前账号进用户页、其他已存账号**点击即切（免密，首次登录后信任本机）**、「添加账号」登录新账号（旧账号保留可随时切回）、「退出登录」=**从本机移除该账号**（再登录需密码）。登录页同步显示已存账号列表，点选直接进主界面（「使用其他账号」分割线下是登录表单）。本机只存账号标识+会话令牌（**绝不存密码**），上限 5 个；切换=登录状态快照替换+整页刷新，会话/上下文零残留。后端零改动。

### 云边连接 v2 与高并发预案（T61/T62，2026-12）

本地 Agent 与云端的连接重构为**HTTP 作业队列 + 设备码配对**（业界基准=GitHub Actions 自托管 runner + OAuth Device Flow）：队列=DB（`agent_jobs` 表）进程重启不丢、离线排队、长轮询天然穿透 NAT 且每次轮询即心跳；配对=本地显示 6 位码 → 网站 `/device` 输码绑定，换绑解绑即重配对（安装码旧流程保留至老客户端兼容期）。高并发转型路径按证据触发四阶段（预案文档 `plans/scalability-transition-2026-12.md`）：阶段 0 六项已落地（长连接无状态化/优雅停机 close 1001+客户端 jitter 退避/消息表冷归档 `scripts/archive_messages.py`/`/health` 大表与积压预警/LLM key 池接口预留）。

### 后台管理（仅 admin，嵌套路由 `/chat/admin/*`）

22 个 Tab，每个有独立 URL：

| Tab | 路由 | 内容 |
|-----|------|------|
| 仪表盘 | `/chat/admin/dashboard` | 用户数/会话数/消息数/在线Agent + 30天消息量图 |
| 验收规范 | `/chat/admin/acceptance` | 部署验收清单（按批次文件 + 状态徽章，T63） |
| 版本发布 | `/chat/admin/release` | Agent 发布包管理（上传/默认版本/自动更新源） |
| 用户管理 | `/chat/admin/users` | 创建/冻结/删除用户 + **重置密码**（忘记密码的账号管理员直接设新密码） |
| 用户对话 | `/chat/admin/user-chats` | 全站会话分类查看（反馈/普通/违规）+ 管理员回复 |
| 会话记录 | `/chat/admin/sessions` | 历史会话查询与查看 |
| 举报工单 | `/chat/admin/reports` | 用户举报的 AI 消息工单：状态筛选、内容预览、处理备注留档 |
| 用户分析 | `/chat/admin/user-analytics` | 用户维度分析 |
| 对话分析 | `/chat/admin/chat-analytics` | 对话维度分析 |
| 功能分析 | `/chat/admin/feature-analytics` | 功能使用分析 |
| 留存分析 | `/chat/admin/retention-analytics` | 用户留存分析 |
| 成本分析 | `/chat/admin/cost-analytics` | 成本与用量分析 |
| Agent 状态 | `/chat/admin/agents` | Agent 设备在线状态 + 实时活动记录 |
| Agent 管理 | `/chat/admin/agent-devices` | 设备管理（T61：绑定/解绑/在线状态） |
| 工具 | `/chat/admin/tools` | 已注册工具列表 |
| 数据集 | `/chat/admin/datasets` | 上传/查看/删除数据集 |
| 知识库 | `/chat/admin/knowledge` | 知识库文档管理 |
| 网站管理 | `/chat/admin/websites` | 添加/删除采集网站 |
| 文件管理 | `/chat/admin/files` | 服务器文件浏览 |
| 模型配置 | `/chat/admin/models` | 已配置模型列表 |
| 代码监控 | `/chat/admin/monitor` | Git 轮询 + 代码变更趋势图 + 文件类型分布 + 实时活动日志 + **架构图/ER 图实时生成** |
| 设置 | `/chat/admin/settings` | 系统设置 |

### 用户侧能力（2026-10-30）

- **注册开放**：登录页注册入口（默认开放，后台可关）；用户名唯一（并发兜底）、防冒充/违规词拦截、每 IP 每日 3 账号防刷、注册即自动登录
- **本地 Agent 下载**（本地 Agent 页，T55 起对全部登录用户开放）：下载卡默认版本优先 + 历史版本折叠 + 自服务安装码（生成即预绑定账号，安装后自动归属）；终端 `yuan --update` 下载默认版本（sha256 校验）
- **本地终端（2026-11-15）**：三种入口——CC 终端 + 小元AI 本地 MCP（`claude mcp add xiaoyuan`，发现+调用本地智能体）、yuan 终端（无凭证用户的本地终端，可访问云端会话）、托盘 Agent（后台执行体）。完整说明见 `docs/terminal-guide.md`
- **项目工作台 + 一步安装（2026-12-09，T56）**：项目=文件夹（新建项目=统一工作台根目录下建文件夹并进入，含安全钩子+项目 CLAUDE.md 模板+git init，云端 DB 注册表权威、本机幂等补齐）；CC 窗口「项目」chip 切换/新建，会话按项目过滤，CC 按项目目录工作；安装一步化=托盘「打开终端」智能路由（环境不完整自动跳「Claude Code 环境」一键补全），唯一不可省略=DeepSeek key 用户自持；问小元「怎么安装本地终端」可获取完整说明书
- **会话回收站**：删除会话=软删除可恢复（侧栏回收站入口）；普通对话 1 年未更新自动归档；回收站 1 年自动彻底清理（天数 .env 可配）
- **主对话降级**：主对话可一键转为普通对话（保留全部历史，自动新建空主对话）
- **财务**：欠费阈值（默认 20 元）与盈利系数均在后台「设置 → 系统参数」可改（热更新）；欠费超限自动限制使用并提示

### 合规与内容安全（2026-10-29，整改依据见 `docs/compliance-audit-2026-10.md`）

- **AI 生成标识**：AI 气泡常显「AI 生成」徽标；复制/导出内容自动附加显式标识；AI 消息落库 `aigc` 标记；气泡朗读前播提示音（《人工智能生成合成内容标识办法》）
- **内容安全闸（双向）**：输入侧关键词拦截拒绝请求 + 输出侧流结束审核——命中即审计留痕 + 自动工单 + 前端警告卡（人工复核队列）
- **投诉举报机制**：每条 AI 消息气泡「举报」按钮 → 工单落库（`ai_chat_reports`）→ 后台「举报工单」Tab 处理闭环；**账号冻结附原因 + 登录页申诉入口**（申诉同工单流转，3 个工作日内反馈）（《生成式AI服务管理暂行办法》第 15 条）
- **用户注销**：设置页自助注销 + 数据删除级联（PIPL 删除权闭环）
- **图片鉴权**：聊天/知识库图片改 `?token=` 鉴权，不再公开可读
- **服务端固定人设**：system prompt 以服务端为准（后台设定中心热更新），客户端提交值忽略；@Claude 桥接与 `/claude-stream` 同白名单
- **数据出境开关**：自定义模型 base_url 白名单（默认仅境内端点，fail-closed）、Anthropic SDK 端点校验（未指向境内网关不启用）、DDG/PubMed 境外检索默认关闭（env 开启并披露）
- **爬虫合规**：robots.txt 尊重 + 统一可识别 UA（XiaoYuanBot）+ 同域限流 + SSRF 逐跳校验 + 高风险预置自动化下线 + 示例数据改合成
- **协议与公示**：《用户协议》`/terms`《隐私政策》`/privacy`《服务规则》`/rules` 公开页（文本在 `docs/agreements/`，改文档即改页面）+ 登录强制勾选 + ICP 备案号页脚

### 工具系统

- 通用工具：`yuanai_core/tools/` 自动发现，**61 个**（21 模块，7 类别子集 53 个：general/crawl/data/file/memory/knowledge/stats）
- Agent 专用工具：`agent/tools/` 自动发现，**20 个**（浏览器 18 + 截图监控 2；题目审核 T42 已退役）
- **总计 81 个注册工具**，按 Agent 角色精准分配
- 工具类别标签 `TOOL_CATEGORY`：`load_tools_for("crawl", "data")` 按需加载
- 意图分类器：`yuanai_core/pure/intent_router.py`（单一事实源；`agent/intent_classifier.py` 为兼容薄层）——关键词匹配 + LLM 降级，自动按意图加载工具子集，节省 30-55% token
- **云端第一跳意图路由**（2026-12）：云端用同一共享规则预分类（实测 99%+ 免模型调用），决策随 WS `chat_request` 下发；新 exe 声明 `cloud_intent_v1` feature 后本地统筹直接消费（跳过本地分类），旧 exe 自动走本地分类零感知；`INTENT_ROUTER_ENABLED=0` 一键回退
- 直接命令（如 "200+300"）绕过 LLM 直接执行，**100% token 节省**（本地永远最优先）

---

## 权限系统

| 角色  | 聊天 | 后台管理 |
|-------|------|---------|
| admin | ✅   | ✅      |
| user  | ✅   | ❌      |

- JWT Token 存储在 localStorage，有效期 7 天
- 注册功能已关闭，仅 admin 可创建用户
- 用户可被冻结，冻结期间无法使用

### iframe 资源安全（2026-09-25 加固）

前端内嵌 iframe 加载的 HTML 资源（导图原文件 / plotly 图表 / 分析 HTML / RFM 大屏）统一：

- **5 秒 sse token**：`GET /api/v1/auth/sse-token` 签发（单次使用），iframe URL 不再携带 7 天 JWT——URL 泄露只损失 5 秒
- **双沙箱**：前端 iframe 全部 `sandbox="allow-scripts"`（不给 `allow-same-origin`）；后端三个 HTML 端点响应 `CSP: sandbox allow-scripts; frame-ancestors 'self'` + `nosniff`——用户上传的 html 即使内嵌恶意脚本也读不到本站存储
- **归属校验**：脚本生成的 HTML 缓存带 `.owner` 文件（registry 写入当前 user_id），`/data/script-html/{id}` 校验属主（admin 例外），html_id 限 12 位 hex 白名单
- 旧模式（`?token=长期JWT`）仍兼容；sse token 分支的冻结检查已修复（原静默失效）

### 公开路径

```
/                      健康检查
/health                健康检查
/api/v1/qimg/*         静态文件
/api/v1/chat/image/*   聊天图片（immutable 缓存，前端不拼 token，跨登录命中缓存）
/api/v1/auth/login     登录
/api/v1/auth/check     Token 验证
/api/v1/auth/register  注册（返回关闭提示）
```

### 智能体面（T22，2026-11-20 立项：给人看 + 给智能体看）

```
/llms.txt                    智能体索引（llmstxt.org 标准；待办只标注「需凭据」不公开内容）
/api/v1/agents/readme.md     项目说明（公开，markdown 直链，单事实源=仓库 README.md）
/api/v1/agents/claude.md     开发规范与经验教训（公开，单事实源=CLAUDE.md）
/api/v1/agents/terminal-guide.md  终端指南（公开）
/api/v1/agents/todo.md       开发待办看板（需凭据：admin JWT 或设备凭据绑定管理员）
```

---

## API 概览

### 鉴权
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/auth/register` | 注册（已关闭） |
| POST | `/api/v1/auth/login` | 登录 |
| POST | `/api/v1/auth/check` | 验证 Token |

### 聊天
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/chat/stream` | SSE 流式聊天 |
| POST | `/api/v1/chat/claude-stream` | Claude Code 桥接对话（admin/白名单；桥离线回退云端） |
| POST | `/api/v1/chat/session/new` | 创建会话（`agent_kind`：chat/claude/automation，多窗口打标） |
| GET | `/api/v1/chat/sessions` | 会话列表（`agent_kind=` 过滤，空=全部） |
| DELETE | `/api/v1/chat/session/{id}` | 删除会话 |
| POST | `/api/v1/chat/messages` | 获取消息 |
| POST | `/api/v1/chat/save` | 保存消息 |
| GET | `/api/v1/chat/image/{sid}/{file}` | 聊天图片 |

### 数据管理
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/data/upload` | 上传数据集 |
| GET | `/api/v1/data/datasets` | 数据集列表 |
| GET | `/api/v1/data/dataset/{id}` | 数据集详情 |
| GET | `/api/v1/data/analyze/{id}` | 分析数据集 |
| GET | `/api/v1/data/analysis-image/{id}/{name}` | 图表图片 |
| DELETE | `/api/v1/data/dataset/{id}` | 删除数据集 |

### 数据分析
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/analysis/rfm` | RFM 客户分群分析 |
| GET | `/api/v1/analysis/dashboard/{id}` | 分析仪表盘数据 |
| GET | `/api/v1/analysis/rfm-chart/{file}` | 3D 散点图 HTML |

### Agent WebSocket
| 方法 | 路径 | 说明 |
|------|------|------|
| WS | `/api/v1/agent/ws/agent/{id}` | Agent 注册/心跳/中继（老客户端兼容保留） |
| GET | `/api/v1/agent/status` | Agent 在线状态 |

### Agent 作业队列（T61）
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/agent/jobs/poll` | 长轮询取活（45s 挂起，一次轮询=一次存活证明，认领在服务端完成） |
| POST | `/api/v1/agent/jobs/{id}/stream` | 流式回传（events 批量分块上传，回 seq 期望值） |
| POST | `/api/v1/agent/jobs/{id}/result` | 作业结果回写（done/failed） |

### 设备配对（T61）
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/agent/pairing/init` | 本地发起配对（行复用轮换码） |
| POST | `/api/v1/agent/pairing/poll` | 配对五态轮询（pending/bound/expired/locked/invalid；码错 5 次作废） |
| POST | `/api/v1/agent/pairing/confirm` | 网站输码确认绑定（消费配对码） |
| POST | `/api/v1/agent/pairing/unbind` | 解绑设备（作废配对） |
| GET | `/api/v1/agent/pairing/devices` | 我的设备清单 |

### 代码监控
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/monitor/status` | 会话汇总（文件数/行数/速度） |
| GET | `/api/v1/monitor/changes` | 最近文件变更列表 |
| GET | `/api/v1/monitor/timeline` | 时间序列累积数据 |
| GET | `/api/v1/monitor/file-types` | 文件类型分布 |
| GET | `/api/v1/monitor/top-files` | 最常变更文件排行 |

### 后台管理
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/admin/users` | 用户列表 |
| POST | `/api/v1/admin/users/freeze` | 冻结/解冻 |
| POST | `/api/v1/admin/users/create` | 创建用户 |
| POST | `/api/v1/admin/agent-token` | 为本地 Agent 签发长生命周期 JWT（1-365 天，默认 180） |
| DELETE | `/api/v1/admin/users/{id}` | 删除用户 |
| GET | `/api/v1/admin/websites` | 网站列表 |
| POST | `/api/v1/admin/websites` | 添加网站 |
| DELETE | `/api/v1/admin/websites/{id}` | 删除网站 |

---

## 目录结构

```
api/                    FastAPI 后端
├── main.py             应用入口（CORS、路由注册）
└── v1/
    ├── chat/router.py      SSE 对话 + Agent WebSocket 桥接
    ├── agent/router.py     WebSocket Hub（Agent 注册/心跳/中继）
    ├── admin/router.py     后台管理 API
    ├── auth/               JWT 认证
    ├── data/               数据集管理
    ├── knowledge/           知识库
    ├── monitor/           代码进度实时监控
    └── ...

agent/                  本地 Agent 运行时
├── main.py              入口（--tray 托盘 / 默认命令行）
├── orchestrator.py      统筹 Agent（动态 delegate 工具，从 skills/ 自动发现）
├── ws_client.py         WebSocket 客户端（自动重连）
├── tray.py              系统托盘程序（pystray）
├── agents/              子 Agent
│   ├── analysis.py      数据分析子 Agent
│   ├── collection.py    数据采集子 Agent
│   └── automation.py    自动化子 Agent（T42 起经 MCP run_automation 供 CC 终端调用）
├── tools/               Agent 专用工具（20 个）
│   ├── browser_tools/   Playwright 浏览器自动化（T42：生命周期 + 结构化感知三件套）
│   └── monitor_tools.py 屏幕截图/显示器枚举（T41 屏幕监控卡同源）
└── audit/               AI 审核系统（T42 起无专用工具，仅执行体保留）

yuanai_core/            公共核心库（云边共用）
├── core/
│   ├── lc.py            LLM 工厂（DeepSeek / 豆包）
│   ├── chat.py          Agent 编排
│   └── schemas.py       消息协议（WebSocket / SSE）
├── pure/                纯函数（无框架依赖）
└── tools/               通用工具（19 个，自动发现）

spiderlx/               浏览器自动化引擎（T42 换芯 Playwright + 系统 Chrome；反检测/cookie/save 保留）
skills/                  Skill 配置中心（YAML 驱动，Agent 能力自动发现）

frontend/               React 18 + TypeScript + React Router 前端
├── src/
│   ├── App.tsx               路由主入口（BrowserRouter + AuthProvider；/ 公开首页，/chat/* 登录后应用）
│   ├── contexts/
│   │   └── AuthContext.tsx   认证上下文（token/user/login/logout）
│   ├── pages/
│   │   ├── AgentAnalysisPage.tsx    数据分析全屏页
│   │   ├── AgentAutomationPage.tsx  自动化全屏页（T42 入口下线，组件保留）
│   │   └── AgentKnowledgePage.tsx   知识库全屏页
│   └── components/
│       ├── ChatPage.tsx           对话界面（群聊式多 Agent 气泡）
│       ├── LandingPage.tsx        官网公开首页（免登录，聊天/后台/功能面板入口）
│       ├── LandingHeader.tsx      公开页共享 Header（导航/主题/登录态按钮）
│       ├── AboutPage.tsx          关于我（个人简历，免登录）
│       ├── AdminPage.tsx          后台管理（22 Tab，嵌套路由）
│       ├── LoginPage.tsx          登录页
│       ├── AgentStatus.tsx        顶部栏 Agent 在线指示灯
│       ├── ToolCallCard.tsx       工具调用卡片（含 Agent 身份标签）
│       └── MarkdownContent.tsx    富文本渲染（表格/代码/图片）

config/settings.py      模型 / JWT / 数据库配置
db/                     MySQL + Redis（云端）
data/                   数据目录（聊天图片、爬取文件等）
```

---

## 架构与数据关系（随代码自动更新）

两张图由 `api/v1/monitor/diagrams.py` 在**请求时从当前代码实时生成**（后台「代码监控」页内嵌展示），
`python scripts/gen_diagrams.py` 可落盘为下面的 SVG 文件供文档引用——模型/目录一改图即同步。

### 云边协同架构

![架构图](docs/diagrams/arch.svg)

### 数据库数据关系（ER，实时解析 db/session.py）

![数据关系图](docs/diagrams/er.svg)

---

## 技术栈

| 层 | 技术 |
|----|------|
| 后端 | Python, FastAPI, Uvicorn, LangChain, LangGraph, SQLAlchemy |
| 前端 | React 18, TypeScript, Vite, Recharts |
| 数据库 | MySQL 8.0, Redis, Milvus |
| 迁移 | Alembic（增量迁移，替代原始 ALTER TABLE） |
| 爬虫 | requests, BeautifulSoup, Playwright（系统 Chrome） |
| AI | DeepSeek API, 豆包 API |
| 鉴权 | python-jose (JWT), bcrypt |
| 限流 | Redis + 内存降级（`api/v1/ratelimit.py`） |
| 本地 Agent | WebSocket, pystray, PyInstaller |
| CI/CD | GitHub Actions（test + lint + build + Docker） |
| 部署 | Docker Compose（MySQL + Redis + Milvus + 后端 + Nginx 前端） |
| 配置 | `config/settings.py` 统一管理 |
| 业务层 | `yuanai_core/pure/` 纯 Python，无框架依赖 |

---

## 测试

```bash
# 无需数据库的单元测试
pytest test/test_ratelimit.py test/test_auth.py test/test_db.py -v

# 全部测试（需完整 API 环境）
pytest test/ -v
```

## Claude Code 桥接（云端 ↔ 本机 Claude Code）

**傻瓜流程（推荐）**：官网首页/后台「Agent 管理」下载 `yuanai-agent.exe` → 双击 → 弹窗粘贴安装码 → 完成（托盘常驻，托盘菜单可开关各 Agent）。

**项目工作台**：CC 窗口顶部「项目」chip 新建/切换项目（新建=本机建文件夹+初始化，会话按项目过滤）；claude-stream 带 project_id，本机按项目目录 spawn CC（无项目回落全局目录）。

**命令行流程**：

1. 后台「Agent 管理」签发安装码
2. 本机安装（需安装并登录 Claude Code CLI）：

```bash
python -m agent.main --install YUAN-XXXX-XXXX-XXXX   # 注册本机，保存 data/agent_identity.json
python -m agent.main                                  # 启动（统筹 + Claude 二合一进程）
```

3. 后台「Agent 管理」把该设备一对一绑定到用户账号
4. 前端聊天输入区切换到「⌘ Claude Code」模式后，消息直发本机 Claude Code（流式回复 + 工具卡片 + 会话续接）

安全边界：工具白名单 + `acceptEdits` + cwd 锁仓库 + 提示词黑名单 + 审计日志 `data/logs/claude_audit.log`。验证：`python -m agent.verify_claude_bridge`。

> 共享桥接模式（多用户共用一台本机）仍可用：云端设 `CLAUDE_BRIDGE_AGENT_ID` 指向专属设备，单独跑 `python -m agent.claude_bridge`。

## Docker 部署

```bash
cp .env.example .env            # 编辑生产环境变量
bash deploy/setup-docker.sh     # 仅首次：配置 Docker 镜像加速（国内拉取 node/nginx/mysql 必需）
docker-compose up -d --build    # 启动 MySQL + Redis + Milvus + 后端 + 前端(nginx:80)
```

> 首次部署必须跑一次 `bash deploy/setup-docker.sh`：国内服务器直连 docker.io 不稳定，脚本安装 `deploy/docker-daemon.json`（xuanyuan/1ms/daocloud 三源容错）并重启 Docker、测试拉取 node:18-alpine。后续更新部署只需 `git pull` + `docker compose up -d --build`。

Nginx 配置（`deploy/frontend-nginx.conf`，**自包含主配置**，COPY 到镜像内 `/etc/nginx/nginx.conf`）已包含：WebSocket 升级支持、SSL 443、安全响应头、分级限流、SPA 回退与 mime.types。`deploy/nginx.conf` 为历史片段式版本，勿再引用。

> 安全响应头收口在 `deploy/snippets/security-headers.conf`（CSP 先 Report-Only 观察）/`sandbox-headers.conf`（iframe 端点）。nginx 继承规则：location 内出现任何 `add_header` 会使父级头全部失效，静态资源 location 必须 include 补回。

> 后端镜像构建前需先用清华源预装 `Jinja2` / `typing_extensions`（版本与 requirements.txt 一致）：torch 依赖声明与 pytorch 索引 wheel 元数据大小写/连字符不一致，新版 pip 严格校验会丢弃 wheel 转 sdist 构建而失败（见 `deploy/Dockerfile.backend` 注释）。
