# 用户工作台文件浏览器（2026-11-22 立项，用户：「web 的 CC 中看到自己工作台的全部智能体文件，作为知识星球的延伸」）

**状态**：🔍 设计完成，待用户拍板开工（排在 T25 ①+② 续工之后）。
**定位**：知识星球的延伸——星球=内容知识（笔记/导图），工作台=工程现场（本机 CC 的工作文件/记忆/产物）。网页 CC 窗口里看自己电脑对应工作台的全部智能体文件。

## 入口（三层，复用现有形态）

- 主入口：CC 执行窗口顶部「工作台」按钮 → 独立面板（复用面板浮窗三形态：桌面浮窗 / 移动全屏 / 独立路由 `/chat/agent/workspace`）
- 面板形态：仿知识星球页（左三栏导航 + 右内容区）
- 聊天检索：AI 可引用工作台文件（气泡附「工作台」标签——形态复用「知识星球」检索标签）

## 工作目录显示与切换（用户补充 2026-11-22，web↔本地同步）

- **顶部工作目录条**（面板常驻）：当前 CC 工作目录绝对路径 + 来源标注（默认源码根 / 自定义）；每次打开面板拉取最新（本机侧改动实时可见）
- **切换两种方式**：① 「选择文件夹」按钮 → 本机弹出原生目录选择器（复用设置面板 vault 目录选择的既有通道：网页按钮 → WS → 托盘跑 PowerShell 选择器）② 手动输入路径（校验：存在、拒绝盘符根/用户主目录——与 set_project_dir 同口径）
- **web↔本地同步**：切换即 `set_project_dir` 写 `cc_config.json`——`resolve_project_dir()` 每次动态解析，**桥接 spawn cwd / 终端 /claude / 托盘下一轮任务立即用新目录，无需重启**；反向同理：本机终端 `cc_workspace --set` 改的目录，网页面板打开即显示最新。单一事实源=数据根 cc_config.json，两端读写同一份
- 三区内容（记忆文件/代码监控/成品）跟随当前工作目录定位

## 三部分

### ① 智能体记忆文件（本机 Agent 的「大脑」）

- 文件：`agent_config.json`（能力开关）、`vault_sync_state.json`（vault 同步状态）、`terminal_sessions.json`、`claude_sessions.json`、`cc_config.json`（CC 工作目录配置）等 data/ 根与子目录的「智能体状态文件」
- 呈现：只读浏览 + 每文件人话说明（这是什么/干什么用）；**敏感字段脱敏**（agent_secret/token 打码后展示，与后台 apikeys 脱敏同款）

### ② 代码监控（本机版）

- 问题（用户指出）：后台「代码监控」监控的是**云端部署目录**（服务器 /app），部署后对用户无意义
- 本机版：Agent 对 **CC_PROJECT_DIR（用户电脑上的工作仓库）** 做 git 轮询——提交趋势/文件类型分布/最近活动日志
- 呈现：搬后台 MonitorTab 的图表形态（趋势图/分布/活动列表）到用户面板；无 git 目录时人话引导

### ③ 成品文件（本机 /data）

- 内容：`data/analysis/dashboards/`（分析看板 HTML）、`data/downloads/`（下载物）、截图、`data/logs/`（日志）等
- 呈现：后台「文件管理」的浏览形态（列表/预览/下载）；**预览**文本与小文件（≤200KB），大文件提示路径让用户电脑上直接开（不搞大文件回传）

## 实现架构

- 文件在本机 → 云端读不到 → **WS 通道**：网页 → 云端 `/api/v1/agent/workspace/*` 端点（JWT + 设备绑定，与 cc-activity 同链）→ WS 转发本机 Agent → 新增 `agent/workspace.py` 处理器 → 回传
- 端点：
  - `GET /agent/workspace/info`（当前工作目录 + 来源 + Agent 在线态）
  - `POST /agent/workspace/dir`（切换工作目录：写 cc_config.json 热生效；`pick=true` 时触发本机原生选择器）
  - `GET /agent/workspace/tree`（三区目录树）
  - `GET /agent/workspace/file?path=`（读文件，类型/大小白名单）
  - `GET /agent/workspace/git/activity`（本机 git 监控数据）
  - `GET /agent/workspace/download?path=`（小文件下载 ≤10MB）
- WS 协议：新消息类型 `workspace_request/response`（request_id 配对 + 超时兜底；Agent 离线人话提示）
- 安全：路径白名单（CC_PROJECT_DIR + frozen_data_root）+ realpath 防穿越 + 敏感文件过滤 + 预览 200KB/下载 10MB 上限 + 只读
- 前端：`WorkspacePanel`（三 tab：智能体文件/代码监控/成品文件）——复用 PlanetPage 侧栏形态 + MonitorTab 图表 + 文件列表形态

## 后台内容搬离/复用决策（用户补充 2026-11-22「直接搬离，注意不要重复」）

核查结论（两份内容性质不同，决策不同）：

**② 代码监控 = 直接搬离**。后台 MonitorTab 数据源是云端部署目录 git 轮询
（`api/v1/monitor/watcher.py`），部署后对用户无意义（用户实测确认）——
**整体搬离**：展示组件（趋势图/文件分布/活动列表，MonitorTab 528 行）抽
共享组件迁入用户工作台面板，数据源换本机 Agent git 轮询（Agent 侧 watcher）；
后台「代码监控」菜单与 /monitor/snapshot、/monitor/status、/monitor/report
端点退役。**例外保留**：`diagrams.py` 的 ER 图/架构图（README 嵌入 + 开发
用，非监控本体，不重复）。

**③ 成品文件 = 形态共享、数据源各留**（不搬离）。后台 FilesTab 是管理员
对**服务器** data 的读写管理（含上传/建目录/改名写操作，运维用途）；用户
工作台看的是**本机** data——两处数据不同，不是同一份内容的重复。做法：
文件列表/预览展示形态抽共享组件（admin FilesTab 与用户面板共用渲染层），
数据源各自（后台=服务器写管理保留，用户=本机只读浏览），零重复实现。

## 验收

- 真机：网页 CC 窗口开工作台面板 → 三区可见本机真实文件；敏感字段已脱敏；路径穿越请求被拒
- 测试：端点鉴权/绑定、Agent handler 路径白名单、WS 超时、前端面板渲染
- 单会话完成；排期在 T25 ①+②（已拍板续工）之后

## 关联

- 知识星球：`docs/knowledge-planet-vision-2026-11.md`（本功能=愿景「执行产物回流/文件为王」的落地一步）
- 后台监控/文件管理：`docs/backend-conventions.md`（搬展示形态，数据源换本机）
