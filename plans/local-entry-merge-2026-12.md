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

## 落地记录

### P0 已落地（2026-12-03，commit `5124108`）

**新建 `agent/cc_env.py`（纯 stdlib ~570 行，零新依赖）**——检测/补全逻辑按愿景底座分层（Node/Git/CC/MCP/key 各层独立 check-then-act 幂等），将来换系统（含机器人 OS）只换安装命令层：

- **检测层**：`check_node`（≥18）/`check_npm`/`check_git`/`check_claude`/`check_mcp`（`claude mcp list` 行匹配 xiaoyuan；CC 未装时返回「Claude Code 未安装」）/`check_key`（env ANTHROPIC_AUTH_TOKEN 存在性 + sk- 前 4 位脱敏）/`scan()` 汇总（npm pending=随 Node 一起补全、mcp pending=挂 claude）
- **补全层**：`install_node`（npmmirror MSI 下载 → `msiexec /i /quiet /norestart` → refresh_path → winget OpenJS.NodeJS.LTS 兜底）、`install_git`（npmmirror exe /VERYSILENT + winget Git.Git 兜底）、`install_claude`（npm registry 设 npmmirror → `npm i -g @anthropic-ai/claude-code`）、`register_mcp`（cwd=用户主目录绕开项目级询问）、`write_env`（setx 11 变量白名单 + os.environ 双写）、`uninstall_claude`/`remove_mcp`/`clear_env`
- **编排层**：`deploy()`（refresh_path → node → npm → git → claude → mcp → key 顺序；Node/npm 缺一不可→error 中止，Git/MCP/key 失败→warn 继续——与 demo 同口径）、`uninstall_all()`（claude/mcp/env/registry 四步，Node/Git 不动）
- **实现中修掉 demo 的两个坑 + 两个新坑**：① demo 的 PowerShell 下载用纯 stdlib urllib 替代；② git-for-windows npmmirror 索引页是 JS 渲染取不到包 → 实测发现 **CNPM binary API** JSON 两跳结构（`registry.npmmirror.com/-/binary/git-for-windows/` 目录 → 版本目录 → `Git-*-64-bit.exe`），`_git_installer_url()` 按真实结构实现；③ `subprocess.run(text=True)` 在中文 Windows 用系统 GBK 解码 claude CLI 的 UTF-8 输出 → `_readerthread` UnicodeDecodeError 吞掉 stdout、check_mcp 误判「未注册」→ `_run` 显式 `encoding="utf-8", errors="replace"`；④ .cmd shim（npm/claude）CreateProcess 直跑不了 → `[COMSPEC, "/s", "/c", ...]` 包装 + `_quote` 对含空白/`&|<>^()%!`/中文路径加引号

**面板「Claude Code 环境」卡（`agent/panel.py`）**：能力开关卡之后新增 `card-ccenv`——六行状态点扫描（Node.js/npm/Git/Claude Code/小元AI 插件/DeepSeek Key，2s 轮询 + 5s TTL 缓存防连跑子进程）+ key 密码输入（sk- 校验）+ 主/快模型输入（正则校验防注入，placeholder 带默认值）+ 四按钮：**一键补全**（后台线程逐项 check-then-act，日志实时回传，已装步骤自动跳过，约 2 分钟）、**验证 Key**（DeepSeek 原生 API 最小请求）、**打开终端**（launch_claude 新控制台）、**还原环境**（danger，confirm 文案明说 Node.js/Git 不动）。HTTP 面新增 `/api/cc-env` GET + `/api/cc-env/{deploy,verify-key,open-terminal,uninstall}` POST 四端点（面板仅回环 127.0.0.1）；`_CCState` 忙互斥（部署中重复请求拒绝「已有任务」）；日志纪律 #3 全链路截断（每行 160 字、最多 40 行）；key 零泄漏（脱敏 + 不回传云端 + 测试断言 `sk-test123 not in json.dumps(st)`）。

**托盘 P0 改造（`agent/tray.py` `_on_native_cc_open`）**：未装 CC 时从「弹一句 npm 命令」改为 notify「还没装好 Claude Code 环境——正在打开设置面板，一键补全（约 2 分钟）」+ `_open_panel("?ccenv")` 锚点直达新卡。

**打包（`agent/yuanai_agent.spec`）**：hiddenimports 登记 `agent.panel`/`agent.cc_env`（panel.py 顶层 import，纯 stdlib 零新依赖）。

**测试（51 项单测全绿）**：`test/test_cc_env.py` 30 用例全打桩零网络（mask_text/quote/版本三态/mcp 三态/scan pending/write_env 11 项/clear_env/verify_key 三态/镜像解析 JSON 两跳/refresh_path reg fixture/_mcp_add_parts 双形态/register_mcp 参数断言/deploy 全流（skip 流/装 node/Node 失败中止/Git 失败 warn 继续/粘贴 key 零泄漏/验证失败仍继续/无 key skip）/uninstall_all 双态）；`test/test_panel.py` +7 用例（页面+端点/校验拒绝/部署+轮询+零泄漏/忙拒绝/verify/open/uninstall）。

**真机 live scan 冒烟（用户本机）**：node v24.15.0 ✓ / npm 12.0.2 ✓ / git 2.33.0 ✓ / claude 2.1.205 ✓ / 小元AI 插件已注册 ✓ / key sk-c**** ✓（models deepseek-v4-pro[1m] + deepseek-flash）——GBK 修复后 mcp 检查恢复正确结果。

**验收口径（普通用户路径）**：设置面板页顶部新增「Claude Code 环境」卡，六行状态点实时显示本机环境；缺环境时点「一键补全」看日志逐项装好（约 2 分钟），粘贴 DeepSeek key → 验证 → 「打开终端」直接进带小元AI 插件的 Claude Code。**本次批次不涉及打包**——面板新卡需下一次打包 exe 才进用户机器（源码树运行 `python -m agent.main --tray` 已可见）。

### P1 已落地（2026-12-03）

**托盘菜单合并（`agent/tray.py`）**——两个终端入口合一：

```
小元AI Agent
├─ 打开终端            ← 智能路由（default=True，原「终端对话」+「Claude Code 原生终端」合并）
├─ Claude Code 环境    ← 面板补全卡锚点 ?ccenv（D2 拍板独立菜单项）
├─ 打开网站对话         ← 原「打开 Web 对话」提级（主对话入口大方向）
├─ 桌宠 … / 打开设置面板… / 开机自启 / 立即更新 vX（条件）/ 重新注册 / 退出
```

**智能路由 `_smart_open_terminal()`**（点击线程跑，检测不阻塞托盘）：

| 偏好（面板可改，存 agent_config.json `terminal_pref`） | 行为 |
|---|---|
| `tui` 内置终端 | 直接内置 Textual 终端，不探测 CC |
| `cc` Claude Code | 原生 CC；未装 → 通知 + 引导面板一键补全 |
| `auto` 智能（默认） | 已装+Key 已配+插件已注册 → 原生 CC；已装但缺 Key/插件 → 通知「环境不完整」+ 面板补全卡；未装但有 Key → 通知「约 2 分钟」+ 面板一键补全；无 Key → 内置终端兜底（无凭证用户，行为不变） |

- **记住偏好**：`load_terminal_pref/save_terminal_pref`（agent_config.json 读-改-写合并，与 save_toggles 同口径，非法值回落智能）。提案中「菜单项悬浮提示可切换」——pystray 菜单无 hover 能力，落地为**面板单选组直接改默认方式**（D1 拍板「面板可改偏好」即此形态），托盘项保持静态文字
- **面板「Claude Code 环境」卡新增「打开终端默认方式」单选组**（智能（CC 优先）/ Claude Code / 内置终端）：POST `/api/cc-env/pref` 保存（auto 落空串）、GET `/api/cc-env` 回显 `pref` 字段
- **测试**：test_tray_terminal +8 用例（偏好三态路由/智能四分支/异常通知/pref 持久化合并）+ test_panel +1（pref 端点读写+非法拒绝+GET 回显+页面单选组存在）；真机冒烟：真实检测 auto→CC 启动、tui→TUI、菜单构建含新三项且旧两项消失

**图标左键单击直达终端（用户 2026-12-03 追问「本地的图标左键单击直接进终端，现在是进web」）**：

- **机制确认（pystray _win32 源码实证）**：Windows 托盘左键单击 `WM_LBUTTONUP → Icon.__call__ → Menu.__call__` 激活菜单里 `default=True` 的那一项；右键才弹菜单。所以「左键直达终端」= 默认项指向「打开终端」，P1 菜单合并天然达成
- **「现在是进web」根因排查（用户本机实证）**：① 已装 exe 实测 v20261128（今天 19:51 自动更新，体积与云端 version.json 一致），该版默认项已是「终端对话」，托盘左键**不可能**进 web；② 桌面有三个「小元」图标——两个是 Chrome PWA（「小元AI」「小元AI — 云边协同多智能体平台」，点了开网页）、一个「小元AI Agent」（启动托盘；托盘已在跑时双击弹「已经在运行了」死路）——用户所见「进web」来自 PWA 图标
- **桌面「小元AI Agent」图标直达终端（新实现）**：exe 新增 `--open-terminal` 启动参数（main() 单实例保护之前拦截）——双击图标直接走**同一套智能路由**开终端后退出（`_standalone_smart_open_terminal`：CC 就绪→原生 CC / 缺环境→MessageBox+打开托盘面板补全卡 / 无 Key→内置终端）；托盘没在跑时顺手 `_ensure_tray_running` 拉起常驻托盘。安装器与便携引导的快捷方式都带该参数（bootstrap `_create_shortcut`）；老安装的快捷方式由新 exe 每次启动**自愈改写**（`_refresh_desktop_shortcut`，后台线程 PowerShell WScript.Shell 补参数）
- **防连点落盘统一**：冷却时间戳从内存全局变量改 `data/terminal_launch.json`——托盘左键双击=两次激活、桌面图标双击=两次启动，两个进程共读同一文件，都只开一个终端窗口（托盘侧冷却期内通知「已打开」，桌面侧静默退出）；`_terminal_action` 防连点判断上移到 `_smart_open_terminal`，启动细节抽成 `_spawn_builtin_terminal(notify)`（冻结/源码两形态共用）
- **测试**：test_tray_terminal 改写+新增 8 用例（smart 冷却拦截/落盘时间戳跨进程共享/main() --open-terminal 分支在互斥体之前拦截/独立路由四分支/冷却静默退出）
- **网站 PWA 图标保持不动**——网站/移动端是主对话入口（大方向定版），桌面网页图标继续进 web

**验收口径（普通用户路径）**：托盘菜单现在只有**一个**「打开终端」——左键单击托盘图标/双击桌面「小元AI Agent」图标，环境齐的直接进 Claude Code（带小元AI 插件），缺啥自动弹通知并打开设置面板一键补全，没 DeepSeek key 的照旧进内置终端。想要固定用一种，设置面板「Claude Code 环境」卡底部选「打开终端默认方式」。桌面两个网页图标是网站入口，点了照常进网站。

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
