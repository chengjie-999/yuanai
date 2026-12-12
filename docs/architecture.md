# 架构与目录（T24 从 CLAUDE.md 拆分，2026-11-22）

> 单一事实源纪律：本文件为细节沉淀；CLAUDE.md 只留概览与指针。改动功能时同步更新对应文档。

## 智能体架构（2026-10-14 融合重构：脚本工具直调，对齐业界）

```
用户 → Web 对话界面 → SSE → FastAPI → 作业队列（agent_jobs 表 + HTTPS 长轮询）→ 本地 Agent
                                                        │
                                              统筹 Agent（意图路由 + function calling）
                                              ┌──────┴──────┐        @直达（T42 统筹委派已下线）
                                         脚本工具直调   Claude Code        自动化 Agent
                                        （10 个 script_*）                （浏览器/截图监控）
```

**云边连接 v2（2026-12-10 T61，方案 plans/cloud-local-connection-v2-2026-12.md）**：连接=作业队列 + HTTPS 长轮询（GitHub runner 同款，云端无状态、离线排队不丢）；配对=设备码（本地显示 6 位码，已登录网站 cjyuanai.cn/device 输码，RFC 8628 同款，替换安装码）。**双协议过渡**：老 WS 端点（/ws/agent/{id}）保留一至两个版本兼容旧客户端，pending 队列单一事实源在 api/v1/agent/jobs.py，路由按在线状态自动分流（新客户端走作业 RPC，老客户端走 WS）。

**执行体分配：**

| 执行体 | 模型 | 职责 |
|-------|------|------|
| 统筹 | deepseek-flash（默认，后台可换） | 意图识别 → 直接调脚本工具（`script_*`，一次调用出结果） |
| 脚本工具 | 由统筹模型带 tools 调用 | 10 个脚本工具（9 分析 + 1 网页采集，SCRIPT_KEYS 静态表 + registry 自动生成 schema，执行经 registry.run 统一校验咽喉） |
| 自动化 | doubao-seed-2-0-pro | 唯一独立子 Agent（react 多步自主）：浏览器控制、截图监控（题目审核 T42 已退役） |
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
├── orchestrator.py      统筹 Agent（脚本工具直调 + claude 唯一委派；自动化 @直达不经统筹）
├── ws_client.py         WebSocket 客户端（自动重连）
├── tray.py              系统托盘程序（pystray；首启安装码弹窗 + Agent 开关菜单 + 二合一 Claude 分支 + 冻结模式 --run-script 脚本执行入口）
├── verify.py            多智能体链路验证脚本
├── yuanai_agent.spec    PyInstaller 打包规格
├── agents/              子 Agent（融合后仅 automation）
│   └── automation.py    自动化子 Agent（react）
├── scripts/             脚本注册表 + 工具工厂
│   ├── registry.py      ScriptRegistry（参数校验/执行咽喉/SCRIPT_KEYS）
│   └── tools.py         脚本工具工厂（每脚本 → StructuredTool）
├── tools/               Agent 专用工具（20 个）
│   ├── browser_tools/   浏览器自动化（Playwright 结构化感知）
│   ├── monitor_tools.py 截图监控
│   ├── cookie_tools.py  Cookie 管理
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
└── tools/               通用工具（61 个自动发现；7 类别子集 53 个按需加载）
spiderlx/               浏览器自动化引擎（Playwright + 系统 Chrome）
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
│       ├── AdminPage.tsx          后台管理（22 Tab，嵌套路由 /admin/*）
│       ├── LoginPage.tsx          登录页（/login）
│       ├── AgentStatus.tsx        顶部栏 Agent 在线指示灯
│       ├── ToolCallCard.tsx       工具调用卡片（含 Agent 身份标签）
│       └── MarkdownContent.tsx    富文本渲染（表格/代码/图片）
data/                   数据目录
```
