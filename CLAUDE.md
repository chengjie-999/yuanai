# 小元AI — 云边协同多智能体平台

## 项目概览

前后端分离的多智能体协作平台，以对话为统一入口，集成数据分析、数据采集、浏览器自动化。Web 运行在云服务器（火山引擎），本地 Agent 负责实际任务执行。统筹 Agent（Orchestrator）自动识别意图并委派专业子 Agent 处理。

**大方向定版（2026-11-15 用户拍板「先完善愿景和大方向，不要偏」，方案 `plans/local-agent-vision-2026-11.md`）**：
- **网站/移动端 = 主对话入口**——操控（发指令/建计划/审批/委派）+ 监控（执行观测/计划进度/CC 活动/产物回看）本地智能体
- **本地以终端形式运行——直接用 Claude Code 终端**（有模型凭证的用户；凭证用户自持——CC 安装直接链接 DeepSeek 官方集成指南，Anthropic 2026-09 条款禁平台代付），经「小元AI 本地 MCP」具备：本地其他智能体的**发现与调用**（分析脚本/采集/自动化/计划/记忆/知识星球）+ **跨系统运行**（shell/浏览器/文件/计划执行器/托盘 Agent 一个入口调度）
- yuan = **无凭证用户的本地终端**（平台云端为模型层，可访问云端会话）——不是「网站桌面客户端」（与主入口定位相悖，用户拍板修正）；CC 桥接（网站→本机 CC 执行通道）不变；桌宠/托盘维持

```
网站 / 移动端（主对话入口：操控 + 监控）
        │ SSE / WebSocket
        ▼
云端统筹 Orchestrator（意图路由 + function calling + 委派）
        │ 委派
        ▼
本地（终端形态 = Claude Code 终端 + 小元AI 本地 MCP）
   ├─ CC 终端：对话/代码/终端/Git 原生 + 本地智能体发现与调用（MCP）+ 跨系统执行
   ├─ 托盘 Agent：后台执行体（WS 云端连接、计划执行器、自动化、脚本）
   └─ yuan 终端：无凭证用户的本地终端（平台云端为模型层，保留维护）
```

## 本地 MCP（T13 大方向核心，2026-11-15 A1 落地，2026-11-18 A2 落地）

`agent/mcp_server.py`——小元AI 本地 MCP 服务器（mcp SDK 2.x stdio）：CC 终端发现+调用本地智能体。发现=`list_local_agents`（统筹/自动化/脚本清单/桌宠状态/平台能力清单）；调用=`script_*`（10 个工具，签名与参数校验从 ScriptRegistry 动态生成——与统筹 function calling 同一咽喉）+ **A2 调用面 8 工具**（`run_automation` 本机 react Agent / `create_plan`/`execute_plan`/`plan_status` 计划闭环 / `get_memory`/`remember` 长期记忆 / `retrieve_planet_knowledge` 知识星球 / `cloud_chat` 云端小元AI——与网站同一主对话）+ **T22 双面接口 2 工具**（`project_docs` 项目文档 / `project_todo` 开发待办——CC 一句话拉云端文档/待办，todo 需绑定管理员）。云端依赖工具经 `_check_identity` 前置检查（设备凭据），内部复用 Agent 工具同一双路径咽喉；无凭据给注册引导、离线能力不受影响；cloud_chat 审批默认拒绝（fail-closed）。跨系统=脚本子进程/看板产物/桌宠六态联动一个入口。注册：`claude mcp add xiaoyuan -- venv\Scripts\python.exe -m agent.mcp_server`（真机握手 ✔）。A3 挂账：注册分发（CC 安装指引链 DeepSeek 官方集成指南 + 一行注册）；冻结 exe --run-mcp 入口随打包批次。测试 test_mcp_server.py 15 项。

## 网站双面接口（T22，2026-11-20 用户立项：给人看 + 给智能体看，2026-11-21 落地）

智能体爬虫阅读面（llmstxt.org 标准，AI 爬虫事实标准）：站点根 **`/llms.txt`** 静态索引（frontend/public/，构建随前端部署）→ 链接指 **`/api/v1/agents/{name}.md`** markdown 直链端点（`api/v1/agent_docs.py`——FastAPI 读仓库文件，白名单查表防路径穿越：readme=README.md / claude=CLAUDE.md / terminal-guide=docs/terminal-guide.md 公开无鉴权；**todo=开发待办看板需凭据**：admin JWT 或设备凭据 X-Agent-Id/Secret 绑定管理员，二选一，403 附需什么凭据；白名单外一律 404 不泄露存在性）。middleware PUBLIC_PATHS 已放行 `/api/v1/agents`（端点自鉴权）。MCP 闭环=`project_docs(kind)`/`project_todo()` 两工具直读站点端点（见上节）。**单事实源纪律**：规范/教训/待办的唯一事实源仍是仓库文件——智能体端点只是「读同一份文件的另一个渲染面」，改仓库即改智能体面，不复制不漂移。挂账：todo 增量 diff（初期全量即可）。测试 test_agent_docs.py 8 项。

## 开发待办看板

全局待办/状态/优先级索引见 **`plans/todo-2026-11.md`**（2026-11-15 建立）。口径：看板只做状态索引，细节以各 `plans/*.md` 方案文件为事实源；批次落地时同步改「看板状态列 + 方案文件状态段」两处。新增立项先写方案文件，再到看板挂一行。

## 启动方式

```bash
# 云端 API（端口 8000）
python -m api.main

# React 前端（端口 5173）
cd frontend && npm run dev

# 本地 Agent 首次安装（机器注册，一次性；后台「Agent 管理」签发安装码）
python -m agent.main --install YUAN-XXXX-XXXX-XXXX --server-url ws://localhost:8000

# 本地 Agent 日常启动（自动读 data/agent_identity.json；旧模式 --agent-id 1 仍兼容）
python -m agent.main

# 本地 Agent（托盘模式，发布用；首次启动无身份时弹窗引导输入安装码）
# 安装包化（2026-10-16）：exe 双击自动引导安装（选目录/桌面快捷方式/旧数据迁移），
# 数据统一落 %LOCALAPPDATA%\XiaoYuanAI\data，不再散落 exe 所在目录（桌面）
python -m agent.main --tray

# 一键启动（Windows 双击 start_agent.bat）
# 发布版 exe：python scripts/build_agent.py <版本号>（产物 dist/versions/yuanai-agent-v<版本号>.exe，
#   与服务器版本库命名统一；自动注入 AGENT_VERSION + 算 sha256）→ 后台「Agent 管理 → 发布新版本」
#   填同版本号拖入上传（多版本保留，可设默认）；上传端点流式计算 sha256 进清单，
#   客户端自动更新强制 https + sha256 校验（缺 hash 拒更），发布顺序：先后端（含 hash）→ 再推新 exe）
```

## 智能体架构（2026-10-14 融合重构：脚本工具直调，对齐业界）

```
用户 → Web 对话界面 → SSE → FastAPI → WebSocket → 本地 Agent
                                                        │
                                              统筹 Agent（意图路由 + function calling）
                                              ┌──────┼──────────┐
                                         脚本工具直调   自动化 Agent   Claude Code
                                        （分析/采集/医学）
```

**执行体分配：**

| 执行体 | 模型 | 职责 |
|-------|------|------|
| 统筹 | doubao-seed-2-0-lite | 意图识别 → 直接调脚本工具（`script_*`，一次调用出结果） |
| 脚本工具 | 由统筹模型带 tools 调用 | 9 个分析脚本 + 通用网页采集 + 医学工具（registry 自动生成 schema，执行经 registry.run 统一校验咽喉） |
| 自动化 | doubao-seed-2-0-pro | 唯一独立子 Agent（react 多步自主）：浏览器控制、题目审核、截图监控 |
| Claude Code | 本机 | 桥接：代码、终端、Git |

**脚本工具 key 对照**（`agent/scripts/registry.py SCRIPT_KEYS` 静态表，未登记 md5 兜底）：descriptive_stats/correlation/regression/categorical/timeseries/preprocess/rfm_cluster/churn_predict/gene_expression/generic_crawl。

## 目录结构

```
api/                    FastAPI 后端
├── main.py             应用入口（CORS、路由注册）
└── v1/
    ├── chat/router.py      SSE 对话 + Agent WebSocket 桥接
    ├── agent/router.py     WebSocket Hub（Agent 注册/心跳/中继）
    ├── admin/router.py     后台管理 API（仪表盘/用户/Agent状态/模型配置）
    ├── auth/               JWT 认证
    ├── data/               数据集管理
    ├── knowledge/           知识库
    ├── analysis/           分析大屏 API（RFM、dashboard 数据服务）
    ├── monitor/           代码进度实时监控（Git 轮询 + 可视化仪表盘 + 架构图/ER 图实时生成）
    ├── planet/            知识星球（星球→导图→线性笔记三级知识库；批量导入 jobs 轮询）
    └── ...
agent/                  本地 Agent 运行时 ★
├── main.py              入口（--tray 托盘 / 默认命令行）
├── orchestrator.py      统筹 Agent（脚本工具直调 + automation 唯一 delegate）
├── ws_client.py         WebSocket 客户端（自动重连）
├── tray.py              系统托盘程序（pystray；首启安装码弹窗 + Agent 开关菜单 + 二合一 Claude 分支 + 冻结模式 --run-script 脚本执行入口）
├── verify.py            多智能体链路验证脚本
├── yuanai_agent.spec    PyInstaller 打包规格
├── agents/              子 Agent（融合后仅 automation）
│   └── automation.py    自动化子 Agent（react）
├── scripts/             脚本注册表 + 工具工厂
│   ├── registry.py      ScriptRegistry（参数校验/执行咽喉/SCRIPT_KEYS）
│   └── tools.py         脚本工具工厂（每脚本 → StructuredTool）
├── tools/               Agent 专用工具（38 个）
│   ├── selenium_tools/  浏览器自动化
│   ├── audit_tools.py   审核知识库 + 反馈
│   └── ...
├── datanalysis/         数据分析脚本目录
│   ├── scripts/          独立分析脚本（Agent 自动发现，9个）
│   │   ├── 描述性统计分析.py   统计 + 图表（matplotlib/seaborn/plotly）
│   │   ├── 相关性分析.py       相关系数 + 热力图/聚类图/散点矩阵
│   │   ├── 数据预处理.py       缺失值 + 异常值 + 标准化 + 特征选择
│   │   ├── 时间序列分析.py     STL分解 + ADF检验 + 滚动统计
│   │   ├── 回归分析.py         线性/岭/Lasso + 交叉验证
│   │   ├── 分类数据分析.py     卡方检验 + 小提琴图/树图
│   │   ├── RFM客户分群.py     客户分群 + 3D散点（内置示例数据）
│   │   ├── 客户流失预测.py     逻辑回归 + ROC + CV
│   │   └── bio_analysis.py    基因表达 + 火山图
│   └── crawl/             网页采集脚本
├── audit/               AI 审核系统（题目判定 + 结果解析）
└── rag.py               审核知识库（Milvus Lite 本地集合；分块/规范兼容接口共享 yuanai_core/rag_base.py）
yuanai_core/            公共核心库（云边共用）
├── core/
│   ├── lc.py            LLM 工厂（DeepSeek / 豆包）
│   ├── chat.py          Agent 编排（DeepSeek V4 专用 + LangGraph 通用）
│   └── schemas.py       消息协议（WebSocket / SSE）
├── pure/                纯函数（无框架依赖）
│   ├── mindmap_parser.py   思维导图多格式解析器（html高保真/mm/xmind/opml/emmx/md→统一树）
├── rag.py              通用知识库（远程 Milvus + 用户隔离）
├── rag_base.py         向量库公共基建（分块/规范兼容接口/工具工厂，云边共用）
└── tools/               通用工具（19 个，自动发现）
spiderlx/               浏览器自动化引擎（CDP/Selenium）
skills/                  Skill 配置中心（Agent 能力定义，YAML 驱动自动发现）
config/settings.py       模型 / JWT / 数据库配置
db/                      MySQL + Redis（云端）
frontend/                React 18 + TypeScript + React Router 前端
├── src/
│   ├── App.tsx               路由主入口（BrowserRouter + AuthProvider + 导航栏；/ 公开官网首页，/chat/* 登录后应用）
│   ├── contexts/
│   │   └── AuthContext.tsx   认证上下文
│   ├── pages/
│   │   ├── AgentAnalysisPage.tsx    数据分析全屏页（/chat/agent/analysis）
│   │   ├── AgentAutomationPage.tsx  自动化全屏页（/chat/agent/automation）
│   │   └── AgentKnowledgePage.tsx   知识库全屏页（/chat/agent/knowledge）
│   └── components/
│       ├── ChatPage.tsx           对话界面（群聊式多 Agent 气泡）
│       ├── icons.tsx              共享 SVG 图标库（lucide 风格 stroke，零图标库）
│       ├── LandingPage.tsx        官网公开首页（免登录，Hero/能力/特性/功能入口区/CTA；功能入口直达 /chat/agent/* 各面板）
│       ├── LandingHeader.tsx      公开页共享 Header（首页/关于我们导航 + 主题 + 登录态按钮）
│       ├── AboutPage.tsx          关于我（个人简历，免登录）
│       ├── ApiDocsPage.tsx        API 文档页（/api-docs，免登录；README.md 实时同步渲染 + API 示例条目）
│       ├── MedicalPage.tsx        医学与生命科学工作台（/chat/agent/medical：PubMed检索/物种导航/药物可行性）
│       ├── CollectionRecordsPage.tsx 采集记录页（/chat/agent/records：列表/详情/删除）
│       ├── AdminPage.tsx          后台管理（11 Tab，嵌套路由 /admin/*）
│       ├── LoginPage.tsx          登录页（/login）
│       ├── AgentStatus.tsx        顶部栏 Agent 在线指示灯
│       ├── ToolCallCard.tsx       工具调用卡片（含 Agent 身份标签）
│       └── MarkdownContent.tsx    富文本渲染（表格/代码/图片）
data/                   数据目录
```

## UI 规范（图标优先，按场景审慎适用，不搞一刀切）

- **短文字按钮保留文字**（≤4 字：发送/删除/刷新/搜索/取消/确定等）——短文字本身就是最好的图标，纯图标化会伤体验
- **字符图标/emoji 一律不用**（✕ ▶ ◀ ⚠ ● ○ ↑ ↓ 📎 📊 等字符画），替换为 `frontend/src/components/icons.tsx` 的内联 SVG（lucide 风格 stroke，零图标库）
- **图标 + 文字组合**：原「← 返回」类按钮改为 SVG 箭头 + 「返回」；按钮里混用的 emoji/字符图标换成 SVG 后保留文字
- **纯图标按钮**只用于语义广为人知的操作（上传附件、语音通话、关闭、删除行等），配悬浮提示
- **悬浮提示**：统一 `.yuan-tip`（index.css 定义，`data-tip` 属性，主题色反相气泡随明暗自适应），配 `aria-label`；原生 `title` 仅在父容器 `overflow:hidden`（侧栏/表格内）会裁剪气泡时使用
- **豁免**：标题/正文/表单标签/表格表头/营销文案等内容性文字保留；公开页（官网/登录）文字即内容，谨慎图标化；移动端无悬浮提示，关键 CTA 保留文字
- **界面文字最小化（2026-11-20 用户立规）**：用户界面尽量少放说明性文字（hint/副标题/引导小字）——能用图标表达的就图标 + `.yuan-tip` 悬浮提示，详细说明写进 docs/ 文档；界面只留必要信息。豁免：按钮短文字（≤4 字）、表单标签/表头/正文等内容性文字
- **面板入口规范（2026-10-17 用户拍板，对话中生成的面板统一此形态）**：计划/分析看板/自动化等子页面入口 = **合并框**——左侧彩色「打开面板」按钮 + 右侧明文链接（monospace，点击复制完整 URL，可直接浏览器打开）；子页面窗口（桌面浮窗可拖动+右下角缩放 / 移动全屏浮层 / 浏览器独立路由）三形态布局统一：标题栏只留「返回对话」+ 浏览器式明文地址栏（点击复制）。新增面板入口一律复用 MessageBubble 的 pageLink 合并框渲染
- **查看器统一规范（2026-11-03 用户拍板「都统一一下」定稿）**：**原则=交互统一一套组件，渲染各自最优**。① 静态视觉内容（图片/图表块/SVG 图形）**点击内容本身放大**（cursor: zoom-in + 悬浮提示），缩放一律走 `ZoomViewport`（`frontend/src/components/chat/ZoomableImage.tsx` 导出）——滚轮以光标为中心/拖拽平移/双击/移动端捏合/比例提示+重置/Esc；② SVG 类（图表/SVG 图形）放大用 `SvgZoomViewer`：SVG **直渲 DOM** + ZoomViewport + **JS 初始适配**（挂载测量 SVG 固有尺寸 → initialScale=min(90vw/宽, 85vh/高, 1)，ZoomViewport 以此为基准缩放，重置也回此值）——**不走 iframe**（独立文档事件不冒泡宿主，缩放失效）；**禁止 CSS 覆盖 SVG 尺寸**（width/height:auto!important 抹掉固有尺寸、无 viewBox 时塌缩成白块——2026-11-03 已踩坑）；直渲安全（innerHTML 注入 script 不执行）；**缩放容器必须占满全屏**（宿主 backdrop 用 `flexDirection:column` + ZoomViewport `flex:1` 高度拉伸——否则容器高度退化为内容高度，放大后上下立即撞边裁剪，「上下区域限制」2026-11-03 已踩坑）③ 交互内容（HTML 渲染块）保留「放大」按钮，iframe 注入 wheel 缩放+双击脚本（body.zoom）；④ **新增查看器一律复用 ZoomViewport/SvgZoomViewer，禁止自带缩放实现**

## UI 实现自检清单（2026-11-06 用户批评「总踩低级陷阱」后立规——新页面/新入口交付前逐项自检）

1. **flex 可滚容器禁用 `justifyContent: center`**——内容溢出时上下同时裁剪、滚不到底部（充值页按钮消失事故）。居中用子元素 `margin: '0 auto'`
2. **multipart 上传一律走 `uploadFile`/`uploadFileWithProgress`**（api/index.ts 单点）——禁止手写 FormData + fetch，禁止手动带 Content-Type（浏览器自动加 boundary，手动覆盖导致后端 form 解析失败，已踩两次）
3. **新子页面双形态注册**：App.tsx 页面级路由 + ChatPage resolvePanel 浮窗面板，两个都要注册（/chat/billing 只注册一半致 404 事故）
4. **图片放大一律复用 ZoomableImage**（ZoomViewport 统一缩放），禁止自写放大弹层
5. **可滚页面容器**：外层 `overflowY: auto` + 内容 `minHeight: 0`；flex 列布局检查父级是否给了确定高度
6. 新增端点：middleware 公开/放行白名单、main.py include、gate 登记、测试四件套同批完成
7. **老内核兼容纪律（2026-11-17 立规，微信 X5 连踩两轮）**：新代码禁用 `inset` 简写——一律显式 `top/left/right/bottom`（老内核不支持简写则定位整个失效）；视口高度禁单写 `100dvh`——CSS 双声明 `100vh` 先行 dvh 覆盖，inline style 禁单写 dvh；手机端弹层优先底部 sheet（居中弹窗已两次偏移），复用 `voiceSheetIn` 入场动画
8. **锚定弹层必查视口边缘空间（2026-11-18 任务设置弹层掉出屏幕）**：输入区/工具栏在页面底部——「锚点下方展开」= 弹层整个掉出视口，用户完全看不到。凡锚定浮层先问「目标方向空间够不够」，不够翻转方向（向上）+ `maxHeight: 视口高-边距` + `overflowY: auto` 内部滚动兜底

## 配色与设计规范（2026-10-18 用户拍板：全前端统一，应用界面不搞首页式花哨）

**分层原则**：营销页（LandingPage/登录页）可以花哨——渐变标题、神经元背景、光晕球、玻璃拟态、入场动画；**应用界面（聊天/后台/各面板/设置）一律克制**——纯色分层 + 微交互，不做渐变铺底、不做装饰动画。

**色板（全部经 `frontend/src/index.css` CSS 变量消费，新增颜色先加变量，禁止硬编码 hex）**：

| 变量 | 亮色 | 暗色 | 用途 |
|------|------|------|------|
| `--bg-primary` | #f8fafc | #0b1220 | 页面底 |
| `--bg-secondary` | #f1f5f9 | #101a2c | 侧栏/分区底 |
| `--bg-tertiary` | #e2e8f0 | #16233a | 代码块/输入框底/chip |
| `--bg-input` | #ffffff | #1b2942 | 输入框 |
| `--text-primary` | #0f172a | #e2e8f0 | 标题/正文 |
| `--text-secondary` | #475569 | #94a3b8 | 次要说明 |
| `--text-muted` | #64748b | #64748b | 占位/弱化信息 |
| `--border` / `--border-light` | #cbd5e1 / #e2e8f0 | #2b3b56 / #1f2c44 | 描边两级 |
| `--accent` / `--accent-light` | #2563eb / rgba(37,99,235,.09) | #60a5fa / rgba(96,165,250,.13) | 品牌蓝/淡底 |
| `--accent-soft` / `--accent-glow` | rgba(59,130,246,.12) / .35 | rgba(96,165,250,.14) / .30 | 强调淡底/光晕 |
| `--accent-gradient` | 135deg #3b82f6→#2563eb→#1d4ed8 | 135deg 浅蓝渐变 | 仅品牌强调点（CTA/统计数字/装饰线） |
| `--danger` / `--success` / `--warning` | #dc2626 / #16a34a / #d97706 | #f87171 / #4ade80 / #fbbf24 | 语义色 |
| `--danger-soft` / `--success-soft` / `--warning-soft` | 各语义色 10-14% 淡底 | 同左（随语义色换调） | 状态徽章底/错误横幅底 |
| `--header-bg` | #ffffff 实底 | rgba(16,26,44,.86) | 顶栏（亮色不半透明） |
| `--shadow-sm` / `--shadow-md` | rgba(15,23,42,.05) / .10 | rgba(0,0,0,.30) / .50 | 阴影两级 |

**组件规则**：
- **文字层级三档**：primary（标题正文）/ secondary（说明）/ muted（占位弱化），小字禁用更浅的灰
- **按钮**：primary=accent、danger/success=语义变量、warning=#f59e0b 深字、outline=白底 border 描边 text-primary；**暗色模式按钮底必须换深色调**（暗色 accent/danger/success 变量是浅色作文字用的，白字对比不足——index.css 已有 dark 覆盖，新增按钮照此写）；inline 样式做不了主题分支的实底按钮加 `.bg-success-solid`（已含暗色深调覆盖）
- **状态徽章/文字**：语义色一律 `var(--success/warning/danger)`（作文字色时暗色浅调正合适）；淡底用 `*-soft` 变量；admin `badge()` 助手已改 color-mix 支持传 var——**不要传硬编码 hex**
- **卡片**：亮色=白底 `#fff` + `--border-light` 描边 + `--shadow-sm`；暗色=`--bg-secondary` + `--border`；glass backdrop-filter 仅营销页
- **圆角**：小元素（按钮/输入框）6px，卡片 12–14px，chip 999px
- **动效**：应用内微交互 0.12–0.18s（hover/active）；大块入场动画（fade-up/float）仅营销页；尊重 `prefers-reduced-motion`
- **渐变只出现在**：主 CTA 按钮、统计数字文字、标题装饰线、营销页 Hero——不铺满应用界面
- **主题切换**：一切颜色经变量自适应；Canvas 类组件（NeuralBackground 等）用 MutationObserver 监听 `data-theme` 换调色板
- **豁免清单（2026-10-18 一致性清扫边界，新增色先对照本表）**：① 图表系列色板（recharts 多序列需多色区分，Dashboard/Analytics/Monitor/UserAnalytics 的 CHART_* 常量）② Agent/服务商身份色（agents.ts 各智能体识别色、ToolCallCard AGENT_LABELS、ModelSelector 服务商色）③ 吉祥物画作（Mascot）④ 营销公开页（Landing/Login/About 自含花哨样式）⑤ index.css 变量定义与暗色按钮深调覆盖本身
- **吉祥物形象定版（2026-10-22 用户拍板）**：极简「渐变核心球」，无拟人五官，单一品牌蓝渐变（亮 #60a5fa→#1d4ed8 / 暗 #93c5fd→#3b82f6）+ 光晕底座 + 呼吸核心光点 + 环绕轨道点，**以后一律用此形象**；Mascot.tsx 为唯一事实源，应用点位 = LandingPage/WelcomePage/LoginPage/NotFoundPage/favicon（public/mascot.svg）/exe+托盘图标（agent/agent_icon.ico，PIL 生成 16-256 七档，spec 已指新路径）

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

**多智能体窗口 P0+P1（2026-11-13，方案 plans/multi-agent-windows-2026-11.md v2：对话式 AI vs 长任务智能体双形态）**：P0 会话打标——`chat_session.agent_kind`（迁移 0031，chat/claude/automation，server_default=chat）：`POST /chat/session/new` 带 agent_kind（白名单外回落 chat）、`GET /chat/sessions?agent_kind=` 过滤（空=全部）、`/chat/save` 执行窗口跳过记忆折叠/自动整理/AI 自动标题、分享仅 chat kind（share.py 400）；旧 @私聊会话按标题推断回填（`0031.infer_legacy_kind`，幂等）。P1 前端——**侧边栏智能体切换器**（「新对话」上方横向平铺 小元/CC/自动化，排序用户拍板 CC 主力；`WINDOW_AGENTS` config/agents.ts；在线点绿/灰，离线可点看历史）：点击切换窗口=会话列表换 kind + lastSid 记忆（localStorage `agentLastSid`，无会话自动新建）+ 执行窗口固定定向该智能体（复用 dmTargets 路由：CC 走 claude-stream、自动化 /stream target=automation 200 条截断）；「新对话」=当前窗口新会话；执行窗口壳（身份/在线/最近活动条）+ 输入区占位「向 XX 下达任务…」+ 隐藏 @（固定定向）；**@ 面板「小窗」按钮移除**（openDirectChat 退役，窗口切换器替代）；娱乐模式隐藏切换器并强制回小元窗口；ChatView 推荐问题仅对话窗口。P2 执行时间线——MessageBubble 双形态 `variant: chat|exec`：exec=扁平块全宽灰底（Linear 式左色条）+ 操作行裁剪（仅复制/修改，去朗读/点赞/点踩/举报/重生成/继续/追问）+ 自动朗读与语音通话仅对话窗口 + 空态任务引导；思考折叠/终端面板/审批卡/流式替换全复用。P3 委派任务卡——**主对话不再出现 CC/自动化 聊天气泡（2026-11-13 用户拍板「小元里怎么还有艾特和cc的聊天气泡」）**：委派消息以带边框卡片呈现（身份+状态徽章 执行中蓝脉冲/完成绿/失败红/停止灰 + 执行摘要折叠 +「去执行窗口」按钮），卡片无点赞点踩朗读重生成追问；**@ 按钮/面板从主对话完全移除**（智能体切换走侧边栏切换器，派活由统筹自主委派 delegate 工具或切窗口直达；targetAgent 定向 chip 与 InputArea @ 面板相关代码退役）；「后台执行中」指示条按智能体分组（计划队列 + CC 活动心跳 <60s 判定）。**朗读双音轨修复（同日）**：stopReading 作废在途分段循环 seq——此前只暂停当前 Audio，另一气泡接走朗读时前气泡的预取/在途段继续 pump → 小元与 CC 两段同时播。**#16 委派双写（2026-11-13 落地，纯前端零后端）**：流结束落库时 `persistWithDelegationSplit` 把主对话里统筹委派 CC/自动化 的执行段（sender=claude/automation 的 assistant 消息）从主对话落库中剥出，**全量落执行窗口会话**（读旧+拼新=全量替换语义天然幂等，本轮用户原话作指令块一并落）；主对话只落一条**任务卡摘要消息**（META 短键 `w`=窗口会话/`wk`=窗口类型，msgType=note）——60 条截断不被执行日志吃掉；「去执行窗口」按 w 精确定位执行会话（handleSwitchKind 支持 sidOverride）；任务卡执行中显示 CC 最近活动（ccActivity 心跳）；@ 粘性定向（activeTargets）随本批退役（state/localStorage/prefs 读写全清，后端 prefs 白名单键保留兼容旧客户端）；双写任何失败退回全量落主对话（不丢数据）。挂账：执行窗口真·多流推送（15s 增量轮询已覆盖跨端委派可见性，随 #30 重估）+ diff 高亮（任务 #18）。**任务卡事件双流（T3/T4，2026-11-21 落地）**：云端 `_task_events`（api/v1/chat/router.py——委派工具起止 → task_event：tool_start→running / tool_end→done / 流异常终止 stream_end→stopped，`_DELEGATE_TOOLS` 表 claude/automation，桥接路径接入 + open_delegates 追踪未收尾委派；与 tool 事件并行不互斥）→ 前端 ChatPage 消费 task_event → `liveDelegates` 状态 → 「后台执行中」指示条按智能体分组实时显示「CC/自动化 委派中」（点击切执行窗口），停止/流结束清理；落库双写仍由 #16 persistSession 前端承载（任务卡摘要 + 执行窗口全量）；云端回退无委派工具天然无任务卡。测试 test_task_events.py 4 项。**五角度代码审查（2026-11-13，f58730a）22 项确认修复**：状态与落库一致化（防历史委派块重复拆分/feedback 下标重映射）、自动建窗补定向+窗口类型兜底、chat 列表显式过滤、saveMessages 成败可感知+loadMessages null 区分空会话、多智能体委派分组落库、三条落库路径统一、切换全链 seq 守卫、执行窗口强制本机+隐藏模式菜单+执行中隐藏跳转按钮、朗读 aborted 标记、终端 /sessions 过滤、历史加载失败阻断发送。审查教训：**「失败兜底」必须让失败可感知（api 层吞错=兜底死代码）；「状态替换」必须校验并发期间尾部同一性**。

**对话内嵌终端面板（P2 产品愿景，2026-10-23）**：命令类工具调用（args 带 command 的 Bash + Read/Write/Edit/Glob/Grep）不再逐张工具卡——`MessageBubble` 把**连续的命令类调用合并**为 `TerminalView` 终端面板（`frontend/src/components/chat/TerminalView.tsx`）：等宽字体、**主题适配（2026-11-13 用户拍板：亮色=浅色面板 #f1f5f9+深字，暗色=恒深色 #0d1526+浅字；`--terminal-*` CSS 变量双主题）**、「终端 · N 条命令」头部折叠（中性半透明叠层）、`$ 命令` 行 + 输出区（2000 字截断、180px 内滚）、逐命令复制（yuan-tip，复制后 1.5s 打勾）；`isTerminalCall` 判定 exports 共用。普通工具（搜索/脚本/计划）仍走 ToolCallCard 不变。

**移动响应式 P5（2026-10-24，产品愿景收尾）**：① 共享 `hooks/useIsMobile.ts`（≤768px + resize 监听）；② **PlanetPage 移动端侧栏抽屉化**（目录三横线按钮 + 左侧 280px 固定栏变 translateX 抽屉 + 半透明遮罩，选中即收起，标题副文案隐藏）——此前手机上是 280px 栏挤死内容区；③ SettingsPage/UserPage 移动端紧凑 padding；④ **HEIC 上传**：iPhone 原片解码失败不再原样回传（撞 nginx 20m），提示转 JPG；⑤ **localStorage 安全读收敛**（ThemeContext/useAutoRead/AuthContext/ChatPage/KnowledgePanel 全部 try 包裹或走 getToken——存储受限环境不崩）；⑥ NotFoundPage 100vh→100dvh；⑦ 语音通话 `isSecureContext` 前置检查（HTTP 环境麦克风必失败，通话卡内直接提示 HTTPS）。⑧ **PWA 添加到主屏幕（T17，2026-11-18，方案 plans/pwa-home-screen-2026-11.md）**：manifest + PIL 重绘吉祥物图标（`scripts/gen_pwa_icons.py`）+ SW 最小壳（**/api/ /downloads /docs /share 永不缓存**、微信 UA 不注册 SW——避让、不 skipWaiting 新版本下次启动生效）+ Android beforeinstallprompt 一键安装（`hooks/useInstallApp.ts` 模块级单例）+ iOS 分享引导（无安装 API 不 hack）+ 设置页安装卡/对话页安装横幅（拒绝记档不再烦）。⑨ **长按三层体系 + 生成中排队（T16 批次 2，同日）**：消息长按菜单（L1）与块级菜单（L2，`BlockLongPress` 标 `data-block-area`，行计时器命中块内跳过）互斥；微信内块长按不弹自定义菜单、HTML iframe 不注入长按桥接（避让）；查看器去桥接 srcDoc + `isZoomViewerOpen()` 标记（放大后长按彻底不生效）；生成中 Enter = 排队（上限 5、流完成/停止链式出队、切会话清空、voiceMsgId 透传防转录二次落库）。**挂账：SSE 自动重连**——错误卡+重新生成已兜底，主动重连会重复发送（消息无 id 无幂等键，架构债未清前不做）。

**群聊说话人协议（信封化，2026-10-11 升级）**：身份从「正文【xx】前缀靠模型写」升级为**信封元数据**（sender/recipient/turn/type，编排代码填，模型碰不到）+ **视图滤波**（每个 Agent 只看自己该看的部分）。核心：`yuanai_core/core/message.py`（Envelope 编解码，短键 s/rp/tn/ty，与前端 encodeMsg/parseHistory 对偶）+ `yuanai_core/core/views.py`（`view_for(agent, messages, self_senders, envelopes)` 七规则滤波 + `compose_target_prompt`）。信封过云端的载体 = ChatRequest **并行数组 `envelopes`**（build_input_messages 会重建 dict 丢附加键）；落库 ai_chat 四列（迁移 0014 + 自包含 backfill：user→'user'、assistant→META.s 或 orchestrator）；读取优先级 列 > META > 缺省；全空信封退化直通（旧数据兼容）。裁剪点四处：云端 /stream 与 claude-stream 回退分支、本地 Orchestrator.stream、stream_target/delegate_fn。tool_start/tool_end 事件带 sender（前端 senderFromTool 降级为兜底）。

**置顶主对话（豆包式）**：`chat_session.is_main`（迁移 0013）每用户一条，`ensure_main_session()` 幂等取/建，`POST /api/v1/chat/main-session`；侧栏图钉置顶显示；**登录直接落主对话**（挂载时 ensure + setCurrentSid + parseHistory，欢迎页仅接口异常兜底）；「新对话」按钮=另开普通会话。主对话历史截断最近 **60 条**（chat/router.py `/stream` 主链路，前置「更早的对话已整理进长期记忆」HumanMessage）——与记忆机制配套（二期挂账的 history 截断在此落地）；claude-stream 不截断。欢迎页退场后：推荐问题卡移到对话空状态（ChatView SUGGESTIONS 前 5 条，手机横滑一行）、数据集上传并入输入区回形针（csv/xlsx/xls/json → uploadDataset → `[数据集 #id]` 注入输入框）。输入区布局（2026-11-14 重构，方案 chat-input-ux-enterprise）：textarea 行只留输入框+发送，功能键下沉工具行——左动作群 图片/语音/下载（数据集上传并入回形针），右侧**工作/娱乐唯一常驻分段开关 + 齿轮「任务设置」弹层**（模型/推理强度/执行位置/数据集四合一，移动端底部抽屉，切换即提示条反馈；执行窗口右侧整体隐藏）。**AI 会话标题（2026-10-16 修复）**：前端仅新会话首次发送传 title（sendMessages 只透传显式 title）；后端 /chat/save 仅当现标题是自动标题才覆盖（`_is_auto_title` 兼容前端 50 字与后端 80 字两种截断口径）；AI 生成标题（title_gen 豆包 lite 异步）不再被下一条消息压掉。

**滚动跟随（2026-10-12）**：聊天自动跟随最新消息——贴底才跟随（流式直接设 `scrollTop`，无平滑动画防逐 token 抖动）；发送/修改重发/切换会话**无条件滚底并恢复跟随**（`sendTick` 计数从 ChatPage 传入，不看当前位置判定）；上滑阅读历史时**暂停跟随**，同时浮出「回到底部」圆形按钮（`ChatView.tsx` sticky 钉可视区底部居中，yuan-tip 提示 + aria-label，点击平滑滚底恢复跟随）；贴底状态由 scroll 监听实时维护（`nearBottomRef` + `showJump`）。**长回答防顶屏（2026-10-25）**：回答超过一屏时生成快于阅读——跟随前检查最后一条消息顶部，即将滚出视口就把消息顶部钉在视口顶部并冻结跟随（`chatEndRef.previousElementSibling` 定位 + `scrollTop +=` 对齐），用户按自己速度阅读，滚回底部或点「回到底部」恢复跟随。

**用量可见性（2026-11-06，Claude Code /cost /context 风格；用户拍板：气泡上方与折叠按钮同行、费用不对普通用户展示、思考时长并入折叠标题=思考的拓展）**：① 气泡上方折叠按钮同行「消耗 N tokens · 缓存命中 N」——`usage_event` SSE（done 前发，云端直连/回退双分支；**DeepSeek 原生通道绕过 langchain 回调 on_llm_end 不触发**，chat.py 在记账处 `accumulate_llm_usage` 显式累计到 handler.last_usage，LangGraph 通道由 UsageTrackingHandler.on_llm_end 累积）；思考时长=发送→首个回答 token 间隔（前端 thinkingStartRef 计时），显示在折叠标题「思考 (Xs)」；桥接路径无 usage_event（本地 Agent 用量经 /agent/usage 上行，挂账）。② 顶栏「上下文用量」徽标（仅主聊天页；`GET /chat/context-usage`：system 提示+用户记忆+最近历史 token 估算 vs 模型窗口，主对话 60 条/小窗 200 条截断口径同 /stream；`yuanai_core/pure/token_estimate.py` 纯函数估算——CJK 1 字≈1 token、其余 4 字符≈1 token、deepseek 128K/doubao 256K；ChatPage 写模块级 store 供顶栏消费，消息落库发 yuan-ctx-refresh 事件即刷 + 20s 兜底轮询，≥60% 黄 ≥85% 红）。

聊天图片：`data/chat_images/` 文件存储，经公开路由 `/api/v1/chat/image/{sid}/{fname}` 提供（`Cache-Control: immutable`，文件名含 UUID）。前端 `addToken` 对此路由**不拼接 JWT**——拼 token 会在每次登录后改变 URL，击穿浏览器缓存导致历史图片全部重新下载。

消息气泡操作（气泡内部图标行，常显）：用户气泡 = 复制/修改（修改后截断其后所有消息并重发，复用 SSE 发送链路）；AI 气泡 = 复制（**markdown 原文**）/点赞/点踩/**重新生成**（点踩后；截断本条及后续 → 重发它前面最后一条用户消息，同修改重发链路；`handleRegenerate` 同步清理被截断消息的反馈态）。点赞后端持久化：`ai_chat_feedback` 表（会话内消息下标定位，Alembic 0004 迁移），`POST/GET /api/v1/chat/feedback` 读写，`/chat/save` 全量替换时清理下标越界的孤儿行。图标均为内联 SVG stroke（项目零图标库）。**通用 AI 对话体验（2026-10-25）**：代码块头部语言标签 + 右上角一键复制（1.5s 打勾，`MarkdownContent.CodeBlock`，文章长文走消息级复制）；流式生成中文本末尾闪烁光标（`.stream-cursor`）；链接新标签/表格横滚/图片放大对齐通用方案。已知限制：Claude 桥接模式修改重发/重新生成 = 续接对话（claude 会话无法回退）；消息无 id，点赞/修改按数组下标定位；语音转录（/voice/message append）与文字保存（/chat/save 全量替换）两条持久化路径并存无幂等键——根治需消息引入 id（架构债，见审查基线 6c154fd 之后再做）。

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

## 开发经验教训（2026-09-04 全量代码审查沉淀）

1. **跨文件复制私有 helper 必漏 import**：照抄 `_get_db/_verify_session_owner` 用法却不带定义 → 运行时 NameError，py_compile 查不出。复制后立即 grep 验证每个名字在本模块可解析，或提共享模块。
2. **mount-only useEffect 冻结 props 闭包**：长生命周期 RTC 回调必须走 `propsRef.current = props` 每帧刷新模式（VoiceCall 已示范），否则 loading 守卫失效、会话反复新建。
3. **同一数据实体只允许一条写入路径**：新增写路径前先问幂等键在哪。
4. **工具输出全链路必须有截断上限**（2026-11-03 消息消失事故）：fetch_url 抓 5MB 网页全文 → 云端直连 tool_end 无截断落 META → 击穿 ai_chat.content TEXT(64KB) → /chat/save 500 → 刷新后消息消失。凡新工具先问「最坏输出多大」，回传/落库/塞回模型三处都要截断（chat.py `_cap_tool_output` 20K + crawl.py 50K 双保险，迁移 0026 列扩 MEDIUMTEXT 兜底）。
5. **大文件下载要浏览器原生进度：`<a href>` 直链 + `?token=` 白名单，不要 fetch+blob**（2026-11-06 两轮踩坑）：`<a href>` 导航不带 Authorization header 会 401；fetch+blob 方案虽能带 header 但整包进内存、无进度反馈（按钮「下载中」期间浏览器毫无动静，200MB exe 体验灾难）。定稿：下载类端点（agent/download-exe）进 middleware `_extract_token` query 白名单（与 chat/image 同款先例），前端 `<a href="...?code=..&token=JWT">` 直链——浏览器下载管理器接管（原生进度条/断点续传/零内存），token 入 URL 是已接受的先例折衷（nginx 日志可见 JWT，勿推广到敏感数据端点）。
6. **exe 冻结模式下 `__file__` 指向 _MEI 临时解包目录——一切 `__file__` 旁写文件都是启动崩雷**（2026-11-06 tray 启动即崩 FileNotFoundError）：`config/settings.py` 把 `.jwt_secret` 写 `__file__` 旁，exe 下 config/ 非真实文件夹 + 临时目录退出即清。凡秘密/配置/数据写入一律走 `utils/data_path` 的 `frozen_data_root()`（%LOCALAPPDATA%\XiaoYuanAI\，.env/身份/配置同地）；新增代码先问「exe 模式下这条路径存在吗、退出后还在吗」。回归测试 test_frozen_settings.py 子进程模拟 sys.frozen。
7. **PowerShell 对话框结果回传必须无 BOM**（2026-11-11 真机踩坑）：`[System.Text.Encoding]::UTF8` 自带 BOM（EF BB BF）——WriteAllText 写回的路径带 BOM，Python 按 utf-8 读入后 BOM 变路径首字符 → 路径不再以盘符开头 → abspath 错拼 cwd → 「设置失败：目录不存在: …bin\<BOM>C:\Users\…」。定稿：PowerShell 侧 `[System.Text.UTF8Encoding]::new($false)` 无 BOM 写回 + Python 读取侧 `lstrip('﻿')` 双保险（pick_directory 与 _inputbox_ps 同修，回归测试 4 项锁死）。凡 PowerShell/外部进程写临时文件回传 Python 的通道都要问「带不带 BOM」。
8. **PyInstaller 单文件 _MEI 残留清理不能只跳过自己**（2026-11-12 真机事故）：`_cleanup_mei_residue` 只跳过当前进程解包目录——托盘在跑（目录 `_MEI182002`）时点「终端对话」，子进程启动清理把父进程**正在使用**的解包目录当残留删（加载中的 DLL 锁住删不掉、`_tcl_data` 等未锁文件被删光）→ 残缺目录被下次启动复用 → `FileNotFoundError: Tcl data directory ..._tcl_data not found` 启动即崩。定稿：目录名 `_MEI{pid}` 解析 PID 后 `OpenProcess` 探测存活——存活进程在用一律跳过（宁留不删），test_tray_updater 补回归。凡清理共享/临时目录的代码都要问「另一个进程正在用这个目录时会发生什么」。
9. **同一条消息不要走两条通道进模型**（2026-11-18 分享会话实测「最新问题发两遍」）：前端 history 发完整数组（末条=本轮 prompt）+ 后端再追加 prompt 为末条 user——模型把最新问题看两遍（实测模型自报「本条出现 2 次，重复」）。凡「history + prompt」双字段协议：发送侧剥掉与 prompt 同文的末条，接收侧兜底再剥（`_drop_trailing_prompt_dup`，/stream 与 /claude-stream 双链路共用），prompt 信封的 turn 计数也随之归位（此前因重复多算 1）。

## 后台管理

13 个页面，每个有独立 URL 路由（`/chat/admin/:tab`，嵌套在 AppLayout 内）。导航为**左侧边栏按维度分组**（桌面 ≥769px；移动端回退顶部横向滚动 chip），分组结构在 `frontend/src/components/admin/index.tsx` 的 `NAV_GROUPS`：

| 分组 | 页面 | 路由 | 内容 |
|------|------|------|------|
| 概览 | 仪表盘 | `/admin/dashboard` | 用户数/会话数/消息数/在线Agent + 30天消息量图 + **账号监控卡（2026-11-19）：今日注册/冻结中账号名单含原因/今日登录成败/最近登录失败锁定事件** |
| 用户维度 | 用户管理 | `/admin/users` | 创建/冻结/删除用户 + **重置密码**（`POST /admin/users/{id}/reset-password`，bcrypt 单向哈希不可反解显示，忘记密码直接重置 + token_version+1 吊销旧会话） |
| 用户维度 | 会话记录 | `/admin/sessions` | 历史会话查询 |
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

## WebSocket 桥接

- 本地 Agent 主动连接云端 `ws://<server>/api/v1/agent/ws/agent/{agent_id}`
- 云端收到 HTTP 对话请求 → 检查 Agent 在线 → WebSocket 转发 → Agent 处理后回传 → SSE 推送前端
- Agent 离线时自动回退到云端直接调用 LLM（**2026-10-12 加固**：云端回退系统提示整段重写去委派化 `_OFFLINE_SYSTEM_PROMPT`——前端原提示含 delegate 工具清单，那些工具只存在于本地 Agent 进程，云端回退里模型会反复发起不存在的工具调用；同名工具单轮调用 ≤3 次 `limited_tools`（yuanai_core/core/chat.py，包一层计数超限返回引导语）+ LangGraph `recursion_limit` 轮数上限，双层防重复调用死循环）

### 机器识别（每用户一台 PC）

- 安装流程：后台「Agent 管理」签发安装码（`POST /admin/agent-codes`）→ 用户本机 `python -m agent.main --install <安装码>`（或 exe 双击后弹窗粘贴安装码）→ 云端注册设备（`POST /agent/register`，公开路径，安装码即凭证）→ 本机保存 `data/agent_identity.json`（agent_id + agent_secret）
- **Agent 开关**：托盘菜单勾选启用哪些 Agent（数据分析/采集/自动化/生命科学/Claude Code），持久化 `data/agent_config.json`，切换即重连生效；统筹 Agent 按开关过滤委派工具（`Orchestrator(enabled_skills=..., enable_claude=...)`）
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
- **本地设置面板网页化（2026-11-11 用户拍板，b3d8ab7）**：托盘原生弹窗老旧——`agent/panel.py` 内置本地 HTTP 服务（127.0.0.1 随机端口，stdlib 零新依赖），网页面板复用网站配色变量/圆角/吉祥物呼吸球（明暗自适应）：状态卡/能力开关（网页 toggle）/选择 CC 工作目录（网页按钮→托盘跑原生目录选择器的唯一例外）/重新注册（网页输码替代 InputBox）/检查更新+立即更新/退出。菜单「设置 Claude 工作目录…」→「打开设置面板…」；重新注册与注销兜底改开面板 `?reinstall`。右键菜单本身保持原生（Windows 系统渲染无法换肤）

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

## 第三批（2026-11-06：N3 三态 / N1 多设备 / V1-4 分享）

- **N3 云端/本地三态（f2a8b79）**：ChatRequest.chat_backend（auto/cloud/local）；cloud 跳过桥接、local 离线 SSE 报错不回退；用户命令 route_chat_backend 关键词判定 → backend_event；模型工具 set_chat_backend（L1）拦截发事件；前端输入区「云端/自动/本机」分段开关（localStorage 持久化）；_bridge_sse prefix_events 列表
- **N1 一账号多设备（61ffb32）**：绑定放开一对一（AGENT_MAX_DEVICES_PER_USER 默认 10 env 可配）；桥接选设备在线优先/最近活跃（只算已注册设备，pending 码不计）；my-code 设备数未满再发码（换电脑零迁移）
- **V1-4 会话静态产物化分享（3846ab4）**：POST /chat/share/{sid} 服务端渲染自包含静态 HTML（canonical/robots/C5 AI 标识/C7 举报入口/HTML 转义/剥 META）落 data/shares/ → 公开 GET /api/v1/share/{sid} 可抓取；DELETE 取消分享下线；前端侧栏分享图标一键生成+复制链接。**注意：分享需 nginx 部署后 HTTPS 域名 canonical 才准确（canonical 用相对路径挂账）**

## 知识星球（三级知识库）

用户个人知识库：**知识星球（主题域）→ 思维导图 → 线性笔记 markdown**，页面 `/chat/planet`（登录后，按用户隔离）。

- **导入**：整个文件夹拖入（万兴脑图导出），同 stem 自动择优（html 高保真 > md > xmind > mm > opml > emmx 纯文本 > txt），自动归星（文件夹名=星球名）；解析器 `yuanai_core/pure/mindmap_parser.py`（html 的 ed:parentid 完整层级 / emmx 明文文本兜底）
- **AI 文章化**：`yuanai_core/planet_convert.py` 把导图树重写为线性文章（分箱 6000 字、3 箱并行、硬超时 120s、失败落大纲兜底）；模型 `PLANET_ARTICLE_MODEL`（默认豆包 lite，DeepSeek 本地直连实测不稳）；jobs 表 + 1.5s 轮询
- **导图视图**：html 来源直接 iframe 渲染**原始文件**（自包含交互页）；非 html 回退手绘 SVG 树 + 大纲视图
- **检索只读**：`retrieve_planet_knowledge` 工具（聊天可查，气泡挂「知识星球」标签 + 打开面板）；Milvus source=`planet:{uid}:{pid}:{mid}[:note]`；文件 `data/planet/{uid}/{pid}/{mid}/`（**不复用 data/aiprompt**——全量重建会以共享身份索引私人笔记）
- **表**：planets / planet_maps / planet_notes（内容 MEDIUMTEXT）/ planet_jobs（Alembic 0007）
- **视觉**：Canvas 星野背景（Starfield.tsx）+ 天体图标（银河=星球、恒星=导图、行星/卫星=笔记）
- **架构图/ER 图**：`api/v1/monitor/diagrams.py` 请求时实时生成（ER 图 ast 解析 db/session.py）；端点 `/monitor/arch-diagram`、`/er-diagram`（admin）；后台「代码监控」页卡片 + README 嵌入（`python scripts/gen_diagrams.py` 刷新）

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

用户拍板（2026-11-15）：vault 与记忆、文件管理、知识库有相似处——方向=合并成「AI 与人类共同打造的知识星球」作为未来愿景；先根据成熟产品探索（三组并行调研完成：Notion/Coda 协作形态、Obsidian 生态本地优先与安全边界、AI 原生记忆产品沉淀与提案制）。**三条核心原则**：① 分层不合表（记忆=可变事实/笔记=人工长文/文件=原始素材/对话=来源，统一 id+backlink 串联）② AI 写回提案制（AI 永不直写人的正文——产出落候选区，人一键采纳/拒绝/回滚；用户原话等观察自动入档防审批疲劳；复用「只归档不删除」纪律）③ 文件为王+云边协同（md 唯一事实源，Milvus/文章化/记忆均为可重建派生层；本地 Agent 执行产物可回流——Notion/Obsidian 都没有）。借鉴落地映射 8 条（引用式问答/AI 字段自动填充/对话晋升知识/记忆可见可改/知识卫生/收件箱撤销/反链建议/只审推断）；**P0 记忆可见化已落地（2026-11-18）**：GET /auth/memory 附加 `entries`（facts.jsonl v3 来源字段）→ 记忆卡每行来源行（来源类型·时间·第 N 轮）+「查看对话」深链 `/chat?sid=xxx`（ChatPage 挂载初始化后串行打开并消费 query）。**P1 对话沉淀候选区已落地（2026-11-21）**：`candidate_worker.py` 生成链（/chat/save fire-and-forget，护栏同折叠：条数 ≥6 或 1200 字、每用户每日 ≤5 条、每会话每日一次 Redis 节流、in-flight 防重、异常全吞；CANDIDATE_MODEL 选择链 env→后台分配→deepseek-flash；source_refs 带 msg_id 深链回对话）+ 端点 `api/v1/planet/candidates.py`（list 按 status/session 过滤 / accept 调既有星球笔记创建链晋升 source=ai / reject 保留可反悔 / rollback 删晋升笔记回 pending——写回提案制的反向例外）+ 前端 `CandidatePanel`（星球页候选区卡：待确认/已处理两 tab、AI 生成 C5 徽标、采纳/拒绝/回滚、查看来源深链）+ 对话页轻提示（流结束 6s 后查本会话 pending 数 → 输入区上方小字链接，进入会话也查）；测试 test_candidates.py 9 项。**P2 笔记 AI 字段 + 复审徽章已落地（2026-11-21）**：迁移 0040（planet_notes 加 tags/verified/verified_at/ai_fields_hash）——笔记创建/内容变化后 fire-and-forget `api/v1/planet/note_fields.py` 自动填充摘要+标签（源变检测：ai_fields_hash 锚定上次生成哈希，内容没变不重烧 LLM；护栏同折叠：in-flight 防重+每日 ≤20+异常全吞；NOTE_FIELD_MODEL 选择链同款）；「已验证」复审徽章 `POST /planet/notes/{nid}/verify` 人确认/撤销（前端笔记视图标签行+徽章按钮，PlanetReader）；**P3 vault 回归已落地（2026-11-21）**：网页面板加「Obsidian 双向同步」卡（当前目录显示 + 「选择文件夹」按钮 → 托盘原生目录选择器 → save_vault_config → `tray.restart_vault_loop()` 停旧线程按新配置重启）——根治托盘菜单回调线程 tkinter 无焦点不可选的历史问题（面板入口=唯一例外原生选择器通道的复用例）。vault 三件套代码保留；P2/P3 之后的挂账候选（知识卫生/AI 关联建议/执行产物回流）未排期。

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
**展示层对齐网页端对话（2026-11-15 用户拍板「仿照网页端」）**：用户消息=右对齐品牌蓝底白字气泡（urow 容器级对齐——Textual 8 子件级 align-horizontal 不生效）、AI=身份标签行（● 色点+名称+AI 徽标）+左侧品牌色条+面板底（sender 戳记全链路：claude 棕色/历史透传）、流式回答同款气泡+`Markdown.append` 增量解析+50ms 节流。**跟随滚动=事件驱动**（滚轮上滑/PgUp/拖拽=暂停，回底/End=恢复——watch_scroll_y 曾把 reflow 抖动误判为用户滚动：跟随被误杀、flush 把滚轮拉回底部、结束停首页）。**发送体验（用户实测第二批）**：`add_user_message` 双渲染器——自己发的消息发送即上屏右对齐蓝底气泡（此前只落库/发云端渲染器无用户块，历史可见是因 load_history 重建）；Esc+Enter 换行改和弦窗口（1.2s 定时解除——粘性武装曾劫持之后每次 Enter 误插换行）；生成中 Enter 提示条反馈（不再静默）。交互：Enter 提交（计划视图退出/选中块优先，生成中忽略）、Esc+Enter 换行、↑↓ 选块、PgUp/PgDn 滚动、End 回底、Tab 斜杠补全、Ctrl+R 历史 modal（**CC 同款增量搜索：键入即过滤 + ↓ 进列表 + Enter 回填**）、**? 帮助浮层（HelpModal：命令/按键/说明一屏速查，? 键与 /help 同入口，Esc/q 关闭）**、F2 网站对话、Ctrl+C/Ctrl+Q 第一下停止/空闲退出；审批=App 内 modal（默认焦点拒绝=回车 deny、120s 超时 deny fail-closed、停止时收起即决议拒绝）。**核心架构（审查根因修复）**：**回合在独立 asyncio 任务跑**——提交 handler 内整段 await 回合会阻塞 Textual 消息泵（Ctrl+C 停不下且回合结束后误退出 + 审批 modal 死锁 120s 自动拒绝 + 生成中滚轮/输入全部排队）；流式走 stream 快速路径 + header/hint/observe/plan 签名比对防每 token 重建。**实现教训**：① Textual 8 的 `call_from_thread` 拒绝同线程调用——`_post` 按 thread ident 分路 ② `Widget.remove()` 延迟生效——块对账按 bid 不按下标 ③ `on_resize` 先于 `on_mount` ④ 流式节流 + monotonic 计时 ⑤ FileHistory 同格式（单一写路径教训 #3）⑥ CSS width:auto 挂容器致内容测量塌缩（标签一字一行/内容不可见，SVG 截图抓出）——气泡样式挂子件。降级链保留：textual 未装/运行期失败→回退 v3 全屏 ptk（main/run_repl 双处 try + return_code 检查 + 轮询线程 detach）；requirements +textual、spec +collect_data_files/hiddenimports（打包批次验证）；tray 自建控制台补 `sys.__stdout__`（Textual WindowsDriver 依赖）。测试 test_textual_ui.py 65 项；全量 947 过+12 既有环境项（token_usage 同源 flaky 单跑全过）。**终端愿景定版（2026-11-15 用户指令「仔细设计一下，本地终端到底该怎么样、如何实现愿景」，方案 plans/terminal-vision-2026-11.md，D1-D4 已拍板，P0+P1 落地）**：定位一句话=**终端=网站的桌面窗口 + CC 的形态 + 电脑执行的可视化现场**。P0 消息同步闭环：15s 增量轮询当前窗口会话（指纹协议同网页多端同步、msg_id 去重合入、进行中跳过）——网站发的消息终端实时上屏（「消息同步没有」的另一半）；D1 启动永远接续网站 CC 窗口（/local 手动）；D3 /new 按窗口新建会话；P1 CC 窗口执行时间线形态（D4 仅 CC 窗口：扁平全宽+CC 棕左色条、标签行隐藏；小元窗口保持气泡）；状态栏窗口徽标中文。**T2 品牌对齐已完成（2026-11-18）**：`register_theme` 注册 yuanai-dark/light（**Textual 8 CSS tokenizer 不支持规则内 `$var:` 声明**——实测 TokenError，色板走 Theme 字段与网站 index.css 变量对偶；用户气泡暗色底经 `-dark-mode` 类覆盖 #1d4ed8）；`agent/terminal_theme.py` 启动链=云端 `/api/v1/agent/my-theme`（新增端点，设备凭据→users.theme，与网站 ThemeContext 同列互同步）→ data/theme.json 缓存 → TERMINAL_DARK（v3 兼容）→ 暗色；`/theme [dark|light]` 翻转+回推。**T1 挂账代码侧已完成（2026-11-18）**：滚轮落位判定同帧去重（`_refollow_scheduled`）+ `_new_block` 块构造单一工厂（8 处字面量收敛）+ `_plan_detail_head`/`_plan_step_line`/`_plan_item_head` 计划行模型 v3/v4 共用。挂账：P2 /sessions 窗口徽标+委派任务卡呈现、P3 流式 diff 高亮（#18）、打包批次真机验证、吉祥物彩蛋

## 语音对话

**半双工语音聊天（2026-11-14 重写，用户拍板「语音通话基本残废，直接用 deepseek」）**：DeepSeek ASR + TTS 替代火山 RTC——`VoiceCall.tsx` 按住说话卡（Portal 挂 body 全屏居中，手机 X5/WebView 下 fixed 不偏移）：按住录音（MediaRecorder opus，指针捕获 + pointercancel 兜底 + 识别中防重按）→ 松手 → OfflineAudioContext 重采样 16kHz WAV → `POST /api/v1/voice/asr`（DeepSeek ASR，≤8MB）→ `POST /api/v1/voice/message` 转录落库**拿 msg_id** → 发送链路追加唯一用户气泡带同 id（**转录不直接追加 UI**——2026-11-16 事故：await 落库后追加的气泡落在 assistant 占位之后，SSE 按「最后一条」更新致 AI 回答写进用户消息且显示两遍）→ AI 流式回答 → 自动朗读（DeepSeek TTS）。**自动朗读 tick 一律在最后一条气泡处消费**（执行窗口/任务卡不读但消费——残留 tick 曾泄漏到切回后的会话乱读旧消息，同批修复）。生成中按住说话：转录先落库，流结束按 msg_id flush 追加。

- 旧火山 RTC 链路保留未删（前端不再使用）：`POST /voice/start|end`（room/task + StartVoiceChat/StopVoiceChat）、`api/v1/voice/rtc_token.py`（VeRTC Token「001」二进制格式）、`v4_sign.py`（OpenAPI V4 签名）、请求体对齐官方 rtc-server-demo-open 1201 模板（联调参数集中在 `_build_start_body()`）
- 配置：`.env` 的 VOLCANO_ACCESS_KEY/SECRET_KEY（IAM）、VOLCANO_RTC_APP_ID/APP_KEY（RTC 应用）、VOICE_LLM_ENDPOINT_ID（方舟接入点）、VOICE_ASR/TTS_APP_ID+ACCESS_TOKEN（豆包语音控制台）、VOICE_ASR_RESOURCE_ID（须并发版）、VOICE_TTS_VOICE_BOT（通话机器人音色，主智能体=少年梓辛小男孩）；未配置时 /voice/start 返回 503；**调参**（VolumeGain/StreamMode/end_window_size/MaxTokens/TopP/Prefill 等 12 项）已下沉 `config/settings.py` 的 VOICE_* 常量，`.env` 可覆盖（.env.example 有注释档）
- **气泡朗读（豆包同款，流式边收边播 + 帧协议）**：AI 消息喇叭图标 → `POST /api/v1/voice/tts`（**默认 DeepSeek TTS** 流式裸 wav/mp3 直转，`VOICE_TTS_PROVIDER=volcano` 回退旧豆包 seed-tts-2.0 单向流式）→ 后端 `voice_tts` 边到边转发并**聚合 ≥VOICE_TTS_CHUNK_BYTES(8192) 发帧**（`api/v1/voice/tts_proto.py` 帧协议：kind 1B + len 4B BE，0x01 音频/0x02 错误/0x00 结束；EOF flush 残余 buf；中途失败发显式错误帧不再静默断流）→ 前端 `voiceTtsStream` 帧解析 + **首字节嗅探**兼容旧裸 mp3 → MessageBubble **分段连播**（`toSpeechText` 口语化 + `splitSpeechSegments` ≤200 字/段；串行合成+预取 1 段；**每段一个 Audio 整段播放**，段内不再字节切分根除接缝咔哒）——长文不再截断（原双重 1000 字上限已去），首声延迟 ≈ 首个分片合成
- **语速**：`VOICE_TTS_SPEECH_RATE_BUBBLE`（int [-50,100]，100=2.0x；火山 v3 unidirectional `audio_params.speech_rate`，**与 RTC 双向通道的 float 倍率 `VOICE_TTS_SPEECH_RATE` 语义不同勿混用**）；`VOICE_TTS_MAX_CHARS`（默认 3000，单请求上限）
- **自动朗读开关**：**顶部栏右上角喇叭图标**（豆包同款位置，开=accent 喇叭/关=斜线喇叭）+ 设置页「自动朗读」卡；`hooks/useAutoRead.ts` useSyncExternalStore 跨组件同步（localStorage 键 `autoRead`，**默认开启**，仅显式存 '0' 为关）
- **每 Agent 独立音色**：`config/settings.py` 的 `AGENT_VOICE_MAP`（6 键：orchestrator/local/analysis/collection/automation/claude，默认小元=少年梓辛）；用户设置页（/chat/settings）「语音音色」卡经 `GET/PUT /api/v1/auth/agent-voices` 改 models.json 的 `_agent_voices` 键；`voice_tts` 按消息 sender 查表选音色。**音色须为 2.0 uranus 系列**（1.0 mars 会 55000000 不匹配），预置 12 个音色全部本地实测有效

## 工具系统

- **北京时间权威来源（2026-10-23）**：云服务器时区是 UTC——LLM 可见时间（`get_current_time` 等 datetime 工具、/stream 日期注入）必须走 `yuanai_core/pure/beijing_time.py` 的 `beijing_now()`（UTC+8 固定偏移 naive 墙钟，零 zoneinfo 依赖，中国无夏令时），**禁止在 LLM 可见链路直接用 `datetime.now()`**（曾致对话报时差 8 小时）
- 通用工具：`yuanai_core/tools/` 自动发现，39 个（8 个模块，7 个类别：general/crawl/data/file/memory/knowledge/stats）
- 工具类别标签：每个模块顶部 `TOOL_CATEGORY`，`load_tools_for("crawl", "data")` 按需加载
- Agent 专用工具：`agent/tools/` 递归扫描，38 个（浏览器/审核/Cookie/截图）
- 工具总计：39 共享 + 38 专用 = 80 个，按 Agent 角色精准分配
- 分析脚本：9 个，输出协议：`__IMAGES__` + `__HTML__` + `__RESULT__`
- **文件工具云边口径 + 写入回读校验（V1-1，2026-11-05）**：路径口径单点实现于 `utils/safe.py`——`resolve_within`（外部路径归一化为 base 下相对路径、拒穿越）/ `normalize_save_filename`（写工具剥离 data/file/csv 合法前缀）/ `verified_write`（写后回读比对，不一致抛 IOError 上游收到异常）；`save_data_csv` 成功消息返回规范相对路径 `data/file/csv/x.csv`（模型回读即中，不再双拼 data/ 读不回）；`read_data_file`/`list_data_files` 同走 `resolve_within`（`yuanai_core/pure/files.py` `_data_rel` 剥 data/ 前缀）。**新写/读工具禁止自带路径校验实现**（曾致本地能跑云端报「非法文件名」/NoneType pydantic 校验错）
- **联网搜索（2026-10-17 接入官方 API）**：`yuanai_core/pure/web_search.py` 三级兜底——DeepSeek 官方 Search（`POST /v1/tools/search`，结构化结果+权威评级+长摘要，免费过渡期至 11-01 后 5 元/千次成功计费）→ Bing 国内 → DDG 兜底；`_search_deepseek` 复用 DEEPSEEK_API_KEY 鉴权。**来源网站列表（2026-11-19 用户「搜索的网站显示在下面，借鉴成熟产品」）**：`SourcesBlock`（chat/SourcesBlock.tsx）从 search_web 工具结果解析 title/url 渲染回答下方（序号+标题新标签+域名小字，豆包/Perplexity 形态）；工具描述引导模型文内 [N] 角标引用——引用处标号、来源列表见回答下方，界面不再重复罗列链接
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

### 工具分配（Token 优化）

| Agent | 工具数 | 加载方式 |
|-------|:------:|---------|
| 统筹 | 8-42 | 意图分类器 → 按类别动态加载（`agent/intent_classifier.py`） |
| 数据分析 | 7 builtin | 脚本派发模式（`skills/analysis/skill.yaml`） |
| 数据采集 | 8 builtin | 脚本派发模式（`skills/collection/skill.yaml`） |
| 自动化 | 14-41 | 意图分类器 → 按组动态加载（`agent/tools/__init__.py`） |

### 意图分类器（零成本）

`agent/intent_classifier.py` — 关键词匹配 + LLM 降级，直接命令（如 "200+300"）跳过 LLM 直接执行工具，节省 30-55% token。

## Skill 系统（融合后：脚本工具直调）

Agent 能力通过 `skills/` 目录下的 YAML 配置定义：脚本类 skill（analysis/collection）由 `agent/scripts/tools.py` 为每个脚本自动生成 `script_*` StructuredTool 挂统筹（function calling 直调）；automation 保持 react 子 Agent（唯一 delegate）。

```
skills/
├── __init__.py              SkillRegistry 注册中心
├── analysis/skill.yaml      数据分析（模型、脚本目录、兜底提示词）
├── collection/skill.yaml    数据采集（模型、脚本目录、兜底提示词）
└── automation/skill.yaml    自动化（模型、工具列表；唯一 react 子 Agent）
```

每个 `skill.yaml` 包含：名称、描述、模型、运行模式（script_dispatch / react）、脚本目录、兜底系统提示词（计划步骤未绑定脚本时 bind_tools 现场选用）。

**加新能力无需改代码**：新建 `skills/xxx/skill.yaml` + 可选脚本 → 重启 Agent → 自动注册。Orchestrator 遍历 `skill_registry.get_all()` 动态生成 `delegate_to_xxx_agent` 工具，capabilities 从 `skill_registry.names` 自动生成。

## 权限

| 角色  | 聊天 | 后台管理 |
|-------|------|---------|
| admin | ✅   | ✅      |
| user  | ✅   | ❌      |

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

## 开发待办看板（2026-11-15 用户建立）

`plans/todo-2026-11.md` = 全局待办/挂账/已完成的一张表索引（T1-T12 + 建议执行序）——细节以各方案文件为事实源；**维护约定**：批次落地时同步改两处（看板状态列 + 对应方案文件状态段），新增立项先登记方案文件再挂行。基线 `develop` @ aa9d5c9（2026-11-15）。

## 下载源纪律（2026-11-15 用户立规：「以后下载都走国内镜像」）

所有下载类配置一律国内镜像，禁止境外直连——新增任何依赖/下载先问「走哪个国内源」：
- pip：清华源（Dockerfile.backend 主源）；**torch：阿里云 pytorch-wheels**（download.pytorch.org 境外直连曾卡 50+ 分钟）
- npm：npmmirror；apk：阿里云→清华→中科大三源容错；apt：阿里云 debian 源
- docker 镜像：/etc/docker/daemon.json 三源容错（xuanyuan/1ms/daocloud）
- 排查口径：grep deploy/ 与 scripts/ 不得出现 download.pytorch.org / pypi.org / registry.npmjs.org / deb.debian.org 直连（国内镜像 URL 除外）
- **配置镜像前先验证**（2026-11-15 用户批评「先看一下有没有，别等出错了再改」）：curl 确认镜像可达 + 所需包/版本真实存在（如 torch-2.13.0+cpu-cp310-manylinux_2_28_x86_64 在 SJTU 有、阿里云 pytorch-wheels 已下线 404）——验证过了才写进 Dockerfile/配置
