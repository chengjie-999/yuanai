# T35 本地入口整合 + Claude Code 环境自部署（2026-12-03 立项）

**状态：✅ 用户已指令开工（2026-12-03「先开个好头。接下来就做界面业界对齐和终端智能体了」）——拍板点 D1-D4 确认后按 P0→P1 实施**

## 用户愿景定调（2026-12-03，写入大方向）

> 「我的愿景 PC 就只是终端，可以自行下载到任意系统中，智能体进入系统后检测环境和阅读说明书，甚至可以安装到机器人的操作系统中熟悉运动机器人。当然这都是后话了。本地智能体就是按这样的方向前进，先开个好头。」

- 终极形态 = **自主入驻任意系统的环境感知智能体**：下载 → 进系统 → 检测环境（缺啥装啥）→ 阅读说明书（自适配）→ 机器人 OS（远期）
- **本方案（T35）就是愿景第一步**：环境自扫描自补全 + 终端入口合一——先让智能体在自己最熟的系统（Windows 用户机）里完成「检测环境+自行补全」的开局
- 为机器人 OS 时代留的底座：检测/补全逻辑必须**纯 stdlib + 可探测分层**（Node/Git/CC 各层独立 check-then-act），将来换系统只换安装命令层，检测与流程层不动

## 用户问题（原文）

> 「之前不是要用户自己在 deepseek 官网看 cc 怎么配置吗？可以下载我的智能体后自动扫描必须环境是否具备并自行补全吗」（demo：C:\Users\24727\Desktop\ClaudeCode-Deploy）
> 「现在本地有多个使用入口吧，可以合并吗」

## 结论速览

| 问题 | 结论 |
|---|---|
| 自动扫描+补全可行吗 | **可行，demo 已证明核心链路**（Node/Git/CC 自动装 + key 校验 + setx 环境变量五步全部跑通）。demo 缺两件产品必需环节：**小元AI MCP 注册**（我们的 `--run-mcp` 协议入口已存在，`claude mcp add xiaoyuan` 一行即可）+ **幂等重跑**（demo 有基础版）。吸收形态=面板新页，不做独立工具 |
| 多入口能合并吗 | **能，且应该合并**。现状托盘菜单「终端对话」+「Claude Code 原生终端」两个入口并存且互不感知——CC 没装时只弹一句「npm install -g …」把用户丢给手动步骤。合并方向=**一个「打开终端」入口，智能路由**：CC 就绪→原生 CC；未就绪→引导面板一键补全；无凭证→内置终端兜底 |
| 与「凭证用户自持」纪律冲突吗 | **不冲突**。key 仍由用户自己获取、自己粘贴（面板进程内 + setx 本机环境变量），平台不代付不代持不上传；DeepSeek 官方指南链接保留为手动安装出口 |

## 现状入口盘点（代码实证）

| # | 入口 | 形态 | 适用人群 | 代码 |
|---|---|---|---|---|
| 1 | 托盘「终端对话」 | exe `--run-terminal` 子进程（Textual TUI，云端对话） | 无凭证用户 | `tray.py:833-878` |
| 2 | 托盘「Claude Code 原生终端」 | `shutil.which("claude")` 探测 → 新控制台跑官方 TUI；**未装只弹通知「npm install -g …」** | 有 DeepSeek 凭证 | `tray.py:879-896` |
| 3 | 托盘「打开设置面板」 | 本地 web 面板（随机端口，卡片式单页） | 全体 | `agent/panel.py` |
| 4 | 桌宠（启动/关闭/联动） | dsh-pet MIT 桌宠，JSONL 事件协议 | 全体 | `tray.py:1018-1022` |
| 5 | 托盘「打开网页」（_build_menu open_web） | 浏览器开 cjyuanai.cn | 全体 | `tray.py:969-974` |
| 6 | ClaudeCode-Deploy.exe | **独立 tkinter 工具**（demo，未进产品） | 有凭证用户 | 用户桌面 demo |
| 7 | dsh harness 终端 | 未建（T31 方案已登记） | 有 DeepSeek 凭证 | `plans/dsh-harness-2026-12.md` |
| 8 | yuan 终端 | 大方向降为零依赖桌面客户端/保留维护，代码已不在 agent/ | 无凭证 | —— |

## 设计提案

### A. 面板新页「Claude Code 环境」（吸收 demo，不自研不重复）

复用 `agent/panel.py` 卡片页模式（与「重新注册」卡同构），新增一卡三按钮：

**① 扫描（只读，页内状态卡逐项 V/X）**
- Node.js ≥18（`node --version`）· npm · Git（`git --version`）
- Claude Code CLI（`claude --version`）
- 小元AI MCP 已注册（`claude mcp list` 含 xiaoyuan）
- DeepSeek Key（env `ANTHROPIC_AUTH_TOKEN` 存在 + 有效性探测）

**② 一键补全（逐项 check-then-act，幂等可重跑）**
- Node：winget → npmmirror MSI 静默装（demo 现成逻辑，国内镜像纪律 #2 一致）
- Git：winget → npmmirror exe /VERYSILENT（demo 现成）
- Claude Code：npm registry 设 npmmirror → `npm install -g @anthropic-ai/claude-code`（demo 现成）
- 小元AI MCP：`claude mcp add xiaoyuan -- "<本 exe 路径>" --run-mcp`（协议入口 `tray.py:1297` 已存在；源码树开发态用 venv python 形态；已注册则跳过）
- 环境变量：用户粘贴 key（sk- 起头校验）→ setx 11 变量白名单（`ANTHROPIC_*` + `CLAUDE_CODE_*`，demo 现成模板；模型默认 deepseek-v4-pro[1m]/deepseek-v4-flash，面板可改）
- Node/Git 装完 PATH 只对新进程生效 → 人话化提示「基础环境装好了，重新打开本页面点继续」（demo 同款口径，不自动重启面板）

**③ 验证 + 还原**
- key 有效性探测（deepseek 原生 API 最小请求，demo 现成）
- `claude mcp list` 确认 xiaoyuan 已挂；一键打开终端输入 claude
- 「还原环境」按钮：npm uninstall + 清 env 白名单 + `claude mcp remove xiaoyuan` + 恢复 npm registry（demo 卸载逻辑 + 补 MCP 移除）

**安全边界**：key 只走面板进程内存 → setx 本机注册表，不落日志不落文件不回传云端；面板接口仅回环来源；日志脱敏只显示 sk- 前 4 位。

### B. 托盘菜单合并（智能终端路由）

现状两个终端入口合并为一个「打开终端」（default=True）：

```
检测顺序：
1. claude CLI 已装 + ANTHROPIC_AUTH_TOKEN 已配 + xiaoyuan MCP 已注册
   → 直接开 Claude Code 原生终端（新控制台）
2. claude CLI 已装但缺 key / 缺 MCP → 开终端前弹通知「环境不完整」+
   打开面板 Claude Code 环境页（锚点定位补全卡）
3. claude 未装 → 通知「首次使用需要约 2 分钟装好 Claude Code 环境」→
   打开面板补全页一键装
4. 无凭证/明确不用 CC → 内置 Textual 终端兜底（现状行为不变）
```

- **记住上次选择**：检测到 CC 就绪但用户上次用 TUI → 默认 TUI，菜单项悬浮提示可切换（避免「用户习惯被智能路由强改」）
- 菜单项最终形态（合并后）：

```
小元AI Agent
├─ 打开终端            ← 智能路由（原「终端对话」+「Claude Code 原生终端」合并）
├─ Claude Code 环境    ← 面板新页锚点（扫描/补全/验证）
├─ 打开网站对话         ← 原 open_web 提级（主对话入口大方向）
├─ 桌宠 …
├─ 打开设置面板…
├─ 开机自启
├─ 立即更新 vX（条件显示）
├─ 重新注册（换安装码）
└─ 退出
```

- dsh harness（T31 建成后）挂同一智能路由：检测 dsh 就绪 → 记偏好三选一（CC / dsh / TUI）

## 拍板结果（2026-12-03 AskUserQuestion 四问四答）

| # | 决策点 | 拍板 |
|---|---|---|
| D1 | 智能路由默认 | **CC 优先**（有凭证默认原生 CC；无凭证落内置 TUI 兜底；面板可改偏好） |
| D2 | 面板入口位置 | **托盘独立菜单项「Claude Code 环境」**（点击直达面板该卡） |
| D3 | demo 工具处置 | **能力吸收进面板后 demo 不再单独发**（吸收=面板页实现，demo 归档） |
| D4 | 模型默认值 | **deepseek-v4-pro[1m] + deepseek-v4-flash**（面板可改） |
| — | 桌面打磨推进 | **五项全做**（T34-B 收尾：底色对比/身份行色点/深色走查/exec 确认/停止按钮位） |
| — | 自动化智能体处置 | **A 下线保能力位**（用户面不露出+路由不接单；代码与 MCP 工具保留待重构） |

## 分阶段

- **P0**：面板新页扫描+补全+验证（demo 五步 + MCP 注册 + 幂等）；托盘「Claude Code 原生终端」未装时从「弹一句 npm 命令」改为「引导面板一键补全」
- **P1**：菜单合并智能路由 + 记住偏好；「打开网站对话」提级；dsh 建成后挂路由
- **挂账**：macOS/Linux（Agent 是 Windows exe）；安装器最后一步勾选「顺便部署 CC 环境」（Inno Setup 联动）；无凭证用户首次进 TUI 的引导话术

## 验收口径（普通用户路径）

新用户（有 DeepSeek key）：下载 Agent → 托盘点「Claude Code 环境」→ 页面上四行 V/X 扫描 → 点「一键补全」→ 粘贴 key → 完成 → 点「打开终端」直接进 Claude Code（带小元AI MCP，可说「让统筹帮我跑个数据分析」）
无凭证用户：托盘「打开终端」→ 内置终端云端对话（现状不变，行为零变化）
老用户（已配好 CC）：菜单合并后行为不变——「打开终端」直接进 CC

## 自动化智能体下线评估（2026-12-03 用户问「要不要下线，我也不用、一直是荒废的」）

**现状事实**：
- 形态：spiderlx react 多步自主 Agent（浏览器表单/点击/截图监控/题目审核），独立于 Agent 主代码
- 状态：用户本机 GBK 崩溃（print emoji 撞 GBK 控制台）、用户明说「到时候要重构」「我也不用」；本会话实测 run_automation 起不来浏览器
- 用户面：前端 8+ 处（侧栏清单/执行窗口 automation 窗口/记忆页分组/首页卡片/关系图/agentKind 类型/AgentAutomationPage 路由）
- 后端面：spiderlx 包 + selenium_tools + 云端委派路由 + @automation 意图 + MCP run_automation 工具 + agent_calls 记录口径 + T33-C4 伪流式分支

**三个选项**：

| 选项 | 内容 | 成本/收益 |
|---|---|---|
| A. **用户面下线、能力位保留**（推荐） | 侧栏清单/首页卡片/关系图/执行窗口不再露出 automation；云端委派路由与 @automation 意图不路由（或路由即回「自动化暂不可用」）；代码不删（spiderlx/run_automation MCP 工具/agent_calls 口径保留） | 成本低（前端过滤+路由开关）；坏体验立即清零；将来重构起点完整（协议/记录口径/MCP 面都在）；与终端愿景一致——浏览器自动化未来以「终端智能体的工具」形态回归，不再是独立智能体 |
| B. 彻底删除 | spiderlx + selenium_tools + 前端全部 automation 分支移除 | 删面广（执行窗口/委派协议/agent_calls 数据兼容全要动）；回归风险大；将来重构从零重写；**与愿景冲突**（浏览器操作是「跨系统运行」刚需能力） |
| C. 维持现状 | 不投入也不下线 | 新用户点到的每一处都是坏体验（用户自己都承认不用）；与「先开个好头」方向相悖 |

**推荐 A**，理由：现在挂出来是负资产（点到即坏），但删光等于把将来要重构的协议和记录口径也扔了——下线的是「独立智能体」的**名分与入口**，保留的是「浏览器自动化」的**能力位**。

## 事实源

- demo 全量代码：`C:\Users\24727\Desktop\ClaudeCode-Deploy\ClaudeCode-Deploy.py`（五步：环境检测/装 CC/验 key/写 env/完成；卸载逻辑齐全）
- 本仓：`agent/tray.py`（菜单/_on_terminal_open/_on_native_cc_open/--run-mcp 协议入口）、`agent/panel.py`（卡片页模式）、`agent/mcp_server.py:25-27`（注册命令双形态）、CLAUDE.md 大方向定版（凭证用户自持）
