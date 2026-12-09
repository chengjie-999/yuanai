# T56 CC 安装使用工作流 + 项目工作台（2026-12-09 用户立项）

**状态：🔍 调研+方案完成（2026-12-09 白天），18:00 起按推荐项全面执行（用户拍板「老规矩六点后开始全面执行」「根据业界标准来完善设计」）**

## 用户立项原话

「现在cc的整个安装和使用工作流是怎么样的。普通用户的安装步骤能让用户一步完成的就不要用户走两步，用户想要安装步骤小元可以完整的将说明书呈现。工作流一个新项目匹配一个工作台，智能体根据工作台获取完整项目信息。新建项目就是在统一工作台下建立一个文件夹然后进入文件夹也就是在新项目工作台中工作，根据项目来新建和匹配对话。同样的根据业界标准来进行完善设计吧」

## 一、现状盘点（代码实证 2026-12-09）

| 项 | 现状 | 缺口 |
|----|------|------|
| CC 安装 | 说明书教「按 DeepSeek 官方指南装 + 手工 `claude mcp add`」两步（`docs/terminal-guide.md:21-40`）；但代码里 `agent/cc_env.py` 已有**五层一键补全**（Node/Git/CC/MCP/key，幂等）+ 托盘「Claude Code 环境」菜单项（T35，2026-12-03）——文档落后于代码 | 一键安装没暴露成主路径；CC 需用户自备 DeepSeek key（凭证自持不可代办，这是唯一省不掉的步骤） |
| 说明书呈现 | project-overview 只注入云端主对话 system prompt（「模型可答」级）；在线 CC 桥接不注入；MCP `project_docs` 白名单无 project-overview；terminal-guide 与代码脱节 | 用户问安装步骤时无「完整呈现说明书」机制 |
| 项目-工作台 | 无「项目」数据模型；工作台（T26）绑定**唯一全局工作目录**（`agent/cc_workspace.py` 单值）；`ChatSession` 无 project 字段；`set_project_dir` 要求目录事先存在、不会 mkdir，且**自定义目录不初始化安全钩子**（guard 三件套 fail-closed，新建文件夹切过去会拒绝启动 CC） | 一个项目一个工作台、新建项目=建文件夹、按项目匹配对话——三者全缺 |
| 本地 CC 对话 | 桥接只覆盖网站发起的会话（云端落库完整）；本机终端直接开的 CC 会话存在 `~/.claude/projects/<目录哈希>/<会话>.jsonl`，**云端无感知**（2026-12-09 用户问「云端cc可以获取本地对话吗」引出的现状缺口） | 本地会话回传无机制 |

## 二、业界基准对照（2026-12-09 调研，出处见文末）

| 诉求 | 业界成熟做法 | 本项目拍板 |
|------|-------------|-----------|
| 项目=工作台 | **项目=文件夹路径**（VS Code/Cursor：workspace=打开的文件夹，无「新建项目向导」；CC：项目边界=启动目录，cd 即切上下文） | 同款：项目=「统一工作台根目录下的一个文件夹」，进入文件夹=在新项目工作台工作 |
| 新建项目 | 业界 IDE 不做向导——Open Folder/cd 即项目；脚手架交给生态生成器；GitHub Copilot 桌面 app 默认 **New worktree**（隔离分支+文件） | **本机 WS 执行 mkdir + 初始化**：guard 三件套（安全钩子 fail-closed 是既有硬约束）+ 项目级 CLAUDE.md 模板（AI 按项目填充）+ git init |
| 会话-项目匹配 | 会话归属单位=workspace/folder（Cursor 按 workspace 哈希存对话、JetBrains 按项目隔离 All Chats、CC `/resume` 默认当前项目会话、Ctrl+A 才跨项目）；「新项目→新会话」普遍默认 | **ChatSession.project_id + CC 窗口按项目过滤会话**；切换项目=切换对话集合 + 本机 cwd 切到该项目目录 |
| 上下文注入 | 三层：①项目根指令文件自动加载（CC 的 CLAUDE.md 按目录树加载——每个项目文件夹放自己的 CLAUDE.md 即原生生效）②检索索引（@Codebase）③显式引用。Windsurf/Copilot app 均有 workspace 级 memory | **项目级 CLAUDE.md**（CC 原生自动加载，零自研）+ 云端项目表存项目简介（AI 生成/维护，注入对话）——「智能体根据工作台获取完整项目信息」=项目 CLAUDE.md + 项目简介两层 |
| 最近项目 | VS Code Open Recent / JetBrains recentProjects.xml——桌面软件标配 | CC 窗口**项目选择器**（当前项目 + 下拉最近/全部项目 + 新建项目） |
| 一步安装 | Ollama 基准：下载→双击→静默完成（按用户安装/自动 PATH/后台服务，零配置）；VS Code 便携版=解压即用 | 托盘「Claude Code 环境」一键补全为主路径（代码已有，文档对齐）；**唯一不可省略**：DeepSeek key 用户自持（平台不代付，CLAUDE.md 大方向硬约束） |
| 说明书呈现 | 无统一业界标准；本项目智能体面已有 T22 markdown 直链 + MCP project_docs 单事实源 | 检索式注入：对话含安装关键词时完整呈现 terminal-guide 安装段（零常驻成本、完整呈现）；terminal-guide 重写对齐代码现状 |

## 三、拍板点（按业界推荐直接执行，用户已授权「根据业界标准完善设计」）

- **D1 项目注册表** = **云端 DB 权威**（Project 表，迁移 0044）：网站/手机多端可见、按用户隔离；本机只存「统一工作台根目录」（cc_config.json 的 projects_root），组合成绝对路径——多设备同项目名一致
- **D2 新建项目初始化** = **mkdir + guard 三件套 + 项目 CLAUDE.md 模板 + git init 全做**：guard 是既有 fail-closed 硬约束（不初始化=切过去拒绝启动 CC）；git init 对齐 Copilot app 默认（CC 项目几乎必用 git）；项目 CLAUDE.md 模板含「项目名/创建时间/待 AI 按项目填充」占位
- **D3 会话-项目绑定** = **CC 窗口按项目过滤 + 切换项目切 cwd**：会话列表默认只显示当前项目（「全部」可看跨项目）；桥接 spawn CC 时 cwd=项目路径（会话级目录替换全局单值——核心改动）
- **D4 本地 CC 会话回传** = **本批挂账**（读 ~/.claude/projects jsonl 同步云端）：用户问过「云端能获取本地对话吗」——现状答：网站发起的能、本机直接开的不行；回传是完整「按项目匹配对话」的收口件，但范围大，另立批次
- **D5 安装一步化** = **托盘「Claude Code 环境」一键为主路径 + 说明书对齐 + 云端检索式完整呈现**：网页端不动（CC 环境安装=本机操作，网页触发需 WS 通道且安装要弹交互，托盘面板按钮最稳——业界同款：桌面环境类工具都在桌面端装）

## 四、实施计划（18:00 开工）

- **✅ C1 数据模型**：迁移 0044（`projects` 表：id/name/user_id/description/status/creat_time + `chat_session.project_id` 可空列，inspect 幂等）；`db/session.py` Project 模型 + 项目 CRUD 方法（按 user 列表/创建唯一校验/软归档）
- **✅ C2 云端端点**（`api/v1/agent/projects.py`）：GET 列表 / POST 创建（触发本机 WS 建文件夹+初始化）/ POST 切换（校验+记录当前项目）/ PATCH 更新（简介）；登录 + 设备绑定守卫（本地执行类同 cwd 端点口径）
- **✅ C3 本机**（`agent/cc_workspace.py` 改造 + ws_client 消息）：projects_root 概念（解析优先级同 project_dir）；`ensure_project(name)` = mkdir + guard 三件套复制/生成 + 项目 CLAUDE.md 模板 + git init（幂等，重复建同一名返回已有）；WS 消息 `create_project/switch_project` 与响应
- **✅ C4 桥接按项目 cwd**（`agent/claude_bridge.py` + `claude_loop.py`）：会话↔项目映射（SESSIONS_FILE 扩展或独立 projects 映射）；spawn CC 时 cwd=项目绝对路径（fallback 全局目录）；云端 /claude-stream 带 project_id → 本机解析目录
- **✅ C5 前端**（ChatPage CC 窗口 + WorkspacePanel）：项目选择器（当前项目 chip + 下拉：最近/全部 + 新建项目入口）；新建项目弹层（名称输入→云端创建→本机初始化→自动切换+提示）；CC 会话列表按 project_id 过滤（默认当前项目）；空态引导「新建项目」
- **✅ C6 安装一步化 + 说明书**：terminal-guide.md 重写（托盘一键为主路径 + 一步安装口诀「点一下，装全部；只缺一个 DeepSeek key」）；云端 /stream 检索式注入（请求含「安装/环境/Claude Code」等关键词时注入 terminal-guide 安装段，完整呈现）；桥接在线路径同款注入
- **✅ C7 测试+文档**：test_projects_api（端点守卫/CRUD/唯一性）+ test_cc_workspace（ensure_project 幂等/guard/模板）+ 桥接 cwd 解析单测；全量回归 + tsc/build；文档五件套（features/lessons/backend-conventions/方案状态/看板/交接单）+ 验收清单

**挂账**：D4 本地 CC 会话回传（读 jsonl 同步云端，另立批次）；项目级上下文检索索引（@Codebase 式，重，另立批次）；多设备同项目路径漂移治理（云端只存相对名，绝对路径本机自组合——首版接受）

## 五、业界调研出处

- VS Code Workspaces：https://code.visualstudio.com/docs/editing/workspaces/workspaces ；Multi-root：https://code.visualstudio.com/docs/editing/workspaces/multi-root-workspaces
- Claude Code Memory（CLAUDE.md 按目录树加载/四层作用域）：https://code.claude.com/docs/en/memory ；Sessions（~/.claude/projects 按目录编码组织会话、/resume 默认当前项目）：https://code.claude.com/docs/en/sessions ；官方安装（native installer 一步命令、npm 已 legacy）：https://code.claude.com/docs/en/setup ；/init 项目初始化：https://support.claude.com/en/articles/14553240
- DeepSeek CC 集成（ANTHROPIC_BASE_URL 环境变量、key 自持）：https://api-docs.deepseek.com/zh-cn/guides/anthropic_api/
- Cursor Projects（项目=上下文与任务容器，workspace=代码文件夹）：https://cursor.com/cn/blog/projects-multiplayer
- GitHub Copilot App（session=隔离 agent 工作区，默认 New worktree）：https://github.blog/news-insights/product-news/github-copilot-app-the-agent-native-desktop-experience/
- JetBrains AI 会话按项目隔离：https://www.jetbrains.com.cn/en-us/help/ai-assistant/2026.1/chat-mode.html
- Copilot Chat 上下文三件套（#codebase/@workspace/#githubRepo）：https://code.visualstudio.com/docs/chat/copilot-chat-context
- Ollama Windows 一步安装（按用户/零配置）：https://github.com/ollama/ollama/blob/main/docs/windows.md
- AGENTS.md 跨工具开放标准（2026 普查 26.3% 仓库采用）：https://www.morphllm.com/agents-md-guide

## 六、状态

**✅ 已落地（2026-12-09 晚，C1-C7 单 commit）**：C1 迁移 0044（projects 表 + chat_session.project_id，inspect 幂等）；C2 /agent/projects 三端点（HTTP 冒烟全绿：401/400/幂等/离线人话/403/404/503/502/归档/用户隔离）；C3 本机 projects_root + ensure_project（幂等/guard 三件套/模板/git init，冒烟含 evil 名拒绝）；C4 桥接按项目 cwd（端到端真实验证：云端解析→WS→机器 ensure→spawn，首帧 cwd=项目文件夹 is_git:true）；C5 前端项目 chip/下拉/新建弹窗/会话过滤（tsc+build 绿）；C6 一步安装说明书重写 + 云端检索式注入（冒烟命中/未命中双向验证）；C7 测试 47 项新增（projects_api 18 + cc_workspace 17 + bridge_cwd 6 + install_guide 6）+ 全量回归 1578 绿 + E2E 20 绿 1 skip + 文档五件套 + 验收清单 K/L。**挂账**：本地 CC 会话回传（D4）/ 项目级检索索引 / 多设备路径漂移治理 / 项目改名（文件夹迁移）。
